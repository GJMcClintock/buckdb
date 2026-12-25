# P3 — execution engine 2.0: design + slice plan (Blood)

Status: **design document only.** No engine code was edited or committed by this lane; the
only repo file written is this document. Engine state, binaries and oracle behaviour were
read/probed read-only on 2026-12-25.

| Item | Value |
|---|---|
| Repo | `/home/garrett/workspace/buckdb`, HEAD `b1eb306` (+ concurrent uncommitted P7 lane edits in `parser/`, `planner/`, `exec/`; binary snapshot below does not include the uncommitted delta) |
| Engine binary | `bloodduck-bin`, built 2026-12-25 19:54; `blood --version` = `0.0.21 (#ecd70744)` |
| Oracle | DuckDB **2.0.1** `v2.0.1 (Cyanoptera) 8d78114e90` |
| Oracle CLI | `/home/garrett/.hermes/cache/scratch/duckdb-cli/duckdb` (run with `-no-agent`) |
| Oracle Python | `/home/garrett/.venvs/duckdb-2.0/bin/python` (note: `~/.hermes/venvs/duckdb-2.0/...` from the task brief does **not** exist; no `.hermes` segment) |
| Host | Linux 7.0.0-48-generic, 8 logical CPUs, warm page cache |
| Fixture | `tests/bench-data/lineitem.parquet` — 2,000,000 rows, 29,717,389 B, 17 row groups |

Related docs: `docs/duckdb-2.0-parity-plan.md` §3 (P3) + §3.2 (measured levers),
`docs/p3-profile-baseline.md` (measurement baseline, now partly superseded — see §1.1),
`docs/audits/duckdb-2.0-missing-engine.md` §5 (execution-engine audit),
`docs/p8-settings-cli-design.md` §3.1 (settings store + threading plan).

---

## 0. Summary and decisions

1. **The process-wall benchmark gate is already almost met, and is misleading.** After
   commit `863a8e5` ("P3.1 vectorized scan/agg fast paths"), `tests/bench.py` shows
   `bloodduck q6 0.060 s / 15.2 MB` vs `duckdb 0.180 s / 107.2 MB` (the DuckDB number is
   Python-oracle process wall; the DuckDB CLI is `0.06–0.08 s / 76–81 MB`). Real
   **query time** is still ~4.5x worse: DuckDB in-process `q6` 13.1 ms / `q6_group_by`
   15.4 ms (median, threads=8) vs buckdb subprocess wall 60 ms / 70 ms (startup <1 ms).
   P3 therefore tracks **both** gates (§5): the plan's wall+RSS gate, and a **query-time
   gate** (in-process DuckDB, same host) as the true progress metric.
2. **The profiler is now the first slice, not the baseline.** The old env-gated
   `BLOODDUCK_PROFILE=1` hooks already produce a phase split on the current binary:
   q6 `pred_decode 26.3 ms, filter 12.1, other_decode 17.6, copy 2.2, agg 4.6` (≈63 ms);
   q6_group_by `26.9, 12.6, 24.0, 2.2, 12.2` (≈78 ms). Decode is ~60–70% of the wall.
3. **Order of measured leverage** (unchanged in spirit, updated numbers): parallel
   row-group decode → dictionary-preserving string decode/keys → fast PLAIN-double/Snappy
   decode → vectorized selection-vector runtime → buffer reuse. Parallel decode is P3-I;
   dictionary strings are P3-E; PLAIN-double/Snappy decode and buffer reuse are folded into
   P3-J's read-path work (measured by P3-A's phase split before spending slice budget);
   selection vectors/kernels are P3-B. Row-group statistics pruning is 0/17 on this fixture
   (no page indexes, full-range stats) and is **not** a bench lever.
4. **P3 has 12 slices, P3-A … P3-L.** New code lives in new per-slice files; every edit to
   a legacy shared file is an **integrator-applied seam** listed per slice. This is what
   makes parallel lanes disjoint (§4).
5. **First three dispatchable slices (zero unmet deps, disjoint files):** **P3-A**
   operator profiler, **P3-B** vector/morsel core + kernels, **P3-L** prepared statements.
   P3-C starts once P3-B freezes `exec/vector.blood`; P3-F (optimizer/stats) can also start
   immediately on a fourth lane.
6. **Non-goals declared up front** (§8): true SIMD/hyper-log kernels, full 47-optimizer
   suite, spilling joins/windows, CSV/JSON/.duckdb streaming, parallel join build/probe,
   HTML/graphviz profile renderers, `custom_profiling_settings` (does not exist in 2.0.1).

---

## 1. Current state vs gaps

### 1.1 Engine state (verified on the working tree, line numbers current)

| Area | Current code | Gap vs P3 target |
|---|---|---|
| Execution model | Recursive tree walk `run_rel_m` (`exec/exec.blood:4544`) returns `(Vec<Column>, u64)`; every operator materializes all columns; `Batch` = full-length `Column`s (`types/types.blood:3398`) | No chunks/vectors/morsels: whole row groups (122,880 rows) and whole inputs are materialized. Only one streaming chain exists (below). |
| Streaming | `chain_scan` (`exec/exec.blood:2128`) recognises only Parquet `ScanFile -> Filter/Project`; `run_aggregate` fast path (`:2254–2347`) reads whole row groups via `ParquetSource.read_group` (`storage/parquet_reader.blood:847`), builds predicate mask, copies survivors with `copy_col_by_mask` (`exec/exec.blood:2214`), feeds `agg_feed` (`:2025`). Serial path `run_chain_rg` (`:2143`) + `run_aggregate` (`:2228`). | No 2048-row chunks, no `LIMIT` short-circuit (`run_limit` `:3865` slices after full materialization), no pipeline for CSV/table/range, no GENERIC operator pipeline. |
| Expressions | Per-row `eval()` (`exec/exec.blood:967`) returning boxed `Value`. Predicate fast paths: `fast_cmp_mask` (`:1479`), `range_mask` (`:1744`), `pred_mask` (`:1793`) build `Vec<u8>` masks (0=no,1=null,2=yes); `filter_cols` (`:1934`) copies survivors; `project_cols` (`:1953`) calls `eval` per row. | No selection vectors, no vector kernels, no fused filter+project+aggregate. |
| Aggregation | `agg_feed` (`:2025`) serialises every group key to a `str` via `append_key` (`:291`) into `Map<str,u64>`; per-group `AggState`s (`functions/aggregate.blood:61`); `agg_result` (`:2109`). `AggState` has `step` (`:153`), `step_pair` (`:299`), `finish` (`:410`); **no combine**. | No typed hash keys, no vectorized updates, no partial states/merge, no dictionary-code keys, no spill. Unfiltered 2-key `sum(a*b) GROUP BY 2 keys` was 636 ms in baseline §2.3. |
| Joins | `run_join` (`:2710`) materialises both sides; `run_hash_join` (`:2628`) builds `Map<str,u64>` + buckets from the right side; nested loop fallback; Semi/Anti by nested loops. | No build-side choice, no statistics-driven join order, no statistics propagation/dynamic filter, no parallel build/probe, no spill. |
| Order/Limit/Distinct/SetOp | `run_order` (`:3838`) materialises + sorts index vector (`sort_rows_by_keys` `:2005`); `run_limit` (`:3865`); `run_distinct` (`:3945`); `run_setop` (`:3962`) | No top-N (`ORDER BY … LIMIT`), no `LIMIT` pushdown, no external sort, no chunked DISTINCT. |
| Windows | `run_window` (`:3824`) materialises; `compute_window_col` per call (`:3509`) partitions/sorts separately per call. | No shared partition/sort, no parallel/window spill (P3 keeps windows serial; only profiler hooks) |
| Profiling | `prof_enabled` (`exec/exec.blood:2168`, reads `/proc/self/environ`), `prof_write` (`:2194`, appends `/tmp/bloodduck-profile.log`). Two hard-coded `PROFILE aggregate …` lines (`:2344`, `:2389`). `BLOODDUCK_PROFILE=1` works today. | No operator tree, no timings per Rel node, no rows/bytes counters, no memory/spill fields, no SQL-facing setting or EXPLAIN ANALYZE. |
| EXPLAIN | Parser parses `EXPLAIN [ANALYZE] [(FORMAT …)]` (`parser/parse_stmt.blood:1528–1564`, `Stmt.Explain` `ast.blood:35`). Planner has **no** `Explain` arm → `Not implemented Error: this statement is not implemented yet` (`planner/bind.blood:572`). `bux_backend.Session.explain` renders a bound-plan text tree only (`bux_backend/backend.blood:567–640`). | No SQL EXPLAIN output, no ANALYZE, no JSON, no estimates. |
| Prepared statements | Parser has `Stmt.Prepare/Execute/Deallocate` (`ast.blood:48–50`; `parse_stmt.blood:1781/1812/1819`) and `Expr.Param { index, name }` (`ast.blood:412`; `parse_expr.blood:679–690`). Planner/exec have no arms (`bind.blood:572`); `bind_expr.blood:3138` fails `Not implemented Error: prepared statement parameters are not implemented yet` for `$1`. | No prepared store, no parameter substitution/binding, no `duckdb_prepared_statements()`. |
| PRAGMA / SET | Parser has `Stmt.Set`. Planner has no `Set` arm. `Pragma` call form maps ~25 names including `enable_profiling`, `enable_optimizer`, `disable_profile` to a no-op `__w7_pragma_success__` (`bind.blood:544–553`); `PRAGMA x = y` fails `Not implemented Error: PRAGMA assignment is not implemented yet` (`bind.blood:522`). | Settings are not wired into planner/exec/CLI; `types/settings.blood` exists with 167 defs and `Settings` API (`settings.blood:70,159,212–321`) but is unused by engine code. |
| Optimizer | `plan_stmt` (`bind.blood:52–55`) calls `prune_stmt` only (projection pushdown to `ScanFile.cols`, subquery pruning). No stats, cardinality, reordering, folding, top-N. | No optimizer pass framework, no stats, no estimates, no join order, no limit/top-n pushdown. |
| Parallelism | No worker/thread use in engine packages (`grep Thread/spawn` only finds `pkg` sources and unrelated comments); `execute` needs only `std.sys.Fs`, `std.sys.Clock` (`exec.blood:5416`). | No morsel scheduler, worker pool, partial aggregation, ordered merge. |
| Memory / spill | No memory budget, no temp directory use, no buffer reuse (`ParquetSource.read_group` opens the file per row group: `open_input` at `parquet_reader.blood:848`, close at `:849` → 19 `openat` for q6 per baseline §4.4). | No accounting, `memory_limit` OOM wording, buffer pool, temp files, spill formats. |
| Settings plumbing | `types/settings.blood` has T1/T2/T3 tiers, aliases (`threads` ↔ `worker_threads`), byte-size and enum validation. `execute(catalog, stmt)` has no settings parameter. | P8 owns `SET`/`SHOW`/`current_setting`/`duckdb_settings()` statement plumbing. P3 adds an additive `execute_with(catalog, settings, stmt)` entry (P3-A seam) and reads T1 engine fields (`threads`, `memory_limit`, `max_memory`, `temp_directory`, `max_temp_directory_size`, `preserve_insertion_order`, `enable_optimizer`, `disabled_optimizers`, profiling ones). |

### 1.2 What changed since `docs/p3-profile-baseline.md` (corrections)

- Commit `863a8e5` (after the baseline) landed vectorized scan/agg fast paths: **current**
  `tests/bench.py --skip-generate` is `duckdb q6 0.180 s/107.2 MB, bloodduck 0.060 s/15.2 MB;
  duckdb q6_group_by 0.190 s/113.7 MB, bloodduck 0.070 s/15.1 MB`. DuckDB CLI: q6
  0.06–0.08 s / ~76–81 MB. Baseline's 0.09 s / 0.13 s buckdb numbers are stale.
- Baseline line references have shifted: row-group loop is `exec/exec.blood:2301–2342`
  (was 1717/1800), `filter_cols` `:1934`, `project_cols` `:1953`, `agg_feed` `:2025`,
  `run_aggregate` `:2228`. Old profile-hook proposal (§6 of baseline) partly landed as
  `prof_enabled`/`prof_write` + two PROFILE lines (§1.1).
- Baseline in-process reference: DuckDB 2.0.1 threads=8 median **13.1 ms** (q6) / **15.4 ms**
  (q6_group_by); buckdb subprocess wall 60 ms / 70 ms → **~4.5x query-time gap**.
- The plan/audit said 46 optimizers; 2.0.1 returns **47** rows from `duckdb_optimizers()`.
- `duckdb_settings()` columns are `name, value, description, input_type, scope, aliases,
  typed_value` (no `type` column).
- The task brief's `PRAGMA enable_profiling json` and `custom_profiling_settings` assumptions
  are wrong for 2.0.1 — see §2.7.
