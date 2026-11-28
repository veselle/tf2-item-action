#!/usr/bin/env python3
"""Download TF2 schema files (all formats/languages) into an output dir.

GetSchemaItems is paginated (~1000 items per page); pages are followed via the
`next` value and merged. Every page is downloaded once (as JSON); the vdf and
xml files are generated from that data.
Usage: fetch_schema.py <out_dir>   (STEAM_API_KEY read from the environment)
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape as xml_escape

BASE = "https://api.steampowered.com/IEconItems_440/{}/v1"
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


def query_json(endpoint, language=None, start=None):
    return json.loads(query(endpoint, language, start))


def query(endpoint, language=None, start=None):
    p = {"key": KEY, "format": "json"}
    if language:
        p["language"] = language
    if start is not None:
        p["start"] = start
    return get(BASE.format(endpoint), p)


def fetch_items(language=None):
    """Download every GetSchemaItems page once (as JSON) and merge them."""
    doc, start, seen = None, None, set()
    while True:
        page = query_json("GetSchemaItems", language, start)
        res = page["result"]
        if doc is None:
            doc = page
        else:
            doc["result"]["items"].extend(res.get("items", []))
        nxt = res.get("next")
        if nxt is None:
            break
        if nxt in seen:
            raise RuntimeError(f"pagination loop at next={nxt}")
        seen.add(nxt)
        start = nxt
    doc["result"].pop("next", None)
    return doc


# --- format conversion (JSON document -> vdf / xml / json text) ---

# XML element name used for each entry of a list, keyed by the list's own name.
XML_ITEM_NAMES = {
    "items": "item",
    "attributes": "attribute",
    "originNames": "originName",
    "item_sets": "item_set",
    "item_levels": "item_level",
    "levels": "level",
    "kill_eater_score_types": "kill_eater_score_type",
    "string_lookups": "table",
    "strings": "string",
    "used_by_classes": "class",
    "attribute_controlled_attached_particles": "particle",
    "styles": "style",
}


def to_json(doc):
    return json.dumps(doc, indent="\t", ensure_ascii=False) + "\n"


def vdf_escape(v):
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def scalar_text(v):
    """Text for a non-bool scalar; Steam prints floats with 18 significant digits."""
    if v is None:
        return None
    if isinstance(v, float):
        return format(v, ".18g")
    return str(v)


def vdf_scalar(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    text = scalar_text(v)
    return "" if text is None else vdf_escape(text)


def vdf_lines(key, v, depth, out):
    t = "\t" * depth
    if isinstance(v, (dict, list)):
        children = v.items() if isinstance(v, dict) else enumerate(v)
        out.append(f'{t}"{key}"\n{t}{{\n')
        if not v:
            out.append("\n")
        for k, c in children:
            vdf_lines(k, c, depth + 1, out)
        out.append(f"{t}}}\n")
    else:
        out.append(f'{t}"{key}"\t"{vdf_scalar(v)}"\n')


def to_vdf(doc):
    out = []
    for k, v in doc.items():
        vdf_lines(k, v, 0, out)
    return "".join(out)


def xml_lines(tag, v, depth, out):
    t = "\t" * depth
    if isinstance(v, list) and not v:
        out.append(f"{t}<{tag}></{tag}>\n")
    elif isinstance(v, list):
        out.append(f"{t}<{tag}>\n")
        for c in v:
            xml_lines(XML_ITEM_NAMES.get(tag, "item"), c, depth + 1, out)
        out.append(f"{t}</{tag}>\n")
    elif isinstance(v, dict):
        out.append(f"{t}<{tag}>\n")
        for k, c in v.items():
            xml_lines(k, c, depth + 1, out)
        out.append(f"{t}</{tag}>\n")
    else:
        if isinstance(v, bool):
            text = "true" if v else "false"
        else:
            text = xml_escape(scalar_text(v) if v is not None else "null", {"'": "&apos;", '"': "&quot;"})
        out.append(f"{t}<{tag}>{text}</{tag}>\n")


def to_xml(doc):
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE result>\n']
    xml_lines("result", doc["result"], 0, out)
    return "".join(out)


CONVERTERS = {"json": to_json, "vdf": to_vdf, "xml": to_xml}


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def write_all(out, name, doc, language=None):
    """Write one downloaded document in every format."""
    for fmt, convert in CONVERTERS.items():
        if language:
            path = f"{out}/localized/{name}_{language}.{fmt}"
        else:
            path = f"{out}/{name}.{fmt}"
        write(path, convert(doc))


def main(out):
    items = fetch_items()
    write_all(out, "item_schema", items)
    write_all(out, "schema_overview", query_json("GetSchemaOverview"))
    for lang in LANGUAGES:
        write_all(out, "item_schema", fetch_items(lang), lang)
        write_all(out, "schema_overview", query_json("GetSchemaOverview", lang), lang)
        print(f"done {lang}")

    url = items["result"].get("items_game_url")
    if url:
        write(f"{out}/items_game.vdf", get(url))


if __name__ == "__main__":
    main(sys.argv[1])
