# Benchmarks: BuckDB vs DuckDB 2.0.1

Measured benchmarks comparing the BuckDB CLI against the DuckDB 2.0.1 CLI oracle.
Every query result is verified against the oracle; queries whose output rows differ
are reported as mismatches and called out below.

## 1. Environment and methodology

- Date: 2026-12-29
- Tree: `main` at commit `4794dbd`, Blood 0.0.26, `blood build --release -o buckdb-bin buckdb`
- Oracle: DuckDB CLI `v2.0.1 (Cyanoptera) 8d78114e90` (`/opt/homebrew/bin/duckdb`)
- Host: macOS arm64 (Apple Silicon)
- Methodology: native CLI vs native CLI. Each command is run under
  `/usr/bin/time -l`; wall time and peak RSS are the median over 3 reps
  (5 reps for the `SELECT 1` startup floor). Datasets are
  generated from the DuckDB oracle CLI, so both engines read identical Parquet files.
  Every query result is verified cell-by-cell against DuckDB 2.0.1.

The scaling tables in Sections 3+ below are historical baselines (Linux x86_64,
Blood 0.0.21, commit `5e89d6e`) kept for history; Sections 1–2 are the current
macOS arm64 numbers on `4794dbd`.

Two caveats on interpretation:

- **Binary size is not strictly apples-to-apples.** The DuckDB 2.0.1 CLI bundles
  ICU, statically linked extensions, remote IO, and the full C++ optimizer and
  storage stack. BuckDB omits many of those features or has not finished them, so
  the size gap reflects scope differences as well as implementation differences.
- **CLI-vs-CLI includes process startup.** BuckDB starts ~22 ms faster than
  DuckDB 2.0.1, which accounts for a large share of the SF=0.1 margin and a
  smaller share at SF=1.0. At larger scales (SF3+), in-engine throughput still
  lags DuckDB until the 2,048-row chunk pipeline (`exec/chunk.blood`) is wired
  into `run_rel_m`.

## 2. Binary size, cold startup, and TPC-H (SF=0.1 & SF=1.0)

| Metric | BuckDB | DuckDB 2.0.1 | Ratio (BuckDB ÷ DuckDB) |
|---|---:|---:|---:|
| Raw binary | 12,618,247 B (12.62 MB) | 59,709,960 B (59.71 MB) | 0.21× (4.7× smaller) |
| gzip -9 | 5,745,039 B (5.75 MB) | 15,669,800 B (15.67 MB) | 0.37× (2.7× smaller) |
| `SELECT 1` startup (median ms) | 6.99 | 28.54 | 0.24× (4.1× faster) |
| Idle peak RSS (MB) | 5.22 | 26.75 | 0.20× (5.1× smaller) |

### Headline TPC-H (22 queries over Parquet, `tests/bench_standard.py`, 22/22 verified)

- **SF=0.1** (median of 3): **22/22 faster**, geomean ratio **`0.51×`** (**1.96× faster**),
  per-query ratios `0.32×–0.74×`, BuckDB RSS `11.7–47.4 MB` vs DuckDB `37.5–76.4 MB`.
- **SF=1.0** (median of 3): **16/22 faster**, geomean ratio **`0.88×`** (**1.14× faster**),
  22/22 matching (0 OOMs), **lower peak RSS than DuckDB on all 22/22 queries**
  (`38.7–227.6 MB` vs DuckDB `79.1–278.6 MB`).

