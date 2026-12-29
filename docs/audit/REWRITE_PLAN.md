# BuckDB Query Engine — Master Rewrite Plan

Synthesized from all 22 per-query architectural audits (`docs/audit/q01.md`–`docs/audit/q22.md`) comparing BuckDB (`audit-final2`) against DuckDB 2.0.1 (`duckdb-src`).

## Executive Summary

At SF1, BuckDB's cold-CLI geometric mean (`1.02×` vs DuckDB) is flatter than its true engine gap because BuckDB's CLI starts ~20–30 ms faster than DuckDB's. At SF3 (`1.48×` geomean, up to `3.02×` on Q10 and `2.56×` on Q20) and in warm in-process runs, the gap widens sharply because BuckDB currently relies on **full-table materialization** plus a growing web of brittle, non-composing special-case fast paths (`try_parallel_join_aggregate`, `ordered_decimal_sum`, `prf_group_probe`, `dict_agg_par`, `prep_in_join`), whereas DuckDB runs a small set of **general, composable subsystems**.

Rather than layering more special cases, peak performance at scale (SF1 → SF100+) requires **8 clean subsystem rewrites** that *delete* most of the existing duct tape while fixing the root causes across all 22 queries.

---

## Cross-Query Root Cause Matrix

| Subsystem Rewrite | Queries Directly Impacted | Duct Tape / Legacy Code Retired |
|---|---|---|
| **1. Vectorized Push-Based Pipeline Engine** | **All 22** (biggest on Q01, Q03, Q05, Q07, Q09, Q10, Q11, Q13, Q19, Q21) | `run_rel_m` full materialization, `try_parallel_join_aggregate`, `dict_agg_par`, ad-hoc `par_map` concat |
| **2. Radix-Partitioned Parallel Hash Aggregate & Row Layout** | **Q01, Q10, Q11, Q13, Q16, Q18** (fixes 10.9× SF3 general-agg cliff) | `ordered_decimal_sum`, `merge_partials` string-key map, `groups.len() > 2` serial bailout, per-group `Set<str>` |
| **3. Unified Parallel Hash Join (`RightSemi`/`RightAnti`, Build/Probe Flip, Multi-Key, Inline Residuals)** | **Q04, Q05, Q07, Q09, Q10, Q13, Q21, Q22** | Serial `join_build_table`, `lkeys.len() == 1` typed-join gate, `cand`/`lb32`/`rb32` serial residual loop |
| **4. DPccp Bushy Join Orderer + CD-C Semi/Anti Reordering + Build/Probe Optimizer** | **Q02, Q05, Q07, Q08, Q09, Q10, Q13, Q21** | 2-seed left-deep greedy orderer, `derived_or` bypass, transitive-closure heuristics, `build_cost` discount hack |
| **5. First-Class Subquery Unnesting & Materialized CTEs** | **Q02, Q11, Q15, Q16, Q17, Q18, Q20, Q22** | `prep_rel` / `prep_filter` / `prep_in_join` (`Node.Values` AST round-trip!), `dec_try_scalar`, `prf_group_probe` |
| **6. Planner-Driven Dynamic Filter Pushdown (`TableFilterSet`)** | **Q02, Q04, Q07, Q08, Q12, Q14, Q16, Q18, Q19, Q20, Q21, Q22** | Runtime `prf_choose` / `prf_push_filter` AST mutation, `prf_expr_pure` whitelist, raw-row-count direction bug |
| **7. Streaming Parquet Scan with Dictionary/Adaptive Filtering & Page Skipping** | **Q01, Q03, Q04, Q06, Q08, Q10, Q12, Q14, Q16, Q19, Q20, Q21** | Whole-RG `read_group_fd` eager decode, unconditional Snappy page decompression, `filter_scan_rg` vs `run_morsel` split |
| **8. Logical Optimizer Passes + Parallel-Safe Observability** | **Q01, Q02, Q06, Q08, Q09, Q10, Q12, Q14, Q16, Q17, Q19, Q20, Q22** | 33–60 column restore `Project`s, unfolded `CAST(1+10)`, `__between` blind spots, serial `EXPLAIN ANALYZE`, fake `Data Read` / `PRF` labels |

