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
P6_JSON_TEXTS = [
    ("p6_json_array.json", P6_JSON_ARRAY),
    ("p6_json_ndjson.ndjson", P6_JSON_NDJSON),
    ("p6_json_primitives.json", P6_JSON_PRIMS),
    ("p6_json_bools.json", P6_JSON_BOOLS),
    ("p6_json_single.json", P6_JSON_SINGLE),
    ("p6_json_map.json", P6_JSON_MAP),
    ("p6_json_objects_raw.json", P6_JSON_RAW),
    ("p6_json_empty.json", ""),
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