### Full TPC-H SF=1.0 table (6M `lineitem` rows, median of 3 runs)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB | Status |
|---|---:|---:|---:|---:|---:|---|
| Q01 | 0.062 | 0.066 | **0.93×** | 89.9 | 114.1 | ok |
| Q02 | 0.034 | 0.048 | **0.70×** | 38.7 | 92.7 | ok |
| Q03 | 0.056 | 0.063 | **0.90×** | 66.5 | 161.7 | ok |
| Q04 | 0.037 | 0.054 | **0.69×** | 46.1 | 103.6 | ok |
| Q05 | 0.068 | 0.064 | 1.07× | 110.2 | 162.5 | ok |
| Q06 | 0.029 | 0.050 | **0.58×** | 59.5 | 95.7 | ok |
| Q07 | 0.069 | 0.064 | 1.08× | 103.5 | 167.0 | ok |
| Q08 | 0.067 | 0.066 | 1.02× | 66.8 | 189.4 | ok |
| Q09 | 0.121 | 0.092 | 1.33× | 194.0 | 278.6 | ok |
| Q10 | 0.115 | 0.088 | 1.31× | 129.8 | 219.4 | ok |
| Q11 | 0.042 | 0.043 | **0.96×** | 58.2 | 88.8 | ok |
| Q12 | 0.044 | 0.056 | **0.77×** | 63.2 | 107.9 | ok |
| Q13 | 0.088 | 0.083 | 1.06× | 227.6 | 255.8 | ok |
| Q14 | 0.051 | 0.065 | **0.78×** | 76.0 | 141.9 | ok |
| Q15 | 0.037 | 0.053 | **0.69×** | 54.9 | 124.0 | ok |
| Q16 | 0.044 | 0.061 | **0.71×** | 42.4 | 94.4 | ok |
| Q17 | 0.059 | 0.063 | **0.93×** | 77.7 | 130.8 | ok |
| Q18 | 0.075 | 0.075 | **0.99×** | 56.4 | 188.4 | ok |
| Q19 | 0.047 | 0.062 | **0.76×** | 51.4 | 138.4 | ok |
| Q20 | 0.057 | 0.062 | **0.92×** | 79.4 | 139.7 | ok |
| Q21 | 0.081 | 0.091 | **0.89×** | 67.6 | 178.2 | ok |
| Q22 | 0.046 | 0.060 | **0.77×** | 50.6 | 79.1 | ok |
| **Geomean** | — | — | **0.88× (16/22 faster)** | **38.7–227.6** | **79.1–278.6** | **22/22 ok** |

### Other current suites (2026-12-29)

- Parquet 10M rows (`tests/bench_full.py`, median of 3): `q6_filter_agg` 1.49×,
  `q6_group_by` 1.46×, `top_n_order` 1.78×, `hash_join` 1.80× faster, at ~⅓ DuckDB's RSS.
- CSV 100K (`csv_filter_agg`): 3.11× faster (`0.028 s` vs `0.087 s`, `24.3 MB` vs `41.2 MB` RSS).
- Known harness artifact: `high_card_group` at 10M rows flips one tie
  (`ORDER BY total DESC` on near-equal double sums) under parallel execution;
  with `threads=1` both engines are byte-identical. Not a wrong-result bug.

## 3. Parquet scaling

Five queries over `lineitem` Parquet files at 100K, 1M, 5M and 10M rows.
"Ratio" is BuckDB wall time ÷ DuckDB wall time; below 1.0 means BuckDB is faster.

### 100,000 rows (file 1.501 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.094 | 0.048 | 2.0× | 18.0 | 45.6 |
| `q6_group_by` | 0.093 | 0.049 | 1.9× | 18.2 | 47.7 |
| `high_card_group` | 0.041 | 0.049 | 0.8× | 53.6 | 48.1 |
| `top_n_order` | 0.054 | 0.059 | 0.9× | 17.1 | 47.0 |
| `hash_join` | 0.018 | 0.048 | 0.4× | 22.4 | 49.1 |

### 1,000,000 rows (file 14.871 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.269 | 0.052 | 5.2× | 52.8 | 64.6 |
| `q6_group_by` | 0.878 | 0.056 | 15.7× | 22.0 | 68.8 |
| `high_card_group` | 0.221 | 0.058 | 3.8× | 392.4 | 73.3 |
| `top_n_order` | 0.177 | 0.056 | 3.2× | 48.5 | 72.4 |
| `hash_join` | 0.112 | 0.054 | 2.1× | 93.5 | 71.7 |

### 5,000,000 rows (file 74.108 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 1.306 | 0.074 | 17.7× | 53.2 | 120.4 |
| `q6_group_by` | 4.253 | 0.081 | 52.5× | 21.6 | 129.1 |
| `high_card_group`* | 0.789 | 0.099 | 8.0× | 1369.8 | 131.8 |
| `top_n_order` | 0.716 | 0.089 | 8.0× | 169.9 | 148.8 |
| `hash_join` | 0.645 | 0.079 | 8.1× | 455.4 | 126.8 |

### 10,000,000 rows (file 148.265 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 2.645 | 0.097 | 27.2× | 53.7 | 129.7 |
| `q6_group_by` | 8.638 | 0.109 | 79.2× | 22.0 | 135.3 |
| `high_card_group`* | 1.439 | 0.163 | 8.8× | 2622.4 | 144.5 |
| `top_n_order` | 1.411 | 0.157 | 9.0× | 357.7 | 159.6 |
| `hash_join` | 1.107 | 0.158 | 7.0× | 833.4 | 131.5 |

\* **Tie-break ordering difference in `high_card_group`.** At 5M and 10M rows the
query returned the same totals, but two adjacent rows swapped order compared with
the oracle:

- 5M: row 12 `l_suppkey` — BuckDB `9989`, DuckDB `8999`
- 10M: row 16 `l_suppkey` — BuckDB `8987`, DuckDB `7997`

