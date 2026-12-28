#!/usr/bin/env python3
"""Perf wave 2 microbench: range() workloads at threads=1 and threads=8 (stdlib only).

Six fixed workloads (sum, count, GROUP BY, range join, ORDER BY DESC LIMIT, UNNEST of a
1M-row list), each run once per rep at threads=1 and threads=8 with SET threads=N in the
same -c string. Reps are interleaved so host noise spreads across workloads and threads.
Reports median wall time, peak RSS, output row count and a data-row checksum. Pass
--oracle to run the same matrix on the DuckDB oracle CLI and require identical checksums.

Default mode is the quick profile (all six workloads, 3 reps, bloodduck only). --quick
runs 1 rep; --oracle adds the oracle matrix.

Usage:
  python3 tests/perf_wave2.py [--oracle] [--quick] [--reps N] [--threads 1,8]
                              [--timeout SEC] [--oracle-bin PATH]
"""
import argparse
import hashlib
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DUCK_BIN = os.environ.get(
    "BLOODDUCK_BIN", os.path.join(REPO, "bloodduck-bin"))
ORACLE_BIN = os.environ.get(
    "DUCKDB_ORACLE_CLI",
    os.path.expanduser("~/.hermes/cache/scratch/duckdb-cli/duckdb"))

# range()'s column is named "range", so every query aliases it: t(i).
# UNNEST of a 1M-row list: baseline bloodduck clones the whole list per output row in the
# Unnest loop (exec/exec.blood), so one 1M-element list is O(n^2) and cannot be timed
# (100k elements: >60 s, 12 GB RSS). This form unnests 500k two-element lists into the
# same 1M output rows 0..999999 in order as
#   SELECT unnest(x) FROM (SELECT list(i) x FROM range(1000000) t(i))
# and is the form D's parallel/vectorized UNNEST work is measured on.
UNNEST_SQL = ("SELECT unnest(l) FROM "
              "(SELECT [2*i, 2*i+1] l FROM range(500000) t(i))")

WORKLOADS = [
    ("sum_range", "SELECT sum(i) FROM range(8000000) t(i)"),
    ("count_range", "SELECT count(*) FROM range(8000000)"),
    ("group_mod7", "SELECT i%7, count(*) FROM range(8000000) t(i) GROUP BY 1"),
    ("range_join", "SELECT sum(a.i+b.i) FROM range(2000000) a(i) "
                   "JOIN range(2000000) b(i) ON a.i=b.i"),
    ("order_desc_limit", "SELECT i FROM range(1000000) t(i) "
                         "ORDER BY i DESC LIMIT 5"),
    ("unnest_1m", UNNEST_SQL),
]


def parse_time_v(text):
    wall = rss_kb = None
    m = re.search(r"Elapsed \(wall clock\) time.*?:\s*([\d:.]+)", text)
    if m:
        parts = m.group(1).split(":")
        wall = sum(float(x) * 60 ** i for i, x in enumerate(reversed(parts)))
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    if m:
        rss_kb = int(m.group(1))
    return wall, rss_kb


def run_measured(cmd, timeout):
    """Run cmd as a child; return (stdout, wall_s, peak_rss_mb)."""
    tool = shutil.which("/usr/bin/time")
    t0 = time.monotonic()
    try:
        if tool:
            flag = "-l" if sys.platform == "darwin" else "-v"
            p = subprocess.run(["/usr/bin/time", flag] + cmd, capture_output=True,
                               text=True, timeout=timeout)
            wall = time.monotonic() - t0
            if p.returncode != 0:
                sys.exit(f"command failed ({p.returncode}): {' '.join(cmd[-1:])}\n"
                         f"{p.stderr[-2000:]}")
            if sys.platform == "darwin":
                m = re.search(r"(\d+)\s+maximum resident set size", p.stderr)
                rss_mb = (int(m.group(1)) / (1024.0 * 1024.0)) if m else 0.0
                return p.stdout, wall, rss_mb
            tw, rss_kb = parse_time_v(p.stderr)
            return p.stdout, tw if tw is not None else wall, (rss_kb or 0) / 1024.0
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        wall = time.monotonic() - t0
        if p.returncode != 0:
            sys.exit(f"command failed ({p.returncode}): {' '.join(cmd[-1:])}\n"
                     f"{p.stderr[-2000:]}")
        return p.stdout, wall, 0.0
    except subprocess.TimeoutExpired:
        sys.exit(f"timed out after {timeout}s: {cmd[-1]}")


