# Benchmarks: BuckDB vs DuckDB 2.0.1

Measured benchmarks comparing the BuckDB CLI against the DuckDB 2.0.1 CLI oracle.
Every query result is verified cell-by-cell against the oracle; any tie-order
difference is explicitly called out below.

## 1. Environment and methodology

- Date: 2026-12-29
- Tree: `main` (`4794dbd`), Blood 0.0.26, `blood build --release -o buckdb-bin buckdb`
- Oracle: DuckDB CLI `v2.0.1 (Cyanoptera) 8d78114e90` (`/opt/homebrew/bin/duckdb`)
- Host: macOS arm64 (Apple Silicon)
- Methodology: native CLI vs native CLI. Each command is run under
  `/usr/bin/time -l`; wall time and peak RSS are the median over 3 reps
  (5 reps for the `SELECT 1` startup floor). Datasets are generated from the
  DuckDB oracle CLI, so both engines read identical files.

Two caveats on interpretation:

- **Binary size is not strictly apples-to-apples.** The DuckDB 2.0.1 CLI bundles
  ICU, statically linked extensions, remote IO, and the full C++ optimizer and
  storage stack. BuckDB omits many of those features, so the size gap reflects
  scope differences as well as implementation differences.
- **CLI-vs-CLI includes process startup.** BuckDB starts ~22 ms faster than
  DuckDB 2.0.1, which accounts for a large share of small-query margins
  (SF=0.1, 100K rows) and a smaller share at larger scales (SF=1.0, 10M rows).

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

## 3. Parquet scaling (`tests/bench_full.py`)

Five queries over synthetic `lineitem` Parquet files at 100K, 1M, 5M, and 10M rows.
"Ratio" is BuckDB wall time ÷ DuckDB wall time; below 1.0 means BuckDB is faster.

### 100,000 rows (file 1.50 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.017 | 0.035 | **0.49×** | 11.6 | 30.5 |
| `q6_group_by` | 0.013 | 0.036 | **0.36×** | 12.0 | 32.9 |
| `high_card_group` | 0.012 | 0.035 | **0.34×** | 10.0 | 34.5 |
| `top_n_order` | 0.018 | 0.039 | **0.46×** | 9.7 | 31.6 |
| `hash_join` | 0.013 | 0.037 | **0.35×** | 11.9 | 32.9 |

### 1,000,000 rows (file 14.87 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.016 | 0.038 | **0.42×** | 44.6 | 50.4 |
| `q6_group_by` | 0.016 | 0.038 | **0.42×** | 46.1 | 56.4 |
| `high_card_group` | 0.012 | 0.038 | **0.32×** | 38.3 | 64.4 |
| `top_n_order` | 0.019 | 0.036 | **0.53×** | 39.4 | 59.9 |
| `hash_join` | 0.017 | 0.038 | **0.45×** | 43.5 | 58.2 |

### 5,000,000 rows (file 74.10 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.025 | 0.045 | **0.56×** | 54.6 | 106.9 |
| `q6_group_by` | 0.025 | 0.046 | **0.54×** | 56.2 | 121.0 |
| `high_card_group` | 0.021 | 0.046 | **0.46×** | 47.3 | 134.0 |
| `top_n_order` | 0.024 | 0.049 | **0.49×** | 43.3 | 141.7 |
| `hash_join` | 0.026 | 0.048 | **0.54×** | 50.3 | 116.3 |

### 10,000,000 rows (file 148.25 MB)

| Query | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB |
|---|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.036 | 0.051 | **0.71×** | 57.0 | 136.7 |
| `q6_group_by` | 0.034 | 0.055 | **0.62×** | 58.1 | 154.4 |
| `high_card_group`\* | 0.030 | 0.058 | **0.52×** | 49.2 | 160.7 |
| `top_n_order` | 0.033 | 0.060 | **0.55×** | 45.3 | 188.9 |
| `hash_join` | 0.040 | 0.053 | **0.75×** | 50.9 | 149.2 |

\* **Tie-break ordering note in `high_card_group` (10M):** row 18 swaps an exact
modular tie (`l_suppkey` `7996` vs `8986`, differing by `990` which divides the
`99000` price modulus) due to 1-ULP parallel floating-point summation order;
with `threads=1` both engines are byte-identical. Every other query at every
volume is verified identical to DuckDB 2.0.1.

