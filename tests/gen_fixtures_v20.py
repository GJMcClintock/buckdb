#!/usr/bin/env python
"""Generate DuckDB 2.0.1 P0 fixtures into tests/fixtures/v20/ + MANIFEST.json.

Run with the 2.0.1 oracle:
  /home/garrett/.venvs/duckdb-2.0/bin/python tests/gen_fixtures_v20.py

Every fixture is generated, then read back twice from fresh connections and
compared; key values/types are asserted. Logical content is deterministic.
The .duckdb v2 file's bytes differ run-to-run (DuckDB randomizes its header),
so size is recorded but no file hash.

Arrow IPC needs pyarrow, which the 2.0.1 oracle venv does not have, and DuckDB
2.0.1 has no arrow extension (no read_arrow / COPY FORMAT arrow). sample.arrow
is therefore written and verified with pyarrow from a helper interpreter, and
the DuckDB read-back failure is recorded verbatim in MANIFEST.json.
"""
import datetime
import glob
import json
import os
import subprocess
import sys
from decimal import Decimal

import duckdb

VERSION = "2.0.1"
assert duckdb.__version__ == VERSION, f"need duckdb {VERSION}, got {duckdb.__version__}"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
REL = "tests/fixtures/v20"
os.makedirs(os.path.join(ROOT, REL), exist_ok=True)

COLLATION_WORDS = [
    "Ångström", "ångström", "apple", "Apple", "Äpfel", "äpfel",
    "banana", "Banana", "café", "Cafe", "Zebra", "zebra", "İstanbul", "istanbul",
]
JSON_TEXT = """[
  {"id": 1, "name": "alpha", "active": true, "score": 1.5, "tags": ["x", "y"], "meta": {"k": 1}},
  {"id": 2, "name": "béta", "active": false, "score": null, "tags": [], "meta": null}
]
"""
NDJSON_TEXT = """{"id": 1, "name": "alpha", "active": true, "score": 1.5, "tags": ["x", "y"]}
{"id": 2, "name": "béta", "active": false, "score": null, "tags": []}
"""
ARROW_SCRIPT = """
import json, sys
import pyarrow as pa
import pyarrow.ipc as ipc
path = sys.argv[1]
table = pa.table({
    "id": pa.array([1, 2, 3], type=pa.int32()),
    "name": pa.array(["alpha", "béta", None], type=pa.string()),
    "score": pa.array([1.5, None, -2.25], type=pa.float64()),
    "active": pa.array([True, False, True], type=pa.bool_()),
})
with pa.OSFile(path, "wb") as sink:
    with ipc.new_file(sink, table.schema) as writer:
        writer.write_table(table)
with ipc.open_file(path) as reader:
    t = reader.read_all()
print(json.dumps({"pyarrow_version": pa.__version__,
                  "schema": [[f.name, str(f.type)] for f in t.schema],
                  "rows": t.to_pylist()}))
"""


def assert_eq(got, want):
    if got != want:
        raise AssertionError(f"{got!r} != {want!r}")
    return True


