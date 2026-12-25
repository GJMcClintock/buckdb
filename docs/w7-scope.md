# W7 scope — table functions + metadata/introspection + pragma (140 names)

Status: **W7 table-function dispatch hook + in-memory catalog metadata/pragma subset implemented.**
W7-owned files touched: `docs/w7-scope.md`, `functions/w7_registry.blood`,
`functions/w7_ext.blood`, `functions/w7_tables.blood`, `functions/functions_w7_tests.blood`,
`functions/functions_w7_tables_tests.blood`, `tests/cases_w7.py`, plus the owned shared
hooks in `planner/bind.blood`, `planner/plan.blood` (no new node fields needed — reused
`Node.TableFunction`) and `exec/exec.blood`. No parser/storage/other-wave files edited;
no commit/push.

Oracle: DuckDB **2.0.1** (`/home/garrett/.venvs/duckdb-2.0/bin/python`,
`duckdb.__version__ == "2.0.1"`). Cross-check queries: live `duckdb_functions()`
(3,327 raw rows / 932 scalar+macro names) plus the audit dump
(`docs/audits/duckdb-2.0-missing-functions.md` §2.14–2.16, `duck20_catalog.json`).
All **140/140** names in the audit list are present in the 2.0.1 catalog.

## 0. Count reconciliation (exact 140-name inventory)

| Bucket | Names | Catalog function_type (unique names) | Catalog rows (audit dump) | New in 2.0 |
|---|---:|---|---:|---:|
| Table functions | **54** | table 53 + table_macro 1 (`histogram_values`) | 79 | 14 |
| Metadata / introspection | **49** | table 47 + table_macro 2 (`duckdb_logs_parsed`, `duckdb_profiling_settings`) | 50 | 13 |
| Pragma / settings commands | **37** | pragma 37 (+4 names also carry table overloads) | 42 | 0 |
| **Total unique names** | **140** | table 104, table_macro 3, pragma 37 | 171 | **27** |

- Live `duckdb_functions()` returns **197** rows for these 140 names (parameter-type
  overload variants); collapsing rows that share name/type/parameter names gives
  **171** rows — exactly the audit-dump count (131 table + 3 table_macro + 37 pragma).
- Four names are shared between the pragma and table catalog rows:
  `disable_profiling`, `enable_profiling`, `force_checkpoint`,
  `json_execute_serialized_sql` (counted once in the 140; 37 pragma names, 104 unique
  table-type names).
- Pragma bucket excludes `version`, which is a scalar+pragma name counted in W2
  `system_info`; `version()` is already implemented by W2 (`functions/system_ext.blood`).
- The 27 new-in-2.0 names are the 14 table + 13 metadata names marked **new 2.0** in
  the tables below; no pragma name is new in 2.0.
- Signature notation below is from live `duckdb_functions()` (`(param TYPE)`), with
  `… N more option params` collapsing long option tails; output schemas for zero-arg /
  simple-arg table functions were probed with `DESCRIBE SELECT * FROM fn(...)` and are
  listed in §5. Table functions report `return_type = NULL` in 2.0.1 `duckdb_functions()`.

## 1. Scalar feasibility probe (what W7 can implement in wave scalar files)

**Result: 0 of the 140 names are scalar-callable in DuckDB 2.0.1.** Every catalog row
for the 140 names has `function_type` in `{table, table_macro, pragma}`; there is no
`scalar` or `macro` row. Probes:

| Probe | DuckDB 2.0.1 result | buckdb today |
|---|---|---|
| `SELECT version()` | `v2.0.1` | `v2.0.1` (W2 `system_ext`, core `scalar_exists`) |
| `SELECT current_schema()` | `main` | `main` (W2) |
| `SELECT current_catalog(), current_database()` | `memory`, `memory` | same (W2) |
| `SELECT current_schemas(false)` / `current_schemas(true)` | `[]` / `['main','main','main','pg_catalog']` | same (W2) |
| `SELECT current_user(), session_user()` | `duckdb`, `duckdb` | same (W2) |
| `SELECT current_setting('timezone')` | `Etc/UTC` | `Etc/UTC` (W2) |
| `SELECT current_setting('threads')` | `8` (host CPU count) | Binder/Catalog error: unrecognized configuration parameter (P8 settings gap) |
| `SELECT current_setting('memory_limit')` | `15.1 GiB` | same P8 gap |
| `SELECT typeof(1), pg_typeof(1)` | `INTEGER`, `integer` | same (core + W9) |
| `SELECT pg_typeof(1.5::DECIMAL(10,2))` | `decimal(10,2)` | same (W9) |
| `SELECT pg_size_pretty(1024), format_type(23,NULL), format_pg_type('DOUBLE','x')` | `1.0 KiB`, `int4`, `float8` | same (W9) |
| `SELECT map_to_pg_oid('int'), map_type_id_to_pg_oid(13)` | `23`, `23` | same (W9) |
| `SELECT in_search_path('memory','main'), get_block_size('memory')` | `true`, `0` | same (W2) |
| `SELECT pg_my_temp_schema(), pg_is_other_temp_schema(1)` | `0`, `false` | same (W9) |
| `SELECT pragma_version()` | Binder Error: `Function "pragma_version" is a table function but it was used as a scalar function. This function has to be called in a FROM clause (similar to a table).` | Catalog Error: scalar function does not exist |
| `SELECT duckdb_functions()` | same Binder Error (`duckdb_functions`) | Catalog Error: scalar function does not exist |
| `SELECT * FROM pragma_version()` | 1 row: `('v2.0.1','8d78114e90','Cyanoptera')` | Catalog Error: Table Function with name pragma_version does not exist |
| `SELECT * FROM pragma_platform()` / `pragma_user_agent()` | `linux_amd64` / `duckdb/v2.0.1(linux_amd64) python/3.14` | table function absent |
| `SELECT * FROM pragma_collations()` | 144 rows (`aa`, ...) | table function absent |
| `PRAGMA version` / `CALL pragma_version()` | executes as table function | parser accepts (`Stmt.Pragma` / `Stmt.Call`); `plan_stmt_raw` returns NotImplemented: `this statement is not implemented yet` |

- **Pure `duckdb_*` scalar functions in 2.0.1: none.** All 38 `duckdb_*` metadata
  names, 2 metadata table macros, and 9 `pragma_*` wrappers are table/table_macro.
- **`pragma_*` scalar functions in 2.0.1: none.** All 37 pragma names in the catalog
  are `function_type = pragma` (four also have table overloads); every `SELECT name()`
  and plausible-arg scalar probe fails with the table-function Binder Error above.
- `pg_typeof`-style helpers named in the task are already owned by W9
  (`pg_typeof`, `format_type`, `format_pg_type`, `map_to_pg_oid`,
  `map_type_id_to_pg_oid`, `pg_size_pretty`, `pg_is_other_temp_schema`, ...), and
  `version`/`current_*` by W2/core. W7 must not duplicate or override them.
- `w7_scalar_exists` therefore claims nothing; `w7_return_type` / `w7_arity_ok` return
  `.None`; `w7_null_special` is false. The only feasible W7 scalar work today is
  boundary documentation + regression tests (done in `tests/cases_w7.py` and
  `functions/functions_w7_tests.blood`).

## 2. Shared needs (exact hooks required before any W7 table/pragma name can land)

1. **Planner table-function hook (`HOOK`)** — `planner/bind.blood` `bind_table_ref`
   `.TableFunction` currently hardcodes `read_csv`, `read_parquet`,
   `generate_series`, `range`; everything else fails `Catalog Error: Table Function
   with name ... does not exist`. Needed: a generic dispatch (e.g. call a
   `bd.functions.w7_table_*` / registry resolver) returning a relation schema or a
   new `Node` kind, including table-macro expansion (`histogram_values`,
   `duckdb_logs_parsed`, `duckdb_profiling_settings`), named/optional args, dynamic
   SQL `query`/`query_table`, and aliases (`parquet_scan` → `read_parquet`,
   `pragma_table_info` → catalog).
2. **Executor table-scan hook (`EXEC`)** — `exec/exec.blood` has no generic
   table-function execution node (only `ScanFile`, `TableFunction` for
   generate_series/range at lines ~3883–3905). Needed: materialize table rows for
   metadata/pragma/file readers, including nested STRUCT/LIST/MAP/BLOB columns
   (parquet metadata, `duckdb_functions`, `duckdb_types`, ...).
3. **PRAGMA/CALL statement dispatch (`STMT`)** — `Stmt.Pragma` and `Stmt.Call` are
   parsed (`parser/parse_stmt.blood:1264`, `:1298`) but `plan_stmt_raw`
   (`planner/bind.blood:57–338`) has no arms for them and falls into the default
   `NotImplemented` at line 338. Needed to expose the 37 pragma/settings commands and
   the `call pragma_*()` form; even a stub should return a deliberate error for
   unimplemented toggles.
4. **P2 catalog metadata** — schemas/databases/tables/columns/views/constraints/
   indexes/sequences/dependencies/functions/types/keywords; `duckdb_tables`,
   `duckdb_columns`, `duckdb_schemas`, `duckdb_views`, `duckdb_databases`,
   `duckdb_functions`, `duckdb_types`, `pragma_table_info`, `show*`, `table_info`.
5. **P5 storage/transactions** — `.duckdb` v2 reader metadata (`read_duckdb`),
   sequences (`duckdb_sequences`), checkpoint/WAL (`checkpoint`, `force_checkpoint`,
   `database_size`, `storage_info`, `pragma_storage_info`, `copy_database`).
6. **P6 formats/IO** — Parquet footer/page-index/bloom metadata (8 names), JSON/NDJSON
   readers + sniffer (10), CSV sniffer/single-file readers (6), `glob`, `read_text`,
   `read_blob`, `pg_timezone_names`/ICU data where applicable; Parquet/CSV
   `read_single_*` and `read_csv_auto`/`sniff_csv` require option plumbing.
