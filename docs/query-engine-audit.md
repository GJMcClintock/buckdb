# BuckDB query engine: scale audit and improvement plan

## Scope and method

The comparison uses the repository's 22 TPC-H queries from DuckDB 2.0.1,
Parquet views and `SET memory_limit='2GB'` on an Apple M3 Pro (12 cores,
36 GiB, Blood 0.0.26 release build). The baseline was compiled from the
working tree before this pass, including existing planner and executor work.
Use the same generated files for both engines and both BuckDB builds.

Times include process startup, view creation, planning, execution and CSV
output. Each engine uses its default parallelism. Peak RSS comes from
`/usr/bin/time -l`; the SQL memory limit does not cap process RSS. The harness
compares result rows in order, ignoring headers, with numeric tolerances of
1e-6 relative and 1e-4 absolute. It now checks repetitions for consistency,
excludes mismatches from the geometric mean, returns failure for incomplete
comparisons and shows the engine's first diagnostic on macOS.

`EXPLAIN ANALYZE` was used to locate expensive operators and count rows.
Its times are cumulative, some scans run serially when profiled, and a
right-side key projection can run twice to preserve event order. Subquery
preparation precedes the outer profile. Use CLI time for comparisons.

## Implementation decisions

1. **Estimate filtered inputs before choosing a join order.**
   In `planner/optimizer.blood`, Parquet equality without a distinct count
   previously assumed one distinct value per row. Use a bounded fallback
   domain (32 for general equality, 20% selectivity for single-byte flags).
   This is a heuristic. A uniform 20% fallback made Q8 join orders before
   filtering parts and tripled runtime. Known distinct counts still take
   precedence. Borrow catalog tables and join statistics in estimation loops.
2. **Cost reductions before building hash tables.** A small intermediate
   can filter a larger scan. For equality joins with a 10:1 size difference,
   charge estimated matches plus 10% of scan rows, capped at the original
   build size. Use the same rule for greedy candidates and the comparison
   plan. Disable the discount when equality edges reach the number of
   relations: the independence assumption underestimated Q5's many-to-many
   supplier/customer join and an experimental plan requested 4.2 GiB.
   Q3 now joins customer to orders first; the lineitem scan returns 30,519
   rows at SF1, down from 3,241,776.
3. **Use observed cardinality for runtime filters.** `prf_choose` and
   `run_join` in `exec/exec.blood` apply the size guard after the key side
   runs. Both semi and anti subtrees can supply keys. Left and anti joins
   only prune the right side. The original join still checks equality,
   duplicates, NULLs and residuals. Q21 filters suppliers by nation early
   and restricts both existence checks to candidate orders.
4. **Keep key sets compact.** Build exact bitsets directly from integer
   columns, counting distinct bits so duplicates cannot fill gaps. Bound
   allocation by both the key budget and input count. Sparse keys use sorted
   lookup or the existing Bloom fallback. Avoid copying the packed predicate
   during conjunction flattening and per-row-group scan dispatch.
5. **Prune whole groups for decorrelated subqueries.** For a projected
   group key on the right, push membership below aggregation when grouping
   uses direct columns and the aggregate and projection meet conservative
   arithmetic bounds. This supports decimal SUM/AVG with narrow inputs and
   optional constant scaling. Keep the original join and aggregate. Q20's
   inner scan returned 5,843 rows in the SF1 profile. Use parallel preparation
   for eligible large grouped joins; unrestricted parallel preparation made
   Q20 slower by merging large partial hash tables.
6. **Stream ordered decimal sums.** `ordered_decimal_sum` in
   `exec/parallel.blood` uses row-group bounds to select a candidate, reads
   a batch of groups in parallel, then verifies every key in file order.
   A run can cross row groups or batches. NULLs, disorder, incompatible
   storage or checked integer overflow return to the general aggregate.
   This avoids merging 1.5 million hash groups on Q18 at SF1. Output columns
   are still materialized before HAVING.
7. **Avoid per-row expression work.** Reuse the compiled LIKE mask, evaluate
   constant-argument substring over text vectors, and stop UTF-8 decoding at
   the end of a positive substring. Equal-scale decimals compare signed
   coefficients directly. Top-N rejects losing rows before copying all their
   sort keys. These paths retain NULL and ordering semantics.
8. **Bound unknown Parquet integer domains and infer transitive join equalities.**
   `tdom_of` in `planner/optimizer.blood` clamps missing Parquet NDV to
   `max - min + 1` for integer columns (and 2 for booleans) using footer
   min/max stats. `step_est` avoids double-dividing on the same candidate
   column, and `process_join_tree` infers 1-hop transitive integer equalities
   (skipping fact-table triangles and composite keys) while seeding filtered
   leaves. This lets Q05 join `orders -> customer -> nation -> region` before
   `lineitem`, cutting SF3 Q05 from 690 ms / 1,202 MiB to 191 ms / 310 MiB.