---

## Detailed Rewrite Roadmap (Dependency-Ordered)

### Phase 1 — Planner & IR Foundations (Unblocks Every Downstream Operator)

#### Rewrite 1A: First-Class Subquery Unnesting & Materialized CTEs
- **Evidence**: Q15 spends 100% of its SF3 gap scanning `lineitem` twice due to unconditional CTE inlining (`planner/bind.blood:5385, 12908`). Q20 spends **40–47% of runtime (~150 ms at SF3)** materializing `IN` subqueries into `Node.Values { rows: Vec<Vec<Expr::Literal>> }` ASTs (`exec/exec.blood:10688-10775`). Q16, Q18, Q22 lose join reordering and PRF because `dec_try_in` (`planner/bind.blood:6887`) skips uncorrelated `IN` subqueries and `prep_expr` evaluates scalar subqueries out-of-band. Q17/Q20/Q02 rely on the brittle `prf_group_probe` hack (`exec/exec.blood:10336-10375`).
- **DuckDB Reference**:
  - `src/planner/binder/query_node/bind_cte_node.cpp` + `src/optimizer/cte_inlining.cpp` (`LogicalMaterializedCTE` / `LogicalCTERef`, hybrid fanout)
  - `src/planner/subquery/flatten_dependent_join.cpp` + `src/optimizer/deliminator.cpp` (Neumann–Kemper `DelimJoin` + selectivity-aware `Deliminator`)
  - `src/planner/binder/expression/bind_subquery_expression.cpp` + `src/optimizer/pushdown/pushdown_mark_join.cpp` (all `IN`/`EXISTS`/scalar subqueries lowered to `Semi`/`Anti`/`Mark`/`Cross` joins in the planner)
- **BuckDB Rewrite**:
  - Add `Node.MaterializedCte`, `Node.CteRef`, `JoinKind.Mark`, `JoinKind.RightSemi`, `JoinKind.RightAnti` to `planner/plan.blood`.
  - Lower *all* uncorrelated `IN`, `EXISTS`, and scalar subqueries to relational joins in `planner/bind.blood` (retiring `prep_rel`, `prep_filter`, `prep_in_join`, and `prep_expr` subquery hoisting).
  - Replace `dec_try_scalar` with general `DelimJoin` + CTE-backed decorrelation + `OuterJoinSimplification` (`LEFT` → `INNER` when a non-null-tolerant filter sits above it), retiring `prf_group_probe`.
  - Add cost-based `cte_inlining` (keep multi-ref aggregates/joins materialized; inline trivial projections).

#### Rewrite 1B: Logical Optimizer Passes (Cleanup & Algebraic Rewrites)
- **Evidence**: Q01 evaluates `l_extendedprice * (1 - l_discount)` twice and runs 8 aggregates instead of 6. Q03/Q07/Q08/Q10 carry 33–60 column restore `Project`s that block operator fusion and inflate memory estimates. Q06/Q08 leave `__between` unlowered, breaking zone-map pruning (`exec/prune.blood`). Q19 leaves `CAST(1 + 10 AS DECIMAL)` unfolded. Q16 has no `COUNT(DISTINCT)` rewrite. Q22's `func_push_safe` (`planner/optimizer.blood:2009`) only whitelists `"__between"`, blocking `substring(...) IN (...)` pushdown below `ANTI` join.
- **DuckDB Reference**:
  - `src/optimizer/remove_unused_columns.cpp` (global column pruning + eliminating post-join reorder `Project`s)
  - `src/optimizer/cse_optimizer.cpp` + `src/optimizer/common_aggregate_optimizer.cpp` (`AVG` → `SUM`/`COUNT` + dedup)
  - `src/optimizer/multi_stage_aggregate_rewriter.cpp` (two-stage `COUNT(DISTINCT)` rewrite for Q16)
  - `src/optimizer/filter_combiner.cpp` (`AddTransitiveFilters` for Q12, range folding, `__between` lowering)
  - `src/optimizer/rule/like_optimizations.cpp` (`LIKE '%x%'` → `contains`, `LIKE 'x%'` → `prefix`/range for Q09, Q14, Q20)
  - `src/optimizer/expression_rewriter.cpp` (full compile-time constant folding + safe pure-function purity table replacing `func_push_safe` whitelist)