- The baseline oracle CLI path `/home/garrett/.hermes/cache/scratch/dcli/duckdb` was not the
  path used here; the CLI at `.../scratch/duckdb-cli/duckdb` is real and reports 2.0.1.

---

## 2. DuckDB 2.0.1 behavioral contracts (probed)

All probes below are reproducible with the given CLI/Python paths; recorded outputs are
verbatim fragments (ellipses mark omitted output). Paths: `$D` = oracle CLI, `$PY` = oracle
Python, `$P` = `tests/bench-data/lineitem.parquet`.

### 2.1 Threads, parallel execution, insertion order

```sh
$D -no-agent -csv -c "SELECT current_setting('threads'), current_setting('worker_threads'),
  current_setting('preserve_insertion_order'), current_setting('temp_directory'),
  current_setting('max_temp_directory_size')"
# -> 8,8,true,.tmp,90% of available disk space
```

| Probe | Observed |
|---|---|
| `SET threads=0` | `Syntax Error: Must have at least 1 thread!` |
| `SET threads='abc'` | `Invalid Input Error: Failed to cast value: Could not convert string 'abc' to INT64` |
| `SET threads=4; SELECT current_setting('threads')` | `4` |
| `PRAGMA threads=4` | works, prints `WARNING:\nUsing "PRAGMA threads=..." to set a setting is deprecated and will be removed in a future release, use "SET threads=4"...` to stderr |
| `PRAGMA threads` (query form, no `=`) | `Catalog Error: Pragma Function with name threads does not exist!` |
| `EXPLAIN`/`EXPLAIN ANALYZE` text with threads=1 vs 8 | **identical** plan text — no parallel marker in text plans |
| q6_group_by in-process, 5 warm runs, threads=1 | `[64.4, 48.3, 46.1, 43.7, 45.8] ms` (median 45.8) |
| same, threads=8 | `[25.1, 21.4, 20.7, 23.1, 24.3] ms` (median 23.1) |
| `EXPLAIN (ANALYZE, FORMAT JSON)` threads=1 | `query.cpu_time 0.0453`, `query.total_time 0.0516`, `system.peak_buffer_memory 6,624,280`, `system.total_memory_allocated 786,432`, `total_rows_scanned 31,875` |
| same, threads=8 | `cpu_time 0.1174` (> `total_time 0.0219`), `peak_buffer_memory 38,371,128`, `total_memory_allocated 19,398,656`, `total_rows_scanned 31,875` |

Insertion order (3 runs each, threads=8):

```sql
SELECT l_orderkey FROM read_parquet('$P') LIMIT 5;
```

- `preserve_insertion_order=true` → `1,2,3,4,5` on every run (file order).
- `preserve_insertion_order=false` → `122881,122882,122883,122884,122885` on every run
  (row group 2 start) — the scan is allowed to re-order when the setting is off.

Contract buckdb must reproduce: `threads` default = 8 here (`worker_threads` alias), min 1;
parallel speedup from row-group morsels; `cpu_time` may exceed `total_time` under
parallelism; `peak_buffer_memory` grows with concurrency (38 MB vs 6.6 MB at 8 threads) —
this is the RSS budget headroom (DuckDB CLI is 76–81 MB). `preserve_insertion_order=true`
must keep a serial-equivalent result order; `false` permits re-ordering and DuckDB permits
it to be observed.

Existing slt shard for order preservation: `tests/slt/limit/test_preserve_insertion_order.test`.

### 2.2 memory_limit and spilling

`SET memory_limit` accepts binary-size strings; displayed value is rounded binary units
(`'150MB'` → `143.0 MiB`, `'100MB'` → `95.3 MiB`). Invalid: `SET memory_limit='abc'` →
`Parser Error: Memory must have a number (e.g. 1GB)`. `'100kB'` is accepted (no minimum
rejection observed).

Probes with `memory_limit='64MB'`, `threads=2`, `preserve_insertion_order=false`,
`temp_directory=<dir>`, read via `EXPLAIN (ANALYZE, FORMAT JSON)`:

| Query | `system.total_bytes_spilled` | `peak_temp_dir_size` | operator |
|---|---:|---:|---|
| `SELECT i%5000000 k,count(*) FROM range(30000000) t(i) GROUP BY 1 ORDER BY c DESC,k LIMIT 3` | **912,687,104** | 916,717,568 | `HASH_GROUP_BY` 5,000,000 rows, timing 3.84 s |
| `SELECT i,i%7 FROM range(20000000) t(i) ORDER BY i%1000003,i` | **423,460,864** | 360,022,016 | `ORDER_BY` 20,000,000 rows, timing 5.59 s |
| `… range(20000000) JOIN range(1000000) …` | 0 | 0 | `HASH_JOIN` 20,000,000 rows, 1.09 s (build side fits) |

OOM behaviour (did not spill / could not spill):

- `memory_limit='20MB'`, threads=4, 30M-row group-by:
  ```
  Out of Memory Error: failed to allocate data of size 4.0 MiB (17.1 MiB/19.0 MiB used)

  Possible solutions:
  * Reducing the number of threads (SET threads=X)
  * Disabling insertion-order preservation (SET preserve_insertion_order=false)
  * Increasing the memory limit (SET memory_limit='...GB')

  See also https://duckdb.org/docs/current/guides/performance/how_to_tune_workloads
  ```
- `max_temp_directory_size='1MB'`, `memory_limit='32MB'`, spill query:
  `Out of Memory Error: failed to offload data block of size 256.0 KiB (736.0 KiB/976.5 KiB used).`
  After failure the temp dir contains a lock/owner file `duckdb_temp_<pid>_0_owner`.

Temp-file surface:

- `duckdb_temporary_files()` columns `path, size`; returns 0 rows after a query completes
  (spilled files are cleaned up on success; a failure may leave the owner file).
- `duckdb_memory()` columns `tag, memory_usage_bytes, temporary_storage_bytes`.
- `PRAGMA temp_directory` / `PRAGMA threads` query forms are **errors** in 2.0.1
  (`Pragma Function with name … does not exist!`); use `current_setting()`.
- Spill metrics appear in `EXPLAIN (ANALYZE, FORMAT JSON)` `system`/`io` blocks, not in text
  `EXPLAIN ANALYZE`.
- `max_temp_directory_size='1MB'` displays `976.5 KiB` (binary units).

Contract: honor `memory_limit` as an approximate budget; spill hash aggregate and sort when
over budget; clean temp files on success; emit the oracle OOM prefix (`Out of Memory
Error:`) when spill is impossible; surface `total_bytes_spilled`/`peak_temp_dir_size` in
JSON ANALYZE.

### 2.3 Streaming, LIMIT short-circuit, morsel shape

```sh
$D -no-agent -c "EXPLAIN $Q_LIMIT"          # Limit node
$D -no-agent -c "EXPLAIN ANALYZE SELECT l_orderkey FROM read_parquet('$P') LIMIT 5;"
```

- `EXPLAIN SELECT … FROM read_parquet(...) LIMIT 1` renders `Streaming Limit` (`Limit: 1`,
  `~0 rows`) above `Read Parquet` — also above an aggregate (the plan node is called
  Streaming Limit regardless of child). Probe JSON name for a LIMIT node: `LIMIT`/`TOP_N`?
  (JSON name not captured separately; text node is `Streaming Limit`.)
- `EXPLAIN ANALYZE … LIMIT 5` over the 2M-row Parquet:
  ```
  Summary: Total Time: 0.0250s  Data Read: 8.0 MB
  Streaming Limit  Limit: 5   5 rows   0µs
    Table Scan  Function: READ_PARQUET  Projections: l_orderkey
      Row Groups Scanned: 17 / 17
      2,048 rows   0µs
  ```
  **The scan emitted one 2,048-row vector**, not 2M rows — vector size = **2048**. Row-group
  metadata was enumerated (17/17) and the scan read 8.0 MB of column data before the limit
  stopped the pipeline, so LIMIT short-circuit still has I/O read-ahead; the evaluation is
  bounded to one vector.
- `SELECT i FROM range(1000000000) t(i) LIMIT 3` completes in 0.043 s process wall (the
  ~40 ms CLI startup floor), i.e. no 1e9-row loop.
- `EXPLAIN ANALYZE` text includes `Row Groups Scanned: x / y` for table scans and per-operator
  rows + time.

Contract: chunk size 2048; LIMIT/OFFSET stops the upstream pipeline after `limit+offset`
rows; plan renders a streaming limit node; default `preserve_insertion_order=true` keeps
the frozen result order for LIMIT without ORDER BY.

### 2.4 Optimizer and statistics

- `SELECT count(*) FROM duckdb_optimizers()` → **47**. Names include `aggregate_reuse`,
  `build_side_probe_side`, `common_subexpressions`, `filter_pushdown`, `join_order`,
  `limit_pushdown`, `statistics_propagation`, `top_n`, `expression_rewriter`,
  `row_group_pruner`, `compressed_materialization`, `common_subplan`, ….
- Settings: `enable_optimizer` (default true), `disabled_optimizers` (default `''`),
  `approximate_join_order_threshold` (12). No `duckdb_statistics()` / `duckdb_table_stats()`
  table function exists. `ANALYZE <table>` and bare `ANALYZE` succeed; `PRAGMA analyze` is a
  parser error.
- `duckdb_tables()` columns include `estimated_size`, `column_count`; `duckdb_columns()`
  has metadata but **no** min/max/ndv columns in 2.0.1. `pragma_storage_info('big')` exposes
  per-row-group `stats` maps (`min`, `max`, `has_null`, …).
- Join reorder + statistics propagation, probed with `big(500000 rows, k=i%100)` and
  `small(50 rows, k=i%100)`, query `SELECT count(*) FROM small JOIN big ON big.k=small.k`:

  | Setup | Plan shape (JSON children) | Estimates |
  |---|---|---|
  | default | `HASH_JOIN` → [`SEQ_SCAN big` with `Filters: '(k <= 49)'`, `SEQ_SCAN small`] (FROM order reversed: big is left) | join `255102`, big `500000`, small `50` |
  | `SET enable_optimizer=false` | `HASH_JOIN` → [`SEQ_SCAN small`, `SEQ_SCAN big`] (FROM order kept) | join `0`, scans `50`, `500000` |
  | `SET disabled_optimizers='join_order'` | FROM order kept | join `500000` |
  | `SET disabled_optimizers='statistics_propagation'` | order kept, **filter `k <= 49` disappeared** | join `255102` |
  | `SET disabled_optimizers='bogus_opt'` | error: `Parser Error: Optimizer type "bogus_opt" not recognized` | — |

- `EXPLAIN` text shows `~N rows` estimates on operators that have them (Projection, scans,
  joins, aggregates; e.g. `~1 row`, `~255,102 rows`, `~50 rows`, `~500,000 rows`; the Dummy
  Scan box has none); JSON `extra_info["Estimated Cardinality"]` is a string.
- `EXPLAIN ANALYZE` adds `Dynamic Filters: optional: k IN PRF(k)` on the probe side of the
  join (join-filter pushdown), and `Row Groups Scanned: 5 / 5` on the table scan.
- `EXPLAIN (FORMAT JSON)` node shape: `[{"name":"PROJECTION","children":[...],
  "extra_info":{"Projections":"1","Estimated Cardinality":"1"}}]`; `extra_info` values may
  be JSON strings or arrays depending on operator (`Projections` is a string in the join probe
  but an array in other plans — tests must normalise).

Contract: statistics-based estimates and filter propagation, join reordering with
`enable_optimizer`/`disabled_optimizers` toggles (unknown name → the exact parser error),
`ANALYZE` accepted, and estimates shown in EXPLAIN. Unimplemented optimizers listed by
`duckdb_optimizers()` are P3 non-goals; disabling them is a no-op.

### 2.5 Prepared statements

Parser already has all three statements and `Expr.Param`; the oracle surface is:

