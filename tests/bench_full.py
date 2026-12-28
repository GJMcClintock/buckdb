#!/usr/bin/env python3
"""Comprehensive BuckDB CLI vs DuckDB 2.0.1 CLI benchmark.

Measures binary size (raw / stripped / gzip -9), startup floor, Parquet and CSV
scaling, and thread scaling, verifying that both engines return the same result
for every query. Test datasets are generated with the DuckDB 2.0.1 CLI itself;
no third-party Python packages are required.
"""
import argparse
import csv
import gzip
import io
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_ORACLE = "/home/garrett/.hermes/bin/duckdb-cli-2.0.1"
TQ = "/usr/bin/time"

Q6_WHERE = (
    "WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' "
    "AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"
)

LINEITEM_SELECT = """SELECT
  (i % 6000000) + 1                            AS l_orderkey,
  (i % 200000) + 1                             AS l_partkey,
  (i % 10000) + 1                              AS l_suppkey,
  DATE '1992-01-01' + INTERVAL (i % 2100) DAY  AS l_shipdate,
  (i % 50) + 1                                 AS l_quantity,
  CAST(i % 101 AS DOUBLE) / 1000.0             AS l_discount,
  CAST(900 + (i % 99000) AS DOUBLE) / 100.0    AS l_extendedprice,
  CAST(i % 90 AS DOUBLE) / 1000.0              AS l_tax,
  CASE WHEN i % 3 = 0 THEN 'A' WHEN i % 3 = 1 THEN 'N' ELSE 'R' END AS l_returnflag,
  CASE WHEN i % 2 = 0 THEN 'O' ELSE 'F' END    AS l_linestatus
FROM range({rows}) t(i)"""

SUPPLIER_SELECT = """SELECT
  (i % 10000) + 1                              AS s_suppkey,
  (i % 25)                                    AS s_nationkey,
  CAST(1000 + (i % 50000) AS DOUBLE) / 100.0  AS s_acctbal
FROM range(10000) t(i)"""


def sql_str(path):
    return path.replace("'", "''")


def queries_for(lineitem, supplier=None, csv_input=False):
    li = "read_csv_auto" if csv_input else "read_parquet"
    src = f"{li}('{sql_str(lineitem)}')"
    out = {
        "q6_filter_agg": (
            "SELECT sum(l_extendedprice * l_discount) AS revenue "
            f"FROM {src} {Q6_WHERE}"
        ),
        "q6_group_by": (
            "SELECT l_returnflag, l_linestatus, sum(l_extendedprice * l_discount) AS revenue "
            f"FROM {src} {Q6_WHERE} "
            "GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus"
        ),
        "high_card_group": (
            "SELECT l_suppkey, count(*) AS cnt, sum(l_extendedprice) AS total "
            f"FROM {src} GROUP BY l_suppkey ORDER BY total DESC, l_suppkey ASC LIMIT 20"
        ),
        "top_n_order": (
            "SELECT l_orderkey, l_extendedprice "
            f"FROM {src} ORDER BY l_extendedprice DESC, l_orderkey ASC LIMIT 100"
        ),
    }
    if supplier is not None:
        out["hash_join"] = (
            "SELECT s.s_nationkey, count(*) AS cnt, sum(l.l_extendedprice) AS rev "
            f"FROM read_parquet('{sql_str(lineitem)}') l "
            f"JOIN read_parquet('{sql_str(supplier)}') s ON l.l_suppkey = s.s_suppkey "
            "WHERE l.l_quantity < 10 GROUP BY s.s_nationkey ORDER BY s.s_nationkey"
        )
    return out


def cli_cmd(bin_path, sql):
    # -csv implies -no-agent for both shells; pass both so output is always CSV.
    return [bin_path, "-csv", "-no-agent", "-c", sql]


