# Review findings — types/functions/parser wave (3970a7a..4b6d732)

Reviewer verdict: **REJECT**. Gates at review: `blood check` ok; tests types 33 / parser 77 / planner 51 / exec 56 / functions 78 / storage 33 / cli 10 / bux_backend 17 / bux VM 11; parity 128/128; parity_v02 100/140; robustness 130/130. (Reviewer corrected one truth value: sum of two i64 max BIGINT values in DuckDB 1.4.0 is 18446744073709551614; buckdb matches.)

| # | Area | Finding | Status |
| --- | --- | --- | --- |
| B1 | exec/exec.blood | HugeInt arithmetic uses `as_i64() ?? 0`: `sum(x)+1` → 1 (expected 9223372036854775809); `*2`, `-1`, `//2`, `sum+sum` all wrong. | fixing (`deleg_264db028`/`deleg_e0680774`) |
| B2 | exec/exec.blood | Unary `-` on HUGEINT falls to `'-(BOOLEAN)'` Binder error (regression: sum returned BIGINT before). | fixing |
| B3 | types/types.blood | HugeInt casts to UBIGINT/DECIMAL/BOOLEAN reject valid values (`CAST(sum AS UBIGINT)` of two i64 max → out of range; DECIMAL(10,2) / BOOLEAN "cannot cast"). | fixing |
| B4 | types/types.blood | `hugeint_add_checked(MIN, MIN)` wraps to 0 instead of OutOfRange. | fixing |
| B5 | types/types.blood | `hugeint_sub_checked` fails when subtrahend is MIN even when result fits (`-5 - MIN`, `MIN - MIN`). | fixing |
| B6 | types/types.blood | Interval parsing truncates fractional units (`1.000001 seconds` → `00:00:01`; `1.000001 days` → `...00:00:00.086399` vs `.0864`) — f64 truncation. | fixing |
| B7 | types/types.blood | Interval unit overflow wraps i32 and can trap: `CAST('2147483648 days' AS INTERVAL)` traps in `format_interval` exit 101; `3000000000 days` wraps silently. | fixing |
| B8 | planner/bind.blood | GROUPING SETS / ROLLUP / CUBE parsed but ignored by binder: aggregate-only query returns 1 row instead of DuckDB's 3. | fixing (implement per spec §4 or reject cleanly) |
| B9 | parser/planner | `-9223372036854775808` (i64 min) rejected as NotImplemented BigInt literal. | fixing (bind BigInt → i64/HugeInt, unary minus fold) |
| B10 | types/types.blood | `LogicalType.Map(Null, Null).name()` → `MAP(NULL, NULL)`, DuckDB `MAP("NULL", "NULL")`. | fixing |
| B11 | types/types.blood | `LogicalType.unify` ignores Struct arms: unify(STRUCT(a INTEGER), STRUCT(a BIGINT)) → INTEGER, expected BIGINT; mismatched shapes silently return first. | fixing |

Nits (non-blocking): INTEGER→ENUM accepted (DuckDB errors); interval units quarter/century/decade/millennium/ago missing and `'+1 day'`/`'1 day +02:00:00'` accepted; `STRUCT(a DECIMAL(10,2))` spacing becomes `decimal(10, 2)`; bare grouping-set columns require parens; `list`/`array_agg` agg name unwired (functions layer has AggKind.List); composite type names unresolved in planner (next wave); `hugeint_from_f64` accepts -2^127.

Verified matching DuckDB: list/struct/map/enum/union display and NULL equality, map order-sensitive equality, interval display forms and `1 month = 30 days`, date_add clamping/leap years, sum(HUGEINT) overflow value, min/max/avg over HugeInt, list agg unit semantics, scalar function unit semantics, parser AST shapes and malformed-input safety (MAX_PARSE_DEPTH).
