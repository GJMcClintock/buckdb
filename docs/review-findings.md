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