def run_measured(cmd, timeout=1800):
    """Run cmd; return (stdout, wall_s, peak_rss_mb)."""
    if os.path.exists(TQ):
        flag = "-l" if sys.platform == "darwin" else "-v"
        t0 = time.monotonic()
        p = subprocess.run([TQ, flag] + cmd, capture_output=True, text=True, timeout=timeout)
        wall = time.monotonic() - t0
        if p.returncode != 0:
            raise RuntimeError(f"command failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr[-2000:]}")
        if sys.platform == "darwin":
            m = re.search(r"(\d+)\s+maximum resident set size", p.stderr)
            rss_mb = (int(m.group(1)) / (1024.0 * 1024.0)) if m else 0.0
        else:
            m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", p.stderr)
            rss_mb = (int(m.group(1)) / 1024.0) if m else 0.0
        return p.stdout, wall, rss_mb
    # Fallback when /usr/bin/time is absent: wall only, RSS is a process-lifetime max.
    t0 = time.monotonic()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
    wall = time.monotonic() - t0
    if p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr[-2000:]}")
    import resource
    rss_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return p.stdout, wall, rss_kb / 1024.0


def run_oracle(oracle, sql):
    p = subprocess.run(cli_cmd(oracle, sql), capture_output=True, text=True, timeout=1800)
    if p.returncode != 0:
        raise RuntimeError(f"oracle failed ({p.returncode}): {sql}\n{p.stderr[-2000:]}")
    return p.stdout


def binary_sizes(path):
    raw = os.path.getsize(path)
    stripped = None
    with tempfile.TemporaryDirectory() as td:
        cp = os.path.join(td, os.path.basename(path))
        shutil.copy2(path, cp)
        strip = shutil.which("strip")
        if strip:
            r = subprocess.run([strip, cp], capture_output=True)
            if r.returncode == 0:
                stripped = os.path.getsize(cp)
        gz = os.path.join(td, "bin.gz")
        with open(path, "rb") as src, gzip.open(gz, "wb", compresslevel=9) as dst:
            shutil.copyfileobj(src, dst)
        gz_bytes = os.path.getsize(gz)
    mb = lambda n: round(n / 1e6, 3) if n is not None else None
    return {
        "raw_bytes": raw, "raw_mb": mb(raw),
        "stripped_bytes": stripped, "stripped_mb": mb(stripped),
        "gzip9_bytes": gz_bytes, "gzip9_mb": mb(gz_bytes),
    }


def startup_bench(bin_path, runs=5):
    times, rss = [], []
    for _ in range(runs):
        _, wall, r = run_measured(cli_cmd(bin_path, "SELECT 1"))
        times.append(wall * 1000.0)
        rss.append(r)
    return {
        "median_ms": round(statistics.median(times), 3),
        "peak_rss_mb": round(max(rss), 3),
        "runs_ms": [round(t, 3) for t in times],
    }


def bench_query(bin_path, sql, reps):
    walls, rss = [], []
    out = ""
    for _ in range(reps):
        out, wall, r = run_measured(cli_cmd(bin_path, sql))
        walls.append(wall)
        rss.append(r)
    return {
        "median_s": round(statistics.median(walls), 6),
        "peak_rss_mb": round(max(rss), 3),
        "reps_s": [round(w, 6) for w in walls],
    }, out


def parse_csv(text):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return [], []
    return rows[0], rows[1:]


def numeric(s):
    try:
        return "int", int(s)
    except ValueError:
        pass
    try:
        return "float", float(s)
    except ValueError:
        return None


def values_equal(a, b):
    na, nb = numeric(a), numeric(b)
    if na is None or nb is None:
        return a == b
    if na[0] == "int" and nb[0] == "int":
        return na[1] == nb[1]
    fa, fb = float(na[1]), float(nb[1])
    return abs(fa - fb) <= 1e-6 * max(abs(fa), abs(fb), 1e-12)


