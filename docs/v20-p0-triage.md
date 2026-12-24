# DuckDB 2.0.1 oracle switch — Phase P0 delta triage

Baseline: `b02213b` (plan only) on top of `c9ea1de` (reported then: 128/128 v0.1, 140/140 v0.2,
robustness 248/248 against DuckDB 1.4.0; see the pre-existing nondeterminism notes below).
Oracle switched to **DuckDB 2.0.1** (`~/.venvs/duckdb-2.0/bin/python`).

Harness contract now:

| Harness | Default oracle | Override |
|---|---|---|
| `tests/parity.py` | 2.0.1 venv | `DUCKDB_ORACLE=<python>`, `--duckdb-1.4` |
| `tests/parity_v02.py` | 2.0.1 venv (via `parity`) | `DUCKDB_ORACLE`, `--duckdb-1.4` |
| `tests/robustness.py` | 2.0.1 venv | `DUCKDB_ORACLE` |
| `tests/bench.py` | 2.0.1 venv | `DUCKDB_ORACLE`, `--duckdb-1.4` |

The in-process `import duckdb` shortcut is kept but gated on version equality with the chosen
oracle (`parity.oracle_duckdb_version()`): if the interpreter's `duckdb.__version__` differs, the
harness falls back to a subprocess of the chosen oracle python, so a stray 1.4.0 install can no
longer silently override the oracle. The legacy 1.4.0 path stays only as `ORACLE_1_4_PY` behind
`--duckdb-1.4`.

Oracle resolution is shared (`parity.resolve_oracle()`): `DUCKDB_ORACLE` verbatim if set, else
`ORACLE_2_0_PY` only if that path exists, else `sys.executable`; `parity.py`, `parity_v02.py`,
`robustness.py` and `bench.py` all use it. CI (`.github/workflows/build.yml`) sets
`DUCKDB_ORACLE=python3` and pins `duckdb==2.0.1`, so the same code path works on a runner without
the local venv.

Known 2.0.1 deltas are listed in `parity.KNOWN_2_0_DELTAS` (case name -> reason + backlog ref).
Against a 2.0.1 oracle and without `--strict`, matching failures print `XFAIL` and do not fail
the run (exit 0 iff every non-xfail case passes). With `--strict`, or with a non-2.0.1 oracle
(`--duckdb-1.4`), the allowance is off and any failure exits 1. `--check-duckdb` validates the
oracle itself and stays xfail-unaware (127/128 on 2.0.1, delta 1).

## Suite results (bloodduck-bin @ b02213b + P0 harness fixes, oracle 2.0.1 unless noted)

| Suite | Command | Result | Notes |
|---|---|---|---|
| v0.1 oracle validity | `python3 tests/parity.py --check-duckdb` | **127/128** (exit 1) | delta 1; oracle validity is xfail-unaware |
| v0.1 oracle validity (1.4) | `... --duckdb-1.4` | 128/128 (exit 0) | reference |
| v0.2 oracle validity | `python3 tests/parity_v02.py --check-duckdb` | 140/140 (exit 0) | |
| v0.2 oracle validity (1.4) | `... --duckdb-1.4` | 140/140 (exit 0) | reference |
| v0.1 parity | `python3 tests/parity.py` | **126/128 passed, 2 known xfail** (exit 0) | deltas 1, 2 XFAIL via `KNOWN_2_0_DELTAS` |
| v0.1 parity strict | `python3 tests/parity.py --strict` | **126/128** (exit 1) | known failures not excused |
| v0.1 parity (1.4) | `python3 tests/parity.py --duckdb-1.4` | 128/128 (exit 0) | reference; xfail allowance off |
| v0.2 parity | `python3 tests/parity_v02.py` | **139/140 passed, 1 known xfail** (exit 0) | delta 4 (`fn_date_trunc`) XFAIL; delta 3 fixed by tiebreaker |
| v0.2 parity strict | `python3 tests/parity_v02.py --strict` | **139/140** (exit 1) | known failures not excused |
| v0.2 parity (1.4) | `python3 tests/parity_v02.py --duckdb-1.4` | 140/140 (exit 0) | reference; xfail allowance off |
| robustness | `python3 tests/robustness.py` | **248/248** (exit 0) | no oracle-sensitive check changed |
| bench (50k rows) | `python3 tests/bench.py --rows 50000` | runs clean (exit 0) | q6: duckdb 0.140 s / 70.2 MB, bloodduck 0.000 s / 6.6 MB; q6_group_by: 0.140 s / 72.5 MB vs 0.000 s / 8.5 MB. Checksums still differ between engines (pre-existing float-summation/printing question, not an oracle delta) |
| sqllogictest baseline | `python3 tests/sqllogictest.py --json` | 356/573 pass (exit 0) | CI asserts `totals.pass >= 356` |