| Probe | Observed |
|---|---|
| `PREPARE p AS SELECT $1::INT + 1 AS x; EXECUTE p(5)` | columns `x`, value `6`; prepared statement text stored as `SELECT (CAST($1 AS INTEGER) + 1) AS x` |
| `PREPARE q AS SELECT $a::INT * 2 AS x, $b::VARCHAR AS y; EXECUTE q(a := 3, b := 'hi')` | named args (`name := expr`) work; positional use on named params: `Invalid Input Error: Parameter argument/count mismatch, identifiers of the excess parameters: 1, 2` |
| `PREPARE p AS SELECT ? + 1; EXECUTE p(4)` | `?` is positional `$1`; output column `($1 + 1)`, value `5` |
| `PREPARE p AS SELECT 1; EXECUTE p(1)` | `Invalid Input Error: Parameter argument/count mismatch, identifiers of the excess parameters: 1` |
| `PREPARE p AS SELECT $1::INT; EXECUTE p(1,2)` | `… identifiers of the excess parameters: 2` |
| `PREPARE p AS SELECT $1::INT + $2::DOUBLE; EXECUTE p(1)` | `Invalid Input Error: Values were not provided for the following parameters: 2` |
| `EXECUTE nope(1)` | `Binder Error: Prepared statement "nope" does not exist` |
| `PREPARE p AS SELECT $1::INT; EXECUTE p('abc')` | `Conversion Error: Could not convert string 'abc' to INT32` |
| `PREPARE p AS SELECT $1::INT + 1; EXECUTE p(3.7)` | `5` (arg is cast, rounds) |
| `PREPARE p(INT) AS SELECT $1 + 1` | `Not implemented Error: TypeList for prepared statement has not been implemented.` |
| `PREPARE p AS SELECT 1; PREPARE p AS SELECT 2; EXECUTE p()` | `2` (re-prepare replaces silently); `EXECUTE p()` with no args for zero-param statement works |
| `DEALLOCATE missing` | silent success, exit 0 |
| `DEALLOCATE ALL` | `Parser Error: syntax error at or near "ALL"` |
| `SELECT $1` (not prepared) | `Prepared statement parameters cannot be used directly\nTo use prepared statement parameters, use PREPARE to prepare a statement, followed by EXECUTE` |
| Python `conn.execute("EXECUTE p(?, ?)", [4, 2.5])` | `Binder Error: Unexpected prepared parameter. This type of statement can't be prepared!` |
| `SELECT * FROM duckdb_prepared_statements()` | columns `name, statement, parameter_types, result_types`; `p, SELECT (CAST($1 AS INTEGER) + 1), [UNKNOWN], [INTEGER]`; no params → `NULL`; `SELECT $1` → `[UNKNOWN], NULL`; `PREPARE p AS SELECT 1` → `NULL, [INTEGER]`; `PREPARE p AS SELECT count(*) …` → statement normalized to `SELECT count_star() FROM "range"(3)`, `[BIGINT]` |

`PREPARE`/`EXECUTE`/`DEALLOCATE` are session-scoped (Python connection); prepared entries
survive `EXECUTE` and disappear after `DEALLOCATE`.

Contract: store raw SQL + param metadata at PREPARE (bind at EXECUTE to avoid stale plans);
types stay UNKNOWN until execute; result types inferred where possible; errors byte-match
the fragments above; `statement` text normalisation is best-effort (P3-L tests compare
`parameter_types`/`result_types` and only simple `statement` texts).

### 2.6 EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON — columns, rows, format

Probed via Python (`duckdb.connect().execute(q).description / .fetchall()`):

| Query | columns | rows | key(s) in `explain_key` | `explain_value` |
|---|---|---|---|---|
| `EXPLAIN SELECT 1` | `explain_key VARCHAR, explain_value VARCHAR` | 1 | `physical_plan` | box-drawing text tree with `~1 row` estimates |
| `EXPLAIN ANALYZE SELECT 1` | same | 1 | `analyzed_plan` | `╭─ Summary ─╮ Total Time: 0.0006s` + tree with `1 row  0µs` |
| `EXPLAIN (FORMAT JSON) SELECT 1` | same | 1 | `physical_plan` | JSON **array** of `{name, children, extra_info}` |
| `EXPLAIN (ANALYZE, FORMAT JSON) SELECT 1` | same | 1 | `analyzed_plan` | JSON **object**: `io`, `operator`, `optimizer`, `physical_planner`, `planner`, `query`, `system` |
| `EXPLAIN (FORMAT TEXT) SELECT 1` | same | 1 | `physical_plan` | same as default text |

`EXPLAIN (ANALYZE, FORMAT JSON)` JSON schema (probed keys):

- `io`: `total_bytes_read, total_bytes_written, total_read_operations, total_read_time,
  total_write_operations, total_write_time`
- `operator`: root `RESULT_COLLECTOR` → `EXPLAIN_ANALYZE` → plan operators; each node
  `{name, type, timing (seconds), intermediate_rows, intermediate_size_bytes, extra_info,
  children}`
- `optimizer`: map `pass_name → seconds` + `total_time`; `physical_planner`:
  `column_binding, create_plan, resolve_types, total_time`; `planner`: `binding_time,
  total_time`
- `query`: `cpu_time, sql, total_bytes_scanned, total_intermediate_rows,
  total_intermediate_size_bytes, total_row_groups_scanned, total_row_groups_to_scan,
  total_rows_scanned, total_time`
- `system`: `blocked_thread_time, peak_buffer_memory, peak_streaming_buffer_size,
  peak_temp_dir_size, total_bytes_spilled, total_memory_allocated`

CLI note: `duckdb -no-agent -csv -c "EXPLAIN SELECT 1"` prints the **rendered box table**, not
`explain_key,explain_value` CSV rows — the CLI formats the single explain column. Golden
SQL cases must therefore not compare EXPLAIN via the `--csv` value harness; use the JSON
output and a dedicated structural harness (§4).

Text `EXPLAIN ANALYZE` on the Parquet q6 (threads=1) included:
`Summary Total Time: 0.0628s / Data Read: 9.0 MB`, `Ungrouped Aggregate`, `Projection
31,875 rows`, `Table Scan Function: READ_PARQUET`, `Projections: l_discount,
l_extendedprice`, `Filters: …`, `Total Files Read: 1`, `Filename(s): …`, `Row Groups Scanned:
17 / 17`, `31,875 rows 40.0ms`.

Contract: two-column result `explain_key, explain_value`, 1 row; keys `physical_plan` /
`analyzed_plan`; JSON shape as above. Text art is human-readable DuckDB-style, not a
byte-golden requirement.

### 2.7 Profiling pragmas and settings

Registered `duckdb_settings()` rows matching profiling: `enable_profiling` (LOCAL, VARCHAR,
default NULL), `profile_output`, `profiling_output`, `profiling_coverage` (default
`SELECT`), `profiling_renderer_settings` (MAP(VARCHAR, VARCHAR), default `{}`).
`profiling_mode` is **not** a row in `duckdb_settings()` but is accepted by SET/PRAGMA.
`custom_profiling_settings` is **not** recognised at all in 2.0.1.

| Probe | Observed |
|---|---|
| `PRAGMA enable_profiling='json'` | accepted; `current_setting('enable_profiling')` = `json` |
| `PRAGMA enable_profiling` (bare) | accepted; value becomes `query_tree`; prints a query_tree box to stdout after the next query |
| `PRAGMA enable_profiling json` (no `=`) | `Parser Error: syntax error at or near "json"` |
| `PRAGMA enable_profiling='bogus'` / `PRAGMA enable_profiling='detailed'` (invalid format) | `Invalid Input Error: "bogus" is not a valid FORMAT argument, valid options are: default, text, query_tree, query_tree_optimizer, no_output, json, html, graphviz, yaml, mermaid, compact` |
| `SET profiling_mode='detailed'` / `PRAGMA profiling_mode='detailed'` | accepted; `current_setting('enable_profiling')` = `query_tree` (observed for `standard`, `detailed`, `all` — all map to `query_tree`) |
| `SET profiling_mode='default'` / `'query_tree'` / `'query_tree_optimizer'` | `Parser Error: Unrecognized profiling mode "default", supported formats: [standard, detailed, all]` |
| `PRAGMA profiling_mode` (no value) | `Catalog Error: Pragma Function with name profiling_mode does not exist!` |
| `PRAGMA custom_profiling_settings=…` / `SET custom_profiling_settings=…` | `Catalog Error: unrecognized configuration parameter "custom_profiling_settings"` |
| `SET profiling_coverage='SELECT'` / `'ALL'` | accepted |
| `SET profiling_coverage='BOGUS'` | `Not implemented Error: Enum value: unrecognized value "BOGUS" for enum "ProfilingCoverage"` |
| `PRAGMA profiling_output='/tmp/x.json'` + `PRAGMA enable_profiling='json'` + query | writes the full JSON ANALYZE-style document (same shape as §2.6) to `/tmp/x.json` |
| `profiling_output` empty | output printed to stdout (query_tree / JSON text) |

Contract: `enable_profiling` values limited to the 11-name list above with the exact error;
bare `PRAGMA enable_profiling` → `query_tree`; legacy `profiling_mode` accepts
standard|detailed|all (all map to `query_tree`); `profiling_output` writes the JSON/text
document to a file; `profiling_coverage` SELECT|ALL; `custom_profiling_settings` must **not**
be accepted; `profiling_renderer_settings` accepted as a MAP setting and ignored (or
selectively honoured) in P3.

### 2.8 Temp directory and temp files

- `temp_directory` default `.tmp` (relative to cwd), `max_temp_directory_size` default
  `90% of available disk space`, `temp_file_encryption` default false,
  `operator_memory_limit` default NULL, `streaming_buffer_size` / `max_streaming_buffer_size`
  default `10.0 MiB`, `write_buffer_row_group_count` 5.
- Temp directory settings are `current_setting`-visible; bare `PRAGMA temp_directory` errors.
- On spill, files land in `temp_directory`; after success the directory is empty again.
  Failure path leaves `duckdb_temp_<pid>_0_owner` (lock/owner file).
- Exceeding `max_temp_directory_size` gives the "failed to offload data block" OOM text in
  §2.2.
- `duckdb_temporary_files()` → 0 rows post-query; `duckdb_memory()` exposes
  `temporary_storage_bytes`.

Contract: resolve `temp_directory` at spill time, create if absent, write/read/cleanup
temp files, enforce `max_temp_directory_size`, surface spill stats in the profiler JSON,
and keep `duckdb_temporary_files()` empty once the query finishes.

---

## 3. Target execution engine design

### 3.1 Vector/morsel core (`exec/vector.blood`, P3-B)

```
pub const VECTOR_SIZE: u64 = 2048           // confirmed by LIMIT-5 scan emitting 2,048 rows

pub struct DictText { dict: Vec<str>, codes: Vec<u32>, validity: Vec<u64>, n: u64 }
pub enum ChunkCol { Plain(bd.types.Column), Dict(DictText) }
pub struct Chunk { cols: Vec<ChunkCol>, n: u64, sel: Vec<u32> }   // empty sel == identity
```

- Selection vectors are `Vec<u32>` row indices into the chunk arrays; NULL never appears in
  a selection (a filter drops NULL-predicate rows, like the current mask value `1`).
- Kernels are typed over `bd.types.Column` vectors (ints/i64, doubles/f64, bools, decimal
  i64-payload, dates/timestamps as i64) with a `Value`-based fallback for unsupported
  expressions so semantics are preserved exactly: `sel_cmp_const`, `sel_cmp_col`, `sel_and`,
  `sel_or`, `sel_not`, `sel_count`, `gather(col, sel)`, arithmetic kernels (`+ - * /` with
  the same checked-overflow errors as `eval`), and `project_vec(expr, chunk) -> ChunkCol`.
- Checked arithmetic fallback: on overflow or unsupported type, call the existing per-row
  `eval` path for the chunk and return its `DbError` unchanged.
- `ChunkCol::Dict` is declared now, produced only by P3-E; P3-B implements the Plain paths
  and `DictText` accessors so P3-E does not edit `exec/vector.blood`.

### 3.2 Streaming pipeline (`exec/pipeline.blood`, P3-C)

- Pull-based chunk pipeline for leaves `ScanFile(Parquet)`, in-memory table scan, and
  `TableFunction` (range/generate_series), with operators `Filter`, `Project`, `Limit`,
  `Aggregate` and later `Order/TopN`. Each source yields chunks ≤ 2048 rows; Parquet row
  groups are split into 2048-row slices (initial cut: decode the row group as today and
  slice the chunk; a later storage change may decode per chunk — see Open items).
- `Limit` computes `limit + offset`, requests only the chunks it needs, and stops calling
  the source as soon as it has enough rows (a `stopped` flag on the stream); offset rows
  are dropped without producing output columns.
- Entry: `pub fn try_stream(cat, rel, outer, profile) -> Option<(Vec<Column>, u64)>`; returns
  `.None` for unsupported shapes so `run_rel_m` falls back to the existing recursive path
  unchanged. This keeps the change incremental and makes each conversion testable.
- `Limit` plan text renders as `Streaming Limit` with `Limit: N` (DuckDB node name).

### 3.3 Typed aggregation (`exec/aggregate.blood`, P3-D; `exec/dict_keys.blood`, P3-E)

- `GroupKeyTable`: `hashes: Vec<u64>`, key columns stored typed (`Vec<ChunkCol>` +
  `dict` handle), built from `groups: Vec<bd.plan.Expr>` over a chunk with a selection.
  Keys are hashed from raw typed bytes (the string `append_key` serialisation is only the
  fallback for unsupported key types).
- `AggRuntime { groups, states: Vec<Vec<AggState>>, seen, spill: Option<SpillSink> }`:
  `update(inputs: &[ChunkCol], sel, keys: &GroupKeyTable)` and `finalize() -> (Vec<Column>, n)`.
  Vector fast paths for `count(*)`, `sum(col)`, `sum(a*b)` (product vector then sum),
  min/max; per-row `AggState.step/step_pair` fallback for DISTINCT, FILTER, ordered
  aggregates, and extension aggregates.
