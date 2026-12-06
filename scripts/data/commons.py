"""Wikimedia Commons helpers: search files, read license metadata, download scaled copies.

Usage:
    uv run --group data python scripts/data/commons.py search "pad-mounted transformer" [n]
    uv run --group data python scripts/data/commons.py info "File:Example.jpg"

Only CC BY, CC BY-SA, CC0 and public-domain files are accepted by `fetch()`.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import requests

API = "https://commons.wikimedia.org/w/api.php"
UA = "StrataDataBuilder/0.1 (student hackathon dataset builder; https://commons.wikimedia.org/wiki/Commons:API)"
S = requests.Session()
S.headers["User-Agent"] = UA

OK_LICENSES = re.compile(r"^(cc[- ]by(-sa)?[- ]?\d|cc-by|cc-by-sa|cc0|public domain|pd)", re.I)


def _get(params: dict) -> dict:
    params = {"format": "json", "formatversion": "2", **params}
    for attempt in range(4):
        r = S.get(API, params=params, timeout=30)
        if r.status_code == 200:
            return r.json()
        time.sleep(2 + 3 * attempt)
    r.raise_for_status()
    return {}


def search(q: str, n: int = 15) -> list[str]:
    d = _get({"action": "query", "list": "search", "srnamespace": 6, "srlimit": n, "srsearch": q})
    return [x["title"] for x in d["query"]["search"]]


def info(titles: list[str], width: int = 1600) -> list[dict]:
    d = _get({
        "action": "query", "titles": "|".join(titles), "prop": "imageinfo",
        "iiprop": "url|extmetadata|size|mime", "iiurlwidth": width,
    })
    out = []
    for p in d["query"]["pages"]:
        if "imageinfo" not in p:
            continue
        ii = p["imageinfo"][0]
        md = ii.get("extmetadata", {})
        g = lambda k: re.sub(r"<[^>]+>", "", md.get(k, {}).get("value", "")).strip()
        out.append({
            "title": p["title"],
            "page_url": ii.get("descriptionurl"),
            "thumb_url": ii.get("thumburl") or ii.get("url"),
            "orig_url": ii.get("url"),
            "width": ii.get("width"), "height": ii.get("height"), "mime": ii.get("mime"),
            "author": g("Artist"), "license": g("LicenseShortName"), "license_url": g("LicenseUrl"),
            "description": g("ImageDescription")[:200],
        })
    return out


def license_ok(lic: str) -> bool:
    return bool(OK_LICENSES.match(lic.strip()))


def fetch(title: str, dest: Path, width: int = 1600) -> dict:
    meta = info([title], width)[0]
    if not license_ok(meta["license"]):
        raise ValueError(f"license not allowed: {title} -> {meta['license']}")
    if not dest.exists():
        for attempt in range(4):
            r = S.get(meta["thumb_url"], timeout=60)
            if r.status_code == 200:
                dest.write_bytes(r.content)
                break
            time.sleep(3 + 4 * attempt)
        else:
            r.raise_for_status()
        time.sleep(1.0)
    return meta


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "search":
        n = int(sys.argv[3]) if len(sys.argv) > 3 else 15
        titles = search(sys.argv[2], n)
        for m in info(titles, 320) if titles else []:
            print(f"{m['license']:<14} {m['width']}x{m['height']}  {m['title']}  | {m['author'][:30]} | {m['description'][:90]}")
    elif cmd == "info":
        print(json.dumps(info(sys.argv[2:]), indent=1))
