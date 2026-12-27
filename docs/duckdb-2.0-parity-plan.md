# duckdb 2.0 parity closeout plan

Status: **P0 landed (`docs/v20-p0-*.md`, oracle 2.0.1 + all harnesses + sqllogictest baseline);
P1–P9 plan only — nothing later in this document is implemented yet.**
Baseline: `origin/main` @ `c9ea1de` (v0.2 feature parity against DuckDB **1.4.0**: 128/128
v0.1 golden cases, 140/140 v0.2 golden cases, 411 package tests, robustness 248/248,
bench q6 0.09 s / 10 MB vs DuckDB 0.11 s / 77 MB).
Target: **DuckDB 2.0.1** (`~/.venvs/duckdb-2.0/bin/python`; the old 1.4.0 oracle stays at
`~/workspace/goose/.venv-gt/bin/python` only until the Phase 0 switch is done).

Companion appendices (durable copies of the 2026-12-24 audits; this plan summarizes them):

- [docs/audits/duckdb-2.0-missing-functions.md](audits/duckdb-2.0-missing-functions.md) — complete categorized list of all 1,019 missing function names, per-type counts, catalog diff 1.4 → 2.0, wave proposal.
- [docs/audits/duckdb-2.0-missing-engine.md](audits/duckdb-2.0-missing-engine.md) — full engine/systems gap inventory: statements, grammar, types, catalog, storage, execution, CLI, extensions, buckdb constraints, code refs, sizes.

Sizes used throughout: **S** ≤ ~1 day narrow slice; **M** a few days / one subsystem;
**L** 1–2 weeks / cross-package; **XL** multi-week architectural.

---

## 1. Where we stand vs DuckDB 2.0.1 (measured)

Catalog figures from `duckdb_functions()` / `duckdb_types()` / `duckdb_settings()` /
`duckdb_extensions()` / `duckdb_keywords()` / `duckdb_optimizers()`.

| Surface | DuckDB 2.0.1 | buckdb today | Gap |
|---|---:|---|---|
| Function catalog | 2,011 signature rows, **1,166 unique names**, 7 types | 154 declared names (147 match by name) | **1,019 unique names / 1,582 rows missing** |
| — core user-facing names | — | — | 656 (619 excluding pragma) |
| — special buckets | — | — | 282 collations, 32 internal `__*`, 49 metadata/introspection, 37 pragma/settings |
| — new in 2.0 | +275 names / −9 removed | 15 already implemented | 260 new names missing (94 user-facing + 153 collation + 13 internal) |
| Types | 85 type names, **41 logical types** | 25 `LogicalType` variants | 16 logical types + aliases missing (TIMESTAMPTZ/TIMETZ/NS, UHUGEINT, JSON, BIT, VARIANT, GEOMETRY, ARRAY, TUPLE, TYPE, BIGNUM, DECIMAL true 128-bit) |
| Settings | 167 | none (no settings system) | 167 |
| Extensions | 32 (default-linked: core_functions, icu, json, parquet) | none (no extension model) | static-registry + columnar/parquet/json/icu baseline |
| Keywords | 508 | subset lexer | grammar-dependent |
| Optimizer passes | 46 (`duckdb_optimizers()`) | projection pruning only | statistics, join order, filter pushdown, CSE, CTE, etc. |
| SQL statements | full DDL/DML/txn/COPY/attach/prepare/explain/show/pragma/… | 15 `Stmt` kinds | ~40 statement classes |
| Types of storage | `.duckdb` v2 (header version **999**) read+write, CSV/Parquet/JSON/Arrow/… | `.duckdb` v1 uncompressed reader only, flat CSV/Parquet read+write | full format/IO matrix |
| Execution | vectorized, multi-threaded, out-of-core, 2.0 morsel/async IO | single-threaded, row-at-a-time expression eval, full materialization except Filter/Project→Agg | new runtime model |
| Transactions / durability | WAL, MVCC, checkpoint, crash recovery | none | whole subsystem |
| CLI/protocol | ~48 dot commands, 20 output modes, Quack server, extension loading | 7 dot commands, box/csv output | CLI + server + registry |

