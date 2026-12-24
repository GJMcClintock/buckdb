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

## Reviewer findings status (types/functions/planner lane)

Fixed in this lane (`blood check` + `blood test` green: types 20, functions 51, planner 36):

- **DECIMAL precision > 18** — `planner/bind_expr.blood` `resolve_type` now rejects `DECIMAL(p,s)` with
  `p > 18 || s > 18` with `NotImplemented: DECIMAL precision above 18 is not supported` (DuckDB accepts
  up to 38, but `Value.Decimal` stores an i64 so this is a documented limitation, not a trap).
  `types.pow10_i64` saturates at 10^18 for `scale > 18` and cannot overflow; callers validate first.
  `1::DECIMAL(38,20)` and `1::DECIMAL(38,2)` now exit 1 with the clean error (was trap 101).
- **Integer width ranges (#2)** — `types.Value.into_column_value` enforces TINYINT -128..127, SMALLINT
  -32768..32767, INTEGER -2^31..2^31-1, BIGINT i64, UTINYINT 0..255, USMALLINT 0..65535, UINTEGER
  0..4294967295, UBIGINT 0..u64max (negative → unsigned is a `.Conversion` error, matching DuckDB
  1.4.0 which rejects `(-1)::UTINYINT`; it does NOT wrap). Text/decimal/double conversions range-check
  after rounding. `planner` types integer literals > int32 as BIGINT, so `2147483648::INTEGER` fails
  cleanly (`Type BIGINT with value 2147483648 can't be cast...`).
- **Text → number/boolean casts (#4)** — `types.parse_f64_text` accepts trimmed `inf`/`-inf`/`Infinity`/
  `nan` (case-insensitive) via `std.num.parse_f64`; boolean text casts are untrimmed, case-insensitive
  `true/t/yes/y/1` and `false/f/no/n/0` (DuckDB rejects `' true '` and `'1.0'`); new
  `types.parse_i64_cast_text` accepts decimal/exponent text rounded half-away-from-zero, and
  `parse_u64_text` now accepts non-negative decimal/exponent text. `parse_i64_text` intentionally stays
  **strict integer syntax** because `storage/csv_reader.blood:30,46` uses it for CSV type inference
  (changing it would infer `"1.5"` as BigInt); `into_column_value` and exec casts use the cast helper.
  Double → integer now rounds ties-to-even in `types` (`CAST(2.5::DOUBLE AS INTEGER)` = 2) while text
  casts round half-away (`'2.5'` = 3), both matching DuckDB.
- **FLOAT as f32 (#5, types/planner side)** — `types.f32_round` rounds to f32 precision in
  `into_column_value(.Float)`; `types.format_float` prints shortest f32 round-trip text (`0.1`,
  `1.2345679`, `16777216.0`) and `format_double`/`format_float` print lowercase `nan`. Planner
  arithmetic/unify rules keep FLOAT for Float+Float / Float+Integer / Float+Decimal and widen to
  DOUBLE only when a Double is involved (`decimal_arith_type`, `Div`, `IntDiv`, `unify_types`,
  `LogicalType.unify`). `SELECT 16777216::FLOAT + 1::FLOAT` → `16777216.0`, typeof FLOAT.
- **SUM bigint overflow (#6)** — `functions/aggregate.blood` removed `@overflow(wrap)` and uses checked
  i64 addition; `AggState.step`/`finish` now return `fails { bd.types.DbError }` and overflow is an
  `OutOfRange` error (`Overflow in sum of BIGINT`) instead of silent wrap. Divergence documented:
  DuckDB 1.4.0 returns HUGEINT `9223372036854775808`; `Value` has no i128 yet.
- **SUM(decimal) precision + return type (#7)** — accumulates scaled i64 exactly in `AggState.isum`
  with checked addition, `finish` returns `Value.Decimal { value, scale }`, and
  `agg_return_type(.Sum, Decimal{w,s})` returns `Decimal { width: 18, scale: s }` (DuckDB reports
  DECIMAL(38,s); i64 storage caps width at 18 — values/format match, `typeof` differs).
  `sum(DECIMAL(18,2))` over 12345678901234.56 + 0.23 = `12345678901234.79`, negatives and all-NULL
  verified against DuckDB.
- **String arithmetic (extra reviewer finding)** — `planner/bind_expr.blood` rejects Varchar operands on
  `+ - * / // %` and unary `-` with `Binder: Could not choose a best candidate function for the
  function call "+(VARCHAR, INTEGER)"` before any Cast is inserted; queries involving `'a' + 1`,
  `'1' + 1`, `1 + '1'` now exit 1 (no trap). Comparisons / IN / BETWEEN / CASE / COALESCE still coerce
  text as before. Note DuckDB 1.4.0 literal quirk: `'1' * 2`, `'1' // 2`, `'1' % 2` actually succeed
  via implicit literal cast while VARCHAR columns error; we reject all Varchar arithmetic per the
  reviewer contract. `types.Column.get` was also hardened to check vector bounds and fall back to
  whichever vector holds the row, so a raw mismatched push can never trap (previously
  `Column.get(0)` on a 0-length vector trapped through `cli.format_csv`).
- **Checked arithmetic helpers (#3 support)** — `types.checked_add_typed` / `checked_sub_typed` /
  `checked_mul_typed` / `checked_neg_typed` / `check_arith_width` implement i64 + target-width
  (TinyInt/SmallInt/Integer) overflow as `OutOfRange`; see exec work below to wire them.

Remaining cross-lane work (not edited here):

- **exec (`exec/exec.blood`)**:
  - #3 arithmetic overflow by width: `eval_arith` (Add/Sub/Mul branch ~590-618 and Unary Neg
    ~642-659) computes in i64 and only checks i64 bounds; replace `iadd/isub/imul` with
    `bd.types.checked_add_typed/checked_sub_typed/checked_mul_typed(x, y, res_ty)?` and unary minus
    with `checked_neg_typed(x, res_ty)?` so `2147483647::INTEGER + 1` / `32767::SMALLINT + 1`
    raise `Overflow in addition of INTEGER/SMALLINT`. Also `IntDiv`/`Mod` narrow results bypass
    width checks.
  - #5 float arithmetic rounding / cast: (a) `cast_value` ~433-437 early-returns `.Decimal → ty`
    for FLOAT as raw `/ pow10` and bypasses `bd.types.f32_round`; use `f32_round` or fall through to
    `into_column_value` (makes `0.1::FLOAT = 0.1::DOUBLE` false and rounds `CAST(1.234567890123 AS FLOAT)`); (b) `cast_value_from` ~502-537 needs `from_ty is .Float && ty is .Varchar` →
    `bd.types.format_float(x)` (fixes `CAST(0.1::FLOAT AS VARCHAR)` / wide float text);
    (c) `eval_arith` Float branch / `push_typed` should `f32_round` results when `res_ty is .Float`
    (exec `push_typed` at ~830 bypasses `Column.push_value` coercion for Project/Join/Aggregate
    outputs — either call `push_value` or round/range-check before push, which also stops raw
    variant/vector mismatches).
  - #4 exec-side text→int path: `cast_value` ~444-450 tries strict `parse_i64_text` then
    `parse_f64_text`, which works for signed ints; switch to `bd.types.parse_i64_cast_text` for
    consistency and use `std.f64.round_ties_even` at ~441/449 for Double→int (currently half-away;
    DuckDB ties-to-even: `CAST(2.5::DOUBLE AS INTEGER)` = 2), plus `bd.types.int_range_ok` for
    widths. Unsigned casts delegate to `into_column_value` and are already fixed.
  - #6/#7 `run_aggregate` already propagates `?` on `step`/`finish` (updated in the concurrent exec
    edit); ensure the aggregate output column uses `Column.push_value`/handles Decimal values (exec
    `push_typed` pushes `.Decimal` into `ints`, which is fine for Decimal columns).
- **storage (`storage/csv_reader.blood:30,46`)**: keep using strict `parse_i64_text` for inference
  (do not switch to `parse_i64_cast_text`).
- **cli**: no changes required; `format_csv` / `format_box` pick up `Value.format` float/decimal
  formatting automatically (`Column.get` no longer traps on malformed column state).
- **tests**: existing golden cases are unaffected; `sum` behavior change may need a v0.2 case for
  overflow error (our engine errors where duckdb returns HUGEINT) and float display parity should be
  compared with text casts (DuckDB CSV prints `0.1`, Python fetchall widens to `0.10000000149011612`).

## Exec/storage perf lane status (2M-row lineitem Parquet, tests/bench.py --skip-generate)

Baseline before this lane (built `bloodduck-bin`, 29.7MB fixture):

```
engine     query           wall_s  peak_rss_mb    rows
duckdb     q6               0.110         77.0       1
bloodduck  q6               2.040        919.5       1
duckdb     q6_group_by      0.120         85.7       6
bloodduck  q6_group_by      2.050        925.3       6
```

After storage/exec fixes (`blood check`, `blood test` 401 pass / 11 expected bux link refusals,
`blood test storage exec types` 36/77/43, `parity.py` 128/128, `parity_v02.py` 139/140 with the
known `fn_agg_string_agg` order flake, `robustness.py` 130/130):

```
engine     query           wall_s  peak_rss_mb    rows
duckdb     q6               0.110         77.2       1
bloodduck  q6               0.160         79.6       1
duckdb     q6_group_by      0.110         84.7       6
bloodduck  q6_group_by      0.250        171.7       6
```

- Removed the per-cell `Value` matrix and row-major table build; Parquet pages decode straight into
  pre-sized `Column` vectors (plain/dict fast paths, RLE accumulator, all-valid def-level shortcut,
  V1/V2 and all existing encodings kept). Chunk data is read with `pread` (`read_exact_at`) and
  metadata uses a footer-only read; no whole-file buffer.
- `ScanFile` moves columns out of the table (no clone). Exec computes a conservative single-scan
  column mask for simple `Filter`/`Project`/`Aggregate`/`Order`/`Limit`/`Distinct` chains and
  decodes only referenced columns; joins/subqueries/windows fall back to all columns. Filter has a
  typed `column op constant` mask fast path.
- Remaining gap: query execution still materializes whole columns per operator (no streaming/batch
  pipeline); q6_group_by RSS is dominated by the two materialized string columns (~96MB) and
  filter/project still copy rows via `Column.get`/`push_value`. A planner-side projection column
  list on `ScanFile` (or streaming row groups) would remove the exec-side mask heuristic and cut
  q6_group_by further.

## 2026-12-24 — projection pushdown, streaming aggregates, parquet encoding/edge fixes

- Planner projection pushdown: `ScanFile` now carries `cols: Option<Vec<u64>>` (None = all,
  `Some([])` = count(*)); `plan_stmt` runs a full-tree `prune_stmt`/`prune_rel`/`prune_expr` pass
  covering scans, filters, projections, joins (ON + left/right needs), set ops, aggregate
  groups/args/filters, windows (args/partition/order/frame), unnest, order/limit, distinct,
  values/table functions, scalar/IN/EXISTS subqueries, CTE/view-bound rels, direct and nested
  `OuterRef`s, CTAS, `INSERT ... SELECT`, and `COPY (query)`. Exec uses `cols` first and keeps the
  old mask only as a fallback for hand-built/legacy plans (CSV ignores `cols` and still reads all).
- Streaming row-group aggregate path: `storage.ParquetSource` opens footer/schema once and
  `read_group(rg, want)` decodes one row group; `exec.run_aggregate` streams
  `ScanFile -> Filter/Project -> Aggregate` row group by row group into shared aggregate state;
  complex plans (joins/windows/set ops/etc.) keep the full-materialization fallback. `copy_cols_to`
  and `Column.slice` now skip pruned empty columns.
- Decode fast paths: all-valid PLAIN int32/int64/float/double/bool and all-valid dictionary
  text/numeric pages bulk-mark valid rows and push typed values without per-row validity checks
  (`Column.begin_valid_rows`/`push_prevalid_*`); dictionary text bit widths 1/2 unpack a byte at a
  time. No semantic change for null-containing pages (old path).
- Parquet gaps closed: DELTA_LENGTH_BYTE_ARRAY (6) and DELTA_BYTE_ARRAY (7) decoders (shared
  delta-int decoder; DELTA_BYTE_ARRAY prefix/suffix reconstruction validates UTF-8); zero-size
  dictionary/data pages accepted (no `comp == 0 || uncomp == 0` rejection); zero-row PyArrow chunks
  with `total_compressed_size == 0` return empty span; logicalType-only TIME parsed via a raw
  footer schema scan (millis converted to micros; TIME(NANOS) clean NotImplemented). Verified
  against DuckDB 1.4.0 + pyarrow fixtures: DuckDB v2 strings (enc 6), PyArrow DELTA_LENGTH and
  DELTA_BYTE_ARRAY (with nulls, 20k rows, 0 mismatches), all-null dict/nodict, zero-row, pa_time.

Bench (`tests/bench.py --skip-generate`, 3 runs, 2M rows):

```
engine     query           before (5d0df09)      after
duckdb     q6               0.10-0.11s / 76.6MB  0.11s / 77.0-77.1MB
bloodduck  q6               0.15-0.16s / 79.6MB  0.08-0.09s / 9.9-10.0MB
duckdb     q6_group_by      0.11-0.12s / 84.7MB  0.11-0.12s / 83.7-85.5MB
bloodduck  q6_group_by      0.24-0.26s / 171MB   0.12s / 15.1-15.2MB
```

q6 value unchanged (`956666.8276300031`); q6_group_by still 6 rows matching DuckDB. Gates:
`blood check` ok; `blood test` 401 pass / 11 bux link refusals; parity 128/128; parity_v02
139/140 (known DuckDB-order-flaky `fn_agg_string_agg`); robustness 130/130.

Still open: streaming only covers direct Filter/Project chains into Aggregate (LIMIT/ORDER/joins/
windows still materialize); CSV scans still read whole files; pushdown skips Update/Delete/Returning
expression subqueries; no late-materialization selection vectors (a row group's projected columns
are still fully decoded, just faster); TIME(NANOS) and logicalType-only non-TIME types unsupported.

## 2026-12-24 — reviewer-gate fixes (R1-R3)

- **R1 TIME leaf typing**: `leaf_ty` maps INT32 columns with `logicalType TIME(MILLIS)` (PyArrow
  `pa.time32('ms')`; Arrow coerces `pa.time32('s')` to milliseconds on write, so there is no
  separate seconds arrow type reaching Parquet; converted_type NONE) and `converted_type`
  TIME_MILLIS/TIME_MICROS to `.Time`; INT64 logicalType TIME millis/micros still map to `.Time`;
  the existing millis→micros conversion applies on decode. Probed DuckDB 1.4.0 + PyArrow 27.0.0:
  time32(ms) and time64(us)
  all give TIME values (`00:00:00`, `12:34:56.789`); DuckDB also converts time64(ns) to TIME, while
  our reader keeps the clean `NotImplemented` error for TIME(NANOS).
- **R2 DISTINCT + hidden ORDER BY**: `Node.Distinct` now carries `keys: Vec<u64>` (empty = all
  input columns). `order_tail` passes the visible projection indices so Project(visible+hidden) →
  Distinct dedupes only visible columns, keeping the first occurrence row (including its hidden
  order values), then Order sorts by the hidden keys and the final Project trims. Matches DuckDB
  1.4.0 probes for ASC/DESC, NULLS FIRST/LAST, `ORDER BY a+1`, LIMIT, and ties (DuckDB tie order on
  hidden keys is unspecified; first-occurrence dedupe is what its VALUES agree on).
- **R3 malformed V2/DELTA traps**: Thrift page-header parser rejects negative counts/sizes and
  bounds binary skips; `decode_data_page` checks `def_len <= body.len()/hdr.uncomp` and
  `num_nulls <= nv`; RLE/bit-packed/delta/plain/byte-array paths use bounds-first arithmetic
  (`count > len/N`, `groups > (len-pos)/bit_width`, no `pos + n`) so crafted headers return clean
  `DbError.InvalidInput`; `decode_delta_byte_array` reconstructs prefixes on a `Vec<u8>` and
  validates UTF-8 on output (no `str` slice utf8 trap). `tests/robustness.py` adds three targeted
  mutated-V2 header cases (`uncompressed_page_size` 0 and 1, `num_nulls > num_values`) asserting
  clean `Error:` exits (no trap).
- **Fixtures** (`tests/fixtures/`, generated deterministically with PyArrow 27.0.0 from
  `/home/garrett/workspace/goose/.venv-gt/bin/python`):
  - `time32_ms.parquet` — `pa.array([0, 45296789, None], pa.time32('ms'))` (INT32 logicalType
    TIME(MILLIS), converted_type NONE).
  - `time64_us.parquet` — `pa.array([0, 45296789000, None], pa.time64('us'))`.
  - `time64_ns.parquet` — `pa.array([0, 45296789000000, None], pa.time64('ns'))` (clean
    NotImplemented).
  - `v2_delta.parquet` — 7-row strings `dl=["alpha","alphabet","alpine",None,"beta","betamax",""]`,
    `db=["x","xy","xyz",None,"q","qq","apple"]`, written with `use_dictionary=False`,
    `compression="NONE"`, `data_page_version="2.0"`,
    `column_encoding={"dl":"DELTA_LENGTH_BYTE_ARRAY","db":"DELTA_BYTE_ARRAY"}`.
  - `all_null.parquet` — `a=[1,2,3] INT64`, `s=[None,None,None] string`,
    `n=[None,None,None] INT32`.
  - `zero_rows.parquet` — schema `id INT32, name string`, 0 rows.
  - Regression tests: storage 36→40 (TIME millis/micros, TIME(NANOS) error, delta byte arrays,
    all-null + zero-row); exec 77→78 (DISTINCT hidden ORDER BY incl. DESC/NULLS FIRST/expr/LIMIT).
  - Robustness 130→133. Gates: check ok; 406 package tests pass + 11 expected bux native-link
    refusals; bux VM 11; parity 128/128; parity_v02 139/140 (known flake `fn_agg_string_agg`);
    bench q6 0.08s/10MB, q6_group_by 0.12s/15MB unchanged.
- **R3 follow-up huge page/chunk counts**: page header `num_values` is validated against remaining
  chunk values and `parquet.MAX_PAGE_VALUES`, dictionary page counts against chunk total, page
  sizes against `MAX_PAGE_BYTES` (incl. Snappy declared length), and footer row-group/chunk
  counts against `MAX_RG_ROWS` with row-count consistency; all `Vec.with_capacity`/column
  preallocations from header/footer counts are capped (`ALLOC_HEAD`/file length) and grow.
  Robustness adds the 6 new fixtures to mutation smoke (42 mutations) and targeted huge
  `num_values` V2 header mutations (`nv+1`, `1e12`), 133→177 checks.
- **R4 temporal boundary formatting/validation (F1-F3)**: `format_timestamp` /
  `civil_days_from_timestamp` now floor-divide via truncating `/` + `%` remainder adjustment
  (no `micros - day_us + 1` or `days * day_us` overflow at i64 microsecond bounds); duplicated
  format helpers in `exec/exec.blood` removed in favor of `bd.types.format_*`. `format_date`
  zero-pads years < 1000 (`0001-01-01`, `0999-12-31`; >= 1000 unchanged; i32 date bounds safe);
  `format_time` renders the 24:00:00 endpoint. `TIME` is validated to
  0..=86_400_000_000 micros at `into_column_value` and parquet scans
  (`Column.validate_temporal`, both scan paths), rejecting negative/out-of-day values cleanly;
  `TIMESTAMP` validates DuckDB's finite range `[-9223372022400000000, 9223372036854775806]`
  with Conversion Error `Date out of range in timestamp conversion` (matches DuckDB probe on
  `ts_ms_neg_boundary`); `parse_time_micros` accepts `24:00:00` and rejects `24:00:01`.
  DuckDB probes: `0001-01-01`/`0999-12-31` zero-padded, ts_ms/ts_us min0001 render year 1,
  TIME negative/out-of-day errors (DuckDB internal errors; we return clean Conversion Error),
  TIME '24:00:00' accepted/displayed. New fixtures: `ts_ms_min0001.parquet`,
  `ts_us_min0001.parquet`, `date_low_year.parquet` (clean, added to mutation smoke),
  `ts_ms_neg_boundary.parquet`, `convonly_tsms_neg_boundary.parquet`, `time_ms_min.parquet`,
  `time_ms_max.parquet`, `convonly_time64ms_neg_boundary.parquet` (targeted clean-error checks).
  Tests: types 43→45, exec 78→79 (124 combined); robustness 188→219. Gates: check ok; full
  `blood test` 410 pass + 11 expected bux native-link refusals; parity 128/128; parity_v02
  138/140 (known order-flaky string_agg/rollup); bench q6 0.09s/9.9MB, q6_group_by
  0.12s/15.1MB unchanged.
- **R4 follow-up temporal cast traps**: `cast_value_from` DATE→TIMESTAMP guards date days
  ±106_751_991 before multiply (clean Conversion Error for out-of-timestamp dates; DuckDB
  probes reject `CAST('5881580-07-11' AS DATE)` at date parse and date range is i32 days
  `[-2147483646, 2147483646]`, enforced in `parse_date_days`); TIMESTAMP→TIME uses overflow-safe floor
  remainder (matches DuckDB `-1`→23:59:59.999999, `-9223372036854775000`→19:59:05.225, i64
  min→19:59:05.224192); `parse_timestamp_micros` bounds checked (year 300000 clean Conversion
  Error; `294247-01-10 04:00:54.775806` max accepted, `.775807` rejected); `parse_time_micros`
  rejects `+`/`-` signs and accepts trailing dot. Fixture `date_bounds.parquet` (date32 INT32
  min/max) added to mutation smoke with targeted cast-to-timestamp error. Tests: exec 79→80
  (125 combined with types 45), robustness 219→238; gates: check ok, 411 pass + 11 refusals,
  parity 128/128, v02 138/140 (known order-flaky), bench q6 0.09s/9.9MB, q6_group_by
  0.13s/15.0MB unchanged.

## 2026-12-24 — temporal re-gate fixes (Y1/Y2 + nits)

- **Y1 timestamp max-day overflow**: `parse_timestamp_micros` computes `base = days *
  day_us` then compares `us` against the remaining headroom (`MAX - us`) before adding, so
  `294247-01-10 05:00:00` / `TIMESTAMP '294247-01-10 12:00:00'` return clean Conversion
  errors instead of `integer_overflow` traps; `.775806` still accepted, `.775807` rejected.
- **Y2 negative-year DATE/TIMESTAMP + exact bounds**: `parse_date_days` accepts a leading
  `-` year prefix (no padding requirement, e.g. `1-01-01`, `0001-01-01`, `-0001-01-01`),
  and enforces DuckDB's i32 day range `[-2147483646, 2147483646]` (one step tighter than
  before). DATE `-5877641-06-25`..`5881580-07-10` and TIMESTAMP `-290308-12-22 00:00:00`
  min / `294247-01-10 04:00:54.775806` max match DuckDB probes.
- **Nits**: `make_date` validates the same day range; `make_timestamp(bigint)` validates
  DuckDB's finite micros range with its messages, and the 6-arg form checks timestamp range
  (plus h<=24/mi<=59/sec<=60). `parse_time_micros` strips trailing timezone/offset suffixes
  (`+02:00`, `Z`, etc.) without adjusting the value, matching `CAST('12:00:00+02:00' AS
  TIME)` = `12:00:00`, while rejecting leading signs (`-00:00:01`, `+01:00:00`).
- Tests: exec temporal boundary test extended (clean max-day overflow, negative-year
  min/max, one-step outside, timezone suffix); functions tests cover make_date/
  make_timestamp bounds; robustness 238→248. Gates: `blood check` ok; full `blood test`
  411 pass + 11 expected bux link refusals; parity 128/128; parity_v02 138/140 (known
  order-flaky `fn_agg_string_agg`); robustness 248/248; bench q6 0.09s/9.9MB,
  q6_group_by 0.12s/15.0MB unchanged.