7. **P8 settings/registry/logging** — 37 pragma commands, `duckdb_settings`,
   `duckdb_extensions`, `duckdb_optimizers`, external resources/grammar extensions,
   secrets/logging/profiling tables and `current_setting` beyond timezone.
8. **W5 JSON / W6 histogram** — `json_each`/`json_tree`/`read_json*` need W5 JSON
   parser/path; `histogram_values` needs W6 `histogram` + table-macro expansion.
9. **P1/P3** — tzdata/ICU calendars (`pg_timezone_names`, `icu_calendar_names`),
   memory/temp files/optimizers (`duckdb_memory`, `duckdb_temporary_files`,
   `duckdb_optimizers`), vector fixture tables (`test_vector_types`).

## 3. Parallel lane breakdown

All lanes are blocked on `HOOK` (+ `EXEC`/`STMT` for execution/statements), so the
shared-hook owner lands first; after that, lanes own disjoint name groups and can be
built in parallel with no file overlap (add lane-owned files if needed; keep W7
scalar hooks untouched). Suggested order: **0 → 1 → (2/3/5/6) → 4**; metadata and
file/parquet lanes are the highest leverage for tool compatibility.

| Lane | Names | Scope | Hard dependencies | Status |
|---|---:|---|---|---|
| **W7-0** | 0 | scalar feasibility probe / boundary tests | core `scalar.blood` + W2/W9 ownership | **done** (this doc/tests) |
| **W7-T1** | 8 | Parquet metadata/readers (`parquet_*`) | `HOOK`+`EXEC`; P6 Parquet footer/page-index/bloom; existing `storage.parquet_schema`; nested row renderer | deferred |
| **W7-T2** | 10 | JSON/NDJSON readers (`json_each`, `json_tree`, `read_json*`, `read_ndjson*`, `read_single_json_file`) | `HOOK`+`EXEC`; W5 JSON parser/path/sniffer; P6 reader | deferred |
| **W7-T3** | 15 | File IO / table-query (`glob`, `read_text`/`read_blob`, `read_csv_auto`, `sniff_csv`, `read_single_*`, `read_duckdb`, `repeat_row`, `unnest`; Arrow/Python interop) | `HOOK`+`EXEC`; P6 CSV/Parquet/glob/file readers + sniffer; P5 v2 reader; `query`/`query_table` binder; Arrow/Python deferred | deferred |
| **W7-T4** | 21 | System/admin/query/test (`checkpoint`, logging toggles, external resources, grammar extensions, `query`/`query_table`, `summary`, `seq_scan`, `test_*`, `which_secret`, `pg_timezone_names`, `icu_calendar_names`, `histogram_values`) | `HOOK`+`EXEC`; P5/P8/P1/P3/W6; most can be deliberate stubs/deferred | deferred |
| **W7-E1** | 21 | Core catalog metadata tables (`duckdb_tables`/`columns`/`schemas`/`views`/`databases`/`functions`/`types`/`settings`/`extensions`/`keywords`/`indexes`/`constraints`/`sequences`/`dependencies`/`table_sample`/`memory`/`optimizers`/`temporary_files`/`variables`/`connection_count`/`approx_database_count`) | `HOOK`+`EXEC`; P2 catalog + P1/P3/P5/P8 metadata sources | deferred |
| **W7-E2** | 19 | Subsystem/empty-schema metadata tables + 2 table macros (`duckdb_available_metrics`, `duckdb_coordinate_systems`, `duckdb_dialects`, `duckdb_eviction_queues`, `duckdb_extension_repositories`, `duckdb_external_*`, `duckdb_grammar_extensions`, `duckdb_live_query_metrics`, `duckdb_log*`, `duckdb_prepared_statements`, `duckdb_secret*`, `duckdb_triggers`, `duckdb_logs_parsed`, `duckdb_profiling_settings`) | `HOOK`+`EXEC`; mostly empty-schema until P8/P7/P3 subsystems land | deferred |
| **W7-E3** | 9 | `pragma_*` table wrappers (`pragma_collations`, `pragma_database_size`, `pragma_metadata_info`, `pragma_platform`, `pragma_show`, `pragma_storage_info`, `pragma_table_info`, `pragma_user_agent`, `pragma_version`) | `HOOK`+`EXEC`; P2 catalog + P5/P8; `pragma_version`/`platform`/`user_agent` are constant rows | deferred |
| **W7-P** | 37 | Pragma/settings commands (`show*`, `table_info`, `database_*`, `storage_info`, `metadata_info`, `collations`, `platform`, `user_agent`, `functions`, toggles, `verify_*`, `extension_versions`, `force_checkpoint`, `add_parquet_key`, `copy_database`, `import_database`, `json_execute_serialized_sql`) | `STMT` (+ `HOOK` for shared table overloads); P8 settings; P5/P6 for checkpoint/copy/parquet key | deferred |

## 4. Per-name inventory, signatures, dependencies

Legend: `HOOK` planner table-function hook, `EXEC` executor table scan, `STMT`
PRAGMA/CALL statement dispatch; `P2` catalog metadata, `P5` storage/txn, `P6`
formats/IO, `P8` settings/registry/logging, `P1` types/tzdata, `P3` execution/memory,
`W5` JSON, `W6` histogram, `W9c` collations. Lane names match §3.


