#!/usr/bin/env python3
"""Standard DuckDB industry benchmark suites: TPC-H (22 queries) + H2O db-benchmark (G1-G5, J1-J5).

Generates Parquet datasets using the DuckDB 2.0.1 CLI itself (zero external
downloads or Python packages) and runs both BuckDB and DuckDB 2.0.1 CLI
head-to-head with wall time, peak RSS, and result verification.
"""
import argparse
import csv
import io
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_ORACLE = "/opt/homebrew/bin/duckdb" if os.path.exists("/opt/homebrew/bin/duckdb") else "/home/garrett/.hermes/bin/duckdb-cli-2.0.1"
TQ = "/usr/bin/time"

TPCH_TABLES = ("customer", "lineitem", "nation", "orders", "part", "partsupp", "region", "supplier")


def sql_str(path):
    return path.replace("'", "''")


def cli_cmd(bin_path, sql, mem_limit=None):
    if mem_limit:
        sql = f"SET memory_limit='{mem_limit}';\n{sql}"
    return [bin_path, "-csv", "-no-agent", "-c", sql]


def run_measured(cmd, timeout=120):
    """Run cmd; return (stdout, wall_s, peak_rss_mb, err_or_None)."""
    try:
        if os.path.exists(TQ):
            flag = "-l" if sys.platform == "darwin" else "-v"
            t0 = time.monotonic()
            p = subprocess.run([TQ, flag] + cmd, capture_output=True, text=True, timeout=timeout)
            wall = time.monotonic() - t0
            if p.returncode != 0:
                return "", wall, 0.0, p.stderr.strip().splitlines()[0] if p.stderr.strip() else f"exit {p.returncode}"
            if sys.platform == "darwin":
                m = re.search(r"(\d+)\s+maximum resident set size", p.stderr)
                rss_mb = (int(m.group(1)) / (1024.0 * 1024.0)) if m else 0.0
            else:
                m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", p.stderr)
                rss_mb = (int(m.group(1)) / 1024.0) if m else 0.0
            return p.stdout, wall, rss_mb, None
        t0 = time.monotonic()
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        wall = time.monotonic() - t0
        if p.returncode != 0:
            return "", wall, 0.0, p.stderr.strip().splitlines()[-1] if p.stderr.strip() else f"exit {p.returncode}"
        return p.stdout, wall, 0.0, None
    except subprocess.TimeoutExpired:
        return "", float(timeout), 0.0, f"timeout>{timeout}s"


def parse_csv(text):
    rows = list(csv.reader(io.StringIO(text)))
    return (rows[0], rows[1:]) if rows else ([], [])


def cells_match(a, b):
    if a == b:
        return True
    try:
        fa, fb = float(a), float(b)
        if math.isnan(fa) and math.isnan(fb):
            return True
        return math.isclose(fa, fb, rel_tol=1e-6, abs_tol=1e-4)
    except ValueError:
        return False


def compare_results(o_out, b_out):
    _, orows = parse_csv(o_out)
    _, brows = parse_csv(b_out)
    if len(orows) != len(brows):
        return False, f"rows {len(brows)}!={len(orows)}"
    for i, (r1, r2) in enumerate(zip(orows, brows)):
        if len(r1) != len(r2):
            return False, f"r{i} cols {len(r2)}!={len(r1)}"
        for j, (c1, c2) in enumerate(zip(r1, r2)):
            if not cells_match(c1, c2):
                return False, f"r{i}c{j} {c2!r}!={c1!r}"
    return True, "ok"


def bench_one(bin_path, sql, reps, timeout, mem_limit=None):
    walls, rsss, last_out = [], [], ""
    for _ in range(reps):
        out, w, rss, err = run_measured(cli_cmd(bin_path, sql, mem_limit=mem_limit), timeout=timeout)
        if err is not None:
            return None, None, "", err
        if walls and out != last_out:
            ok, msg = compare_results(last_out, out)
            if not ok:
                return None, None, "", f"inconsistent repetitions: {msg}"
        walls.append(w)
        rsss.append(rss)
        last_out = out
    return statistics.median(walls), statistics.median(rsss), last_out, None