- `partials()` exposes per-group keys + `AggState`s for P3-I merge; merge uses a new
  `AggState.combine(mut a, AggState b)` (P3-I seam in `functions/aggregate.blood`) for the
  built-in aggregates (count/sum/avg/min/max; float sum order may differ).
- P3-E adds `exec/dict_keys.blood`: `GroupKeyTable` construction from `ChunkCol::Dict`
  (hash on `u32` codes, equality on codes within one dictionary); grouping by dict text then
  materialises output text only at `finalize`, not for every input row.

### 3.4 Parallel scheduler (`exec/parallel.blood`, P3-I)

- Morsel = one Parquet row group (or a range slice); a bounded work queue holds
  `(morsel_id, rg)`; `threads` workers (from `Settings`, default 8, min 1) pull morsels,
  run the pipeline up to a partial aggregate, and push partial states to a merge slot keyed
  by morsel order.
- `preserve_insertion_order=true`: final merge walks worker partials in morsel order, and
  non-aggregate parallel stages emit chunks in morsel order (serial-equivalent result order).
  `false`: merge order is arbitrary (oracle observes re-ordering from row group 2).
- Blood implementation constraint: explicit worker tasks only, no captured mutable
  closures (plan §3.2). If the worker-pool prototype cannot be made safe in Blood, fall
  back to a small fixed worker set per query with owned morsel inputs and a shared result
  vector keyed by morsel id; this is a feasibility spike at the start of P3-I.
- Parallel scope for P3-I: Parquet/table scan → filter/project → partial aggregate (grouped
  and ungrouped) and parallel per-morsel sort with k-way merge when `Order` sits on top.
  Parallel hash join build/probe and window are **not** in P3-I (§8).
- Timing: parallel operator time can exceed wall time; `query.cpu_time` is the sum across
  threads (oracle `cpu_time 0.117 s` vs `total_time 0.022 s`).

### 3.5 Memory manager + spill (`exec/memory.blood` P3-J; `exec/spill.blood` P3-K)

- `MemTracker { budget: u64, used: u64, peak: u64 }` per query, passed through the
  pipeline/chunk operators and workers; operators report allocations (chunk buffers, hash
  tables, sort runs). `memory_limit`/`max_memory` from Settings (binary-size parse, default
  15.1 GiB per `settings.blood`); `operator_memory_limit` optionally caps intermediates.
- Over budget: attempt spill (P3-K) for aggregate/sort; otherwise fail with a new
  `ErrorKind.OutOfMemory` (`types/types.blood:2261`, label `Out of Memory Error`) and the
  oracle text with the three "Possible solutions" bullets.
- Buffer pool: reuse chunk/column buffers across row groups and workers (removes the
  17-RG `Column.with_capacity` churn and the per-row-group `open_input` in
  `ParquetSource.read_group`); `ParquetSource` gets one open fd per scan.
- Spill: temp files under `temp_directory` (default `.tmp`), a `duckdb_temp_<pid>_0_owner`
  owner file created while temp storage is in use (observed as a leftover after a failed
  spill), cleanup on success, `max_temp_directory_size` check, stats
  (`total_bytes_spilled`, `peak_temp_dir_size`, `io.total_bytes_read/written`) fed to the
  profiler JSON via `system`/`io` blocks.
- Spill formats: hash aggregate (key bytes + serialised built-in `AggState` partials; re-read
  partitions and combine) and external sort (run files + k-way merge); join spill is not P3.

### 3.6 Statistics and optimizer (`planner/optimizer.blood`, `planner/stats.blood` P3-F;
`storage/parquet_stats.blood` P3-F)

- `Stats { rows: u64, cols: Vec<ColStats { nulls, min, max, ndv? }> }`; built from in-memory
  `Table.batch` (exact) or Parquet footer per-row-group column statistics (new
  `storage/parquet_stats.blood`; `storage/parquet_thrift.blood` gains the Statistics fields).
  No sampling/HLL in P3.
- `estimate(rel, stats) -> f64` and `optimize(rel, catalog, settings) -> Rel`, called from
  `plan_stmt` after `prune_stmt` (seam `planner/bind.blood:54`), gated by `enable_optimizer`
  and `disabled_optimizers`.
- Passes implemented in P3-F, in order: `expression_rewriter` (constant folding, boolean
  simplification), `statistics_propagation` (range/equality filters + join-key min/max →
  selectivity and derived predicates), `filter_pushdown` (predicates stay on the scan's
  Filter node; merged for EXPLAIN display; no `ScanFile` IR change), `join_order`
  (cardinality-based left-deep reorder; small side becomes the right/build side; skip
  reorder above `approximate_join_order_threshold` tables), `limit_pushdown` + `top_n`
  (LIMIT into scan/stream; `ORDER BY + LIMIT` as top-N when safe).
- `ANALYZE [table]` statement accepted (planner `Statement.Analyze` or a no-op pass);
  stats recomputed when table row count changes.
- Named optimizers not in this list are accepted in `disabled_optimizers` (validated against
  the 47-name list to match the parser error) and are no-ops. `duckdb_optimizers()` keeps
  listing the oracle names (W7).

### 3.7 Prepared statements (`exec/prepared.blood` + `planner/prepared.blood`, P3-L)

- `bd.types.PreparedEntry { name, sql, param_types: Vec<str>, result_types: Vec<str> }`
  stored in `Catalog.prepared: Vec<PreparedEntry>` (types seam; no parser/planner types in
  `types` package).
- `Planner`: `Stmt.Prepare` renders the inner statement with `bd.plan.render_stmt` (already
  public) and stores SQL; result types are computed by binding once with placeholder
  `Expr.Param` values; parameter types remain `UNKNOWN`. `Stmt.Execute` looks up the entry
  in `catalog.prepared`, re-parses the stored SQL, substitutes `Expr.Param` (index/name/`?`)
  with the `EXECUTE` argument expressions (AST substitution), then binds normally. This
  gives correct per-execute casts (`EXECUTE p(3.7)` into `$1::INT` → `5`) and avoids stale
  plans. Missing/extra/named/positional errors are checked before binding.
- `Stmt.Deallocate` → `Statement.Deallocate { name }`, exec removes the entry (missing name
  is silent). `TypeList` (`PREPARE p(INT)`) keeps the oracle `Not implemented Error:
  TypeList for prepared statement has not been implemented.` message.
- `SELECT $1` outside PREPARE: binder produces the oracle "Prepared statement parameters
  cannot be used directly\nTo use prepared statement parameters, use PREPARE to prepare a
  statement, followed by EXECUTE".
- `duckdb_prepared_statements()` (new table function in the W7 dispatch) reads
  `catalog.prepared` and emits `name, statement, parameter_types, result_types` with the
  bracket formatting observed in §2.5 (`statement` normalisation best-effort).

### 3.8 EXPLAIN and profiler (`exec/explain.blood` P3-G; `exec/profile_emit.blood` P3-H)

- `Profile` (P3-A): per-operator event tree mirroring the plan (`OpEvent { name, type,
  parent, start_ns, end_ns, rows, bytes, spilled_bytes, peak_mem, extra_info }`) plus phase
  counters from the current PROFILE lines. Threaded through private execution entry points;
  inactive (no allocation/timing) unless a sink is attached or `BLOODDUCK_PROFILE=1`.
- `Statement.Explain { analyze, format: Option<str>, inner: Box<Statement> }` (plan seam);
  binder validates the format names against the oracle list and errors with the oracle text;
  `exec/explain.blood` renders:
  - text: DuckDB-style operator tree with `~N rows`, operator fields (Filters, Groups,
    Aggregates, Projections, Join Type, Conditions, Table/Function, Row Groups Scanned) and,
    for ANALYZE, `Summary` (`Total Time`, `Data Read`), per-operator rows + time;
  - JSON: array of `{name, children, extra_info}` for EXPLAIN; full `io/operator/optimizer/
    physical_planner/planner/query/system` object for ANALYZE, with unimplemented fields
    reported as 0 until P3-I/J/K fill them.
- Output is a `ResultSet` with schema `(explain_key VARCHAR, explain_value VARCHAR)`, 1 row:
  key `physical_plan` or `analyzed_plan`. The CLI prints the single value; `bux_backend`
  may delegate later.
- P3-H: `enable_profiling` (11-value format list; bare pragma → `query_tree`), legacy
  `profiling_mode` (standard|detailed|all → query_tree), `profiling_output` (file) or
  stdout, `profiling_coverage` SELECT|ALL, `profiling_renderer_settings` accepted/ignored.
  Post-statement hook: `execute_with` records whether this statement is covered; the CLI
  takes the rendered text with `bd.exec.profile_take()` and prints it when no file is set
  (`exec` has no `Stdio` capability). File emission is done inside `profile_emit.blood`
  (`std.sys.Fs`).

### 3.9 New files vs shared seams (disjointness rule)

P3 slices never edit another slice's new file. All changes to legacy files are narrow,
signature-frozen **seams** applied by the P3 integrator in merge order:

| Shared file | Seam edits (by slice) |
|---|---|
| `exec/exec.blood` | A: profile plumbing + `execute_with(catalog, settings, stmt)`; B: `filter_cols`/`project_cols`/`pred_mask` kernel calls; C: `run_rel_m` stream entry + `run_limit`; D: `run_aggregate` typed runtime; G: explained execution entry; H: post-statement profile hook; I: parallel aggregate entry + settings; J: memory budget plumbing; K: order/agg spill hooks; L: `Prepare`/`Deallocate` arms |
| `types/types.blood` | J: `ErrorKind.OutOfMemory`; L: `Catalog.prepared` + `PreparedEntry` (P3-E needs no types edit — `DictText` lives in `exec/vector.blood`) |
| `planner/plan.blood` | G: `Statement.Explain`; L: `Statement.Prepare`, `Statement.Deallocate` |
| `planner/bind.blood` | F: `optimize` call after `prune_stmt`; G: `Stmt.Explain` arm; H: profiling PRAGMA assignment; L: Prepare/Execute/Deallocate arms + prepared table function |
| `planner/bind_expr.blood` | L: `Expr.Param` binding/diagnostic |
| `functions/aggregate.blood` | I: `AggState.combine` for built-in aggregates |
| `storage/parquet_page.blood` | E: pub dictionary-code decode helper |
| `storage/parquet_thrift.blood` | F: column-chunk Statistics fields |
| `storage/parquet_reader.blood` | J: fd/buffer reuse in `read_group` (optional) |
| `cli/main.blood`, `bux_backend/backend.blood` | H: `profile_take()` print; I: interim `BLOODDUCK_THREADS` env read (removed when P8 `SET` lands) |
| `tests/parity_v02.py` | integrator: one auto-loader block for `tests/cases_p3_*.py` |
| `tests/bench.py` | A: `--inproc` (DuckDB in-process query-time table) |
| `tests/robustness.py` | integrator: malformed-input cases listed by each slice |

---

## 4. Slice plan (P3-A … P3-L)

Standard gate set (unless a slice adds to it):

```sh
blood check <touched pkg>            # e.g. blood check exec; blood check planner
blood test  <touched pkg>            # e.g. blood test exec  (89 tests today)
python3 tests/parity.py              # 139 cases vs DuckDB 2.0.1
python3 tests/parity_v02.py          # full v0.2 + wave corpus
python3 tests/robustness.py          # no trap/signal; clean Error: exit
python3 tests/bench.py --skip-generate
python3 tests/bench.py --skip-generate --inproc   # after P3-A
```

`G` = the standard gate set above plus a fresh reviewer APPROVE before commit (project
rule). G1 = check/test, G2 = parity, G3 = parity_v02, G4 = robustness, G6 = bench.

### 4.0 Slice table

