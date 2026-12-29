#!/usr/bin/env python3
"""Writes the BuckDB / bux brand assets under brand/.

Run from the repo root: python3 brand/generate.py
The mark geometry lives in build/icon.py.
"""
import base64
import os
import re
import sys
from xml.etree import ElementTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAND = os.path.join(ROOT, "brand")
sys.path.insert(0, os.path.join(ROOT, "build"))
import icon  # noqa: E402


def inline_html(path):
    """Embed local SVG/PNG assets as data URIs so the kit works standalone."""
    html = open(path).read()

    def tag(match):
        tag = match.group(0)
        asset = re.search(r'data-asset="([^"]+)"', tag)
        if not asset:
            return tag
        name = asset.group(1)
        mime = "image/png" if name.endswith(".png") else "image/svg+xml"
        data = base64.b64encode(
            open(os.path.join(BRAND, name), "rb").read()
        ).decode("ascii")
        uri = f"data:{mime};base64,{data}"
        return re.sub(r'src="[^"]*"', f'src="{uri}"', tag, count=1)

    open(path, "w").write(re.sub(r"<img\b[^>]*>", tag, html))


def main():
    os.makedirs(BRAND, exist_ok=True)
    files = {
        "logo-mark.svg": icon.svg(False, 1024, "light", "buckdb"),
        "logo-mark-dark.svg": icon.svg(False, 1024, "dark", "buckdb"),
        "logo-mark-mono.svg": icon.svg(False, 1024, "mono", "buckdb"),
        "logo-icon.svg": icon.svg(True, 1024, "light", "buckdb"),
        "wordmark-buckdb.svg": icon.wordmark("buckdb"),
        "wordmark-buckdb-dark.svg": icon.wordmark("buckdb", dark=True),
        "wordmark-bux.svg": icon.wordmark("bux"),
        "wordmark-bux-dark.svg": icon.wordmark("bux", dark=True),
    }
    for name, text in files.items():
        ElementTree.fromstring(text)
        with open(os.path.join(BRAND, name), "w") as f:
            f.write(text)
    icon.png(os.path.join(BRAND, "logo-mark.png"), files["logo-mark.svg"])
    icon.png(os.path.join(BRAND, "banner-buckdb.png"), icon.banner(
        "BuckDB",
        "DuckDB-compatible SQL engine",
        "Query Parquet, CSV and .duckdb files locally.",
    ))
    inline_html(os.path.join(BRAND, "brand-kit.html"))
    print("wrote brand assets")


if __name__ == "__main__":
    main()