## Table functions (54)
| # | name | type | oracle signature (param type) | new | lane | dependencies |
|--:|---|---|---|---|---|---|
| 1 | `parquet_bloom_probe` | table | `(path VARCHAR, column_name VARCHAR, value ANY)<br>(paths ANY[], column_name VARCHAR, value ANY)<br>(path VARIANT, column_name VARCHAR, value ANY)` |  | T1 parquet | P6 parquet footer/bloom; HOOK; EXEC; nested table rows |
| 2 | `parquet_file_metadata` | table | `(path VARCHAR)<br>(paths ANY[])<br>(path VARIANT)` |  | T1 parquet | P6 parquet footer; HOOK; EXEC; nested table rows |
| 3 | `parquet_full_metadata` | table | `(path VARCHAR)<br>(paths ANY[])<br>(path VARIANT)` | **new 2.0** | T1 parquet | P6 parquet footer/page-index (2.0-new); HOOK; EXEC |
| 4 | `parquet_kv_metadata` | table | `(path VARCHAR)<br>(paths ANY[])<br>(path VARIANT)` |  | T1 parquet | P6 parquet footer KV; HOOK; EXEC |
| 5 | `parquet_metadata` | table | `(path VARCHAR)<br>(paths ANY[])<br>(path VARIANT)` |  | T1 parquet | P6 parquet footer; HOOK; EXEC |
| 6 | `parquet_page_index` | table | `(path VARCHAR)<br>(paths ANY[])<br>(path VARIANT)` | **new 2.0** | T1 parquet | P6 parquet page index (2.0-new); HOOK; EXEC |
| 7 | `parquet_scan` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 19 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 19 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 19 more option params)` |  | T1 parquet | alias of read_parquet (existing); HOOK only |
| 8 | `parquet_schema` | table | `(path VARCHAR)<br>(paths ANY[])<br>(path VARIANT)` |  | T1 parquet | storage.parquet_schema exists; HOOK; EXEC |
| 9 | `json_each` | table | `(json VARCHAR)<br>(json VARCHAR, path VARCHAR)<br>(json JSON)<br>(json JSON, path VARCHAR)` |  | T2 json | W5 JSON parser/path; HOOK; EXEC |
| 10 | `json_tree` | table | `(json VARCHAR)<br>(json VARCHAR, path VARCHAR)<br>(json JSON)<br>(json JSON, path VARCHAR)` |  | T2 json | W5 JSON parser/path; HOOK; EXEC |
| 11 | `read_json` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 12 | `read_json_auto` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 13 | `read_json_objects` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 11 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 11 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 11 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 14 | `read_json_objects_auto` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 11 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 11 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 11 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 15 | `read_ndjson` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 16 | `read_ndjson_auto` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 27 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 27 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 17 | `read_ndjson_objects` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 11 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 11 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 11 more option params)` |  | T2 json | W5 JSON parser/sniffer; P6 reader; HOOK; EXEC |
| 18 | `read_single_json_file` | table | `(file ANY, maximum_object_size UINTEGER, ignore_errors BOOLEAN, … 18 more option params)` | **new 2.0** | T2 json | W5 JSON parser; P6 single-file reader (2.0-new); HOOK; EXEC |
| 19 | `arrow_scan` | table | `()` |  | T3 file/query | P6 Arrow/Python bindings absent; defer |
| 20 | `arrow_scan_dumb` | table | `()` |  | T3 file/query | P6 Arrow/Python bindings absent; defer |
| 21 | `glob` | table | `(pattern VARCHAR)<br>(pattern ANY[])<br>(pattern VARIANT)` |  | T3 file/query | P6 filesystem glob; HOOK; EXEC |
| 22 | `pandas_scan` | table | `()` |  | T3 file/query | P6 Arrow/Python bindings absent; defer |
| 23 | `python_arrow_scan` | table | `()` | **new 2.0** | T3 file/query | P6 Arrow/Python bindings absent; defer |
| 24 | `python_map_function` | table | `(col0 TABLE)` |  | T3 file/query | P6 Arrow/Python bindings absent; defer |
| 25 | `read_blob` | table | `(path VARCHAR, allow_empty BOOLEAN)<br>(paths ANY[], allow_empty BOOLEAN)<br>(path VARIANT, allow_empty BOOLEAN)` |  | T3 file/query | P6 file content/metadata; HOOK; EXEC |
| 26 | `read_csv_auto` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 53 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 53 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 53 more option params)` |  | T3 file/query | P6 CSV sniffer/dialect options; HOOK; EXEC |
| 27 | `read_duckdb` | table | `(path VARCHAR, filename ANY, hive_partitioning BOOLEAN, … 9 more option params)<br>(paths ANY[], filename ANY, hive_partitioning BOOLEAN, … 9 more option params)<br>(path VARIANT, filename ANY, hive_partitioning BOOLEAN, … 9 more option params)` | **new 2.0** | T3 file/query | P5 .duckdb v2 reader (2.0-new); HOOK; EXEC |
| 28 | `read_single_csv_file` | table | `(file ANY, sep VARCHAR, delim VARCHAR, … 44 more option params)` | **new 2.0** | T3 file/query | P6 single-file CSV (2.0-new); HOOK; EXEC |
| 29 | `read_single_parquet_file` | table | `(file ANY, binary_as_string BOOLEAN, debug_use_openssl BOOLEAN, … 9 more option params)` | **new 2.0** | T3 file/query | P6 single-file parquet (2.0-new); HOOK; EXEC |
| 30 | `read_text` | table | `(path VARCHAR, allow_empty BOOLEAN)<br>(paths ANY[], allow_empty BOOLEAN)<br>(path VARIANT, allow_empty BOOLEAN)` |  | T3 file/query | P6 file text; HOOK; EXEC |
| 31 | `repeat_row` | table | `(num_rows BIGINT)` |  | T3 file/query | range-like table source; HOOK; EXEC |
| 32 | `sniff_csv` | table | `(path VARCHAR, sep VARCHAR, delim VARCHAR, … 54 more option params)` |  | T3 file/query | P6 CSV sniffer; HOOK; EXEC |
| 33 | `unnest` | table | `(list ANY)` |  | T3 file/query | List/Struct values exist; HOOK; EXEC (list/struct expansion) |
| 34 | `add_grammar_extension` | table | `(col0 VARCHAR)` | **new 2.0** | T4 sys/admin | P8 grammar extension registry; HOOK; stub/defer |
| 35 | `checkpoint` | table | `()<br>(database VARCHAR)` |  | T4 sys/admin | P5 WAL/checkpoint; HOOK; EXEC |
| 36 | `create_external_resource` | table | `(type VARCHAR, params MAP(VARCHAR, VARCHAR), resource_name VARCHAR, handle ANY, teardown_on_failure BOOLEAN, timeout_seconds BIGINT, poll_interval_seconds BIGINT)` | **new 2.0** | T4 sys/admin | P8 external resources; stub/defer |
| 37 | `deregister_external_resource` | table | `(name VARCHAR)` | **new 2.0** | T4 sys/admin | P8 external resources; stub/defer |
| 38 | `destroy_external_resource` | table | `(deleter_function VARCHAR, payload ANY)` | **new 2.0** | T4 sys/admin | P8 external resources; stub/defer |
| 39 | `disable_logging` | table | `()` |  | T4 sys/admin | P8 logging; stub/defer |
| 40 | `enable_logging` | table | `(level VARCHAR, storage VARCHAR, storage_config ANY, storage_path VARCHAR, storage_normalize BOOLEAN, storage_buffer_size UBIGINT)` |  | T4 sys/admin | P8 logging; stub/defer |
| 41 | `histogram_values` | table_macro | `(source None, col_name None, bin_count None, technique None)` |  | T4 sys/admin | W6 histogram aggregate; table_macro expansion; defer |
| 42 | `icu_calendar_names` | table | `()` |  | T4 sys/admin | P1/P3 ICU calendar data; HOOK; EXEC |
| 43 | `pg_timezone_names` | table | `()` |  | T4 sys/admin | P1 tzdata; HOOK; EXEC |
| 44 | `query` | table | `(query VARCHAR)` |  | T4 sys/admin | P2 parse/bind dynamic SQL; HOOK; recursion guard |
| 45 | `query_table` | table | `(table_name VARCHAR)<br>(table_names VARCHAR[])<br>(table_names VARCHAR[], by_name BOOLEAN)<br>(table_name VARCHAR, by_name BOOLEAN)` |  | T4 sys/admin | P2 catalog relation resolve; HOOK |
| 46 | `register_external_resource` | table | `(type VARCHAR, name VARCHAR, handle MAP(VARCHAR, VARCHAR), uri VARCHAR, attached_db_type VARCHAR, deleter_function VARCHAR)` | **new 2.0** | T4 sys/admin | P8 external resources; stub/defer |
| 47 | `register_external_resource_type` | table | `(name VARCHAR, kind VARCHAR, create_function VARCHAR, status_function VARCHAR, destroy_function VARCHAR, resolve_function VARCHAR, list_function VARCHAR)` | **new 2.0** | T4 sys/admin | P8 external resources; stub/defer |
| 48 | `remove_grammar_extension` | table | `(col0 VARCHAR)` | **new 2.0** | T4 sys/admin | P8 grammar extension registry; HOOK; stub/defer |
| 49 | `seq_scan` | table | `()` |  | T4 sys/admin | P3 internal scan test fixture; not oracle-callable directly; defer |
| 50 | `summary` | table | `(input TABLE)` |  | T4 sys/admin | P2/P7 plan summary; HOOK; EXEC |
| 51 | `test_all_types` | table | `(use_large_enum BOOLEAN, use_large_bignum BOOLEAN)` |  | T4 sys/admin | P1/P3 type/vector fixtures; HOOK; EXEC |
| 52 | `test_vector_types` | table | `(column ANY, all_flat BOOLEAN)` |  | T4 sys/admin | P1/P3 type/vector fixtures; HOOK; EXEC |
| 53 | `truncate_duckdb_logs` | table | `()` |  | T4 sys/admin | P8 logging; stub/defer |
| 54 | `which_secret` | table | `(path VARCHAR, type VARCHAR)` |  | T4 sys/admin | P8 secrets; stub/defer |

## Metadata / introspection (49)
| # | name | type | oracle signature (param type) | new | lane | dependencies |
|--:|---|---|---|---|---|---|
| 1 | `duckdb_approx_database_count` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 2 | `duckdb_available_metrics` | table | `()` | **new 2.0** | M2 subsystem | P8/P3 metrics subsystem; empty schema/defer |
| 3 | `duckdb_columns` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 4 | `duckdb_connection_count` | table | `()` | **new 2.0** | M1 catalog | P8 session counters (2.0-new); HOOK; EXEC |
| 5 | `duckdb_constraints` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 6 | `duckdb_coordinate_systems` | table | `()` | **new 2.0** | M2 subsystem | P1/P8 CRS registry (2.0-new); empty schema/defer |
| 7 | `duckdb_databases` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 8 | `duckdb_dependencies` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 9 | `duckdb_dialects` | table | `()` | **new 2.0** | M2 subsystem | P8 grammar dialect registry (2.0-new); empty schema/defer |
| 10 | `duckdb_eviction_queues` | table | `()` | **new 2.0** | M2 subsystem | P3/P8 external cache (2.0-new); empty schema/defer |
| 11 | `duckdb_extension_repositories` | table | `()` | **new 2.0** | M2 subsystem | P8 extension repos (2.0-new); empty schema/defer |
| 12 | `duckdb_extensions` | table | `()` |  | M1 catalog | P8 static extension registry; HOOK; EXEC |
| 13 | `duckdb_external_file_cache` | table | `()` |  | M2 subsystem | P6/P8 external cache (2.0-new); empty schema/defer |
| 14 | `duckdb_external_resource_types` | table | `()` | **new 2.0** | M2 subsystem | P8 external resources (2.0-new); empty schema/defer |
| 15 | `duckdb_external_resources` | table | `(discover BOOLEAN, type VARCHAR)` | **new 2.0** | M2 subsystem | P8 external resources (2.0-new); empty schema/defer |
| 16 | `duckdb_functions` | table | `()` |  | M1 catalog | P2/P4 function catalog introspection; HOOK; EXEC |
| 17 | `duckdb_grammar_extensions` | table | `()` | **new 2.0** | M2 subsystem | P8 grammar extensions (2.0-new); empty schema/defer |
| 18 | `duckdb_indexes` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 19 | `duckdb_keywords` | table | `()` |  | M1 catalog | P2 lexer keyword list; HOOK; EXEC |
| 20 | `duckdb_live_query_metrics` | table | `()` | **new 2.0** | M2 subsystem | P8/P3 metrics subsystem; empty schema/defer |
| 21 | `duckdb_log_contexts` | table | `()` |  | M2 subsystem | P8 logging; empty schema/defer |
| 22 | `duckdb_logs` | table | `(denormalized_table BOOLEAN)` |  | M2 subsystem | P8 logging; empty schema/defer |
| 23 | `duckdb_memory` | table | `()` |  | M1 catalog | P3 memory/temp files; HOOK; EXEC |
| 24 | `duckdb_optimizers` | table | `()` |  | M1 catalog | P3 optimizer pass list; HOOK; EXEC |
| 25 | `duckdb_prepared_statements` | table | `()` |  | M2 subsystem | P3/P7 prepared statements; empty schema/defer |
| 26 | `duckdb_schemas` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 27 | `duckdb_secret_type_parameters` | table | `()` | **new 2.0** | M2 subsystem | P8 secrets; empty schema/defer |
| 28 | `duckdb_secret_types` | table | `()` |  | M2 subsystem | P8 secrets; empty schema/defer |
| 29 | `duckdb_secrets` | table | `(redact BOOLEAN)` |  | M2 subsystem | P8 secrets; empty schema/defer |
| 30 | `duckdb_sequences` | table | `()` |  | M1 catalog | P5 sequences; HOOK; EXEC |
| 31 | `duckdb_settings` | table | `(debug BOOLEAN, deprecated BOOLEAN, include_all BOOLEAN)` |  | M1 catalog | P8 settings list; HOOK; EXEC |
| 32 | `duckdb_table_sample` | table | `(table_name VARCHAR)` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 33 | `duckdb_tables` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 34 | `duckdb_temporary_files` | table | `()` |  | M1 catalog | P3 memory/temp files; HOOK; EXEC |
| 35 | `duckdb_triggers` | table | `()` | **new 2.0** | M2 subsystem | P7 triggers (2.0-new); empty schema/defer |
| 36 | `duckdb_types` | table | `()` |  | M1 catalog | P1/P2 type catalog; HOOK; EXEC |
| 37 | `duckdb_variables` | table | `()` |  | M1 catalog | P8/session variables; HOOK; EXEC |
| 38 | `duckdb_views` | table | `()` |  | M1 catalog | P2 catalog metadata; HOOK; EXEC |
| 39 | `duckdb_logs_parsed` | table_macro | `(log_type None)` |  | M2 subsystem | P8 logging; table_macro expansion; defer |
| 40 | `duckdb_profiling_settings` | table_macro | `()` | **new 2.0** | M2 subsystem | P8 profiling settings; table_macro expansion (2.0-new); defer |
| 41 | `pragma_collations` | table | `()` |  | M3 pragma tbl | P8/W9c collation list; HOOK; EXEC |
| 42 | `pragma_database_size` | table | `()` |  | M3 pragma tbl | P5 storage size; P8; HOOK; EXEC |
| 43 | `pragma_metadata_info` | table | `()<br>(database VARCHAR)` |  | M3 pragma tbl | P5 metadata; HOOK; EXEC |
| 44 | `pragma_platform` | table | `()` |  | M3 pragma tbl | static platform string; HOOK; EXEC |
| 45 | `pragma_show` | table | `(table_name VARCHAR)` |  | M3 pragma tbl | P8 settings/P2 relation args; HOOK; EXEC |
| 46 | `pragma_storage_info` | table | `(table_name VARCHAR, include_segment_info BOOLEAN, loaded_segments_only BOOLEAN)` |  | M3 pragma tbl | P5 storage metadata; HOOK; EXEC |
| 47 | `pragma_table_info` | table | `(table_name VARCHAR)` |  | M3 pragma tbl | P2 catalog schema args; HOOK; EXEC |
| 48 | `pragma_user_agent` | table | `()` |  | M3 pragma tbl | static version/platform string; HOOK; EXEC |
| 49 | `pragma_version` | table | `()` |  | M3 pragma tbl | static v2.0.1/source-id/codename; HOOK; EXEC |

## Pragma / settings commands (37)
| # | name | type | oracle signature (param type) | new | lane | dependencies |
|--:|---|---|---|---|---|---|
| 1 | `add_parquet_key` | pragma | `(key_name VARCHAR, key VARCHAR)` |  | P pragma | P6 parquet keys; STMT; defer |
| 2 | `collations` | pragma | `()` |  | P pragma | P8/W9c collation list; STMT |
| 3 | `copy_database` | pragma | `(from_database VARCHAR, to_database VARCHAR)` |  | P pragma | P5 storage copy; P6 import/export; STMT; defer |
| 4 | `database_list` | pragma | `()` |  | P pragma | P2/P5 catalog; STMT |
| 5 | `database_size` | pragma | `()` |  | P pragma | P5 storage size; STMT |
| 6 | `disable_checkpoint_on_shutdown` | pragma | `()` |  | P pragma | P5/P8 settings; STMT |
| 7 | `disable_object_cache` | pragma | `()` |  | P pragma | P8 settings; STMT |
| 8 | `disable_optimizer` | pragma | `()` |  | P pragma | P8 settings; P3 optimizer; STMT |
| 9 | `disable_print_progress_bar` | pragma | `()` |  | P pragma | P8 settings; STMT |
| 10 | `disable_profile` | pragma | `()` |  | P pragma | P8 profiling settings; STMT; enable/disable_profiling also table overloads (HOOK; EXEC) |
| 11 | `disable_profiling` | table/pragma | `()` |  | P pragma | P8 profiling settings; STMT; enable/disable_profiling also table overloads (HOOK; EXEC) |
| 12 | `disable_progress_bar` | pragma | `()` |  | P pragma | P8 settings; STMT |
| 13 | `disable_verification` | pragma | `()` |  | P pragma | P3/P8 verification/parallel settings; STMT |
| 14 | `disable_verify_parallelism` | pragma | `()` |  | P pragma | P3/P8 verification/parallel settings; STMT |
| 15 | `enable_checkpoint_on_shutdown` | pragma | `()` |  | P pragma | P5/P8 settings; STMT |
| 16 | `enable_object_cache` | pragma | `()` |  | P pragma | P8 settings; STMT |
| 17 | `enable_optimizer` | pragma | `()` |  | P pragma | P8 settings; P3 optimizer; STMT |
| 18 | `enable_print_progress_bar` | pragma | `()` |  | P pragma | P8 settings; STMT |
| 19 | `enable_profile` | pragma | `()` |  | P pragma | P8 profiling settings; STMT; enable/disable_profiling also table overloads (HOOK; EXEC) |
| 20 | `enable_profiling` | table/pragma | `(metrics VARCHAR, format VARCHAR, coverage VARCHAR, save_location VARCHAR, mode VARCHAR)<br>(metrics VARCHAR[], format VARCHAR, coverage VARCHAR, save_location VARCHAR, mode VARCHAR)<br>()` |  | P pragma | P8 profiling settings; STMT; enable/disable_profiling also table overloads (HOOK; EXEC) |
| 21 | `enable_progress_bar` | pragma | `()` |  | P pragma | P8 settings; STMT |
| 22 | `enable_verification` | pragma | `()` |  | P pragma | P3/P8 verification/parallel settings; STMT |
| 23 | `extension_versions` | pragma | `()` |  | P pragma | P8 extension registry; STMT |
| 24 | `force_checkpoint` | table/pragma | `()<br>(database VARCHAR)` |  | P pragma | P5 checkpoint; STMT; also table overloads (HOOK; EXEC) |
| 25 | `functions` | pragma | `()` |  | P pragma | P2/P4 function catalog listing; STMT; alias of duckdb_functions (HOOK) |
| 26 | `import_database` | pragma | `(path VARCHAR)` |  | P pragma | P6/P5 import; STMT; defer |
| 27 | `json_execute_serialized_sql` | table/pragma | `(serialized_sql VARCHAR)` |  | P pragma | W5 SQL/plan JSON serialization; P5/P7 exec; STMT; table overload (HOOK) |
| 28 | `metadata_info` | pragma | `()` |  | P pragma | P5 metadata; STMT; alias of pragma_metadata_info |
| 29 | `platform` | pragma | `()` |  | P pragma | static platform string; STMT; alias of pragma_platform |
| 30 | `show` | pragma | `(table_name VARCHAR)` |  | P pragma | P8 settings/P2 relation; STMT |
| 31 | `show_databases` | pragma | `()` |  | P pragma | P2/P5 catalog; STMT |
| 32 | `show_tables` | pragma | `()` |  | P pragma | P2 catalog; STMT |
| 33 | `show_tables_expanded` | pragma | `()` |  | P pragma | P2 catalog; STMT |
| 34 | `storage_info` | pragma | `(table_name VARCHAR)` |  | P pragma | P5 storage metadata; STMT; alias of pragma_storage_info |
| 35 | `table_info` | pragma | `(table_name VARCHAR)` |  | P pragma | P2 catalog; STMT; alias of pragma_table_info |
| 36 | `user_agent` | pragma | `()` |  | P pragma | static user-agent string; STMT; alias of pragma_user_agent |
| 37 | `verify_parallelism` | pragma | `()` |  | P pragma | P3/P8 verification/parallel settings; STMT |

## 5. Probed table output schemas (zero-arg / simple-arg functions)

`DESCRIBE SELECT * FROM fn(...)` against DuckDB 2.0.1 (parameterised probes use a
temp table `t(a INTEGER, b VARCHAR)` for `pragma_table_info`/`duckdb_table_sample`;
`arrow_scan`, `arrow_scan_dumb`, `pandas_scan`, `python_arrow_scan`, `seq_scan` and
`pragma_show('version')` cannot be described without bind inputs / an existing table).
These are the output schemas W7 table functions must render; nested columns use the
existing STRUCT/LIST/MAP renderer where present.

- `checkpoint`: Success BOOLEAN
- `disable_logging`: Success BOOLEAN
- `icu_calendar_names`: name VARCHAR
- `pg_timezone_names`: name VARCHAR, abbrev VARCHAR, utc_offset INTERVAL, is_dst BOOLEAN
- `truncate_duckdb_logs`: Success BOOLEAN
- `duckdb_approx_database_count`: approx_count UBIGINT
- `duckdb_available_metrics`: metric_name VARCHAR, metric_type VARCHAR, description VARCHAR, unit VARCHAR
- `duckdb_columns`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, table_name VARCHAR, table_oid BIGINT, column_name VARCHAR, column_index INTEGER, comment VARCHAR, internal BOOLEAN, column_default VARCHAR, is_nullable BOOLEAN, data_type VARCHAR, data_type_id BIGINT, character_maximum_length INTEGER, numeric_precision INTEGER, numeric_precision_radix INTEGER, numeric_scale INTEGER, tags MAP(VARCHAR, VARCHAR), is_generated BOOLEAN, generation_expression VARCHAR
- `duckdb_connection_count`: count UBIGINT
- `duckdb_constraints`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, table_name VARCHAR, table_oid BIGINT, constraint_index BIGINT, constraint_type VARCHAR, constraint_text VARCHAR, expression VARCHAR, constraint_column_indexes BIGINT[], constraint_column_names VARCHAR[], constraint_name VARCHAR, referenced_table VARCHAR, referenced_column_names VARCHAR[]
- `duckdb_coordinate_systems`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, crs_oid BIGINT, crs_name VARCHAR, auth_name VARCHAR, auth_code VARCHAR, projjson VARCHAR, wkt2_2019 VARCHAR
- `duckdb_databases`: database_name VARCHAR, database_oid BIGINT, path VARCHAR, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), internal BOOLEAN, type VARCHAR, readonly BOOLEAN, encrypted BOOLEAN, cipher VARCHAR, options MAP(VARCHAR, VARCHAR)
- `duckdb_dependencies`: classid BIGINT, objid BIGINT, objsubid INTEGER, refclassid BIGINT, refobjid BIGINT, refobjsubid INTEGER, deptype VARCHAR
- `duckdb_dialects`: dialect_name VARCHAR
- `duckdb_eviction_queues`: queue_index BIGINT, queue_type VARCHAR, approximate_size BIGINT, dead_nodes BIGINT, total_insertions BIGINT
- `duckdb_extension_repositories`: repository_name VARCHAR, prefix VARCHAR, type VARCHAR, key_fingerprints VARCHAR[], public_keys VARCHAR[], host VARCHAR
- `duckdb_extensions`: extension_name VARCHAR, loaded BOOLEAN, installed BOOLEAN, install_path VARCHAR, description VARCHAR, aliases VARCHAR[], extension_version VARCHAR, install_mode VARCHAR, installed_from VARCHAR, signature_key_fingerprint VARCHAR
- `duckdb_external_file_cache`: path VARCHAR, nr_bytes BIGINT, location BIGINT, loaded BOOLEAN, spilled BOOLEAN
- `duckdb_external_resource_types`: name VARCHAR, kind VARCHAR, create_function VARCHAR, status_function VARCHAR, destroy_function VARCHAR, resolve_function VARCHAR, list_function VARCHAR, origin VARCHAR
- `duckdb_functions`: database_name VARCHAR, database_oid VARCHAR, schema_name VARCHAR, function_name VARCHAR, alias_of VARCHAR, function_type VARCHAR, description VARCHAR, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), return_type VARCHAR, parameters VARCHAR[], parameter_types VARCHAR[], varargs VARCHAR, macro_definition VARCHAR, has_side_effects BOOLEAN, internal BOOLEAN, extension_name VARCHAR, function_oid BIGINT, examples VARCHAR[], stability VARCHAR, categories VARCHAR[]
- `duckdb_grammar_extensions`: name VARCHAR, description VARCHAR, active BOOLEAN
- `duckdb_indexes`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, index_name VARCHAR, index_oid BIGINT, table_name VARCHAR, table_oid BIGINT, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), is_unique BOOLEAN, is_primary BOOLEAN, expressions VARCHAR, sql VARCHAR
- `duckdb_keywords`: keyword_name VARCHAR, keyword_category VARCHAR
- `duckdb_live_query_metrics`: connection_id UBIGINT, metric_name VARCHAR, metric_value VARIANT
- `duckdb_log_contexts`: context_id UBIGINT, scope VARCHAR, connection_id UBIGINT, transaction_id UBIGINT, query_id UBIGINT, thread_id UBIGINT
- `duckdb_memory`: tag VARCHAR, memory_usage_bytes BIGINT, temporary_storage_bytes BIGINT
- `duckdb_optimizers`: name VARCHAR
- `duckdb_prepared_statements`: name VARCHAR, statement VARCHAR, parameter_types VARCHAR[], result_types VARCHAR[]
- `duckdb_schemas`: oid BIGINT, database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), internal BOOLEAN, sql VARCHAR, parent_schema VARCHAR, parent_schema_oid BIGINT
- `duckdb_secret_type_parameters`: type VARCHAR, provider VARCHAR, name VARCHAR, parameter_type VARCHAR, description VARCHAR
- `duckdb_secret_types`: type VARCHAR, default_provider VARCHAR, extension VARCHAR
- `duckdb_sequences`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, sequence_name VARCHAR, sequence_oid BIGINT, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), temporary BOOLEAN, start_value BIGINT, min_value BIGINT, max_value BIGINT, increment_by BIGINT, cycle BOOLEAN, last_value BIGINT, sql VARCHAR
- `duckdb_tables`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, table_name VARCHAR, table_oid BIGINT, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), internal BOOLEAN, temporary BOOLEAN, has_primary_key BOOLEAN, estimated_size BIGINT, column_count BIGINT, index_count BIGINT, check_constraint_count BIGINT, sql VARCHAR
- `duckdb_temporary_files`: path VARCHAR, size BIGINT
- `duckdb_triggers`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, trigger_name VARCHAR, trigger_oid BIGINT, table_name VARCHAR, action_timing VARCHAR, event_manipulation VARCHAR, columns VARCHAR[], for_each VARCHAR, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), temporary BOOLEAN, sql VARCHAR
- `duckdb_types`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, type_oid BIGINT, type_name VARCHAR, type_size BIGINT, logical_type VARCHAR, type_category VARCHAR, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), internal BOOLEAN, extension_name VARCHAR, labels VARCHAR[], parameters VARCHAR[], parameter_types VARCHAR[], varargs VARCHAR
- `duckdb_variables`: name VARCHAR, value VARCHAR, type VARCHAR
- `duckdb_views`: database_name VARCHAR, database_oid BIGINT, schema_name VARCHAR, schema_oid BIGINT, view_name VARCHAR, view_oid BIGINT, comment VARCHAR, tags MAP(VARCHAR, VARCHAR), internal BOOLEAN, temporary BOOLEAN, column_count BIGINT, sql VARCHAR, is_bound BOOLEAN
- `duckdb_profiling_settings`: name VARCHAR, value VARCHAR, description VARCHAR
- `pragma_collations`: collname VARCHAR
- `pragma_database_size`: database_name VARCHAR, database_size VARCHAR, block_size BIGINT, total_blocks BIGINT, used_blocks BIGINT, free_blocks BIGINT, wal_size VARCHAR, memory_usage VARCHAR, memory_limit VARCHAR
- `pragma_metadata_info`: block_id BIGINT, total_blocks BIGINT, free_blocks BIGINT, free_list BIGINT[]
- `pragma_platform`: platform VARCHAR
- `pragma_user_agent`: user_agent VARCHAR
- `pragma_version`: library_version VARCHAR, source_id VARCHAR, codename VARCHAR
- `disable_profiling`: Success BOOLEAN
- `force_checkpoint`: Success BOOLEAN
- `pragma_table_info`: cid INTEGER, name VARCHAR, type VARCHAR, notnull BOOLEAN, dflt_value VARCHAR, pk BOOLEAN
- `duckdb_table_sample`: a INTEGER, b VARCHAR

## 6. Implementation notes / no-code rationale

- `functions/w7_registry.blood` and `functions/w7_ext.blood` stay as the empty
  scalar hook (all hooks return `.None`/false, `w7_ext_eval` falls back to the Catalog
  error). Adding scalar claims for any of the 140 names would create false-positive
  scalar functions in a wave whose oracle catalog has **zero** scalar names.
- `tests/cases_w7.py` adds oracle-valid boundary cases for the named scalar probes
  (version/session/current setting/typeof/pg_typeof/metadata helpers) plus two
  `expect_error` cases proving `pragma_version()` / `duckdb_functions()` are table-only
  in scalar position; they pass on 2.0.1 and buckdb today and do not claim new names.
- `functions/functions_w7_tests.blood` embeds the exact 140-name list and asserts
  `w7_scalar_exists` is false, `w7_arity_ok`/`w7_return_type` are `.None`,
  `w7_null_special` false, and `w7_eval` returns `.None` for every name; it also
  asserts the scalar probes remain owned by core/W2/W9 and fallback errors are Catalog.
- No shared files touched; table/metadata/pragma names stay deferred until the shared
  needs in §2 land. Exact 140-name evidence is in §4 and the probe script outputs
  (`w7_catalog.json`, `w7_lists.json`, `w7_sigs.json`, `w7_schemas.json` under
  `~/.hermes/cache/scratch/`).

## 7. Gate evidence (snapshot `~/.hermes/cache/scratch/w7-snap`)

| Gate | Result |
|---|---|
| `blood check functions` | `ok: check` (rc 0) |
| `BLOOD_NO_VERDICT_CACHE=1 blood test functions` | `listed=0 picked=219 executed=219 passed=219 failed=0 skipped=0 refused=0` (W7 scoped: 3/3 passed) |
| `blood build cli -o bloodduck-bin` | `ok: built bd.cli.main -> bloodduck-bin` |
| `python3 tests/parity.py` | `138/139 passed, 1 known xfail` (rc 0; xfail `int_div_mod_by_zero_null`) |
| `python3 tests/parity_v02.py -k w7_` | `6/6 passed` |
| `python3 tests/parity_v02.py` | `862/862 passed` |
| `python3 tests/robustness.py` | `270/270 checks passed` (37 finding, 181 mutated-file, 51 malformed-SQL) |
| hostile W7 sweep (140 names × scalar/FROM/PRAGMA/CALL + malformed args) | 596 probes, all exit 1 (`Error:`), **0 traps, rc=101 count 0** |

## 8. W7 table-function dispatch + catalog metadata implementation (this lane)

### 8.1 Hooks landed

- **Planner (`planner/bind.blood`)**: `bind_table_ref` now dispatches recognized W7
  table functions through `bd.functions.w7_table_exists` / `w7_table_schema` /
  `w7_table_params` / `w7_table_param_index`. Arguments are bound by `bind_w7_args`
  (positional and `name => value` named arguments mapped onto parameter slots; missing
  named slots become NULL); table aliases, column alias lists, and `WITH ORDINALITY`
  work. `Stmt.Show` and `Stmt.Pragma` now plan table queries for the supported
  metadata/pragma names (other pragmas/assignments return `NotImplemented`).
- **Plan (`planner/plan.blood`)**: unchanged — the existing
  `Node.TableFunction { name, args, inclusive }` node carries W7 table functions, so
  no new node kind/fields were needed and `bux_backend`/planner tests keep compiling.
- **Executor (`exec/exec.blood`)**: the `.TableFunction` arm intercepts W7 names and
  emits in-memory `Column` vectors from `w7_table_run(cat, name, args)` (catalog data
  and static rows) before the generate_series/range path.
- **Implementation (`functions/w7_tables.blood`)**: converts the runtime
  `bd.types.Catalog` into a P2 `CatCatalog` snapshot to reuse
  `CatCatalog.rows_duckdb_*`; static rows for types/settings/keywords/functions;
  `pragma_*` rows from catalog schemas.

### 8.2 Implemented names (18 table functions + 9 pragma commands + SHOW)

- **Metadata tables (12)**: `duckdb_tables`, `duckdb_columns`, `duckdb_schemas`,
  `duckdb_views`, `duckdb_sequences`, `duckdb_constraints`, `duckdb_indexes`,
  `duckdb_databases`, `duckdb_types`, `duckdb_settings`, `duckdb_keywords`,
  `duckdb_functions`.
- **Pragma table wrappers (6)**: `pragma_version`, `pragma_platform`,
  `pragma_user_agent`, `pragma_database_size`, `pragma_table_info`, `pragma_show`.
- **Pragma statements (9)**: `show_tables`, `show_databases`, `table_info`, `show`,
  `version`, `platform`, `user_agent`, `database_size`, `functions` (plus
  `SHOW TABLES` / `SHOW DATABASES` / `SHOW SCHEMAS` targets). Other pragma names and
  `PRAGMA x = y` assignments return honest `NotImplemented`. `PRAGMA functions` has
  its own 6-column schema (`name, type, parameters, varargs, return_type,
  side_effects`), not `duckdb_functions()`; `PRAGMA show(...)`/`PRAGMA pragma_*` are
  rejected like oracle (see §9).
- **Still deferred**: all 54 table functions in §4 (file/parquet/json readers, glob,
  query/query_table, system/admin, test fixtures, etc.), the remaining metadata tables
  (subsystem/empty-schema tables, dependencies, variables, secrets, extensions,
  memory/optimizers/temp files, pragma_collations/metadata_info/storage_info, table
  macros), and the remaining pragma commands (collations, metadata_info, storage_info,
  copy/import/export, toggles, verify_*, etc.).

### 8.3 Honest scope limits (shortcuts)

- Runtime table/view OIDs are synthesized (`CatCatalog.alloc_oid`), not DuckDB's exact
  allocator values; parity cases select/compare non-OID columns.
- `duckdb_schemas` OIDs: the stable seeds match oracle (`memory.main` 20744,
  `system.main` 20000, `temp.main` 22529); `system.information_schema` and
  `system.pg_catalog` are allocator-dependent in DuckDB (22531/22532 on a fresh
  2.0.1 DB, 22539/22540 after `CREATE TABLE t`, 22545/22546 after adding a view)
  while buckdb synthesizes 22585/22586, so those two OIDs are documented as
  non-deterministic and excluded from parity (`duckdb_schemas` cases omit `oid`).
- `duckdb_columns` materializes user-created table/view columns only
  (`internal = false`); DuckDB 2.0.1 also exposes 536 internal
  information_schema/pg_catalog/system-view columns (`internal = true`), so a fresh
  DB returns 0 rows in buckdb vs 536 in oracle. Parity filters `WHERE NOT internal`
  / `WHERE table_name = 't'` and docs agree; the golden `w7_duckdb_columns_user_only`
  checks the user-column count.
- `duckdb_views` materializes user views only (DuckDB's 47 internal system/catalog
  views are not reproduced), stores the engine-rendered view SQL verbatim (quoted
  identifiers), and reports `column_count = 0`; parity filters `WHERE NOT internal`
  and selects non-SQL/count columns.
- `pragma_database_size` returns `'0 bytes'` for `memory_limit`; DuckDB reports the
  host memory limit (`'15.1 GiB'` on the probe host), which is host-dependent.
  Parity omits `memory_limit` (`w7_pragma_database_size_table_fn`).
- `pragma_table_info`/`pragma_show` resolve base tables only (view schemas are not
  materialized in the runtime catalog).
- `duckdb_types` implements a curated 21-row builtin subset (`int`, `integer`,
  `bigint`, `bool`, `boolean`, `double`, `date`, `blob`, `varchar`/`text` variants,
  `timestamp` variants, `timestamp with time zone`, `list`, `map`, `struct`, system
  `JSON`) rather than all 317 DuckDB rows.
- `duckdb_settings` implements the full 224-row snapshot (default 167, debug 41,
  deprecated 16, include_all 224; host-dependent values static — see §10.2).
- `duckdb_keywords` implements a curated 30-keyword subset; `duckdb_functions`
  implements 40 probed rows for 23 core functions/macros (§10.1).
- `SHOW TABLES` emits tables then views in insertion order (no ORDER BY); parity cases
  use one table/view setup in matching order.

### 8.4 Oracle probe evidence (DuckDB 2.0.1)

Probed with `/home/garrett/.venvs/duckdb-2.0/bin/python` (`duckdb.__version__ ==
"2.0.1"`); outputs saved under `~/.hermes/cache/scratch/w7_probe2.out`,
`w7_probe4.out`, `w7_probe6.py` output, `w7_probe8.py` output, `w7_types.json`.
Key probes: `pragma_version() = ('v2.0.1','8d78114e90','Cyanoptera')`;
`pragma_platform() = linux_amd64`; `pragma_user_agent() =
duckdb/v2.0.1(linux_amd64) python/3.14`; fresh `duckdb_databases()` = memory(20746),
system(0), temp(22528); `duckdb_schemas()` = 5 seeded rows; `duckdb_tables()` after
`CREATE TABLE t(a INTEGER, b VARCHAR)` = 1 row with sql `CREATE TABLE t(a INTEGER, b
VARCHAR);`; `duckdb_columns()` column_index 1-based, int data_type_id 13 / varchar 25,
precision/radix/scale 32/2/0; `SHOW TABLES` cols `name`, `SHOW DATABASES` cols
`database_name`, `SHOW SCHEMAS` cols `database_name,schema_name,current`;
`pragma_table_info('t')` cid 0-based; `pragma_show('t')` YES/null/null;
`duckdb_types()` 317 rows (3 db copies of builtins), `duckdb_keywords()` 508 rows,
`duckdb_settings()` 167 rows, `duckdb_functions()` 3327 rows.

### 8.5 Gate evidence (snapshot `~/.hermes/cache/scratch/w7t-snap`)

| Gate | Result |
|---|---|
| `blood check` | `ok: check` (rc 0) |
| `BLOOD_NO_VERDICT_CACHE=1 blood test functions` | `picked=276 executed=276 passed=276 failed=0` (includes 5 new W7 table tests) |
| `blood test planner` | `picked=73 executed=73 passed=73 failed=0` |
| `blood test exec` | `picked=82 executed=82 passed=82 failed=0` |
| `blood build cli -o bloodduck-bin` | `ok: built bd.cli.main -> bloodduck-bin` |
| `python3 tests/parity.py` | `138/139 passed, 1 known xfail` |
| `python3 tests/parity_v02.py --check-duckdb` | `1124/1124 cases valid on duckdb` |
| `python3 tests/parity_v02.py --summary-only` | `1124/1124 passed` (W7 scoped: 33/33) |
| `python3 tests/robustness.py` | `270/270 checks passed` (37 finding, 181 mutated-file, 51 malformed-SQL) |
| W7 hostile sweep (`w7_hostile.py`, 596 probes) | `rc=1: 570, rc=0: 26, traps: 0, rc101: 0` |

### 8.6 Gate evidence after review fixes (snapshot `~/.hermes/cache/scratch/w7t-fix-snap`)

| Gate | Result |
|---|---|
| `blood check` | `ok: check` (rc 0) |
| `BLOOD_NO_VERDICT_CACHE=1 blood test functions` | `picked=279 executed=279 passed=279 failed=0` (8 W7 table tests, +3 for review fixes) |
| `blood test planner` | `picked=73 executed=73 passed=73 failed=0` |
| `blood test exec` | `picked=82 executed=82 passed=82 failed=0` |
| `blood build cli -o bloodduck-bin` | `ok: built bd.cli.main -> bloodduck-bin` |
| `python3 tests/parity.py` | `138/139 passed, 1 known xfail` |
| `python3 tests/parity_v02.py --check-duckdb` | `1149/1149 cases valid on duckdb` (58 W7 cases) |
| `python3 tests/parity_v02.py --summary-only` | `1149/1149 passed` (W7 scoped: 58/58) |
| `python3 tests/robustness.py` | `270/270 checks passed` (37 finding, 181 mutated-file, 51 malformed-SQL) |
| W7 hostile sweep (`w7_hostile_fix.py`, 596 probes) | `rc=1: 574, rc=0: 22, traps: 0, rc101: 0` |

## 9. Review-fix pass (PRAGMA functions, arg validation, typed_value, metadata docs)

All probes re-run against DuckDB 2.0.1 (`/home/garrett/.venvs/duckdb-2.0/bin/python`).

### 9.1 `PRAGMA functions` — own 6-column schema

- Oracle: `PRAGMA functions` returns 6 columns `name VARCHAR, type VARCHAR,
  parameters VARCHAR[], varargs VARCHAR, return_type VARCHAR, side_effects BOOLEAN`
  with **2958 rows** (`SCALAR` 1781 + `AGGREGATE` 1177; no `TABLE`/`WINDOW` rows).
  There is **no** `pragma_functions()` table function (`Catalog Error: Table
  Function with name pragma_functions does not exist!`); `PRAGMA functions()` is a
  Parser Error and `PRAGMA functions('x')` is `Binder Error: No function matches the
  given name and argument types 'functions(STRING_LITERAL)'... Candidate functions:
  PRAGMA "functions"`.
- buckdb: `PRAGMA functions` maps to an internal `__w7_pragma_functions__` table node
  (not exposed as a SQL table function) with the same 6-column schema and **37
  probed rows** covering implemented scalar/aggregate functions (`bool_and, concat,
  count, count_if, current_setting, histogram, length, list, list_value, lower, max,
  md5, min, regexp_matches, repeat, reverse, sha256, starts_with, string_agg, trim,
  typeof, upper, version`); rows are oracle-identical signatures. Shortcut documented
  in `functions/w7_tables.blood` (`shortcut: subset ... upgrade when the function
  catalog is enumerable at runtime`).
- Coverage: unit test `w7 tables: pragma functions schema and probed rows` asserts
  schema names + 37 rows + sample rows; golden `w7_pragma_functions_arg_error` is
  oracle-valid. A full `PRAGMA functions` parity case cannot pass because the row
  sets differ (2958 vs 37) and `PRAGMA` statements cannot be filtered in SQL.

### 9.2 Table-function argument validation (`planner/bind.blood` `bind_w7_args`)

Validation is central and driven by `w7_table_params` / `w7_table_named_ok` /
`w7_table_required` / `w7_table_max` / `w7_table_pos_names` /
`w7_table_param_type_ok` / `w7_table_candidate` / `w7_pragma_candidate`:

| Probe | DuckDB 2.0.1 (matched) |
|---|---|
| `pragma_version('x')` | Binder Error: `No function matches the given name and argument types 'pragma_version(STRING_LITERAL)'... Candidate functions:\n\tpragma_version()` |
| `pragma_version(1,2)` | same with `pragma_version(INTEGER_LITERAL, INTEGER_LITERAL)` |
| `duckdb_tables(1)` | `duckdb_tables(INTEGER_LITERAL)` → candidate `duckdb_tables()` |
| `pragma_table_info('t','x')` | `pragma_table_info(STRING_LITERAL, STRING_LITERAL)` → candidate `pragma_table_info(table_name VARCHAR, /)` |
| `pragma_table_info(123)` / `pragma_table_info()` | `pragma_table_info(INTEGER_LITERAL)` / `pragma_table_info()` (VARCHAR required, arity 1) |
| `duckdb_settings(1,2,3,4)` | `duckdb_settings(INTEGER_LITERAL x4)` → candidate `duckdb_settings(**"options" ANY)` |
| `duckdb_settings(true, debug => false)` | `duckdb_settings(BOOLEAN, "debug" := BOOLEAN)` |
| `duckdb_settings(debug => 'x')` | Invalid Input Error: `Could not cast value 'x' to named parameter "debug" of type BOOLEAN: Could not convert string 'x' to BOOL` |
| `duckdb_settings(debug => NULL)` | Invalid Input Error: `Cannot use NULL as argument for debug` |
| `duckdb_settings(debug => true, debug => false)` | Binder Error: `Duplicate named argument "debug" for function duckdb_settings` |
| `duckdb_settings(foo => true)` | Binder Error: `Invalid named parameter "foo" for function duckdb_settings` |
| `pragma_table_info(table_name => 't')` / `pragma_show(table_name => 't')` | Binder Error: `Invalid named parameter "table_name" for function pragma_table_info` + `Function does not accept any named parameters.` |
| `PRAGMA version('x')` / `PRAGMA table_info('t','x')` | candidate `PRAGMA "version"` / `PRAGMA table_info(table_name VARCHAR, /)` |

Argument labels follow DuckDB literal labels (`STRING_LITERAL`, `INTEGER_LITERAL`,
`BOOLEAN`, `"NULL"`, bound types otherwise, e.g. `DECIMAL(2,1)`, `VARCHAR`).
Named BOOLEAN options cast `true/false/t/f/yes/no/y/n/1/0`, non-zero ints/floats and
non-zero decimals as true; `'x'`, `'on'`, `'off'` fail with the cast message above.
`include_all => true` combined with a `debug`/`deprecated` named slot raises
`Invalid Input Error: Cannot combine include_all := true with the debug or deprecated filters`
even when the filter value is `false` (oracle probe: `include_all => true, debug =>
false` errors; `debug => true, include_all => false` succeeds).

### 9.3 `duckdb_settings` typed_value + debug rows

- VARIANT `typed_value` is JSON-encoded text: string settings store `"Etc/UTC"`,
  `"automatic"`, `"NULLS_LAST"`, `"ASCENDING"`, `""` so they render as their value
  (previously empty/NULL); booleans store bools; `enable_profiling` is NULL.
- `debug => true` returns the 41 probed `debug_*` rows (names, values, descriptions,
  input_type, scope, aliases, typed_value including `debug_checkpoint_sleep_ms`
  `0`/UBIGINT, `debug_checkpoint_abort` `"NONE"`, aliased `enable_caching_operators` /
  `force_bitpacking_mode` / `force_*_shredding`, and the `__delta_only_*` row).
  `debug => false`/omitted returns the 167 default rows in the follow-up snapshot;
  `deprecated => true` returns 16 and `include_all => true` returns 224 rows (§10.2
  supersedes the earlier 10-row base subset).

### 9.4 Metadata gaps documented (see §8.3)

- `duckdb_columns()` fresh DB: buckdb 0 rows (user columns only) vs oracle 536
  internal information_schema/pg_catalog/system-view columns; golden
  `w7_duckdb_columns_user_only` checks `WHERE NOT internal` = 2 after `CREATE TABLE t`.
- `duckdb_schemas` OIDs: `memory.main`/`system.main`/`temp.main` match oracle;
  `system.information_schema`/`system.pg_catalog` are allocator-dependent in DuckDB
  (fresh 22531/22532, +1 table 22539/22540, +1 view 22545/22546) vs buckdb
  synthesized 22585/22586 → documented, parity excludes `oid`.
- `pragma_database_size.memory_limit`: buckdb `'0 bytes'` vs oracle host-dependent
  `'15.1 GiB'` on the probe host; parity excludes `memory_limit` and docs agree.

### 9.5 PRAGMA statement over-acceptance fixed

- `PRAGMA show('t')` → `Parser Error: syntax error at or near "show"` (oracle parser
  rejects the `show` keyword; echoed with requested case, e.g. `SHOW`). Shortcut:
  quoted `PRAGMA "show"(...)` is indistinguishable in the AST and also rejected.
- `PRAGMA pragma_show('t')` (and `PRAGMA pragma_version`, `pragma_table_info`,
  `pragma_platform`, `pragma_user_agent`, `pragma_database_size`) → `Catalog Error:
  Pragma Function with name "pragma_show" does not exist, but a table function with
  the same name exists, try \`CALL "pragma_show"(...)\``.
