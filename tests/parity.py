#!/usr/bin/env python3
"""Bloodduck vs DuckDB 2.0.1 parity harness.

Runs every case in tests/cases.py on duckdb-python (golden) and on the bloodduck
binary (`BIN --csv -c "<setup...; query>"`), compares VALUES only (headers ignored).
Exit 0 only if all cases pass.

Known DuckDB 2.0.1 oracle notes (vs 1.4.0 unless noted; see docs/v20-p0-triage.md):
- `//` and `%` by zero are errors by default (1.4.0 returned NULL); bloodduck still
  returns NULL, so `int_div_mod_by_zero_null` is the only KNOWN_2_0_DELTAS xfail.
- `1 / 0` is still DOUBLE inf.
- `round(double, n)` rounds the exact binary value (2.675 -> 2.67, was 2.68).
- date_trunc always returns TIMESTAMP.
- W1 functions: `format`/`printf` enforce type specifiers, sign options and
  unmatched-brace errors, render DATE/TIMESTAMP as ISO, use half-even `%.0f`, and
  cap huge widths/precisions at 1e6 (2.0.1 caps at INT_MAX); `bar` width must be
  in [1, 1000]; `path_join` rejects any absolute second path; `random`/`setseed`
  are unregistered until session-local RNG state exists.

Known-failure allowance: against a 2.0.1 oracle (and only then, and not with
--strict), cases named in KNOWN_2_0_DELTAS are reported as XFAIL and do not fail
the run. Exit 0 iff every non-xfail case passes; --strict exits 1 on any failure,
and with a non-2.0.1 oracle (e.g. --duckdb-1.4) the allowance is off.

Usage:
  python3 tests/parity.py                    # full parity run against 2.0.1
  python3 tests/parity.py -k join            # only cases whose name contains 'join'
  python3 tests/parity.py --list             # list case names
  python3 tests/parity.py --check-duckdb     # run cases on duckdb only, report pass/fail
  python3 tests/parity.py --strict           # no known-2.0.1-delta allowance
  DUCKDB_ORACLE=/path/python tests/parity.py # another oracle interpreter
  python3 tests/parity.py --duckdb-1.4       # legacy 1.4.0 oracle

Oracle resolution: DUCKDB_ORACLE verbatim if set; else ORACLE_2_0_PY if that path
exists; else sys.executable. In-process `import duckdb` is used only when its
__version__ equals the resolved oracle's version; otherwise the oracle runs as a
child process. --check-duckdb checks the oracle itself and is not xfail-aware.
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

ORACLE_2_0_PY = "/home/garrett/.venvs/duckdb-2.0/bin/python"
ORACLE_1_4_PY = "/home/garrett/workspace/goose/.venv-gt/bin/python"  # legacy, --duckdb-1.4
ORACLE_2_0_VERSION = "2.0.1"

# Known 2.0.1 oracle deltas buckdb has not adopted yet: case name -> (reason, backlog).
KNOWN_2_0_DELTAS = {
    "int_div_mod_by_zero_null":
        "2.0.1 makes // and % by zero errors by default; buckdb returns NULL (1.4.0 rule) [backlog P4/P8]",
}


def resolve_oracle():
    """DUCKDB_ORACLE verbatim if set, else ORACLE_2_0_PY if present, else this python."""
    env = os.environ.get("DUCKDB_ORACLE")
    if env:
        return env
    if os.path.exists(ORACLE_2_0_PY):
        return ORACLE_2_0_PY
    return sys.executable


DUCKDB_PY = resolve_oracle()
BLOODDUCK_BIN = os.environ.get(
    "BLOODDUCK_BIN", os.path.join(os.path.dirname(HERE), "bloodduck-bin"))
TOL = 1e-9


# ---------------------------------------------------------------- duckdb side

_oracle_ver = None


def set_oracle(path):
    """Point the duckdb side at another interpreter (env DUCKDB_ORACLE / --duckdb-1.4)."""
    global DUCKDB_PY, _oracle_ver
    DUCKDB_PY, _oracle_ver = path, None


def oracle_duckdb_version():
    """duckdb version of the chosen oracle, cached; '' if it cannot be queried."""
    global _oracle_ver
    if _oracle_ver is None:
        try:
            p = subprocess.run(
                [DUCKDB_PY, "-c", "import duckdb; print(duckdb.__version__)"],
                capture_output=True, text=True, timeout=60)
            _oracle_ver = p.stdout.strip() if p.returncode == 0 else ""
        except OSError:
            _oracle_ver = ""
    return _oracle_ver


def duckdb_importable():
    """True only if this interpreter's duckdb matches the chosen oracle's version."""
    try:
        import duckdb
    except ImportError:
        return False
    # version guard: a stray duckdb here must not silently override the oracle
    return duckdb.__version__ == oracle_duckdb_version()


def xfail_enabled(strict):
    """Known 2.0.1 deltas are excused only against a 2.0.1 oracle and not --strict."""
    return not strict and oracle_duckdb_version() == ORACLE_2_0_VERSION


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
    if duckdb_importable():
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
CSV_START = "__bloodduck_parity_start__"
CSV_START_SQL = f"SELECT '{CSV_START}' AS {CSV_START}"


def split_last_statement(sql):
    """Split a SQL string into (prefix statements, final statement)."""
    parts = []
    buf = []
    quote = None
    i = 0
    while i < len(sql):
        ch = sql[i]
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                if i + 1 < len(sql) and sql[i + 1] == quote:
                    buf.append(sql[i + 1])
                    i += 1
                else:
                    quote = None
        elif ch == "'" or ch == '"':
            quote = ch
            buf.append(ch)
        elif ch == ";":
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
        else:
            buf.append(ch)
        i += 1
    part = "".join(buf).strip()
    if part:
        parts.append(part)
    if not parts:
        return "", sql
    return "; ".join(parts[:-1]), parts[-1]


def run_bloodduck(bin_path, case):
    """Return bloodduck result rows (list of rows of str|None) from CSV output."""
    prefix, last = split_last_statement(case["query"])
    stmts = list(case.get("setup", []))
    if prefix:
        stmts.append(prefix)
    stmts += [CSV_START_SQL, last, CSV_SENTINEL_SQL]
    sql = "; ".join(stmts)
    p = subprocess.run([bin_path, "--csv", "-c", sql],
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}: {p.stderr.strip()}")
    return parse_last_csv_block(p.stdout)


def parse_last_csv_block(text):
    """Parse the query's CSV result block (between start marker and sentinel)."""
    # Setup DML now emits Count blocks, so find the query block by its start marker;
    # don't split on blank lines because a blank line is also a single-column NULL row.
    start_block = f"{CSV_START}\n{CSV_START}\n"
    si = text.rfind(start_block)
    if si >= 0:
        text = text[si + len(start_block):]
        if text.startswith("\n"):
            text = text[1:]
    text = re.sub(rf"\n?{CSV_SENTINEL}\n{CSV_SENTINEL}\n$", "", text)
    if not text:
        return []
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) <= 1:
        return []  # header only (or nothing): zero result rows
    return [[None if cell == "" else cell for cell in (r or [""])]
            for r in rows[1:]]