- **BuckDB Rewrite**:
  - Replace `func_push_safe` whitelist with a general `is_pure_non_throwing` property on function metadata.
  - Add `remove_unused_columns`, `cse`, `common_aggregate`, `multi_stage_distinct`, `like_rewrite`, `outer_join_simplification`, and `filter_combiner` passes in `planner/optimizer.blood`.

#### Rewrite 1C: DPccp Bushy Join Orderer + CD-C Semi/Anti Reordering + Build/Probe Optimizer
- **Evidence**: Left-deep-only greedy ordering (`planner/optimizer.blood:2646-2941`) causes Q09 to build an unpruned 2.4M-row `partsupp` HT instead of DuckDB's bushy 130K-row `(partsupp ⋈ part) ⋈ (supplier ⋈ nation)` (18.75× smaller); Q07 scans 12.5× more `customer` rows; Q08 scans 16.5× more `lineitem` rows; Q05 builds 2.78× more HT rows; Q21 cannot reorder `ANTI (l3)` before `SEMI (l2)` (24× more `l2` rows at SF3); Q04/Q13/Q21/Q22 cannot flip `LEFT`/`SEMI`/`ANTI` to `RIGHT`/`RIGHT_SEMI`/`RIGHT_ANTI`.
- **DuckDB Reference**:
  - `src/optimizer/join_order/plan_enumerator.cpp` (DPccp bushy join enumeration)
  - `src/optimizer/join_order/join_order_operator.cpp` (CD-C conflict rules for non-inner joins: `Semi`, `Anti`, `Left`)
  - `src/optimizer/build_probe_side_optimizer.cpp` (flips `Inner`, `Left`→`Right`, `Semi`→`RightSemi`, `Anti`→`RightAnti` so the smaller side always builds)
  - `src/optimizer/join_order/cardinality_estimator.cpp` (NDV/HLL + join-graph cardinality without ad-hoc `build_cost` discounts)
- **BuckDB Rewrite**:
  - Replace `greedy_connected_order` + `process_join_tree` with a clean DPccp enumerator supporting bushy trees and CD-C conflict rules for `Semi`/`Anti`/`Left`.
  - Add a dedicated `build_probe_side_optimizer` pass after join ordering so the executor never has to guess build orientation.

---

### Phase 2 — Execution Engine Core Rewrite (Pipelines, Hash Tables, Joins)

#### Rewrite 2A: Vectorized 2,048-Row Push-Based Pipeline Engine (`DataChunk` + Morsels)
- **Evidence**: Every single query audit flagged full-table materialization (`run_rel_m` returning full `Vec<Column>` per operator) and whole-RG (~122K-row) buffers. In Q01, `dec_eval_i64` allocates ~20.9 MB/RG (>3 GB at SF3), thrashing L2/L3 cache. In Q09/Q10/Q13, multi-join chains materialize 344K–4.6M-row wide intermediates multiple times (blowing up RSS to 518–801 MiB at SF3). Parallelism is currently bolted onto individual operators via incompatible fast paths (`try_parallel_aggregate`, `try_parallel_join_aggregate`, `dict_agg_par`) that break whenever a `Project`, `Semi`, or `Filter` intervenes, and `prof.memory.is_limited()` (under `< 1 GiB`) acts as a global parallelism kill-switch.
- **DuckDB Reference**:
  - `src/parallel/pipeline.cpp`, `src/parallel/pipeline_executor.cpp`, `src/parallel/meta_pipeline.cpp`
  - `src/common/types/data_chunk.cpp` (`STANDARD_VECTOR_SIZE = 2048`, flat/constant/dictionary vectors + `SelectionVector`)
  - `src/execution/expression_executor.cpp` (cache-resident vector evaluation reusing pre-allocated intermediate vectors)