def compare_results(oracle_text, buck_text):
    """Return (ok, message, oracle_rows)."""
    oh, orows = parse_csv(oracle_text)
    bh, brows = parse_csv(buck_text)
    if oh != bh:
        return False, f"header mismatch: {oh} != {bh}", len(orows)
    if len(orows) != len(brows):
        return False, f"row count mismatch: {len(orows)} != {len(brows)}", len(orows)
    for i, (ra, rb) in enumerate(zip(orows, brows)):
        if len(ra) != len(rb):
            return False, f"row {i} column count mismatch: {ra} != {rb}", len(orows)
        for j, (a, b) in enumerate(zip(ra, rb)):
            if not values_equal(a, b):
                return False, f"row {i} col {j} ({oh[j]}): {a!r} != {b!r}", len(orows)
    return True, None, len(orows)


def ensure_lineitem(oracle, path, rows, fmt):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sel = LINEITEM_SELECT.format(rows=rows)
    if fmt == "parquet":
        sql = f"COPY ({sel}) TO '{sql_str(path)}' (FORMAT PARQUET);"
    else:
        sql = f"COPY ({sel}) TO '{sql_str(path)}' (FORMAT CSV, HEADER);"
    run_oracle(oracle, sql)
    return True


def ensure_supplier(oracle, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sql = f"COPY ({SUPPLIER_SELECT}) TO '{sql_str(path)}' (FORMAT PARQUET);"
    run_oracle(oracle, sql)
    return True


def parse_volume_list(text):
    out = []
    for part in text.split(","):
        part = part.strip()
        if part:
            out.append(int(part))
    return out


class Bench:
    def __init__(self, oracle, buckdb, reps, data_dir, skip_generate):
        self.oracle = oracle
        self.buckdb = buckdb
        self.reps = reps
        self.data_dir = data_dir
        self.skip_generate = skip_generate
        self.generated = set()
        self.mismatches = []
        self.results = {}

    def maybe_generate(self, path, fn):
        if not self.skip_generate:
            if fn():
                self.generated.add(path)
        if not os.path.exists(path):
            raise SystemExit(f"missing dataset {path} (run without --skip-generate)")

    def lineitem_path(self, volume, ext):
        return os.path.join(self.data_dir, f"lineitem_{volume}.{ext}")

    def supplier_path(self):
        return os.path.join(self.data_dir, "supplier_10k.parquet")

    def query_suite(self, lineitem, supplier, names=None):
        base, ref_out = {}, {}
        qmap = queries_for(lineitem, supplier)
        for name in (names or qmap.keys()):
            sql = qmap[name]
            o_out = run_oracle(self.oracle, sql)
            o_stats, _ = bench_query(self.oracle, sql, self.reps)
            b_stats, b_out = bench_query(self.buckdb, sql, self.reps)
            ok, msg, nrows = compare_results(o_out, b_out)
            if not ok:
                self.mismatches.append(f"{name}: {msg}")
            entry = {
                "query": name,
                "verified": ok,
                "mismatch": msg,
                "engines": {
                    "duckdb": dict(o_stats, rows=nrows),
                    "buckdb": dict(b_stats, rows=len(parse_csv(b_out)[1])),
                },
            }
            base[name] = entry
            ref_out[name] = o_out
        return base, ref_out

    def run_binary_and_startup(self):
        sizes = {}
        for engine, path in (("duckdb", self.oracle), ("buckdb", self.buckdb)):
            sizes[engine] = binary_sizes(path)
        self.results["binary_size"] = sizes

        startup = {}
        for engine, path in (("duckdb", self.oracle), ("buckdb", self.buckdb)):
            startup[engine] = startup_bench(path)
        self.results["startup"] = startup

        print("\n== Binary size ==")
        print(f"{'engine':<8} {'raw_MB':>9} {'stripped_MB':>12} {'gzip9_MB':>10}")
        for engine in ("duckdb", "buckdb"):
            s = sizes[engine]
            sm = f"{s['stripped_mb']:>12.2f}" if s["stripped_mb"] is not None else f"{'n/a':>12}"
            print(f"{engine:<8} {s['raw_mb']:>9.2f} {sm} {s['gzip9_mb']:>10.2f}")

        print("\n== Startup floor (SELECT 1, 5 runs) ==")
        print(f"{'engine':<8} {'median_ms':>10} {'peak_rss_MB':>12}")
        for engine in ("duckdb", "buckdb"):
            s = startup[engine]
            print(f"{engine:<8} {s['median_ms']:>10.2f} {s['peak_rss_mb']:>12.2f}")

    def run_parquet(self, volumes):
        supplier = self.supplier_path()
        self.maybe_generate(supplier, lambda: ensure_supplier(self.oracle, supplier))
        section = []
        for vol in volumes:
            path = self.lineitem_path(vol, "parquet")
            self.maybe_generate(path, lambda p=path, v=vol: ensure_lineitem(self.oracle, p, v, "parquet"))
            file_mb = round(os.path.getsize(path) / 1e6, 3)
            print(f"\n== Parquet {vol:,} rows ({file_mb:.2f} MB) ==")
            queries, _ = self.query_suite(path, supplier)
            section.append({
                "volume": vol,
                "file_mb": file_mb,
                "queries": list(queries.values()),
            })
            self.print_queries(queries)
        self.results["parquet"] = section

    def run_csv(self, volumes):
        section = []
        for vol in volumes:
            path = self.lineitem_path(vol, "csv")
            self.maybe_generate(path, lambda p=path, v=vol: ensure_lineitem(self.oracle, p, v, "csv"))
            file_mb = round(os.path.getsize(path) / 1e6, 3)
            print(f"\n== CSV {vol:,} rows ({file_mb:.2f} MB) ==")
            qmap = queries_for(path, csv_input=True)
            sql = qmap["q6_filter_agg"]
            o_out = run_oracle(self.oracle, sql)
            o_stats, _ = bench_query(self.oracle, sql, self.reps)
            b_stats, b_out = bench_query(self.buckdb, sql, self.reps)
            ok, msg, nrows = compare_results(o_out, b_out)
            if not ok:
                self.mismatches.append(f"csv_filter_agg@{vol}: {msg}")
            entry = {
                "query": "csv_filter_agg",
                "verified": ok,
                "mismatch": msg,
                "engines": {
                    "duckdb": dict(o_stats, rows=nrows),
                    "buckdb": dict(b_stats, rows=len(parse_csv(b_out)[1])),
                },
            }
            self.print_queries({"csv_filter_agg": entry})
            section.append({"volume": vol, "file_mb": file_mb, "queries": [entry]})
        self.results["csv"] = section

    def run_threads(self, volume):
        path = self.lineitem_path(volume, "parquet")
        supplier = self.supplier_path()
        self.maybe_generate(path, lambda: ensure_lineitem(self.oracle, path, volume, "parquet"))
        self.maybe_generate(supplier, lambda: ensure_supplier(self.oracle, supplier))
        qmap = queries_for(path, supplier)
        names = ["q6_filter_agg", "q6_group_by", "hash_join"]
        print(f"\n== Thread scaling (Parquet {volume:,} rows, threads 1 vs 8) ==")
        print(f"{'query':<16} {'threads':>7} {'engine':<7} {'median_s':>9} {'rss_MB':>8} {'match':>6}")
        section = []
        for name in names:
            entry = {"query": name, "verified": True, "mismatch": None, "runs": []}
            for threads in (1, 8):
                sql = f"SET threads={threads}; {qmap[name]}"
                o_out = run_oracle(self.oracle, sql)
                o_stats, _ = bench_query(self.oracle, sql, self.reps)
                b_stats, b_out = bench_query(self.buckdb, sql, self.reps)
                ok, msg, nrows = compare_results(o_out, b_out)
                if not ok:
                    entry["verified"] = False
                    entry["mismatch"] = f"threads={threads}: {msg}"
                    self.mismatches.append(f"{name}@{volume}/threads={threads}: {msg}")
                entry["runs"].append({
                    "threads": threads,
                    "engines": {
                        "duckdb": dict(o_stats, rows=nrows),
                        "buckdb": dict(b_stats, rows=len(parse_csv(b_out)[1])),
                    },
                })
                for engine, stats in (("duckdb", o_stats), ("buckdb", b_stats)):
                    print(f"{name:<16} {threads:>7} {engine:<7} {stats['median_s']:>9.3f} "
                          f"{stats['peak_rss_mb']:>8.1f} {'ok' if ok else 'FAIL':>6}")
            section.append(entry)
        self.results["threads"] = {"volume": volume, "queries": section}

    def print_queries(self, queries):
        print(f"{'query':<18} {'engine':<7} {'median_s':>9} {'rss_MB':>8} {'rows':>7} {'match':>6}")
        for name, q in queries.items():
            for engine in ("duckdb", "buckdb"):
                s = q["engines"][engine]
                print(f"{name:<18} {engine:<7} {s['median_s']:>9.3f} {s['peak_rss_mb']:>8.1f} "
                      f"{s['rows']:>7} {'ok' if q['verified'] else 'FAIL':>6}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--buckdb-bin", default=os.environ.get("BLOODDUCK_BIN", os.path.join(REPO, "bloodduck-bin")))
    ap.add_argument("--oracle-bin", default=os.environ.get("DUCKDB_ORACLE_CLI", DEFAULT_ORACLE))
    ap.add_argument("--volumes", default="100000,1000000,5000000,10000000")
    ap.add_argument("--csv-volumes", default="100000,1000000")
    ap.add_argument("--thread-volume", type=int, default=5000000)
    ap.add_argument("--data-dir", default=os.path.join(HERE, "bench-data"))
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--json", dest="json_path")
    ap.add_argument("--cleanup", action="store_true", help="delete generated datasets after the run")
    ap.add_argument("--skip-generate", action="store_true")
    args = ap.parse_args()

    for label, path in (("buckdb", args.buckdb_bin), ("oracle", args.oracle_bin)):
        if not (os.path.isfile(path) and os.access(path, os.X_OK)):
            sys.exit(f"{label} binary not executable: {path}")

    volumes = parse_volume_list(args.volumes)
    csv_volumes = parse_volume_list(args.csv_volumes)
    bench = Bench(args.oracle_bin, args.buckdb_bin, args.reps, args.data_dir, args.skip_generate)
    bench.results["meta"] = {
        "oracle_bin": args.oracle_bin,
        "buckdb_bin": args.buckdb_bin,
        "volumes": volumes,
        "csv_volumes": csv_volumes,
        "thread_volume": args.thread_volume,
        "reps": args.reps,
        "data_dir": args.data_dir,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    try:
        bench.run_binary_and_startup()
        if volumes:
            bench.run_parquet(volumes)
        if csv_volumes:
            bench.run_csv(csv_volumes)
        if args.thread_volume:
            bench.run_threads(args.thread_volume)
    finally:
        if args.cleanup:
            for path in sorted(bench.generated):
                try:
                    os.remove(path)
                except OSError:
                    pass
            try:
                os.rmdir(args.data_dir)
            except OSError:
                pass

    bench.results["mismatches"] = bench.mismatches
    if args.json_path:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_path)), exist_ok=True)
        with open(args.json_path, "w") as f:
            json.dump(bench.results, f, indent=2, sort_keys=True)
        print(f"\nwrote {args.json_path}")

    if bench.mismatches:
        print("\nRESULT MISMATCHES:")
        for m in bench.mismatches:
            print(f"  - {m}")
        return 1
    print("\nAll query results matched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