9. **Push HAVING into ordered decimal sums and stream under tight memory.**
   `try_ordered_decimal_sum_having` in `exec/parallel.blood` evaluates simple
   comparisons against the running `SUM` as each key completes instead of
   materializing all 1.5M/4.5M groups. Under `memory_limit < 1 GiB` or
   `threads = 1`, it streams one row group at a time instead of falling back
   to the spill hash table, cutting SF1 Q18 under `256MB` from 4,764 ms /
   1,829 MiB to 282 ms / 54 MiB and SF3 Q18 RSS from 2,025 MiB to 69 MiB.
10. **Extend runtime filters to MIN/MAX grouped joins, PRF-first scan decoding, and wide text probes.**
    `prf_group_probe` and `prf_push_filter` push membership filters through
    `MIN`/`MAX` aggregates and eligible joins (cutting SF3 Q02 from 246 ms /
    503 MiB to 51 ms / 67 MiB). `filter_scan_rg` evaluates single-column PRF
    predicates before decoding other predicate columns when PRF drops >=50%
    of a row group (helping Q21, Q20, Q10, Q07). For probes whose needed
    columns include text, `prf_choose` checks distinct key count (`<= probe / 3`)
    so Q10 skips decoding 75% of `customer`'s wide text columns.
11. **Reduce multi-column aggregation overhead and fix spill key hashing.**
    `lookup_typed` in `exec/aggregate.blood` stores keys once in `gcols`
    instead of duplicating into `group_vals`, `try_parallel_agg_cols` skips
    string-key merging for `> 2` grouping columns, and `agg_hash_str` hashes
    8 bytes per step. `spill_runtime_est` and `spill_keys_hash` in
    `exec/spill.blood` now fall back to `gcols` when `group_vals[g]` is empty.

## Measurements

Median milliseconds and median peak RSS in MiB. Each cell lists **baseline /
revised / DuckDB**. DuckDB times are from the revised run. Three repetitions
per engine except the SF3 baseline (two). All 44 revised results matched.
These are local CLI comparisons, not official TPC-H scores.

| Query | SF1 ms | SF1 MiB | SF3 ms | SF3 MiB |
|---|---:|---:|---:|---:|
| Q1 | 114 / 128 / 85 | 143 / 151 / 118 | 309 / 310 / 124 | 183 / 158 / 144 |
| Q2 | 95 / 34 / 49 | 168 / 39 / 100 | 246 / 51 / 70 | 503 / 67 / 174 |
| Q3 | 204 / 58 / 68 | 722 / 58 / 166 | 590 / 139 / 136 | 2482 / 114 / 354 |
| Q4 | 61 / 42 / 57 | 156 / 45 / 103 | 157 / 96 / 84 | 433 / 78 / 125 |
| Q5 | 167 / 76 / 66 | 398 / 109 / 158 | 690 / 191 / 125 | 1202 / 310 / 227 |
| Q6 | 28 / 29 / 52 | 59 / 59 / 91 | 58 / 59 / 72 | 61 / 68 / 108 |
| Q7 | 91 / 70 / 70 | 148 / 93 / 182 | 255 / 180 / 133 | 389 / 224 / 222 |
| Q8 | 66 / 61 / 75 | 83 / 58 / 191 | 170 / 140 / 133 | 194 / 108 / 262 |
| Q9 | 181 / 183 / 101 | 256 / 269 / 285 | 510 / 568 / 237 | 752 / 801 / 540 |
| Q10 | 306 / 186 / 93 | 488 / 182 / 214 | 792 / 473 / 157 | 1294 / 518 / 356 |
| Q11 | 70 / 43 / 49 | 104 / 38 / 88 | 229 / 98 / 82 | 340 / 75 / 152 |
| Q12 | 58 / 64 / 62 | 92 / 94 / 109 | 134 / 161 / 107 | 94 / 101 / 142 |
| Q13 | 141 / 141 / 93 | 238 / 230 / 249 | 418 / 399 / 225 | 677 / 687 / 481 |
| Q14 | 42 / 38 / 62 | 57 / 53 / 136 | 82 / 89 / 105 | 75 / 75 / 212 |
| Q15 | 60 / 57 / 53 | 64 / 64 / 129 | 165 / 162 / 91 | 96 / 99 / 180 |
| Q16 | 82 / 75 / 63 | 94 / 94 / 94 | 184 / 177 / 84 | 298 / 291 / 195 |
| Q17 | 146 / 55 / 76 | 340 / 81 / 139 | 1375 / 115 / 121 | 1061 / 84 / 150 |
| Q18 | 462 / 73 / 92 | 696 / 52 / 188 | 1770 / 184 / 164 | 2025 / 69 / 385 |
| Q19 | 76 / 82 / 67 | 114 / 112 / 138 | 187 / 192 / 104 | 218 / 217 / 155 |
| Q20 | 359 / 119 / 68 | 203 / 86 / 137 | 1495 / 318 / 124 | 500 / 121 / 237 |
| Q21 | 257 / 130 / 98 | 426 / 105 / 169 | OOM / 424 / 201 | — / 218 / 312 |
| Q22 | 251 / 56 / 83 | 50 / 50 / 79 | 717 / 137 / 76 | 141 / 141 / 144 |

