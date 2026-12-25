#!/usr/bin/env python3
"""bloodduck vs duckdb benchmark: lineitem-like Parquet + TPC-H Q6-style queries.

Generates tests/bench-data/lineitem.parquet (via duckdb python) and runs Q6 (filter +
aggregate) and a GROUP BY variant on duckdb-python and the bloodduck binary, reporting
wall seconds and peak RSS per engine (both measured as child processes via
/usr/bin/time -v when available).

Usage:
  python3 tests/bench.py [--rows N] [--skip-generate] [--no-group]
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "bench-data", "lineitem.parquet")
sys.path.insert(0, HERE)
from parity import ORACLE_1_4_PY, resolve_oracle  # noqa: E402

DUCKDB_PY = resolve_oracle()
BLOODDUCK_BIN = os.environ.get(
    "BLOODDUCK_BIN", os.path.join(os.path.dirname(HERE), "bloodduck-bin"))

Q6_WHERE = ("WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' "
            "AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24")
QUERIES = {
    "q6": f"SELECT sum(l_extendedprice * l_discount) AS revenue "
          f"FROM lineitem {Q6_WHERE}",
    "q6_group_by": f"SELECT l_returnflag, l_linestatus, "
                   f"sum(l_extendedprice * l_discount) AS revenue "
                   f"FROM lineitem {Q6_WHERE} "
                   f"GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus",
}

GEN_SQL = """
CREATE TABLE lineitem AS
SELECT
  (i % 6000000) + 1                    AS l_orderkey,
  (i % 200000) + 1                     AS l_partkey,
  (i % 10000) + 1                      AS l_suppkey,
  DATE '1992-01-01' + INTERVAL (i % 2100) DAY AS l_shipdate,
  (i % 50) + 1                         AS l_quantity,
  CAST(i % 101 AS DOUBLE) / 1000.0     AS l_discount,
  CAST(900 + (i % 99000) AS DOUBLE) / 100.0 AS l_extendedprice,
  CAST(i % 90 AS DOUBLE) / 1000.0      AS l_tax,
  CASE WHEN i % 3 = 0 THEN 'A' WHEN i % 3 = 1 THEN 'N' ELSE 'R' END AS l_returnflag,
  CASE WHEN i % 2 = 0 THEN 'O' ELSE 'F' END AS l_linestatus
