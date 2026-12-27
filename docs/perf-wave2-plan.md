# Performance wave 2: microbench, targets, slices

Status: **prep (measurement + plan only)**. No engine code changed. Base commit `921061e`
(wave 1: vectorized kernels + parallel range aggregate). Companion to
`docs/duckdb-2.0-parity-plan.md` §3.2.1.

## 1. Microbench

`tests/perf_wave2.py` (stdlib only; `BLOODDUCK_BIN` like `tests/bench.py`, oracle CLI at
`~/.hermes/cache/scratch/duckdb-cli/duckdb` or `--oracle-bin`):

- Workloads (all `range()`, aliased `t(i)` because DuckDB names the column `range`):
  1. `sum_range`: `SELECT sum(i) FROM range(8000000) t(i)`
  2. `count_range`: `SELECT count(*) FROM range(8000000)`
  3. `group_mod7`: `SELECT i%7, count(*) FROM range(8000000) t(i) GROUP BY 1`
  4. `range_join`: `SELECT sum(a.i+b.i) FROM range(2000000) a(i) JOIN range(2000000) b(i) ON a.i=b.i`
  5. `order_desc_limit`: `SELECT i FROM range(1000000) t(i) ORDER BY i DESC LIMIT 5`
  6. `unnest_1m`: `SELECT unnest(l) FROM (SELECT [2*i, 2*i+1] l FROM range(500000) t(i))`
     — 1M output rows `0..999999` in order, identical to
     `SELECT unnest(x) FROM (SELECT list(i) x FROM range(1000000) t(i))`.
     The single 1M-element list is untimeable at baseline: the Unnest loop in
     `exec/exec.blood` clones the whole list per output row, so 100k elements already runs
     >60 s / 12 GB RSS (O(n²)); the two-element-list form keeps the same 1M rows and is
     the baseline-tracked workload for slice D.
- Each workload runs at `threads=1` and `threads=8` via `SET threads=N;` in the same `-c`
  string, 3 interleaved reps (rep loop outermost), median wall, peak RSS (max over reps),
  output rows and md5 of the data rows (header stripped).
- Default is the quick profile: bloodduck only, 3 reps (~40 s). `--quick` = 1 rep;
  `--oracle` also runs the oracle matrix and requires exact data-row checksum/row-count
  equality for t1/t8 and across engines (exits non-zero on mismatch).
- Wall includes process startup. DuckDB CLI floor is ~40 ms / 44 MB, bloodduck <1 ms /
  10 MB, so sub-100 ms comparisons are dominated by oracle startup; use the ratios as
  trends and subtract startup for the close ones.

## 2. Baseline (fresh `921061e` build)

Host: Linux, 8 logical CPUs. Oracle: DuckDB CLI 2.0.1. 3 interleaved reps, median wall s /
peak RSS MB; host is shared, single-run noise ~±30% on short queries.

| workload | bd t1 s | bd t8 s | oracle t1 s | oracle t8 s | ratio t1 | ratio t8 | bd RSS t1/t8 | oracle RSS t1/t8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| sum_range | 0.150 | 0.050 | 0.140 | 0.130 | 1.07x | 0.38x | 10.8 / 11.7 | 44.9 / 45.0 |
| count_range | 0.090 | 0.030 | 0.090 | 0.080 | 1.00x | 0.38x | 10.5 / 11.4 | 44.4 / 44.6 |
| group_mod7 | 1.640 | 0.350 | 0.230 | 0.250 | 7.13x | 1.40x | 10.8 / 14.3 | 45.5 / 45.5 |
| range_join | 1.890 | 1.860 | 0.490 | 0.530 | 3.86x | 3.51x | 305.9 / 305.9 | 112.6 / 113.3 |
| order_desc_limit | 0.200 | 0.180 | 0.290 | 0.270 | 0.69x | 0.67x | 72.1 / 71.9 | 44.3 / 44.8 |
| unnest_1m | 2.950 | 3.810 | 0.630 | 0.450 | 4.68x | 8.47x | 267.9 / 268.0 | 62.5 / 62.5 |

Checksums (identical for every engine, thread count and rep):
sum `f4fa06af1a59`, count `60b5792913f4`, group `f8ea07d118ed`, join `5b9715387b1f`,
order `e6b65fcd99a0`, unnest `2897788aa4da`.

Reading:
- Parallel range aggregate (wave 1) already beats oracle for `sum`/`count`; `group_mod7`
  still pays boxed per-row `i%7` + group update (7.1x serial, 1.4x parallel).