CI (`.github/workflows/build.yml` test job, `DUCKDB_ORACLE=python3`) runs `parity.py`,
`parity_v02.py`, `robustness.py`, `bench.py --rows 50000`, and `sqllogictest.py --json` with the
`>= 356` pass threshold.

Total: 4 deltas. Deltas 1, 2 and 4 are 2.0.1 behavior changes against which the existing goldens
were written on 1.4.0; delta 3 is pre-existing ROLLUP tie-order nondeterminism present in both
1.4.0 and 2.0.1 (fixed by the test-case ORDER BY tiebreaker). None are bloodduck regressions.
All 1.4.0 probes were re-checked: 1.4.0 values/errors match the delta 1/2/4 descriptions, but
1.4.0 is not deterministic for delta 3 or `fn_agg_string_agg` (see below).

## Delta 1 — `//` and `%` by zero are errors by default (was NULL)

- **DuckDB 2.0.1:** `Invalid Input Error: Division by zero in expression (1 // 0). Use TRY(...) to
  return NULL for this expression, or SET error_on_division_by_zero=false to return NULL for all
  divisions by zero.` New setting `error_on_division_by_zero` defaults to `true`.
- **DuckDB 1.4.0:** `//` and `%` by zero return NULL; the setting does not exist
  (`Catalog Error: unrecognized configuration parameter`).
- **buckdb:** returns NULL for `//`/`%` by zero (matches 1.4.0).
- **Scope:** both integer and floating `//`/`%` (`1//0`, `1%0`, `1//0.0`, `1%0.0`, `1.0//0.0`,
  `1.0 % 0.0`, `CAST(1 AS BIGINT)//CAST(0 AS BIGINT)`); constant folding **and** runtime rows
  (`SELECT x//y FROM (VALUES (1,0)) t(x,y)`). NULL operands stay NULL (`7//NULL`, `7%NULL`).
  `TRY(1//0)` / `TRY(1%0)` return NULL. Plain `/` is unchanged: `1/0` and `1.0/0` are `inf`.
- **Probe SQL (fresh connection each):**
  ```sql
  SELECT 1 // 0;                     -- 2.0.1: error | 1.4.0: NULL
  SELECT 1 % 0;                      -- 2.0.1: error | 1.4.0: NULL
  SELECT 1.0 // 0.0, 1.0 % 0.0;      -- 2.0.1: error | 1.4.0: NULL, NULL
  SELECT 1 / 0, 1.0 / 0;             -- both: inf, inf
  SELECT 7 // NULL, 7 % NULL;        -- both: NULL, NULL
  SELECT TRY(1 // 0), TRY(1 % 0);    -- both: NULL, NULL
  SELECT x // y FROM (VALUES (1,0)) t(x,y);  -- 2.0.1: error | 1.4.0: NULL
  SET error_on_division_by_zero = false;
  SELECT 1 // 0, 1 % 0;              -- 2.0.1: NULL, NULL; 1.4.0: unrecognized setting
  ```
  Output: 2.0.1 default = error; with `SET error_on_division_by_zero=false` → `[(None, None)]`.
- **Golden case affected:** `int_div_mod_by_zero_null` (`SELECT 1 // 0, 1 % 0, 7 // NULL`).
- **Proposed fix lane:** P8 settings (`error_on_division_by_zero`, default `true`) + P4/exec
  division operators (`//`, `%`) raising `Invalid Input Error: Division by zero in expression (...)`
  on zero divisor, with `TRY(...)` and the setting both suppressing to NULL. Test-case side: split
  `int_div_mod_by_zero_null` into an `error_on_division_by_zero=true` error case and a
  `SET error_on_division_by_zero=false` NULL case; keep `7 // NULL` in the NULL case.