FROM range({rows}) t(i);
COPY lineitem TO '{path}' (FORMAT PARQUET);
"""


def generate(rows):
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    sql = GEN_SQL.format(rows=rows, path=DATA)
    py = f"import duckdb; duckdb.execute({sql!r})"
    p = subprocess.run([DUCKDB_PY, "-c", py], capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"parquet generation failed:\n{p.stderr}")
    print(f"generated {DATA} ({rows:,} rows, "
          f"{os.path.getsize(DATA) / 1e6:.1f} MB)")


def parse_time_v(output):
    wall = rss_kb = None
    m = re.search(r"Elapsed \(wall clock\) time.*?:\s*([\d:.]+)", output)
    if m:
        parts = m.group(1).split(":")
        wall = sum(float(x) * 60 ** i for i, x in enumerate(reversed(parts)))
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", output)
    if m:
        rss_kb = int(m.group(1))
    return wall, rss_kb


def run_measured(cmd):
    """Run cmd as child; return (result_stdout, wall_s, peak_rss_mb)."""
    if shutil.which("/usr/bin/time"):
        cmd = ["/usr/bin/time", "-v"] + cmd
        t0 = time.monotonic()
        p = subprocess.run(cmd, capture_output=True, text=True)
        wall = time.monotonic() - t0
        if p.returncode != 0:
            sys.exit(f"{cmd[-1]} failed:\n{p.stderr}")
        tw, rss_kb = parse_time_v(p.stderr)
        return p.stdout, tw if tw is not None else wall, (rss_kb or 0) / 1024.0
    # fallback: resource.getrusage(RUSAGE_CHILDREN) delta
    import resource
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    t0 = time.monotonic()
    p = subprocess.run(cmd, capture_output=True, text=True)
    wall = time.monotonic() - t0
    if p.returncode != 0:
        sys.exit(f"{cmd[-1]} failed:\n{p.stderr}")
    rss_kb = max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss - before, 0)
    return p.stdout, wall, rss_kb / 1024.0


def file_query(sql):
    return sql.replace("FROM lineitem", f"FROM read_parquet('{DATA}')")


def checksum(text):
    return hashlib.md5(text.strip().encode()).hexdigest()[:12]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", type=int, default=2_000_000)
    ap.add_argument("--skip-generate", action="store_true")
    ap.add_argument("--no-group", action="store_true",
                    help="skip the GROUP BY variant")
    ap.add_argument("--inproc", action="store_true",
                    help="also print DuckDB in-process query time (ms)")
    ap.add_argument("--duckdb-1.4", dest="duckdb_1_4", action="store_true",
                    help=f"use the legacy 1.4.0 oracle ({ORACLE_1_4_PY})")
    args = ap.parse_args()
    global DUCKDB_PY
    if args.duckdb_1_4:
        DUCKDB_PY = ORACLE_1_4_PY

    if not args.skip_generate or not os.path.exists(DATA):
        generate(args.rows)
    names = ["q6"] + ([] if args.no_group else ["q6_group_by"])

    duck_script = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    duck_script.write(
        "import duckdb, sys\n"
        "con = duckdb.connect()\n"
        "rows = con.execute(sys.argv[1]).fetchall()\n"
        "for r in rows: sys.stdout.write('|'.join(str(v) for v in r) + '\\n')\n")
    duck_script.close()

    engines = [("duckdb", [DUCKDB_PY, duck_script.name])]
    if os.path.isfile(BLOODDUCK_BIN) and os.access(BLOODDUCK_BIN, os.X_OK):
        engines.append(("bloodduck", [BLOODDUCK_BIN, "--csv", "-c"]))
    else:
        print(f"note: bloodduck binary not found at {BLOODDUCK_BIN}; "
              "duckdb-only run\n")

    print(f"{'engine':<10} {'query':<13} {'wall_s':>8} {'peak_rss_mb':>12} "
          f"{'rows':>7}  checksum")
    for name in names:
        sql = file_query(QUERIES[name])
        for engine, base in engines:
            out, wall, rss = run_measured(base + [sql])
            lines = out.strip().splitlines()
            nrows = len(lines) - (1 if engine == "bloodduck" else 0)
            print(f"{engine:<10} {name:<13} {wall:>8.3f} {rss:>12.1f} "
                  f"{nrows:>7}  {checksum(out)}")

    if args.inproc:
        print("\nDuckDB in-process query time (5 warmups, 5 runs, median ms):")
        script = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
        script.write(
            "import duckdb, json, statistics, sys, time\n"
            "con = duckdb.connect()\n"
            "for name, sql in json.loads(sys.argv[1]):\n"
            "    for _ in range(5): con.execute(sql).fetchall()\n"
            "    ts = []\n"
            "    for _ in range(5):\n"
            "        t0 = time.perf_counter(); con.execute(sql).fetchall()\n"
            "        ts.append((time.perf_counter() - t0) * 1000.0)\n"
            "    print(f'duckdb     {name:<13} {statistics.median(ts):>8.1f} ms (min {min(ts):.1f})')\n")
        script.close()
        pairs = [(name, file_query(QUERIES[name])) for name in names]
        p = subprocess.run([DUCKDB_PY, script.name, json.dumps(pairs)],
                           capture_output=True, text=True)
        if p.returncode == 0:
            sys.stdout.write(p.stdout)
        else:
            print(p.stderr.strip())
        os.unlink(script.name)

    os.unlink(duck_script.name)


if __name__ == "__main__":
    main()