Current parity claim is therefore **"100% of the 268-case v0.2 golden suite against 1.4.0"**,
not 1:1 with DuckDB 2.0 — the audits above quantify the rest.

---

## 2. Ground rules and hard constraints

1. **Parity is measured, not declared.** Every phase lands with golden cases or
   sqllogictest assertions compared against the 2.0.1 oracle; no "looks right".
2. **Reviewer gate stays.** Every implementation wave: disjoint builder lane(s), fresh
   reviewer subagent, APPROVE before commit/next dependent phase. Bench numbers before/after
   any runtime or storage change (q6 must not regress past DuckDB; currently ~0.09 s / 10 MB).
3. **Upgrade the oracle first (Phase 0).** Until the harness points at 2.0.1 and proves the
   current suites still pass, every gap number is against a stale version.
4. **Blood-language limits are design inputs**, not blockers to be discovered mid-phase:
   - no native 128-bit int → `UInt128`/`Dec128` as paired `u64` (or `pkg/uint`/`pkg/decimal` if vetted) for DECIMAL(19–38), BIGNUM, UHUGEINT, VARIANT.
   - no IANA tzdata/calendar/collation in `std` → bundle tzdata + CLDR/ICU-derived tables (data assets, code-generated); timezone/collation behavior built in-repo.
   - no dynamic plugin loading → **static extension registry** (parquet/json/icu/core_functions built in; others compile-time optional). Literal DuckDB `.duckdb_extension` binary loading is out of scope unless a C FFI plugin ABI is explicitly chosen later.
   - closures are second-class, `Shared` is linear → lambdas (`lambda x: expr`) lower to AST + interpreted expression frames, not captured closures; parallelism uses explicit worker tasks, no captured mutable lambdas.
   - no GC, explicit ownership → memory manager/allocation budgets required before spill/streaming work.
5. **Non-goals (explicit):** the 32 internal `__*` functions (implement only if the matching optimizer features land); exact DuckDB C extension ABI; cross-version `.duckdb` v1 writer compatibility (read v1 for migration, write v2 default plus optional v1 flag only if cheap).

---

## 3. Phases

Dependency graph:
`P0 → P1 → P2 → P3 → P5`, with `P4` (functions) sharded alongside P1–P3 in dependency
order, and `P6` depending on P1/P2/P5. P7/P8 after P2/P3/P5. P9 gates everything.