- Zero-arg PRAGMA names now validate args (`PRAGMA version('x')`, `PRAGMA
  functions('x')`, `PRAGMA show_tables(1)`).

## 10. W7 metadata/pragma follow-up lane

Status: **implemented** in `functions/w7_tables.blood` (builders/tables) plus the
planner PRAGMA statement dispatch in `planner/bind.blood` (§10.4), with
`functions/functions_w7_tables_tests.blood`, `tests/cases_w7.py`, this doc. No
exec/parser edits.

### 10.1 Implemented table functions (oracle DuckDB 2.0.1, probe-backed)

All rows/schemas below were probed against DuckDB 2.0.1
(`/home/garrett/.venvs/duckdb-2.0/bin/python`) on a clean `HOME` memory
connection (`w7_follow_probe*.py`, `w7_meta_dump.json`, `w7_settings_full.json`,
`w7_functions_dump.json` in `~/.hermes/cache/scratch/`).

| Name | Schema / rows | Notes / shortcuts |
|---|---|---|
| `pragma_collations()` | `collname VARCHAR`, **144 rows** | Full oracle list in oracle order (`aa`…`zu`, incl. `icu_noaccent`, `noaccent`, `nocase`, `nfc`, `zh_*`). |
| `duckdb_extensions()` | 10 cols, **32 rows** | Fresh-install snapshot: `core_functions`/`icu`/`json`/`parquet` loaded+installed, `install_path='(BUILT-IN)'`, `extension_version='v2.0.1'`, `install_mode='STATICALLY_LINKED'`; other 29 `NOT_INSTALLED`, empty path/version, `installed_from=''`, fingerprint NULL. Shortcut: repository-installed host extensions (`httpfs`/`quack`/`spatial` on the probe host) are reported as not installed because local extension paths/signatures are host-dependent; parity selects stable columns. |
| `duckdb_memory()` | `tag`, `memory_usage_bytes BIGINT`, `temporary_storage_bytes BIGINT`, **16 rows** | Static fresh-connection tags (`BASE_TABLE`…`OBJECT_CACHE`) with zero counters. Shortcut: runtime allocation counters not tracked. |
| `duckdb_optimizers()` | `name VARCHAR`, **47 rows** | Full oracle optimizer pass list/order (`expression_rewriter`…`self_join_aggregate`). |
| `duckdb_triggers()` | **15-column schema, 0 rows** | Full probed schema (`database_name`…`sql`, incl. `columns VARCHAR[]`, `tags MAP`); triggers subsystem not modelled. |
| `duckdb_variables()` | 3 cols, **0 rows** | `name,value,type`; runtime catalog has no session variables. |
| `duckdb_secrets()` | 7 cols, **0 rows** | `name,type,provider,persistent,storage,scope,secret_string`; accepts named `redact` (default true); `redact => false` → `Invalid Input Error: Displaying unredacted secrets is disabled` (matches oracle). Shortcut: host-persisted secrets in `~/.duckdb` are omitted. The named slot is resolved via `w7_table_param_index` with no default-false binder slot so omitted `redact` stays true. |
| `duckdb_secret_types()` | 3 cols, **1 row** | `('http','config','')` (clean oracle row; extension `''`). |
| `duckdb_secret_type_parameters()` | 5 cols, **12 rows** | Full http `env`/`config` parameter list (`bearer_token`, `extra_http_headers`, `http_proxy*`, `verify_ssl`), description NULL. |
| `duckdb_functions()` | 21 cols, **40 rows** | Expanded from 3 to exact oracle rows for 23 core names (`bool_and`, `concat`, `count`, `count_if`, `current_setting`, `histogram`, `length`, `list`, `list_value`, `lower`, `max`, `md5`, `min`, `regexp_matches`, `repeat`, `reverse`, `sha256`, `starts_with`, `string_agg`, `trim`, `typeof`, `upper`, `version`) including aggregate/table/table_macro variants, OIDs, examples, stability, categories. `starts_with` carries `alias_of = '^@'` (the infix operator alias; the only non-NULL `alias_of` across the 40 rows, verified against a fresh DuckDB 2.0.1 connection). Shortcut: 40 of oracle 3327 rows; upgrade when runtime function registry enumerable. |
| `force_checkpoint()` | `Success BOOLEAN`, table overload | `force_checkpoint()` / `force_checkpoint('memory')` error with `Cannot FORCE CHECKPOINT: the current transaction has been started for this database` (oracle `TransactionContext Error`; buckdb has no TransactionContext `ErrorKind`, renders `Execution Error` prefix, same message). `force_checkpoint('nosuch')` → `Binder Error: Database "nosuch" not found`. `PRAGMA force_checkpoint` should map to success no-op (§10.4). |
| `enable_profiling()` | `Success BOOLEAN`, 0 rows | Accepts 0 or 1 positional `VARCHAR`/`VARCHAR[]` metrics argument as a no-op; wrong arg/arity renders oracle's two candidate signatures. Named options (`format => ...` etc.) are not accepted (binder named-arg cast is BOOLEAN-only; documented shortcut). |
| `disable_profiling()` | `Success BOOLEAN`, 0 rows | Zero-arg no-op; extra arg → `No function matches` with candidate `disable_profiling()`. |

