# buckdb TPC-H benchmark notes (handoff)

Date: 2026-12-28
Repo: `/home/garrett/workspace/buckdb-ponytail`
Branch: `cleanup/ponytail-audit` @ `64f93ac`
State: all changes uncommitted in the working tree (review-gated, do not commit unless intended).

## How to build + measure

```bash
cd ~/workspace/buckdb-ponytail
blood build cli --release -o bloodduck-bin          # ~28 s, release
python3 ~/.hermes/cache/scratch/quick_tpch.py ./bloodduck-bin 1 \
  ~/.hermes/cache/scratch/tpch_sf01_after12b.json 20 0.1
```

`quick_tpch.py` args: `<buck-bin> <reps> <out.json> <timeout_s> <sf>`.
It runs DuckDB 2.0.1 (`/home/garrett/.hermes/bin/duckdb-cli-2.0.1`) once per
query and buckdb `reps` times, both with `SET memory_limit='2GB'`, using
`tests/bench-data/tpch_sf0.1/*.parquet`. It compares result rows cell-by-cell
(rel_tol 1e-6) and records median wall + max RSS. The script measures wall
including CLI startup (~10–15 ms both engines), no warmup, `reps=1` in the
round-12 runs below. Expect ±5–10 ms run-to-run noise; DuckDB times moved
`0.064–0.086 s` for Q01 across consecutive runs. Treat ratios within ~1.10 as
noise unless a multi-rep A/B confirms.

Saved raw output:
- `~/.hermes/cache/scratch/tpch_sf01_after12b.txt` (latest, quoted below)
- `~/.hermes/cache/scratch/tpch_sf01_after12.txt` (first round-12 run)
- earlier: `..._after11.txt`, `after10\*.txt`, `after9.txt`, `after8.txt`, `after7.txt`
- per-query SQL/EXPLAIN helpers: `show_query.py`, `prof_after11.txt`,
  `scan_bench4.py`, `scan_bench5.py`, `scan_bench6.py`

## Latest gated result — round 12b (SF=0.1, all 22 ok / results match)

| Query | buck s | DuckDB s | ratio | buck MB | duck MB |
|---|---:|---:|---:|---:|---:|
| Q01 | 0.075 | 0.064 | 1.18× | 54.6 | 60.9 |
| Q02 | 0.051 | 0.067 | 0.76× | 38.7 | 53.4 |
| Q03 | 0.086 | 0.071 | 1.22× | 118.2 | 78.4 |
| Q04 | 0.025 | 0.067 | 0.37× | 38.5 | 57.9 |
| Q05 | 0.046 | 0.073 | 0.63× | 40.7 | 85.1 |
| Q06 | 0.015 | 0.055 | 0.28× | 38.5 | 57.1 |
| Q07 | 0.098 | 0.070 | 1.39× | 101.7 | 71.1 |
| Q08 | 0.077 | 0.071 | 1.09× | 73.4 | 74.8 |
| Q09 | 0.081 | 0.081 | 1.00× | 52.8 | 83.0 |
| Q10 | 0.091 | 0.078 | 1.16× | 83.3 | 76.8 |
| Q11 | 0.031 | 0.059 | 0.51× | 20.9 | 51.2 |
| Q12 | 0.036 | 0.063 | 0.57× | 50.6 | 61.0 |
| Q13 | 0.077 | 0.086 | 0.89× | 42.6 | 63.9 |
| Q14 | 0.042 | 0.063 | 0.67× | 31.6 | 64.2 |
| Q15 | 0.031 | 0.057 | 0.55× | 31.1 | 59.8 |
| Q16 | 0.025 | 0.063 | 0.39× | 19.9 | 54.6 |
| Q17 | 0.042 | 0.062 | 0.68× | 41.1 | 64.2 |
| Q18 | 0.073 | 0.073 | 1.00× | 51.4 | 74.7 |
| Q19 | 0.041 | 0.063 | 0.65× | 65.7 | 62.6 |
| Q20 | 0.054 | 0.066 | 0.83× | 30.7 | 60.9 |
| Q21 | 0.082 | 0.080 | 1.02× | 70.5 | 78.6 |
| Q22 | 0.054 | 0.060 | 0.89× | 18.2 | 49.9 |