| Slice | Scope | New files (owned; exclusive) | Depends | Parallel lane | Key target / extra gate |
|---|---|---|---|---|---|
| **P3-A** | Operator profiler + counters; `execute_with`; `bench --inproc` | `exec/profile.blood`, `exec/profile_tests.blood` | — | lane 1 | profile phases non-zero; bench unchanged (<2%) |
| **P3-B** | Chunk/selection-vector core + typed kernels | `exec/vector.blood`, `exec/vector_tests.blood` | — | lane 1 | kernel tests; q6 filter/project improves; no regression |
| **P3-C** | Chunked streaming pipeline + LIMIT/OFFSET short-circuit | `exec/pipeline.blood`, `exec/pipeline_tests.blood` | B (A opt.) | lane 1 (after B) | LIMIT chunk-count unit; slt limit shard |
| **P3-D** | Typed hash aggregate + vectorized updates | `exec/aggregate.blood`, `exec/aggregate_tests.blood` | B, C | lane 1 (after C) | q6_group_by query-time −15%; unfiltered 2-key group −2x |
| **P3-E** | Dictionary-preserving Parquet string decode + dict-code keys | `storage/parquet_dict.blood`, `storage/parquet_dict_tests.blood`, `exec/dict_keys.blood`, `exec/dict_keys_tests.blood` | B, D | lane 4 (storage) | q6_group_by −25%; q6_group_by allocs drop |
| **P3-F** | Optimizer passes + statistics + join order | `planner/optimizer.blood`, `planner/optimizer_tests.blood`, `planner/stats.blood`, `storage/parquet_stats.blood`, `storage/parquet_stats_tests.blood` | — | lane 2 | estimate/join-order fixtures; optimizer differential parity; bench no regression |
| **P3-G** | EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON | `exec/explain.blood`, `exec/explain_tests.blood`, `tests/explain_parity.py`, `tests/gen_p3_fixtures.py`, `tests/fixtures/p3/` | A, F | lane 2 (after A, F) | explain_parity vs oracle JSON; text structural checks |
| **P3-H** | Profiling settings/pragmas + output emission | `exec/profile_emit.blood`, `exec/profile_emit_tests.blood` | A, G, P8 settings | lane 2 | pragma + error wording parity; JSON file shape |
| **P3-I** | Parallel morsel scheduler + parallel scan/filter/aggregate | `exec/parallel.blood`, `exec/parallel_tests.blood` | C, D, A (+Settings) | lane 3 (after D) | q6 ≤25 ms @4 / ≤18 ms @8 threads; pio order test; RSS |
| **P3-J** | Memory manager, buffer reuse, read-path decode micro-opt, OOM wording | `exec/memory.blood`, `exec/memory_tests.blood` | B, C, D (+Settings) | lane 3 | memory_limit/OOM wording; RSS/alloc drop |
| **P3-K** | Spill + temp files | `exec/spill.blood`, `exec/spill_tests.blood` | D, J | lane 3 (after J) | forced spill tests; spilled bytes in JSON ANALYZE; temp cleanup |
| **P3-L** | Prepared statements + `duckdb_prepared_statements()` | `exec/prepared.blood`, `exec/prepared_tests.blood`, `planner/prepared.blood`, `planner/prepared_tests.blood` | — (parser exists) | lane 5 (immediate) | PREPARE/EXECUTE parity + error wording; re-bind per execute |

Lane summary: **lane 1** A→B→C→D→E; **lane 2** F→G→H; **lane 3** J→I→K (J/I order is
flexible; both need execute_with); **lane 5** L immediately. Any lane may only write its
slice's new files; seams are applied by the integrator when that slice is accepted.

---

### P3-A — Exec profiler: per-operator counters, timings, `execute_with`

**Scope.** Replace the two ad-hoc `PROFILE aggregate …` writes with a structured `Profile`
sink: per-operator tree events (`start_ns/end_ns`, `rows`, `bytes`, `spilled_bytes`,
`peak_mem`, `extra_info`), phase counters (pred_decode / filter / other_decode / copy / agg,
scan chunk count, group lookups, groups), and a profile-attached flag checked once per
query. Instrument `run_rel_m`/`run_aggregate`/`run_chain_rg`/`run_query_planned`. Add an
additive `pub fn execute_with(mut catalog, settings: bd.types.Settings, stmt)` that old
`execute` delegates to (`Settings.new()`), so later slices can read T1 settings without
waiting for P8 `SET`. Keep `BLOODDUCK_PROFILE=1` writing the same phase lines to
`/tmp/bloodduck-profile.log` (existing behaviour must not regress). Add
`tests/bench.py --inproc` (DuckDB in-process query-time table next to the process-wall
table). Do **not** render EXPLAIN or read profiling settings (P3-G/H).

**Files owned.** `exec/profile.blood`, `exec/profile_tests.blood`.
**Seams.** `exec/exec.blood` (profile plumbing, remove `prof_enabled`/`prof_write` bodies or
delegate; add `execute_with`); `tests/bench.py` (`--inproc`).

**Oracle-valid tests.** Blood unit tests: a hand-built plan (`ScanFile` over a small Parquet
fixture or table) produces exactly one root event, children in plan order, `rows` equal to
the query result count, every phase counter ≥ 0 and the timed phases sum within 20% of the
measured wall; a profile-disabled run allocates no events. `BLOODDUCK_PROFILE=1` run of q6
and q6_group_by (2M fixture) yields both phase lines with `rgs=17 rows=2000000 sel=31875`;
record the numbers in the slice report (not as a golden). No SQL surface, so no
`cases_p3_a.py`. Add the `tests/parity_v02.py` loader seam (auto-import sorted
`cases_p3_*.py`) and `tests/robustness.py` entry for a malformed profile-log path (no trap).

**Depends.** None.
**Gates.** G (check/test exec; parity; v02; robustness; bench no regression <2%;
`bench.py --inproc` prints DuckDB in-process reference 13.1/15.4 ms).

---

### P3-B — Vector/morsel core + selection-vector kernels

**Scope.** Implement `exec/vector.blood` exactly as in §3.1: `VECTOR_SIZE = 2048`, `Chunk`
(`cols: Vec<ChunkCol>`, `n`, `sel`), `DictText` + `ChunkCol` (Plain paths only; Dict text
accessors ready for P3-E, no Dict producer), typed kernels (`sel_cmp_const`,
`sel_cmp_col`, `sel_and/or/not`, `sel_count`, `gather`, arithmetic kernels with the same
error semantics as `eval`), and `project_vec` with a per-row `Value` fallback. Kernel
fast paths cover only shapes that are provably equivalent to `eval`: same source/target
types, same NULL propagation (SQL three-valued logic: mask 0/1/2), checked arithmetic errors
propagated as `DbError`. Decimal/int128/large-text comparisons fall back to `eval`.
Rewire `filter_cols`/`project_cols`/`pred_mask` to use the kernels when shapes match.

**Files owned.** `exec/vector.blood`, `exec/vector_tests.blood`.
**Seams.** `exec/exec.blood` (`filter_cols` `:1934`, `project_cols` `:1953`, `pred_mask`
`:1793`, `copy_col_by_mask` `:2214` — call kernels; keep mask semantics identical).

**Oracle-valid tests.** `blood test exec` kernel tests with oracle-derived expected values:
NULL comparisons (`NULL = 1` → not selected, mask 1), `AND/OR` with NULL, int/double/decimal
comparisons, overflow errors (`INT_MAX + 1` error text from oracle-probed `eval` path),
selectivity against a brute-force `eval` loop on random chunks. Parity/v02 full corpus must
be unchanged. Bench: q6 must not regress; target the ~10–18 ms filter/copy share drops by
≥25% on the fast path (profiler line from P3-A).

**Depends.** None (types only).
**Gates.** G; extra: kernel-unit parity, q6 non-regression, bench target reported.

---

### P3-C — Chunked streaming pipeline + LIMIT/OFFSET short-circuit

**Scope.** `try_stream` for `ScanFile(Parquet) | Table scan | range/generate_series ->
Filter -> Project -> Limit -> Aggregate` (Limit at any point above the leaf). Sources emit
chunks ≤ 2048; `Limit(limit, offset)` requests only the needed chunks and stops the source;
offset rows consume chunks without output columns. Parquet path: reuse `read_group` and
slice into vectors for the first cut; record the whole-row-group decode limitation as an
open item. Renders `Streaming Limit` in EXPLAIN text (P3-G). `run_rel_m` calls `try_stream`
before its recursive arms; `.None` falls back unchanged. CSV/.duckdb/joins/order/window
remain materialized.

**Files owned.** `exec/pipeline.blood`, `exec/pipeline_tests.blood`.
**Seams.** `exec/exec.blood` (`run_rel_m` `:4544` entry, `run_limit` `:3865`).

