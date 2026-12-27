# bloodduck — DuckDB-compatible analytical engine in Blood

Goal: a 1:1 reimplementation of DuckDB's SQL engine in the Blood language, built to be
faster and leaner in memory than DuckDB. This file is the parity ledger; INTERFACES.md is
the subagent contract.

Layout (workspace members, see workspace.blood):

| package | namespace | owns |
|---|---|---|
| types | bd.types | LogicalType, Value, Schema, columnar Column/Batch/Table, Catalog, DbError + DuckDB display/parse helpers |
| parser | bd.parser | lexer + recursive-descent parser -> AST (ast.blood frozen) |
| functions | bd.functions | scalar function registry/eval, like_match, aggregate states |
| planner | bd.plan | binder: SQL AST -> bound Rel/Expr plan (plan.blood frozen) |
| exec | bd.exec | executor: Rel -> columnar Batch, DDL/DML on Catalog |
| storage | bd.storage | CSV + Parquet readers -> Table |
| cli | bd.cli | bloodduck binary: -c SQL, REPL, box/CSV output |

## Parity ledger (v0.1)

In scope (must):
- Types: flat DuckDB types, DECIMAL(p,s), DATE/TIME/TIMESTAMP, BLOB.
- SQL: SELECT (projection, WHERE, GROUP BY/HAVING, ORDER BY, LIMIT/OFFSET, DISTINCT),
  INNER/LEFT/RIGHT/FULL/CROSS joins, CTEs, UNION [ALL]/INTERSECT/EXCEPT, VALUES, CASE,
  CAST/TRY_CAST, BETWEEN, LIKE/ILIKE, IN (list), IS [NOT] NULL.
- Scalar functions (see INTERFACES.md list) and aggregates COUNT/SUM/AVG/MIN/MAX/FIRST
  with DISTINCT and FILTER (WHERE ...).
- DDL/DML: CREATE TABLE [IF NOT EXISTS], CREATE TABLE AS, DROP TABLE, INSERT (VALUES/SELECT).
- Persistence: read_csv, read_parquet table functions (PLAIN + dictionary, uncompressed/snappy/zstd/gzip, flat columns).
- DuckDB semantics: three-valued logic, `/` = DOUBLE, `//` integer division, `%`, div-by-zero = NULL,
  NULL sorts last ASC / first DESC, booleans print true/false, `||` concat.

Out of scope for v0.1 (documented, not hidden):
- Compression codecs in a native file format, WAL, MVCC, indexes (ART), ALTER/UPDATE/DELETE,
  window functions, PIVOT, ATTACH, extensions, prepared statements, `.duckdb` file-format
  read/write interop (goose in Rust covers the native format; bloodduck starts as an
  in-memory engine over CSV/Parquet), scalar/IN subqueries, recursive CTEs.

## v0.2 — beyond goose (explicitly more than the Rust v0.1 ledger)

Ordered by parity value; none of this is in goose's v0.1:

1. Subqueries: uncorrelated scalar subqueries, IN/NOT IN (subquery), EXISTS/NOT EXISTS,
   correlated EXISTS/IN lowered to Semi/Anti joins.
2. DML completeness: UPDATE, DELETE, TRUNCATE, ALTER TABLE ADD/DROP/RENAME COLUMN; CREATE VIEW.
3. Joins: USING (...), NATURAL JOIN; join reordering not required.
4. Window functions: ROW_NUMBER, RANK, DENSE_RANK, NTILE, LAG/LEAD, FIRST_VALUE/LAST_VALUE,
   SUM/AVG/COUNT/MIN/MAX OVER (PARTITION BY ... ORDER BY ... ROWS/RANGE ...), QUALIFY.
5. GROUPING SETS / ROLLUP / CUBE, GROUPING().
6. Type system v2: LIST, STRUCT, MAP, UNION, ENUM, INTERVAL arithmetic, HUGEINT (i128),
   DECIMAL arithmetic that stays decimal.
7. Function library v2: date/time (year, month, day, hour, minute, second, dayofweek,
   dayofyear, week, quarter, date_part/extract, date_trunc, strftime, strptime, epoch,
   make_date/make_timestamp, date_diff, date_add/date_sub, current_date/current_timestamp),
   regexp_matches/regexp_replace, string_agg, list, count_if, bool_and/or, arg_min/arg_max,
   stddev/variance family, median/quantile, generate_series/range table functions.