`duckdb_macros()` **does not exist in DuckDB 2.0.1** (`Catalog Error: Table
Function with name duckdb_macros does not exist! Did you mean
"duckdb_columns"?`), so it is intentionally not registered; macro rows in
`duckdb_functions()` are covered by the table_macro `histogram` row and the
existing `CatCatalog` macro builder.

### 10.2 Full `duckdb_settings` rows

- Single static 224-row snapshot (`w7_settings_all_rows()`) in oracle
  `include_all => true` output order; `debug` 41 names and `deprecated` 16 names
  are matched as name sets, preserving oracle relative order in each subset.
- Filter semantics match oracle exactly: `include_all => true` → 224 rows;
  otherwise rows where `row.debug == debug` and `row.deprecated == deprecated`
  → default 167 (`false,false`), debug 41 (`true,false`), deprecated 16
  (`false,true`), both true 0. `include_all => true` combined with
  `debug`/`deprecated` still raises the existing Binder/Invalid Input
  "Cannot combine include_all := true with the debug or deprecated filters".
- `typed_value` uses JSON literals (strings quoted, lists JSON, bool/int native,
  NULL NULL). Shortcut: values are a static snapshot from the probe host; host
  dependent settings (`threads=8`, `memory_limit='15.1 GiB'`, `temp_directory`,
  extension directory, etc.) are not recomputed at runtime. Parity compares
  full name sets/counts and deterministic values only.