## Delta 2 — `round(double, digits)` changed at decimal half boundaries

- **DuckDB 2.0.1:** rounds the exact binary double value, half away from zero.
- **DuckDB 1.4.0:** differs when the shortest decimal representation sits on a half boundary; the
  observed values match `round(x * 10^n) / 10^n` in f64 (where the multiply error pushes the half up).
- **buckdb:** matches 1.4.0.
- **Scope:** `DOUBLE` with a negative or positive `digits` argument; integers/`DECIMAL`/1-arg
  `round(x)` are identical in both versions (2.5 → 3, -2.5 → -3, 0.125 → 0.13, DECIMAL literals
  unchanged, `typeof` still `DOUBLE`).
- **Probe SQL:**
  ```sql
  SELECT round(CAST(2.675 AS DOUBLE), 2),   -- 2.0.1: 2.67   | 1.4.0: 2.68
         round(CAST(0.15  AS DOUBLE), 1),   -- 2.0.1: 0.1    | 1.4.0: 0.2
         round(CAST(1.115 AS DOUBLE), 2),   -- 2.0.1: 1.11   | 1.4.0: 1.12
         round(CAST(0.145 AS DOUBLE), 2),   -- both: 0.14
         round(CAST(1.255 AS DOUBLE), 2),   -- both: 1.25
         round(CAST(0.5   AS DOUBLE), 0),   -- both: 1.0 (half away from zero)
         round(CAST(2.5   AS DOUBLE), 0),   -- both: 3.0
         round(CAST(0.125 AS DOUBLE), 2);   -- both: 0.13
  ```
- **Golden case affected:** `round_with_digits` (`round(2.675::DOUBLE, 2)` → 2.67).
- **Proposed fix lane:** P4 functions/math (`round` for DOUBLE with digits): round the exact binary
  value half away from zero instead of scaling by `10^n`. Purely a golden/expected-value update on
  the oracle side otherwise; bloodduck change is small (one function) and belongs to the functions
  wave, not P0.

## Delta 3 — ROLLUP tie order on NULL group keys is nondeterministic (pre-existing, both versions)

- **DuckDB 2.0.1:** the two `(NULL, sum)` rollup rows (`(NULL, 4)` detail row and `(NULL, 15)` total
  row) come out in **either** order across fresh connections: 7/15 `[(None, 4), (None, 15)]` and
  8/15 `[(None, 15), (None, 4)]` in local probes; the old `rollup_having_sum` query failed 8/12
  full `-k rollup` runs.
- **DuckDB 1.4.0:** **also nondeterministic**, not stable: fresh-connection probes returned
  `[(None, 15), (None, 4)]` 11/15 and `[(None, 4), (None, 15)]` 4/15 (earlier doc claimed it was
  stable in every run — that was wrong). The un-tiebroken `python3 tests/parity_v02.py -k rollup
  --duckdb-1.4` failed 4/12 local full runs (review reported 9/12); the 138 vs 139 flake is
  therefore pre-existing, not introduced by 2.0.1.
- **buckdb:** deterministic `[(None, 15), (None, 4)]` (the 1.4.0 majority order).
- **Scope:** only sort ties on the rollup NULL key with `ORDER BY a NULLS LAST` and no tiebreaker.
  The query is under-specified on both DuckDB versions; 2.0.1 did not change this contract.
- **Probe SQL:**
  ```sql
  CREATE TABLE s(a VARCHAR, b VARCHAR, v INTEGER);
  INSERT INTO s VALUES ('x','p',1),('x','q',2),('y','p',3),(NULL,'q',4),('x',NULL,5);
  SELECT a, sum(v) AS s FROM s GROUP BY ROLLUP (a)
  HAVING sum(v) > 3 ORDER BY a NULLS LAST;
  -- 2.0.1: (x,8),(NULL,4),(NULL,15) or (x,8),(NULL,15),(NULL,4), varies per run
  -- 1.4.0: same two orders vary per run (both observed)
  -- with tiebreaker `ORDER BY a NULLS LAST, s`: both versions 15/15 (x,8),(NULL,4),(NULL,15)
  ```
- **Golden case affected:** `rollup_having_sum`.
- **Fix (landed in this change):** test-case only — added `, s` to that case's `ORDER BY` in
  `tests/cases_v02.py`, so the expected order is well-defined and deterministic on both oracles.
  No engine change.

