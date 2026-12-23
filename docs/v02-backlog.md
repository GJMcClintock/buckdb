# v0.2 backlog / routed fixes

Working queue for the parent. Update as items land.

## Queued fixes (v0.1 surface)

- [x] `functions/aggregate.blood` — `first(x)` must return the first row's value including
  NULL (duckdb 1.4.0: `SELECT first(x)` over `(NULL),(NULL),(7),(NULL)` = NULL). Currently
  `AggState.step` skips NULL before the `First` arm. Also fix the wrong line in INTERFACES.md.
- [ ] `exec/exec.blood` — wire `bd.functions.eval_scalar_typed(name, args, arg_types)` in the
  `ExprKind.Func` branch (collect each arg Expr's `.ty`) once functions v2 exposes it.
- [ ] `planner` type coercion — DATE vs TIMESTAMP comparisons: DuckDB casts DATE to TIMESTAMP;
  our `types.unify` keeps Date and exec compares raw ints (days vs micros), so
  `l_shipdate < DATE '1995-01-01'` filters every row out (bench q6 returned 0 rows on
  100k-row lineitem parquet, duckdb returns 1602). Also check TIME↔TIMESTAMP, integer width
  coercion in comparisons, and decimal↔double in arithmetic.
- [ ] `tests/cases.py` — `join_right_unmatched` tie order made deterministic with `, o.id`
  (decimal lane).

## v0.2 feature waves (need contract revisions before dispatch)

- Wave A (plan IR): subqueries (scalar/IN/EXISTS/correlated), UPDATE/DELETE/TRUNCATE,
  ALTER TABLE, CREATE VIEW, USING/NATURAL joins.
- Wave B (plan IR): window functions + QUALIFY, GROUPING SETS/ROLLUP/CUBE.
- Wave C (types): LIST/STRUCT/MAP/UNION/ENUM, HUGEINT, decimal arithmetic widths.
- Wave D (storage): writers wired to `COPY ... TO`, parquet pruning (row-group stats +
  column pruning), streaming row groups.
- Wave E (interop): `.duckdb` file-format reader (spec in docs/duckdb-interop.md).
- Wave F (perf): vectorized expression eval, hash join/aggregate, typed kernels,
  CSV fast path; benchmark gate vs duckdb 1.4.0 (wall time + peak RSS).
- Wave G (cli): dot commands (`.tables`, `.schema`, `.mode`, `.read`, `.timer`).

## Baseline measurement (pre-fix, 100k rows, tests/bench.py)

```
engine     query           wall_s  peak_rss_mb    rows  checksum
duckdb     q6               0.090         56.4       1  2b4e0a50df7f
bloodduck  q6               0.120         52.9       0  (bug: date/timestamp compare)
duckdb     q6_group_by      0.100         59.4       6  b25663a75f42
bloodduck  q6_group_by      0.120         52.4       0
```