8. Storage v2: Parquet writer (`COPY ... TO 'x.parquet'`), CSV writer (`COPY ... TO 'x.csv'`),
   extra Parquet encodings (DELTA_BINARY_PACKED, BYTE_STREAM_SPLIT, LZ4), DECIMAL/INT96/FIXED_LEN,
   nested (LIST/STRUCT) reading, row-group stats pruning + column pruning on scans.
9. `.duckdb` file-format interop: read DuckDB database files (goose only sniffed them).
10. Performance: vectorized (batch/selection-vector) expression evaluation, typed column kernels,
    hash join, hash aggregate, streaming Parquet row groups, memory reuse — measured with
    `tests/bench.py` against duckdb 1.4.0 for wall time and peak RSS (goal: faster and leaner).
11. CLI dot commands (`.tables`, `.schema`, `.mode csv`, `.read file`, `.timer`).

Sequencing: correctness features (1-4) land with parity cases each; types/function/storage
extensions only help once planner/exec know them; performance work after the parity gate passes.

## Testing contract

- Every package: `blood test <pkg>` green, `blood check <pkg>` green.
- Golden SQL parity suite: `tests/parity.py` runs cases against duckdb-python 1.4.0
  (`/home/garrett/workspace/goose/.venv-gt/bin/python`) and `bloodduck --csv`, compares values.
- Benchmark: `tests/bench.py` (lineitem-like Parquet, filter+aggregate), reports wall time and
  peak RSS for duckdb vs bloodduck.
- Microbench: `tests/perf_wave2.py` (six range() workloads: sum, count, GROUP BY, range join,
  ORDER BY DESC LIMIT, UNNEST of 1M rows; threads=1/8, 3 interleaved reps, median wall, peak
  RSS, data-row checksum; `--oracle` compares exact checksums against the DuckDB CLI).

## Performance wave 2

Prep landed (no engine edits): `tests/perf_wave2.py` + `docs/perf-wave2-plan.md`. Baseline at
`921061e` (3 reps, median wall s, t1/t8): sum 0.15/0.05 (oracle 0.14/0.13), count 0.09/0.03
(0.09/0.08), group_mod7 1.64/0.35 (0.23/0.25), range_join 1.89/1.86 (0.49/0.53),
order_desc_limit 0.20/0.18 (0.29/0.27), unnest_1m 2.95/3.81 (0.63/0.45); checksums identical
to oracle. Slices, file ownership and targets (docs/perf-wave2-plan.md): A parallel hash
aggregate over morsels (exec/aggregate.blood, exec/pipeline.blood); B parallel sort + top-N
(exec/exec.blood); C parallel partitioned hash join (exec/exec.blood, exec/parallel.blood);
D vectorized/parallel UNNEST + per-row predicate eval (exec/vector.blood, exec/exec.blood);
E in-memory table morsels (exec/pipeline.blood, exec/exec.blood); F streaming huge ranges +
parallel range below 1 GiB + worker partial spill (exec/parallel.blood, exec/pipeline.blood).
Order A → B → C → D → E → F; gate at each land: `tests/perf_wave2.py --oracle` exit 0
(checksums/rows identical t1/t8 vs oracle), determinism with preserve_insertion_order, RSS
≤ oracle at t8, `blood check` + parity/robustness/sqllogictest/bench unchanged.

## Status log

- 2026-12-23: skeleton + types package (11 tests green) + frozen AST/plan/API contracts.
- 2026-12-23: v0.1 packages built by lanes; 114-case duckdb parity harness + bench script;
  v0.2 ledger opened (beyond goose).
- 2026-12-23/24: parity suite at 128/128 (added 14 temporal/numeric coercion cases);
  functions v2 date/time library + eval_scalar_typed wired; storage v2 writers/extensions;
  decimal semantics; FIRST matches DuckDB; parser depth guard; CLI dot commands.
- 2026-12-23/24: reviewer gate BLOCK findings routed and fixed (types/functions/planner/parser/
  storage/exec): DECIMAL>18 error, width ranges, cast text, f32 FLOAT, SUM checked/decimal,
  Varchar-arith binder, CSV blank lines, deep-nesting guard. tests/robustness.py 130/130.
- 2026-12-23/24: .duckdb reader in storage (uncompressed/constant segments; duckdb 1.4/1.5
  fixtures) + docs/duckdb-interop.md. Storage 33 tests.
- 2026-12-23/24: exec perf: hash joins, ORDER BY key precompute, vectorized filters
  (q6 @500k rows: 0.80s -> 0.44s vs duckdb 0.10s; RSS floor ~232MB from parquet read).
