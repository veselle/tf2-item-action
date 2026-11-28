#!/usr/bin/env python3
"""Download TF2 schema files (all formats/languages) into an output dir.

GetSchemaItems is paginated (~1000 items per page); pages are followed via the
`next` value and merged into a single file per format.
Usage: fetch_schema.py <out_dir>   (STEAM_API_KEY read from the environment)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.steampowered.com/IEconItems_440/{}/v1"
FORMATS = ["json", "vdf", "xml"]
LANGUAGES = ["en", "da", "nl", "fi", "fr", "de", "hu", "it", "ja", "ko", "no",
             "pl", "pt", "pt_BR", "ro", "ru", "zh", "es", "sv", "zh2", "tr"]
KEY = os.environ["STEAM_API_KEY"]


def get(url, params=None, retries=8):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "TF2-Schema-Parser"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == retries - 1:
                raise
            print(f"retry {attempt + 1} after error: {e}", file=sys.stderr)
            time.sleep(min(2 ** attempt, 30))


def query(endpoint, fmt, language=None, start=None):
    p = {"key": KEY, "format": fmt}
    if language:
        p["language"] = language
    if start is not None:
        p["start"] = start
    return get(BASE.format(endpoint), p)


def next_of(page, fmt):
    if fmt == "json":
        return json.loads(page)["result"].get("next")
    pat = r'"next"\s+"(\d+)"' if fmt == "vdf" else r"<next>(\d+)</next>"
    m = re.search(pat, page)
    return int(m.group(1)) if m else None


def merge(pages, fmt):
    if fmt == "json":
        docs = [json.loads(p) for p in pages]
        out = docs[0]
        for d in docs[1:]:
            out["result"]["items"].extend(d["result"].get("items", []))
        out["result"].pop("next", None)
        return json.dumps(out, indent="\t", ensure_ascii=False) + "\n"

    if fmt == "xml":
        head = pages[0][:pages[0].index("<items>") + len("<items>")]
        tail = "\n\t</items>\n</result>\n"
        bodies = []
        for p in pages:
            s = p.index("<items>") + len("<items>")
            e = p.rindex("</items>")
            bodies.append(p[s:e].strip("\n"))
        head = re.sub(r"\s*<next>\d+</next>", "", head)
        return head + "\n" + "\n".join(bodies) + tail

    # vdf: items are keyed "0","1",... per page, so renumber while merging
    head_end = pages[0].index('\t"items"\n\t{\n') + len('\t"items"\n\t{\n')
    head = pages[0][:head_end]
    blocks, idx = [], 0
    for p in pages:
        s = p.index('\t"items"\n\t{\n') + len('\t"items"\n\t{\n')
        e = p.rindex("\n\t}\n", s)  # closing brace of items
        body = p[s:e + 1]
        def renum(m):
            nonlocal idx
            idx += 1
            return f'\t\t"{idx - 1}"\n'
        blocks.append(re.sub(r'^\t\t"\d+"\n', renum, body, flags=re.M))
    return head + "".join(blocks) + "\t}\n}\n"


def fetch_items(fmt, language=None):
    pages, start, seen = [], None, set()
    while True:
        page = query("GetSchemaItems", fmt, language, start)
        pages.append(page)
        nxt = next_of(page, fmt)
        if nxt is None:
            break
        if nxt in seen:
            raise RuntimeError(f"pagination loop at next={nxt}")
        seen.add(nxt)
        start = nxt
    return merge(pages, fmt) if len(pages) > 1 else pages[0]


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def main(out):
    for fmt in FORMATS:
        write(f"{out}/item_schema.{fmt}", fetch_items(fmt))
        write(f"{out}/schema_overview.{fmt}", query("GetSchemaOverview", fmt))
        for lang in LANGUAGES:
            write(f"{out}/localized/item_schema_{lang}.{fmt}", fetch_items(fmt, lang))
            write(f"{out}/localized/schema_overview_{lang}.{fmt}",
                  query("GetSchemaOverview", fmt, lang))
        print(f"done {fmt}")

    url = json.load(open(f"{out}/item_schema.json", encoding="utf-8"))["result"].get("items_game_url")
    if url:
        write(f"{out}/items_game.vdf", get(url))


if __name__ == "__main__":
    main(sys.argv[1])