**Oracle-valid tests.** Unit: counting source yields exactly `ceil((limit+offset)/2048)`
chunks for `LIMIT n` and no more; `OFFSET > rows` returns 0 rows and reads all chunks once;
`LIMIT 0` reads 0 chunks; `Limit` above `Aggregate` waits for the aggregate. Golden SQL:
`tests/cases_p3_c.py` for LIMIT/OFFSET edge cases (0, huge, offset > rows, LIMIT+ORDER BY
stays ordered; results compared to oracle; `order_sensitive: True`). `tests/slt/limit/` shard currently reports 15 pass / 1 fail; the fail is
`test_preserve_insertion_order.test:5`, `statement ok SET preserve_insertion_order=false`
(`Not implemented Error` because P8's `SET` binding is not landed yet). Once P8 lands, this
shard must pass as a P3-I gate; P3-C adds an equivalent order-preserving LIMIT case to
`cases_p3_c.py` now. Profiler shows scan rows == 2048 for
`LIMIT 5` (as oracle).

**Depends.** P3-B; P3-A optional (counters).
**Gates.** G; extra: LIMIT chunk-count unit and slt limit shard; bench no regression.

---

### P3-D — Typed hash aggregate + vectorized aggregate update

**Scope.** Implement §3.3 `GroupKeyTable` + `AggRuntime`. Typed key encoding for
fixed-width keys (int/uint/double/decimal/date/timestamp/bool) and pre-hashed string keys
(hash text bytes once, compare via text equality — no per-row `append_key` allocation);
NULL keys group like DuckDB. Vectorized `count(*)`, `sum(col)`, `sum(a*b)` (product vector
then sum), `min/max`; per-row `AggState.step/step_pair` fallback for DISTINCT, FILTER,
ordered aggregates, extension kinds, and unsupported arg types (must produce identical
results to today). `AggRuntime` accepts a `GroupKeyTable` from either evaluated group
expressions or (P3-E) dict codes; exposes `partials()` for P3-I. Keep `agg_result` output
geometry unchanged. Do not add `AggState.combine` (P3-I) and do not add dict decoding (P3-E).

**Files owned.** `exec/aggregate.blood`, `exec/aggregate_tests.blood`.
**Seams.** `exec/exec.blood` (`run_aggregate` `:2228`/fast path `:2254–2347` call typed
runtime when eligible; old `agg_feed` remains fallback).

**Oracle-valid tests.** Unit: group-by results keyed by each supported type incl. NULLs,
NaN/double hashing, decimal scale, empty input, `GROUP BY` with 0 keys (ungrouped); compare
against a brute-force `agg_feed` reference in the same test. Golden: `cases_p3_d.py` (grouped
aggregates with mixed/null/float keys; parity_v02 covers existing aggregate semantics incl.
DISTINCT/FILTER — must stay green). Bench: q6_group_by query-time ≥15% better than
pre-slice; unfiltered 2-key group-by ≥2x better than 636 ms baseline; q6 unchanged.

**Depends.** P3-B, P3-C.
**Gates.** G; extra: q6_group_by −15%, unfiltered group-by ≥2x, slt aggregate shard.

---

### P3-E — Dictionary-preserving Parquet string decode + dict-code keys

**Scope.** New `storage/parquet_dict.blood` decodes dictionary-encoded BYTE_ARRAY chunks
into `DictText` (dict values + `u32` codes + validity) without materialising per-row `str`s;
new `exec/dict_keys.blood` builds `GroupKeyTable`s from `DictText` codes and materialises
output text only at finalise. Covers the q6_group_by two string columns (measured 33 ms /
91.6 MiB allocation in baseline §2.3/§3). Must handle dictionary page + data page RLE/bit-
packed codes, plain fallback chunks, >1 data page per chunk, null rows, empty dict, and
nested columns (nested falls back to the existing materialising reader). No change to
`types/types.blood`; `DictText` is already declared by P3-B. Non-goal: comparison/filter
kernels on dict codes (filters either materialise or use the existing text path); no
string-function acceleration.

**Files owned.** `storage/parquet_dict.blood`, `storage/parquet_dict_tests.blood`,
`exec/dict_keys.blood`, `exec/dict_keys_tests.blood`.
**Seams.** `storage/parquet_page.blood` (expose the private code/RLE decode as a package
function); `exec/pipeline.blood` (a dict source path call) and `exec/aggregate.blood`
(accept a `GroupKeyTable` — D's exported API; if an extra hook is needed it lands after D,
sequentially); `exec/vector.blood` is frozen after B (accessors only).

**Oracle-valid tests.** Storage unit tests: dict pages built by pyarrow/duckdb fixtures
(dict + plain chunks, nulls, multi-page, empty dict) decode to the same values as the
existing `read_group`; malformed dict pages (truncated dict, code out of range, RLE count
overflow) return clean `DbError` (no trap). Group-by-by-dict-text golden cases compared to
oracle (including UTF-8 keys, NULL keys, 2-column keys). Bench: q6_group_by query-time ≥25%
better than pre-slice; `blood profile --alloc` shows the 91.6 MiB string allocation gone
(or reduced by ≥80%); q6 unchanged.

**Depends.** P3-B, P3-D.
**Gates.** G; extra: alloc check, q6_group_by −25%, storage/parquet_dict tests, slt aggregate.

---

### P3-F — Optimizer framework + statistics + join order

**Scope.** Implement §3.6. New `planner/stats.blood` (Stats/ColStats; exact in-memory table
stats from `Table.batch`, Parquet stats from the footer) and `planner/optimizer.blood`
(`estimate`, `optimize`). Passes: `expression_rewriter` (constant folding/boolean
simplification), `statistics_propagation` (range/equality filters, join-key min/max → derived
filters and selectivity), `filter_pushdown` (keep filters attached to scan/Filter nodes;
no `ScanFile` IR change), `join_order` (left-deep cardinality reorder up to
`approximate_join_order_threshold`, small side right/build), `limit_pushdown` + `top_n`.
`plan_stmt` calls `optimize` after `prune_stmt`; `enable_optimizer=false` bypasses it;
`disabled_optimizers` filters by pass name and validates names against the 47 oracle names
(`Parser Error: Optimizer type "…" not recognized`). `ANALYZE [table]` accepted as a
statement (recomputes/caches stats; `Statement.Analyze` seam if needed). New
`storage/parquet_thrift.blood` Statistics fields + `storage/parquet_stats.blood` (no
`parquet_reader.blood` edit). No `duckdb_optimizers()` changes.

**Files owned.** `planner/optimizer.blood`, `planner/optimizer_tests.blood`,
`planner/stats.blood`, `storage/parquet_stats.blood`, `storage/parquet_stats_tests.blood`.
**Seams.** `planner/bind.blood` (`plan_stmt` :52–55 call), `planner/plan.blood` only if
`Statement.Analyze` is added, `storage/parquet_thrift.blood` (Statistics fields).

**Oracle-valid tests.** `blood test planner` unit tests: plan shape for the probed
`small JOIN big` query (reorder to big-left/small-right, estimate 255102, derived `k <= 49`,
`enable_optimizer=false` keeps FROM order/estimates 0, `disabled_optimizers='join_order'`
keeps order, `'statistics_propagation'` drops the derived filter, unknown optimizer error
text); TPC-H-like q6 plan still ScanFile→Filter→Project→Aggregate. Fixtures
`tests/fixtures/p3/f_explain_plans.json` derived from the oracle probes (structure/estimates,
timings removed). Differential correctness: `tests/parity.py` + `parity_v02.py` run with
optimizer on (default) must equal the pre-slice outputs; an optimizer-off run in
`cases_p3_f.py` (`enable_optimizer=false` via Settings in unit tests; SQL toggle after P8)
compares values. Robustness: 12+ table join doesn't reorder (no blowup), cross join stays.
Bench: q6/group_by no regression; join benchmark report optional.

**Depends.** None (planner seam + storage stats file).
**Gates.** G with `blood test planner` + `storage`; extra: optimizer differential parity,
plan fixtures match; bench no regression.

---

### P3-G — EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON

**Scope.** §3.8: binder arm for `Stmt.Explain` producing `Statement.Explain { analyze,
format, inner }`; format validation/error text; `exec/explain.blood` renderers for text,
`physical_plan` JSON array, and the full ANALYZE JSON object (fields as §2.6, unimplemented
fields 0); `ResultSet` schema `(explain_key, explain_value)`, one row. ANALYZE runs the inner
statement through the P3-A profiled path and fills operator/query/system blocks; text
ANALYZE prints Summary/rows/time/Data Read; table scans print `Row Groups Scanned: x / y`;
estimates come from P3-F (`~N rows`, `Estimated Cardinality`). New
`tests/explain_parity.py` + `tests/gen_p3_fixtures.py` generating/refreshing
`tests/fixtures/p3/*.json` from the oracle; compares structure and non-timing values, never
timings. No box-art byte golden; no profiling settings (P3-H).

**Files owned.** `exec/explain.blood`, `exec/explain_tests.blood`, `tests/explain_parity.py`,
`tests/gen_p3_fixtures.py`, `tests/fixtures/p3/g_*.json`.
**Seams.** `planner/plan.blood` (`Statement.Explain`), `planner/bind.blood` (Stmt.Explain
arm + format validation), `exec/exec.blood` (explained execution entry, profile-attached
run).

**Oracle-valid tests.** `explain_parity.py` runs the canonical set (SELECT 1, range scan,
Parquet q6, q6_group_by, LIMIT, join of two tables, filter+aggregate) through DuckDB 2.0.1
and buckdb; asserts columns `[explain_key, explain_value]`, row count 1, key names
`physical_plan`/`analyzed_plan`, JSON operator name set/order, `extra_info` values
normalised (lists vs strings), estimates equal (after F), ANALYZE invariants
(`intermediate_rows`, `total_rows_scanned`, `total_time > 0`, `system` keys present).
Text format: required substrings (`Streaming Limit`, `Row Groups Scanned`, `Summary`,
`Total Time`, operator names). Bad format: oracle error text
(`Invalid Input Error: "bogus" is not a valid FORMAT argument, valid options are: …`).
`cases_p3_g.py` (optional) for `EXPLAIN` statement acceptance only (not value-goldened).

**Depends.** P3-A (timings), P3-F (estimates). (Structure can be developed against P3-A
first; merge after F.)
**Gates.** G; extra: `explain_parity.py` pass; robustness for EXPLAIN with non-query
statements returning clean errors/plan.

---

### P3-H — Profiling settings, PRAGMA forms, and output emission

**Scope.** §3.8/§2.7 settings surface: `enable_profiling` (11-value list, bare pragma →
`query_tree`, invalid format text), legacy `profiling_mode` (standard|detailed|all →
`query_tree`; invalid mode text; bare pragma → `Catalog Error: Pragma Function with name
profiling_mode does not exist!`), `profiling_output`/`profile_output` (file path; empty =
stdout via CLI `profile_take`), `profiling_coverage` SELECT|ALL (invalid enum text),
`profiling_renderer_settings` accepted as MAP/ignored; `custom_profiling_settings` must
remain unrecognised (`Catalog Error: unrecognized configuration parameter
"custom_profiling_settings"`). `PRAGMA enable_profiling='json'` (with `=`) accepted;
without `=` a parser error (`syntax error at or near "json"`). Emit query_tree/text or JSON
via the P3-G renderers after each covered statement, to file or stdout. Register the
profiling setting rows as P8 settings defs if missing (P8 owns the store; this slice only
reads/writes via `Settings.set/get_*`). Output is never mixed into the query result rows.

**Files owned.** `exec/profile_emit.blood`, `exec/profile_emit_tests.blood`.
**Seams.** `planner/bind.blood` (PRAGMA assignment for profiling names + format validation),
`exec/exec.blood` (post-statement hook + `profile_take`), `cli/main.blood` and
`bux_backend/backend.blood` (print the profile text), P8 settings defs if needed.

**Oracle-valid tests.** Blood unit tests on setting validation/error strings (table of §2.7
probes). Golden `cases_p3_h.py` with `expect_error` cases (bare `PRAGMA threads`-style
unknown pragma not needed; `PRAGMA enable_profiling json`, `'bogus'`, `profiling_mode`
bad values, `custom_profiling_settings`). File emission: run via CLI with
`PRAGMA profiling_output='<tmp>'` and `PRAGMA enable_profiling='json'`, parse the file with
the explain harness (same JSON schema assertion), delete file; stdout emission: run
`PRAGMA enable_profiling; SELECT 1` and assert output contains `Total Time` and the result
row; `profiling_coverage='ALL'` covers a DML statement; default off emits nothing. Bench:
no timing change when disabled.

**Depends.** P3-A, P3-G; P8 settings store/`SET`/PRAGMA plumbing (per `p8-settings-cli-design.md`
§3.1–3.2). If P8 is not landed, SQL-level tests are deferred while unit tests exercise
`Settings` directly; flag as a dependency in the slice report.
**Gates.** G; extra: profile JSON file shape, error wording cases.

---

### P3-I — Parallel morsel execution (scan → filter → aggregate, partial merge)

**Scope.** §3.4. Worker pool + bounded morsel queue (morsel = Parquet row group or range
slice); `threads` from Settings (default 8, min 1; `threads=0` error wording), `worker_threads`
alias. Parallel Parquet/table scan → filter/project → partial aggregate (grouped/ungrouped)
with merge; `preserve_insertion_order=true` merges partials in morsel order and preserves
serial output order; `false` allows reordering. Parallel sort = per-morsel local sort +
k-way merge when an Order sits above (optional within the slice; if deferred, Order remains
serial and correct). Add `AggState.combine(mut a, AggState b)` (functions seam) for
count/sum/avg/min/max/built-ins; extension aggregate kinds fall back to serial. Add
`BLOODDUCK_THREADS` env read in the CLI seam as an **interim** knob until P8 `SET` lands
(`shortcut:` comment; remove when `SET threads` works). Parallel join/window are out of
scope. Do not add spill (P3-K); memory budget hooks call P3-J's tracker when present.

**Files owned.** `exec/parallel.blood`, `exec/parallel_tests.blood`.
**Seams.** `exec/exec.blood` (`run_aggregate` parallel path + `execute_with` settings),
`functions/aggregate.blood` (`AggState.combine`), `cli/main.blood` (env thread default,
interim).

**Oracle-valid tests.** Fixtures: a multi-row-group Parquet file
(`tests/fixtures/p3/i_multi_rg.parquet`, generated by `tests/gen_p3_fixtures.py`) so the
test exercises ≥4 morsels without the 2M file. Unit: partial-agg merge equality vs serial
for count/sum/avg/min/max with NULLs and empty groups; morsel-order merge deterministic
with pio=true; worker count 1 equals serial. Golden `cases_p3_i.py`: result equality at
threads 1..8 (via Settings/CLI env), pio=true LIMIT-without-ORDER order equals serial, pio
false documented unordered (not asserted). `tests/slt/limit/test_preserve_insertion_order.test`
is currently the 1 `limit`-shard failure (its `SET preserve_insertion_order=false` line needs
P8 `SET`); with P8 landed it must pass as a P3-I gate, and the P3-I thread matrix covers the
same property without `SET`. Robustness: threads in {1,2,8,64}, single-row-group file, zero rows, repeated runs
(no nondeterministic failures, no trap). Bench targets (2M fixture, reference host,
threads=8 unless noted): q6 query-time **≤ 18 ms** (≤ 25 ms at 4 threads) vs 13.1 ms oracle;
q6_group_by **≤ 22 ms** (≤ 30 ms at 4 threads) vs 15.4 ms; process wall/RSS via bench.py ≤
DuckDB CLI (0.06–0.08 s, 76–81 MB); peak RSS from `/usr/bin/time -v` ≤ 77 MB; cpu_time may
exceed total_time in JSON ANALYZE.

**Depends.** P3-C, P3-D, P3-A (counters); Settings pass-through (P3-A `execute_with` or
P8 `SET`).
**Gates.** G; extra: thread matrix correctness, pio order test, bench targets/RSS.

---

### P3-J — Memory manager, buffer reuse, OOM wording

**Scope.** §3.5. `MemTracker` (budget/used/peak) plumbed through the pipeline/aggregate and
P3-I workers; Settings `memory_limit`/`max_memory` (binary size, default 15.1 GiB),
`operator_memory_limit` optional; new `ErrorKind.OutOfMemory` (label `Out of Memory Error`)
and the oracle OOM text with solution bullets; buffer reuse: per-query chunk/column buffer
pool, reuse across row groups (`Column` buffers no longer allocated fresh per RG), one open
fd per `ParquetSource` scan (removes 19 `openat`/17 `read_group` opens). Also the read-path
decode micro-optimisations from plan §3.2 #6 that the P3-A phase split justifies: direct
PLAIN double decode into destination column buffers and a faster scalar Snappy/RLE path
(incl. per-value overflow checks preserved); Snappy/RLE vs value-conversion split first
measured by extending the P3-A counters, not guessed. Peak memory,
total allocated, and spill/IO counters exposed to `Profile` (`system.peak_buffer_memory`,
`total_memory_allocated`, `io.*`). No temp-file writing (P3-K).

**Files owned.** `exec/memory.blood`, `exec/memory_tests.blood`.
**Seams.** `exec/exec.blood` (budget plumbing/`execute_with`), `types/types.blood`
(`ErrorKind.OutOfMemory` + label), `storage/parquet_reader.blood` (buffer/fd reuse in
`ParquetSource.read_group`, optional), `storage/parquet_page.blood`/`storage/snappy.blood`
(direct PLAIN/Snappy decode micro-optimisations, optional and only if P3-A's phase split
justifies), `exec/aggregate.blood`/`exec/pipeline.blood` call
tracker when present (after D/C).

**Oracle-valid tests.** Unit: tracker arithmetic and budget enforcement; OOM message
substring parity with the probe (`failed to allocate data of size`, `Possible solutions:`,
`Reducing the number of threads`, `Disabling insertion-order preservation`, `Increasing the
memory limit`). Golden/robustness: `memory_limit` too small for a large aggregate returns
`Out of Memory Error: …` cleanly (no trap), `SET memory_limit='abc'` → `Parser Error: Memory
must have a number (e.g. 1GB)` (via Settings; SQL SET once P8 lands). Bench: q6/group_by
query-time no regression, process RSS ≤ pre-slice (15 MB), `blood profile --alloc` bytes
allocated down (current 161.8 MiB q6 / 257.8 MiB group_by baseline).

**Depends.** P3-B, P3-C, P3-D (+Settings).
**Gates.** G; extra: OOM wording/robustness, RSS, alloc profile.

---

### P3-K — Spill and temp files

**Scope.** §3.5. Temp directory resolution/creation/cleanup from `temp_directory` (default
`.tmp`), `duckdb_temp_<pid>_0_owner` owner file while active, `max_temp_directory_size`
check (binary-size parse; exceeded error text `Out of Memory Error: failed to offload data
block of size …`), `temp_file_encryption` accepted-ignored. Spill hash aggregate (partition
by key hash; serialise group keys + built-in AggState partials; re-read and combine) and
external sort (run generation + k-way merge); `memory_limit`/`operator_memory_limit`
triggers; success path leaves `temp_directory` clean and `duckdb_temporary_files()` empty.
Report `system.total_bytes_spilled`, `peak_temp_dir_size`, `io.total_bytes_read/written` to
the analyzer JSON (P3-G block). Join spill, window spill, DISTINCT spill: not in P3 (OOM
when over budget). Spill-disabled for extension aggregate kinds.

**Files owned.** `exec/spill.blood`, `exec/spill_tests.blood`.
**Seams.** `exec/exec.blood` (aggregate/order spill hookup), `exec/aggregate.blood`
(`AggRuntime` serialisation helpers — sequential after P3-D), `exec/explain.blood` (system/io
fill), `exec/memory.blood` (budget trigger).

**Oracle-valid tests.** Fixture-free deterministic unit tests on small inputs with a
forced tiny budget (assert spill events, merged result equal to the non-spilling run, temp
dir empty after). Oracle-shaped probe cases: 5M-key group-by and 20M sort with a low
`memory_limit` spill (`total_bytes_spilled > 0`), results equal the oracle for a reduced
deterministic dataset; `max_temp_directory_size` tiny triggers the offload error; unwritable
`temp_directory` returns a clean IO/InvalidInput error (match oracle class where probed);
temp files exist only during execution (owner file present mid-run, gone/cleaned after).
`cases_p3_k.py` for byte-exact results of spilling queries vs oracle (values only; order
sorted). Bench: no spill with default settings, no regression; JSON ANALYZE `system` fields
populated (non-zero when spilling).

**Depends.** P3-D, P3-J.
**Gates.** G; extra: spill forced tests, temp cleanup, JSON `system.total_bytes_spilled`.

---

### P3-L — Prepared statements + `duckdb_prepared_statements()`

**Scope.** §3.7. Parser support already exists (`Stmt.Prepare/Execute/Deallocate`,
`Expr.Param`, `parse_expr.blood:679–690`). Add `PreparedEntry` + `Catalog.prepared`
(types seam; name, SQL text, param/result type strings). Planner: `Stmt.Prepare` renders the
inner statement (existing `render_stmt`), validates the type-list form as `Not implemented
Error: TypeList for prepared statement has not been implemented.`, stores/replaces the entry
(same name overwrites), returns Done; `Stmt.Execute` looks up, re-parses stored SQL,
substitutes `Expr.Param` (`$n`, `$name`, `?`) with argument ASTs (named args `name := expr`
and positional args; no mixing; excess/missing checks with oracle wording), binds and
returns the inner bound statement; `Stmt.Deallocate` removes the entry (missing name is
silent; `DEALLOCATE ALL` stays the parser error). `bind_expr.blood` Param arm: inside
PREPARE/EXECUTE substitution path bind; direct `SELECT $1` returns the oracle two-line
message; `?` in EXECUTE arguments (`EXECUTE p(?, ?)`) → `Binder Error: Unexpected prepared
parameter. This type of statement can't be prepared!`. `duckdb_prepared_statements()` table
function returns `name, statement, parameter_types, result_types` from `catalog.prepared`
with `[UNKNOWN]`/`[INTEGER]`-style list formatting and NULL for absent lists; statement
text normalisation is best-effort (match simple probes; document differences). Prepared
statements are session-scoped (per Catalog). Each EXECUTE re-binds; no plan cache.

**Files owned.** `exec/prepared.blood`, `exec/prepared_tests.blood`,
`planner/prepared.blood`, `planner/prepared_tests.blood`.
**Seams.** `types/types.blood` (`Catalog.prepared`, `PreparedEntry`), `planner/plan.blood`
(`Statement.Prepare`, `Statement.Deallocate`), `planner/bind.blood` (arms + prepared table
function), `planner/bind_expr.blood` (Param arm at `:3138`), `exec/exec.blood` (Prepare/
Deallocate arms), maybe `types/catalog.blood` helpers if `Catalog` methods live there.

**Oracle-valid tests.** `tests/cases_p3_l.py`: setup `PREPARE p AS SELECT $1::INT + 1`,
query `EXECUTE p(5)` → 6; named args `q(a := 3, b := 'hi')`; `?` positional; NULL arg;
re-prepare replaces; `EXECUTE p(3.7)` → 5 (cast rounds); `string_agg`-free prepared select
with quoted identifier; `duckdb_prepared_statements()` rows for no-param/param/typed cases
(column values compared to oracle; `statement` compared only where normalisation matches).
`expect_error` cases with exact substrings (excess/missing params, unknown statement,
conversion error, TypeList, DEALLOCATE ALL, direct `$1`, `EXECUTE p(?, ?)`). Robustness:
deep/long prepared SQL, many parameters, PREPARE of an invalid statement leaves store
unchanged and errors cleanly; `DEALLOCATE missing` exit 0. No bench impact.

**Depends.** None (P3-L is independent of the runtime lanes).
**Gates.** G with `blood test exec planner`; extra: cases_p3_l + error wording cases.

---

## 5. Gates and measurement

### 5.1 Standard gate set

Per slice (from repo root):

```sh
blood check <pkg> && blood test <pkg>        # G1: package check/tests (e.g. exec 89 tests today)
python3 tests/parity.py                      # G2: 139 cases vs DuckDB 2.0.1
python3 tests/parity_v02.py                  # G3: v0.2 + wave corpus
python3 tests/robustness.py                  # G4: 270 checks; no trap/signal
python3 tests/bench.py --skip-generate       # G6: process wall/RSS
python3 tests/bench.py --skip-generate --inproc  # G6b: query-time (added by P3-A)
python3 tests/sqllogictest.py -k <shard>     # where the slice touches a shard's semantics
```

A slice is accepted only after: G1–G4 green (no new failures vs the recorded pre-slice
baseline), G6 no >10% regression on q6/q6_group_by (or the slice's stated improvement
target met), a fresh reviewer gate, and the slice report records the measured numbers.

### 5.2 Benchmark gate (two tiers)

- **Tier 1 (plan wording):** `tests/bench.py --skip-generate` process wall + peak RSS ≤
  DuckDB 2.0.1 on q6 and q6_group_by. This is now nearly satisfied (`0.060 s` vs CLI
  `0.06–0.08 s`; RSS `15 MB` vs `76–81 MB`) and can pass before the engine is genuinely
  close.
- **Tier 2 (the real gate, per baseline §1 caveat):** query-time on the reference host,
  DuckDB 2.0.1 Python in-process vs buckdb subprocess wall (startup <1 ms), min/median of
  ≥5 warm runs, `threads=8`: q6 ≤ **13.1 ms**, q6_group_by ≤ **15.4 ms** at P3 exit (today
  60 / 70 ms; ~4.5x). Intermediate targets: P3-D −15% group_by; P3-E −25% group_by;
  P3-I q6 ≤18 ms (≤25 ms at 4 threads), group_by ≤22 ms; P3-A baseline records them.
- RSS gate: process peak RSS ≤ DuckDB CLI (76–81 MB) at every slice, and no >10%
  regression on any prior benchmark (per plan §6).
- Bench gates are measured on the 8-logical-CPU reference host only; CI just runs the
  non-timing correctness gates.

---

## 6. Sequencing, lanes, and the first three dispatchable slices

```
lane 1 (runtime):   A ── B ── C ── D ── E
lane 2 (planner):   F ── G ── H   (G also needs A; H also needs P8 settings/SET)
lane 3 (infra):     J ── I ── K   (I needs C,D; J needs B,C,D; K needs D,J)
lane 4? (parallel): F can start on day 1 alongside A/B/L (its own files + two seams)
lane 5 (surface):   L             (start immediately; independent of the runtime lanes)
```

P3-C cannot start before P3-B's `exec/vector.blood` API is frozen (C reads `Chunk`/kernels).
P3-F can start immediately (planner + storage stats files only). P3-L can start immediately.
After A and B land: C (lane 1), F (lane 2) are ready; after A, F: G; after D: E/I; after J/C:
K.

### 6.1 P3-A dispatch brief (ready now)

- **Deliver:** `exec/profile.blood` + `exec/profile_tests.blood`; seam patch to
  `exec/exec.blood` replacing the two `PROFILE` writes with a `Profile` sink threaded through
  private execution (`run_query_planned`/`run_rel_m`/`run_aggregate`/`run_chain_rg`), plus
  additive `pub fn execute_with(catalog, settings, stmt)`; `tests/bench.py --inproc`; the
  `tests/parity_v02.py` auto-loader for `cases_p3_*.py`; one robustness entry.
- **Contract:** `Profile` records per-operator events in plan-tree order; phase counters
  preserve the current `PROFILE aggregate fast/serial` line fields; disabled profile has
  zero cost (checked once); `BLOODDUCK_PROFILE=1` output unchanged in shape.
- **Tests:** hand-built plan profile unit tests (root event, child order, rows == result
  rows, phase sum within 20% of wall, disabled = no events); run q6 and q6_group_by on the
  2M fixture with the env flag and paste the phase lines in the report; `bench.py --inproc`
  shows DuckDB 13.1/15.4 ms reference.
- **Out of scope:** EXPLAIN rendering (G), settings/PRAGMA (H), any kernel/pipeline change.
- **Accept:** G1–G4, G6 no regression; tests count before/after (`blood test exec` 89 today).

### 6.2 P3-B dispatch brief (ready now)

- **Deliver:** `exec/vector.blood` + `exec/vector_tests.blood` exactly matching §3.1:
  `VECTOR_SIZE=2048`, `DictText`, `ChunkCol::{Plain,Dict}`, `Chunk`, kernels
  (`sel_cmp_const/sel_cmp_col/sel_and/sel_or/sel_not/sel_count/gather`, checked arithmetic
  kernels, `project_vec` with per-row fallback); seam patch wiring `filter_cols`,
  `project_cols`, `pred_mask` in `exec/exec.blood` to the kernels for supported shapes.
- **Contract:** mask/selection semantics (NULL = 1) identical; NULL never in selections;
  overflow and unsupported types fall back to `eval` with identical `DbError`; `ChunkCol`
  Dict has accessors only (no producer).
- **Tests:** kernel unit tests against a brute-force `eval` reference (int/double/decimal/
  bool/date/timestamp, NULLs, overflow); full parity/v02/robustness; q6 profile phases
  before/after (`BLOODDUCK_PROFILE=1`); bench no regression.
- **Out of scope:** dict decoding (E), pipeline/LIMIT (C), aggregate keys (D).
- **Accept:** G1–G4, G6; report q6 filter/copy phase improvement.

### 6.3 P3-L dispatch brief (ready now)

- **Deliver:** `exec/prepared.blood`, `planner/prepared.blood`, both test files; seams:
  `types/types.blood` (`Catalog.prepared` + `PreparedEntry`), `planner/plan.blood`
  (`Statement.Prepare`/`Deallocate`), `planner/bind.blood` (Prepare/Execute/Deallocate arms
  + `duckdb_prepared_statements()` table function), `planner/bind_expr.blood` `Param` arm,
  `exec/exec.blood` Prepare/Deallocate arms.
- **Contract:** re-bind on every EXECUTE from stored SQL; result types inferred at PREPARE
  when possible; parameter types `UNKNOWN`; exact error substrings from §2.5; TypeList
  form `Not implemented Error: TypeList for prepared statement has not been implemented.`;
  DEALLOCATE missing silent; `DEALLOCATE ALL` remains the parser error; direct `$1`
  two-line diagnostic; `EXECUTE p(?, ?)` unexpected-parameter error.
- **Tests:** `tests/cases_p3_l.py` (values + `expect_error` cases as listed in §4 P3-L);
  planner/exec unit tests for store replace/delete and substitution; robustness entries.
- **Out of scope:** plan caching, prepared-store persistence across sessions, type-list
  support, EXPLAIN of prepared statements.
- **Accept:** G1–G4; `cases_p3_l.py` green against DuckDB 2.0.1.

---

## 7. Risks

1. **Blood concurrency/ownership (P3-I) is the largest unknown.** Worker tasks, shared
   queues and owned morsel buffers in a language with second-class closures/no GC. Mitigation:
   start P3-I with a tiny 2-worker feasibility spike on the multi-RG fixture before the full
   scheduler; keep a serial fallback (threads=1) bit-identical; no captured mutable lambdas.
2. **`exec/exec.blood` (5,889 lines) is the contention point.** Every runtime slice has a
   seam there. Mitigation: per-slice new files, fixed seam list (§3.9), integrator applies
   seams in merge order, reviewer gate per slice.
3. **Benchmark thrash.** Tier-1 wall gate can pass while query-time gap stays 4.5x. Mitigation:
   land `bench.py --inproc` in P3-A; every perf slice reports Tier-2 numbers; don't spend
   budget on 0/17-prunable stats.
4. **Dictionary `DictText` (P3-E) correctness.** Dictionary page + data-page code decoding,
   plain fallback, multi-page chunks, nulls and UTF-8; must not change any existing text
   semantics. Mitigation: new storage file, full parity/v02/robustness + storage tests,
   fallback to the materialising reader for nested/unsupported chunks.
5. **Optimizer correctness (P3-F).** Join reorder/statistics propagation must be
   result-preserving (NULL semantics, duplicated keys). Mitigation: differential run of the
   full parity/v02 corpus with optimizer on/off, no pass without a test, unknown-name error
   parity, threshold to avoid combinatorial reorder.
6. **`AggState.combine` (P3-I) vs P4 W6 aggregate-state API.** Both touch
   `functions/aggregate.blood`; P3 adds only built-in combine; coordinate with the W6 lane
   and keep extension aggregate kinds serial/fallback.
7. **Settings dependency on P8.** `SET`/`current_setting`/PRAGMA assignment are P8-owned and
   not yet wired (current binary: `SET threads=4` → `Not implemented Error: this statement
   is not implemented yet`). Mitigation: P3-A's additive `execute_with` reads `Settings`
   directly (unit tests and `BLOODDUCK_THREADS` interim env); SQL-level gates run once P8
   lands.
8. **Memory-limit semantics are approximate.** DuckDB's buffer manager accounting is not
   reproduced; thresholds differ. Mitigation: tests assert clean spill/OOM behaviour and
   error wording on sized inputs, not exact "17.1 MiB/19.0 MiB" numbers.
9. **Spill serialisation coverage.** Only built-in aggregate kinds and sort spill; extension
   aggregates, joins, windows and DISTINCT fall back to OOM under pressure. Documented in
   P3-K scope; no silent partial results.
10. **Oracle text-plan drift.** Box-drawing text is not byte-stable across versions/terminals;
    tests compare JSON structure and required text fields only. `EXPLAIN` must not go through
    the `--csv` value parity harness.
11. **Reference-host timing gates are machine-specific.** Benchmark gates are only meaningful
    on the 8-CPU reference host with warm cache; CI runs correctness only.
12. **Profiling output side effects.** Enabling profiling must not change result rows or
    stdout ordering; `profiling_output` file writes must be cleaned up by tests (`{TMP}`).

---

## 8. Declared non-goals (P3)

- **True DuckDB 2.0 SIMD/hardware kernels and hyper-log.** No intrinsics, no vectorised
  Snappy single-instruction paths, no compressed materialisation, no SIMD string hashing.
  "Vectorized" here means 2048-row typed column chunks + selection vectors in portable Blood;
  scalar decoders stay (optional micro-optimisation only if measured).
- **Full 47-optimizer suite.** P3 implements only the P3-F pass list; the rest of
  `duckdb_optimizers()` are accepted names for `disabled_optimizers` validation and are
  no-ops. No `duckdb_statistics()`/sampling/HLL stats; no column lifetime, compressed
  materialisation, late materialisation, common-subplan, join elimination, window rewrites.
- **Parallel join build/probe, parallel window, parallel set-op/DISTINCT.** P3-I covers
  scan/filter/project/aggregate (+ optional parallel per-morsel sort merge).
- **Spill for joins, windows, DISTINCT, set ops, recursive CTEs.** P3-K covers hash
  aggregate and external sort only; over-budget in other operators returns the OOM error.
- **Streaming for CSV, JSON, `.duckdb` tables, Arrow.** P3-C streams Parquet, in-memory
  tables and `range`/`generate_series` only; CSV/.duckdb/JSON remain materialising.
- **Persistence, WAL/MVCC, ART indexes, buffer manager with disk blocks, transactions.**
  P5 owns these; P3's memory manager is an in-query budget and temp-file pool only.
- **`max_execution_time`, query cancellation/progress bar, async I/O threads.** Not in P3.
- **Prepared type lists (`PREPARE p(INT) AS …`)**, `EXECUTE ALL`, parameterised `EXECUTE`
  (`EXECUTE p(?, ?)`) — match the oracle's `Not implemented` / parser / binder errors
  instead.
- **`custom_profiling_settings`** (does not exist in 2.0.1), HTML/graphviz/yaml/mermaid/
  compact profile renderers, `profiling_renderer_settings` semantics beyond accept-and-store.
- **PRAGMA query form for settings** (`PRAGMA threads`) — oracle 2.0.1 errors; P8 owns the
  generic SET/SHOW/current_setting surface.
- **Parquet row-group statistics pruning as a benchmark lever** (0/17 on the fixture);
  stats are used for estimation/propagation and optional row-group pruning, but no page
  indexes/bloom filters.
- **`.duckdb` v2 storage, ATTACH, `USE`** (P5); **P1 type work** (DECIMAL128, TZ/NS,
  VARIANT/GEOMETRY); **full P4 function waves**.

---

## 9. Open / unverified items

1. Blood worker-pool feasibility (P3-I spike): which task/queue primitives are available in
   `std` for owned work-stealing or a bounded queue; not validated here.
2. Exact `operator_memory_limit` semantics (default NULL, docs say per-connection sort/hash
   budget); not probed.
3. Exact vector size for non-Parquet sources (`range`/CSV): Parquet LIMIT probe shows 2,048;
   the other sources assumed to match DuckDB's standard 2048.
4. Whether DuckDB decodes lazily per 2048-row vector inside a row group (the LIMIT probe
   emitted one vector but read 8 MB, suggesting read-ahead/prefetch); a per-chunk decoder in
   `storage` may be needed to fully exploit chunk streaming.
5. `profiling_output` empty destination ordering relative to result output (observed print to
   stdout in CLI/Python; exact ordering not pinned).
6. `profiling_renderer_settings` keys/values semantics; not probed beyond the default `{}`.
7. `duckdb_prepared_statements().statement` normalisation rules (CAST insertion, function
   name `count_star`, quoting) — only four probes recorded; text is best-effort.
8. Which statements `EXPLAIN` accepts beyond queries/INSERT/DELETE/UPDATE (e.g. EXPLAIN
   CREATE TABLE, EXPLAIN ANALYZE on DML side effects); not probed.
9. `PRAGMA enable_profiling` + `SET profiling_mode='all'` interaction and whether `all` is
   meant to imply query_tree_optimizer in some builds; observed all → query_tree.
10. Exact ordering of OOM solution bullets/link text is stable in 2.0.1 but may vary by
    platform; tests should match the key substrings, not the URL.
11. Prepared statement behaviour after DDL changes a referenced table (stale plan vs
    re-bind): not probed; this design re-binds at EXECUTE, which should match.
12. Whether `EXPLAIN (ANALYZE, FORMAT JSON)` is accepted by the oracle CLI under `-csv` in
    the same value form as Python (CLI renders explain_value specially; harnesses use
    Python oracle).

---

## 10. Evidence index (probe commands)

```sh
D=/home/garrett/.hermes/cache/scratch/duckdb-cli/duckdb
PY=/home/garrett/.venvs/duckdb-2.0/bin/python
P=/home/garrett/workspace/buckdb/tests/bench-data/lineitem.parquet

# versions
$D --version; $PY -c "import duckdb; print(duckdb.__version__)"
./bloodduck-bin --version; blood --version

# threads / settings / errors
$D -no-agent -csv -c "SELECT current_setting('threads'), current_setting('worker_threads'),
  current_setting('preserve_insertion_order'), current_setting('temp_directory'),
  current_setting('max_temp_directory_size')"
$D -no-agent -csv -c "SET threads=0;"            # Syntax Error: Must have at least 1 thread!
$D -no-agent -csv -c "PRAGMA threads;"             # Catalog Error: Pragma Function ... does not exist!

# insertion order (3 runs each, threads=8)
$D -no-agent -csv -c "SET threads=8; SET preserve_insertion_order=true;
  SELECT l_orderkey FROM read_parquet('$P') LIMIT 5;"
$D -no-agent -csv -c "SET threads=8; SET preserve_insertion_order=false;
  SELECT l_orderkey FROM read_parquet('$P') LIMIT 5;"

# optimizer / statistics (Python)
$PY - <<'PY'
import duckdb, json
c=duckdb.connect()
c.execute("CREATE TABLE big AS SELECT i AS id, i%100 AS k FROM range(500000) t(i)")
c.execute("CREATE TABLE small AS SELECT i AS id, i%100 AS k FROM range(50) t(i)")
print(c.execute("EXPLAIN SELECT count(*) FROM small JOIN big ON big.k=small.k").fetchall()[0][-1])
print(c.execute("SELECT count(*) FROM duckdb_optimizers()").fetchone())
c.execute("SET disabled_optimizers='statistics_propagation'")
print(json.loads(c.execute("EXPLAIN (FORMAT JSON) SELECT count(*) FROM small JOIN big ON big.k=small.k").fetchall()[0][-1]))
PY

# spill / memory (Python)
$PY - <<'PY'
import duckdb, json
c=duckdb.connect(); c.execute("SET memory_limit='64MB'"); c.execute("SET threads=2")
c.execute("SET preserve_insertion_order=false"); c.execute("SET temp_directory='/tmp/p3tmp'")
r=c.execute("EXPLAIN (ANALYZE, FORMAT JSON) SELECT i%5000000 k,count(*) FROM range(30000000) t(i) GROUP BY 1 ORDER BY 1").fetchall()[0][-1]
j=json.loads(r); print(j["system"], j["io"])
PY

# EXPLAIN result shape (Python)
$PY - <<'PY'
import duckdb
c=duckdb.connect()
for q in ["EXPLAIN SELECT 1","EXPLAIN ANALYZE SELECT 1","EXPLAIN (FORMAT JSON) SELECT 1","EXPLAIN (ANALYZE, FORMAT JSON) SELECT 1"]:
    cur=c.execute(q); print(q, [d[0] for d in cur.description], len(cur.fetchall()))
PY

# profiling pragmas
$D -no-agent -csv -c "PRAGMA enable_profiling='json'; PRAGMA profiling_output='/tmp/p3.json'; SELECT 1;"
$D -no-agent -csv -c "PRAGMA enable_profiling json;"   # Parser Error: syntax error at or near "json"
$D -no-agent -csv -c "SET profiling_mode='detailed'; SELECT current_setting('enable_profiling');"
$D -no-agent -csv -c "PRAGMA custom_profiling_settings='{\"cpu_time\": \"true\"}';"  # Catalog Error: unrecognized configuration parameter

# prepared statements
$D -no-agent -csv -c "PREPARE p AS SELECT \$1::INT + 1; EXECUTE p(5); SELECT * FROM duckdb_prepared_statements();"
$D -no-agent -csv -c "PREPARE p AS SELECT 1; EXECUTE p(1);"   # excess-parameter error
$D -no-agent -csv -c "SELECT \$1;"                            # direct-parameter error
$D -no-agent -csv -c "PREPARE p AS SELECT \$1::INT; EXECUTE p('abc');"

# engine probes (current binary)
cd /home/garrett/workspace/buckdb
BLOODDUCK_PROFILE=1 ./bloodduck-bin --csv -c "SELECT sum(l_extendedprice * l_discount) AS revenue FROM read_parquet('$P') WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24;"
tail -2 /tmp/bloodduck-profile.log
python3 tests/bench.py --skip-generate
blood check exec; blood test exec; python3 tests/parity.py -k limit
```

Probe artifacts written during this lane (scratch, disposable):
`/home/garrett/.hermes/cache/scratch/p3-probes/*.py` and `tmpdir*/` (not repo files).

Tests/goldens conventions used by this plan: Blood unit tests in `*_tests.blood`
(`blood test <pkg>`); golden SQL in `tests/cases_p3_<letter>.py` consumed by
`tests/parity_v02.py` (loader seam added once); structural EXPLAIN/profile checks in
`tests/explain_parity.py` + `tests/fixtures/p3/*.json` generated from DuckDB 2.0.1; new
malformed-input checks appended to `tests/robustness.py` by the integrator; benchmarks via
`tests/bench.py --skip-generate` (and `--inproc` after P3-A).