| Phase | Scope | Size | Depends on | Exit gate |
|---|---|---|---:|---|
| **P0** | Oracle upgrade to 2.0.1 + test/CI baseline | M | — | All 268 golden cases pass against 2.0.1 (or every delta triaged into a numbered backlog item); CI runs all suites |
| **P1** | Type system v3: true DECIMAL(1..38) 128-bit, UHUGEINT/BIGNUM, TIMESTAMPTZ/TIMETZ/TIMESTAMP_NS/MS/S/TIMESTAMPTZ_NS, BIT, fixed ARRAY, TUPLE, TYPE, JSON, VARIANT/PARQUET_VARIANT, GEOMETRY, aliases | XL | P0 | `duckdb_types()` logical-type matrix matches types/casts/compare/format; parity cases per type |
| **P2** | Parser/grammar completion + catalog model: schemas/databases, DDL objects, macros, sequences, constraints/defaults/generated cols, comments/tags, dependency tracking, metadata/system catalogs, string literals/operators/lambdas | L | P0 | All statement forms in engine audit §1 either parse+bind or return deliberate NotImplemented; catalog introspection tables exist |
| **P3** | Execution engine 2.0: vectorized selection-vector eval, streaming/morsel pipeline, parallelism, memory manager + spill, statistics + optimizer passes + join order, prepared statements, EXPLAIN (ANALYZE/JSON), profiler, temp files | XL | P1, P2 | Bench targets (≤ DuckDB 2.0.1 wall + RSS on q6/group_by, larger joins/aggregations), parallel execution enabled, spill tests, scenario suite passes |
| **P4** | Function library completion (waves W1–W9c below, 1,019 names incl. collations) | XL | per-wave (P1/P2/P3) | Every wave's catalog coverage test: registered names vs `duckdb_functions()` 2.0.1, semantic golden cases |
| **P5** | Persistent storage + transactions: `.duckdb` v2 reader/writer, WAL/MVCC/checkpoint/recovery, ART + zonemap indexes, temp files, ATTACH/DETACH multi-DB, `USE` | XL | P1, P2 (P3 for parallel/spill hooks) | DuckDB 2.0.1 can read files buckdb writes and vice versa for supported matrix; crash-recovery + concurrent-writer tests |
| **P6** | Formats & IO: CSV full options + sniffer, JSON/NDJSON, Parquet nested/LIST/STRUCT/MAP/VARIANT/DECIMAL128/TIME_NS + compression codecs (incl. Brotli), Arrow IPC, COPY FROM, EXPORT/IMPORT DATABASE, remote HTTP/S3-style IO, static scanners (sqlite/postgres/mysql optional) | XL | P1, P2, P5 | Format round-trip matrix vs DuckDB 2.0.1 fixtures; reader parses every file the oracle does in test corpus |
| **P7** | DML/DDL & SQL surface completion: MERGE, ON CONFLICT, UPDATE FROM/DELETE USING, RETURNING completeness, triggers, constraint enforcement, full ALTER (VIEW/types), PIVOT/UNPIVOT, recursive CTE, LATERAL, ASOF/POSITIONAL/SEMI/ANTI/NEAREST joins, sampling, star modifiers, GROUP BY ALL, FETCH FIRST, named params/dollar quotes/escape strings, named args, ordered aggregates, WINDOW clause | L/XL | P2, P3 | Every grammar row in engine audit §1.2 has a parity case or documented NotImplemented; statement coverage matrix 100% |
| **P8** | Settings, CLI, protocol, client, bux, extensions: settings system honoring core subset of 167, timezone/collation/encoding config, CLI dot commands/output modes/agent mode, secrets, logging, static extension registry (`INSTALL/LOAD` no-op/builtin), optional Quack server, bux JSON/TSV open + background queries | L/XL | P3, P5 | CLI dot-command matrix vs DuckDB 2.0 shell; settings honored test set; bux opens every supported format |
| **P9** | Closeout: sqllogictest corpus harness vs 2.0.1 + cross-version regression + performance soak + docs | L | all | §6 acceptance checklist signed off; parity ledger updated; docs/review gates complete |

Sizes are planning estimates from the two audits; P3/P5/P6 are the risk-bearing XL items.

### 3.1 Phase detail highlights

**P0 — oracle & CI (do first, cheap):**
- Switch `tests/parity.py` / `parity_v02.py` / `parity_v02 --check-duckdb` default oracle to
  `~/.venvs/duckdb-2.0/bin/python`; keep a `--duckdb-1.4` switch for one release if needed.
- Re-run 128 + 140 cases on 2.0.1; every behavior delta becomes a numbered backlog row
  (e.g. lambda syntax changed to `lambda x: ...`, new PEG parser, v2 `.duckdb` default,
  ICU as extension). Also re-run `robustness.py` and bench.
- Add new 2.0 fixtures: `.duckdb` v2 DB, DECIMAL(20,2) parquet, TIME/TIMESTAMP_NS, nested
  list/struct/map parquet, VARIANT parquet, JSON/NDJSON, Arrow IPC, ICU collation sample.
- CI: run every harness (`parity`, `parity_v02`, `robustness`, `bench`) on Linux; get
  macOS/Windows test jobs green if runners allow; remove hard-coded `/home/garrett` oracle
  paths (env var + checked-in venv bootstrap or `duckdb` pip install in CI).
- Build `tests/sqllogictest.py`: run DuckDB's `.test` corpus shards through `bloodduck --csv`
  and record pass/fail/error-class rates from day one — this becomes the closeout metric.

**P1 — types (prerequisite for W3/W4/W5/W8, P5, P6):**
- 128-bit DECIMAL: widen `types.Value` to decimal { hi/lo or i128-like pair, width, scale };
  rescale; arithmetic mul/div/mod exact per DuckDB rules; parquet INT32/INT64/FLBA/int128
  encode+decode; Arrow decimal128/256; text formatting exact to 38 digits.
