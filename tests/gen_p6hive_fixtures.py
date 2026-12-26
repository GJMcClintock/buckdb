#!/usr/bin/env python
"""Generate the P6 hive-partitioned read fixtures under tests/fixtures/p6hive/.

Run with the 2.0.1 oracle:
  /home/garrett/.venvs/duckdb-2.0/bin/python tests/gen_p6hive_fixtures.py

Deterministic content: fixed schema/rows, parquet written by DuckDB 2.0.1,
CSV/JSON text written verbatim. Tests in cases_p6_hive.py and
storage/hive_tests.blood read these files by relative path.
"""
import os
import shutil

import duckdb

assert duckdb.__version__ == "2.0.1", f"need duckdb 2.0.1, got {duckdb.__version__}"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
REL = "tests/fixtures/p6hive"
if os.path.isdir(REL):
    shutil.rmtree(REL)
os.makedirs(REL)

con = duckdb.connect()

PARQUET = [
    ("pq/region=east/year=2024/data_0.parquet", "SELECT 1 AS id, 'a' AS v"),
    ("pq/region=west/year=2025/data_0.parquet", "SELECT 2 AS id, 'b' AS v"),
    ("pq1/region=east/data_0.parquet", "SELECT 1 AS id"),
    ("pq1/region=west/data_0.parquet", "SELECT 2 AS id"),
    ("plain/a.parquet", "SELECT 1 AS id, 'x' AS v"),
    ("plain/b.parquet", "SELECT 2 AS id, 'y' AS v"),
    ("deep/a=1/b=2/c=3/data_0.parquet", "SELECT 9 AS id"),
    ("zstar/top.parquet", "SELECT 1 AS id, 't' AS v"),
    ("zstar/nested/bottom.parquet", "SELECT 2 AS id, 'b' AS v"),
    ("mixauto/plain.parquet", "SELECT 1 AS id, 'p' AS v"),
    ("mixauto/k=1/hive.parquet", "SELECT 2 AS id, 'h' AS v"),
    ("dt/k=2024-01-02T03:04:05/data_0.parquet", "SELECT 1 AS id"),
    ("tm/k=03:04:05/data_0.parquet", "SELECT 2 AS id"),
    ("two/k=2024-01-02/data_0.parquet", "SELECT 1 AS id"),
    ("two/k=2024-01-02T03:04:05/data_0.parquet", "SELECT 2 AS id"),
    ("sortz/z=1/a=2/data_0.parquet", "SELECT 1 AS id"),
    ("sortm/m=1/b=2/z=3/data_0.parquet", "SELECT 2 AS id"),
    ("odd/k=42/data_0.parquet", "SELECT 1 AS id"),
    ("odd/k=007/data_0.parquet", "SELECT 2 AS id"),
    ("odd/k=-7/data_0.parquet", "SELECT 3 AS id"),
    ("odd/k=2024-01-02/data_0.parquet", "SELECT 4 AS id"),
    ("odd/k=abc/data_0.parquet", "SELECT 5 AS id"),
    ("odd/k=__HIVE_DEFAULT_PARTITION__/data_0.parquet", "SELECT 6 AS id"),
    ("pct/k=a%20b/data_0.parquet", "SELECT 1 AS id"),
    ("mix/a=1/b=2/data_0.parquet", "SELECT 1 AS id"),
    ("mix/a=3/c=4/data_0.parquet", "SELECT 2 AS id"),
    ("conf/k=1/data_0.parquet", "SELECT 1 AS id"),
    ("conf/k=hello/data_0.parquet", "SELECT 2 AS id"),
    ("coll/id=2/data_0.parquet", "SELECT 1 AS id, 'v1' AS v"),
    ("fncol/filename=1/data_0.parquet", "SELECT 1 AS id"),
    ("dup/a=1/a=2/data_0.parquet", "SELECT 1 AS id"),
    ("readext/parquetdir/a.parquet", "SELECT 1 AS id"),
    ("readext/parquetdir/b.parquet", "SELECT 2 AS id"),
    ("readext/csvdir/b.parquet", "SELECT 5 AS id"),
    ("readext/nesteddir/top.parquet", "SELECT 10 AS id"),
    ("readext/nesteddir/sub/nested.parquet", "SELECT 11 AS id"),
    ("readext/upperdir/a.parquet", "SELECT 1 AS id"),
    ("readext/upperdir/b.PARQUET", "SELECT 2 AS id"),
    ("readext/globmix/a.parquet", "SELECT 1 AS id"),
]
for rel, q in PARQUET:
    p = os.path.join(REL, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    con.sql(f"COPY ({q}) TO '{p}' (FORMAT parquet)")

TEXT = [
    ("csv/region=east/year=2024/data_0.csv", "id,v\n1,a\n"),
    ("csv/region=west/year=2025/data_0.csv", "id,v\n2,b\n"),
    ("json/region=east/data_0.json", '{"id":1}\n{"id":3}\n'),
    ("json/region=west/data_0.json", '{"id":2}\n'),
    ("jarr/region=east/data_0.json", '[{"id":1}]'),
    ("jarr/region=west/data_0.json", '[{"id":2}]'),
    ("readext/parquetdir/c.csv", "id\n9\n"),
    ("readext/parquetdir/notes.txt", "notes\n"),
    ("readext/parquetdir/d.json", '{"id":7}\n'),
    ("readext/parquetdir/_SUCCESS", ""),
    ("readext/parquetdir/.DS_Store", "x"),
    ("readext/jsondir/a.json", '{"id":1}\n'),
    ("readext/jsondir/b.ndjson", '{"id":2}\n'),
    ("readext/jsondir/c.txt", '{"id":3}\n'),
    ("readext/csvdir/a.csv", "id\n1\n"),
    ("readext/csvdir/c.txt", "id\n6\n"),
    ("readext/jsononly/a.json", '{"id":1}\n'),
    ("readext/ndjsononly/b.ndjson", '{"id":2}\n'),
    ("readext/nesteddir/sub/skip.csv", "id\n12\n"),
    ("readext/globmix/notes.txt", "notes\n"),
]
for rel, text in TEXT:
    p = os.path.join(REL, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", newline="") as f:
        f.write(text)

print(f"wrote {len(PARQUET) + len(TEXT)} fixture files under {REL}")
