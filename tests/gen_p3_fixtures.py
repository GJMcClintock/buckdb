#!/usr/bin/env python3
"""Generate tests/fixtures/p3/g_*.json EXPLAIN fixtures from DuckDB 2.0.1.

Run with the 2.0.1 oracle interpreter:
  /home/garrett/.venvs/duckdb-2.0/bin/python tests/gen_p3_fixtures.py

Fixtures currently pin `SET enable_optimizer=false` (P3-F has not landed yet),
matching the 0-estimate explain hook; pass --optimizer-on after P3-F lands.
Each fixture stores the raw oracle text plus parsed JSON for EXPLAIN and
EXPLAIN ANALYZE; tests/explain_parity.py never compares timing values.

  --emit-json    print all captures as JSON instead of writing fixture files
  --optimizer-on omit SET enable_optimizer=false (for after P3-F)
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FIXTURES = os.path.join(HERE, "fixtures", "p3")
ORACLE_SETUP = ["SET enable_optimizer=false"]
P = "tests/bench-data/lineitem.parquet"

TIMING_RE = re.compile(r"\d+(?:\.\d+)?(?:ns|µs|ms|s)\b")
FLOAT_TIMING_KEYS = (
    "timing", "total_time", "cpu_time", "blocked_thread_time", "binding_time",
    "column_binding", "create_plan", "resolve_types", "total_read_time",
    "total_write_time",
)


def normalize_json_timing(x, parent=""):
    """Zero volatile timing/memory fields so fixture bytes are deterministic."""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            if k in FLOAT_TIMING_KEYS and isinstance(v, (int, float)):
                out[k] = 0.0
            elif parent in ("optimizer", "physical_planner", "planner") and isinstance(v, (int, float)):
                out[k] = 0.0
            elif parent == "system" and isinstance(v, (int, float)):
                out[k] = 0.0 if isinstance(v, float) else 0
            else:
                out[k] = normalize_json_timing(v, k)
        return out
    if isinstance(x, list):
        return [normalize_json_timing(v, parent) for v in x]
    return x


def normalize_analyze_text(text):
    """Strip runtime timings and timing-dependent box padding from ANALYZE text."""
    lines = []
    for line in text.splitlines():
        line = TIMING_RE.sub("0µs", line)
        line = line.replace("Total Time: 0µs", "Total Time: 0.0000s")
        line = re.sub(r"─+", "─", line)
        line = re.sub(r" {2,}", " ", line).strip()
        lines.append(line)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")

SETUP_TABLES = [
    "CREATE TABLE big AS SELECT i AS id, i%100 AS k FROM range(500) t(i)",
    "CREATE TABLE small AS SELECT i AS id, i%100 AS k FROM range(50) t(i)",
]

CANONICAL = [
    {"name": "select1", "setup": [], "query": "SELECT 1"},
    {"name": "range_scan", "setup": [], "query": "SELECT * FROM range(5) t(i)"},
    {"name": "limit", "setup": [], "query": "SELECT i FROM range(100) t(i) LIMIT 5"},
    {"name": "join", "setup": SETUP_TABLES,
     "query": "SELECT count(*) FROM small JOIN big ON big.k=small.k"},
    {"name": "filter_agg", "setup": SETUP_TABLES,
     "query": "SELECT k, count(*) AS c FROM big WHERE id > 10 GROUP BY k ORDER BY k LIMIT 3"},
    {"name": "q6", "setup": [],
     "query": "SELECT sum(l_extendedprice * l_discount) AS revenue "
              f"FROM read_parquet('{P}') WHERE l_shipdate >= DATE '1994-01-01' "
              "AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 "
              "AND l_quantity < 24"},
    {"name": "q6_group_by", "setup": [],
     "query": "SELECT l_returnflag, l_linestatus, sum(l_quantity) AS s "
              f"FROM read_parquet('{P}') WHERE l_shipdate <= DATE '1998-12-01' "
              "GROUP BY 1,2 ORDER BY 1,2"},
    {"name": "prune_multi_rg", "setup": [], "optimizer_on": True,
     "query": "SELECT count(*) FROM read_parquet('tests/fixtures/p3/i_multi_rg.parquet') WHERE id > 5000",
     "note": "row-group stats pruning: 2 of 4 row groups scanned"},
    {"name": "values_limit", "setup": [],
     "query": "SELECT * FROM (VALUES (1),(2),(3)) t(i) LIMIT 2"},
    {"name": "distinct_limit", "setup": [],
     "query": "SELECT DISTINCT i%5 FROM range(20) t(i) LIMIT 2"},
    {"name": "group_limit", "setup": [],
     "query": "SELECT i%5 AS k, count(*) FROM range(20) t(i) GROUP BY 1 LIMIT 2"},
]


def capture_query(con, setup, query, optimizer_on):
    for s in (ORACLE_SETUP if not optimizer_on else []):
        con.execute(s)
    for s in setup:
        con.execute(s)
    # INSERT setup is not needed yet (all canonical setups are DDL/CTAS).
    modes = {
        "explain": "EXPLAIN " + query,
        "explain_json": "EXPLAIN (FORMAT JSON) " + query,
        "analyze": "EXPLAIN ANALYZE " + query,
        "analyze_json": "EXPLAIN (ANALYZE, FORMAT JSON) " + query,
    }
    out = {}
    for mode, sql in modes.items():
        cur = con.execute(sql)
        row = cur.fetchone()
        key = row[0]
        val = row[1]
        if mode.endswith("_json"):
            out[mode] = {"key": key, "doc": normalize_json_timing(json.loads(val))}
        elif mode == "analyze":
            out[mode] = {"key": key, "text": normalize_analyze_text(val)}
        else:
            out[mode] = {"key": key, "text": val}
    return out


def capture_all(optimizer_on=False):
    import duckdb
    version = duckdb.__version__
    result = {}
    for case in CANONICAL:
        con = duckdb.connect()
        opt_on = optimizer_on or case.get("optimizer_on", False)
        try:
            modes = capture_query(con, case["setup"], case["query"], opt_on)
        finally:
            con.close()
        result[case["name"]] = {
            "name": case["name"],
            "query": case["query"],
            "setup": list(case["setup"]),
            "oracle_version": version,
            "oracle_setup": [] if opt_on else list(ORACLE_SETUP),
            **modes,
        }
    con = duckdb.connect()
    try:
        try:
            con.execute("EXPLAIN (FORMAT bogus) SELECT 1")
            err = ""
        except Exception as exc:  # duckdb.InvalidInputException
            err = str(exc)
    finally:
        con.close()
    result["format_error"] = {
        "name": "format_error",
        "query": "EXPLAIN (FORMAT bogus) SELECT 1",
        "oracle_version": version,
        "error": err,
    }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--emit-json", action="store_true")
    ap.add_argument("--optimizer-on", action="store_true")
    ap.add_argument("--out", default=FIXTURES)
    args = ap.parse_args()
    os.chdir(REPO)
    captures = capture_all(args.optimizer_on)
    if args.emit_json:
        sys.stdout.write(json.dumps(captures, sort_keys=True))
        return 0
    os.makedirs(args.out, exist_ok=True)
    for name, doc in captures.items():
        path = os.path.join(args.out, f"g_{name}.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, sort_keys=True, ensure_ascii=False)
            fh.write("\n")
    print(f"duckdb {captures['select1']['oracle_version']}: wrote {len(captures)} fixtures under {args.out}")
    for name in sorted(captures):
        print(f"  g_{name}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