- Temporal: TIMESTAMP_S/MS/NS, TIME_NS, TIMESTAMPTZ + TIMESTAMPTZ_NS, TIME WITH TIME ZONE;
  offset/UTC conversion requires bundled tzdata + parsing; `AT TIME ZONE`, `timezone`,
  `epoch_ns/us`, `now()`/`transaction_timestamp()` return TIMESTAMPTZ, `current_time` TIMETZ.
- New structured types: fixed `ARRAY(T,N)` (distinct from LIST), `TUPLE`, `TYPE` values
  (`make_type`, `get_type`), `BIT`, `JSON` (logical type + parser/serializer + path ops),
  `VARIANT`/`PARQUET_VARIANT`, `GEOMETRY` (WKB/WKT/GeoJSON + CRS basics), `UHUGEINT`,
  `BIGNUM` (arbitrary precision, used for huge numeric literals/casts).
- Type aliases: `int128`, `uint8/16/32/64`, `oid`, `long`, `short`, `bpchar`, `char`,
  `nvarchar`, `binary/varbinary`, `timestamptz`, `timetz`, `float4/8`, etc. in
  `planner/bind_expr.blood resolve_type_go`.

**P4 — function library (see §4 for waves W1–W9d and exact counts).**
Foundations (W0) are part of P1/P2/P3: lambda AST (`lambda x, i: expr`, new in 2.0;
`x -> ...` rejected by 2.0 default), new operator tokens (`->>`, `@>`, `<@`, `&&`,
`& | ^ ~ << >>`, `**`, `^`, `!`, `<->`, `<=>`, `^@`, `@`), `IS [NOT] DISTINCT FROM`,
aggregate-state API (`combine`, `finalize`, `to_aggregate_state`), named args generic
expansion, list slices/comprehensions.

**P5 — storage/transactions:** new `.duckdb` v2 format spec first (header version 999);
write/read metadata, types, compression codecs, row groups, deletion/MVCC pointers,
index storage infos, views/macros/sequences/constraints/comments/tags; WAL + MVCC +
checkpoints + recovery; ART index; temp spilling; ATTACH (`duckdb`, later sqlite/postgres/
mysql/iceberg/delta); `DETACH`; `USE`. This is where most "database" behavior lives; do
not start before P1/P2 shapes are fixed.

**P6 — formats/IO:** CSV dialect options (delimiter/quote/escape/null/header/skip/columns/
auto-detect/sniff), JSON/NDJSON (core JSON type from P1), Parquet nested readers/writers +
all codecs + decimals128 + TIME_NS + VARIANT + partition writes + metadata/statistics;
Arrow IPC; `COPY FROM`; `EXPORT/IMPORT DATABASE`; remote IO (HTTP/S3 via built-in httpfs-
equivalent) and static scanners as stretch.

**P7 — DML/DDL/SQL surface:** MERGE, ON CONFLICT/OR REPLACE/OR IGNORE, UPDATE FROM,
DELETE USING, multi-column SET, TRUNCATE multi-table, full ALTER TABLE/VIEW, triggers,
DEFAULT/NOT NULL/CHECK/PK/FK/UNIQUE enforcement + generated columns (VIRTUAL), sequences,
macros, PIVOT/UNPIVOT, recursive CTE + MATERIALIZED hints, LATERAL, ASOF/POSITIONAL/SEMI/
ANTI/NEAREST joins, TABLESAMPLE (reservoir/system/bernoulli), star EXCLUDE/REPLACE/RENAME/
COLUMNS(*), GROUP BY ALL, FETCH FIRST/LIMIT %, FROM-first, replacement scans, dollar/escape/
bitstring literals, named parameters/prepared statements, WINDOW clause, UNNEST variants,
recursive/dependency tracking views, `query()`/`query_table()`.

