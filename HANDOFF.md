# Handoff — buckdb TPC-H performance pass

Branch: `cleanup/ponytail-audit`
Last gated round: **12** (`tpch_sf01_after12b.txt` in `~/.hermes/cache/scratch/`)
Benchmark notes / per-query tables / commands: **`BENCHMARK_NOTES.md`** (same dir)

## State

- Working tree committed at handoff; release binary rebuilt after restoring the round-12 tree.
- All round-12 changes were independently reviewed (APPROVE, or CHANGES REQUIRED + fix + delta APPROVE for the exec overflow/estimated_bytes fixes).
- Test gates at round 12: `blood check exec/planner/storage` ok; `blood test exec` 297 passed; `planner` 138 passed; `storage` 209 passed.
- Full TPC-H SF=0.1 result check (all 22 `ok`):

Latest run (handoff check, same binary/round-12 tree):
14 of 22 faster than DuckDB; **Q09 0.98×, Q18 1.01×, Q08 1.02×, Q10 1.06×, Q21 1.14×** (noise-level), **Q03 1.09–1.22×**, **Q01 0.92–1.18×**, and the main remaining gap **Q07 0.098 s vs DuckDB 0.070–0.072 s (~1.36–1.39×)**.

## What is in this commit (review-gated)

- `exec/vector.blood` + tests: decimal expression vectorization, LIKE/CASE kernels, vectorized date_part/extract over Date/Timestamp types, bulk `gather`.
- `exec/aggregate.blood` + tests: dense/2-int grouping, grouped decimal SUM/AVG expr paths, recursive `dec_eval_node` (fixes Q01 RSS 112→55 MB), fused dense/two-int `SUM(DECIMAL)` with per-row Decimal(38) overflow parity, dense decimal slot accumulator + lazy key materialization, memory accounting.
- `exec/parallel.blood` + tests: typed join output emission fast paths + parallel emission for expensive column types; typed join probe/emission improvements.
- `exec/exec.blood` + tests: hidden uncorrelated IN prep/Values fast paths, join residual prefilter safety whitelist, 2-int join hash table, uncorrelated IN/NOT IN pushdown below INNER/LEFT joins and through plain-column-only Projections (volatile/error siblings stay above).
- `exec/table_morsels.blood`: raw-int DECIMAL slice path.
- `planner/optimizer.blood` + tests: derived filters from OR-of-AND residuals pushed to leaves (Q07 nation scans 25→2 rows, supplier join 182,762→15,631 rows).
- `storage/parquet_page.blood`, `parquet_reader.blood`, `parquet_decode_tests.blood`: raw-int decimal decode, Snappy fast decoder, dictionary text bitwidth 1/2 masked decode, pre-reserve/masked paths.
- `functions/scalar.blood`, `planner/bind.blood`: earlier review-gated session work carried in this tree.
- `package.lock`: pre-existing local change (lock at v0.0.21); left as-is during benchmarking.

## Stopped before completion (reverted — do not resume blind)

Three exploratory lanes were stopped at handoff; their partial work was **reverted** to the round-12 tree (diff stat restored exactly):

1. Planner join-order selectivity for Q07 (trying to start from filtered nation→supplier instead of lineitem side) — promising direction, not reviewed.
2. Runtime PRF scan pruning for Q03/Q10 — debug run showed huge potential (Q03 scan 324k→? rows, Q10 148k→?; ad-hoc sweep had Q03 ~0.029 s, Q07 ~0.039 s, Q10 ~0.057 s but with Q05/Q09 regressions and unreviewed code) — highest-upside next lane; needs semantic review around NULL/duplicate/outer joins and memory.
3. Q01 CASE-decimal aggregate + Q10 multi-string group-key encoding — partially tried (direct path, hash reuse, key-move), unreviewed.

## Next levers (ranked)

1. **Q07 (~1.36–1.39×)**: planner join order still starts on the lineitem side; make filtered small dimension sides (nation→supplier) join first, and/or further cut per-join emission. Need row-count/cardinality estimates to honor derived OR leaf filters.
2. **Q03 (~1.09–1.22×) / Q10 (~1.06×)**: dynamic `l_orderkey IN PRF(o_orderkey)` is printed in plans but does not prune scan rows (Q03 scan outputs 324k, Q10 148k); implementing safe runtime prefilter into probe-side scan is the biggest remaining shared lever.
3. **Q01 (~0.92–1.18×)**: CASE SUM aggregate-arg projection + text group keys over 600k rows; currently near DuckDB on good runs, noisy.
4. **Q08/Q09/Q18/Q21**: within noise (~0.98–1.14×); verify with reps≥5 before spending effort.
5. Q07 non-blocking: dedupe duplicate derived leaf filter plan bloat; parallel flat-decimal SUM merge Decimal(38) range check; unify duplicated Snappy decoder; ensure `storage/parquet_decode_tests.blood` tracked.

## Handy commands

```bash
cd ~/workspace/buckdb-ponytail
blood build cli --release -o bloodduck-bin
python3 ~/.hermes/cache/scratch/quick_tpch.py ./bloodduck-bin 1 \
  ~/.hermes/cache/scratch/tpch_now.json 20 0.1
# EXPLAIN ANALYZE a query with oracle SQL:
python3 ~/.hermes/cache/scratch/show_query.py 7 "EXPLAIN ANALYZE" ./bloodduck-bin
```
