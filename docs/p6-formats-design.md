# P6 — Formats & IO design (buckdb vs DuckDB 2.0.1)

Status: design (no code written yet). Verified current state from `storage/*.blood`,
`parser/parse.blood`, `planner/bind.blood`, `planner/plan.blood`, `exec/exec.blood`
(read line-by-line 2026-12-24) and live probes against the DuckDB 2.0.1 oracle
(`~/.venvs/duckdb-2.0/bin/python`, scripts `/tmp/p6_probe*.py`, results embedded below).
Fixtures: `tests/fixtures/v20/` (see `MANIFEST.json`).

> Note (post-snapshot): the P1b-temporal lane landed after this document's
> snapshot. Current-state statements below about temporal types, tzdata, and
> Parquet temporal support predate that work; the implementation now lives in
> `types/temporal.blood`, `types/timezone.blood`, `types/tzdata.blood` and
> the temporal paths of `storage/parquet_reader.blood`.

Scope: plan §3 P6 — CSV full options + sniffer, JSON/NDJSON, Parquet nested/codecs/
stats/partitioning, Arrow IPC, COPY FROM, EXPORT/IMPORT DATABASE, glob/compression,
remote IO & static scanners (stretch, out of this doc's plan slices). Depends on P1
(types: JSON/VARIANT/temporal NS — JSON/VARIANT/TimeNs/TimestampNs not yet in
`types/types.blood:5-34`, UHugeInt/Bignum landed in P1a), P2 (option parsing), P3
(streaming scan, for memory-bounded CSV), P5 (read_duckdb/EXPORT-IMPORT interplay).
JSON functions (`json_*`, W5, 41 names) are **out of P6** — boundary documented in §2.4.

---

## 1. Current state (verified)

### 1.1 CSV

- Reader `storage/csv_reader.blood` (142 lines): std-lib `csv.Cursor` +
  `csv.Options.rfc4180()` (`:69`) — comma delimiter, `"` quote, fixed RFC4180 only;
  BOM/CRLF/blank-line handling; UTF-8 validation (`field_text`, `:5`); header row
  required (`:108-109`); inference only i64→BIGINT / f64→DOUBLE / true-false→BOOLEAN /
  else VARCHAR (`infer_col :21-40`) — no DATE/TIMESTAMP/DECIMAL/UUID inference; quoted
  empty `""` is empty text, bare empty is NULL (`:98`); **whole file materialized** into
  `Vec<Vec<str>>` before conversion (`:59-141`) — no streaming, no row limit.
- Writer `storage/csv_writer.blood` (63 lines): fixed comma/quote-34, NULL→empty,
  `Value.format` cells, header toggle via `write_csv_options` (`storage/storage.blood:26`).
  No delimiter/quote/escape/nullstr/dateformat/force_quote/compression options.
- SQL surface: `read_csv('literal')` only (`planner/bind.blood:1497-1565`; single string
  literal arg, `Catalog` error for anything else `:1529-1531`). No `read_csv_auto`,
  `sniff_csv`, globs, options, hive partitioning. `planner/plan.blood:160` `ScanFile`
  has only `{path, format, cols}`.
- COPY: `parser/parse.blood:406-494` — `COPY [table|(query)] TO 'path'` with only
  `FORMAT csv|parquet` (`:460-461` rejects `json`) and `HEADER [bool|0|1]` (`:465-486`);
  any other option → `unsupported COPY option` (`:488`); `COPY ... FROM` is
  `NotImplemented` (`:444`). Exec dispatch `exec/exec.blood:3787-3797` →
  `bd.storage.write_csv_options` / `write_parquet` only.

### 1.2 Parquet

- Reader `storage/parquet_reader.blood` (573) + `parquet_page.blood` (1216) +
  `parquet_thrift.blood` (372) + `snappy.blood` (103): footer metadata only; **flat leaf
  columns only** — nested/repeated schemas rejected (`UnsupportedSchema`, observed
  against `tests/fixtures/v20/nested.parquet` and `variant.parquet`). Codecs read:
  Uncompressed, Snappy, Zstd (`std.compress.zstd`), Gzip (`std.compress.gzip`),
  Lz4Raw (hand-rolled `lz4_block_decompress`, `parquet_page.blood:156`); **Brotli
  unsupported**. Encodings read: PLAIN, dictionary (plain/RLE), RLE/bit-packed,
  DELTA_BINARY_PACKED (i32/i64), DELTA_LENGTH_BYTE_ARRAY, DELTA_BYTE_ARRAY,
  BYTE_STREAM_SPLIT. Types: bool, int widths, uints, FLOAT/DOUBLE, DATE,
  TIME_MILLIS/MICROS, TIMESTAMP_MILLIS/MICROS, INT96→TIMESTAMP, VARCHAR/Blob, FLBA len16
  →UUID; DECIMAL accepted but >64-bit unsupported (`parquet_page.blood:1197`);
  `TIME(NANOS)` explicit `NotImplemented` (`parquet_reader.blood:167,179`). Def/rep
  levels >1 unsupported. No page index, bloom filters, row-group stats pruning (only
  row-count check `parquet_reader.blood:240-280`), no encrypted parquet. Column
  projection pushdown exists (`ScanFile.cols`, `read_parquet_columns`).
  Streaming: `ParquetSource` reads one row group at a time (`parquet_reader.blood:517-545`).
- Writer `storage/parquet_writer.blood` (451): flat Parquet **v1, UNCOMPRESSED, PLAIN,
  one row group**, decimal width ≤18 only (`:82-86`), no options at all.
- Metadata SQL: only `parquet_schema(path)` (`storage/storage.blood:16`). No
  `parquet_metadata`, `parquet_full_metadata`, `parquet_kv_metadata`,
  `parquet_page_index`, `parquet_bloom_probe`.

### 1.3 JSON / NDJSON / Arrow

- None. No JSON logical type in `types/types.blood` (only the 25-variant enum at `:5-34`,
  plus P1a's UHugeInt/Bignum); no JSON reader/writer; `bux_backend.Session.open_path`
  rejects `.json` explicitly; no Arrow IPC code wired (`pkg/arrow` exists unwired).
- `LogicalType` has no Json/Variant/Geometry/TimeNs/TimestampNs variants — all JSON and
  Parquet nested work is gated on P1 slices adding them.

### 1.4 Table functions / COPY / database IO

- Binder dispatch (`planner/bind.blood:1495-1568`): `generate_series`, `range`,
  `read_csv`, `read_parquet` only. No `read_json*`, `read_ndjson*`, `sniff_csv`,
  `glob()`, `read_text`/`read_blob`, `read_duckdb()` table function, `parquet_scan` alias.
- No file glob expansion anywhere (single literal path only); local `std.sys.Fs` only —
  no HTTP/S3, no compression detection by extension, no `filename`/`file_row_number`
  virtual columns, no `union_by_name`, no hive partitioning.
- No `EXPORT/IMPORT DATABASE` statements.

---

## 2. DuckDB 2.0.1 oracle behavior (probed live)

### 2.1 CSV read/write

Read (all accepted on 2.0.1): `delim`, `quote`, `escape`, `header`, `names`, `columns`
(dict of name→type), `types`, `nullstr` (list ok), `dateformat`/`timestampformat`
(strftime), `decimal_separator`, `encoding`, `skip`, `comment`, `allow_quoted_nulls`,
`auto_detect`, `sample_size`, `ignore_errors`, `store_rejects` (creates
`duckdb_default_rejects_table` reject views), `force_not_null` (list, **read-side only** —
the writer errors `Option "force_not_null" is not supported for writing`),
`all_varchar`, `union_by_name`, `filename`, `files_to_sniff`, `null_padding`,
`max_line_size`, `strict_mode`. Note `file_row_number` **not supported by read_csv in
2.0.1** (`BinderException: ... not supported by this reader`) — do not implement.

Sniffer: `sniff_csv(path)` returns one row (delim, quote, escape, newline, null, skip,
header, columns dict, dateformat, timestampformat, sample SQL that re-reads with
`auto_detect=false`). 2.0.1 sniffer infers DATE (dateformat `%Y-%m-%d`), TIMESTAMP,
DOUBLE from sample rows; type promotion downgrades to VARCHAR when a column has any
non-conforming value (observed with mixed column: whole file became VARCHAR).
`read_csv_auto` is `read_csv` with auto-detect on; sniffer scans `sample_size` rows
(default 20,480) — mixed garbage → VARCHAR, matching DuckDB semantics.

Error handling: default strict; a bad row fails the whole read unless
`ignore_errors=true` (row skipped) or `store_rejects=true` (row routed to reject table
with per-file `rejects`/`rejects_limit`/`rejects_table` settings). `allow_quoted_nulls`
probed: `""` in an int column → NULL when true (default), → empty-string row error/
text when false (all-VARCHAR fallback observed).

Compression on read: extension-detected `gzip` and `zstd` both round-trip through
`COPY (FORMAT csv, COMPRESSION gzip|zstd)` → `read_csv`. **`xz`/`bz2` NOT supported**
(`NotImplementedException: compression type "xz"/"bzip2" not supported`). Compression
auto-detected from the file name.

Write: `DELIMITER`/`QUOTE` (incl. `QUOTE ''` to disable)/`ESCAPE`/`NULLSTR`/
`DATEFORMAT`/`TIMESTAMPFORMAT`/`FORCE_QUOTE`/`COMPRESSION (gzip|zstd)`/`HEADER`/partition
options all accepted. Defaults: header OFF, `,`, `"`, NULL→empty, date `%Y-%m-%d`,
timestamp `%Y-%m-%d %H:%M:%S`; TIMESTAMP_NS writes full nanosecond precision
(`2024-01-02 03:04:05.123456789` probed). DuckDB quote-escapes by doubling; empty string
is written quoted (""), distinct from NULL.

### 2.2 JSON / NDJSON

- `read_json`/`read_json_auto` auto-detect format (`array_of_objects` vs
  `newline_delimited` vs `records`) — probed: both `sample.json` (array) and
  `sample.ndjson` (NDJSON) read correctly by `read_json`/`read_json_auto` with no
  format argument; `format='array'`, `format='newline_delimited'`, `records=true/false`,
  `columns={...}` (explicit types incl. `STRUCT(k INTEGER)`, `VARCHAR[]`) all work.
- `read_ndjson`/`read_ndjson_auto` are aliases (NDJSON-first); `read_json_objects(_auto)`
  returns one row of raw JSON text per object (VARCHAR, not JSON-typed columns).
- Writers: `COPY ... TO (FORMAT json, ARRAY true)` → `[\n\t{...}\n]\n` (tabs as indent,
  LF line endings, trailing LF); `ARRAY false` (default) → one compact object per line
  (NDJSON). Nested list/struct columns and JSON-typed columns serialize naturally
  (`{"lst":[1,2],"st":{"a":1}}`, `{"j":{"x":1}}` probed). Partitioned JSON write with
  `PARTITION_BY` works.
- JSON type: `typeof('{"a":1}'::JSON)` = `JSON` (dedicated logical type; casting to
  JSON validates). JSON extension `json` is `loaded=true, installed=true` — statically
  linked in 2.0 (extensions cannot be unloaded in 2.0).
- Function boundary (W5, not P6): 80 JSON-named scalar functions registered in 2.0.1
  (`json_array`, `json_extract`, `json_merge_patch`, `json_structure`, ...); `json_each`
  /`json_tree` are table functions. P6 needs only: the JSON **logical type**, parse/
  serialize (the `->>`/`->`/`json_extract` sugar belongs to W5), and the reader/writer
  sniffer. W5 dependency note: JSON auto-inference needs the JSON type + a minimal
  parser to type leaf values, but the 41-name function wave is separate.

### 2.3 Parquet

Write options accepted by 2.0.1 `COPY ... TO (FORMAT parquet, ...)`: `ROW_GROUP_SIZE`
(rows), `ROW_GROUP_SIZE_BYTES '128MB'` (size literal must be quoted), `COMPRESSION
uncompressed|snappy|gzip|zstd|lz4|lz4-raw|brotli` (probed: `lz4` is written as
**LZ4_RAW**; all seven round-trip through `parquet_metadata(...).compression` showing
SNAPPY/GZIP/ZSTD/BROTLI/UNCOMPRESSED/LZ4_RAW), `COMPRESSION_LEVEL`, `KV_METADATA {...}`,
`FIELD_IDS {...}`, `PARQUET_VERSION v1|v2`, `ORDER_BY (...)` (sorted data-page order
probed), `FILE_SIZE_BYTES '512MB'`, `WRITE_PARTITION_COLUMNS true|false` (false omits
partition columns from data files — probed `data_0.parquet` only), `OVERWRITE_OR_IGNORE`
/ `OVERWRITE` / `APPEND`, `PARTITION_BY (...)` (writes `region=a/data_0.parquet`,
hive scheme). Default compression **SNAPPY**. `page index` rows: 0 by default (not
written). Bloom filters: `parquet_bloom_probe` returns a row per row group (probed
`may_exist=false` on a freshly written file) — DuckDB writes bloom filter **metadata
plumbing** but default-written bloom filter presence/option is **unverified** (§6).

Read: `read_parquet`/`parquet_scan` (alias, probed), globs (`/tmp/*.parquet` probed),
`hive_partitioning=true` (auto for `key=value` dirs), `union_by_name`, `filename`,
`file_row_number`, `schema={'col': 'TYPE'}` override, `columns` projection. Metadata
functions: `parquet_schema`, `parquet_metadata` (per column-chunk: encodings,
compression, stats, sizes), `parquet_full_metadata` (+ page headers),
`parquet_kv_metadata` (probed: bytes-typed keys), `parquet_page_index`,
`parquet_bloom_probe(path, col, value)` → (path, row_group, may_exist). Gzip-compressed
`.parquet.gz` **fails** (DuckDB does not decompress whole parquet files — extension
compression only applies to CSV/JSON; "No magic bytes found at end of file").

Type parity fixtures (all in `tests/fixtures/v20/MANIFEST.json` with probe + expected
output): `nested.parquet` (LIST/STRUCT/MAP with empty/NULL/NULL-element rows),
`variant.parquet` (VARIANT scalar/string/struct round-trip), `decimal20.parquet`
(DECIMAL(20,2) beyond 64-bit), `temporal_ns.parquet` (TIME_NS/TIMESTAMP_NS/S/MS/
TIMESTAMPTZ with exact ns strings). Audit §4.3 additionally records GEOMETRY/BIGNUM
flat reads as VARCHAR and BIT as bit-string text in current buckdb.

### 2.4 COPY / database / extension IO

- `COPY ... FROM 'file' (FORMAT csv|parquet|json, ...options)` — probed working
  (creates table via `CREATE TABLE ... AS SELECT * FROM read_*` equally OK; COPY FROM
  binds to the same readers).
- `EXPORT DATABASE 'dir' (FORMAT parquet, COMPRESSION zstd)` probed: writes
  `schema.sql`, `load.sql`, one `<table>.parquet` per table (copy-bearing tables as
  `c_.parquet`, `c__1.parquet`, ...). `IMPORT DATABASE 'dir'` executes them.
- Table-function inventory relevant to P6 in 2.0.1 (probed `duckdb_functions()`):
  `arrow_scan`, `arrow_scan_dumb`, `python_arrow_scan`, `glob`, `parquet_scan`,
  `read_blob`, `read_csv`, `read_csv_auto`, `read_duckdb`, `read_json`,
  `read_json_auto`, `read_json_objects`, `read_json_objects_auto`, `read_ndjson`,
  `read_ndjson_auto`, `read_ndjson_objects`, `read_parquet`, `read_single_csv_file`,
  `read_single_json_file`, `read_single_parquet_file`, `read_text`, `seq_scan`,
  `sniff_csv`.
- **Arrow: this 2.0.1 oracle build has no arrow extension** (`duckdb_extensions()` has
  no arrow row; `read_arrow` → CatalogException; direct file open → "No extension found
  that is capable of reading the file" — recorded in `MANIFEST.json` `impossible[]`).
  Parity meaning for P6: the **observable SQL surface** of Arrow in 2.0.1 CLI is empty;
  the Arrow IPC *file format* itself is verified with pyarrow 27.0.0
  (`tests/fixtures/v20/sample.arrow`, ARROW1 magic, schema int32/string/double/bool).
  Target: implement IPC file + stream read/write verified against pyarrow round-trips
  (and wire `arrow_scan` only if a Blood-side arrow table API appears); `read_arrow`/
  replacement-scan SQL names are **skipped** — there is nothing to match against the
  oracle.

### 2.5 File search / glob / remote

- `glob()` table function probed in 2.0.1. Multi-file `read_csv` with globs: schema
  mismatch across files → error suggesting `union_by_name=true` (probed error text).
- Remote HTTP/S3 (`httpfs`) and secrets: not probed here (P6 stretch; plan §3 P6 lists
  them; settings/secrets live in P8). Buckdb has no async IO layer; see audit §4.2.

---

## 3. Gap ledger (per format; sizes M/L/XL per audit §8.1)

| # | Item | buckdb now (verified) | 2.0.1 expected (probe/source) | Proposed files | Size | Risk |
|---|---|---|---|---|---|---|
| G1 | CSV dialect read options | fixed RFC4180, header required | delim/quote/escape/header/skip/comment/nullstr/names/columns/types/dateformat/timestampformat/decimal_separator/encoding/all_varchar/allow_quoted_nulls/null_padding/max_line_size | `storage/csv_reader.blood`: replace `Options.rfc4180()` with a `CsvDialect` struct threaded into `csv.Cursor` (std `csv.Options` already carries delim/quote/escape fields — verify exact std surface); value coercion per `columns`/`types` via `bd.types` cast helpers | L | M (column-typed coercion needs P1 Date/Timestamp/Decimal parse) |
| G2 | CSV sniffer + read_csv_auto + sniff_csv | none | sniffer returns dialect+types+re-read SQL (§2.1) | new `storage/csv_sniffer.blood`: candidate sampling (delim × quote × escape grid, sample_size cap), type inference extended to DATE/TIMESTAMP (format %Y-%m-%d / ISO timestamps) / DECIMAL→DOUBLE, promotion ladder int→double→varchar; expose `sniff_csv` result struct | M | M (match DuckDB's exact type-promotion order) |
| G3 | CSV error policy | fail-fast only | ignore_errors, store_rejects + reject views | `csv_reader` row-result path: skip-and-count vs route to reject list; reject view plumbing in catalog (P2 dependency) | M | L |
| G4 | CSV streaming | whole-file materialized | streaming row groups (P3 pipeline) | convert `csv_read` to chunked `Batch` producer once P3 exec scan interface accepts batches; keep eager path for binder-time schema sniff | M | L |
| G5 | CSV write options | comma/quote fixed, header | delimiter/quote('' disables)/escape/nullstr/dateformat/timestampformat/force_quote/compression(gz,zst)/header; ns-precision timestamps | `storage/csv_writer.blood`: parameterize `CsvDialect` + `Value.format` with format overrides; compression via std.compress zstd/gzip after building bytes | M | L |
| G6 | CSV/JSON compression read | none | gzip/zstd auto by extension; xz/bz2 unsupported (skip, match error) | `storage/storage.blood` `open_reader(path)`: sniff magic/extension → std.compress zstd/gzip decompress (gzip via std) | S | L |
| G7 | JSON type | no JSON logical type | `JSON` dedicated logical type, cast-validating | P1 dependency: add `LogicalType.Json` (W5 owns parser/serializer + path ops); P6 only consumes it | M (W5 slice) | — |
| G8 | JSON/NDJSON readers | none | read_json(_auto), read_ndjson(_auto), read_json_objects(_auto), format/records/columns/maximum_object_size, auto-detect array vs NDJSON, column-type inference to BIGINT/DOUBLE/BOOLEAN/VARCHAR/LIST/STRUCT/JSON | new `storage/json_reader.blood`: NDJSON line splitter (records w/o embedded-newline unless records format), JSON-array scan; type inference per key with DuckDB promotion; produce `Batch` | L | M (struct/list inference depth) |
| G9 | JSON writer | none | COPY TO (FORMAT json, ARRAY bool) — `[\n\t{}\n]\n` vs NDJSON lines, nested list/struct/JSON columns serialize | new `storage/json_writer.blood`: per-row object emitter driven by schema fields; JSON type columns emit raw; string escaping per JSON spec | M | L |
| G10 | Parquet read nested types | flat leaves only | LIST/STRUCT/MAP/ARRAY/TUPLE/VARIANT via def/rep levels; TIME_NS; DECIMAL 19-38; GEOMETRY/BIGNUM/BIT passthrough | `parquet_reader` schema-tree builder (thrift schema → nodes w/ max_def/max_rep), `parquet_page` def/rep decoder for >1 levels, per-type mapping from P1 (List/Struct/Map/Json/Variant/TimeNs/Decimal128 already in writer types) | XL | H (deepest item) |
| G11 | Parquet codecs | no Brotli read; write UNCOMPRESSED only | read+write uncompressed/snappy/gzip/zstd/lz4(→LZ4_RAW)/lz4-raw/brotli; write default SNAPPY | `parquet_page.blood` add Brotli decode (vendored pure-Blood brotli — largest new vendored codec; size S-M code but LZ4-style hand port risky); `parquet_writer.blood` add compress hook per page (zstd/gzip via std.compress; snappy via existing `snappy.blood` (write direction needed); lz4_raw/brotli as above) | M | M (brotli port) |
| G12 | Parquet write options | none | ROW_GROUP_SIZE(_BYTES), COMPRESSION(+LEVEL), KV_METADATA, FIELD_IDS, PARQUET_VERSION, ORDER_BY, FILE_SIZE_BYTES, write stats | `parquet_writer.blood`: options struct; multi-row-group flush; per-page min/max/null_count statistics records (thrift already has encoder); KV metadata list; FIELD_IDS in `put_schema_element` | L | M |
| G13 | Parquet partitioned write/read | none | PARTITION_BY + OVERWRITE/APPEND/WRITE_PARTITION_COLUMNS, hive_partitioning read, glob datasets | shared dataset walker (`storage/dataset.blood`: glob expand + hive value parse + union_by_name) used by CSV/Parquet/JSON alike | M | M |
| G14 | Parquet metadata functions | parquet_schema only | parquet_metadata, parquet_full_metadata, parquet_kv_metadata, parquet_page_index, parquet_bloom_probe | thin table functions over existing footer/page readers; bloom probe needs filter reader (canonical 32-bit hashing + bitset decode) — S/M | M | L |
| G15 | Parquet pruning | row-count only | row-group min/max stats + page index + bloom | consume stats records already parsed in G12/G14; prune row groups in `ParquetSource` scan | M | M (needs P3 hooks) |
| G16 | Arrow IPC | none (pkg/arrow unwired) | file+stream read/write; oracle has **no arrow extension** (§2.4) — verify vs pyarrow, not duckdb | new `storage/arrow_ipc.blood` (flatbuffer schema parser — `pkg/arrow` may already hold some of this; reuse, don't duplicate), map Arrow types→`bd.types` (incl. fixed-size list, decimal128) | L | M (flatbuffers) |
| G17 | COPY FROM | parser NotImplemented | COPY table FROM 'file' (FORMAT+options) → same readers | `parse.blood:443-445`: parse FROM + options into `Stmt.CopyFrom`; exec: run reader, insert into catalog table | M | L |
| G18 | COPY TO full option plumbing | FORMAT+HEADER only | all §2.2/§2.3 options; reject `force_not_null` on write with DuckDB's error text | `parse.blood` option loop → generic `CopyOption{name, value}` list; bind maps per-format; exec passes options struct | M | L |
| G19 | Table functions + aliases | read_csv, read_parquet literal-only | read_csv_auto, sniff_csv, read_json*, read_ndjson*, read_json_objects*, read_text, read_blob, glob, parquet_scan alias, read_duckdb (needs P5), read_single_* (accept-but-alias) | `bind.blood:1495+`: generalize `ScanFile` binding — path list + options struct + virtual columns (filename); extension-based format routing | M | M |
| G20 | Glob / union_by_name / hive read | single literal path | glob expansion, union_by_name, hive_partitioning, filename | `storage/dataset.blood` (G13) + binder integration | M | M |
| G21 | EXPORT/IMPORT DATABASE | none | schema.sql+load.sql+per-table parquet (§2.4) | exec statements: EXPORT = dump catalog DDL (P5 dependency for full catalog) + COPY per table; IMPORT = run schema.sql + COPY FROM | M | M (catalog dump quality) |
| G22 | read_duckdb() SQL TF | API-only (`duckdb_reader`) | table function + ATTACH (P5) | after P5 v2 reader: bind `read_duckdb` to same path | S | — |
| G23 | Remote IO (httpfs) | none | HTTP/S3/Azure/GCS + secrets + async | out of P6 core; stretch slice with P8 secrets; document skip in matrix | XL | H |

Extension-IO boundary (matches plan §3 note): buckdb loads no `.duckdb_extension`
binaries; parquet/json are built into the engine (matching 2.0.1's statically-linked
`parquet`/`json`), icu/core_functions likewise; sqlite/postgres/mysql scanners,
delta/iceberg, excel/spatial, httpfs are **compile-time-optional** lanes outside P6's
exit gate.

---

## 4. Implementation plan — P6 sub-slices (ordered)

Each slice lands with: option parse/bind/exec wiring, storage implementation,
`storage/storage_tests.blood` cases + `tests/parity*.py` oracle cases, and fixture
round-trips. No slice changes public behavior of existing passing tests (COPY csv/parquet
HEADER keeps working).

1. **P6a — COPY plumbing + CSV/Parquet write options (G5, G18)** · M
   `parse.blood` generic option list; `CsvWriteOptions`/`ParquetWriteOptions` structs;
   delimiter/quote/escape/nullstr/dateformat/timestampformat/force_quote/compression
   (gz/zst) + ROW_GROUP_SIZE/COMPRESSION/KV_METADATA/FIELD_IDS. Includes the
   `force_not_null`-on-write error-text parity case.
   Tests: write with each option → oracle reads our file and re-emits identical values;
   our reader reads oracle-written optionized files (use `tests/fixtures/v20/` +
   probe-generated fixtures checked into `tests/fixtures/v20/gen/`).
2. **P6b — CSV read options + sniffer (G1, G2, G3, G6)** · L
   `CsvDialect` + `read_csv/read_csv_auto/sniff_csv` table functions; DATE/TIMESTAMP
   inference (`%Y-%m-%d` probed); ignore_errors/store_rejects; gzip/zstd by extension.
   Tests: oracle round-trip matrix over option permutations on `collation_sample.txt` +
   generated dialects; sniffer output compared to `sniff_csv` rows (full expected rows
   already probed in §2.1).
3. **P6c — JSON type + JSON/NDJSON read (G7 consume side, G8)** · L (gated on W5's JSON
   type landing; write the reader so inference is injectable)
   `read_json(_auto)`/`read_ndjson(_auto)`/`read_json_objects(_auto)` with
   format auto-detect (`array` vs `newline_delimited` probed on `sample.json`/
   `sample.ndjson`), columns override, record-type inference to BIGINT/DOUBLE/BOOLEAN/
   VARCHAR/LIST/STRUCT/JSON. Tests: v20 fixtures exact-row parity (MANIFEST expected
   output), round-trip against oracle on generated nested/typed documents.
4. **P6d — JSON writer + COPY json (G9)** · M
   `COPY ... TO (FORMAT json, ARRAY bool)` byte-parity (`[\n\t{...}\n]\n` probed);
   nested + JSON-typed columns; partitioned json write accept (P6f dependency for
   PARTITION_BY; can land behind the shared dataset writer).
5. **P6e — COPY FROM + table-function surface (G17, G19)** · M
   COPY FROM (csv/parquet/json + options), `read_csv_auto` alias, `sniff_csv`,
   `parquet_scan` alias, `read_text`/`read_blob`, extension routing
   (`.json`→json reader — also unblocks `bux` `.json` open). Tests: COPY FROM
   round-trips through each format; error-text parity for unknown formats.
6. **P6f — datasets: glob, hive, union_by_name, partitioned writes (G13, G20)** · M
   Shared `storage/dataset.blood` walker; PARTITION_BY/OVERWRITE/APPEND/
   WRITE_PARTITION_COLUMNS for all three writers; hive_partitioning read + filename.
   Tests: oracle hive round-trip (`region=a/data_0.parquet` layout probed), glob +
   union_by_name mixed-schema error parity.
7. **P6g — Parquet nested read (G10)** · XL, starts after P1 types v3 lands
   Schema tree + def/rep level decode; LIST/STRUCT/MAP first (v20 `nested.parquet` is
   the acceptance fixture), then TIME_NS/DECIMAL38 (v20 `temporal_ns.parquet`,
   `decimal20.parquet`), VARIANT last (v20 `variant.parquet`, needs W4/W6 value model).
   Tests: the four v20 parquet fixtures row-exact; oracle round-trip on every nested
   type shape buckdb writes.
8. **P6h — Parquet writer codecs + options, metadata fns, pruning (G11, G12, G14, G15)** · L/XL
   Snappy write (port from `snappy.blood` read code), zstd/gzip via std.compress,
   LZ4_RAW write, Brotli read+write (vendored port; can ship read-only first with
   explicit `NotImplemented` for write); multi-row-group + stats records; the five
   metadata table functions; row-group stats pruning in `ParquetSource` (needs P3).
   Tests: per-codec write→oracle-read and oracle-write→our-read (all 7 codecs probed
   writable on 2.0.1); metadata function rows vs `parquet_metadata` output shape.
9. **P6i — Arrow IPC (G16)** · L
   Reuse `pkg/arrow` if it has flatbuffer/type defs (verify at slice start); file+stream
   read, file write; pyarrow 27.0.0 round-trip is the oracle (DuckDB oracle has no arrow
   extension — see §2.4). Accept `.arrow` in binder routing and bux open.
10. **P6j — EXPORT/IMPORT DATABASE (G21, G22)** · M, after P5 catalog
    EXPORT (schema.sql/load.sql + per-table parquet), IMPORT, `read_duckdb()` TF.
    Tests: EXPORT from buckdb → oracle IMPORT → row-exact; oracle EXPORT (probed
    layout: `et.parquet`, `schema.sql`, `load.sql`) → buckdb IMPORT.

Ordering rationale: write-side options (P6a) are the cheapest parity wins and
de-risk the option-plumbing pattern every later slice reuses; JSON follows immediately
because fixtures exist and P1 JSON type is the only dependency; nested parquet (P6g) is
the long pole and should start its schema-tree work as soon as P1 types freeze; Arrow is
independent and parallelizable with P6g; EXPORT/IMPORT needs P5. P3 streaming turns G4
on but no slice blocks on it.

---

## 5. Test strategy

- **Fixtures:** `tests/fixtures/v20/*` are acceptance fixtures — `nested.parquet`,
  `variant.parquet`, `decimal20.parquet`, `temporal_ns.parquet` (read), `sample.json`,
  `sample.ndjson` (read), `sample.arrow` (pyarrow-verified; oracle-impossible noted in
  MANIFEST), `collation_sample.txt` (CSV with explicit columns). Add
  `tests/fixtures/v20/gen/` (committed, generated by `tests/gen_fixtures_v20.py`-style
  script): per-codec parquet files, optionized CSVs, hive-partitioned dataset, JSON
  array + NDJSON writer outputs, arrow stream file.
- **Round-trip rule:** every format option implemented must pass both directions —
  (a) buckdb writes → DuckDB 2.0.1 reads (values identical), (b) oracle writes →
  buckdb reads. Run via `tests/parity.py` harness with oracle path from env
  (`~/.venvs/duckdb-2.0/bin/python` default, per plan §3.1 P0).
- **Unit level:** `storage/storage_tests.blood` for dialect/parser edge cases (quote
  escaping, `""` vs empty vs NULLSTR, ns timestamp formatting, Brotli decode vectors,
  Arrow IPC buffer decode) so failures don't need the oracle.
- **Exit gate (plan §3 P6):** reader parses every file the oracle does in the test
  corpus; the format round-trip matrix green; xz/bz2/`file_row_number`/CSV-on-read
  decompression of parquet deliberately matched as unsupported with oracle error text.

---

## 6. Unverified / open questions

1. Bloom filters: DuckDB 2.0.1's `parquet_bloom_probe` returned a row with
   `may_exist=false` on a freshly written file — whether 2.0.1 **writes** bloom filters
   by default (or at all, absent a COPY option) is unconfirmed; the reader side (G14
   probe + G15 pruning) should be built against hand-made bloom-filter fixtures first.
2. Brotli read/write in buckdb assumes a hand-portable decoder; no Blood implementation
   surveyed — size/risk for G11's Brotli portion is a guess until a spike runs.
3. `pkg/arrow` contents were not inspected (unwired per audit); G16's "reuse" claim
   needs a slice-start check of what flatbuffer/type code already exists.
4. `csv.Options` std-lib surface (which fields beyond rfc4180's are settable) was not
   read directly from the std package source — G1's "already carries delim/quote/escape"
   must be confirmed before sizing the CsvDialect work.
5. DuckDB 2.0 JSON deltas beyond "statically linked + cannot be unloaded" (verified by
   probe + docs) — e.g. sniffer changes in `read_json` between 1.4 and 2.0 — were not
   diffed against 1.4 behavior; treat 2.0.1 probe results as the only contract.
6. `EXPORT DATABASE` beyond FORMAT parquet (csv/json formats, `COMPRESSION`) — only
   parquet+zstd probed; `IMPORT DATABASE` not executed from the oracle side in this
   session (P6j gate).
7. Exact DuckDB source-tag behavior for ROW_GROUP_SIZE_BYTES units, FILE_SIZE_BYTES
   chunking, and ORDER_BY data-page ordering internals — accepted options and end effects
   probed, internal splitting unverified.
8. Whole-file streaming/memory behavior (G4) sized but not measured against P3's morsel
   interface, which does not exist yet.
