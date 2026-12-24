# Review findings — types/functions/parser wave (3970a7a..4b6d732)

Reviewer verdict: **REJECT**. Gates at review: `blood check` ok; tests types 33 / parser 77 / planner 51 / exec 56 / functions 78 / storage 33 / cli 10 / bux_backend 17 / bux VM 11; parity 128/128; parity_v02 100/140; robustness 130/130. (Reviewer corrected one truth value: sum of two i64 max BIGINT values in DuckDB 1.4.0 is 18446744073709551614; buckdb matches.)

Status updated after the fix era (commits 4f95bf5, 89319e6, 00e25bb, d09bd9e, plus the C1–C3 delta lane in the working tree on top of d09bd9e, no commits): all B1–B11 and C1–C3 fixed. Gates after this lane: `blood check` ok; tests types 38 / functions 78 / planner 54; `blood build cli -o bloodduck-bin` ok; parity 128/128; parity_v02 ~112/140; robustness 130/130.

| # | Area | Finding | Status |
| --- | --- | --- | --- |
| B1 | exec/exec.blood | HugeInt arithmetic uses `as_i64() ?? 0`: `sum(x)+1` → 1 (expected 9223372036854775809); `*2`, `-1`, `//2`, `sum+sum` all wrong. | fixed (89319e6) |
| B2 | exec/exec.blood | Unary `-` on HUGEINT falls to `'-(BOOLEAN)'` Binder error (regression: sum returned BIGINT before). | fixed (89319e6) |
| B3 | types/types.blood | HugeInt casts to UBIGINT/DECIMAL/BOOLEAN reject valid values (`CAST(sum AS UBIGINT)` of two i64 max → out of range; DECIMAL(10,2) / BOOLEAN "cannot cast"). | fixed (00e25bb, d09bd9e) |
| B4 | types/types.blood | `hugeint_add_checked(MIN, MIN)` wraps to 0 instead of OutOfRange. | fixed (00e25bb) |
| B5 | types/types.blood | `hugeint_sub_checked` fails when subtrahend is MIN even when result fits (`-5 - MIN`, `MIN - MIN`). | fixed (00e25bb) |
| B6 | types/types.blood | Interval parsing truncates fractional units (`1.000001 seconds` → `00:00:01`; `1.000001 days` → `...00:00:00.086399` vs `.0864`) — f64 truncation. | fixed (00e25bb) |
| B7 | types/types.blood | Interval unit overflow wraps i32 and can trap: `CAST('2147483648 days' AS INTERVAL)` traps in `format_interval` exit 101; `3000000000 days` wraps silently. | fixed (00e25bb) |
| B8 | planner/bind.blood | GROUPING SETS / ROLLUP / CUBE parsed but ignored by binder: aggregate-only query returns 1 row instead of DuckDB's 3. | fixed (89319e6) |
| B9 | parser/planner | `-9223372036854775808` (i64 min) rejected as NotImplemented BigInt literal. | fixed (89319e6, binding + unary minus fold) |
| B10 | types/types.blood | `LogicalType.Map(Null, Null).name()` → `MAP(NULL, NULL)`, DuckDB `MAP("NULL", "NULL")`. | fixed (00e25bb) |
| B11 | types/types.blood | `LogicalType.unify` ignores Struct arms: unify(STRUCT(a INTEGER), STRUCT(a BIGINT)) → INTEGER, expected BIGINT; mismatched shapes silently return first. | fixed (00e25bb) |

## Delta re-gate findings

| # | Area | Finding | Status |
| --- | --- | --- | --- |
| C1 | types/types.blood | `hugeint_mod_checked` skipped quotient-overflow check for `MIN % -1`: `SELECT CAST('-170141183460469231731687303715884105728' AS HUGEINT) % (-1)` returned 0; DuckDB Out of Range `Overflow in division of ... / -1` (`Overflow in division of INT128`, matching `//`). | fixed |
| C2 | functions/eval.blood | `abs_i64` was `@overflow(wrap)`: `abs(BIGINT MIN)` returned `-9223372036854775808`; DuckDB Out of Range `Overflow on abs(-9223372036854775808)`. Also small-int `abs` MIN (`TINYINT`/`SMALLINT`/`INTEGER`) and `HUGEINT` MIN now raise OutOfRange `Overflow on abs(<value>)`. | fixed |
| C3 | planner/bind_expr.blood | Nested unary minus over an integer literal was not constant-folded: `-(-9223372036854775808)` raised Out of Range `Overflow in negation of BIGINT`; DuckDB returns HUGEINT `9223372036854775808`. `-(-(-9223372036854775808))` now BIGINT `-9223372036854775808`; `-(-9223372036854775809)` HUGEINT `9223372036854775809`; cast negation `-CAST('-9223372036854775808' AS BIGINT)` still runtime Out of Range. | fixed |

Probes matched against DuckDB 1.4.0: `abs` MIN for BIGINT/INTEGER/SMALLINT/TINYINT/HUGEINT; `-(-x)`, `-(-(-x))`, single minus, `+( -x)` values/types; `CAST('1.5'/'1.9'/'1e3'/'-2.5e2'/'1e-2' AS HUGEINT)` round half away from zero; interval days boundary `999999999` ok vs `1000000000` error `days=1000000000; must have magnitude <= 999999999`. Known residual: `-(+9223372036854775808)` is BIGINT in buckdb because the parser drops unary `+` (DuckDB types it HUGEINT); AST is indistinguishable from `-9223372036854775808` without a parser change.

Nits (non-blocking, remaining): INTEGER→ENUM accepted (DuckDB errors); `STRUCT(a DECIMAL(10,2))` spacing becomes `decimal(10, 2)`; bare grouping-set columns require parens; composite type names unresolved in planner (next wave). Decimal/exponent text cast to HUGEINT and interval `999999999` days magnitude limit fixed in this lane (the decimal/exponent fallback rounds through f64, exact to 2^53; marked with a `shortcut:` comment).

Verified matching DuckDB: list/struct/map/enum/union display and NULL equality, map order-sensitive equality, interval display forms and `1 month = 30 days`, date_add clamping/leap years, sum(HUGEINT) overflow value, min/max/avg over HugeInt, list agg unit semantics, scalar function unit semantics, parser AST shapes and malformed-input safety (MAX_PARSE_DEPTH).