def data_rows(out):
    """Drop the CSV header line the engines print; return (normalised data, row count)."""
    if "\n" not in out:
        return "", 0
    data = out.split("\n", 1)[1].rstrip("\n")
    if not data:
        return "", 0
    return data, len(data.split("\n"))


def bench(label, base, reps, threads, timeout):
    """Interleaved reps; return {(workload, threads): (median_s, peak_mb, digest, rows)}."""
    runs = {}
    for rep in range(reps):
        for name, sql in WORKLOADS:
            for th in threads:
                out, wall, rss = run_measured(base + [f"SET threads={th}; {sql}"],
                                              timeout)
                data, nrows = data_rows(out)
                digest = hashlib.md5(data.encode()).hexdigest()
                runs.setdefault((name, th), []).append((wall, rss, digest, nrows))
    summary = {}
    for key, rs in runs.items():
        digests = {d for _, _, d, _ in rs}
        if len(digests) != 1:
            sys.exit(f"{label} {key}: checksum changed across reps: "
                     f"{sorted(x[:12] for x in digests)}")
        walls = [w for w, _, _, _ in rs]
        summary[key] = (statistics.median(walls), max(r for _, r, _, _ in rs),
                        rs[0][2], rs[0][3])
    return summary


def verify(summaries, threads, check_oracle):
    """t1/t8 checksums must agree; with --oracle every engine must agree with oracle."""
    ref_label = "oracle" if check_oracle else next(iter(summaries))
    for name, _ in WORKLOADS:
        base = summaries[ref_label][(name, threads[0])]
        for label, summ in summaries.items():
            for th in threads:
                got = summ[(name, th)]
                if got[2] != base[2] or got[3] != base[3]:
                    sys.exit(f"checksum mismatch {label} {name} threads={th}: "
                             f"{got[2][:12]} ({got[3]} rows) vs {ref_label} "
                             f"{base[2][:12]} ({base[3]} rows)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--oracle", action="store_true",
                    help="also benchmark the DuckDB oracle CLI and compare checksums")
    ap.add_argument("--quick", action="store_true", help="1 rep instead of 3")
    ap.add_argument("--reps", type=int, default=None)
    ap.add_argument("--threads", default="1,8",
                    help="comma-separated thread counts (default 1,8)")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--oracle-bin", default=ORACLE_BIN)
    args = ap.parse_args()
    reps = args.reps if args.reps is not None else (1 if args.quick else 3)
    threads = [int(x) for x in args.threads.split(",") if x.strip()]
    if not os.path.isfile(DUCK_BIN) or not os.access(DUCK_BIN, os.X_OK):
        sys.exit(f"bloodduck binary not found or not executable: {DUCK_BIN}")
    engines = [("bloodduck", [DUCK_BIN, "--csv", "-c"])]
    if args.oracle:
        if not os.path.isfile(args.oracle_bin) or not os.access(args.oracle_bin, os.X_OK):
            sys.exit(f"oracle CLI not found: {args.oracle_bin}")
        engines.append(("oracle", [args.oracle_bin, "-no-agent", "-csv", "-c"]))

    summaries = {}
    for label, base in engines:
        summaries[label] = bench(label, base, reps, threads, args.timeout)

    verify(summaries, threads, args.oracle)

    print(f"reps={reps}  interleaved  wall includes process startup")
    print(f"{'engine':<10} {'workload':<17} {'thr':>3} {'median_s':>9} "
          f"{'peak_rss_mb':>12} {'rows':>8}  checksum")
    for label, _ in engines:
        for name, _ in WORKLOADS:
            for th in threads:
                wall, rss, digest, nrows = summaries[label][(name, th)]
                print(f"{label:<10} {name:<17} {th:>3} {wall:>9.3f} "
                      f"{rss:>12.1f} {nrows:>8}  {digest[:12]}")
    if args.oracle:
        print("\nmedian wall ratio bloodduck / oracle (threads=1, threads=8):")
        for name, _ in WORKLOADS:
            ratios = []
            for th in threads:
                bw = summaries["bloodduck"][(name, th)][0]
                ow = summaries["oracle"][(name, th)][0]
                ratios.append(f"{bw / ow:.2f}x" if ow > 0 else "n/a")
            print(f"  {name:<17} " + "  ".join(ratios))


if __name__ == "__main__":
    main()