- 2026-12-23/24: Wave A plan-IR design written (docs/plan-v02-design.md); implementation next.
- Test counts now: types 20, parser 57, functions 51, storage 33, planner 36, exec 31(+), cli 10.
- v0.2 golden suite: tests/parity_v02.py (140 duckdb-verified cases; 19/140 baseline before Wave A).
- 2026-12-24: v0.2 feature parity complete — parity.py 128/128, parity_v02.py 138-140/140
  (only DuckDB-order-flaky fn_agg_string_agg / rollup_having_sum), robustness 130/130.
  Four reviewer-gated fix rounds (docs/review-findings-4.md, docs/review-findings-5.md + delta rounds).
- 2026-12-24: perf rewrite (5d0df09) — typed Column page decode, footer-only metadata,
  projected scan, column mask, typed compare filter: bench 2M rows q6 2.04s/920MB -> 0.16s/80MB (duckdb 0.11s/76MB), q6_group_by 2.05s/925MB -> 0.26s/171MB (duckdb 0.12s/85MB);
  reviewer APPROVE. Still open: streaming row-group pipeline, planner projection pushdown,
  DELTA_LENGTH_BYTE_ARRAY / DELTA_BYTE_ARRAY decoding.
- 2026-12-24: projection pushdown (`ScanFile.cols`, whole-plan needs incl. joins/subqueries/CTEs/
  set ops/windows/grouping sets/ORDER/HAVING/QUALIFY/DISTINCT/CASE/OuterRefs/CTAS/INSERT-SELECT/
  COPY/views) + streaming row-group ScanFile->Filter/Project->Aggregate pipeline + fused all-valid
  dict/plain decode fast paths + Parquet DELTA_LENGTH_BYTE_ARRAY/DELTA_BYTE_ARRAY, zero-size
  dictionary pages, zero-row chunks, logicalType-only TIME. Bench 3 runs: duckdb q6 0.11s/77MB,
  bloodduck q6 0.08-0.09s/10MB; duckdb q6_group_by 0.11-0.12s/84-85MB, bloodduck q6_group_by
  0.12s/15MB; q6 value 956666.8276300031, group_by 6 rows match duckdb. Gates: check ok, tests
  401 pass + 11 refusals, parity 128/128, v02 139/140 (known flaky string_agg), robustness
  130/130. Remaining: streaming limited to direct Filter/Project->Aggregate, no CSV streaming,
  no selection-vector late materialization, Update/Delete/Returning pushdown not traversed,
  TIME(NANOS)/logicalType-only non-TIME types.
- Test counts now: types 43, parser 79, planner 61, exec 78, functions 78, storage 40, cli 10,
  bux_backend 17, bux VM 11 (406 package tests).
- 2026-12-24: reviewer-gate fixes (R1-R3). `leaf_ty` now maps INT32 logicalType TIME(MILLIS) /
  converted TIME_MILLIS/TIME_MICROS (and INT64 logicalType TIME millis/micros) to TIME with the
  existing millis->micros conversion; TIME(NANOS) stays clean NotImplemented. DuckDB 1.4.0 probes:
  PyArrow time32(ms) and time64(us) return TIME 00:00:00 / 12:34:56.789 (Arrow coerces
  time32('s') to ms on write); PyArrow time64(ns) also
  returns TIME in DuckDB, we keep NotImplemented. `Node.Distinct` gained visible key columns
  (`keys`); `order_tail` dedupes the projected visible columns keeping the first row's hidden ORDER
  BY values before sorting, matching DuckDB (`SELECT DISTINCT s ... ORDER BY a` probes incl.
  DESC/NULLS FIRST/expressions/LIMIT and hidden-key ties: first occurrence wins, ties unspecified).
  V2 page-header arithmetic is bounded (def_len <= body/uncomp, num_nulls <= nv, non-negative
  thrift counts, safe varint/binary skips), RLE/bit-packed/delta/plain count bounds no longer
  overflow, and DELTA_BYTE_ARRAY prefix reconstruction works on bytes (UTF-8 validated on output).
  Robustness adds 3 targeted mutated-V2 page-header cases (uncompressed_page_size 0/1 and
  num_nulls > num_values) asserting clean `Error:` exits. Fixtures added: `time32_ms.parquet`,
  `time64_us.parquet`, `time64_ns.parquet`, `v2_delta.parquet`, `all_null.parquet`,
  `zero_rows.parquet` (all generated with PyArrow 27.0.0 via
  `/home/garrett/workspace/goose/.venv-gt/bin/python`; `v2_delta.parquet` uses
  `data_page_version="2.0"`, `use_dictionary=False`, `compression="NONE"`,
  `column_encoding={"dl": "DELTA_LENGTH_BYTE_ARRAY", "db": "DELTA_BYTE_ARRAY"}`; robustness
  targeted mutations patch the checked-in `v2.parquet` header). Gates: check ok, 406 pass + 11
  refusals, bux VM 11, parity 128/128,
  v02 139/140, robustness 133/133; bench q6 0.08-0.09s/10MB, q6_group_by 0.12s/15MB.