**P8 — settings/CLI/protocol/extensions/bux:** settings system with the honored core subset
(threads/worker_threads, memory_limit, max_execution_time, null_order, default_order,
enable_optimizer, timezone/calendar, preserve_insertion_order, httpfs/cache, etc.;
introspect via `duckdb_settings()` / `current_setting()` / `SET` / `RESET`); CLI ~48 dot
commands, output modes (csv/json/line/box/markdown/insert/table/…), history/manual, agent
mode, argument flags; secrets (`CREATE SECRET`, `duckdb_secrets()`); logging (`enable_
logging`, `write_log`, `duckdb_logs`); static extension registry listing all 32 names with
`INSTALL/LOAD` semantics; optional Quack server/client; bux: JSON/TSV open, async
query execution, background threads, more file types.

### 3.2 P3 execution-engine performance workstream (measured causes behind the q6 gap)

Baseline measured against the native DuckDB 2.0.1 CLI on the 2M-row lineitem Parquet
(`tests/bench.py --skip-generate`): buckdb q6 ~0.09 s / 10 MB vs DuckDB ~0.06 s / 60 MB,
q6_group_by ~0.13 s / 15 MB vs ~0.06 s / 60 MB. The gap is **not** disk/file IO — it is
one-row-at-a-time evaluation on one core. Profiling caveat: decode vs filter vs aggregate
share is inferred from code paths; run a `blood profile` / timing split per phase before
committing P3 effort to any single item.

P3 sub-lanes, ordered by measured leverage (each lands with bench numbers + parity gate):

1. **Profiler / phase timing split first** — wall and RSS per phase (parquet decode,
   decompress, filter, projection, aggregate, group-key hashing) on q6 and q6_group_by, so
   the rest is prioritized by measured share, not guesswork.
2. **Vectorized selection-vector runtime** — replace per-row boxed `Value` evaluation with
   primitive typed column vectors and selection vectors (2048-wide morsels):
   - filter produces a selection vector instead of `pred_mask` + per-row copy
     (`filter_cols`, `exec/exec.blood:1499-1509`);
   - projection evaluates per vector, not `for r in 0..inrows { eval(...) }` (`:1521-1540`);
   - fused filter+aggregate feeding multi-arg aggregates (`sum(l_extendedprice * l_discount)`)
     without per-row `.step(v)` (`agg_feed`, `:1574-1637`).
3. **Parallel row-group decode** — `for rg in 0..src.num_row_groups()` (`exec/exec.blood:1717`)
   is single-threaded; add worker morsels over row groups with prefetch, per-row-group
   batch handoff, and a thread setting (default honoring `threads`/`worker_threads`).
   Explicit Blood worker tasks only (no captured mutable lambdas); measure RSS.
4. **Typed hash aggregate** — replace per-row `str` group keys (`append_key` + `Map<str,u64>`,
   `:1577-1582`) with typed hash/compare over fixed-width key columns; group-by delta is
   larger than plain q6 because of this.
5. **Row-group statistics + page-index pruning** — use Parquet row-group min/max statistics
   and column-index/page-index data (`storage/parquet_reader.blood` currently reads only
   `num_rows`/offsets) to skip row groups/pages for constant filters like `l_shipdate` and
   `l_discount`; also collect stats on write.
6. **IO + decode micro-optimizations** — reuse one file handle across row groups instead of
   `open_input` per row group (`storage/parquet_reader.blood:542-561`), batch/read-ahead
   column-chunk reads instead of per-page `read_exact_at`, SIMD/vectorized
   `snappy_decompress` (C++ parity vs scalar loop with per-value overflow checks), faster
   RLE/dictionary/delta decoders, and buffer reuse from a per-query buffer pool instead of
   allocating fresh `Column` buffers per row group.
7. **Memory manager / buffer reuse** (also unlocks spill) — explicit per-query allocation
   budget and vector buffer reuse so parallel morsels stay ≤ DuckDB RSS.

Exit gate unchanged from P3: bench q6 and q6_group_by ≤ DuckDB 2.0.1 wall time and RSS on the
2M-row lineitem suite; no >10% regression on prior benchmarks; parity, robustness, and
reviewer gate green.

### 3.2.1 P3 perf wave 2: ideas from ZeroDuck (not started)

