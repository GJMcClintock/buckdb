#!/usr/bin/env python3
"""Bloodduck vs DuckDB 1.4.0 parity harness.

Runs every case in tests/cases.py on duckdb-python (golden) and on the bloodduck
binary (`BIN --csv -c "<setup...; query>"`), compares VALUES only (headers ignored).
Exit 0 only if all cases pass.

Known divergence to watch when bloodduck lands (verified against duckdb 1.4.0):
- DuckDB's default ORDER BY puts NULL LAST for both ASC and DESC (check
  order_nulls_default_* cases); INTERFACES.md now matches this.
- `1 / 0` is DOUBLE inf in DuckDB; only `//` and `%` by zero yield NULL.
- DuckDB LIKE has no backslash escapes; the bloodduck like_match contract does.

Usage:
  python3 tests/parity.py                # full parity run
  python3 tests/parity.py -k join        # only cases whose name contains 'join'
  python3 tests/parity.py --list         # list case names
  python3 tests/parity.py --check-duckdb # run cases on duckdb only, report pass/fail
"""
import argparse
import csv
import io
import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cases import CASES  # noqa: E402

DUCKDB_PY = "/home/garrett/workspace/goose/.venv-gt/bin/python"
BLOODDUCK_BIN = os.environ.get(
    "BLOODDUCK_BIN", os.path.join(os.path.dirname(HERE), "bloodduck-bin"))
TOL = 1e-9


# ---------------------------------------------------------------- duckdb side

def _duckdb_importable():
    try:
        import duckdb  # noqa: F401
        return True
    except ImportError:
        return False


def _duckdb_child():
    """Child mode: read {"setup": [...], "query": str} JSON on stdin, print rows."""
    payload = json.loads(sys.stdin.read())
    import duckdb
    con = duckdb.connect()
    for s in payload.get("setup", []):
        con.execute(s)
    rows = con.execute(payload["query"]).fetchall()
    print(json.dumps(rows, default=str))
    return 0


def run_duckdb(case):
    """Return duckdb result rows (list of tuples) for one case."""
    if _duckdb_importable():
        import duckdb
        con = duckdb.connect()
        try:
            for s in case.get("setup", []):
                con.execute(s)
            return con.execute(case["query"]).fetchall()
        finally:
            con.close()
    # fall back to the pinned duckdb interpreter as a child process
    p = subprocess.run([DUCKDB_PY, os.path.abspath(__file__), "--duckdb-child"],
                       input=json.dumps({"setup": case.get("setup", []),
                                         "query": case["query"]}),
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"duckdb child failed: {p.stderr.strip()}")
    return json.loads(p.stdout)


# -------------------------------------------------------------- bloodduck side

CSV_SENTINEL = "__bloodduck_parity_end__"
CSV_SENTINEL_SQL = f"SELECT '{CSV_SENTINEL}' AS {CSV_SENTINEL}"


def run_bloodduck(bin_path, case):
    """Return bloodduck result rows (list of rows of str|None) from CSV output."""
    stmts = list(case.get("setup", [])) + [case["query"], CSV_SENTINEL_SQL]
    sql = "; ".join(stmts)
    p = subprocess.run([bin_path, "--csv", "-c", sql],
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}: {p.stderr.strip()}")
    return parse_last_csv_block(p.stdout)


def parse_last_csv_block(text):
    """Parse the query's CSV result block (before the trailing sentinel)."""
    # The sentinel marks the end of the query result; don't split on blank lines
    # because a blank line is also a valid single-column NULL row.
    text = re.sub(rf"\n?{CSV_SENTINEL}\n{CSV_SENTINEL}\n$", "", text)
    if not text:
        return []
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) <= 1:
        return []  # header only (or nothing): zero result rows
    return [[None if cell == "" else cell for cell in (r or [""])]
            for r in rows[1:]]


# ------------------------------------------------------------------ comparison

def norm_expected(rows):
    """duckdb rows -> cells of None | ('float', f) | str."""
    out = []
    for r in rows:
        nr = []
        for v in r:
            if v is None:
                nr.append(None)
            elif isinstance(v, bool):
                nr.append("true" if v else "false")
            elif isinstance(v, float):
                nr.append(("float", v))
            else:
                nr.append(str(v))  # int -> str; Decimal/date/text -> str
        out.append(nr)
    return out


