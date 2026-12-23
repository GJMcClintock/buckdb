#!/usr/bin/env python
"""Generate small .duckdb fixtures for the prototype reader.

Run with each duckdb-python interpreter:
  /home/garrett/workspace/goose/.venv-gt/bin/python gen_fixtures.py   # duckdb 1.4.0
  /home/garrett/workspace/cfbdlt/.venv/bin/python gen_fixtures.py     # duckdb 1.5.5
Fixtures land in tests/duckdb_proto/fixtures/<name>_<tag>.duckdb.

BLOCK_SIZE=16384 (the minimum) keeps each fixture under 50 KiB (44 KiB:
three 4 KiB headers + two 16 KiB blocks).  force_compression='uncompressed'
bypasses the default RLE/bitpacking/FSST selection.
"""
import os
import sys

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures")
os.makedirs(FIX, exist_ok=True)
ver = duckdb.__version__
tag = "140" if ver.startswith("1.4") else ("155" if ver.startswith("1.5") else ver.replace(".", ""))
ALIAS = "fx"


def make(name, setup, force=None):
    path = os.path.join(FIX, f"{name}_{tag}.duckdb")
    if os.path.exists(path):
        os.remove(path)
    con = duckdb.connect()
    if force:
        con.execute(f"SET force_compression='{force}'")
    con.execute(f"ATTACH '{path}' AS {ALIAS} (BLOCK_SIZE 16384)")
    con.execute(f"USE {ALIAS}")
    con.execute(setup)
    con.execute("CHECKPOINT")
    con.close()
    print(f"{os.path.basename(path)}: {os.path.getsize(path)} bytes")
    return path


# 1. Basic types: INTEGER, VARCHAR, DOUBLE; 3 rows with a NULL. Default compression.
make("basic", """
CREATE TABLE t(a INTEGER, b VARCHAR, c DOUBLE);
INSERT INTO t VALUES (1, 'one', 1.5), (2, NULL, -2.25), (3, 'three', 3.125);
""")

# 2. Same, forcing the uncompressed compression function.
make("uncompressed", """
CREATE TABLE t(a INTEGER, b VARCHAR, c DOUBLE);
INSERT INTO t VALUES (1, 'one', 1.5), (2, NULL, -2.25), (3, 'three', 3.125);
""", force="uncompressed")

# 3. All-constant columns (rows all equal) to exercise COMPRESSION_CONSTANT.
make("constant", """
CREATE TABLE k(a INTEGER, b INTEGER);
INSERT INTO k VALUES (7, 42), (7, 42), (7, 42);
""", force="uncompressed")

# 4. Type zoo, uncompressed: boolean/int16/date/timestamp/decimal (+NULL row).
#    Kept to 5 columns so the per-column HLL distinct stats fit in one 16 KiB
#    metadata block and the fixture stays under 50 KiB.
make("types", """
CREATE TABLE ty(bo BOOLEAN, si SMALLINT, dt DATE, ts TIMESTAMP, dec DECIMAL(10,2));
INSERT INTO ty VALUES
  (true, 2, DATE '2020-01-02', TIMESTAMP '2020-01-02 03:04:05.123456', 12.34),
  (NULL, NULL, NULL, NULL, NULL);
""", force="uncompressed")