Both pairs differ by `990`, which divides the `99000` modulus used to build
`l_extendedprice`. The rows are exact modular ties whose `SUM` differed by 1 ULP
from floating-point summation order; the tie-break ordering picked whichever
key landed on top. Row counts and totals match; the harness marks these two runs
`verified: false` because it compares exact ordered rows. Every other Parquet
query at every volume is verified identical to the oracle.

Scaling notes: BuckDB's 100K-row results are competitive (faster on
`high_card_group`, `top_n_order`, `hash_join`), but the gap widens with volume,
most severely on `q6_group_by` (52.5× at 5M, 79.2× at 10M) and `q6_filter_agg`
(27.2× at 10M). Peak RSS on `high_card_group` and `hash_join` also grows steeply
with volume (1.37 GB and 2.62 GB at 5M and 10M for `high_card_group`), while
`q6_filter_agg` and `q6_group_by` stay at ~22–54 MB.

## 4. CSV scaling (`read_csv_auto`)

Single query `csv_filter_agg` at 10K and 100K rows.

| Rows | File MB | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB | RSS ratio |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.592 | 1.335 | 0.0839 | 15.9× | 294.3 | 47.6 | 6.2× |
| 100,000 | 6.205 | 14.031 | 0.1278 | 109.8× | 2812.6 | 49.6 | 56.7× |

CSV parsing is a current major bottleneck: at 100K rows BuckDB takes 14.0 s vs
0.128 s for DuckDB (110× slower) and peaks at 2.81 GB vs 49.6 MB RSS (57×
higher). BuckDB's RSS grows roughly linearly with input (10× rows → 9.6× RSS),
but from a base 6.2× the oracle's at 10K rows; 14.0 s for 6.2 MB of CSV is the
time side of the same per-row cost. Results are verified identical to the oracle
at both volumes.

## 5. Thread scaling on 5M-row Parquet

`SET threads=N` passed to both CLIs; median of 3 reps.

| Query | BuckDB 1t s | BuckDB 8t s | BuckDB scale | DuckDB 1t s | DuckDB 8t s | DuckDB scale |
|---|---:|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 4.295 | 1.294 | 3.3× | 0.119 | 0.075 | 1.6× |
| `q6_group_by` | 4.281 | 4.290 | 1.0× | 0.131 | 0.083 | 1.6× |
| `hash_join` | 0.609 | 0.588 | 1.0× | 0.127 | 0.081 | 1.6× |

`q6_filter_agg` scales 3.3× from 1 to 8 threads. `q6_group_by` and `hash_join`
on Parquet do not scale yet (1.0×): their timing is almost identical at 1 and 8
threads, so these operators are still single-threaded on the Parquet path. Peak
RSS rises with threads for BuckDB on `q6_filter_agg` (21.7 → 53.4 MB) and
`hash_join` (425.3 → 457.2 MB). All three queries are verified identical to the
oracle at both thread counts.

Note the 1-thread columns here are slower than the 5M rows in Section 3
(`q6_filter_agg` 4.30 s vs 1.31 s) because this run explicitly pins `threads=1`;
Section 3 runs at the default 8 threads (its 1.306 s matches the 8-thread
1.294 s).

## 6. In-memory compute (`tests/perf_wave2.py`)

Six `range()` workloads at 1–8M rows, 1 vs 8 threads, median of 3 reps.
Rows are the output row counts; workloads: `sum_range`/`count_range`/`group_mod7`
over 8M rows, `range_join` 2M×2M, `order_desc_limit` 1M rows, `unnest_1m` 1M rows.