- Join has no parallelism and materializes both 2M-row sides (3.5x slower, 2.7x RSS).
- ORDER BY DESC LIMIT materializes + sorts all 1M rows (72 MB vs 44 MB) and is not
  parallel, though process wall is already ahead of oracle's CLI floor.
- UNNEST is ~O(n²) on the per-row list clone and serial (8.5x slower, 4.3x RSS).

## 3. Targets and slices

Targets are process-wall medians from `tests/perf_wave2.py --oracle`; where the target is
near the oracle CLI floor, confirm with in-process timing or startup subtraction.

| Slice | Scope | Files owned | Depends | Workload target |
|---|---|---|---|---|
| **A** | Parallel hash aggregate over morsels: partial `AggRuntime` per morsel for range/table/Parquet, deterministic merge (`AggState.combine`), typed key/expr eval in partial updates | `exec/aggregate.blood`, `exec/pipeline.blood` (+ `exec/aggregate_tests.blood`) | none (after wave 1) | group_mod7: t1 ≤0.60 s, t8 ≤0.25 s (oracle parity), RSS ≤50 MB |
| **B** | Parallel sort + top-N fast path: heap-based `Order+Limit` (avoid full 1M-row sort), per-morsel local sort + k-way merge otherwise | `exec/exec.blood` (+ tests) | A (morsel/merge helpers) | order_desc_limit: t1 ≤0.10 s, t8 ≤0.08 s, RSS ≤48 MB |
| **C** | Parallel partitioned hash join: typed build-side columns, partition build/probe over morsels, preserve order for non-aggregate output | `exec/exec.blood`, `exec/parallel.blood` (+ tests) | A | range_join: t1 ≤0.70 s, t8 ≤0.40 s, RSS ≤160 MB |
| **D** | Vectorized/parallel UNNEST + per-row predicate/eval costs: hoist the per-output-row list clone, batch output columns, parallel input morsels; typed per-row predicate eval micro-paths | `exec/vector.blood`, `exec/exec.blood` (+ tests) | A | unnest_1m: t1 ≤0.35 s, t8 ≤0.25 s, RSS ≤80 MB |
| **E** | In-memory table morsels: chunk catalog tables for parallel scan/agg/join/sort without full materialization (chunked ranges and `CREATE TABLE` contents) | `exec/pipeline.blood`, `exec/exec.blood` (+ tests) | A, B, C | sum/count stay ≤ oracle; table-backed group/join/order within targets above; no regression >10% |
| **F** | Streaming non-streaming huge ranges: stream range above 1 GiB (ORDER/UNNEST/join without full materialization), parallel range below 1 GiB for non-aggregate paths, worker partial spill under memory budget | `exec/parallel.blood`, `exec/pipeline.blood` (+ tests) | A, D, E | `range(200000000)` sum/count stream within oracle +10% and RSS ≤ oracle; `memory_limit` honored without OOM |

Dependency order for landing: **A → B → C → D → E → F** (A's partial-merge and morsel
contract is the shared seam; B/C/D each consume it; E then unblocks table-backed parallel
operators; F is last because it needs range streaming, D's UNNEST path and the memory/spill
hooks). D can be developed in parallel with B/C once A lands.

## 4. Acceptance gates

Correctness / determinism (every slice at land; run `tests/perf_wave2.py --oracle` and
require exit 0):
- Data-row checksums and row counts identical across threads=1, threads=8 and vs oracle
  for all six workloads; repeated runs give the same checksum (integer/`count` exact; float
  sums `sum` may differ only in last bits and are compared with the same tolerance as
  `tests/parity.py`).
- `preserve_insertion_order=true`: parallel output order equals serial order for
  non-aggregate operators (LIMIT without ORDER included); `false` may reorder.
- `blood check` green for every package; package tests green; `tests/parity.py` 128/128,
  `tests/parity_v02.py` ≥138/140 (known order-flaky cases unchanged),
  `tests/robustness.py` unchanged, sqllogictest ≥356, `tests/bench.py` unchanged (no >10%
  regression on q6/q6_group_by).
- Memory: peak RSS at threads=8 ≤ oracle peak RSS on every workload in §2, and
  `memory_limit` / `memory_limit='20MB'` clean error or spill (no OOM, no partial result);
  temp-directory cleanup on spill.
- Timing targets in §3 are met with the default 3-rep run (median), measured on the same
  host in the same session as an oracle run.

Perf/parity/robustness gates apply at land time only (not on each prep commit); prep PRs
carry only the bench + docs and must not touch the engine files listed in §3.
