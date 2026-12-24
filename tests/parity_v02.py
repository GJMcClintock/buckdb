#!/usr/bin/env python3
"""Bloodduck v0.2 vs DuckDB 1.4.0 parity harness.

Same contract as tests/parity.py, but runs tests/cases_v02.py (the v0.2 "beyond goose"
ledger). Compares VALUES only (headers ignored), float tolerance 1e-9, ordered or multiset.

Extras beyond parity.py:
- `{TMP}` in a case's setup/query is replaced with a fresh per-run temp dir under /tmp
  (used by COPY TO cases; each engine gets its own dir so file writes never collide).
- `expect_error` cases: both engines must fail; bloodduck stderr must contain the substring.
- `skip_duckdb` cases are skipped in --check-duckdb (none currently).
- `--baseline` tolerates failing bloodduck comparisons (prints failures + summary, exit 0
  when the binary exists) since v0.2 features are not implemented yet.
- `--summary-only` prints only the failing case names and the summary.

Usage:
  python3 tests/parity_v02.py                  # full parity run (dumps + exit 1 on failures)
  python3 tests/parity_v02.py -k win           # filter by name substring
  python3 tests/parity_v02.py --list           # list case names
  python3 tests/parity_v02.py --check-duckdb   # run cases on duckdb only, report pass/fail
  python3 tests/parity_v02.py --summary-only   # failing names + summary only
  python3 tests/parity_v02.py --baseline       # tolerate bloodduck failures, exit 0
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cases_v02 import CASES_V02  # noqa: E402
from parity import (  # noqa: E402
    BLOODDUCK_BIN,
    CSV_SENTINEL_SQL,
    DUCKDB_PY,
    fmt_rows,
    norm_expected,
    parse_last_csv_block,
    rows_equal,
)

TMP_TOKEN = "{TMP}"


# ---------------------------------------------------------------- case helpers

def prepare(case, tmpdir):
    """Substitute {TMP} in setup/query for one engine run."""
    rep = lambda s: s.replace(TMP_TOKEN, tmpdir)
    return [rep(s) for s in case.get("setup", [])], rep(case["query"])


# ---------------------------------------------------------------- duckdb side

def _duckdb_importable():
    try:
        import duckdb  # noqa: F401
        return True
    except ImportError:
        return False


def _duckdb_exec(case):
    """Run one case with duckdb. Returns (rows, error_str_or_None)."""
    tmpdir = tempfile.mkdtemp(prefix="bdv02-d-")
    try:
        setup, query = prepare(case, tmpdir)
        con = __import__("duckdb").connect()
        try:
            try:
                for s in setup:
                    con.execute(s)
                return con.execute(query).fetchall(), None
            except Exception as e:
                return None, str(e)
        finally:
            con.close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _duckdb_child():
    payload = json.loads(sys.stdin.read())
    rows, err = _duckdb_exec(payload)
    print(json.dumps({"rows": rows, "error": err}, default=str))
    return 0


def run_duckdb(case):
    """Return (rows, error_str_or_None) for one case on duckdb 1.4.0."""
    if _duckdb_importable():
        return _duckdb_exec(case)
    p = subprocess.run([DUCKDB_PY, os.path.abspath(__file__), "--duckdb-child"],
                       input=json.dumps(case), capture_output=True, text=True,
                       timeout=60)
    if p.returncode != 0:
        return None, f"duckdb child failed: {p.stderr.strip()}"
    out = json.loads(p.stdout)
    return out["rows"], out["error"]


# -------------------------------------------------------------- bloodduck side

def run_bloodduck(bin_path, case):
    """Return bloodduck rows, or None for an expect_error case that failed as required.

    Raises RuntimeError on unexpected exit status / missing expect_error substring.
    """
    tmpdir = tempfile.mkdtemp(prefix="bdv02-b-")
    try:
        setup, query = prepare(case, tmpdir)
        sql = "; ".join(setup + [query, CSV_SENTINEL_SQL])
        p = subprocess.run([bin_path, "--csv", "-c", sql],
                           capture_output=True, text=True, timeout=60)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if case.get("expect_error"):
        if p.returncode == 0:
            raise RuntimeError("expected an error, but bloodduck succeeded")
        want = case["expect_error"]
        if want and want not in p.stderr:
            raise RuntimeError(f"stderr missing {want!r}: {p.stderr.strip()}")
        return None
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}: {p.stderr.strip()}")
    return parse_last_csv_block(p.stdout)


# ----------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-k", default=None, help="only cases whose name contains SUBSTR")
    ap.add_argument("--list", action="store_true", help="list case names and exit")
    ap.add_argument("--check-duckdb", action="store_true",
                    help="run cases on duckdb only and report pass/fail")
    ap.add_argument("--summary-only", action="store_true",
                    help="print only failing case names and the summary")
    ap.add_argument("--baseline", action="store_true",
                    help="tolerate bloodduck failures (exit 0 if binary exists)")
    ap.add_argument("--duckdb-child", action="store_true",
                    help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.duckdb_child:
        return _duckdb_child()

    cases = CASES_V02
    if args.k:
        cases = [c for c in CASES_V02 if args.k.lower() in c["name"].lower()]
    if args.list:
        for c in cases:
            print(c["name"])
        return 0

    if args.check_duckdb:
        failed = skipped = 0
        for c in cases:
            if c.get("skip_duckdb"):
                skipped += 1
                print(f"skip  {c['name']} (skip_duckdb)")
                continue
            rows, err = run_duckdb(c)
            if c.get("expect_error"):
                if err is None:
                    failed += 1
                    print(f"FAIL  {c['name']}: expected duckdb error, got {len(rows)} rows")
                else:
                    print(f"ok    {c['name']} (expected error: {err.splitlines()[0][:60]})")
                continue
            if err is not None:
                failed += 1
                print(f"FAIL  {c['name']}: {err.splitlines()[0]}")
            else:
                print(f"ok    {c['name']} ({len(rows)} rows)")
        total = len(cases) - skipped
        print(f"\n{total - failed}/{total} cases valid on duckdb")
        return 1 if failed else 0

    if not (os.path.isfile(BLOODDUCK_BIN) and os.access(BLOODDUCK_BIN, os.X_OK)):
        print(f"bloodduck binary not found or not executable: {BLOODDUCK_BIN}")
        print("Set BLOODDUCK_BIN=/path/to/bloodduck-bin, or build the cli package first.")
        return 2

    failures = []
    skipped = 0
    for c in cases:
        if c.get("skip_duckdb"):
            skipped += 1
            continue
        duck_rows, duck_err = run_duckdb(c)
        if c.get("expect_error"):
            if duck_err is None:
                failures.append((c, None, None,
                                 f"duckdb did not fail (expect_error {c['expect_error']!r})"))
                continue
            try:
                run_bloodduck(BLOODDUCK_BIN, c)
            except Exception as e:
                failures.append((c, None, None, str(e)))
            continue
        if duck_err is not None:
            failures.append((c, None, None, f"duckdb error: {duck_err}"))
            continue
        duck_rows = norm_expected(duck_rows)
        try:
            bd_rows = run_bloodduck(BLOODDUCK_BIN, c)
        except Exception as e:
            failures.append((c, duck_rows, None, str(e)))
            continue
        osens = c.get("order_sensitive", False)
        if not rows_equal(duck_rows, bd_rows, osens):
            failures.append((c, duck_rows, bd_rows, "row mismatch "
                             f"({'ordered' if osens else 'multiset'})"))

    if not args.summary_only:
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

    total = len(cases) - skipped
    passed = total - len(failures)
    if args.summary_only:
        for c, _d, _b, why in failures:
            print(f"FAIL {c['name']}: {why}")
    print(f"\n{passed}/{total} passed")
    if failures and not args.baseline:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