- **BuckDB Rewrite**:
  - Replace pull-based `run_rel_m` with a **Pipeline / Sink / Source / Operator** push architecture operating on 2,048-row `DataChunk`s with `SelectionVector`s.
  - All operators (`Filter`, `Project`, `HashJoinProbe`, `HashAggregateSink`, `TopNSink`, `OrderSink`) compose uniformly in pipelines with work-stealing morsel scheduling across all cores—retiring `try_parallel_join_aggregate`, `dict_agg_par`, and per-operator `par_map` concatenation.
  - Replace `is_limited()` parallelism bailouts with per-operator memory reservation and partition-level spilling.

#### Rewrite 2B: Unified Radix-Partitioned Parallel Hash Aggregate & Contiguous Row Layout
- **Evidence**: Q10's 7-key `GROUP BY` is **100% single-threaded** (`if groups.len() > 2 { return .None }` at `exec/parallel.blood:1850`, taking ~242 ms on 1 core at SF3 vs DuckDB's ~10 ms wall). Q18's general hash aggregate is **10.9× slower** than DuckDB at SF3 (1,862 ms vs 170 ms) whenever `ordered_decimal_sum` is bypassed, and `agg_finalize_spill` (`exec/spill.blood:834-874`) reloads all spilled partitions into RAM at once. Q11 falls off `DenseKeyMap` at SF3 (`span > 382K`). Q16 allocates 27K per-group `Set<str>` hash tables. Q01's `dict_keys` rewrite disqualifies `ds.dense`.
- **DuckDB Reference**:
  - `src/execution/operator/aggregate/physical_hash_aggregate.cpp`
  - `src/execution/radix_partitioned_hashtable.cpp`
  - `src/execution/aggregate_hashtable.cpp` + `src/common/types/row/tuple_data_collection.cpp`
  - `src/execution/perfect_aggregate_hashtable.cpp`