At SF1, the sum of query medians fell from 3.317 to 1.799 seconds (vs
1.583 s for DuckDB). The geometric mean speedup was 1.63×. The BuckDB/DuckDB
time ratio fell from 1.81× to **1.02×**, with 10 wins and 1 tie (up from 2).
Peak RSS is lower than DuckDB on 21/22 queries.

At SF3, the geometric mean speedup was **1.98×** on the 21 queries that
completed on both builds. Q21 originally requested a 2.1 GiB allocation
and failed. The revised build ran all 22 with a geometric mean time ratio
of **1.48×** versus DuckDB and 4 wins (Q2, Q6, Q14, Q17). Q10, Q20, Q1,
Q9 and Q21 are the largest remaining SF3 time gaps.

At SF0.1 all 22 results matched and BuckDB won all 22 (0.54× time
ratio). Startup contributes a large share of these 14–36 ms runs.

Some SF3 medians rose between separate suite runs. Six additional runs
per build with alternating order gave these baseline → revised medians
in ms: Q1 285.0 → 283.4, Q6 59.1 → 57.1, Q9 548.4 → 519.8,
Q12 135.5 → 137.0, Q14 81.8 → 83.6, Q15 162.6 → 158.3,
Q16 189.4 → 182.0 and Q19 183.4 → 185.2. The largest remaining
slowdown in that check was 2.2% on Q14.

Regression coverage includes NULL and unmatched preserved rows, residual
join predicates, duplicate bitset keys, Unicode substring projections and
Parquet sums across row groups, with disorder, NULL and wide-sum cases.

```sh
blood build cli --release -o .tmp/audit-final
python3 tests/bench_standard.py --suite tpch --sf 1 --reps 3 --buckdb-bin .tmp/audit-final
python3 tests/bench_standard.py --suite tpch --sf 3 --reps 3 --buckdb-bin .tmp/audit-final
```

## Next experiments, in priority order

1. **Q10 and Q9: measure payload copies.** Instrument bytes decoded, copied
   by join emission, hashed by grouping and retained by Top-N. Compare
   row IDs plus late payload lookup against the current wide intermediate.
   For Q10, defer customer text until after ranking only if uniqueness is
   proven. Include duplicate dimension keys and tied revenues in parity tests.
2. **Q5 and Q8: estimate fanout.** Compare estimated and actual rows at each
   edge. Collect distinct counts from eligible Parquet dictionaries or a
   bounded sample. Track composite keys and skew before replacing the edge
   count guard. Compare planning overhead on tiny files as well as peak
   memory on large joins. An extra scan for statistics can erase the gain.
3. **Q21 and Q20: reduce repeated reads.** Count row groups skipped, bytes
   decoded and surviving keys separately for each alias. Test reusing
   candidate order IDs across semi/anti probes and filtering on both grouping
   keys where one key admits too many rows. Preserve supplier inequality,
   NULL handling and duplicate semantics. Compare against independent scans
   with sparse, dense and highly skewed keys.
4. **Q18 and Q1: reduce aggregate output and update cost.** Evaluate safe
   HAVING predicates as sorted runs finish. For low-cardinality groups,
   benchmark fused decimal updates and local dense states. Test wide sums,
   late disorder and all-NULL groups; measure reread cost on fallback.
5. **Memory and observability.** Account for concurrent decoded batches,
   temporary hash state, output vectors and filter copies in one query budget.
   Compare 256 MB and 2 GB, 1/2/4/default threads and SF10 before broadening
   eligibility. Include spill volume and cancellation. Record preparation
   separately and avoid redundant key execution during profiling.

Require matching output before accepting any timing, and compare both wall
time and peak RSS against the same build and input files. Repeat close
results with interleaved runs; these short CLI runs include startup noise.