BuckDB wins all 5 queries across all 4 volumes (1.33×–3.17× faster) while
keeping peak RSS at **45–58 MB** at 10M rows (~⅓ of DuckDB's 137–189 MB).

## 4. CSV scaling (`read_csv_auto`)

Single query `csv_filter_agg` at 10K and 100K rows, verified identical to DuckDB 2.0.1.

| Rows | File MB | BuckDB s | DuckDB s | Ratio | BuckDB RSS MB | DuckDB RSS MB | RSS ratio |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.59 | 0.015 | 0.060 | **0.25× (4.0× faster)** | 8.6 | 35.7 | 0.24× |
| 100,000 | 6.21 | 0.028 | 0.088 | **0.32× (3.1× faster)** | 24.3 | 41.2 | 0.59× |

## 5. Thread scaling on 5M-row Parquet

`SET threads=N` passed to both CLIs; median of 3 reps; all results verified identical.

| Query | BuckDB 1t s | BuckDB 8t s | BuckDB scale | DuckDB 1t s | DuckDB 8t s | DuckDB scale |
|---|---:|---:|---:|---:|---:|---:|
| `q6_filter_agg` | 0.075 | 0.028 | **2.7×** | 0.080 | 0.045 | 1.8× |
| `q6_group_by` | 0.079 | 0.023 | **3.4×** | 0.092 | 0.048 | 1.9× |
| `hash_join` | 0.084 | 0.026 | **3.2×** | 0.081 | 0.053 | 1.5× |

All three Parquet operators (`q6_filter_agg`, `q6_group_by`, `hash_join`) now
scale **2.7×–3.4×** from 1 to 8 threads, using roughly half DuckDB's peak RSS
at 8 threads (`50–55 MB` vs `102–112 MB`).

## 6. In-memory compute (`tests/perf_wave2.py`)

Six `range()` workloads at 1–8M rows, 1 vs 8 threads, median of 3 reps,
checksum-verified against DuckDB 2.0.1.

| Workload | BuckDB 1t s | BuckDB 8t s | Oracle 8t s | BuckDB speed (8t) | BuckDB / Oracle RSS (8t) | Checksum |
|---|---:|---:|---:|---:|---:|---|
| `sum_range` (8M) | 0.062 | 0.019 | 0.048 | **2.5× faster** | 8.4 / 27.3 MB | `f4fa06af1a59` |
| `count_range` (8M) | 0.035 | 0.015 | 0.032 | **2.1× faster** | 8.3 / 27.1 MB | `60b5792913f4` |
| `group_mod7` (8M) | 0.085 | 0.024 | 0.069 | **2.9× faster** | 9.2 / 27.6 MB | `f8ea07d118ed` |
| `range_join` (2M×2M) | 0.113 | 0.076 | 0.124 | **1.6× faster** | 123.4 / 95.1 MB | `5b9715387b1f` |
| `order_desc_limit` (1M) | 0.054 | 0.019 | 0.069 | **3.6× faster** | 7.7 / 27.5 MB | `e6b65fcd99a0` |
| `unnest_1m` (1M) | 0.059 | 0.062 | 0.144 | **2.3× faster** | 40.7 / 50.7 MB | `2897788aa4da` |

BuckDB wins **6 of 6** in-memory workloads at 8 threads (1.6×–3.6× faster,
identical checksums across both engines and thread counts).

## 7. Reproducing

Build the release CLI from the repo root:

```sh
blood pkg fetch
blood build --release -o buckdb-bin buckdb
```

TPC-H SF=0.1 and SF=1.0 (22 queries over Parquet, verified against DuckDB 2.0.1):

```sh
python3 tests/bench_standard.py --buckdb-bin ./buckdb-bin --suite tpch --sf 0.1 --reps 3
python3 tests/bench_standard.py --buckdb-bin ./buckdb-bin --suite tpch --sf 1.0 --reps 3
```

Parquet scaling, CSV scaling, and thread scaling:

```sh
python3 tests/bench_full.py \
  --buckdb-bin ./buckdb-bin \
  --oracle-bin /opt/homebrew/bin/duckdb \
  --volumes 100000,1000000,5000000,10000000 \
  --csv-volumes 10000,100000 \
  --thread-volume 5000000 \
  --reps 3 \
  --cleanup
```

In-memory compute and thread-scaling benchmark with oracle checksum comparison:

```sh
python3 tests/perf_wave2.py --oracle --oracle-bin /opt/homebrew/bin/duckdb --reps 3
```