Summary: **14 of 22 faster** than DuckDB; Q09/Q18 tie, Q21 ~tie.
Still behind: **Q07 1.39×**, **Q03 1.22×**, **Q01 1.18×**, **Q10 1.16×**,
Q08 1.09×, Q21 1.02×. Q01 RSS stays fixed at ~55 MB (was 112 MB before the
recursive decimal-evaluator fix). The first round-12 run had Q21 at 0.129 s
and Q07 1.41×; round 12b had Q21 0.082 s — Q21 is noisy, verify with reps>1.

## What changed this pass (all review-gated: APPROVE before build)

1. **Typed join emission** (`exec/parallel.blood`, `parallel_tests.blood`)
   - Serial bulk fast paths for bool/uint/vals-backed decimal; direct int/double
     pushes; parallel output emission for large outputs (m ≥ 65,536) gated to
     slow/generic column types (nullable wide decimals, coerced, nested/blob).
   - Clean A/B: Q07 141.4→119.2 ms (−15.7%), Q08 86.0→82.6 ms, Q07 EXPLAIN
     135→107 ms, Q21 EXPLAIN 107→96 ms. Q18/Q09 flat.
   - Order-preserving, chunk validity 64-row aligned, memory-limit fallback,
     worker error propagation; tests cover all join kinds with >65k rows.

2. **Decimal expression + SUM accumulators** (`exec/aggregate.blood`)
   - Recursive row-wise `dec_eval_node` replaces full-column intermediate
     materialization for decimal expr SUM → **Q01 RSS 111→55 MB**, wall_min
     88→84 ms.
   - Fused single-int dense and two-int direct `SUM(DECIMAL)` paths, with
     per-row Decimal(38) overflow-parity guard when accumulator is not i64-fit
     (fixed after review; regression tests for transient overflow/cancel).
   - Dense int-key SUM(DECIMAL) slot accumulator (`DenseKeyMap.acc_*`):
     direct i64 accumulation per key slot, wide promotion in bit 63 of count
     word, I128/Decimal128 overflow checks, fallback to generic, lazy group-key
     materialization (`dense_acc_fill_keys`), direct dense finalize.
   - `AggRuntime.estimated_bytes` now counts `acc_sum/acc_cnt/acc_wsum` arrays
     (review fix; up to 32 MiB per agg previously uncounted).

3. **date_part/extract + gather vectorization** (`exec/vector.blood`,
   `vector_tests.blood`)
   - Vectorized date_part/extract over Date/Timestamp/Tz/S/Ms/Ns for year,
     month, day, quarter, week, dow/weekday, doy, isodow, isoyear, hour,
     minute, second, millisecond, microsecond, epoch (+plurals); NULLs; fallback
     to generic eval for unsupported parts/types/out-of-range time fields.
   - `gather` typed bulk paths (bool, int/uint/temporal/enum, float/double,
     blob, raw-int decimal preserving ints layout, vals-backed decimal, text);
     partial/pruned rows and out-of-range selections stay NULL.
   - Q09 top Projection self 50.4→2.7 ms; Q09 0.126→0.080 s; datepart600k
     micro 979.5→27.8 ms.

4. **Disjunctive-residual leaf filter derivation** (`planner/optimizer.blood`,
   `optimizer_tests.blood`)
   - `derive_or_leaf_filters`/`leaf_single_constraints`: for inner/cross join
     trees, derives a necessary per-leaf OR filter from OR-of-AND join/WHERE
     residuals when every DNF branch constrains that leaf; skips unsafe
     branches, single-leaf conditions, outer joins; preserves original
     predicate and join order/appends in `pushed`; dedupes.
   - Q07 both nation scans now get `((n_name='FRANCE') OR
     (n_name='GERMANY'))`, 25→2 rows; supplier join output 182,762→15,631; top
     join still 643. Q07 EXPLAIN 96.7→82.8 ms isolated; A/B 125.6→109.0 ms
     median; round 12b 0.098 s vs Duck 0.070 (1.39×, was 1.74×+).
   - Non-blocking review note: explicit inner join with residual OR in ON plus
     WHERE runs `process_join_tree` twice → duplicate derived leaf filter plan
     bloat (semantically idempotent; dedupe against existing leaf Filter later).