### 10.3 Internal row builders for PRAGMA commands

Because `planner/bind.blood` owns PRAGMA dispatch and this lane could only edit
`functions/w7_tables.blood`, the row builders for non-table-function PRAGMA
commands are implemented under internal names and unit-tested:

| Internal name | Oracle PRAGMA command | Schema / rows |
|---|---|---|
| `__w7_database_list__` | `PRAGMA database_list` | `seq BIGINT, name VARCHAR, file VARCHAR`; one row per non-internal catalog DB (`20746, memory, NULL` fresh) |
| `__w7_show_tables_expanded__` | `PRAGMA show_tables_expanded` | `database, schema, name, column_names VARCHAR[], column_types VARCHAR[], temporary BOOLEAN`; runtime tables exact, views emitted with empty column lists (shortcut: view SQL is not re-bound here) |
| `__w7_pragma_success__` | `PRAGMA verify_parallelism`, `force_checkpoint`, `enable_*`/`disable_*` toggles | `Success BOOLEAN`, 0 rows (oracle execute description has `Success` and zero rows; all are no-ops) |

Oracle probes: `PRAGMA database_list` → `(20746,'memory',None)`;
`PRAGMA show_tables_expanded` after `CREATE TABLE t(a INT,b VARCHAR)` →
`('memory','main','t',['a','b'],['INTEGER','VARCHAR'],false)` (views have real
columns in oracle, handled by the `SHOW TABLES`/`duckdb_views` limits);
`PRAGMA verify_parallelism` / `force_checkpoint` / `enable_verification` /
`disable_verification` / `enable_profiling` / `disable_profiling` /
`enable_optimizer` / `disable_optimizer` / `enable_object_cache` /
`disable_object_cache` / `enable_progress_bar` / `disable_progress_bar` /
`enable_print_progress_bar` / `disable_print_progress_bar` /
`enable_checkpoint_on_shutdown` / `disable_checkpoint_on_shutdown` /
`enable_profile` / `disable_profile` all execute successfully with `Success`
schema and zero rows.