Source: kamikaz1k/zeroduck, a handwritten ARM64 Parquet reader in ZeroLang (2x DuckDB on
ClickBench subsets, one Apple Silicon guest). Its numbers do not transfer to buckdb; the
engine ideas and the measurement discipline do. Wave 1 (vectorized + parallel range, 921061e)
is landed. Items below are ordered by expected value; measure each on the 2M-row lineitem
suite before opening a builder lane.

1. **Bench protocol first (`tests/bench.py`)**. Make the numbers trustworthy before any
   engine change: paired alternating A/B trials with per-run medians and raw timings kept;
   an identical-binary control to bound host noise (two byte-identical ZeroDuck copies
   differed 2.6-9.7%); verify the result of every timed run (checksum vs DuckDB); report
   summed medians and per-query geometric mean, plus the totals with the single biggest
   saving query dropped (one query was 38% of ZeroDuck's total savings); label warm vs cold
   cache. Add bench queries that exercise the levers below besides q6/q6_group_by: literal
   `LIKE '%...%'`, grouped `count(distinct)`, a join, and a repetitive dictionary-encoded
   column.
2. **Writer-work fast paths in Parquet decode + aggregate**. The ZeroDuck author's main
   lesson: look for work the writer already did. `decode_dict_text_into`
   (`storage/parquet_page.blood`) expands every RLE dictionary run into `take` per-row
   copies (`for _ in 0..take`). For filter + count/sum, evaluate the predicate once per
   dictionary entry and add the run length; for group-by, aggregate per dictionary code
   and combine across dictionaries by actual value. Guards: nullable pages, bit-packed
   runs, and dictionary identity across pages (code 3 in one page need not mean the same
   value in another). Extends the existing `exec/dict_keys.blood` path to runs; no new
   grouping machinery.
3. **Literal LIKE byte search**. Constant-pattern substring `LIKE '%foo%'` scans UTF-8
   bytes with cheap first/last-byte tests and an exact verification, falling back to
   `like_match` for `_`/`[`, escapes, ILIKE and collations. ZeroDuck's single largest win.
4. **Partitioned grouped distinct (parallel)**. Route (key, distinct-value) pairs to
   per-partition reducers, each owning an insert-only set; `aggs_parallel_ok` rejects
   `.distinct` today so these aggregates run serial. Measure first: a wide composite key
   lost to DuckDB in ZeroDuck's test.
5. **Worker balance**. Weight morsel claims by row-group size instead of round-robin
   (`schedule_morsels`). ZeroDuck measured 0-2% on a standard mix and up to ~8.6% on
   uneven files; measure per-worker CPU time and only build after the bigger items.
6. **Scalar micro paths** stay as item 6 above; check Snappy's profile share first
   (ZeroDuck spent 86% of samples in Snappy decode on their large string query).

Out of scope: handwritten machine code, instruction-level proofs, ELF size targets, and
single-ISA specialization. ZeroDuck is a specialized reader over trusted Parquet with a
small SQL subset; buckdb keeps the general path.

---

## 4. Function parity waves (complete 1,019 names)

From `docs/audits/duckdb-2.0-missing-functions.md`. Names are exact per category; counts
are unique names. Collations (282) and internal (32) are separate buckets, not hidden.

| Wave | Category | Names | New in 2.0 | Blocked by |
|---|---|---:|---:|---|
| W1 | string (52) + regex (6) + math/trig (37) | **95** | 5 | — (reuse `regex.blood`, `eval.blood` numeric paths) |
| W2 | encoding/hash/blob (21) + uuid (6) + system/session (25) | **52** | 4 | crypto hash impl; sequences require P5; some session stubs |
| W3 | date/time (56) | **56** | 2 | P1 TIMESTAMPTZ/TIMETZ/NS types |
| W4 | list/array (119) + struct/map (19) + conditional/generic (18) + bit (7) | **163** | 8 | P1 fixed ARRAY/TUPLE/TYPE/BIT; P2 lambdas; aggregate-state API |
| W5 | JSON (41) | **41** | 10 | P1 JSON logical type + path engine (JSON ext is statically linked in DuckDB 2.0) |
| W6 | aggregates (60) + window (5) | **65** | 11 | W4 for BIT/VARIANT/list stats; W5 for histogram/variant; P3 window pipeline |
| W7 | table functions (54) + metadata/introspection (49) + pragma (37) | **140** | 27 | P2 catalog metadata tables; P5/P6 for file metadata readers; P8 settings |
| W8 | variant (14) + spatial (11) | **25** | 22 | P1 VARIANT/PARQUET_VARIANT/GEOMETRY |
| W9a | operators (23) | **23** | 2 | P1 types (BIT/JSON/geometry) + P2 parser/exec |
| W9b | PostgreSQL compat macros (45) | **45** | 2 | P2 metadata (`pg_catalog`, `format_type`); most are shims |
| W9c | collations (282, `collate_*`/`icu_collate_*`) | **282** | 153 | P1/P8 ICU-style collation engine; generate mechanically, never hand-code |
| W9d | internal `__*` (32) — optional | **32** | 13 | only if optimizer features land; defer |
| | **Total** | **1,019** | **260** | |

Notes:
- 2.0 catalog adds `window` as a function_type for the first time: 13 names, 8 already
  implemented (`row_number`, `rank`, `dense_rank`, `ntile`, `lag`, `lead`, `first_value`,
  `last_value`), 5 missing (`cume_dist`, `percent_rank`, `nth_value`, `rank_dense`, `fill`).
- Operators missing (23): `!`, `~`, `&`, `|`, `^`, `<<`, `>>`, `**`, `@`, `^@`, `&&`,
  `->>`, `<->`, `<=>`, `@>`, `<@`, `~~`, `~~*`, `!~~`, `!~~*`, `~~~`, `IS DISTINCT FROM`,
  `IS NOT DISTINCT FROM` (the like/regex symbols already exist as syntax but not operators).
- `format` vs `printf` specifier semantics differ; `formatReadableSize`/`formatReadable
  DecimalSize` keep catalog camelCase names.
- Aggregate wave includes stats/regression (corr/covar/regr_*), approx_quantile/top_k/
  count_distinct, mode/entropy/histogram, bit_and/or/xor/bitstring_agg, kahan_sum/sumkahan,
  product, sem, kurtosis/skewness, mad, reservoir_quantile, lttb, decimal_average/division,
  arg_max_nulls_last/arg_min_nulls_last, combine_aggr, any_value/arbitrary, group_concat.
- Table wave includes `read_duckdb`, `read_csv_auto`/`sniff_csv`, JSON readers
  (`read_json*`, `json_each`, `json_tree`), `read_text`/`read_blob`/`glob`, `unnest`,
  `query`/`query_table`, parquet metadata functions, `range`/`generate_series` variants,
  all `duckdb_*` introspection tables, `pragma_*` wrappers.
- `duckdb_*` metadata/introspection (49) and pragma (37) are cheap once P2 catalog and P8
  settings exist; they count in the total and are needed for tool compatibility.

---

## 5. Suggested execution order (waves → phases)

1. **P0** oracle + CI + sqllogictest baseline (M) — no feature code.
2. **P1 type foundations** (DECIMAL128, TZ/NS, aliases) in parallel with **P2 parser/catalog
   skeleton** and **W1/W2 functions** where independent.
3. **P3 engine core** (vectors/streaming/parallel/memory) — start after P1/P2 shapes are
   frozen; run **W3 date/time**, **W4 lists/lambdas**, **W5 JSON** alongside as types land.
4. **P5 storage/txn** and **P6 formats/IO** — after P1/P2/P3 interfaces; **W6 aggregates/
   window**, **W7 table/metadata**, **W8 variant/spatial**, **W9a operators** alongside.
5. **P7 DML/grammar completeness**, **P8 settings/CLI/registry/bux**, **W9b/W9c**.
6. **P9 closeout**: sqllogictest shard pass-rate targets, cross-version regression, final
   bench, docs, W9d decision.

Parallelism inside each phase follows the standing rule: disjoint files per builder lane,
fresh reviewer gate, commit only on APPROVE; parent verifies gates (blood check/test,
parity/parity_v02, robustness, sqllogictest slices, bench) before each commit.

---

## 6. Definition of done (closeout acceptance)

- **Oracle:** all parity harnesses default to DuckDB 2.0.1; 1.4.0 retired from CI.
- **Golden suites:** 268 existing cases green on 2.0.1 + new cases per phase; sqllogictest
  pass-rate tracked per shard and agreed target hit (initial target: all core shards that
  do not require unsupported extensions; exact % set after P0 baseline).
- **Function catalog:** every one of the 1,166 2.0.1 names either implemented and covered
  by a golden/slt case, or in an explicit documented exceptions list (internal `__*` and
  generated collation set may be bulk-registered; no silent gaps).
- **Types:** all 41 DuckDB logical types (or documented exceptions) with cast/compare/
  format/parquet coverage; DECIMAL 38 exact; TZ/NS behavior matches probes.
- **Engine:** transactions/WAL/MVCC pass crash/concurrency tests; indexes usable; parallel
  execution + spill on; `.duckdb` v2 round-trips with DuckDB 2.0.1; formats matrix green.
- **Grammar:** every statement/grammar row of `docs/audits/duckdb-2.0-missing-engine.md`
  marked done or documented NotImplemented with user-facing message.
- **Performance:** bench q6 and q6_group_by ≤ DuckDB 2.0.1 wall time and RSS on the 2M-row
  lineitem suite; no >10% regression on any prior benchmark.
- **Quality gates:** `blood check` green; all package tests green (including bux VM);
  robustness suite extended for every new input surface; every phase reviewer-APPROVED;
  PLAN.md parity ledger rewritten to track 2.0.1 status; tree committed+pushed per turn.

---

## 7. Key risks / open decisions

- **P0 surprises:** DuckDB 2.0 changed behavior (new PEG parser, lambda syntax, ICU
  extension, storage v2) — existing 268 cases may need fixes before feature work starts.
  Triage immediately; this is the first real work item, not a formality.
- **128-bit arithmetic in Blood:** no native i128; DECIMAL38/BIGNUM/UHUGEINT/VARIANT need a
  vetted multi-word integer library. Decide implementation (in-repo pair-of-u64 vs Blood
  `pkg/uint`/`pkg/decimal`) at the start of P1; benchmark it early.
- **Timezones/collations:** bundling tzdata + CLDR/ICU collation tables is data-heavy;
  decide data source and license at start of P1; collations generated (W9c) are one
  mechanical mechanism worth ~28% of missing names.
- **Dynamic extensions:** no literal DuckDB ABI loading without C FFI plugin support;
  static registry is the plan. If "extension compatibility" becomes a hard requirement,
  scope a separate plugin-ABI project (do not bolt onto P5/P6).
- **V2 `.duckdb` format** is unreleased-new (header version 999); reverse-engineer from
  DuckDB 2.0.1 sources/fixtures before quoting P5 estimates — current XL is an estimate.
- **Runtime model:** lambdas + parallelism + explicit memory management in Blood
  (closures second-class, Shared linear, no GC) — prototype the vectorized/morsel runtime
  early in P3 on one operator (filter/project) before converting everything.
- **Scope size:** P3/P5/P6 are multi-week XL each; phases should land in vertical slices
  (e.g. P5 v2 reader first, then writer, then WAL) with parity cases at every slice so
  progress is measurable, never a big-bang rewrite.

---

## 8. Evidence index

- Audits: `docs/audits/duckdb-2.0-missing-functions.md`,
  `docs/audits/duckdb-2.0-missing-engine.md` (full names, per-area tables, code refs).
- Prior ledgers: `PLAN.md`, `docs/v02-backlog.md`, `docs/v02-gap-spec.md`,
  `docs/duckdb-interop.md`.
- Oracle: `~/.venvs/duckdb-2.0/bin/python` (2.0.1, installed 2026-12-24);
  1.4.0 legacy oracle `~/workspace/goose/.venv-gt/bin/python`.
- Baseline commit: `c9ea1de` (v0.2 feature parity against 1.4.0; pushed to origin/main).
- Harnesses: `tests/parity.py`, `tests/parity_v02.py`, `tests/robustness.py`,
  `tests/bench.py`; propose `tests/sqllogictest.py` in P0.