## Pre-existing nondeterminism also found while re-checking 1.4.0 (`fn_agg_string_agg`)

`string_agg(DISTINCT g, '|')` returns the distinct values in hash order, which differs between
engines and across 1.4.0 runs: 1.4.0 gave `b|a` 15/20 and `a|b` 5/20, while buckdb and 2.0.1 gave
`a|b`; this made `python3 tests/parity_v02.py --duckdb-1.4` intermittently 139/140 (not a real
1.4.0 reference result). Fixed in `tests/cases_v02.py` by computing the distinct values in an
ordered subquery before aggregating, so the case is deterministic on 1.4.0, 2.0.1 and buckdb.

## Delta 4 — `date_trunc` returns TIMESTAMP in 2.0.1; DATE-producing cases returned DATE in 1.4.0

- **DuckDB 2.0.1:** `date_trunc` always returns `TIMESTAMP` (`typeof(...)` `'TIMESTAMP'` for
  `'hour'`, `'week'`, `'month'`, `'second'` on both DATE and TIMESTAMP inputs; values print as
  `2020-03-01 00:00:00`, `2020-03-09 00:00:00`).
- **DuckDB 1.4.0:** returns `DATE` when the truncation unit is date-or-coarser on a DATE input or on
  a TIMESTAMP whose truncated value is at midnight (`date_trunc('week', DATE)` and
  `date_trunc('month', TIMESTAMP)` were `DATE`, `date_trunc('hour', DATE)` and
  `date_trunc('second', TIMESTAMP)` were `TIMESTAMP`).
- **buckdb:** matches 1.4.0 — DATE input returns DATE (`2020-03-01`, `2020-03-09`), TIMESTAMP input
  returns TIMESTAMP (`2020-03-15 14:00:00`).
- **Probe SQL:**
  ```sql
  SELECT date_trunc('month', DATE '2020-03-15')                  AS mo,
         date_trunc('year',  TIMESTAMP '2020-03-15 14:35:59')    AS yr,
         date_trunc('hour',  TIMESTAMP '2020-03-15 14:35:59')    AS hr,
         date_trunc('week',  DATE '2020-03-15')                  AS wk;
  SELECT typeof(date_trunc('month', DATE '2020-03-15')),
         typeof(date_trunc('year',  TIMESTAMP '2020-03-15 14:35:59'));
  -- 2.0.1: both TIMESTAMP; values 2020-03-01 00:00:00, 2020-01-01 00:00:00, 2020-03-15 14:00:00, 2020-03-09 00:00:00
  -- 1.4.0: DATE, DATE;    values 2020-03-01, 2020-01-01, 2020-03-15 14:00:00, 2020-03-09
  ```
- **Golden case affected:** `fn_date_trunc`.
- **Proposed fix lane:** P4 functions/date-time (`date_trunc` return-type rule: always TIMESTAMP) +
  golden case re-expected for 2.0.1. Also check the CSV printer: `2020-03-01 00:00:00` must render
  for TIMESTAMP midnight values (it does elsewhere, e.g. `hr`). Until P4 lands, `fn_date_trunc` is
  an XFAIL entry in `KNOWN_2_0_DELTAS` (backlog P4 functions/date-time).

## Suggested P0 follow-up order

1. Test-case fixes with no engine change: delta 3 tiebreaker (done); delta 4 XFAIL in
   `KNOWN_2_0_DELTAS` until date_trunc returns TIMESTAMP in bloodduck; delta 1 split into
   setting=true error case and setting=false NULL case (engine setting work in P8). Remove each
   `KNOWN_2_0_DELTAS` entry when its lane lands, so `--strict` returns to clean pass.
2. Engine-side behaviour deltas, one small commit each: delta 2 (`round` DOUBLE, functions wave),
   delta 4 (`date_trunc` type rule, functions wave), delta 1 (`//`/`%` error + `error_on_division_by_zero`
   setting, P8/P4).
3. Re-run all four parity/robustness suites plus sqllogictest on 2.0.1 and record the numbers in
   PLAN.md; retire 1.4.0 from the default path (kept only behind `--duckdb-1.4` for cross-version
   diffs).