### 10.4 Planner PRAGMA statement dispatch (implemented)

```blood
else if pn == "collations" { .Some("pragma_collations".clone()) }
else if pn == "database_list" { .Some("__w7_database_list__".clone()) }
else if pn == "show_tables_expanded" { .Some("__w7_show_tables_expanded__".clone()) }
else if pn == "verify_parallelism" || pn == "force_checkpoint"
    || pn == "enable_checkpoint_on_shutdown" || pn == "disable_checkpoint_on_shutdown"
    || pn == "enable_object_cache" || pn == "disable_object_cache"
    || pn == "enable_optimizer" || pn == "disable_optimizer"
    || pn == "enable_print_progress_bar" || pn == "disable_print_progress_bar"
    || pn == "enable_profile" || pn == "disable_profile"
    || pn == "enable_profiling" || pn == "disable_profiling"
    || pn == "enable_progress_bar" || pn == "disable_progress_bar"
    || pn == "enable_verification" || pn == "disable_verification"
    || pn == "disable_verify_parallelism" { .Some("__w7_pragma_success__".clone()) }
```

`PRAGMA force_checkpoint` maps to `__w7_pragma_success__` (0-row Success) while
the `force_checkpoint()` table overload keeps its oracle transaction error.
The arm also validates argument arity/types through `bind_w7_args` (e.g.
`PRAGMA collations('x')`, `PRAGMA verify_parallelism(1)` render the oracle
`No function matches ... Candidate functions: PRAGMA "collations"` error).
`PRAGMA name = value` assignment still returns `NotImplemented` (not part of this
dispatch). `PRAGMA show_tables_expanded` emits real table column lists; view
column lists stay empty (documented shortcut in §10.3), and the parity golden
uses the empty catalog because the CSV harness compares Python list reprs
differently (`['a', 'b']` vs `[a, b]`).

