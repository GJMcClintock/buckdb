# Review findings — commit 3f8e884 (window functions + function library)

Reviewer verdict: **BLOCK**. Gates at review time: parity 128/128, parity_v02 89/140 (win 25/25), robustness 130/130, `blood check` ok, tests parser 67 / planner 49 / exec 56 / functions 61 / bux_backend 17.

All checks are reproduced against DuckDB 1.4.0.

| # | Severity | Area | Finding | Status |
| --- | --- | --- | --- | --- |
| F1 | blocking | functions/datetime.blood, functions/scalar.blood, planner/bind_expr.blood | `date_trunc('year', TIMESTAMP '2020-03-15 14:35:59')` → `1970-01-01 00:00:00.018262` (expected DATE `2020-01-01`); `date_trunc('hour', DATE '2020-03-15')` garbage (expected TIMESTAMP). `scalar_return_type_lit` never called by the binder. | fixing (`deleg_13a25824`) |
| F2 | blocking | exec/exec.blood | RANGE offset bounds convert ORDER BY key and offset to f64: `x = 9007199254740992, 9007199254740994`, `sum(x) OVER (ORDER BY x RANGE BETWEEN 1 PRECEDING AND CURRENT ROW)` → 18014398509481986 on row 2 (expected 9007199254740994). | fixing |
| F3 | blocking | functions/regex.blood | Backtracking matcher hangs on `regexp_matches('aaaaaaaaaaaaaaaaaaaaaaaab','(a+)+$')` (DuckDB false instantly); same `((a)*)*$`, `(a*)*b`. | fixing |
| F4 | blocking | functions/regex.blood | Negated shorthands in classes treated as positive: `regexp_matches('5','[\D]')` true (expected false); `[\W]`, `[\S]` same. | fixing |
| F5 | blocking | parser/planner/exec | Invalid frames accepted silently: `ROWS BETWEEN 1 FOLLOWING AND 1 PRECEDING`, UNDOUNDED FOLLOWING start, `ROWS BETWEEN CURRENT ROW AND 2 PRECEDING`; multi-key RANGE and RANGE without ORDER BY; `RANGE BETWEEN -1 PRECEDING ...`; RANGE offset on VARCHAR key. Must error like DuckDB. | fixing |
| F6 | blocking | exec/exec.blood | lag/lead/ntile args evaluated once against empty input columns: `lag(b, a) OVER (ORDER BY a,b)` → column index out of range; `lag(x, NULL)` and `ntile(NULL)` error instead of returning NULL rows. | fixing |
| F7 | blocking | planner/bind_expr.blood, functions/aggregate.blood, exec | New aggregates unreachable: `is_agg_name` and window whitelist not extended; two-arg aggregate plumbing (`step_pair`) unwired. count_if, bool_and/or, arg_min/max, stddev*, variance*, median, quantile_*, string_agg all fail through SQL. | fixing |
| F8 | blocking | functions/datetime.blood + types Interval runtime | `date_add(DATE '2020-01-01', INTERVAL '1 day')` → Conversion Error (expected `2020-01-02 00:00:00`); Value has no interval runtime. | open (after types wave) |
| N1 | nit | functions/regex.blood | Unknown regex options ignored: `regexp_matches('abc','a','x')` true; DuckDB errors `Unrecognized Regex option x`. | fixing if cheap |
| N2 | nit | parser/planner | QUALIFY without any window function accepted (DuckDB rejects: "at least one window function must appear..."). Named windows and `count(DISTINCT x) OVER ()` unsupported (feature gaps). | open |
| N3 | nit | bux_backend/backend_tests.blood | No test exercises the new `Window` arm of `explain`. | open |

Gap spec `docs/v02-gap-spec.md` spot-checked (18 claims: decimal widths, container equality, enum/union errors, interval format, grouping-sets rows/rollup tie order, COPY defaults/bytes, table-function bounds, `ddl_alter_drop_col` CSV harness bug) — all matched DuckDB; no blocking errors.