def canon(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    if isinstance(v, dict):
        return {str(k): canon(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [canon(x) for x in v]
    return v


def connect(path=None, read_only=False):
    con = duckdb.connect(path or ":memory:", read_only=read_only)
    con.execute("SET TimeZone='UTC'")
    return con


def probe_fresh(opener, sql):
    con = opener()
    try:
        return [canon(r) for r in con.execute(sql).fetchall()]
    finally:
        con.close()


def fixture_path(name):
    p = os.path.join(ROOT, REL, name)
    if os.path.exists(p):
        os.remove(p)
    return p


fixtures = []


def record(name, generating_statements, probe_query, expected, readback=None, **extra):
    """Compare two fresh read-backs, assert against expected, append manifest entry."""
    if readback is None:
        readback = probe_fresh(lambda: connect(), probe_query)
    assert expected == readback, f"{name}: expected != readback\n{expected}\n{readback}"
    entry = {
        "file": f"{REL}/{name}",
        "duckdb_version": VERSION,
        "size_bytes": os.path.getsize(os.path.join(ROOT, REL, name)),
        "generating_statements": generating_statements,
        "probe_query": probe_query,
        "expected_output": expected,
        "readback_rows": readback,
        "readback_verified": True,
    }
    entry.update(extra)
    fixtures.append(entry)


def verify_sql(name, probe_sql, check):
    """Two independent fresh-connection probes must agree; check() asserts semantics."""
    a = probe_fresh(lambda: connect(), probe_sql)
    b = probe_fresh(lambda: connect(), probe_sql)
    assert a == b, f"{name}: fresh probes disagree"
    check(a)
    return a


# 1. .duckdb v2 database written by 2.0.1 -----------------------------------
db_name = "duckdb2_v2.duckdb"
db_path = fixture_path(db_name)
db_gen = [
    f"ATTACH '{REL}/{db_name}' AS fx (BLOCK_SIZE 16384);",
    "USE fx;",
    "CREATE TABLE items(id INTEGER, name VARCHAR, price DECIMAL(10,2));",
    "INSERT INTO items VALUES (1,'alpha',12.34),(2,'beta',56.78),(3,'gamma',NULL);",
    "CREATE VIEW items_v AS SELECT id, name FROM items WHERE id <= 2;",
    "CREATE SEQUENCE item_seq START 10 INCREMENT 2;",
    "CHECKPOINT;",
]
con = connect()
for s in db_gen:
    con.execute(s)
con.close()
with open(db_path, "rb") as f:
    header = f.read(16)
assert header[8:12] == b"DUCK", f"bad magic {header[8:12]!r}"
assert int.from_bytes(header[12:16], "little") == 999, f"bad version {header[12:16]!r}"
db_probe = """
SELECT 'row' AS kind, CAST(id AS VARCHAR) AS k, name AS v, CAST(price AS VARCHAR) AS extra FROM items
UNION ALL SELECT 'view', CAST(id AS VARCHAR), name, NULL FROM items_v
UNION ALL SELECT 'sequence', sequence_name,
             CAST(start_value AS VARCHAR) || '/' || CAST(increment_by AS VARCHAR) || '/' || CAST(cycle AS VARCHAR), NULL
  FROM duckdb_sequences()
ORDER BY kind, k
""".strip()


def db_open():
    return connect(f"{REL}/{db_name}", read_only=True)


db_expected = probe_fresh(db_open, db_probe)
db_readback = probe_fresh(db_open, db_probe)
assert db_expected == db_readback
assert db_readback == [
    ["row", "1", "alpha", "12.34"],
    ["row", "2", "beta", "56.78"],
    ["row", "3", "gamma", None],
    ["sequence", "item_seq", "10/2/false", None],
    ["view", "1", "alpha", None],
    ["view", "2", "beta", None],
], db_readback
record(db_name, db_gen, db_probe, db_expected, db_readback,
       probe_connection=f"duckdb.connect('{REL}/{db_name}', read_only=True)",
       header_check={"magic": "DUCK", "magic_offset": 8, "header_version": 999,
                     "version_offset": 12, "version_endian": "little"},
       notes="DuckDB 2.0.1 v2 format; BLOCK_SIZE 16384 keeps the file small. "
             "File bytes are not byte-reproducible across runs (randomized header); "
             "schema/rows are deterministic.")

# 2. DECIMAL(20,2) parquet --------------------------------------------------
dec_name = "decimal20.parquet"
fixture_path(dec_name)
dec_gen = [f"""COPY (
  SELECT * FROM (VALUES
    (1, CAST('123456789012345678.90' AS DECIMAL(20,2))),
    (2, CAST('-987654321098765432.10' AS DECIMAL(20,2))),
    (3, CAST('0.01' AS DECIMAL(20,2))),
    (4, NULL::DECIMAL(20,2))
  ) t(id, amount)
) TO '{REL}/{dec_name}' (FORMAT parquet);"""]
con = connect()
con.execute(dec_gen[0])
con.close()
dec_probe = (f"SELECT id, amount, typeof(amount) AS ty "
             f"FROM read_parquet('{REL}/{dec_name}') ORDER BY id")
dec_check = lambda r: (
    assert_eq([x[1] for x in r], ["123456789012345678.90", "-987654321098765432.10", "0.01", None])
    or assert_eq([x[2] for x in r], ["DECIMAL(20,2)"] * 4))
dec_expected = verify_sql(dec_name, dec_probe, dec_check)
record(dec_name, dec_gen, dec_probe, dec_expected,
       notes="DECIMAL(20,2): 18 integer digits (>18 total digits); null row included.")

# 3. Temporal nanosecond parquet --------------------------------------------
tmp_name = "temporal_ns.parquet"
fixture_path(tmp_name)
tmp_gen = [f"""COPY (
  SELECT * FROM (VALUES
    (1, TIME_NS '12:34:56.123456789',
        TIMESTAMP_NS '2024-02-29 23:59:59.123456789',
        TIMESTAMP_S '2024-02-29 23:59:59',
        TIMESTAMP_MS '2024-02-29 23:59:59.123',
        TIMESTAMPTZ '2024-02-29 23:59:59.123456+00'),
    (2, TIME_NS '00:00:00',
        TIMESTAMP_NS '1970-01-01 00:00:00',
        TIMESTAMP_S '1970-01-01 00:00:00',
        TIMESTAMP_MS '1970-01-01 00:00:00',
        TIMESTAMPTZ '1970-01-01 00:00:00+00'),
    (3, NULL, NULL, NULL, NULL, NULL)
  ) t(id, t_ns, ts_ns, ts_s, ts_ms, tstz)
) TO '{REL}/{tmp_name}' (FORMAT parquet);"""]
con = connect()
con.execute(tmp_gen[0])
con.close()
tmp_probe = (f"""SELECT id, CAST(t_ns AS VARCHAR) AS t_ns, CAST(ts_ns AS VARCHAR) AS ts_ns,
       CAST(ts_s AS VARCHAR) AS ts_s, CAST(ts_ms AS VARCHAR) AS ts_ms,
       CAST(tstz AS VARCHAR) AS tstz,
       typeof(t_ns) AS ty_t_ns, typeof(ts_ns) AS ty_ts_ns, typeof(ts_s) AS ty_ts_s,
       typeof(ts_ms) AS ty_ts_ms, typeof(tstz) AS ty_tstz
FROM read_parquet('{REL}/{tmp_name}') ORDER BY id""")
tmp_check = lambda r: (
    assert_eq(r[0][1:6], ["12:34:56.123456789", "2024-02-29 23:59:59.123456789",
                          "2024-02-29 23:59:59", "2024-02-29 23:59:59.123",
                          "2024-02-29 23:59:59.123456+00"])
    or assert_eq(r[0][6:], ["TIME_NS", "TIMESTAMP_NS", "TIMESTAMP", "TIMESTAMP",
                            "TIMESTAMP WITH TIME ZONE"])
    or assert_eq(r[2], [3, None, None, None, None, None, "TIME_NS", "TIMESTAMP_NS",
                        "TIMESTAMP", "TIMESTAMP", "TIMESTAMP WITH TIME ZONE"]))
tmp_expected = verify_sql(tmp_name, tmp_probe, tmp_check)
record(tmp_name, tmp_gen, tmp_probe, tmp_expected,
       notes="TimeZone=UTC. Parquet keeps TIME_NS/TIMESTAMP_NS values at "
             "nanosecond precision (CAST AS VARCHAR); TIMESTAMP_S/MS read back as "
             "TIMESTAMP (microsecond) with values intact. Python's fetchall truncates "
             "ns, hence the VARCHAR casts in the probe.")

# 4. Nested LIST/STRUCT/MAP parquet -----------------------------------------
nest_name = "nested.parquet"
fixture_path(nest_name)
nest_gen = [f"""COPY (
  SELECT * FROM (VALUES
    (1, [1,2,3]::INTEGER[], {{'a': 1, 'b': 'x'}}, MAP {{'k1': 1, 'k2': 2}}),
    (2, []::INTEGER[], {{'a': NULL, 'b': NULL}}, MAP {{}}),
    (3, NULL::INTEGER[], NULL::STRUCT(a INTEGER, b VARCHAR), NULL::MAP(VARCHAR, INTEGER)),
    (4, [4,NULL,6]::INTEGER[], {{'a': 4, 'b': NULL}}, MAP {{'k3': NULL::INTEGER}})
  ) t(id, lst, st, mp)
) TO '{REL}/{nest_name}' (FORMAT parquet);"""]
con = connect()
con.execute(nest_gen[0])
con.close()
nest_probe = f"SELECT id, lst, st, mp FROM read_parquet('{REL}/{nest_name}') ORDER BY id"
nest_check = lambda r: (
    assert_eq(r[1], [2, [], {"a": None, "b": None}, {}])
    or assert_eq(r[2], [3, None, None, None])
    or assert_eq(r[3], [4, [4, None, 6], {"a": 4, "b": None}, {"k3": None}]))
nest_expected = verify_sql(nest_name, nest_probe, nest_check)
record(nest_name, nest_gen, nest_probe, nest_expected,
       notes="LIST<INTEGER>, STRUCT(a INTEGER, b VARCHAR), MAP(VARCHAR, INTEGER); "
             "empty and NULL values for each nested type, NULL element/value included.")

# 5. VARIANT parquet --------------------------------------------------------
var_name = "variant.parquet"
fixture_path(var_name)
var_gen = [f"""COPY (
  SELECT * FROM (VALUES
    (1, 42::VARIANT),
    (2, 'hello'::VARIANT),
    (3, NULL::VARIANT),
    (4, {{'a': 1, 'b': [true, null]}}::VARIANT)
  ) t(id, v)
) TO '{REL}/{var_name}' (FORMAT parquet);"""]
con = connect()
con.execute(var_gen[0])
con.close()
var_probe = f"SELECT id, v, typeof(v) AS ty FROM read_parquet('{REL}/{var_name}') ORDER BY id"
var_check = lambda r: (
    assert_eq([x[2] for x in r], ["VARIANT"] * 4)
    or assert_eq(r[0], [1, 42, "VARIANT"])
    or assert_eq(r[3], [4, {"a": 1, "b": [True, None]}, "VARIANT"]))
var_expected = verify_sql(var_name, var_probe, var_check)
record(var_name, var_gen, var_probe, var_expected,
       notes="VARIANT column (scalar, string, NULL, nested struct/list) round-trips "
             "through parquet in DuckDB 2.0.1 with logical type VARIANT.")

# 6. JSON / NDJSON ----------------------------------------------------------
with open(os.path.join(ROOT, REL, "sample.json"), "w", encoding="utf-8", newline="\n") as f:
    f.write(JSON_TEXT)
with open(os.path.join(ROOT, REL, "sample.ndjson"), "w", encoding="utf-8", newline="\n") as f:
    f.write(NDJSON_TEXT)
json_probe = (f"SELECT id, name, active, score, tags, meta "
              f"FROM read_json_auto('{REL}/sample.json') ORDER BY id")
json_check = lambda r: assert_eq(r[1], [2, "béta", False, None, [], None])
json_expected = verify_sql("sample.json", json_probe, json_check)
record("sample.json", ["-- literal UTF-8 text, byte-exact:", JSON_TEXT], json_probe,
       json_expected, notes="JSON array read via read_json_auto (STRUCT meta, VARCHAR[] tags).")

ndjson_probe = (f"SELECT id, name, active, score, tags "
                f"FROM read_ndjson_auto('{REL}/sample.ndjson') ORDER BY id")
ndjson_check = lambda r: assert_eq(r[1], [2, "béta", False, None, []])
ndjson_expected = verify_sql("sample.ndjson", ndjson_probe, ndjson_check)
record("sample.ndjson", ["-- literal UTF-8 text, byte-exact:", NDJSON_TEXT], ndjson_probe,
       ndjson_expected, notes="NDJSON (one object per line) read via read_ndjson_auto.")

# 6b. P6 JSON/NDJSON reader fixtures (storage/json_reader.blood) -------------
P6_JSON_ARRAY = """[
  {"id": 1, "name": "alpha", "ok": true, "val": 1, "f": 1.5, "big": 18446744073709551615, "d": "2024-01-02", "t": "12:34:56.123456", "ts": "2024-01-02 03:04:05", "tz": "2024-01-02T03:04:05+02:00", "u": "550e8400-e29b-41d4-a716-446655440000", "tags": ["x", null, "y"], "nested": {"a": 1, "b": {"c": 2}}, "objs": [{"k": 1}, {"k": 2}], "mixed": 1, "junk": null},
  {"id": 2, "name": "béta", "ok": false, "val": 2.5, "f": null, "big": 7, "d": null, "t": null, "ts": null, "tz": null, "u": null, "tags": [], "nested": {"a": 3}, "objs": [], "mixed": "s", "extra": 9}
]
"""
P6_JSON_NDJSON = """{"id": 1, "name": "alpha", "tags": ["a"]}

{"id": 2, "name": "beta", "tags": []}
"""
P6_JSON_PRIMS = "[1, 2.5, \"x\"]\n"
P6_JSON_BOOLS = "[true, false, null]\n"
P6_JSON_SINGLE = "{\"key\": \"value\", \"n\": 42}\n"
P6_JSON_MAP = "[{\"m\": {\"\": 1, \"a\": 2}}, {\"m\": {\"\": 3, \"a\": 4}}]\n"
P6_JSON_RAW = """[
  {"a": 1},
  {"a": 2}
]
"""
P6_JSON_STR_UNIFY = """[
  {"id": 1, "d_s": "2024-01-02", "d_u": "2024-01-02", "d_t": "2024-01-02", "ts_tz": "2024-01-02T03:04:05+02:00", "d_ts": "2024-01-02", "t_s": "12:34:56", "u_s": "550e8400-e29b-41d4-a716-446655440000"},
  {"id": 2, "d_s": "foo", "d_u": "550e8400-e29b-41d4-a716-446655440000", "d_t": "12:34:56", "ts_tz": "2024-01-02T03:04:05", "d_ts": "2024-01-02T03:04:05", "t_s": "foo", "u_s": "foo"}
]
"""
P6_JSON_TEMPORAL = """[
  {"id": 1, "d": "2024-1-2", "t": "1:2:3", "ts": "2024-1-2 3:4:5", "t24": "24:00:00", "t24f": "24:00:00.000000", "tsfrac": "2024-01-02 03:04:05.1234567", "tz_z": "2024-01-02T03:04:05z", "tz_short": "2024-01-02T03:04:05+02", "tz_compact": "2024-01-02T03:04:05+0200", "t9": "12:34:56.123456789"}
]
"""
P6_JSON_UUID = """[
  {"id": 1, "canon": "550E8400-E29B-41D4-A716-446655440000", "lower": "550e8400-e29b-41d4-a716-446655440000", "hex32": "550e8400e29b41d4a716446655440000", "braced": "{550e8400-e29b-41d4-a716-446655440000}", "short": "550e8400-e29b-41d4-a716-44665544000", "wrong": "550e-8400-e29b-41d4-a716446655440000"}
]
"""
P6_JSON_EMPTY_MAP = """[{"m": {}}, {"m": {"": 1}}]
"""
P6_JSON_EMPTY_MAP_TOP = """[{}, {"": 1}]
"""
P6_JSON_SPECIAL_DOUBLES = """[
  {"id": 1, "nan": NaN, "nan_l": nan, "inf": Infinity, "ninf": -Infinity, "jnan": NaN, "jinf": Infinity},
  {"id": 2, "nan": 1.5, "nan_l": 2.5, "inf": 3.5, "ninf": 4.5, "jnan": "s", "jinf": "t"}
]
"""
P6_JSON_STREAM_ADJACENT = """{"a": 1}{"a": 2}
"""
P6_JSON_TEXTS = [
    ("p6_json_array.json", P6_JSON_ARRAY),
    ("p6_json_ndjson.ndjson", P6_JSON_NDJSON),
    ("p6_json_primitives.json", P6_JSON_PRIMS),
    ("p6_json_bools.json", P6_JSON_BOOLS),
    ("p6_json_single.json", P6_JSON_SINGLE),
    ("p6_json_map.json", P6_JSON_MAP),
    ("p6_json_objects_raw.json", P6_JSON_RAW),
    ("p6_json_empty.json", ""),
    ("p6_json_str_unify.json", P6_JSON_STR_UNIFY),
    ("p6_json_temporal.json", P6_JSON_TEMPORAL),
    ("p6_json_uuid.json", P6_JSON_UUID),
    ("p6_json_empty_map.json", P6_JSON_EMPTY_MAP),
    ("p6_json_empty_map_top.json", P6_JSON_EMPTY_MAP_TOP),
    ("p6_json_special_doubles.json", P6_JSON_SPECIAL_DOUBLES),
    ("p6_json_stream_adjacent.json", P6_JSON_STREAM_ADJACENT),
]
for _p6j_name, _p6j_text in P6_JSON_TEXTS:
    with open(os.path.join(ROOT, REL, _p6j_name), "w", encoding="utf-8", newline="\n") as _f:
        _f.write(_p6j_text)

p6ja_probe = (f"SELECT id, name, ok, val, f, big, d, CAST(t AS VARCHAR) AS t, "
              f"CAST(ts AS VARCHAR) AS ts, CAST(tz AS VARCHAR) AS tz, "
              f"CAST(u AS VARCHAR) AS u, tags, nested, objs, mixed, junk, extra, "
              f"typeof(big) AS ty_big, typeof(tags) AS ty_tags, "
              f"typeof(nested) AS ty_nested, typeof(objs) AS ty_objs, "
              f"typeof(mixed) AS ty_mixed, typeof(junk) AS ty_junk "
              f"FROM read_json_auto('{REL}/p6_json_array.json') ORDER BY id")
p6ja_check = lambda r: (
    assert_eq(r[0][5], 18446744073709551615)
    or assert_eq(r[0][7:11], ["12:34:56.123456", "2024-01-02 03:04:05",
                              "2024-01-02 01:04:05+00",
                              "550e8400-e29b-41d4-a716-446655440000"])
    or assert_eq(r[0][11:16], [["x", None, "y"], {"a": 1, "b": {"c": 2}},
                               [{"k": 1}, {"k": 2}], "1", None])
    or assert_eq(r[1][12:17], [{"a": 3, "b": None}, [], "\"s\"", None, 9])
    or assert_eq([r[0][17], r[0][18], r[0][19], r[0][20], r[0][21], r[0][22]],
                 ["HUGEINT", "VARCHAR[]", "STRUCT(a BIGINT, b STRUCT(c BIGINT))",
                  "STRUCT(k BIGINT)[]", "JSON", "\"NULL\""]))
p6ja_expected = verify_sql("p6_json_array.json", p6ja_probe, p6ja_check)
record("p6_json_array.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_ARRAY],
       p6ja_probe, p6ja_expected,
       notes="P6 JSON array: BIGINT/DOUBLE/HUGEINT(u64 max)/BOOLEAN/DATE/TIME/"
             "TIMESTAMP/TIMESTAMPTZ/UUID/VARCHAR[]/nested STRUCT/STRUCT[]/JSON/NULL, "
             "missing key -> NULL, null list element.")

p6jn_probe = (f"SELECT id, name, tags, typeof(tags) AS ty "
              f"FROM read_json_auto('{REL}/p6_json_ndjson.ndjson') ORDER BY id")
p6jn_check = lambda r: assert_eq(r[1], [2, "beta", [], "VARCHAR[]"])
p6jn_expected = verify_sql("p6_json_ndjson.ndjson", p6jn_probe, p6jn_check)
record("p6_json_ndjson.ndjson", ["-- literal UTF-8 text, byte-exact:", P6_JSON_NDJSON],
       p6jn_probe, p6jn_expected,
       notes="NDJSON with a blank line; empty array merges with VARCHAR[] as VARCHAR[].")

p6jp_probe = f"SELECT json, typeof(json) AS ty FROM read_json_auto('{REL}/p6_json_primitives.json')"
p6jp_check = lambda r: assert_eq([x[0] for x in r], ["1", "2.5", "\"x\""])
p6jp_expected = verify_sql("p6_json_primitives.json", p6jp_probe, p6jp_check)
record("p6_json_primitives.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_PRIMS],
       p6jp_probe, p6jp_expected,
       notes="Primitive array with mixed number/string kinds -> single `json` JSON column "
             "with canonical text values.")

p6jb_probe = f"SELECT json, typeof(json) AS ty FROM read_json_auto('{REL}/p6_json_bools.json')"
p6jb_check = lambda r: assert_eq([x[0] for x in r], [True, False, None])
p6jb_expected = verify_sql("p6_json_bools.json", p6jb_probe, p6jb_check)
record("p6_json_bools.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_BOOLS],
       p6jb_probe, p6jb_expected,
       notes="Primitive boolean array (with null) -> `json` BOOLEAN column.")

p6js_probe = f"SELECT key, n, typeof(n) AS ty FROM read_json_auto('{REL}/p6_json_single.json')"
p6js_check = lambda r: assert_eq(r[0], ["value", 42, "BIGINT"])
p6js_expected = verify_sql("p6_json_single.json", p6js_probe, p6js_check)
record("p6_json_single.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_SINGLE],
       p6js_probe, p6js_expected,
       notes="Single top-level JSON object -> one row.")


p6jm_probe = f"SELECT m, typeof(m) AS ty FROM read_json_auto('{REL}/p6_json_map.json')"
p6jm_check = lambda r: (
    assert_eq(r[0][1], "MAP(VARCHAR, BIGINT)")
    or assert_eq(r[0][0], {"": 1, "a": 2})
    or assert_eq(r[1][0], {"": 3, "a": 4}))
p6jm_expected = verify_sql("p6_json_map.json", p6jm_probe, p6jm_check)
record("p6_json_map.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_MAP],
       p6jm_probe, p6jm_expected,
       notes="Empty-key objects infer MAP(VARCHAR, BIGINT) in DuckDB 2.0.1.")

p6jr_probe = f"SELECT json, typeof(json) AS ty FROM read_json_objects('{REL}/p6_json_objects_raw.json')"
p6jr_check = lambda r: assert_eq([x[0] for x in r], ["{\"a\": 1}", "{\"a\": 2}"])
p6jr_expected = verify_sql("p6_json_objects_raw.json", p6jr_probe, p6jr_check)
record("p6_json_objects_raw.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_RAW],
       p6jr_probe, p6jr_expected,
       notes="read_json_objects emits raw object text (spacing preserved) in a JSON column.")

p6jr_empty_con = connect()
p6jr_empty_cur = p6jr_empty_con.execute(
    f"SELECT * FROM read_json_auto('{REL}/p6_json_empty.json')")
p6jr_empty_rows = p6jr_empty_cur.fetchall()
p6jr_empty_schema = [[c[0], str(c[1])] for c in p6jr_empty_cur.description]
p6jr_empty_con.close()
assert p6jr_empty_rows == [] and p6jr_empty_schema == [["json", "JSON"]]
record("p6_json_empty.json", ["-- literal UTF-8 text, byte-exact:", ""],
       f"SELECT * FROM read_json_auto('{REL}/p6_json_empty.json')",
       [], schema=p6jr_empty_schema,
       notes="Empty file -> 0 rows, schema column `json` typed JSON.")

p6jsu_probe = (f"SELECT id, typeof(d_s) AS td_s, d_s, typeof(d_u) AS td_u, d_u, "
               f"typeof(d_t) AS td_t, d_t, typeof(ts_tz) AS tts_tz, ts_tz, "
               f"typeof(d_ts) AS td_ts, d_ts, typeof(t_s) AS tt_s, t_s, "
               f"typeof(u_s) AS tu_s, u_s "
               f"FROM read_json_auto('{REL}/p6_json_str_unify.json') ORDER BY id")
p6jsu_check = lambda r: (
    assert_eq([r[0][i] for i in (1, 3, 5, 7, 9, 11, 13)], ["VARCHAR"] * 7)
    or assert_eq(r[0][2], "2024-01-02")
    or assert_eq(r[1][8], "2024-01-02T03:04:05")
    or assert_eq(r[1][14], "foo"))
p6jsu_expected = verify_sql("p6_json_str_unify.json", p6jsu_probe, p6jsu_check)
record("p6_json_str_unify.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_STR_UNIFY],
       p6jsu_probe, p6jsu_expected,
       notes="Mixed string subtypes (DATE/UUID/TIME/TIMESTAMP/TIMESTAMPTZ + VARCHAR) "
             "unify to VARCHAR keeping raw JSON string values.")

p6jt_probe = (f"SELECT id, typeof(d) AS td, CAST(d AS VARCHAR) AS d, "
              f"typeof(t) AS tt, CAST(t AS VARCHAR) AS t, "
              f"typeof(ts) AS tts, CAST(ts AS VARCHAR) AS ts, "
              f"typeof(t24) AS t24ty, CAST(t24 AS VARCHAR) AS t24, "
              f"typeof(t24f) AS t24fty, CAST(t24f AS VARCHAR) AS t24f, "
              f"typeof(tsfrac) AS tsfracty, tsfrac, typeof(tz_z) AS tz_zty, tz_z, "
              f"typeof(tz_short) AS tz_st, CAST(tz_short AS VARCHAR) AS tz_s, "
              f"typeof(tz_compact) AS tz_ct, CAST(tz_compact AS VARCHAR) AS tz_c, "
              f"typeof(t9) AS t9ty, CAST(t9 AS VARCHAR) AS t9 "
              f"FROM read_json_auto('{REL}/p6_json_temporal.json') ORDER BY id")
p6jt_check = lambda r: (
    assert_eq([r[0][i] for i in (1, 3, 5, 7, 9, 11, 13, 15, 17, 19)],
              ["DATE", "TIME", "TIMESTAMP", "TIME", "TIME", "VARCHAR", "VARCHAR",
               "TIMESTAMP WITH TIME ZONE", "TIMESTAMP WITH TIME ZONE", "TIME"])
    or assert_eq([r[0][i] for i in (2, 4, 6, 8, 10, 12, 14, 16, 18, 20)],
                 ["2024-01-02", "01:02:03", "2024-01-02 03:04:05", "24:00:00",
                  "24:00:00", "2024-01-02 03:04:05.1234567",
                  "2024-01-02T03:04:05z", "2024-01-02 01:04:05+00",
                  "2024-01-02 01:04:05+00", "12:34:56.123456"]))
p6jt_expected = verify_sql("p6_json_temporal.json", p6jt_probe, p6jt_check)
record("p6_json_temporal.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_TEMPORAL],
       p6jt_probe, p6jt_expected,
       notes="Temporal 2.0.1 inference: non-padded date/time/timestamp, TIME 24:00:00 "
             "(.000000), timestamp >6 frac digits -> VARCHAR, lowercase z -> VARCHAR, "
             "+02/+0200 -> TIMESTAMPTZ, TIME with 9 frac digits truncates to micros.")

p6ju_probe = (f"SELECT id, typeof(canon) AS tc, CAST(canon AS VARCHAR) AS canon, "
              f"typeof(lower) AS tl, CAST(lower AS VARCHAR) AS lower, "
              f"typeof(hex32) AS th, hex32, typeof(braced) AS tb, braced, "
              f"typeof(short) AS tsh, short, typeof(wrong) AS tw, wrong "
              f"FROM read_json_auto('{REL}/p6_json_uuid.json') ORDER BY id")
p6ju_check = lambda r: (
    assert_eq([r[0][i] for i in (1, 3, 5, 7, 9, 11)],
              ["UUID", "UUID", "VARCHAR", "VARCHAR", "VARCHAR", "VARCHAR"])
    or assert_eq([r[0][i] for i in (2, 4, 6, 8, 10, 12)],
                 ["550e8400-e29b-41d4-a716-446655440000",
                  "550e8400-e29b-41d4-a716-446655440000",
                  "550e8400e29b41d4a716446655440000",
                  "{550e8400-e29b-41d4-a716-446655440000}",
                  "550e8400-e29b-41d4-a716-44665544000",
                  "550e-8400-e29b-41d4-a716446655440000"]))
p6ju_expected = verify_sql("p6_json_uuid.json", p6ju_probe, p6ju_check)
record("p6_json_uuid.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_UUID],
       p6ju_probe, p6ju_expected,
       notes="UUID inference only for canonical dashed 8-4-4-4-12 (uppercase accepted, "
             "normalised lowercase); 32-hex, braced, short and wrong dash -> VARCHAR.")

p6jem_probe = f"SELECT typeof(m) AS ty, m FROM read_json_auto('{REL}/p6_json_empty_map.json')"
p6jem_check = lambda r: (
    assert_eq(r[0], ["MAP(VARCHAR, BIGINT)", {}])
    or assert_eq(r[1], ["MAP(VARCHAR, BIGINT)", {"": 1}]))
p6jem_expected = verify_sql("p6_json_empty_map.json", p6jem_probe, p6jem_check)
record("p6_json_empty_map.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_EMPTY_MAP],
       p6jem_probe, p6jem_expected,
       notes="Empty object is a wildcard in MAP unification: [{m:{}},{m:{'':1}}] -> "
             "MAP(VARCHAR, BIGINT).")

p6jemt_probe = f"SELECT typeof(json) AS ty, json FROM read_json_auto('{REL}/p6_json_empty_map_top.json')"
p6jemt_check = lambda r: (
    assert_eq(r[0], ["MAP(VARCHAR, BIGINT)", {}])
    or assert_eq(r[1], ["MAP(VARCHAR, BIGINT)", {"": 1}]))
p6jemt_expected = verify_sql("p6_json_empty_map_top.json", p6jemt_probe, p6jemt_check)
record("p6_json_empty_map_top.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_EMPTY_MAP_TOP],
       p6jemt_probe, p6jemt_expected,
       notes="Top-level [{},{"":1}] empty-object wildcard unifies to MAP(VARCHAR, BIGINT).")

p6jsd_probe = (f"SELECT id, typeof(nan) AS tnan, isnan(nan) AS nan_isnan, "
               f"typeof(nan_l) AS tnanl, isnan(nan_l) AS nanl_isnan, "
               f"typeof(inf) AS tinf, isinf(inf) AS inf_isinf, "
               f"typeof(ninf) AS tninf, isinf(ninf) AND ninf < 0 AS ninf_neg, "
               f"typeof(jnan) AS tjnan, jnan, typeof(jinf) AS tjinf, jinf "
               f"FROM read_json_auto('{REL}/p6_json_special_doubles.json') ORDER BY id")
p6jsd_check = lambda r: (
    assert_eq([r[0][i] for i in (1, 3, 5, 7)], ["DOUBLE"] * 4)
    or assert_eq([r[0][i] for i in (2, 4, 6, 8)], [True] * 4)
    or assert_eq(r[0][10], "NaN")
    or assert_eq(r[0][12], "Infinity")
    or assert_eq(r[1][10], "\"s\"")
    or assert_eq(r[1][12], "\"t\""))
p6jsd_expected = verify_sql("p6_json_special_doubles.json", p6jsd_probe, p6jsd_check)
record("p6_json_special_doubles.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_SPECIAL_DOUBLES],
       p6jsd_probe, p6jsd_expected,
       notes="Unquoted NaN/nan/Infinity/-Infinity parse as DOUBLE; mixed JSON columns "
             "preserve the original 'NaN'/'Infinity' text.")

p6jsa_probe = f"SELECT a FROM read_json_auto('{REL}/p6_json_stream_adjacent.json')"
p6jsa_check = lambda r: assert_eq(r, [[1], [2]])
p6jsa_expected = verify_sql("p6_json_stream_adjacent.json", p6jsa_probe, p6jsa_check)
record("p6_json_stream_adjacent.json", ["-- literal UTF-8 text, byte-exact:", P6_JSON_STREAM_ADJACENT],
       p6jsa_probe, p6jsa_expected,
       notes="Adjacent top-level objects in auto stream are two records.")

# 7. Arrow IPC -------------------------------------------------------------
def pyarrow_version(path):
    r = subprocess.run([path, "-c", "import pyarrow; print(pyarrow.__version__)"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def find_pyarrow_python():
    env = os.environ.get("V20_ARROW_PYTHON")
    if env and os.path.exists(env):
        ver = pyarrow_version(env)
        if ver:
            return env, ver
    cands = [sys.executable]
    for pat in ("~/.venvs/*/bin/python", "~/workspace/*/.venv/bin/python",
                "~/workspace/*/.venv-*/bin/python"):
        cands += sorted(glob.glob(os.path.expanduser(pat)))
    best = None
    seen = set()
    for c in cands:
        if not c or c in seen or not os.path.exists(c):
            continue
        seen.add(c)
        ver = pyarrow_version(c)
        if ver:
            key = tuple(int(x) for x in ver.split(".") if x.isdigit())
            if best is None or key > best[0]:
                best = (key, c, ver)
    return (best[1], best[2]) if best else (None, None)


arrow_name = "sample.arrow"
arrow_path = fixture_path(arrow_name)
arrow_py, arrow_ver = find_pyarrow_python()
impossible = []
if arrow_py is None:
    impossible.append("sample.arrow: no pyarrow-capable Python interpreter found; "
                      "cannot generate or verify Arrow IPC.")
else:
    r = subprocess.run([arrow_py, "-c", ARROW_SCRIPT, f"{REL}/{arrow_name}"],
                       capture_output=True, text=True, check=True)
    arrow_info = json.loads(r.stdout)
    assert arrow_info["pyarrow_version"] == arrow_ver
    arrow_expected = arrow_info["rows"]
    # Independent second read-back with pyarrow.
    r3 = subprocess.run([arrow_py, "-c",
        "import json,sys,pyarrow.ipc as ipc;"
        "t=ipc.open_file(sys.argv[1]).read_all();"
        "print(json.dumps(t.to_pylist()))", f"{REL}/{arrow_name}"],
        capture_output=True, text=True, check=True)
    arrow_readback = json.loads(r3.stdout)
    assert arrow_readback == arrow_expected
    assert arrow_expected[1] == {"id": 2, "name": "béta", "score": None, "active": False}
    con = connect()
    try:
        con.execute(f"SELECT * FROM read_arrow('{REL}/{arrow_name}')")
        arrow_err = None
    except Exception as e:
        arrow_err = f"{type(e).__name__}: {str(e).splitlines()[0]}"
    try:
        con.execute(f"SELECT * FROM '{REL}/{arrow_name}'")
        arrow_err2 = None
    except Exception as e:
        arrow_err2 = f"{type(e).__name__}: {str(e).splitlines()[0]}"
    con.close()
    assert arrow_err and "read_arrow" in arrow_err
    assert arrow_err2 and "No extension found" in arrow_err2
    impossible.append(
        "sample.arrow DuckDB-2.0.1 read-back: this DuckDB build has no arrow extension "
        f"(not in duckdb_extensions()), no read_arrow() ({arrow_err}) and no Arrow file "
        f"scanner ({arrow_err2}). The IPC file itself is valid and verified with "
        f"pyarrow {arrow_info['pyarrow_version']}.")
    fixtures.append({
        "file": f"{REL}/{arrow_name}",
        "duckdb_version": VERSION,
        "size_bytes": os.path.getsize(arrow_path),
        "generating_statements": [ARROW_SCRIPT.strip()],
        "probe_query": f"pyarrow {arrow_info['pyarrow_version']}: "
                       f"pyarrow.ipc.open_file('{REL}/{arrow_name}').read_all().to_pylist()",
        "expected_output": arrow_expected,
        "readback_rows": arrow_readback,
        "readback_verified": False,
        "readback_verified_with": f"pyarrow {arrow_info['pyarrow_version']}",
        "schema": arrow_info["schema"],
        "duckdb_readback_attempts": [
            {"sql": f"SELECT * FROM read_arrow('{REL}/{arrow_name}')", "error": arrow_err},
            {"sql": f"SELECT * FROM '{REL}/{arrow_name}'", "error": arrow_err2},
        ],
        "notes": "Arrow IPC file (ARROW1 magic). Verified by pyarrow read-back; "
                 "DuckDB 2.0.1 read-back is impossible in this build (no arrow extension).",
    })

# 8. ICU collation sample + probes ------------------------------------------
col_name = "collation_sample.txt"
with open(os.path.join(ROOT, REL, col_name), "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(COLLATION_WORDS) + "\n")
word_sql = (f"SELECT word FROM read_csv('{REL}/{col_name}', "
            f"columns={{'word':'VARCHAR'}}, header=false, auto_detect=false) "
            f"ORDER BY word COLLATE en_US")
col_probe = word_sql
col_check = lambda r: assert_eq([x[0] for x in r[:2]], ["ångström", "Ångström"])
col_expected = verify_sql(col_name, col_probe, col_check)

con = connect()
col_names = [r[0] for r in con.execute("SELECT * FROM pragma_collations()").fetchall()]
assert len(col_names) == 144 and "en_us" in col_names
extra_probes = []
for coll in ["en_US", "en", "de", "sv", "tr", "ja", "nocase", "noaccent"]:
    sql = (f"SELECT word FROM read_csv('{REL}/{col_name}', "
           f"columns={{'word':'VARCHAR'}}, header=false, auto_detect=false) "
           f"ORDER BY word COLLATE {coll}")
    extra_probes.append({"collation": coll, "sql": sql,
                         "expected_output": probe_fresh(lambda: connect(), sql)})
by_coll = {p["collation"]: [x[0] for x in p["expected_output"]] for p in extra_probes}
assert by_coll["en_US"] == by_coll["en"] == by_coll["de"]
assert by_coll["en_US"] != by_coll["sv"]
assert by_coll["en_US"] != by_coll["nocase"]
eq_sql = ("SELECT 'café' = 'cafe' COLLATE noaccent AS noaccent_eq, "
          "'i' = 'I' COLLATE tr AS tr_case_eq, 'a' < 'B' COLLATE nocase AS nocase_lt")
eq_rows = probe_fresh(lambda: connect(), eq_sql)
assert eq_rows == [[True, False, True]], eq_rows
extra_probes.append({"collation": "mixed", "sql": eq_sql, "expected_output": eq_rows})
missing = {}
for coll in ["la", "und"]:
    sql = f"SELECT 'a' < 'B' COLLATE {coll}"
    try:
        con.execute(sql)
        raise AssertionError(f"expected {coll} to be unavailable")
    except duckdb.CatalogException as e:
        missing[coll] = f"CatalogException: {str(e).splitlines()[0]}"
con.close()
record(col_name, ["-- literal UTF-8 text, one word per line:", "\n".join(COLLATION_WORDS) + "\n"],
       col_probe, col_expected, extra_probes=extra_probes,
       notes="ICU collation names in DuckDB 2.0.1 are lowercase language/region tags "
             "(144 from pragma_collations()); SQL resolution is case-insensitive. "
             "Requested names 'la' and 'und' do not exist in 2.0.1 (see collations section).")

# 9. WAL fixtures (P5 S5) ---------------------------------------------------
import shutil
import struct
import tempfile
import time

WAL_CHILD = r'''
import json, os, sys, duckdb
path = sys.argv[1]
stmts = json.loads(sys.argv[2])
con = duckdb.connect(path)
con.execute("SET TimeZone='UTC'")
for s in stmts:
    con.execute(s)
os._exit(0)
'''

WAL_CKPT_CHILD = r'''
import os, sys, duckdb
path = sys.argv[1]
rows = int(sys.argv[2])
con = duckdb.connect(path)
con.execute("SET TimeZone='UTC'")
con.execute("CREATE TABLE t(a BIGINT)")
con.execute(f"INSERT INTO t SELECT range FROM range({rows})")
con.execute("CHECKPOINT")
os._exit(0)
'''


def wal_header_end(data):
    p = 0
    while data[p:p + 2] != b"\xff\xff":
        p += 1
    return p + 2


def wal_capture_checkpoint(db, rows):
    """Poll the live .wal during CHECKPOINT and keep the 7-entry snapshot."""
    wal = db + ".wal"
    p = subprocess.Popen([sys.executable, "-c", WAL_CKPT_CHILD, db, str(rows)])
    snap = None
    while p.poll() is None:
        try:
            data = open(wal, "rb").read()
        except FileNotFoundError:
            data = b""
        if data:
            q = wal_header_end(data)
            types = []
            while q + 16 <= len(data):
                size, _checksum = struct.unpack_from("<QQ", data, q)
                payload = data[q + 16:q + 16 + size]
                types.append(payload[2] if len(payload) > 2 else -1)
                q += 16 + size
            if types == [1, 100, 25, 29, 100, 99, 100]:
                snap = data
        time.sleep(0.0005)
    p.wait()
    assert snap is not None, "failed to capture mid-checkpoint .wal snapshot"
    return snap


def wal_probe_pair(stem, db, probe_query):
    """Replay two independent copies of (db, .wal) with fresh connections."""
    outs = []
    for _ in range(2):
        d = tempfile.mkdtemp(prefix="walprobe-")
        db2 = os.path.join(d, stem + ".duckdb")
        shutil.copy2(db, db2)
        shutil.copy2(db + ".wal", db2 + ".wal")
        outs.append(probe_fresh(lambda path=db2: connect(path), probe_query))
    assert outs[0] == outs[1], f"wal_{stem}: fresh replay probes disagree"
    return outs[0], outs[1]


def wal_generate(name, stem, statements, probe_query, notes, ckpt_rows=None):
    d = tempfile.mkdtemp(prefix="walgen-")
    db = os.path.join(d, stem + ".duckdb")
    if ckpt_rows is None:
        subprocess.run([sys.executable, "-c", WAL_CHILD, db, json.dumps(statements)],
                       check=True)
        snap = open(db + ".wal", "rb").read()
    else:
        snap = wal_capture_checkpoint(db, ckpt_rows)
    if probe_query is not None:
        expected, readback = wal_probe_pair(stem, db, probe_query)
    # WAL header carries a randomized db_identifier; keep the existing fixture's
    # header bytes so regenerating leaves the frame bytes/offsets byte-stable.
    dest = os.path.join(ROOT, REL, name)
    final = snap
    if os.path.exists(dest):
        old = open(dest, "rb").read()
        final = old[:wal_header_end(old)] + snap[wal_header_end(snap):]
    with open(dest, "wb") as f:
        f.write(final)
    if probe_query is None:
        fixtures.append({
            "file": f"{REL}/{name}",
            "duckdb_version": VERSION,
            "size_bytes": os.path.getsize(dest),
            "generating_statements": statements,
            "probe_query": None,
            "expected_output": [],
            "readback_rows": [],
            "readback_verified": False,
            "notes": notes,
        })
    else:
        record(name, statements, probe_query, expected, readback, notes=notes)
    shutil.rmtree(d, ignore_errors=True)


WAL_FIXTURES = [
    ("wal_dml.wal", "w_dml", [
        "CREATE TABLE t(a INTEGER, b VARCHAR)",
        "INSERT INTO t VALUES (1,'one'),(2,'two'),(3,NULL)",
        "DELETE FROM t WHERE a = 2",
        "UPDATE t SET b = 'ONE' WHERE a = 1",
        "INSERT INTO t VALUES (4,'four')",
    ], "SELECT a, b FROM t ORDER BY a",
     "DML WAL captured before checkpoint (os._exit) so every committed statement "
     "is a WAL_FLUSH boundary: CREATE_TABLE, INSERT, DELETE, UPDATE, INSERT."),
    ("wal_nul.wal", "w_nul", [
        "CREATE TABLE t(a INTEGER, s VARCHAR)",
        "INSERT INTO t VALUES (1,'x'),(2,NULL),(3,'z')",
        "UPDATE t SET s = NULL WHERE a = 1",
        "UPDATE t SET s = 'y' WHERE a = 2",
    ], "SELECT a, s FROM t ORDER BY a",
     "VARCHAR validity updates: UPDATE to NULL logs path [1,0] Boolean NULL; "
     "UPDATE to 'y' logs path [1] 'y' plus path [1,0] Boolean false."),
    ("wal_types.wal", "w_types", [
        "CREATE TABLE t(b BOOLEAN, ti TINYINT, si SMALLINT, i INTEGER, bi BIGINT, "
        "d DOUBLE, dec DECIMAL(10,2), dt DATE, ts TIMESTAMP, s VARCHAR)",
        "INSERT INTO t VALUES (true,-5,300,7,9000000000,1.5,12.34,"
        "DATE '2020-01-02',TIMESTAMP '2020-01-02 03:04:05','hi'), "
        "(false,5,-300,-7,-9000000000,-2.25,56.78,"
        "DATE '1970-01-01',TIMESTAMP '1970-01-01',NULL)",
        "DELETE FROM t WHERE i = 7",
        "UPDATE t SET s = 'yo', i = 99 WHERE i = -7",
    ], "SELECT b, ti, si, i, bi, d, dec, dt, ts, s FROM t ORDER BY i",
     "Typed fixed-width + DECIMAL/DATE/TIMESTAMP/VARCHAR DML; multi-column UPDATE "
     "logs both VARCHAR path [9]/[9,0] and INTEGER path [3] in one statement."),
    ("wal_cat.wal", "w_cat", [
        "CREATE SCHEMA s1",
        "CREATE SEQUENCE seq1 START 5 INCREMENT 3",
        "CREATE TYPE mood AS ENUM ('happy','sad')",
        "CREATE TABLE t1(a INTEGER, m mood)",
        "CREATE TABLE s1.t2(x BIGINT)",
        "CREATE VIEW v1 AS SELECT a FROM t1",
        "INSERT INTO t1 VALUES (1,'happy')",
        "SELECT nextval('seq1')",
        "SELECT nextval('seq1')",
        "CREATE INDEX idx_a ON t1(a)",
        "CREATE MACRO add1(x) AS x + 1",
        "DROP TABLE s1.t2",
        "DROP VIEW v1",
    ], """SELECT 'row' AS kind, CAST(a AS VARCHAR) AS k, CAST(m AS VARCHAR) AS v FROM t1
UNION ALL SELECT 'schema', schema_name, NULL FROM duckdb_schemas() WHERE schema_name='s1'
UNION ALL SELECT 'sequence', sequence_name, CAST(start_value AS VARCHAR)||'/'||CAST(increment_by AS VARCHAR) FROM duckdb_sequences() WHERE schema_name='main'
UNION ALL SELECT 'index', index_name, table_name FROM duckdb_indexes() WHERE schema_name='main'
ORDER BY kind, k""",
     "Catalog WAL: CREATE/DROP SCHEMA/TABLE/VIEW, SEQUENCE + SEQUENCE_VALUE, "
     "TYPE (ENUM), INDEX, MACRO; captured before checkpoint."),
    ("wal_timetz.wal", "wal_timetz", [
        "CREATE TABLE t(x TIMETZ)",
        "INSERT INTO t VALUES "
        "(TIMETZ '03:04:05+02:00'), (TIMETZ '03:04:05-05:30'), "
        "(TIMETZ '00:00:00+00'), (TIMETZ '23:59:59.123456+14:00'), "
        "(TIMETZ '12:00:00-08:00'), (TIMETZ '01:02:03.000004+00:00:01'), "
        "(TIMETZ '01:02:03.000004+15:59:59'), (TIMETZ '01:02:03.000004-15:59:59'), "
        "(NULL)",
    ], "SELECT rowid, CAST(x AS VARCHAR) FROM t ORDER BY rowid",
     "TIMETZ packed int64 vector: local micros << 24 | (57599 - offset_secs); "
     "probes positive, negative, zero, fractional and extreme offsets plus NULL."),
    ("wal_fixed.wal", "wal_fixed", [
        "CREATE TABLE t(h HUGEINT, u UHUGEINT, id UUID, iv INTERVAL)",
        "INSERT INTO t VALUES "
        "(123456789012345678901234567890, 340282366920938463463374607431768211450, "
        "UUID '550e8400-e29b-41d4-a716-446655440000', "
        "INTERVAL '1 month 2 days 3 hours 4 minutes 5.000006 seconds'), "
        "(-170141183460469231731687303715884105728, 0, "
        "UUID '00000000-0000-0000-0000-000000000000', "
        "INTERVAL '-1 month -2 days -3.5 seconds'), "
        "(0, 340282366920938463463374607431768211455, "
        "UUID 'f50e8400-e29b-41d4-a716-446655440000', INTERVAL '0 seconds'), "
        "(NULL, NULL, NULL, NULL)",
    ], "SELECT rowid, CAST(h AS VARCHAR), CAST(u AS VARCHAR), "
       "CAST(id AS VARCHAR), CAST(iv AS VARCHAR) FROM t ORDER BY rowid",
     "16-byte fixed vectors: HUGEINT/UHUGEINT little-endian two's complement, "
     "UUID little-endian sign-flipped hugeint bytes, INTERVAL months/days/micros."),
    ("wal_drops.wal", "wal_drops", [
        "CREATE SCHEMA s2",
        "CREATE TABLE s2.t(a INTEGER)",
        "CREATE SEQUENCE s2.seq",
        "CREATE MACRO s2.m(x) AS x+1",
        "CREATE TYPE s2.ty AS ENUM ('a','b')",
        "CREATE TABLE s2.ti(a INTEGER)",
        "CREATE INDEX idx ON s2.ti(a)",
        "CREATE VIEW s2.v AS SELECT a FROM s2.t",
        "DROP INDEX s2.idx",
        "DROP VIEW s2.v",
        "DROP SEQUENCE s2.seq",
        "DROP MACRO s2.m",
        "DROP TYPE s2.ty",
        "DROP TABLE s2.ti",
        "DROP TABLE s2.t",
        "DROP SCHEMA s2",
        "CREATE SCHEMA s3",
        "CREATE SCHEMA s2",
        "CREATE SCHEMA sc",
        "CREATE TABLE sc.tc(a INTEGER)",
        "DROP SCHEMA sc CASCADE",
    ], """SELECT 'schema' AS kind, schema_name AS k, NULL AS v FROM duckdb_schemas() WHERE schema_name IN ('s2','s3','sc')
UNION ALL SELECT 'table', schema_name||'.'||table_name, NULL FROM duckdb_tables() WHERE schema_name IN ('s2','sc')
UNION ALL SELECT 'view', schema_name, view_name FROM duckdb_views() WHERE schema_name IN ('s2','sc')
UNION ALL SELECT 'sequence', schema_name, sequence_name FROM duckdb_sequences() WHERE schema_name IN ('s2','sc')
UNION ALL SELECT 'index', schema_name, index_name FROM duckdb_indexes() WHERE schema_name IN ('s2','sc')
ORDER BY kind, k""",
     "Replay deletion state: DROP_INDEX/VIEW/SEQUENCE/MACRO/TYPE/TABLE then "
     "DROP_SCHEMA s2 + CREATE SCHEMA s3 + recreate s2 (no duplicate), and "
     "DROP SCHEMA sc CASCADE with table."),
]

for _wname, _wstem, _wstmts, _wprobe, _wnotes in WAL_FIXTURES:
    wal_generate(_wname, _wstem, _wstmts, _wprobe, _wnotes)

wal_generate(
    "wal_ckpt.wal", "w_ckpt",
    ["CREATE TABLE t(a BIGINT)",
     "INSERT INTO t SELECT range FROM range(1500000)",
     "CHECKPOINT"],
    None,
    "Captured by polling the live .wal during CHECKPOINT of a 1.5M-row table: "
    "the 7-entry snapshot ends with ROW_GROUP_DATA(1833-byte payload), WAL_FLUSH, "
    "CHECKPOINT marker and WAL_FLUSH. The DB image is not retained, so standalone "
    "SQL read-back is not possible; frame parsing/marker tests live in "
    "storage/duckdb_v2_wal_tests.blood and ROW_GROUP_DATA stays opaque for this slice.",
    ckpt_rows=1500000,
)

# 10. WAL overlay fixtures (P5 S6) -----------------------------------------
# Each pair is a checkpointed .duckdb base plus a sibling .wal captured from a
# second connection that exits via os._exit before checkpointing; the clean
# fixture captures the WAL mid-CHECKPOINT (snapshot ends at the marker).
WAL_OVERLAY_CONFIG = {"default_block_size": 16384}

# 2.0.1 records the database alias ("fx") in catalog qnames, so the scratch DB
# file must be named fx.duckdb to reproduce the committed WAL frames.
WAL_OVERLAY_CHILD = r'''
import json, os, sys, duckdb
path = sys.argv[1]
stmts = json.loads(sys.argv[2])
con = duckdb.connect(path, config={"default_block_size": 16384})
con.execute("SET TimeZone='UTC'")
for s in stmts:
    con.execute(s)
os._exit(0)
'''


def overlay_connect(path):
    con = duckdb.connect(path, config=WAL_OVERLAY_CONFIG)
    con.execute("SET TimeZone='UTC'")
    return con


def wal_overlay_clean_snapshot(db, base_stmts, wal_stmts):
    for _ in range(5):
        for p in (db, db + ".wal"):
            if os.path.exists(p):
                os.remove(p)
        con = overlay_connect(db)
        for s in base_stmts:
            con.execute(s)
        con.close()
        p = subprocess.Popen([sys.executable, "-c", WAL_OVERLAY_CHILD, db,
                              json.dumps(wal_stmts)])
        snap = None
        while p.poll() is None:
            try:
                data = open(db + ".wal", "rb").read()
            except FileNotFoundError:
                data = b""
            if data:
                q = wal_header_end(data)
                ents = []
                while q + 16 <= len(data):
                    size, _ = struct.unpack_from("<QQ", data, q)
                    payload = data[q + 16:q + 16 + size]
                    ents.append((q, payload[2] if len(payload) > 2 else -1))
                    q += 16 + size
                if [e[1] for e in ents] == [25, 26, 100, 99, 100]:
                    # Trim the trailing flush to keep the marker at WAL end.
                    snap = data[:ents[-1][0]]
            time.sleep(0.0005)
        p.wait()
        if snap is not None:
            return snap
    raise AssertionError("failed to capture clean-checkpoint WAL snapshot")


def wal_overlay_generate(name, base_stmts, wal_stmts, probe_query, notes, kind="normal"):
    d = tempfile.mkdtemp(prefix="waloverlay-")
    db = os.path.join(d, "fx.duckdb")
    if kind == "clean":
        snap = wal_overlay_clean_snapshot(db, base_stmts, wal_stmts)
    else:
        if kind == "only":
            con = overlay_connect(db)
            con.close()
        else:
            con = overlay_connect(db)
            for s in base_stmts:
                con.execute(s)
            con.close()
        subprocess.run([sys.executable, "-c", WAL_OVERLAY_CHILD, db,
                        json.dumps(wal_stmts)], check=True)
        snap = open(db + ".wal", "rb").read()
    db_dest = os.path.join(ROOT, REL, name + ".duckdb")
    wal_dest = db_dest + ".wal"
    shutil.copy2(db, db_dest)
    with open(wal_dest, "wb") as f:
        f.write(snap)
    expected, readback = wal_probe_pair(name, db_dest, probe_query)
    assert expected == readback, f"{name}: fresh replay probes disagree"
    pair = [
        (f"{REL}/{name}.duckdb", f"{REL}/{name}.duckdb.wal", db_dest),
        (f"{REL}/{name}.duckdb.wal", f"{REL}/{name}.duckdb", wal_dest),
    ]
    for fpath, companion, disk in pair:
        fixtures.append({
            "file": fpath,
            "companion_file": companion,
            "duckdb_version": VERSION,
            "size_bytes": os.path.getsize(disk),
            "base_generating_statements": base_stmts,
            "wal_generating_statements": wal_stmts,
            "generating_statements": base_stmts + wal_stmts,
            "probe_query": probe_query,
            "expected_output": expected,
            "readback_rows": readback,
            "readback_verified": True,
            "notes": notes,
        })
    shutil.rmtree(d, ignore_errors=True)


WAL_OVERLAY_FIXTURES = [
    ("wal_overlay_dml", "normal", [
        "CREATE TABLE t(a INTEGER, b VARCHAR)",
        "INSERT INTO t VALUES (1,'one'),(2,'two'),(3,'three')",
        "DELETE FROM t WHERE a = 2",
        "CHECKPOINT",
    ], [
        "INSERT INTO t VALUES (4,'four')",
        "DELETE FROM t WHERE a = 1",
        "UPDATE t SET b = 'THREE' WHERE a = 3",
        "UPDATE t SET b = 'FOUR' WHERE a = 4",
        "INSERT INTO t VALUES (5,'five')",
    ], "SELECT a, b FROM t ORDER BY a",
     "Checkpointed base with a delete mask + 5 uncheckpointed DML transactions "
     "in the sibling .wal (captured with os._exit). With default_block_size 16384 "
     "the recipe reproduces this 45,056-byte base layout, the probe rows and "
     "byte-identical WAL entry frames; only the random DB/WAL header bytes (db_id, "
     "checksums, header length) vary per generation."),
    ("wal_overlay_types", "normal", [
        "CREATE TABLE t(a INTEGER, b VARCHAR, d DECIMAL(10,2))",
        "INSERT INTO t VALUES (1,'x',12.34),(2,NULL,-5.50),(3,'z',NULL)",
        "CHECKPOINT",
    ], [
        "UPDATE t SET b = NULL WHERE a = 1",
        "UPDATE t SET b = 'y' WHERE a = 2",
        "UPDATE t SET d = 99.99 WHERE a = 3",
        "INSERT INTO t VALUES (4,'four',0.25)",
    ], "SELECT a, b, CAST(d AS VARCHAR) FROM t ORDER BY a",
     "VARCHAR NULL/non-NULL validity updates, DECIMAL update and INSERT over a "
     "checkpointed base; captured with os._exit. With default_block_size 16384 "
     "the recipe reproduces this 45,056-byte base layout, the probe rows and "
     "byte-identical WAL entry frames; only the random DB/WAL header bytes "
     "(db_id, checksums, header length) vary per generation."),
    ("wal_overlay_cat", "normal", [
        "CREATE SCHEMA s1",
        "CREATE TABLE base_t(a INTEGER, b VARCHAR)",
        "INSERT INTO base_t VALUES (1,'keep'),(2,'drop'),(3,'keep3')",
        "CREATE TABLE s1.base_s(x BIGINT)",
        "INSERT INTO s1.base_s VALUES (100)",
        "CHECKPOINT",
    ], [
        "CREATE TABLE t2(x BIGINT)",
        "INSERT INTO t2 VALUES (10),(20)",
        "DROP SCHEMA s1 CASCADE",
        "CREATE SCHEMA s1",
        "CREATE TABLE s1.t3(y VARCHAR)",
        "INSERT INTO s1.t3 VALUES ('a')",
        "CREATE VIEW v1 AS SELECT a FROM base_t",
        "CREATE SEQUENCE seq1 START 5",
        "CREATE TYPE mood AS ENUM ('happy','sad')",
        "CREATE MACRO add1(x) AS x+1",
        "CREATE INDEX idx_a ON base_t(a)",
        "DROP TABLE base_t",
        "CREATE TABLE base_t(a INTEGER, b VARCHAR, c INTEGER)",
        "INSERT INTO base_t VALUES (7,'seven',1)",
    ], """SELECT 'base_t' AS tbl, CAST(a AS VARCHAR)||'/'||b||'/'||CAST(c AS VARCHAR) AS row FROM base_t
UNION ALL SELECT 't2', CAST(x AS VARCHAR) FROM t2
UNION ALL SELECT 't3', y FROM s1.t3
ORDER BY tbl, row""",
     "Catalog overlay over a checkpointed base: DROP SCHEMA CASCADE, recreated "
     "schema/table, view/sequence/type/macro/index create + drop/recreate; "
     "captured with os._exit. With default_block_size 16384 the recipe "
     "reproduces this 45,056-byte base layout, the probe rows and byte-identical "
     "WAL entry frames; only the random DB/WAL header bytes (db_id, checksums, "
     "header length) vary per generation."),
    ("wal_overlay_only", "only", [], [
        "CREATE SCHEMA s1",
        "CREATE TABLE t(a INTEGER, b VARCHAR)",
        "INSERT INTO t VALUES (1,'one'),(2,'two'),(3,'three')",
        "DELETE FROM t WHERE a = 2",
        "UPDATE t SET b = 'ONE' WHERE a = 1",
        "CREATE TABLE s1.t2(x BIGINT)",
        "INSERT INTO s1.t2 VALUES (9)",
        "CREATE VIEW v1 AS SELECT a FROM t",
        "CREATE SEQUENCE seq1 START 5",
        "CREATE TYPE mood AS ENUM ('happy','sad')",
        "CREATE MACRO add1(x) AS x+1",
        "CREATE INDEX idx_a ON t(a)",
    ], """SELECT 't' AS tbl, CAST(a AS VARCHAR) AS k, b AS v FROM t
UNION ALL SELECT 't2', CAST(x AS VARCHAR), NULL FROM s1.t2
ORDER BY tbl, k""",
     "WAL-only database: empty 12 KiB base image plus a .wal holding schema, "
     "table, DML, view, sequence, type, macro and index creation; captured "
     "with os._exit. With default_block_size 16384 the recipe reproduces the "
     "12,288-byte base layout, the probe rows and byte-identical WAL entry "
     "frames; only the random DB/WAL header bytes (db_id, checksums, header "
     "length) vary per generation."),
    ("wal_overlay_clean", "clean", [
        "CREATE TABLE t(a INTEGER, b VARCHAR)",
        "INSERT INTO t VALUES (1,'one'),(2,'two')",
        "CHECKPOINT",
    ], [
        "INSERT INTO t VALUES (3,'three')",
        "CHECKPOINT",
    ], "SELECT a, b FROM t ORDER BY a",
     "Clean-checkpoint WAL captured mid-CHECKPOINT of INSERT (3): base DB has "
     "iteration 2 and already contains (3,'three'), WAL header carries "
     "checkpoint_iteration 1 and ends with the CHECKPOINT marker. With "
     "default_block_size 16384 the recipe reproduces this 61,440-byte base "
     "layout, the probe rows and byte-identical WAL entry frames; only the "
     "random DB/WAL header bytes (db_id, checksums, header length) vary per "
     "generation."),
]

for _oname, _okind, _obase, _owal, _oprobe, _onotes in WAL_OVERLAY_FIXTURES:
    wal_overlay_generate(_oname, _obase, _owal, _oprobe, _onotes, _okind)

# 11. SQL-residuals wave fixtures (views/types/comments/nested/WAL) ---------

def sqlres_db_fixture(name, statements, probe_query, notes):
    path = fixture_path(name)
    con = connect(path)
    for s in statements:
        con.execute(s)
    con.close()
    opener = lambda n=name: connect(f"{REL}/{n}", read_only=True)
    expected = probe_fresh(opener, probe_query)
    readback = probe_fresh(opener, probe_query)
    assert expected == readback, f"{name}: fresh probes disagree"
    record(name, statements, probe_query, expected, readback, notes=notes)


sqlres_db_fixture(
    "types_comments.duckdb",
    [
        "CREATE TYPE mood AS ENUM ('sad', 'ok', 'happy');",
        "CREATE TYPE myint AS INTEGER;",
        "CREATE TYPE pair AS STRUCT(a INTEGER, b VARCHAR);",
        "CREATE TABLE empty_pair(p STRUCT(a INTEGER, b VARCHAR));",
        "CREATE TABLE t(id INTEGER, note VARCHAR);",
        "INSERT INTO t VALUES (1, 'x');",
        "COMMENT ON TABLE t IS 'table comment';",
        "COMMENT ON COLUMN t.note IS 'column comment';",
        "COMMENT ON TYPE mood IS 'mood type';",
    ],
    """
SELECT 'row' AS kind, CAST(id AS VARCHAR) AS k, note AS v, NULL AS x FROM t
UNION ALL SELECT 'table', table_name, comment, NULL
  FROM duckdb_tables() WHERE database_name = 'types_comments'
    AND table_name IN ('empty_pair', 't')
UNION ALL SELECT 'column', table_name || '.' || column_name, comment, data_type
  FROM duckdb_columns() WHERE database_name = 'types_comments'
    AND table_name IN ('empty_pair', 't')
UNION ALL SELECT 'type', type_name, comment,
                 logical_type || ':' || COALESCE(CAST(labels AS VARCHAR), '')
  FROM duckdb_types() WHERE database_name = 'types_comments'
    AND type_name IN ('mood', 'myint', 'pair')
ORDER BY kind, k
""".strip(),
    "ENUM/STRUCT/alias user types, table/column/type comments and a STRUCT "
    "column table with zero rows; file bytes vary only by randomized header.",
)

sqlres_db_fixture(
    "view_cte_order.duckdb",
    [
        "CREATE TABLE t(id INTEGER, grp INTEGER);",
        "INSERT INTO t VALUES (1, 1), (2, 1), (3, 2);",
        "CREATE VIEW vcte AS WITH agg AS (SELECT grp, sum(id) AS s FROM t GROUP BY grp) SELECT grp, s FROM agg;",
        "CREATE VIEW vord AS SELECT id, grp FROM t ORDER BY id DESC;",
        "CREATE VIEW vboth AS WITH c AS (SELECT * FROM t WHERE id > 1) SELECT id FROM c ORDER BY grp DESC;",
    ],
    """
SELECT 'vcte' AS v, CAST(grp AS VARCHAR) AS k, CAST(s AS VARCHAR) AS x FROM vcte
UNION ALL SELECT 'vord', CAST(id AS VARCHAR), CAST(grp AS VARCHAR) FROM vord
UNION ALL SELECT 'vboth', CAST(id AS VARCHAR), NULL FROM vboth
ORDER BY v, k
""".strip(),
    "Views whose stored SelectStatement carries CTEs, ORDER BY and both; "
    "file bytes vary only by randomized header.",
)

sqlres_db_fixture(
    "sqlres_nested.duckdb",
    [
        "CREATE TABLE t_struct(id INTEGER, s STRUCT(a INTEGER, b VARCHAR));",
        "INSERT INTO t_struct VALUES (1, {'a': 10, 'b': 'x'}), (2, NULL), (3, {'a': NULL, 'b': 'z'});",
        "CREATE TABLE t_list(id INTEGER, l INTEGER[]);",
        "INSERT INTO t_list VALUES (1, [1, 2, 3]), (2, []), (3, NULL);",
        "CREATE TABLE t_array(id INTEGER, a INTEGER[3]);",
        "INSERT INTO t_array VALUES (1, [4, 5, 6]), (2, NULL);",
        "CREATE TABLE t_union(id INTEGER, u UNION(a INTEGER, b VARCHAR));",
        "INSERT INTO t_union VALUES (1, union_value(a := 7)), (2, union_value(b := 'hi')), (3, NULL);",
        "CREATE TABLE t_map(id INTEGER, m MAP(VARCHAR, INTEGER));",
        "INSERT INTO t_map VALUES (1, MAP {'a': 1, 'b': 2}), (2, MAP {}), (3, NULL);",
        "CREATE TABLE t_combo(id INTEGER, c STRUCT(x INTEGER[], m MAP(VARCHAR, INTEGER)));",
        "INSERT INTO t_combo VALUES (1, {'x': [1, 2], 'm': MAP {'k': 9}}), (2, NULL);",
    ],
    """
SELECT 't_struct' AS tbl, id, CAST(s AS VARCHAR) AS v FROM t_struct
UNION ALL SELECT 't_list', id, CAST(l AS VARCHAR) FROM t_list
UNION ALL SELECT 't_array', id, CAST(a AS VARCHAR) FROM t_array
UNION ALL SELECT 't_union', id, CAST(u AS VARCHAR) FROM t_union
UNION ALL SELECT 't_map', id, CAST(m AS VARCHAR) FROM t_map
UNION ALL SELECT 't_combo', id, CAST(c AS VARCHAR) FROM t_combo
ORDER BY tbl, id
""".strip(),
    "STRUCT/LIST/ARRAY/UNION/MAP columns with NULL and empty values plus a "
    "STRUCT containing LIST and MAP; file bytes vary only by randomized header.",
)

_SQLRES_VIEW_DEFS = [
    "CREATE VIEW v_agg AS SELECT b, count(*) AS n, sum(a) AS s FROM t1 GROUP BY b HAVING count(*) > 0 ORDER BY b LIMIT 10",
    "CREATE VIEW v_between AS SELECT a, a BETWEEN 1 AND 2 AS btw, a + 1 AS ap, -a AS neg, coalesce(b, 'none') AS bb FROM t1",
    "CREATE VIEW v_case AS SELECT a, CASE WHEN a = 1 THEN 'one' WHEN a = 2 THEN 'two' ELSE 'other' END AS w, CAST(a AS BIGINT) AS big, a IN (1,3) AS in13 FROM t1",
    "CREATE VIEW v_cte_union AS WITH x AS (SELECT a FROM t1 WHERE a > 1) SELECT a FROM x UNION ALL SELECT a FROM t2",
    "CREATE VIEW v_distinct AS SELECT DISTINCT a FROM t1 ORDER BY a",
    "CREATE VIEW v_join_on AS SELECT t1.a AS a, t1.b AS b, t2.c AS c FROM t1 JOIN t2 ON t1.a = t2.a",
    "CREATE VIEW v_join_using AS SELECT a, b, c FROM t1 LEFT JOIN t2 USING (a) ORDER BY a",
    "CREATE VIEW v_range AS SELECT range AS r FROM range(5)",
    "CREATE VIEW v_recursive AS WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 4) SELECT n FROM r",
    "CREATE VIEW v_subquery AS SELECT s.a AS a, s.b AS b FROM (SELECT a, b FROM t1 WHERE a > 1) s",
    "CREATE VIEW v_union AS SELECT a FROM t1 UNION SELECT a FROM t2",
    "CREATE VIEW v_union_all AS SELECT a FROM t1 UNION ALL SELECT a FROM t2",
    "CREATE VIEW v_values AS SELECT * FROM (VALUES (1,'a'),(2,'b')) AS v(x,y)",
    "CREATE VIEW v_window AS SELECT a, b, row_number() OVER (PARTITION BY b ORDER BY a) AS rn, sum(a) OVER (ORDER BY a ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS s FROM t1",
    "CREATE VIEW v_window_frame AS SELECT a, sum(a) OVER (ORDER BY a RANGE BETWEEN 1 PRECEDING AND 1 FOLLOWING EXCLUDE CURRENT ROW) AS w FROM t1",
    "CREATE VIEW v_window_lag AS SELECT a, lag(a, 2, -1) OVER (ORDER BY a) AS prev, rank() OVER (ORDER BY a DESC) AS rnk FROM t1",
    "CREATE VIEW v_zz_pivot AS SELECT * FROM t1 PIVOT (sum(a) FOR b IN ('one', 'two'))",
    "CREATE VIEW v_zz_zzz AS SELECT a, b FROM t1 ORDER BY a",
]
sqlres_db_fixture(
    "sqlres_views_v2.duckdb",
    [
        "CREATE TABLE t1(a INTEGER, b VARCHAR);",
        "INSERT INTO t1 VALUES (1, 'one'), (2, 'two'), (3, 'three');",
        "CREATE TABLE t2(a INTEGER, c VARCHAR);",
        "INSERT INTO t2 VALUES (2, 'TWO'), (4, 'FOUR');",
    ] + _SQLRES_VIEW_DEFS,
    """
SELECT view_name, column_count, sql FROM duckdb_views()
WHERE database_name = 'sqlres_views_v2' AND NOT internal
ORDER BY view_name
""".strip(),
    "Views covering aggregates/windows/set ops/joins/subqueries/values/CTE/"
    "recursive; one unsupported PIVOT view is followed alphabetically by a "
    "supported view so salvage must resume after the aborted view. File bytes "
    "vary only by randomized header.",
)

wal_overlay_generate(
    "wal_overlay_nested",
    [
        "CREATE TABLE base(a INTEGER)",
        "INSERT INTO base VALUES (1),(2)",
        "CHECKPOINT",
    ],
    [
        "CREATE TABLE wn(id INTEGER, m MAP(VARCHAR, INTEGER), u UNION(a INTEGER, b VARCHAR))",
        "CREATE TABLE ws(id INTEGER, s STRUCT(p INTEGER[], q MAP(VARCHAR, INTEGER)))",
        "INSERT INTO base VALUES (3)",
    ],
    """
SELECT 'base' AS k, CAST(a AS VARCHAR) AS v FROM base
UNION ALL SELECT 'wn:' || column_name, data_type FROM duckdb_columns() WHERE table_name = 'wn'
UNION ALL SELECT 'ws:' || column_name, data_type FROM duckdb_columns() WHERE table_name = 'ws'
ORDER BY k, v
""".strip(),
    "Checkpointed base with row 1,2 plus a .wal captured with os._exit that "
    "inserts row 3 and creates MAP/UNION and nested STRUCT/LIST/MAP tables. "
    "With default_block_size 16384 the recipe reproduces this 45,056-byte base "
    "layout, the probe rows and byte-identical WAL entry frames; only the "
    "random DB/WAL header bytes (db_id, checksums, header length) vary per "
    "generation.",
)

manifest = {
    "duckdb_version": VERSION,
    "generated_by": "tests/gen_fixtures_v20.py",
    "probe_session": {"SET TimeZone": "UTC"},
    "fixtures": fixtures,
    "collations": {
        "available_source": "SELECT * FROM pragma_collations()",
        "count": len(col_names),
        "names": col_names,
        "missing_requested_names": missing,
        "note": "DuckDB 2.0.1 ICU exposes 144 lowercase language/region collations "
                "(e.g. en_us, sv, de, nocase, noaccent, nfc, icu_noaccent); "
                "'la' and 'und' are not registered.",
    },
    "impossible": impossible,
}
with open(os.path.join(ROOT, REL, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(manifest, f, indent=2, ensure_ascii=False)
    f.write("\n")

print(f"duckdb {VERSION}: wrote {len(fixtures)} fixture records + MANIFEST.json under {REL}")
for e in fixtures:
    flag = "OK " if e["readback_verified"] else "IMP"
    print(f"  {flag} {e['file']} ({e['size_bytes']} bytes)")
if impossible:
    print("impossible:")
    for msg in impossible:
        print("  -", msg)


# 8. P6 Arrow flat-type fixtures -------------------------------------------
# Additive P6 section: writes p6_arrow_flat.arrow (2 record batches, all flat
# types) and p6_arrow_stream.arrow with pyarrow, verifies both with an
# independent pyarrow read-back, then updates MANIFEST.json in place. DuckDB
# 2.0.1 has no arrow extension (same limitation recorded for sample.arrow).
ARROW_P6_SCRIPT = r'''
import json, sys, os, datetime
from decimal import Decimal
import pyarrow as pa
import pyarrow.ipc as ipc

outdir = sys.argv[1]
os.makedirs(outdir, exist_ok=True)

def canon(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    if isinstance(v, dict):
        return {str(k): canon(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [canon(x) for x in v]
    return v

flat_path = os.path.join(outdir, "p6_arrow_flat.arrow")
schema = pa.schema([
    ("i8", pa.int8()), ("i16", pa.int16()), ("i32", pa.int32()), ("i64", pa.int64()),
    ("u8", pa.uint8()), ("u16", pa.uint16()), ("u32", pa.uint32()), ("u64", pa.uint64()),
    ("f32", pa.float32()), ("f64", pa.float64()), ("bo", pa.bool_()),
    ("s", pa.string()), ("bin", pa.binary()), ("d", pa.date32()),
    ("ts", pa.timestamp("us")), ("ts_tz", pa.timestamp("us", tz="UTC")),
    ("dec", pa.decimal128(10, 2)),
])
rows = [
    [-128, -32768, -2147483648, -1234567890123, 0, 0, 0, 0,
     1.5, 1.5, True, "alpha", b"\x00\x01", datetime.date(1970, 1, 1),
     datetime.datetime(2023, 11, 14, 22, 13, 20), datetime.datetime(2023, 11, 14, 22, 13, 20),
     Decimal("123.45")],
    [0, 0, 0, 0, 255, 65535, 4294967295, 18446744073709551615,
     None, None, False, "béta", b"", datetime.date(1970, 1, 1),
     None, None, Decimal("-99999999.99")],
    [127, 32767, 2147483647, 9223372036854775807, None, None, None, None,
     -2.25, -2.25, None, None, None, None, None, None, None],
    [None, None, None, None, 1, 1, 1, 1,
     0.0, 0.0, True, "", b"\xff\xfe\x00", datetime.date(1969, 12, 31),
     datetime.datetime(1969, 12, 31, 23, 59, 59, 999999),
     datetime.datetime(1969, 12, 31, 23, 59, 59, 999999), Decimal("0.00")],
    [1, -1, 42, 7, 2, 2, 2, 2,
     3.25, 3.25, False, "z", b"abc", datetime.date(1970, 4, 11),
     datetime.datetime(1970, 1, 1, 0, 2, 3, 456789),
     datetime.datetime(1970, 1, 1, 0, 2, 3, 456789), Decimal("1.00")],
]
with pa.OSFile(flat_path, "wb") as sink:
    with ipc.new_file(sink, schema) as w:
        for batch_rows in (rows[:2], rows[2:]):
            arrays = [pa.array([r[i] for r in batch_rows], type=schema.field(i).type)
                      for i in range(len(schema))]
            w.write_batch(pa.RecordBatch.from_arrays(arrays, schema=schema))
flat_t = ipc.open_file(flat_path).read_all()
flat_rows = [canon(r) for r in flat_t.to_pylist()]
flat_schema = [[f.name, str(f.type)] for f in flat_t.schema]

stream_path = os.path.join(outdir, "p6_arrow_stream.arrow")
sschema = pa.schema([("id", pa.int64()), ("name", pa.string()), ("ok", pa.bool_())])
srows = [[10, "x", True], [None, "béta", None], [30, "", False]]
st = pa.table({
    "id": pa.array([r[0] for r in srows], type=pa.int64()),
    "name": pa.array([r[1] for r in srows], type=pa.string()),
    "ok": pa.array([r[2] for r in srows], type=pa.bool_()),
})
with pa.OSFile(stream_path, "wb") as sink:
    with ipc.new_stream(sink, sschema) as w:
        w.write_table(st)
stream_t = ipc.open_stream(stream_path).read_all()
stream_rows = [canon(r) for r in stream_t.to_pylist()]
stream_schema = [[f.name, str(f.type)] for f in stream_t.schema]

print(json.dumps({
    "pyarrow_version": pa.__version__,
    "flat": {"schema": flat_schema, "rows": flat_rows, "num_batches": ipc.open_file(flat_path).num_record_batches},
    "stream": {"schema": stream_schema, "rows": stream_rows},
}))
'''

if arrow_py is None:
    impossible.append("p6_arrow_flat.arrow / p6_arrow_stream.arrow: no pyarrow-capable "
                      "Python interpreter found; cannot generate or verify Arrow IPC.")
else:
    r = subprocess.run([arrow_py, "-c", ARROW_P6_SCRIPT, REL],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    arrow_p6_info = json.loads(r.stdout)
    assert arrow_p6_info["pyarrow_version"] == arrow_ver
    r2 = subprocess.run([arrow_py, "-c",
        "import json,sys,pyarrow.ipc as ipc\n"
        "def canon(v):\n"
        "    import datetime\n"
        "    from decimal import Decimal\n"
        "    if isinstance(v, Decimal): return str(v)\n"
        "    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)): return v.isoformat()\n"
        "    if isinstance(v, bytes): return v.hex()\n"
        "    if isinstance(v, dict): return {str(k): canon(x) for k, x in v.items()}\n"
        "    if isinstance(v, (list, tuple)): return [canon(x) for x in v]\n"
        "    return v\n"
        "f = sys.argv[1]\n"
        "t = ipc.open_file(f).read_all()\n"
        "nf = ipc.open_file(f).num_record_batches\n"
        "s = ipc.open_stream(sys.argv[2]).read_all()\n"
        "print(json.dumps({'flat_rows': [canon(x) for x in t.to_pylist()],\n"
        "                  'flat_schema': [[x.name, str(x.type)] for x in t.schema],\n"
        "                  'num_batches': nf,\n"
        "                  'stream_rows': [canon(x) for x in s.to_pylist()],\n"
        "                  'stream_schema': [[x.name, str(x.type)] for x in s.schema]}))",
        f"{REL}/p6_arrow_flat.arrow", f"{REL}/p6_arrow_stream.arrow"],
        capture_output=True, text=True, check=True)
    arrow_p6_readback = json.loads(r2.stdout)
    assert arrow_p6_readback["flat_rows"] == arrow_p6_info["flat"]["rows"]
    assert arrow_p6_readback["flat_schema"] == arrow_p6_info["flat"]["schema"]
    assert arrow_p6_readback["num_batches"] == 2
    assert arrow_p6_readback["stream_rows"] == arrow_p6_info["stream"]["rows"]
    assert arrow_p6_readback["stream_schema"] == arrow_p6_info["stream"]["schema"]
    manifest_path = os.path.join(ROOT, REL, "MANIFEST.json")
    with open(manifest_path, "r", encoding="utf-8") as mf:
        arrow_p6_manifest = json.load(mf)
    arrow_p6_files = {f"{REL}/p6_arrow_flat.arrow", f"{REL}/p6_arrow_stream.arrow"}
    arrow_p6_kept = [e for e in arrow_p6_manifest.get("fixtures", [])
                     if e.get("file") not in arrow_p6_files]
    arrow_p6_entries = [
        {
            "file": f"{REL}/p6_arrow_flat.arrow",
            "duckdb_version": VERSION,
            "size_bytes": os.path.getsize(os.path.join(ROOT, REL, "p6_arrow_flat.arrow")),
            "generating_statements": [ARROW_P6_SCRIPT.strip()],
            "probe_query": f"pyarrow {arrow_p6_info['pyarrow_version']}: "
                           f"pyarrow.ipc.open_file('{REL}/p6_arrow_flat.arrow').read_all().to_pylist()",
            "expected_output": arrow_p6_info["flat"]["rows"],
            "readback_rows": arrow_p6_readback["flat_rows"],
            "readback_verified": False,
            "readback_verified_with": f"pyarrow {arrow_p6_info['pyarrow_version']}",
            "schema": arrow_p6_info["flat"]["schema"],
            "num_record_batches": 2,
            "notes": "Arrow IPC file (ARROW1), two record batches, all flat types "
                     "(int8/16/32/64, uint8/16/32/64, float32/float64, bool, string, "
                     "binary, date32, timestamp[us], timestamp[us, UTC], decimal128(10,2)). "
                     "Verified by pyarrow read-back; DuckDB 2.0.1 has no arrow extension "
                     "so DuckDB read-back is impossible in this build (see sample.arrow).",
        },
        {
            "file": f"{REL}/p6_arrow_stream.arrow",
            "duckdb_version": VERSION,
            "size_bytes": os.path.getsize(os.path.join(ROOT, REL, "p6_arrow_stream.arrow")),
            "generating_statements": [ARROW_P6_SCRIPT.strip()],
            "probe_query": f"pyarrow {arrow_p6_info['pyarrow_version']}: "
                           f"pyarrow.ipc.open_stream('{REL}/p6_arrow_stream.arrow').read_all().to_pylist()",
            "expected_output": arrow_p6_info["stream"]["rows"],
            "readback_rows": arrow_p6_readback["stream_rows"],
            "readback_verified": False,
            "readback_verified_with": f"pyarrow {arrow_p6_info['pyarrow_version']}",
            "schema": arrow_p6_info["stream"]["schema"],
            "notes": "Arrow IPC stream (schema + one record batch + EOS, no footer); "
                     "verified by pyarrow read-back. DuckDB 2.0.1 has no arrow extension.",
        },
    ]
    arrow_p6_manifest["fixtures"] = arrow_p6_kept + arrow_p6_entries
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as mf:
        json.dump(arrow_p6_manifest, mf, indent=2, ensure_ascii=False)
        mf.write("\n")
    print(f"p6 arrow fixtures: p6_arrow_flat.arrow ({arrow_p6_entries[0]['size_bytes']} bytes), "
          f"p6_arrow_stream.arrow ({arrow_p6_entries[1]['size_bytes']} bytes) "
          f"verified with pyarrow {arrow_p6_info['pyarrow_version']}")
