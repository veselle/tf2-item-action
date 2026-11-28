#!/usr/bin/env python3
"""Download TF2 schema files (all languages) into an output dir as JSON.

GetSchemaItems is paginated (~1000 items per page); pages are followed via the
`next` value and merged. Everything is saved as JSON, re-indented with 2 spaces.
items_game.vdf is also written (it must be converted to JSON by the caller).
Usage: fetch_schema.py <out_dir>   (STEAM_API_KEY read from the environment)
"""
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.steampowered.com/IEconItems_440/{}/v1"
LANGUAGES = ["en", "da", "nl", "fi", "fr", "de", "hu", "it", "ja", "ko", "no",
             "pl", "pt", "pt_BR", "ro", "ru", "zh", "es", "sv", "zh2", "tr"]
KEY = os.environ["STEAM_API_KEY"]

log = logging.getLogger("fetch_schema")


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
            log.warning("retry %d/%d for %s after error: %s", attempt + 1, retries, url.split("?")[0], e)
            time.sleep(min(2 ** attempt, 30))


def query(endpoint, language=None, start=None):
    p = {"key": KEY, "format": "json"}
    if language:
        p["language"] = language
    if start is not None:
        p["start"] = start
    return get(BASE.format(endpoint), p)


ITEMS_OPEN = '"items": ['


def merge_pages(pages):
    """Join raw JSON pages by splicing their `items` arrays (no re-serialising)."""
    if len(pages) == 1:
        return pages[0]
    head = pages[0][:pages[0].index(ITEMS_OPEN) + len(ITEMS_OPEN)]
    bodies = []
    for p in pages:
        body = p[p.index(ITEMS_OPEN) + len(ITEMS_OPEN):p.rindex("]")].strip()
        if body:
            bodies.append(body)
    tail = pages[-1][pages[-1].rindex("]"):]  # closing of items; last page has no `next`
    return head + "\n\t\t\t" + ",\n\t\t\t".join(bodies) + "\n\t\t" + tail


def fetch_items(language=None):
    """Download every GetSchemaItems page once; returns the merged native JSON text."""
    pages, start, seen = [], None, set()
    while True:
        page = query("GetSchemaItems", language, start)
        pages.append(page)
        log.info("GetSchemaItems[%s] page %d downloaded (start=%s)", language or "default", len(pages), start)
        nxt = json.loads(page)["result"].get("next")
        if nxt is None:
            break
        if nxt in seen:
            raise RuntimeError(f"pagination loop at next={nxt}")
        seen.add(nxt)
        start = nxt
    return merge_pages(pages)


def write_json(path, text):
    """Re-serialise the JSON text compactly-indented (the API pads it with lots of whitespace)."""
    write(path, json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n")


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    log.info("wrote %s (%d bytes)", path, len(text.encode("utf-8")))


def items_game_version(url):
    """Extract the hash from .../items_game.<hash>.txt."""
    name = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
    parts = name.split(".")
    if len(parts) != 3 or parts[0] != "items_game" or not parts[1]:
        raise ValueError(f"unexpected items_game_url format: {url}")
    return parts[1]


def main(out):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log.info("fetching schema into %s", out)
    items = fetch_items()
    write_json(f"{out}/item_schema.json", items)
    overview = query("GetSchemaOverview")
    write_json(f"{out}/schema_overview.json", overview)
    for lang in LANGUAGES:
        write_json(f"{out}/localized/item_schema_{lang}.json", fetch_items(lang))
        write_json(f"{out}/localized/schema_overview_{lang}.json", query("GetSchemaOverview", lang))
        log.info("done %s", lang)

    url = json.loads(overview)["result"].get("items_game_url")
    if url:
        version = items_game_version(url)
        write(f"{out}/schema_version.txt", version + "\n")
        log.info("downloading items_game from %s", url)
        write(f"{out}/items_game.vdf", get(url))
    else:
        log.warning("no items_game_url in schema; skipping items_game")
    log.info("finished")


if __name__ == "__main__":
    main(sys.argv[1])