- 2026-12-24: R3 follow-up: untrusted Parquet page/chunk value counts bounded before allocation
  (page nv vs remaining chunk values and MAX_PAGE_VALUES, dictionary nv vs chunk nv, page sizes
  vs MAX_PAGE_BYTES incl. Snappy length, footer row-group/chunk counts vs MAX_RG_ROWS and row
  total consistency); Vec/Column preallocations capped by ALLOC_HEAD/file length and grow.
  Robustness adds 6 fixture mutation sets + targeted huge page num_values mutations (133→177).
- 2026-12-24: R4 temporal boundary formatting/validation (F1-F3). `format_timestamp` /
  `civil_days_from_timestamp` floor-divide with truncating `/` + `%` adjustment (no
  `micros - day_us + 1` or `days * day_us` overflow); `exec` duplicates removed and now calls
  `bd.types.format_time` / `format_timestamp`; `format_date` zero-pads years < 1000 (probe:
  DuckDB `0001-01-01`, `0999-12-31`, `10000-01-01`; i32 date min/max safe); `format_time`
  accepts 24:00:00 endpoint. `TIME` range 0..=86_400_000_000 micros validated at
  `into_column_value` + parquet scan (`Column.validate_temporal` in both scan paths), rejecting
  negative/out-of-day (INT32 min, INT32 max, converted-only) with clean Conversion Error;
  `TIMESTAMP` range `[-9223372022400000000, 9223372036854775806]` validated at the same boundary
  returning `Conversion Error: Date out of range in timestamp conversion` for
  ts_ms_neg_boundary (probe matches DuckDB 1.4.0; DuckDB rejects boundary with that text).
  `parse_time_micros` accepts `24:00:00` and rejects `24:00:01`. New fixtures:
  `ts_ms_min0001.parquet`, `ts_us_min0001.parquet`, `date_low_year.parquet` (added to
  mutation smoke), `ts_ms_neg_boundary.parquet`, `convonly_tsms_neg_boundary.parquet`,
  `time_ms_min.parquet`, `time_ms_max.parquet`, `convonly_time64ms_neg_boundary.parquet`
  (targeted error checks). Types 43→45, exec 78→79; robustness 188→219; gates: check ok,
  410 pass + 11 refusals, parity 128/128, v02 138/140 (known order-flaky), bench unchanged
  (q6 0.09s/9.9MB, q6_group_by 0.12s/15.1MB). Storage note: direct `read_parquet` API still
  returns raw out-of-range TIME/TIMESTAMP ints; SQL scans and column pushes validate.
- 2026-12-24: R4 follow-up temporal cast overflow traps. `cast_value_from` DATE→TIMESTAMP checks
  days within ±106_751_991 before multiply and returns clean `Conversion Error: Date out of range
  in timestamp conversion` (probe: DuckDB rejects CAST('5881580-07-11' AS DATE) at DATE parse,
  DATE range is i32 days excluding min/max; `parse_date_days` now enforces it). TIMESTAMP→TIME
  uses floor remainder `x % day_us` + negative adjustment matching DuckDB probes (`-1` / `-1
  day - 1 us` → `23:59:59.999999`, `-9223372036854775000` → `19:59:05.225`, i64 min →
  `19:59:05.224192`, finite min → `00:00:00`); TIMESTAMP→DATE unchanged floor-divide. Checked
  `parse_timestamp_micros` days product/add range (year 300000 literal/cast clean Conversion
  Error instead of trap; `294247-01-10 04:00:54.775806` accepted, `.775807` rejected).
  `parse_time_micros` rejects `-`/`+` signs (DuckDB rejects `-00:00:01`, `+01:00:00`) and
  accepts trailing dot `00:00:00.`. New fixture `date_bounds.parquet` (date32 INT32 min/max,
  445 bytes) added to mutation smoke + targeted cast-to-timestamp error case; tests exec
  79→80 (125 with types 45), robustness 219→238; gates: check ok, 411 pass + 11 refusals,
  parity 128/128, v02 138/140 (known order-flaky), bench q6 0.09s/9.9MB, q6_group_by
  0.13s/15.0MB unchanged.
