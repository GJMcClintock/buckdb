# Reviewer gate findings — status

Reviewer gated commit `687a9bd` (clean `git archive HEAD` snapshot) and returned **BLOCK**.
Status re-verified against the working tree on 2026-12-23.

| # | Finding | Status |
|---|---|---|
| 1 | `blood test exec` red on HEAD (stale FIRST assertion) | FIXED (`effa1ed`; exec 28/28) |
| 2 | `pow10_i64` overflow trap on `1::DECIMAL(38,20)` | routed: types/planner lane |
| 3 | SIGSEGV stack overflow on ~900 nested parens / 2000 adds | routed: parser depth-guard lane |
| 4 | fractional seconds missing `.` in TIME/TIMESTAMP output | FIXED (`4eec6b9`) |
| 5 | `DATE - DATE` returns DATE instead of BIGINT days | FIXED (`effa1ed`; verified 365) |
| 6 | invalid calendar dates rolled over in CAST/TRY_CAST | FIXED (verified `CAST('2020-02-30' AS DATE)` errors) |
| 7 | `typeof()` used runtime tag not bound type | FIXED (`4eec6b9`) |
| 8 | SUM(BIGINT) silent i64 wrap | routed: functions lane (checked error; HUGEINT unsupported) |
| 9 | SUM(DECIMAL) accumulates in f64, returns DOUBLE | routed: functions lane (scaled i64 sum) |
| 10 | integer width/range not enforced by casts/arithmetic | routed: types (range checks) + exec lane (arith overflow by width) |
| 11 | FLOAT stored/computed as DOUBLE | routed: types (f32 rounding) + exec lane (float result rounding) |
| 12 | CAST/TRY_CAST text→number/bool differs from DuckDB | routed: types helpers + exec cast path |
| 13 | CSV blank lines rejected | routed: storage lane (currently lane-locked by .duckdb reader) |

Non-blocking items fixed here:
- `tests/parity.py` default `BLOODDUCK_BIN` now script-relative (`<repo>/bloodduck-bin`)
  instead of the absolute working-tree path; stale nulls_first docstring line removed.
- `eval_scalar_typed` wiring (reviewer's "date/time library unreachable" note) landed in `effa1ed`.

Still queued (after lane locks release): storage CSV blank-line handling (#13),
exec arithmetic width overflow / float rounding / exec-side cast text paths (#10-12),
parity.py single-column NULL CSV block parsing blind spot, LIKE backslash escape
divergence (decide: match DuckDB — drop escapes), ASCII-only case folding.