5. **Q18/Q20 hidden subquery + IN pushdown** (`exec/exec.blood`,
   `exec/aggregate.blood`, tests)
   - Open-addressed 2-int join hash table (`IntKeyTable.open`); Q20 build 54.5k
     keys ~1 ms.
   - Uncorrelated IN/NOT IN semi/anti pushdown below LEFT/INNER joins and
     through **plain-column-only** Projections (review fix; volatile/error
     sibling projections stay above; guard returns None otherwise), including
     right-side pushdown for INNER with column-shift mapping.
   - Q18 `o_orderkey IN (subquery)` moved below 600k join → outer plan
     43.8→23.0 ms, join output 600,572→35 rows. Q18 117.8→67.7 ms A/B,
     Q20 86.5→51.9 ms A/B. Round 12b: Q18 0.073 s (1.00×), Q20 0.054 s (0.83×).
   - Review risks noted: bit-63 wide flag safe up to 2^63−1 rows/group; IN
     pushdown skips any projection with non-column expressions (even safe
     computed siblings) — slower but correct.

6. **Storage Parquet decode** (`storage/parquet_page.blood`,
   `parquet_reader.blood`, `parquet_decode_tests.blood` untracked)
   - Snappy fast-path decoder with strict malformed checks; unrolled dictionary
     text bitwidth 1/2 full/masked paths with fixed masked validity bookkeeping;
     mask8_sel trailing-zero iteration; pre-reserved capacity from RG metadata
     (capped 1 Mi rows), `column_with_capacity`, `dec_int_col`,
     `mask_count_sel`; masked plain/dict/raw-int decimal paths.
   - Review: 8k-case Snappy differential fuzz vs old decoder 0 diffs, 209/209
     storage tests, 22/22 TPC-H parity.
   - Micro min (loaded host): masked 3-col uncompressed 8.62→6.81 ms (~21%),
     snappy 3-col ~12–14% better; CLI Q18 ~111→98 ms, Q20 ~75→64 ms.
   - Non-blocking: Snappy decoder is duplicated in `parquet_page.blood` because
     `storage/snappy.blood` was outside the lane's file set; consider unifying.

Earlier session rounds 6–9 (also in this tree, review-gated): VDecNode decimal
projection fast path; dense single-int and 2-int grouping; raw-int DECIMAL
Parquet decode + table_morsels raw-int slice; typed join emission for raw-int
DECIMAL/VARCHAR; hidden uncorrelated-IN prep hoisting + literal Values fast
path; LIKE/CASE projection vectorization + side-local ON pushdown; grouped
decimal SUM/AVG expression fast paths; join residual prefilter safety whitelist
(no nextval/CAST/arithmetic pushdown); parallel Parquet chain scan was tried
and **reverted** (net regression).

## Test status at round 12

- `blood check exec` / `planner` / `storage` → ok.
- `blood test exec --timeout 90` → **297 passed**, 0 failed (275 executed).
- `blood test planner --timeout 120` → **138 passed**, 0 failed.
- `blood test storage --db /home/garrett/.hermes/cache/scratch/storage-db --timeout 120`
  → **209 passed**, 0 failed (198 executed).
- No full parity/robustness/slt rerun this session; lanes ran targeted
  oracle checks (Q07/Q08/Q09/Q10/Q18/Q19/Q20/Q21/Q03 parity ok, Q18/Q20 output
  hashes identical).

## Worktree state

Modified (uncommitted): `exec/aggregate.blood`, `exec/aggregate_tests.blood`,
`exec/exec.blood`, `exec/exec_tests.blood`, `exec/parallel.blood`,
`exec/parallel_tests.blood`, `exec/table_morsels.blood`, `exec/vector.blood`,
`exec/vector_tests.blood`, `functions/scalar.blood`, `package.lock`,
`planner/bind.blood`, `planner/optimizer.blood`, `planner/optimizer_tests.blood`,
`planner/planner_tests.blood`, `storage/parquet_page.blood`,
`storage/parquet_reader.blood`.
Untracked: `storage/parquet_decode_tests.blood`, `tests/fixtures/jw_esc_ctrl.json`
plus `.tmp/duckdb_temp_*_owner` files.
`package.lock` shows modified in the tree — verify before committing; lanes were
instructed not to touch it, so this may predate this pass.