Goldens for the reachable table functions (`pragma_collations()`,
`duckdb_extensions`, `duckdb_memory`, `duckdb_optimizers`, `duckdb_triggers`,
`duckdb_variables`, `duckdb_secrets`, secret types/params, fuller
`duckdb_functions`, full settings counts/names, `force_checkpoint()` errors,
`enable_profiling`/`disable_profiling`) are in `tests/cases_w7.py`; this lane
adds 27 plain-SQL PRAGMA statement goldens (118 `w7_` cases total: 3 success +
3 arg-error for `collations`/`database_list`/`show_tables_expanded`, 19
zero-row `Success` commands incl. `verify_parallelism`/`force_checkpoint`/all
`enable_*`/`disable_*`, and 2 arity-error cases). Builder rows remain covered by
the `w7 tables: internal PRAGMA command row builders` unit test.

### 10.5 Gate evidence (snapshot HEAD 730a448 + 4 owned files)

See §10.6 after final snapshot runs. Snapshot path:
`~/.hermes/cache/scratch/w7f-snap.kEhifi` (worktree sibling edits excluded; only
`functions/w7_tables.blood`, `functions/functions_w7_tables_tests.blood`,
`tests/cases_w7.py`, `docs/w7-scope.md` overlaid).

### 10.6 Final gate table

| Gate | Result |
|---|---|
| `blood check` (workspace) | `ok: check` (rc 0) |
| `blood check functions` | `ok: check` (rc 0) |
| `BLOOD_NO_VERDICT_CACHE=1 blood test functions` | `listed=0 picked=290 executed=290 passed=290 failed=0 skipped=0 refused=0` |
| `blood build cli -o bloodduck-bin` | `ok: built bd.cli.main -> bloodduck-bin` |
| `python3 tests/parity_v02.py -k w7_ --summary-only` | `91/91 passed` |
| `python3 tests/parity_v02.py --check-duckdb -k w7_` | `91/91 cases valid on duckdb` |
| `python3 tests/parity_v02.py --summary-only` | `1267/1267 passed` (rc 0) |
| `python3 tests/parity.py` | `138/139 passed, 1 known xfail` (`int_div_mod_by_zero_null`), rc 0 |
| `python3 tests/robustness.py` | `270/270 checks passed` (37 finding, 181 mutated-file, 51 malformed-SQL) |

### 10.7 PRAGMA statement dispatch gate evidence

Snapshot copy: `~/.hermes/cache/scratch/w7p-snap-1798215718` (clean baseline
`w7_snap_2048768` = HEAD 730a448 + W7-files + P7 parser/L3 + W9c, synced with
the four W7 follow-up owned files and the targeted `planner/bind.blood` PRAGMA
arm only).

| Gate | Result |
|---|---|
| `blood check` | `ok: check` (rc 0) |
| `BLOOD_NO_VERDICT_CACHE=1 blood test functions` | `picked=299 executed=299 passed=299 failed=0` |
| `blood test planner` | `picked=73 executed=72 passed=73 failed=0` (1 cached) |
| `blood test exec` | `picked=82 executed=82 passed=82 failed=0` |
| `blood build cli -o bloodduck-bin` | `ok: built bd.cli.main -> bloodduck-bin` |
| `python3 tests/parity.py` | `138/139 passed, 1 known xfail` (rc 0) |
| `python3 tests/parity_v02.py --check-duckdb` | `1446/1446 cases valid on duckdb` (rc 0; `-k w7_`: `118/118`) |
| `python3 tests/parity_v02.py --summary-only` | `1446/1446 passed` (rc 0; `-k w7_`: `118/118`) |
| `python3 tests/robustness.py` | `270/270 checks passed` (37 finding, 181 mutated-file, 51 malformed-SQL) |
| hostile PRAGMA sweep (`w7p_hostile_pragma.py`, 37 names × 8 forms = 296 probes) | `rc=1: 240, rc=0: 56, traps: 0` |