- **BuckDB Rewrite**:
  - Implement one unified `GroupedAggregateHashTable` backed by a contiguous `RowLayout` (keys + fixed-size aggregate states packed in cache-line-aligned rows, no `Vec<Vec<Value>>` or `Set<str>`).
  - Add adaptive **radix partitioning** in `Sink` → O(1) `Combine` → parallel partition-at-a-time `Finalize`/spill (eliminating serial `merge_partials`, `groups.len() > 2` bailout, and `ordered_decimal_sum` special-casing).
  - Add a general `PerfectAggregateHashTable` for small bounded key domains (including dictionary-coded keys like Q01's 4 groups).

#### Rewrite 2C: Unified Parallel Hash Join (All Kinds, Multi-Key, Inline Residuals)
- **Evidence**: `join_build_table` (`exec/parallel.blood:2241`) and `build_int_hash` (`exec/exec.blood:4521`) are **100% single-threaded**. `try_typed_join` (`exec/parallel.blood:2725`) rejects multi-key joins (Q05, Q09, Q20) and joins with residuals (Q21), forcing serial execution. Missing `RightSemi`/`RightAnti` forces Q04/Q21/Q22 to build hash tables on the 2.5×–24× larger probe side.
- **DuckDB Reference**:
  - `src/execution/operator/join/physical_hash_join.cpp`
  - `src/execution/join_hashtable.cpp` (parallel partitioned build, packed row layout for arbitrary N keys, vectorized probe with inline residual evaluation, `Right`/`RightSemi`/`RightAnti` unmatched-build scan)
- **BuckDB Rewrite**:
  - Implement a single `JoinHashTable` over `RowLayout` supporting arbitrary N keys, parallel partitioned build, vectorized probe with inline residual evaluation, and `Inner`/`Left`/`Right`/`Full`/`Semi`/`Anti`/`RightSemi`/`RightAnti`/`Mark`—retiring `try_typed_join`, `build_int_hash`, and the serial `run_hash_join` fallback.

---

### Phase 3 — Storage, Dynamic Filters & Observability

#### Rewrite 3A: Planner-Driven Dynamic Filter Pushdown (`TableFilterSet` + Zone-Map Pruning)
- **Evidence**: Runtime PRF (`exec/exec.blood:9930-10540`) is single-hop (stops at `.Join`, missing Q07/Q08/Q21), single-key (misses Q02/Q08/Q20), compares *raw unfiltered* file row counts (breaking Q12 at SF3), silently bails on `.InList` and unfolded `.Cast` (breaking Q16/Q19 — 58× more rows scanned on Q19!), pushes tautological Bloom filters at SF3 (causing a double-read bug on Q14!), and is completely ignored by Parquet row-group pruning (`exec/prune.blood`, costing Q18 15–37 extra RGs).
- **DuckDB Reference**:
  - `src/optimizer/join_filter_pushdown_optimizer.cpp` (transitive multi-filter pushdown through joins at plan time)
  - `src/execution/operator/join/join_filter_pushdown.cpp` (build-side `MinMax` + `PrefixRangeFilter` + `OptionalFilter` with runtime selectivity self-disabling)
  - `src/planner/filter/prefix_range_filter.cpp` (O(1) range pruning against Parquet row-group min/max stats)
- **BuckDB Rewrite**:
  - Replace runtime AST mutation (`prf_choose`/`prf_push_filter`) with planner-wired `DynamicFilterPushdown` handles connecting join build sinks to descendant scans (multiple filters per scan, transitive through joins).
  - Support `MinMax` + `PrefixRangeFilter` in `exec/prune.blood` for Parquet row-group skipping, plus adaptive self-disabling when filter selectivity is poor (fixing Q14's SF3 double-read bug).

#### Rewrite 3B: Streaming Parquet Reader with Dictionary/Adaptive Filtering & Page Skipping
- **Evidence**: Q01, Q06, Q12, Q14, Q16, Q19, Q20 all decode full ~122K-row groups of every filter column (including `VARCHAR` strings) before filtering; `storage/parquet_reader.blood:644-662` and `storage/parquet_page.blood:836-937` Snappy-decompress every data page even when 0 rows survive a mask; `run_morsel` (`exec/parallel.blood:569`) lacks staged column-at-a-time filtering (costing Q20 ~118 ms at SF3); bare `ScanFile` is single-threaded (Q12, Q22); `customer.parquet` with 2–4 RGs caps Q10 parallelism.
- **DuckDB Reference**:
  - `extension/parquet/parquet_reader.cpp` (2,048-row streaming scan, `ParquetColumnSchema`, sub-row-group / page-level parallelism)
  - `extension/parquet/decoder/dictionary_decoder.cpp` (`DictionaryDecoder::Filter` evaluates `TableFilter` directly on the dictionary once per page, emitting a bitmask without decoding strings!)
  - `extension/parquet/column_reader.cpp` (`Filter` / `Select` / `Skip` + `OffsetIndex`/`ColumnIndex` page skipping)
  - `src/execution/adaptive_filter.cpp` (reorders conjuncts dynamically by measured selectivity/cost)
- **BuckDB Rewrite**:
  - Unify `filter_scan_rg`, `run_morsel`, and bare `ScanFile` into a single 2,048-row streaming `ParquetScanSource` with:
    1. Page-level `DictionaryDecoder::Filter` (evaluate `=`, `IN`, `<`, `>`, `LIKE` on dictionary entries once per page).
    2. `AdaptiveFilter` staged column-by-column filtering with `SelectionVector`s.
    3. True page skipping when 0 rows survive in a page (avoiding Snappy decompression on dead pages).
    4. Parallel scanning for *all* Parquet scans (including bare scans and sub-RG / multi-RG morsel splitting).

#### Rewrite 3C: Parallel-Safe `EXPLAIN ANALYZE` & Accurate Telemetry
- **Evidence**: Across nearly all 22 audits, `EXPLAIN ANALYZE` distorted reality: `exec/explain.blood:1098` forces `parallel_opts_serial()`, `exec/exec.blood:3256` disables parallel Parquet scans under profiling, `exec/exec.blood:5602` double-executes `role == 2` build sides, `exec/explain.blood:552` reports raw `Fs.stat().len` as `Data Read`, and `exec/explain.blood:721-732` prints phantom `PRF` labels even when PRF never fired (Q12, Q14, Q16, Q19, Q22).
- **BuckDB Rewrite**:
  - Attach lightweight per-pipeline atomic counters (`rows`, `cpu_ns`, `bytes_read`, `rgs_pruned`, `active_dynamic_filters`) so `EXPLAIN ANALYZE` measures the *actual* parallel execution path with <2% overhead and truthful I/O and filter telemetry.

---

## Suggested Implementation Order

1. **Observability + Quick Correctness Fixes** (Rewrite 3C + Q14 Bloom tautology + `func_push_safe` purity): gives truthful profiling immediately so every subsequent rewrite is guided by real parallel numbers.
2. **Logical Optimizer & Unnesting** (Rewrites 1A + 1B): eliminates duplicate scans (Q15, Q11), `Node.Values` AST round-trips (Q20, Q18), `COUNT(DISTINCT)` bottleneck (Q16), and 33–60 column `Project` bloat.
3. **DPccp + Build/Probe Optimizer** (Rewrite 1C): unlocks bushy trees (Q02, Q05, Q07, Q08, Q09), `RIGHT`/`RIGHT_SEMI`/`RIGHT_ANTI` flips (Q04, Q13, Q21, Q22), and `ANTI`-before-`SEMI` ordering (Q21).
4. **Vectorized Push Pipeline + Unified Join & Radix Aggregate** (Rewrites 2A + 2B + 2C): eliminates full-table materialization, single-threaded builds/aggregates (Q01, Q09, Q10, Q13, Q18, Q21), and memory-limit parallelism bailouts.
5. **Streaming Parquet + Planner Dynamic Filters** (Rewrites 3A + 3B): unlocks dictionary filtering, page skipping, adaptive filter ordering, and multi-filter transitive pushdown across all 22 queries.

---

## Per-Query Audit Index

| Query | SF1 (Buck / Duck) | SF3 (Buck / Duck) | Top Bottleneck | Report |
|---|---:|---:|---|---|
| Q01 | 128 / 85 ms (1.51×) | 310 / 124 ms (2.51×) | 20.9 MB/RG `dec_eval_i64` churn, no CSE/AVG dedup, no `ds.dense` on dict | [q01.md](q01.md) |
| Q02 | 34 / 49 ms (0.69×) | 51 / 70 ms (0.73×) | Left-deep join (4.85× outer `partsupp`), brittle `prf_group_probe` | [q02.md](q02.md) |
| Q03 | 58 / 68 ms (0.85×) | 139 / 136 ms (1.02×) | Full materialization, no page-skipping on masked decode, 3-key serial agg | [q03.md](q03.md) |
| Q04 | 42 / 57 ms (0.74×) | 96 / 84 ms (1.15×) | No `RIGHT_SEMI` (2.53× larger serial HT on `lineitem`), no page skipping | [q04.md](q04.md) |
| Q05 | 76 / 66 ms (1.15×) | 191 / 125 ms (1.52×) | Left-deep cyclic order (2.78× more build rows), full materialization | [q05.md](q05.md) |
| Q06 | 29 / 52 ms (0.56×) | 59 / 72 ms (0.82×) | Eager 3-col 122K-row dict decode, no dict filtering, `__between` unpruned | [q06.md](q06.md) |
| Q07 | 70 / 70 ms (1.00×) | 180 / 133 ms (1.35×) | `derived_or` bypasses join order (12.5× `customer`), single-hop PRF | [q07.md](q07.md) |
| Q08 | 61 / 75 ms (0.81×) | 140 / 133 ms (1.05×) | Left-deep + single PRF (16.5× `lineitem` rows vs DuckDB's 3 PRFs) | [q08.md](q08.md) |
| Q09 | 183 / 101 ms (1.82×) | 568 / 237 ms (2.39×) | Left-deep 2.4M `partsupp` HT (18.75× larger), serial 2-key build, full mat | [q09.md](q09.md) |
| Q10 | 186 / 93 ms (2.00×) | 473 / 157 ms (3.02×) | 100% serial 7-key `GROUP BY` (`groups.len() > 2`), full join materialization | [q10.md](q10.md) |
| Q11 | 43 / 49 ms (0.88×) | 98 / 82 ms (1.20×) | `rg <= threads` kills prep parallelism, `DenseKeyMap` SF3 cliff, dup scan | [q11.md](q11.md) |
| Q12 | 64 / 62 ms (1.02×) | 161 / 107 ms (1.50×) | Inverted PRF direction (4.5M `orders` unfiltered at SF3), serial bare scan | [q12.md](q12.md) |
| Q13 | 141 / 93 ms (1.51×) | 399 / 225 ms (1.78×) | No `LEFT`→`RIGHT` flip (10× larger HT), full 4.6M-row join materialization | [q13.md](q13.md) |
| Q14 | 38 / 62 ms (0.61×) | 89 / 105 ms (0.85×) | SF3 tautological Bloom PRF double-read bug, row-by-row `CASE` `DecNode` | [q14.md](q14.md) |
| Q15 | 57 / 53 ms (1.08×) | 162 / 91 ms (1.79×) | Unconditional CTE inlining scans & aggregates `lineitem` twice | [q15.md](q15.md) |
| Q16 | 75 / 63 ms (1.19×) | 177 / 84 ms (2.11×) | Serial `Set<str>` `COUNT(DISTINCT)`, PRF blocked by `.InList` + `Anti` (6.7× rows) | [q16.md](q16.md) |
| Q17 | 55 / 76 ms (0.73×) | 115 / 121 ms (0.95×) | Brittle `prf_group_probe` hack instead of `DelimJoin` / single-scan reuse | [q17.md](q17.md) |
| Q18 | 73 / 92 ms (0.79×) | 184 / 164 ms (1.12×) | Sorted shortcut hides 10.9× general-agg cliff; PRF doesn't prune RGs | [q18.md](q18.md) |
| Q19 | 82 / 67 ms (1.22×) | 192 / 104 ms (1.85×) | PRF silently fails on `.InList` + unfolded `CAST(1+10)` (58× `lineitem` rows) | [q19.md](q19.md) |
| Q20 | 119 / 68 ms (1.75×) | 318 / 124 ms (2.56×) | 40–47% in `Node.Values` AST round-trip; `run_morsel` lacks PRF-first decode | [q20.md](q20.md) |
| Q21 | 130 / 98 ms (1.33×) | 424 / 201 ms (2.11×) | No `RIGHT_SEMI`/`RIGHT_ANTI` or `ANTI`-before-`SEMI` (24× `l2` rows), serial residual HJ | [q21.md](q21.md) |
| Q22 | 56 / 83 ms (0.67×) | 137 / 76 ms (1.80×) | `func_push_safe` blocks `substring` pushdown, 0× parallelism at SF3, inverted `ANTI` HT | [q22.md](q22.md) |