## Next levers (ranked by remaining ratio)

1. **Q07 (1.39×, 0.098 vs 0.070)** — after nation filter pushdown, join order
   still starts on the large lineitem side (182k → 15.6k after nation filters).
   Try join-order/cardinality estimate fix so supplier/customer/nation
   selective sides build/probe first, or reduce per-join wide column emission
   (5 joins still copy ~several columns × rows). Profile current Q07 nodes:
   supplier join subtree was ~54 ms pre-push, now 15.6k rows; scan/filter ~?
   Run `EXPLAIN ANALYZE` fresh before choosing.
2. **Q03 (1.22×, 0.086 vs 0.071)** — lineitem scan 4 cols date filter 324k rows
   + join orders/customer + grouped revenue; `scan_bench5` q03agg ~96 ms vs
   duck 88, q03sum ~29 ms. Profile group/aggregate expression path and scan
   (masked date decode) — scan profile was 64.8 ms before storage lane; recheck
   after storage changes. Check Q03 plan/pruning and grouped decimal SUM expr
   path (revenue = l_extendedprice*(1-l_discount)).
3. **Q01 (1.18×, 0.075 vs 0.064)** — 4-group string GROUP BY + several CASE
   SUMs over 600k; RSS fixed; profile top group/projection self (vector CASE
   aggregate-arg projection). Also scan text returnflag/linestatus decode.
4. **Q10 (1.16×, 0.091 vs 0.078)** — lineitem returnflag='R' filtered scan +
   4 customer string columns through join/group (3,767 string groups);
   profile group by string keys (dense text key encoding copies) and scan masked
   decode. `scan_bench4` q10count 9.7 ms, so predicate itself cheap; inspect
   masked 3-col scan + string group key path.
5. **Q08 (1.09×)/Q09 (1.00×)/Q18 (1.00×)/Q21 (1.02×)** — within noise; verify
   with reps≥5 before optimizing. Q09 top Projection is now ~2.7 ms; residual
   is join chain + scan. Q18 residual ~60 ms inner hidden subquery (lineitem
   scan l_orderkey,l_quantity + dense SUM ~?), outer plan 23 ms. Q21 goes through
   join emission/args; earlier profile 95.8 ms total; its outer join chain of
   182k rows + residual filters.

Known non-blocking follow-ups from reviews:
- Planner: duplicate derived leaf filter if ON residual OR + WHERE runs
  `process_join_tree` twice — dedupe against existing leaf filters.
- Parallel flat-decimal SUM merge lacks the Decimal(38) range check (outside
  the reviewed diff) — audit `exec/parallel.blood` merge path.
- Storage: Snappy fast decoder duplicated vs `storage/snappy.blood`; unify.
- Storage `parquet_decode_tests.blood` untracked — add to git before commit.
- Q01 runs ~0.075–0.090 s, DuckDB 0.064–0.075 s; ratio swings 1.15–1.18×.

## Useful profile commands

```bash
# one query, EXPLAIN ANALYZE via oracle TPC-H SQL
python3 ~/.hermes/cache/scratch/show_query.py 7 "EXPLAIN ANALYZE" ./bloodduck-bin
# scan/microbenchmarks (buck vs duck)
python3 ~/.hermes/cache/scratch/scan_bench4.py
python3 ~/.hermes/cache/scratch/scan_bench5.py
# Q07 profiler + stored profile
cat ~/.hermes/cache/scratch/prof_after11.txt
```

## Lanes / gate history (this session)

- Round 10→11: join emission parallel + decimal recursive eval/fused SUM +
  date_part/gather vectorization → round 11.
- Round 11→12: Q07 OR-derived nation filter pushdown; Q18/Q20 dense decimal
  accumulator + 2-int join hash + IN/NOT IN pushdown; storage snappy/dict/masked
  decode → round 12. Review caught: fused decimal overflow parity (fixed),
  IN pushdown volatile/error projection guard (fixed), dense decimal arrays
  missing from `estimated_bytes` (fixed); all deltas APPROVE.
