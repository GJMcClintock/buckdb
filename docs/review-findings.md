# Reviewer gate findings — status

Reviewer gated commit `687a9bd` (clean `git archive HEAD` snapshot) and returned **BLOCK**.
All 13 findings are fixed on HEAD (`973d634`); `tests/robustness.py` passes 130/130.

| # | Finding | Status |
|---|---|---|
| 1 | `blood test exec` red on HEAD (stale FIRST assertion) | FIXED `effa1ed` |
| 2 | `pow10_i64` overflow trap on `1::DECIMAL(38,20)` | FIXED `9641410` — planner rejects DECIMAL p/s > 18 with clean NotImplemented; pow10 saturates |
| 3 | SIGSEGV stack overflow on ~900 nested parens | FIXED `9641410` — parser MAX_PARSE_DEPTH = 200 |
| 4 | fractional seconds missing `.` | FIXED `4eec6b9` |
| 5 | `DATE - DATE` returns DATE | FIXED `effa1ed` (→ BIGINT days) |
| 6 | invalid calendar dates rolled over | FIXED `effa1ed` |
| 7 | `typeof()` used runtime tag | FIXED `4eec6b9` (bound arg types) |
| 8 | SUM(BIGINT) silent wrap | FIXED `9641410` — checked OutOfRange error (DuckDB returns HUGEINT; i128 not in Value yet) |
| 9 | SUM(DECIMAL) f64 accumulation | FIXED `9641410` — scaled i64 sum, Decimal(18,s) return (DuckDB 38,s) |
| 10 | integer width/range enforcement | FIXED `9641410` + `973d634` (types range checks; exec width-aware checked arith) |
| 11 | FLOAT computed as DOUBLE | FIXED `9641410` + `973d634` (f32 rounding, format_float, Float result types) |
| 12 | CAST/TRY_CAST text differences | FIXED `9641410` + `973d634` (parse_i64_cast_text, parse_f64_text, bool parse) |
| 13 | CSV blank lines rejected | FIXED `b51b364` |

Non-blocking items fixed:
- `tests/parity.py` default `BLOODDUCK_BIN` repo-relative; stale nulls_first docstring removed (`93b4ca2`).
- `eval_scalar_typed` wiring (`effa1ed`).
- `Column.get` hardened; out-of-range `.Column(i)` raises Internal DbError (`9641410`, `973d634`).
- PLAN.md status log refreshed (`e8f3080`).

Open / documented divergences (non-blocking):
- SUM overflow errors where DuckDB promotes to HUGEINT (no i128 Value yet).
- DECIMAL precision > 18 NotImplemented (i64 Value.Decimal).
- Planner literal widening: `127::TINYINT + 1` computes as INTEGER (DuckDB keeps TINYINT and overflows); `typeof` INTEGER.
- LIKE backslash escapes; ASCII-only case folding; parity.py single-column-NULL block blind spot.
- CSV mismatch messages count records, not physical lines, after skipped blanks.

## Wave A types/functions delta review status

Fixed in `types/**` and `functions/**` (`blood check/test types` 25/25, `functions` 53/53, `parser` 66/66):
- Exact UBIGINT/DECIMAL comparisons: `Value.compare`/`sql_eq` now compare UInt via u64, mixed Int/UInt by DuckDB signed/unsigned rules, and decimals across scales exactly without f64 (`types/types.blood` `cmp_*` helpers). Fixes ORDER BY, MIN/MAX, equality and IN.
- NaN semantics: `sql_eq` makes NaN = NaN true; `cmp_f64_pair` orders NaN equal to NaN and after +inf (ASC NaN last, DESC NaN first); NULL ordering untouched. Added `Value.is_nan`.
- DOUBLE→FLOAT range error: finite DOUBLE rounding to f32 infinity raises Conversion out-of-range; ±inf/NaN remain valid and text→FLOAT overflow still yields inf like DuckDB.
- SUM unsigned: u64 accumulator with checked overflow (OutOfRange); `agg_return_type(.Sum, unsigned)` = `UBigInt`, `SUM(BOOLEAN)` = `HugeInt`. Fixed silent UInt→i64 truncation/drop in signed/decimal aggregate paths and UInt→Decimal cast; unsupported values now Conversion errors.

Remaining for planner/exec lanes:
- Planner must reject invalid aggregate argument types (frozen `agg_return_type` cannot fail): `sum(DATE/TIMESTAMP/TIME/VARCHAR/BLOB)` and `avg(BOOLEAN/VARCHAR)` are Binder Errors in DuckDB; `avg(DATE/TIMESTAMP)` returns TIMESTAMP and `avg(TIME)` returns TIME (our Avg still returns Double).
- Exec `numeric_order_dec`/`sql_eq_values` can delegate to `Value.compare`/`sql_eq` for all numeric pairs so mixed decimal/float and NaN-vs-decimal follow the same total order and NaN equality.
- `functions/eval.blood` `mod_impl` still uses `as_i64() ?? 0` for integers, so MOD on UInt values > i64::MAX would drop to 0 (outside the requested aggregate/types scan).