def _parse_float(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _float_bucket(f):
    if math.isnan(f):
        return (2, 0.0, "")
    if math.isinf(f):
        return (3, 0.0, "") if f > 0 else (1, 0.0, "")
    if abs(f) < 1e-15:
        f = 0.0  # print/compare -0.0 as 0
    return (1, f, "")


def sort_rows(rows):
    """In-place sort by canonical key; column typed float if any float expected."""
    if not rows:
        return
    ncols = len(rows[0])
    float_col = [False] * ncols
    for r in rows:
        for c, v in enumerate(r):
            if isinstance(v, tuple):
                float_col[c] = True

    def key(r):
        out = []
        for c, v in enumerate(r):
            if v is None:
                out.append((0, 0.0, ""))
            elif isinstance(v, tuple):
                out.append(_float_bucket(v[1]))
            elif float_col[c]:
                f = _parse_float(v)
                out.append(_float_bucket(f) if f is not None else (4, 0.0, v))
            else:
                out.append((1, 0.0, str(v)))
        return out

    rows.sort(key=key)


def cell_equal(exp, act):
    if exp is None:
        return act is None
    if isinstance(exp, tuple):  # ('float', f)
        if act is None:
            return False
        f = _parse_float(act)
        if f is None:
            return False
        v = exp[1]
        if math.isnan(v) or math.isinf(v):
            return (math.isnan(v) and math.isnan(f)) or \
                   (math.isinf(v) and math.isinf(f) and (v > 0) == (f > 0))
        if abs(f) < 1e-15:
            f = 0.0
        if abs(v) < 1e-15:
            v = 0.0
        return abs(v - f) <= TOL * max(1.0, abs(v), abs(f))
    return act == exp


def rows_equal(exp_rows, act_rows, order_sensitive):
    if len(exp_rows) != len(act_rows):
        return False
    if not order_sensitive:
        exp_rows = [list(r) for r in exp_rows]
        act_rows = [list(r) for r in act_rows]
        sort_rows(exp_rows)
        sort_rows(act_rows)
    for er, ar in zip(exp_rows, act_rows):
        if len(er) != len(ar):
            return False
        for e, a in zip(er, ar):
            if not cell_equal(e, a):
                return False
    return True


def fmt_cell(v):
    if v is None:
        return "NULL"
    if isinstance(v, tuple):
        f = v[1]
        return "0" if abs(f) < 1e-15 else repr(f)
    return str(v)


def fmt_rows(rows):
    if not rows:
        return ["  <no rows>"]
    return ["  " + ", ".join(fmt_cell(c) for c in r) for r in rows]


# ----------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-k", default=None, help="only cases whose name contains SUBSTR")
    ap.add_argument("--list", action="store_true", help="list case names and exit")
    ap.add_argument("--check-duckdb", action="store_true",
                    help="run cases on duckdb only and report pass/fail")
    ap.add_argument("--duckdb-child", action="store_true",
                    help=argparse.SUPPRESS)  # internal: subprocess helper
    args = ap.parse_args()

    if args.duckdb_child:
        return _duckdb_child()

    cases = CASES
    if args.k:
        cases = [c for c in CASES if args.k.lower() in c["name"].lower()]
    if args.list:
        for c in cases:
            print(c["name"])
        return 0

    if args.check_duckdb:
        failed = 0
        for c in cases:
            try:
                rows = run_duckdb(c)
                print(f"ok    {c['name']} ({len(rows)} rows)")
            except Exception as e:
                failed += 1
                print(f"FAIL  {c['name']}: {e}")
        total = len(cases)
        print(f"\n{total - failed}/{total} cases valid on duckdb")
        return 1 if failed else 0

    if not (os.path.isfile(BLOODDUCK_BIN) and os.access(BLOODDUCK_BIN, os.X_OK)):
        print(f"bloodduck binary not found or not executable: {BLOODDUCK_BIN}")
        print("Set BLOODDUCK_BIN=/path/to/bloodduck-bin, or build the cli package first.")
        return 2

    failures = []
    for c in cases:
        try:
            duck_rows = norm_expected(run_duckdb(c))
        except Exception as e:
            failures.append((c, None, None, f"duckdb error: {e}"))
            continue
        try:
            bd_rows = run_bloodduck(BLOODDUCK_BIN, c)
        except Exception as e:
            failures.append((c, duck_rows, None, str(e)))
            continue
        osens = c.get("order_sensitive", False)
        if not rows_equal(duck_rows, bd_rows, osens):
            failures.append((c, duck_rows, bd_rows, "row mismatch "
                             f"({'ordered' if osens else 'multiset'})"))

    for c, duck_rows, bd_rows, why in failures:
        print(f"\n=== FAIL {c['name']}: {why}")
        print(f"  setup: {c.get('setup', [])}")
        print(f"  query: {c['query']}")
        if duck_rows is not None:
            print("  expected (duckdb):")
            for line in fmt_rows(duck_rows):
                print(line)
        if bd_rows is not None:
            print("  actual (bloodduck):")
            for line in fmt_rows(bd_rows):
                print(line)

    total = len(cases)
    passed = total - len(failures)
    print(f"\n{passed}/{total} passed")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