def ensure_tpch(oracle, data_dir, sf):
    tdir = os.path.join(data_dir, f"tpch_sf{sf}")
    os.makedirs(tdir, exist_ok=True)
    if all(os.path.exists(os.path.join(tdir, f"{t}.parquet")) for t in TPCH_TABLES):
        return tdir
    print(f"Generating TPC-H SF={sf} Parquet tables in {tdir} ...", flush=True)
    copies = "\n".join(
        f"COPY {t} TO '{sql_str(os.path.join(tdir, t + '.parquet'))}' (FORMAT PARQUET);"
        for t in TPCH_TABLES
    )
    sql = f"CALL dbgen(sf={sf});\n{copies}"
    p = subprocess.run(cli_cmd(oracle, sql), capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        sys.exit(f"tpch dbgen failed:\n{p.stderr}")
    return tdir


def load_tpch_queries(oracle):
    p = subprocess.run(
        [oracle, "-json", "-no-agent", "-c", "SELECT query_nr, query FROM tpch_queries() ORDER BY query_nr"],
        capture_output=True, text=True, check=True,
    )
    return [(int(r["query_nr"]), r["query"]) for r in json.loads(p.stdout)]


def tpch_views_sql(tdir):
    return "\n".join(
        f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{sql_str(os.path.join(tdir, t + '.parquet'))}');"
        for t in TPCH_TABLES
    )


def ensure_db_bench(oracle, data_dir, rows):
    ddir = os.path.join(data_dir, f"db_bench_{rows}")
    os.makedirs(ddir, exist_ok=True)
    files = {
        "x": os.path.join(ddir, "x.parquet"),
        "small": os.path.join(ddir, "small.parquet"),
        "medium": os.path.join(ddir, "medium.parquet"),
        "big": os.path.join(ddir, "big.parquet"),
    }
    if all(os.path.exists(p) for p in files.values()):
        return files
    print(f"Generating H2O db-benchmark ({rows:,} rows) Parquet tables in {ddir} ...", flush=True)
    k = max(rows // 100, 1000)
    sql = f"""
    COPY (
      SELECT
        'id' || lpad(CAST((i % 100) + 1 AS VARCHAR), 3, '0')         AS id1,
        'id' || lpad(CAST(((i * 7) % 100) + 1 AS VARCHAR), 3, '0')   AS id2,
        'id' || lpad(CAST((i % {k}) + 1 AS VARCHAR), 10, '0')        AS id3,
        (i % 100) + 1                                                 AS id4,
        ((i * 13) % 100) + 1                                          AS id5,
        (i % {k}) + 1                                                 AS id6,
        (i % 5) + 1                                                   AS v1,
        (i % 15) + 1                                                  AS v2,
        CAST((i * 37) % 10000 AS DOUBLE) / 100.0                      AS v3
      FROM range({rows}) t(i)
    ) TO '{sql_str(files["x"])}' (FORMAT PARQUET);

    COPY (
      SELECT
        (i + 1)                                                       AS id1,
        'id' || lpad(CAST(i + 1 AS VARCHAR), 3, '0')                  AS id4,
        CAST((i * 17) % 1000 AS DOUBLE) / 10.0                        AS v2
      FROM range(100) t(i)
    ) TO '{sql_str(files["small"])}' (FORMAT PARQUET);

    COPY (
      SELECT
        (i + 1)                                                       AS id1,
        (i + 1)                                                       AS id2,
        'id' || lpad(CAST(i + 1 AS VARCHAR), 10, '0')                 AS id4,
        'id' || lpad(CAST(i + 1 AS VARCHAR), 10, '0')                 AS id5,
        CAST((i * 19) % 1000 AS DOUBLE) / 10.0                        AS v2
      FROM range(10000) t(i)
    ) TO '{sql_str(files["medium"])}' (FORMAT PARQUET);

    COPY (
      SELECT
        (i + 1)                                                       AS id3,
        'id' || lpad(CAST(i + 1 AS VARCHAR), 10, '0')                 AS id6,
        CAST((i * 23) % 1000 AS DOUBLE) / 10.0                        AS v2
      FROM range({k}) t(i)
    ) TO '{sql_str(files["big"])}' (FORMAT PARQUET);
    """
    p = subprocess.run(cli_cmd(oracle, sql), capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        sys.exit(f"db-benchmark generation failed:\n{p.stderr}")
    return files


def db_bench_queries(files):
    x = f"read_parquet('{sql_str(files['x'])}')"
    sm = f"read_parquet('{sql_str(files['small'])}')"
    md = f"read_parquet('{sql_str(files['medium'])}')"
    bg = f"read_parquet('{sql_str(files['big'])}')"
    return [
        ("G1_str_100", f"SELECT id1, sum(v1) AS s FROM {x} GROUP BY id1 ORDER BY id1"),
        ("G2_str2_10k", f"SELECT count(*), sum(s) FROM (SELECT id1, id2, sum(v1) AS s FROM {x} GROUP BY id1, id2) t"),
        ("G3_str_100k", f"SELECT count(*), sum(s1), sum(a3) FROM (SELECT id3, sum(v1) AS s1, avg(v3) AS a3 FROM {x} GROUP BY id3) t"),
        ("G4_int_100", f"SELECT id4, avg(v1), avg(v2), avg(v3) FROM {x} GROUP BY id4 ORDER BY id4"),
        ("G5_int_100k", f"SELECT count(*), sum(s1), sum(s2), sum(s3) FROM (SELECT id6, sum(v1) AS s1, sum(v2) AS s2, sum(v3) AS s3 FROM {x} GROUP BY id6) t"),
        ("J1_int_small", f"SELECT count(*), sum(x.v1), sum(s.v2) FROM {x} x JOIN {sm} s ON x.id4 = s.id1"),
        ("J2_int_med", f"SELECT count(*), sum(x.v1), sum(m.v2) FROM {x} x JOIN {md} m ON x.id6 = m.id2"),
        ("J3_str_left", f"SELECT count(*), sum(x.v1), sum(m.v2) FROM {x} x LEFT JOIN {md} m ON x.id3 = m.id5"),
        ("J4_str_inner", f"SELECT count(*), sum(x.v1), sum(m.v2) FROM {x} x JOIN {md} m ON x.id3 = m.id5"),
        ("J5_int_big", f"SELECT count(*), sum(x.v1), sum(b.v2) FROM {x} x JOIN {bg} b ON x.id6 = b.id3"),
    ]


def run_suite(title, pairs, buckdb, oracle, reps, timeout, mem_limit=None):
    print(f"\n== {title} ==")
    print(f"{'query':<16} {'buck_s':>8} {'duck_s':>8} {'ratio':>7} {'buck_MB':>8} {'duck_MB':>8}  status")
    ratios = []
    results = []
    for name, sql in pairs:
        dw, drss, dout, derr = bench_one(oracle, sql, reps, timeout, mem_limit=mem_limit)
        bw, brss, bout, berr = bench_one(buckdb, sql, reps, timeout, mem_limit=mem_limit)
        if derr:
            status = f"ORACLE_ERR: {derr}"
            ratio_s = "n/a"
        elif berr:
            status = f"BUCK_ERR: {berr}"
            ratio_s = "n/a"
        else:
            ok, msg = compare_results(dout, bout)
            status = "ok" if ok else f"MISMATCH: {msg}"
            r = bw / dw if dw > 0 else 0.0
            if ok:
                ratios.append(r)
            ratio_s = f"{r:6.2f}x"
        bws = f"{bw:8.3f}" if bw is not None else f"{'ERR':>8}"
        dws = f"{dw:8.3f}" if dw is not None else f"{'ERR':>8}"
        brs = f"{brss:8.1f}" if brss is not None else f"{'-':>8}"
        drs = f"{drss:8.1f}" if drss is not None else f"{'-':>8}"
        print(f"{name:<16} {bws} {dws} {ratio_s:>7} {brs} {drs}  {status}", flush=True)
        results.append({"query": name, "buck_s": bw, "duck_s": dw, "buck_rss_mb": brss, "duck_rss_mb": drss, "status": status})
    if ratios:
        gm = math.exp(sum(math.log(max(r, 1e-6)) for r in ratios) / len(ratios))
        wins = sum(1 for r in ratios if r < 1.0)
        print(f"Summary: {wins}/{len(results)} faster than DuckDB, geomean ratio = {gm:.2f}x over {len(ratios)} matching queries (<1.0 = BuckDB faster)")
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--suite", choices=("tpch", "db", "all"), default="all")
    ap.add_argument("--buckdb-bin", default=os.path.join(REPO, "bloodduck-bin"))
    ap.add_argument("--oracle-bin", default=DEFAULT_ORACLE)
    ap.add_argument("--data-dir", default=os.path.join(HERE, "bench-data"))
    ap.add_argument("--sf", type=float, default=1.0, help="TPC-H scale factor (default 1)")
    ap.add_argument("--rows", type=int, default=10_000_000, help="H2O db-benchmark row count (default 10M)")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--memory-limit", default="2GB", help="SET memory_limit passed to both engines (default 2GB)")
    ap.add_argument("--json", dest="json_out", default=None)
    args = ap.parse_args()

    out = {}
    if args.suite in ("db", "all"):
        files = ensure_db_bench(args.oracle_bin, args.data_dir, args.rows)
        out["db_benchmark"] = run_suite(
            f"H2O.ai / DuckDB db-benchmark ({args.rows:,} rows Parquet)",
            db_bench_queries(files), args.buckdb_bin, args.oracle_bin, args.reps, args.timeout, args.memory_limit,
        )
    if args.suite in ("tpch", "all"):
        tdir = ensure_tpch(args.oracle_bin, args.data_dir, args.sf)
        views = tpch_views_sql(tdir)
        qs = [(f"Q{nr:02d}", f"{views}\n{q}") for nr, q in load_tpch_queries(args.oracle_bin)]
        out["tpch"] = run_suite(
            f"TPC-H SF={args.sf} (22 queries over Parquet)",
            qs, args.buckdb_bin, args.oracle_bin, args.reps, args.timeout, args.memory_limit,
        )
    if args.json_out:
        with open(args.json_out, "w") as f:
            json.dump(out, f, indent=2)
        print(f"\nwrote {args.json_out}")
    if any(row["status"] != "ok" for suite in out.values() for row in suite):
        sys.exit(1)


if __name__ == "__main__":
    main()
