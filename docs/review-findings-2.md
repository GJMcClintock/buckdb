# Delta reviewer gate — findings (gate on HEAD 5005f5f)

Verdict: BLOCK. All 13 original findings verified fixed; 7 new blocking findings from
adversarial DuckDB 1.4.0 probes. Recorded 2026-12-24.

| # | Finding | Owner / status |
|---|---|---|
| 1 | SUM(UBIGINT) drops values > i64::MAX (as_i64 ?? 0 → 0); sum/avg type holes (sum(DATE), sum(bool), avg(bool)) | functions lane in flight (u64 sum); planner validation queued |
| 2 | Unsigned arithmetic > i64::MAX wrong (add/sub/mul/div/mod via as_i64 ?? 0) | exec lane queued (after Wave A) |
| 3 | UBIGINT compare/ORDER/min-max wrong (f64 fallback); DECIMAL min/max wrong; mixed signed/unsigned comparison casts to BIGINT and errors | types/functions lane in flight (exact compare); planner mixed-unify queued |
| 4 | NaN: = false (duckdb true), IN wrong, ORDER BY puts NaN first (duckdb last), hash join drops NaN matches (`is_join_null_key`) | types lane in flight (sql_eq/compare); exec is_join_null_key queued |
| 5 | DECIMAL literal precision loss (parser stores literals as f64) + decimal arithmetic result types fall to DOUBLE (width >18 → Double) | parser/planner/exec queued (keep raw literal text; cap width 18 keep scale; checked scaled math) |
| 6 | Double → Float overflow returns inf instead of Conversion Error | types lane in flight |
| 7 | date_trunc return type/value wrong: ('year'|'month'|'day', TIMESTAMP) → DATE, ('hour'+, DATE) → TIMESTAMP | functions/planner/exec queued (constant-field return type refinement) |

Non-blocking notes:
- typeof() evaluates its argument (`typeof(CAST('a' AS INTEGER))` errors; duckdb returns INTEGER) — exec queued.
- Parser depth limit is effectively ~196 not 200 (flat operator chains consume depth; documented).
- `.duckdb` reader: tuple_count from untrusted metadata read before bounds checks — OOM vector; storage queued.
- tests/robustness.py f02/f10/f11/f12/f13 still assert only the "clean" property; tighten to fixed values.
- Stale docs: PLAN.md:30-31 (div-by-zero, NULL order) contradict DuckDB/INTERFACES; INTERFACES.md:97 decimal literal/Float rules stale; PLAN.md:93 exec count.
- Pre-existing clean-error gaps: CAST('0x10' AS INTEGER), DATE + INTERVAL, EXTRACT(month FROM ...), dayname/monthname/isfinite, TIMESTAMP - TIMESTAMP NotImplemented, `(VALUES ...) t(x)`, COPY TO.
- `.duckdb` reader unreachable from SQL yet; no generated artifacts tracked; bench q6 0.44s/230MB vs duckdb 0.11s/64MB @500k.