| Engine | Workload | Threads | Median s | Peak RSS MB | Rows | Checksum |
|---|---|---:|---:|---:|---:|---|
| buckdb | sum_range | 1 | 0.120 | 13.4 | 1 | f4fa06af1a59 |
| buckdb | sum_range | 8 | 0.020 | 14.5 | 1 | f4fa06af1a59 |
| buckdb | count_range | 1 | 0.050 | 13.2 | 1 | 60b5792913f4 |
| buckdb | count_range | 8 | 0.010 | 14.3 | 1 | 60b5792913f4 |
| buckdb | group_mod7 | 1 | 0.220 | 13.2 | 7 | f8ea07d118ed |
| buckdb | group_mod7 | 8 | 0.060 | 16.5 | 7 | f8ea07d118ed |
| buckdb | range_join | 1 | 0.240 | 105.9 | 1 | 5b9715387b1f |
| buckdb | range_join | 8 | 0.230 | 105.9 | 1 | 5b9715387b1f |
| buckdb | order_desc_limit | 1 | 0.140 | 13.2 | 5 | e6b65fcd99a0 |
| buckdb | order_desc_limit | 8 | 0.040 | 13.7 | 5 | e6b65fcd99a0 |
| buckdb | unnest_1m | 1 | 0.130 | 44.5 | 1000000 | 2897788aa4da |
| buckdb | unnest_1m | 8 | 0.130 | 44.9 | 1000000 | 2897788aa4da |
| oracle | sum_range | 1 | 0.050 | 39.7 | 1 | f4fa06af1a59 |
| oracle | sum_range | 8 | 0.050 | 39.3 | 1 | f4fa06af1a59 |
| oracle | count_range | 1 | 0.040 | 38.8 | 1 | 60b5792913f4 |
| oracle | count_range | 8 | 0.040 | 38.9 | 1 | 60b5792913f4 |
| oracle | group_mod7 | 1 | 0.110 | 39.7 | 7 | f8ea07d118ed |
| oracle | group_mod7 | 8 | 0.110 | 39.8 | 7 | f8ea07d118ed |
| oracle | range_join | 1 | 0.220 | 106.7 | 1 | 5b9715387b1f |
| oracle | range_join | 8 | 0.200 | 107.5 | 1 | 5b9715387b1f |
| oracle | order_desc_limit | 1 | 0.100 | 40.0 | 5 | e6b65fcd99a0 |
| oracle | order_desc_limit | 8 | 0.100 | 39.5 | 5 | e6b65fcd99a0 |
| oracle | unnest_1m | 1 | 0.160 | 57.0 | 1000000 | 2897788aa4da |
| oracle | unnest_1m | 8 | 0.170 | 66.5 | 1000000 | 2897788aa4da |

Summary at 8 threads (BuckDB vs oracle, same checksums):

| Workload | BuckDB 8t s | Oracle 8t s | BuckDB speed vs oracle | RSS ratio |
|---|---:|---:|---:|---:|
| sum_range | 0.020 | 0.050 | 2.5× faster | 0.37× |
| count_range | 0.010 | 0.040 | 4.0× faster | 0.37× |
| group_mod7 | 0.060 | 0.110 | 1.8× faster | 0.41× |
| range_join | 0.230 | 0.200 | 1.15× slower | 0.99× |
| order_desc_limit | 0.040 | 0.100 | 2.5× faster | 0.35× |
| unnest_1m | 0.130 | 0.170 | 1.3× faster | 0.68× |

BuckDB is faster than the DuckDB 2.0.1 CLI on 5 of 6 workloads at 8 threads
(1.3× to 4.0×), and uses 1.3–3.0× less peak RSS on the five workloads where it
wins (13–45 MB vs 39–67 MB; smallest gain 0.68× at 8 threads, largest 0.33× at
1 thread). `range_join` is the exception: 0.230 s vs 0.200 s (15% slower) with
near-identical RSS (105.9 vs 107.5 MB). Several winning margins are
sub-50 ms in absolute terms (e.g. count_range 0.010 vs 0.040 s) and should be
read as small-run figures; the checksums are identical across both engines and
both thread counts for all six workloads, so the faster times are not from
skipping work.

Thread scaling within BuckDB on this suite: `sum_range` 6.0×, `count_range` 5.0×,
`group_mod7` 3.7×, `order_desc_limit` 3.5×; `range_join` (1.04×) and `unnest_1m`
(1.0×) do not scale. The oracle CLI times are flat at 1 and 8 threads on five of
six workloads, so its thread scaling on these small in-memory queries is not
observed.

## 7. Reproducing

Build the release CLI from the repo root:

```sh
blood pkg fetch
blood build cli --release -o buckdb-bin
```

Full DuckDB 2.0.1 comparison suite (binary size, startup, Parquet scaling, CSV
scaling, thread scaling):

```sh
python3 tests/bench_full.py \
  --buckdb-bin ./buckdb-bin \
  --oracle-bin /home/garrett/.hermes/bin/duckdb-cli-2.0.1 \
  --volumes 100000,1000000,5000000,10000000 \
  --csv-volumes 10000,100000 \
  --thread-volume 5000000 \
  --reps 3 \
  --json bench_full_results.json
```

In-memory compute and thread-scaling benchmark with oracle checksum comparison:

```sh
python3 tests/perf_wave2.py --oracle \
  --oracle-bin /home/garrett/.hermes/bin/duckdb-cli-2.0.1 \
  --reps 3
```

Both harnesses use `/usr/bin/time -v` for wall time and peak RSS and require no
third-party Python packages. `bench_full.py` generates its datasets with the
DuckDB oracle CLI; `perf_wave2.py` runs `range()` queries only.
