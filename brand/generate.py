#!/usr/bin/env python3
"""Writes the BuckDB / bux brand assets under brand/.

Run from the repo root: python3 brand/generate.py
The mark geometry lives in build/icon.py.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAND = os.path.join(ROOT, "brand")
sys.path.insert(0, os.path.join(ROOT, "build"))
import icon  # noqa: E402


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
        with open(os.path.join(BRAND, name), "w") as f:
            f.write(text)
    icon.banner(
        "BuckDB",
        "DuckDB-compatible SQL engine",
        "Query Parquet, CSV and .duckdb files locally.",
    ).save(os.path.join(BRAND, "banner-buckdb.png"))
    print("wrote brand assets")


if __name__ == "__main__":
    main()