# ------------------------------------------------------------------ comparison

def _fmt_array_cell(x):
    """Fixed-size ARRAY cells arrive from duckdb-python as tuples; render them
    with the same bracketed display bloodduck uses ([1, NULL])."""
    if x is None:
        return "NULL"
    if isinstance(x, tuple):
        return "[" + ", ".join(_fmt_array_cell(y) for y in x) + "]"
    if isinstance(x, bool):
        return "true" if x else "false"
    return str(x)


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
            elif isinstance(v, tuple):
                nr.append(_fmt_array_cell(v))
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
    ap.add_argument("--duckdb-1.4", dest="duckdb_1_4", action="store_true",
                    help=f"use the legacy 1.4.0 oracle ({ORACLE_1_4_PY})")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 on any failure, including known 2.0.1 deltas (KNOWN_2_0_DELTAS)")
    ap.add_argument("--duckdb-child", action="store_true",
                    help=argparse.SUPPRESS)  # internal: subprocess helper
    args = ap.parse_args()

    if args.duckdb_child:
        return _duckdb_child()
    if args.duckdb_1_4:
        set_oracle(ORACLE_1_4_PY)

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

    xfails = []
    if xfail_enabled(args.strict):
        hard = []
        for item in failures:
            (xfails if item[0]["name"] in KNOWN_2_0_DELTAS else hard).append(item)
        failures = hard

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

    for c, _duck_rows, _bd_rows, why in xfails:
        print(f"\n=== XFAIL {c['name']}: {KNOWN_2_0_DELTAS[c['name']]} ({why})")

    total = len(cases)
    passed = total - len(failures) - len(xfails)
    xnote = f", {len(xfails)} known xfail" if xfails else ""
    print(f"\n{passed}/{total} passed{xnote}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
