# buckdb vs DuckDB 2.0.1 — complete missing-function catalog

Read-only audit of `/home/garrett/workspace/buckdb` against DuckDB `v2.0.1` (`/home/garrett/.venvs/duckdb-2.0/bin/python`), using the supplied catalog dumps `duck20_catalog.json` and `duck14_catalog.json` and targeted 2.0.1 probes. No repository files were modified.

**Counting conventions**
- A *catalog row* is a distinct `(function_name, function_type, parameters, return_type)` tuple from the dump: 2.0.1 has **2,011** such rows / **1,166** unique names (live `duckdb_functions()` has 3,327 raw overload rows; the dump collapses overloads that differ only in parameter types/descriptions). 1.4.0 has 1,631 rows / 900 names.
- Matching is case-insensitive on name. `ours` means a name in the implemented surface: `functions/scalar.blood` `scalar_exists` (106 names), `functions/aggregate.blood` `AggKind` + `planner/bind_expr.blood` `agg_kind_for` (23 aggregate names), table functions wired in `planner/bind.blood` (4), window functions in `planner/bind_expr.blood` (8), and parser operators (13 symbol names). 154 names total; 147 of them appear in the 2.0.1 catalog. The other 7 are parser/internal aliases not in `duckdb_functions()`: `__list`, `__map_get`, `__struct_pack`, `__union_value`, `coalesce`, `extract`, `ifnull`.
- `*` after a name = catalog type `macro`; `†` = catalog type `table_macro`. In sections whose names are all one type this is stated instead of tagging every name.
- Section 2 is a **complete partition of the 1,019 missing unique names** (sum of section counts = 1,019). Ten missing names exist under two catalog types and are listed once in their primary section; per-type counts in §1.1 therefore sum to 1,029.

## 1. Exact counts

### 1.1 DuckDB 2.0.1 catalog vs buckdb, by function_type

| function_type | 2.0.1 rows | 2.0.1 unique names | buckdb covered names (name match) | missing unique names | missing rows |
|---|---:|---:|---:|---:|---:|
| scalar | 1,363 | 815 | 110 | 705 | 1,031 |
| macro | 135 | 121 | 4 | 117 | 131 |
| aggregate | 316 | 79 | 23 | 56 | 242 |
| table | 142 | 109 | 5 | 104 | 131 |
| table_macro | 4 | 4 | 0 | 4 | 4 |
| pragma | 38 | 38 | 0 | 38 | 38 |
| window | 13 | 13 | 8 | 5 | 5 |
| **total** | **2,011** | **1,166** (1,179 by type) | **147** unique | **1,019** unique (1,029 by type) | **1,582** |

Footnotes:
- **scalar covered = 110**: 95 scalar-function names implemented in scalar eval + 13 parser operator names + `generate_series`/`range` (the names exist as scalar list-returning overloads in the catalog; buckdb implements them as table functions only). Strict scalar/operator matches = 108.
- **table covered = 5**: `read_csv`, `read_parquet`, `generate_series`, `range` (table implementations) + `repeat` (name implemented only as scalar; table overload absent). **macro covered = 4**: `date_add`, `if`, `nullif`, `split_part` (implemented as scalar/parser forms; catalog also exposes macros with those names).
- Ten missing names are shared by two types: `current_database`, `current_query`, `current_schema`, `current_schemas` (scalar+macro), `disable_profiling`, `enable_profiling`, `force_checkpoint`, `json_execute_serialized_sql` (pragma+table), `histogram` (aggregate+table_macro), `version` (pragma+scalar). Three covered names are shared: `generate_series`, `range`, `repeat` (scalar+table).
- **Operators:** the catalog has no `operator` function_type; DuckDB stores operator symbols as `scalar` rows. There are **36 operator names** (212 catalog rows): 13 are implemented by buckdb's parser (`+ - * / // % = != < <= > >= ||`), **23 are missing** (listed in §2.17).

**Headline numbers**
- **2.0.1 catalog:** 2,011 distinct signature rows, 1,166 unique names, 7 function types.
- **buckdb implemented:** 154 declared names (`scalar_exists` 106, aggregates 23, table functions 4, window 8, operators 13); **147** match 2.0.1 catalog names.
- **Missing:** **1,019 unique names** / **1,582 catalog rows**. Of the 1,166 catalog names, 147 are covered by name.
- **Special buckets (kept separate, not in main user-facing count):** collation `collate_*`/`icu_collate_*` **282**; internal `__*` **32**; metadata/introspection `duckdb_*`+`pragma_*` tables **49**; pragma/settings command names **37**. Excluding collation+internal+metadata leaves **656**; excluding pragma too leaves **619** core user-facing names.
- **2.0 vs 1.4:** 275 unique names are new in 2.0 (153 collation + 13 internal + 109 other user-facing); 15 of the new names are already implemented, so **260 new names are missing** (153 collation + 13 internal + 94 other user-facing). **759** missing names already existed in 1.4. **9** names were removed in 2.0.

### 1.2 What changed in DuckDB 2.0 (function-relevant)

- **Function catalog:** 1.4.0 900 names / 1,631 distinct rows → 2.0.1 1,166 names / 2,011 rows. Unique names: +275 new, −9 removed, 891 shared. Per-type unique names added: scalar +220 (153 collations, 13 internal, 54 others), macro +9, aggregate +6, table +26, table_macro +1, window +13 (window appears as a catalog `function_type` for the first time; 8 of the 13 are already implemented in buckdb). Net distinct-row delta is misleading because parameter names changed across many overloads: 1,022 rows are new shapes and 642 old shapes disappear.
- **New types (8):** `array` (fixed-size array, e.g. `INTEGER[2]`), `tuple`, `type`, `timestamp with time zone`, `time with time zone`, `timestamptz_ns`, `geometry`, `PARQUET_VARIANT`. Catalog types 85 vs 77. `variant`, `JSON`, `BIT`, `BIGNUM`, `UHUGEINT`, `TIMESTAMP_NS`, `TIME_NS`, etc. already existed in 1.4 but are still absent from buckdb's `LogicalType`.
- **New settings:** 167 vs 129 (+58 added, −20 removed). New: active_grammar_extensions, allow_extension_repositories, allow_parser_override_extension, allowed_configs, approximate_join_order_threshold, async_threads, auto_checkpoint_skip_wal_threshold, block_allocator_memory, cache_local_files, checkpoint_on_detach, current_dialect, current_transaction_invalidation_policy, debug_checkpoint_scan_sleep_ms, default_transaction_invalidation_policy, dialect_compatibility_mode, enable_optimistic_write, enable_optimizer, extension_directories, extension_repository_directory, external_file_cache_local_max_block_size, external_file_cache_remote_max_block_size, external_file_cache_remote_min_block_size, external_file_cache_request_sizing, external_file_cache_spill, fsync_mode, geometry_minimum_shredding_size, http_client_pool_capacity, http_retry_quota_throttled, http_retry_throttled_wait_ms, ignore_unknown_crs, initial_column_segment_size, json_geometry_format, logging_sink, max_execution_time, max_streaming_buffer_size, memory_limit, null_order, operator_memory_limit, parquet_can_have_nan, parquet_prefetch_column_gap, parquet_use_page_index, profiling_output, profiling_renderer_settings, read_ahead_depth, redact_http_logs, show_behavior, standard_vector_size, storage_block_prefetch, tracked_metrics, user, validate_external_file_cache, variant_minimum_shredding_size, wal_autocheckpoint, wal_autocheckpoint_entries, warnings_as_errors, worker_threads, write_buffer_row_group_count, write_buffer_row_group_memory_limit. Removed: custom_profiling_settings, debug_asof_iejoin, debug_checkpoint_abort, debug_force_external, debug_force_no_cross_product, debug_skip_checkpoint_on_commit, debug_verify_vector, debug_window_mode, enable_http_logging, enable_object_cache, experimental_metadata_reuse, extension_directory, force_bitpacking_mode, http_logging_output, lambda_syntax, logging_storage, old_implicit_casting, produce_arrow_string_view, profiling_mode, variant_legacy_encoding.
- **Extensions:** 32 vs 25. Added: avro, glue, lance, legacy_parser, odbc_scanner, quack, unity_catalog, vortex; removed: jemalloc. (Statically linked in 2.0.1: `core_functions`, `icu`, `json`, `parquet`; all others `NOT_INSTALLED`.)
- **Keywords:** 508 vs 489 (raw keyword list counts).
- **Removed functions (9):** all_profiling_output, disable_verify_external, disable_verify_fetch_row, disable_verify_serializer, icu_collate_yue, icu_collate_yue_cn, verify_external, verify_fetch_row, verify_serializer.
- **New names by type (exact; the 220 new scalar names are 153 collations in §2.18 + 13 internal in §2.23 + 54 other scalar names within the 109-name list in §3):**
  - aggregate (6): arg_max_nulls_last, arg_min_nulls_last, combine_aggr, decimal_average, lttb, variant_group_object
  - macro (9): ago, assert_true, days_in_month, if, json_copy_strftime_if_date, json_copy_strftime_if_timestamp, map_type_id_to_pg_oid, pg_sleep, variant_group_array
  - table (26): add_grammar_extension, create_external_resource, deregister_external_resource, destroy_external_resource, duckdb_available_metrics, duckdb_connection_count, duckdb_coordinate_systems, duckdb_dialects, duckdb_eviction_queues, duckdb_extension_repositories, duckdb_external_resource_types, duckdb_external_resources, duckdb_grammar_extensions, duckdb_live_query_metrics, duckdb_secret_type_parameters, duckdb_triggers, parquet_full_metadata, parquet_page_index, python_arrow_scan, read_duckdb, read_single_csv_file, read_single_json_file, read_single_parquet_file, register_external_resource, register_external_resource_type, remove_grammar_extension
  - table_macro (1): duckdb_profiling_settings
  - window (13): cume_dist, dense_rank, fill, first_value, lag, last_value, lead, nth_value, ntile, percent_rank, rank, rank_dense, row_number

## 2. Missing-function catalog by category (complete: 1,019 names)

| Category | Names | Catalog types (counts) | New in 2.0 | Wave |
|---|---:|---|---:|---|
| string | 52 | scalar 52 | 3 | 1 |
| regex | 6 | macro 1, scalar 5 | 0 | 1 |
| math | 37 | macro 1, scalar 36 | 2 | 1 |
| encoding | 21 | macro 2, scalar 19 | 1 | 2 |
| uuid | 6 | scalar 6 | 0 | 2 |
| system_info | 25 | macro 10, pragma 1, scalar 19 | 3 | 2 |
| date_time | 56 | macro 2, scalar 54 | 2 | 3 |
| list_array | 119 | macro 42, scalar 77 | 0 | 4 |
| struct_map | 19 | macro 2, scalar 17 | 2 | 4 |
| conditional_generic | 18 | macro 1, scalar 17 | 6 | 4 |
| bit | 7 | scalar 7 | 1 | 4 |
| json | 41 | macro 6, scalar 35 | 10 | 5 |
| aggregate | 60 | aggregate 56, macro 4, table_macro 1 | 6 | 6 |
| window | 5 | window 5 | 5 | 6 |
| table_functions | 54 | table 53, table_macro 1 | 14 | 7 |
| metadata_introspection | 49 | table 47, table_macro 2 | 13 | 7 |
| pragma | 37 | pragma 37, table 4 | 0 | 7 |
| variant | 14 | macro 1, scalar 13 | 11 | 8 |
| spatial | 11 | scalar 11 | 11 | 8 |
| operator | 23 | scalar 23 | 2 | 9a |
| pg_compat | 45 | macro 45 | 2 | 9b |
| collation | 282 | scalar 282 | 153 | 9c |
| internal | 32 | scalar 32 | 13 | 9d |
| **total** | **1,019** | | **260** | |

---

### 2.1 String (`string`) — 52 names (all scalar)

Existing scaffolding: `Varchar` + basic text/`LIKE` helpers in `functions/scalar.blood` (`codepoints`, fold, `like_match`, `substr_impl` via eval). Missing work is mostly straightforward; watch DuckDB's distinction between char count (`length`) and byte count (`strlen`), the grapheme-cluster variants (`*_grapheme`), `octet_length` (catalog overloads take BIT/BLOB, not VARCHAR, and return byte count), `format` (fmt syntax) vs `printf` (printf syntax), and ICU/Unicode-dependent `strip_accents`/`nfc_normalize`/`icu_sort_key`.

```text
bar bit_length create_sort_key damerau_levenshtein editdist3 format formatReadableDecimalSize
formatReadableSize format_bytes hamming hive_partition_component icu_sort_key ilike_escape jaccard
jaro_similarity jaro_winkler_similarity lcase left_grapheme length_grapheme levenshtein like_escape
mismatches nfc_normalize not_ilike_escape not_like_escape octet_length ord overlay parse_dirname
parse_dirpath parse_filename parse_path path_join position prefix printf right_grapheme split str_split
str_split_regex string_split string_split_regex string_to_array strip_accents strlen substring_grapheme
suffix translate ucase unicode url_decode url_encode
```

Key return types: most VARCHAR; `position`, `strlen`, `octet_length`, `bit_length`, `hamming`, `levenshtein`, `mismatches`, `editdist3` → BIGINT; `prefix`/`suffix`/`like_escape`/`ilike_escape` → BOOLEAN; `unicode`/`ord` → INTEGER; `split`/`str_split`/`string_split`/`string_split_regex`/`string_to_array`/`parse_path` → VARCHAR[]; `create_sort_key` → BLOB; `icu_sort_key` → VARCHAR (ICU sort key); `bar` → VARCHAR bar string. `format`/`printf` use DuckDB format specifiers, not C printf exactly; `formatReadableSize`/`formatReadableDecimalSize` retain catalog camelCase.

### 2.2 Regex (`regex`) — 6 names (5 scalar + 1 macro)

Existing scaffolding: `functions/regex.blood` already implements a regex compiler/runner (`rx_compile`, `rx_run`, `rx_find`, `rx_append_slice`, `regexp_matches_impl`, `regexp_replace_impl`). Add capture-group extraction and splitting on top of that engine rather than a second regex engine. `regexp_split_to_table` is a table-returning macro (needs `unnest`/table-macro plumbing or list expansion).

```text
regexp_escape regexp_extract regexp_extract_all regexp_full_match regexp_split_to_array
regexp_split_to_table*
```

Returns: `regexp_extract` VARCHAR (group 0 default; options arg), `regexp_extract_all` VARCHAR[], `regexp_full_match` BOOLEAN, `regexp_split_to_array` VARCHAR[], `regexp_escape` VARCHAR, `regexp_split_to_table` table/set.

### 2.3 Math / trig / numeric (`math`) — 37 names (36 scalar + 1 macro)

Existing scaffolding: `abs`, `ceil`/`ceiling`, `floor`, `round`, `trunc`, `sqrt`, `pow`/`power`, `exp`, `ln`, `log`/`log10`, basic trig, `pi`, `radians`/`degrees` in `scalar.blood`/`eval.blood`. Add the rest on the same fused numeric path; preserve DECIMAL vs DOUBLE rules and special values (`isnan`/`isinf`/`isfinite`, `signbit`, `nextafter`). `add`/`subtract`/`multiply`/`divide` are operator-name aliases (not only numeric: date/time/interval/timezone overloads exist in 2.0); `fdiv` is macro `floor(x / y)`; `decimal_division` takes optional scale and returns DECIMAL; `factorial`/`binom` → HUGEINT; `setseed` returns NULL-ish and seeds `random()`.

```text
acos acosh add asin asinh atan atan2 atanh binom cbrt cosh cot decimal_division divide even factorial
fdiv* fmod gamma gcd greatest_common_divisor isfinite lcm least_common_multiple lgamma log2 multiply
nextafter random round_even roundbankers setseed signbit sinh subtract tanh to_base
```

### 2.4 Conditional / generic / type-function machinery (`conditional_generic`) — 18 names (17 scalar + 1 macro)

This bucket is small but architecturally heavy: it covers `TYPE` values (`get_type`, `make_type`, `cast_to_type`, `replace_type`, `can_cast_implicitly`), `switch` (MAP-driven CASE), lambdas (`invoke`), aggregate-state introspection (`combine`, `aggregate`, `finalize`, `to_aggregate_state`), enum helpers (`enum_code`, `enum_range_boundary`), `constant_or_null`, `error`, `alias`, `vector_type`, and the `assert_true` macro. Prerequisites: `TYPE` and `TUPLE` logical types (new in 2.0); lambda syntax (`x -> expr`) in parser/binder; aggregate-state export/import API. `error(msg)` throws; `constant_or_null(arg1, arg2)` returns arg2 only when arg1 is a constant (otherwise NULL).

```text
aggregate alias assert_true* can_cast_implicitly cast_to_type combine constant_or_null enum_code
enum_range_boundary error finalize get_type invoke make_type replace_type switch to_aggregate_state
vector_type
```

### 2.5 Date / time (`date_time`) — 56 names (54 scalar + 2 macros)

Existing scaffolding: `functions/datetime.blood` already has date-part extraction, truncation, `last_day`, `make_date`/`make_timestamp`, `date_diff`/`date_add`, interval arithmetic, `strftime`/`strptime`, weekday/month names and ISO-week helpers; `functions/scalar.blood` wires the existing names. Missing items are mostly aliases (`datepart`/`datetrunc`/`date_sub`/`datesub`), additional fields/epochs, and timezone/NS/time-bucket functions. **Type prerequisites:** `TIMESTAMP WITH TIME ZONE`, `TIME WITH TIME ZONE`, `TIMESTAMP_NS`, `TIMESTAMPTZ_NS`; in 2.0 `now()`/`transaction_timestamp()`/`make_timestamptz()` return TIMESTAMPTZ, `get_current_time()` returns TIME WITH TIME ZONE, while `time '12:00:00'` and plain `timestamp` stay TIME/TIMESTAMP (probe: `typeof(current_time)` = `TIME WITH TIME ZONE`, `typeof(now())` = `TIMESTAMP WITH TIME ZONE`, `typeof(current_date)` = `DATE`). `time_bucket` returns DATE/TIME/TIMESTAMP/TIMESTAMPTZ depending on input and takes optional offset/origin/timezone; default origin is 2000-01-03 for sub-month buckets and 2000-01-01 for month/year buckets. `timezone` has TZ extraction and conversion overloads; `normalized_interval` normalizes interval; `timetz_byte_comparable` is a sort-key helper.

```text
age ago* century current_date current_localtime current_localtimestamp date_sub datepart datesub
datetrunc dayname dayofmonth days_in_month* decade epoch_ns epoch_us era get_current_time
get_current_timestamp isodow isoyear julian make_time make_timestamp_ms make_timestamp_ns
make_timestamptz millennium monthname nanosecond normalized_interval now time_bucket
timetz_byte_comparable timezone timezone_hour timezone_minute to_centuries to_days to_decades to_hours
to_microseconds to_millennia to_milliseconds to_minutes to_months to_quarters to_seconds to_timestamp
to_weeks to_years today transaction_timestamp try_strptime weekday weekofyear yearweek
```

### 2.6 List / array (`list_array`) — 119 names (77 scalar + 42 macros)

Existing scaffolding: `List` type exists (`LogicalType.List`) and `list_contains`/`list_extract`/`list_value`/`cardinality`/`len` are wired. Most missing functions are DuckDB's `list_*` API plus the parallel `array_*` aliases. **2.0 `ARRAY` is a distinct fixed-length type** (`array_value(1,2)` has type `INTEGER[2]`, whereas `[1,2]` is `INTEGER[]`; `array_value()` returns `ARRAY`, and `array_length` accepts both). Higher-order functions (`list_transform`, `list_filter`, `list_reduce`, `list_apply`, `apply`, `filter`, `reduce`) need parser/binder/exec lambda support (`x -> expr`); `list_aggr`/`list_aggregate` dispatch an aggregate by name and the `list_*` aggregate macros (`list_sum`, `list_avg`, `list_histogram`, ...) expand through them. `list_pack`/`list_value` differences matter for empty/null lists; `list_zip` truncates to shortest; `flatten` flattens nested lists; `grade_up` returns BIGINT[] positions; `equi_width_bins` returns ANY[]; `is_histogram_other_bin` BOOLEAN; `generate_subscripts` is a table-returning macro.

```text
apply array_aggr array_aggregate array_append* array_apply array_cat array_concat array_contains
array_cosine_distance array_cosine_similarity array_cross_product array_distance array_distinct
array_dot_product array_extract array_filter array_grade_up array_has array_has_all array_has_any
array_indexof array_inner_product array_intersect array_length array_negative_dot_product
array_negative_inner_product array_pop_back* array_pop_front* array_position array_prepend*
array_push_back* array_push_front* array_reduce array_resize array_reverse* array_reverse_sort
array_select array_slice array_sort array_to_string* array_to_string_comma_default* array_transform
array_unique array_value array_where array_zip equi_width_bins filter flatten generate_subscripts*
grade_up is_histogram_other_bin list_aggr list_aggregate list_any_value* list_append* list_apply
list_approx_count_distinct* list_avg* list_bit_and* list_bit_or* list_bit_xor* list_bool_and*
list_bool_or* list_cat list_concat list_cosine_distance list_cosine_similarity list_count* list_distance
list_distinct list_dot_product list_element list_entropy* list_filter list_first* list_grade_up list_has
list_has_all list_has_any list_histogram* list_indexof list_inner_product list_intersect list_kurtosis*
list_kurtosis_pop* list_last* list_mad* list_max* list_median* list_min* list_mode*
list_negative_dot_product list_negative_inner_product list_pack list_position list_prepend*
list_product* list_reduce list_resize list_reverse* list_reverse_sort list_select list_sem*
list_skewness* list_slice list_sort list_stddev_pop* list_stddev_samp* list_string_agg* list_sum*
list_transform list_unique list_var_pop* list_var_samp* list_where list_zip reduce unpivot_list
```

### 2.7 Struct / map (`struct_map`) — 19 names (17 scalar + 2 macros)

Existing scaffolding: `Struct`, `Map`, `Union` logical types and basic `map`, `map_extract`, `map_keys`, `map_values`, `struct_pack`, `struct_extract`, `union_value`, `union_tag`, `union_extract` exist. Missing `map_*`/`struct_*` functions are mostly straightforward on the existing composite values; `row()` returns TUPLE (2.0 new type, also produced by `(a,b)` expressions), `struct_values` returns `TUPLE` (unnamed struct), `map_entries` returns `STRUCT(key, value)[]`, `map_extract_value` returns the single value type `V`, `map_concat` merges maps (accepts varargs/map or list arguments), `remap_struct` takes `(input, target_type, mapping, defaults)`, and the two `map_contains_*` names are macros. `struct_keys`/`struct_values` are 2.0-new.

```text
map_concat map_contains map_contains_entry* map_contains_value* map_entries map_extract_value
map_from_entries remap_struct row struct_concat struct_contains struct_extract_at struct_has
struct_indexof struct_insert struct_keys struct_position struct_update struct_values
```

### 2.8 JSON (`json`) — 41 names (35 scalar + 6 macros)

No JSON type/parser exists in buckdb (`LogicalType` has no `JSON`); DuckDB 2.0.1 statically links the JSON extension. Missing work includes JSON logical type + casts, JSON path parsing (`$`, `.key`, `[i]`, wildcards), JSON parse/serialize, and the 31 pre-2.0 + 10 new functions. `json_extract` returns JSON, `json_extract_string`/`->>` return VARCHAR, `json_valid` BOOLEAN, `json_type` VARCHAR, `json_keys` VARCHAR[], `json_transform(_strict)` applies a structure, `json_serialize_sql`/`json_serialize_plan` return JSON (2.0 SQL/plan introspection), `json_deserialize_sql` accepts JSON. New 2.0 items here: `json_deep_merge`, `json_insert`, `json_merge_patch_diff`, `json_normalize`, `json_remove`, `json_replace`, `json_set`, `json_strip_nulls`, plus macros `json_copy_strftime_if_date`/`_timestamp`; `json` is a macro for `json_extract(x, '$')`. JSON table readers (`json_each`, `json_tree`, `read_json*`, `read_ndjson*`) are in §2.14 to keep table functions together.

```text
array_to_json from_json from_json_strict json* json_array json_array_length json_contains
json_copy_strftime_if_date* json_copy_strftime_if_timestamp* json_deep_merge json_deserialize_sql
json_exists json_extract json_extract_path json_extract_path_text json_extract_string json_group_array*
json_group_object* json_group_structure* json_insert json_keys json_merge_patch json_merge_patch_diff
json_normalize json_object json_pretty json_quote json_remove json_replace json_serialize_plan
json_serialize_sql json_set json_strip_nulls json_structure json_transform json_transform_strict
json_type json_valid json_value row_to_json to_json
```

### 2.9 Bit / bitstring (`bit`) — 7 names (all scalar)

`BIT`/`BITSTRING` type is absent from `LogicalType`; Blob and integer types exist. `bitstring(text, length)` casts text to BIT; `get_bit(bitstring, n)` returns INTEGER with leftmost bit index 0; `set_bit` returns BIT; `bit_count` returns TINYINT/SMALLINT/BIGINT; `bit_position` BIGINT; `bitstring_byte_comparable` returns BLOB sort key; `xor` bitwise XOR. Related missing bit aggregates (`bit_and`, `bit_or`, `bit_xor`, `bitstring_agg`) are in §2.12; bitwise operators (`& | ~ ^ << >>`) are in §2.17.

```text
bit_count bit_position bitstring bitstring_byte_comparable get_bit set_bit xor
```

### 2.10 Encoding / hash / blob (`encoding`) — 21 names (19 scalar + 2 macros)

Existing scaffolding: `Blob` type + Varchar; no crypto/hash implementation found. `encode(string)` → BLOB, `decode(blob[, error_option])` → VARCHAR, `base64`/`to_base64` ↔ `from_base64`, `hex`/`to_hex` ↔ `unhex`/`from_hex`, `bin`/`unbin`, `to_binary`/`from_binary`; `md5`/`sha1`/`sha256` return VARCHAR hex, `hash` returns UBIGINT (non-cryptographic DuckDB hash), `md5_number` returns UHUGEINT (requires UHUGEINT type), `parse_formatted_bytes` returns UBIGINT and parses human-readable sizes. `md5_number_lower`/`_upper` are macros.

```text
base64 bin decode encode from_base64 from_binary from_hex hash hex md5 md5_number md5_number_lower*
md5_number_upper* parse_formatted_bytes sha1 sha256 to_base64 to_binary to_hex unbin unhex
```

### 2.11 UUID (`uuid`) — 6 names (all scalar)

`Uuid` type exists. `uuid()`/`gen_random_uuid()`/`uuidv4()` return UUID v4; `uuidv7()` time-ordered v7; `uuid_extract_timestamp` returns TIMESTAMP WITH TIME ZONE (requires TZ type); `uuid_extract_version` returns UINTEGER. Small, low-risk wave item; mostly random-generation and bit parsing.

```text
gen_random_uuid uuid uuid_extract_timestamp uuid_extract_version uuidv4 uuidv7
```

### 2.12 Aggregates (`aggregate`) — 60 names (56 aggregate + 4 macros; `histogram` is also table_macro)

Existing scaffolding: `AggKind` (23 kinds) + `AggState` supports count/sum/avg/min/max/first/count_if/bool_and/bool_or/arg_min/arg_max/stddev/variance/median/quantile_cont/quantile_disc/string_agg/list, with ordering helpers and 2-arg `step_pair`. Missing families below. Grouped by implementation shape:

- **basic / null-handling / aliases (23)** — any_value, arbitrary, arg_max_null, arg_max_nulls_last, arg_min_null, arg_min_nulls_last, argmax, argmin, combine_aggr, count_star, countif, decimal_average, favg, fsum, group_concat, last, listagg, max_by, mean, min_by, product, sum_no_overflow, variant_group_object
- **statistics / regression (18)** — corr, covar_pop, covar_samp, entropy, kurtosis, kurtosis_pop, mad, regr_avgx, regr_avgy, regr_count, regr_intercept, regr_r2, regr_slope, regr_sxx, regr_sxy, regr_syy, sem, skewness
- **approximate / quantile / histogram / mode / lttb (9)** — approx_count_distinct, approx_quantile, approx_top_k, histogram, histogram_exact, lttb, mode, quantile, reservoir_quantile
- **bit aggregates (4)** — bit_and, bit_or, bit_xor, bitstring_agg
- **kahan sums (2)** — kahan_sum, sumkahan
- **aggregate macros (4)** — geomean*, geometric_mean*, wavg*, weighted_avg*

Semantics/return types to preserve: `count_if`/`countif` → HUGEINT (matches existing `CountIf`), `count_star` → BIGINT; `mean` alias of `avg`; `favg`/`fsum`/`kahan_sum`/`sumkahan` → DOUBLE Kahan summation; `decimal_average` → DECIMAL same width/scale as input with banker's rounding; `any_value` first non-NULL vs `arbitrary` first value including NULL (both ordering-sensitive); `arg_min/max_null` and `*_nulls_last` variants control NULL ordering; `last` differs from `first`; `mode` → ANY; `median` → DOUBLE; `quantile`/`quantile_cont/disc`; `approx_quantile` T-Digest; `reservoir_quantile` optional sample size; `approx_count_distinct` HyperLogLog → BIGINT; `approx_top_k`; `histogram`/`histogram_exact` → MAP; `bit_and/or/xor` → same integer/bit type as input (catalog covers TINYINT..HUGEINT, unsigned, UHUGEINT, BIT); `bitstring_agg` → BIT; `skewness`/`kurtosis`/`kurtosis_pop`/`corr`/`regr_*`/`covar_*` → DOUBLE; `mad` → FLOAT/DOUBLE or INTERVAL for temporal; `sem` DOUBLE; `entropy` DOUBLE log2; `lttb` → `STRUCT(x <timestamp type>, y DOUBLE|FLOAT)[]` (ordered aggregate, requires ORDER BY); `combine_aggr` + `to_aggregate_state` (in §2.4) form aggregate-state import/combine; `variant_group_object` → VARIANT (needs VARIANT type); `geomean`/`geometric_mean`/`wavg`/`weighted_avg` are macro rewrites over `avg`/`ln`/`sum`/`exp`. `group_concat`/`listagg` are string_agg aliases.

### 2.13 Window (`window`) — 5 names (all window; + 8 window functions already implemented)

Existing window machinery in `planner/bind_expr.blood` recognizes `row_number`, `rank`, `dense_rank`, `ntile`, `lag`, `lead`, `first_value`, `last_value`, and aggregate names over windows. Add `cume_dist`, `percent_rank`, `nth_value(expr, n)` with IGNORE/RESPECT NULLS, `rank_dense` (BIGINT; alias/companion of dense_rank with no gaps), and 2.0-new `fill(expr)` (fills missing values by linear interpolation using ORDER BY as X axis). Check/existing AST `WindowFrame` supports the needed frames and null treatment; `fill` is ordered-window specific.

```text
cume_dist fill nth_value percent_rank rank_dense
```

### 2.14 Table functions (`table_functions`) — 54 names (53 table + 1 table_macro)

Existing table-function binder only handles `read_csv`, `read_parquet`, `generate_series`, `range` (constant string path for file readers). Missing names split by role:

- **Parquet metadata/readers (8):** parquet_bloom_probe, parquet_file_metadata, parquet_full_metadata, parquet_kv_metadata, parquet_metadata, parquet_page_index, parquet_scan, parquet_schema
  Existing `storage.parquet_schema`/parquet reader can be extended to footer/page/bloom metadata; `parquet_full_metadata` and `parquet_page_index` are 2.0-new; `parquet_scan` is the alias of `read_parquet`. Return tables contain nested STRUCT/LIST/MAP/BLOB columns and need the composite renderer/types.
- **JSON / NDJSON readers (10):** json_each, json_tree, read_json, read_json_auto, read_json_objects, read_json_objects_auto, read_ndjson, read_ndjson_auto, read_ndjson_objects, read_single_json_file
  Depend on JSON type/parser/sniffer (§2.8); `json_each`/`json_tree` expand JSON values into rows; `read_json_auto`/`read_ndjson_auto` sniff; `read_single_json_file` new 2.0. `read_single_csv_file`/`read_single_parquet_file` are grouped under file IO below.
- **File IO / table-query (15):** arrow_scan, arrow_scan_dumb, glob, pandas_scan, python_arrow_scan, python_map_function, read_blob, read_csv_auto, read_duckdb, read_single_csv_file, read_single_parquet_file, read_text, repeat_row, sniff_csv, unnest
  `read_csv_auto`/`sniff_csv` require CSV dialect/type sniffer; `read_blob`/`read_text` expose file metadata/content tables; `glob` expands patterns; `read_duckdb` (new 2.0) reads DuckDB database files (heavy; probably defer unless attach/read is in scope); `read_single_*` (new 2.0) are single-file variants avoiding globbing; `unnest` expands list/struct columns to rows; `repeat_row` is range-like; `arrow_scan`/`pandas_scan`/`python_*` are interop helpers (not meaningful without Arrow/Python bindings).
- **System / admin / query / test (21):** add_grammar_extension, checkpoint, create_external_resource, deregister_external_resource, destroy_external_resource, disable_logging, enable_logging, histogram_values, icu_calendar_names, pg_timezone_names, query, query_table, register_external_resource, register_external_resource_type, remove_grammar_extension, seq_scan, summary, test_all_types, test_vector_types, truncate_duckdb_logs, which_secret
  Mostly admin/diagnostic: logging/profiling toggles, external resources, grammar extensions, checkpoints, `query`/`query_table` (dynamic SQL), `summary`, `seq_scan`, `test_all_types`/`test_vector_types` (fixtures), `which_secret`, `icu_calendar_names`, `pg_timezone_names`, `histogram_values` (table_macro). These can be stubs or deferred; mark `NOT_IMPLEMENTED` rather than fake results.

### 2.15 Metadata / introspection (`metadata_introspection`) — 49 names (47 table + 2 table_macro)

These are virtual catalog tables that should read the engine's own catalog/settings/function registry rather than duplicating data. 13 are new in 2.0. Split:

- **`duckdb_*` table functions (38):** duckdb_approx_database_count, duckdb_available_metrics, duckdb_columns, duckdb_connection_count, duckdb_constraints, duckdb_coordinate_systems, duckdb_databases, duckdb_dependencies, duckdb_dialects, duckdb_eviction_queues, duckdb_extension_repositories, duckdb_extensions, duckdb_external_file_cache, duckdb_external_resource_types, duckdb_external_resources, duckdb_functions, duckdb_grammar_extensions, duckdb_indexes, duckdb_keywords, duckdb_live_query_metrics, duckdb_log_contexts, duckdb_logs, duckdb_memory, duckdb_optimizers, duckdb_prepared_statements, duckdb_schemas, duckdb_secret_type_parameters, duckdb_secret_types, duckdb_secrets, duckdb_sequences, duckdb_settings, duckdb_table_sample, duckdb_tables, duckdb_temporary_files, duckdb_triggers, duckdb_types, duckdb_variables, duckdb_views
- **`duckdb_*` table macros (2):** duckdb_logs_parsed, duckdb_profiling_settings
- **`pragma_*` table functions (9):** pragma_collations, pragma_database_size, pragma_metadata_info, pragma_platform, pragma_show, pragma_storage_info, pragma_table_info, pragma_user_agent, pragma_version
  Build order: implement core `duckdb_functions`, `duckdb_types`, `duckdb_settings`, `duckdb_tables`/`columns`/`schemas`/`views`/`databases`, `duckdb_keywords`, `duckdb_extensions`, `duckdb_sequences`, `duckdb_indexes`, `duckdb_constraints` first; then the pragma_* wrappers (`pragma_version`, `pragma_platform`, `pragma_table_info`, `pragma_show`, `pragma_collations`, `pragma_database_size`, `pragma_storage_info`, `pragma_metadata_info`, `pragma_user_agent`). Many 2.0-new tables depend on subsystems buckdb does not have yet (`duckdb_live_query_metrics`, `duckdb_available_metrics`, `duckdb_logs*`, `duckdb_eviction_queues`, `duckdb_prepared_statements`, `duckdb_secrets*`, `duckdb_external_resources*`, `duckdb_grammar_extensions`, `duckdb_triggers`, `duckdb_variables`, `duckdb_optimizers`) — return empty/appropriate schema or defer. `duckdb_connection_count`, `duckdb_coordinate_systems`, `duckdb_dialects`, `duckdb_extension_repositories` also 2.0-new.

### 2.16 Pragma / settings commands (`pragma`) — 37 names (37 pragma; `version` is also scalar and listed in §2.21)

The catalog has 38 pragma-type names; `version` is listed once in system/session info to keep the partition unique, so 37 appear here. 2.0 settings list is 167 vs 129 (see §1.2). These names need a PRAGMA/settings dispatch layer (or table-function aliases); many are aliases or toggle flags (`enable_/disable_`). `show`/`show_tables`/`show_databases`/`table_info`/`database_size`/`storage_info`/`metadata_info`/`platform`/`user_agent`/`version` overlap with metadata surfaces. `add_parquet_key`, `copy_database`, `import_database` imply import/key features that may be out of scope; `json_execute_serialized_sql`, `force_checkpoint`, `disable_profiling`/`enable_profiling` are shared with table-type names.

```text
add_parquet_key collations copy_database database_list database_size disable_checkpoint_on_shutdown
disable_object_cache disable_optimizer disable_print_progress_bar disable_profile disable_profiling
disable_progress_bar disable_verification disable_verify_parallelism enable_checkpoint_on_shutdown
enable_object_cache enable_optimizer enable_print_progress_bar enable_profile enable_profiling
enable_progress_bar enable_verification extension_versions force_checkpoint functions import_database
json_execute_serialized_sql metadata_info platform show show_databases show_tables show_tables_expanded
storage_info table_info user_agent verify_parallelism
```

### 2.17 Operators (`operator`) — 23 missing names (all scalar symbols/keywords; + 13 implemented)

Parser/tokenizer currently supports binary `+ - * / // % = != < <= > >= ||` and unary `-`/`+` (13 catalog operator names implemented; `<>` is accepted by the tokenizer but has no catalog entry). It also supports LIKE/ILIKE/NOT LIKE/NOT ILIKE, IN, BETWEEN, IS NULL, AND/OR syntax. Missing symbols/keywords below; `!~~`, `!~~*`, `~~`, `~~*`, `~~~` correspond to LIKE/ILIKE or NOT-regex syntax (LIKE/ILIKE syntax already works, but direct symbol calls are not exposed). `~` in the catalog is unary bitwise NOT; binary regex match `~` is a parser-only operator in DuckDB (2.0 probe: `'abc' ~ 'a.*'` is true) and is not in the catalog list. `IS DISTINCT FROM`/`IS NOT DISTINCT FROM` are missing parser constructs (null-safe comparison). `&&` has list and geometry overloads; `@>`/`<@` list containment; `->>` is JSON extract (its binary `->` sibling is parser syntax and has no catalog entry, so it is absent from this name list but still a parser gap for JSON). The catalog name `~` is unary bitwise NOT; binary regex match `~` is a DuckDB parser operator (probe `'abc' ~ 'a.*'` is true) that likewise has no catalog entry. Direct `~~`-family calls are missing even though LIKE/ILIKE syntax exists.

```text
!__postfix !~~ !~~* & && ** ->> <-> << <=> <@ >> @ @> IS DISTINCT FROM IS NOT DISTINCT FROM ^ ^@ | ~ ~~
~~* ~~~
```

Per-operator notes: `!` postfix factorial (`!__postfix`, HUGEINT), `**`/`^` power (DOUBLE), `@` unary abs (numeric), `^@` starts_with (string), `& | ~ ^ << >>` bitwise, `&&` list/geometry overlap, `<->` Euclidean distance (list), `<=>` cosine distance (list), `@>`/`<@` list containment, `->>` JSON path extract (VARCHAR/JSON), `IS DISTINCT FROM` / `IS NOT DISTINCT FROM` BOOLEAN with NULL treated as comparable. `||` is implemented but currently binds only Varchar; DuckDB also has list/blob overloads.

### 2.18 Collation (`collation`) — 282 names (all scalar; 153 new in 2.0)

All `collate_*` and `icu_collate_*` names come from the ICU extension (`icu` statically linked in 2.0.1). buckdb has only ASCII fold in `scalar.blood`; no ICU/CLDR collation. Do **not** hand-write 282 functions: generate the collation table from ICU (or a collation library), plus `COLLATE` syntax / `create_sort_key` (in §2.1 string) and `icu_sort_key` (§2.1). `icu_collate_yue`/`icu_collate_yue_cn` were removed in 2.0; `icu_sort_key` is NOT a `collate_*` name and is counted in string. New 2.0 collation count 153; 129 existed in 1.4.

```text
collate_aa collate_af collate_am collate_ar collate_ar_sa collate_as collate_az collate_bal collate_be
collate_bg collate_blo collate_bn collate_bo collate_br collate_bs collate_ca collate_ceb collate_chr
collate_cs collate_cu collate_cy collate_da collate_de collate_de_at collate_dsb collate_dz collate_ee
collate_el collate_en collate_en_us collate_eo collate_es collate_et collate_fa collate_fa_af collate_ff
collate_fi collate_fil collate_fo collate_fr collate_fr_ca collate_fy collate_ga collate_gl collate_gu
collate_ha collate_haw collate_he collate_he_il collate_hi collate_hr collate_hsb collate_hu collate_hy
collate_id collate_id_id collate_ig collate_is collate_it collate_ja collate_ka collate_kk collate_kl
collate_km collate_kn collate_ko collate_kok collate_ku collate_ky collate_lb collate_lij collate_lkt
collate_ln collate_lo collate_lt collate_lv collate_mk collate_ml collate_mn collate_mr collate_ms
collate_mt collate_my collate_nb collate_nb_no collate_ne collate_nl collate_nn collate_no
collate_noaccent collate_nso collate_om collate_or collate_pa collate_pa_in collate_pl collate_ps
collate_pt collate_ro collate_ru collate_sa collate_se collate_sgs collate_si collate_sk collate_sl
collate_smn collate_sq collate_sr collate_sr_ba collate_sr_me collate_sr_rs collate_ssy collate_st
collate_sv collate_sw collate_ta collate_te collate_th collate_tk collate_tn collate_to collate_tr
collate_ug collate_uk collate_ur collate_uz collate_vi collate_vo collate_wae collate_wo collate_xh
collate_yi collate_yo collate_zh collate_zh_cn collate_zh_hk collate_zh_mo collate_zh_sg collate_zh_tw
collate_zu icu_collate_aa icu_collate_af icu_collate_am icu_collate_ar icu_collate_ar_sa icu_collate_as
icu_collate_az icu_collate_bal icu_collate_be icu_collate_bg icu_collate_blo icu_collate_bn
icu_collate_bo icu_collate_br icu_collate_bs icu_collate_ca icu_collate_ceb icu_collate_chr
icu_collate_cs icu_collate_cu icu_collate_cy icu_collate_da icu_collate_de icu_collate_de_at
icu_collate_dsb icu_collate_dz icu_collate_ee icu_collate_el icu_collate_en icu_collate_en_us
icu_collate_eo icu_collate_es icu_collate_et icu_collate_fa icu_collate_fa_af icu_collate_ff
icu_collate_fi icu_collate_fil icu_collate_fo icu_collate_fr icu_collate_fr_ca icu_collate_fy
icu_collate_ga icu_collate_gl icu_collate_gu icu_collate_ha icu_collate_haw icu_collate_he
icu_collate_he_il icu_collate_hi icu_collate_hr icu_collate_hsb icu_collate_hu icu_collate_hy
icu_collate_id icu_collate_id_id icu_collate_ig icu_collate_is icu_collate_it icu_collate_ja
icu_collate_ka icu_collate_kk icu_collate_kl icu_collate_km icu_collate_kn icu_collate_ko
icu_collate_kok icu_collate_ku icu_collate_ky icu_collate_lb icu_collate_lij icu_collate_lkt
icu_collate_ln icu_collate_lo icu_collate_lt icu_collate_lv icu_collate_mk icu_collate_ml icu_collate_mn
icu_collate_mr icu_collate_ms icu_collate_mt icu_collate_my icu_collate_nb icu_collate_nb_no
icu_collate_ne icu_collate_nl icu_collate_nn icu_collate_no icu_collate_noaccent icu_collate_nso
icu_collate_om icu_collate_or icu_collate_pa icu_collate_pa_in icu_collate_pl icu_collate_ps
icu_collate_pt icu_collate_ro icu_collate_ru icu_collate_sa icu_collate_se icu_collate_sgs
icu_collate_si icu_collate_sk icu_collate_sl icu_collate_smn icu_collate_sq icu_collate_sr
icu_collate_sr_ba icu_collate_sr_me icu_collate_sr_rs icu_collate_ssy icu_collate_st icu_collate_sv
icu_collate_sw icu_collate_ta icu_collate_te icu_collate_th icu_collate_tk icu_collate_tn icu_collate_to
icu_collate_tr icu_collate_ug icu_collate_uk icu_collate_ur icu_collate_uz icu_collate_vi icu_collate_vo
icu_collate_wae icu_collate_wo icu_collate_xh icu_collate_yi icu_collate_yo icu_collate_zh
icu_collate_zh_cn icu_collate_zh_hk icu_collate_zh_mo icu_collate_zh_sg icu_collate_zh_tw icu_collate_zu
```

### 2.19 Variant (`variant`) — 14 names (13 scalar + 1 macro; 11 new in 2.0)

`VARIANT` is in the 1.4 catalog types but absent from buckdb `LogicalType`; 2.0 adds `PARQUET_VARIANT` and almost the whole function family. Needs variant binary encoding, nested/list/map/struct conversion, canonical normalization, sort comparator and parquet-variant conversion. `stats(expression)` → VARIANT (possibly depends on JSON), `variant_group_array` is a macro; `variant_group_object` is an aggregate (listed in §2.12). `variant_comparator` returns BLOB sort key; `variant_normalize`/`variant_bytes_to_variant`/`variant_to_parquet_variant` → VARIANT/PARQUET_VARIANT; `variant_type`/`variant_keys` → VARCHAR/VARCHAR[]; `variant_extract`/`variant_extract_string`; `variant_array_length`, `variant_contains`, `variant_exists`, `variant_typeof`.

```text
stats variant_array_length variant_bytes_to_variant variant_comparator variant_contains variant_exists
variant_extract variant_extract_string variant_group_array* variant_keys variant_normalize
variant_to_parquet_variant variant_type variant_typeof
```

### 2.20 Spatial / geometry (`spatial`) — 11 names (all scalar; all 11 new in 2.0)

All 11 are 2.0-new and require a `GEOMETRY` logical type (also new) and CRS handling; `st_*` are WKB/WKT/GeoJSON conversions, CRS get/set, extent intersection, and `vertex_extract(geom, coordinate)` returns DOUBLE. The spatial extension is not installed, but these names appear in 2.0.1's built-in core function catalog; implement the type/representation before the functions. No existing geometry scaffold found in `types/types.blood`.

```text
st_asbinary st_asgeojson st_astext st_aswkb st_aswkt st_crs st_geomfromgeojson st_geomfromwkb
st_intersects_extent st_setcrs vertex_extract
```

### 2.21 System / session info (`system_info`) — 25 names (19 scalar + 10 macros + `version` also pragma; 5 names dual-type)

`current_database`/`current_query`/`current_schema`/`current_schemas` exist as both scalar functions and macros (same name); `version` as scalar and pragma; `current_catalog`, `current_database`, `current_query`, `current_role`, `current_schema`, `current_schemas`, `current_user`, `session_user`, `user`, `get_block_size` are macro-type forms. Most are cheap session info; sequences (`currval`, `nextval`, `setval`) need a sequence catalog and transaction state; `current_setting` reads the settings surface; `txid_current`/`current_transaction_id`/`current_connection_id` require transaction/session state; `sleep_ms` returns a NULL value; `write_log`/`parse_duckdb_log_message`/`truncate_duckdb_logs`/`duckdb_logs*` tie into logging; `get_block_size` macro queries `pragma_database_size`; `index_key` returns BLOB; `in_search_path` introspection.

```text
current_catalog* current_connection_id current_database current_query current_query_id current_role*
current_schema current_schemas current_setting current_transaction_id current_user* currval
get_block_size* getvariable in_search_path index_key nextval parse_duckdb_log_message session_user*
setval sleep_ms txid_current user* version write_log
```

### 2.22 PostgreSQL compatibility (`pg_compat`) — 45 names (all macros)

All are catalog type `macro`; mostly PG catalog/privilege compatibility shims (`has_*_privilege`, `pg_*_is_visible`, `pg_get_*`, `obj_description`, `format_type`/`format_pg_type`, `pg_typeof`, inet stubs, `map_to_pg_oid`/`map_type_id_to_pg_oid`, `pg_sleep`). Many can return NULL/false or map to `duckdb_*` metadata; those that format types/views depend on `duckdb_types`/`pg_oid` mapping. Low user-facing priority; implement after metadata tables if at all.

```text
col_description format_pg_type format_type has_any_column_privilege has_column_privilege
has_database_privilege has_foreign_data_wrapper_privilege has_function_privilege has_language_privilege
has_schema_privilege has_sequence_privilege has_server_privilege has_table_privilege
has_tablespace_privilege inet_client_addr inet_client_port inet_server_addr inet_server_port
map_to_pg_oid map_type_id_to_pg_oid obj_description pg_collation_is_visible pg_conf_load_time
pg_conversion_is_visible pg_function_is_visible pg_get_constraintdef pg_get_expr pg_get_viewdef
pg_has_role pg_is_other_temp_schema pg_my_temp_schema pg_opclass_is_visible pg_operator_is_visible
pg_opfamily_is_visible pg_postmaster_start_time pg_size_pretty pg_sleep pg_table_is_visible
pg_ts_config_is_visible pg_ts_dict_is_visible pg_ts_parser_is_visible pg_ts_template_is_visible
pg_type_is_visible pg_typeof shobj_description
```

### 2.23 Internal (`internal`) — 32 names (all scalar; 13 new in 2.0)

Not user-facing; generated by optimizer/compression/table-filter machinery. `__between`/`__cast` are covered by parser syntax (BETWEEN/CAST), and many `__internal_compress_*`/`__internal_decompress_*` exist for compressed materialization; `__internal_json_copy_to_*` only matter with JSON; `__internal_tablefilter_*` for table-filter pushdown/bloom filters; `__internal_barrier`, `__internal_compressed_materialization_cast`. Keep counted separately; no need to implement unless the corresponding optimizer features are added (recommend stubbing in a final optional wave).

```text
__between __cast __internal_barrier __internal_compress_geometry_point
__internal_compress_integral_ubigint __internal_compress_integral_uinteger
__internal_compress_integral_usmallint __internal_compress_integral_utinyint
__internal_compress_string_hugeint __internal_compress_string_ubigint
__internal_compress_string_uhugeint __internal_compress_string_uinteger
__internal_compress_string_usmallint __internal_compress_string_utinyint
__internal_compressed_materialization_cast __internal_decompress_geometry_point
__internal_decompress_integral_bigint __internal_decompress_integral_hugeint
__internal_decompress_integral_integer __internal_decompress_integral_smallint
__internal_decompress_integral_ubigint __internal_decompress_integral_uhugeint
__internal_decompress_integral_uinteger __internal_decompress_integral_usmallint
__internal_decompress_string __internal_json_copy_to_geojson __internal_json_copy_to_json
__internal_tablefilter_bloom_filter __internal_tablefilter_dynamic __internal_tablefilter_optional
__internal_tablefilter_prefix_range __internal_tablefilter_selectivity_optional
```

---

## 3. 2.0-only user-facing names (exact list, 109 names)

All names are absent from the 1.4.0 catalog dump. `[impl]` = already covered by buckdb's surface (15 of 109: six comparison operators `= != < <= > >=`, eight window functions, and macro `if`). Excludes the **153 new collation names** (all in §2.18; they are `collate_*` / `icu_collate_*`) and **13 new internal `__*` names** (in §2.23); together 275 new names = 109 + 153 + 13. Without internal names that is the 262-name 2.0-only count; 15 implemented leaves **260 new missing names** (94 user-facing here + 153 collations + 13 internal).

- != [impl] · < [impl] · <= [impl] · = [impl]
- > [impl] · >= [impl] · add_grammar_extension · ago
- arg_max_nulls_last · arg_min_nulls_last · assert_true · binom
- bitstring_byte_comparable · combine_aggr · create_external_resource · cume_dist
- days_in_month · decimal_average · decimal_division · dense_rank [impl]
- deregister_external_resource · destroy_external_resource · duckdb_available_metrics · duckdb_connection_count
- duckdb_coordinate_systems · duckdb_dialects · duckdb_eviction_queues · duckdb_extension_repositories
- duckdb_external_resource_types · duckdb_external_resources · duckdb_grammar_extensions · duckdb_live_query_metrics
- duckdb_profiling_settings · duckdb_secret_type_parameters · duckdb_triggers · fill
- first_value [impl] · get_type · hive_partition_component · if [impl]
- index_key · invoke · IS DISTINCT FROM · IS NOT DISTINCT FROM
- json_copy_strftime_if_date · json_copy_strftime_if_timestamp · json_deep_merge · json_insert
- json_merge_patch_diff · json_normalize · json_remove · json_replace
- json_set · json_strip_nulls · lag [impl] · last_value [impl]
- lead [impl] · lttb · make_type · map_type_id_to_pg_oid
- nth_value · ntile [impl] · overlay · parquet_full_metadata
- parquet_page_index · parse_formatted_bytes · path_join · percent_rank
- pg_sleep · python_arrow_scan · rank [impl] · rank_dense
- read_duckdb · read_single_csv_file · read_single_json_file · read_single_parquet_file
- register_external_resource · register_external_resource_type · remove_grammar_extension · row_number [impl]
- setval · sleep_ms · st_asbinary · st_asgeojson
- st_astext · st_aswkb · st_aswkt · st_crs
- st_geomfromgeojson · st_geomfromwkb · st_intersects_extent · st_setcrs
- struct_keys · struct_values · switch · to_aggregate_state
- variant_array_length · variant_bytes_to_variant · variant_comparator · variant_contains
- variant_exists · variant_extract_string · variant_group_array · variant_group_object
- variant_keys · variant_normalize · variant_to_parquet_variant · variant_type
- vertex_extract

## 4. Suggested wave breakdown (dependency-aware)

Total missing = 1,019 names. Rough sizing; waves are additive and ordered by shared prerequisites. Wave 0 has no catalog names but unlocks Waves 3/4/5/8/9.

| Wave | Scope | Names | Key prerequisites / notes |
|---|---|---:|---|
| **0** | Parser/type/exec foundations | 0 | Add multi-word/TZ/NS types (`timestamp with time zone`, `time with time zone`, `timestamp_ns`, `timestamptz_ns`), fixed `ARRAY`, `TUPLE`, `TYPE`, `BIT`, `JSON`, `VARIANT`, `PARQUET_VARIANT`, `GEOMETRY`, `BIGNUM`/`UHUGEINT`; extend `LogicalType`, resolver aliases (`int16..`, unsigned aliases, etc.), casts/render/compare; extend tokenizer for `->`, `->>`, `~`, `**`, `<<`, `>>`, `&`, `|`, `^`, `@`, `&&`, `@>`, `<@`, `<=>`, `<->`, `^@`, `!`, and add `IS DISTINCT FROM`; add lambda syntax `x -> expr`; expose aggregate-state API. |
| **1** | String + Regex + Math | 95 | `string` 52 + `regex` 6 + `math` 37. No new types; reuse `functions/scalar.blood` text/`like_match`, `functions/regex.blood` engine/`regexp_matches`/`replace`, existing numeric eval; add grapheme/Unicode/ICU helpers (or defer the 4-5 ICU/Unicode-dependent string items). |
| **2** | Encoding/hash/blob + UUID + System/session | 52 | 21 + 6 + 25. Blob/Varchar/Uuid exist; hashes need crypto (`md5`, `sha1`, `sha256`), `md5_number` needs UHUGEINT; sequences (`currval/nextval/setval`) need sequence catalog/transaction state; `current_setting`/`current_database` etc session info; `sleep_ms`/`write_log` trivial/stub. |
| **3** | Date/time | 56 | Requires Wave 0 `TIMESTAMPTZ`/`TIMETZ`/`TIMESTAMP_NS`/`TIMESTAMPTZ_NS`; reuse `functions/datetime.blood` helpers (`days_to_parts`, `week_of_days`, `strftime`/`strptime`, interval math); add `now`/`transaction_timestamp` TIMESTAMPTZ semantics, `time_bucket`, `timezone`, `make_timestamptz`, `epoch_ns/us`, aliases `datepart/datetrunc/datesub/date_sub`, `era/century/...`. |
| **4** | List/array + Struct/map + Conditional/generic + Bit | 163 | 119 + 19 + 18 + 7. Needs Wave 0 `ARRAY`/`TUPLE`/`TYPE`/`BIT`, lambda parser/binder/exec, aggregate-state API; existing `List`/`Map`/`Struct`/`Union` types + `list_aggr` dispatch; `struct_values` returns TUPLE; `apply/filter/reduce/invoke` need lambdas; `switch`, `error`, enum/type functions; bitstring/bit string functions. |
| **5** | JSON | 41 | Requires JSON logical type/parser/serializer/casts and JSON path engine; 31 old + 10 new; JSON table readers (`json_each`/`json_tree`/`read_json*`) in Wave 7; `->>` operator in Wave 9; JSON extension is statically linked in DuckDB 2.0. |
| **6** | Aggregates + Window | 65 | 60 + 5. Extend `AggKind`/`AggState`: aggregates produce MAP/LIST/STRUCT/TUPLE/BIT/VARIANT (`histogram`, `list_histogram`, `lttb`, `bitstring_agg`, `variant_group_object`), ordered/two-arg/approximate state; `combine_aggr`/`to_aggregate_state` from §2.4; window add `cume_dist`, `percent_rank`, `nth_value`, `rank_dense`, `fill` (order-based interpolation); some pieces depend on Wave 4 (BIT), Wave 8 (VARIANT), Wave 5 (JSON/VARIANT for stats). |
| **7** | Table functions + Metadata/introspection + Pragma | 140 | 54 + 49 + 37. Table functions: extend binder beyond constant-path CSV/Parquet; Parquet metadata (existing footer reader/scaffold), JSON readers depend Wave 5; `read_csv_auto`/`sniff_csv` need sniffer; `read_blob`/`read_text`/`glob`; `unnest`/`query`/`query_table`; metadata virtual tables from engine catalog/settings/function registry; `pragma_*` wrappers/settings surface; 2.0 new metadata rows can be empty schemas until subsystems exist; admin/extension/resource/grammar/logging items can be stubs. |
| **8** | Variant + Spatial | 25 | 14 + 11. Requires Wave 0 `VARIANT`/`PARQUET_VARIANT` and `GEOMETRY` + CRS/WKB/WKT/GeoJSON; all 11 spatial names are 2.0-new; variant 11 are 2.0-new; `variant_group_object` aggregate in Wave 6 overlaps dependency. |
| **9a** | Operators | 23 | Parser/tokenizer/exec: `!` factorial, `~` bitwise NOT, `&, |, ^, <<, >>`, `**`/`^` power, `@` abs, `^@` starts_with, `&&` list/geometry, `->>` JSON, `<->`/`<=>` list metrics, `@>`/`<@` containment, `IS DISTINCT FROM`/`IS NOT DISTINCT FROM`; `~~`/`~~*`/`!~~`/`!~~*`/`~~~` already have LIKE/regex syntax equivalents but not direct symbols; depends on Wave 4 list/BIT and Wave 5 JSON/Wave 8 geometry. |
| **9b** | PostgreSQL compatibility macros | 45 | All macros; mostly trivial/hard-coded/stub or wrappers over catalog metadata; schedule after Wave 7 metadata (`duckdb_types`/`pg_oid` maps, `format_type`). |
| **9c** | Collations | 282 | Generate mechanically from ICU/CLDR; includes 153 new 2.0 names; do not hand-code; requires `COLLATE`/sort-key support (`create_sort_key`, `icu_sort_key` counted in string); can be one generator-driven PR. |
| **9d** | Internal (`__*`) | 32 | Optional; not user-facing; only alongside optimizer compressed-materialization/table-filter/JSON-copy/geometry features; `__between`/`__cast` already covered by syntax. 13 are new in 2.0. |

**Suggested sequencing:** Wave 0 → 1 → 2 → 3 (or 3 before 2 if TZ types are ready) → 4 → 5 → 6 → 7 → 8 → 9a/9b/9c/9d. If the goal is user-facing parity rather than internal completeness, stop after 9c and defer 9d; if prioritizing common SQL, do Wave 1, 2, 3, list/array subset of 4, JSON 5, basic aggregates/window 6, CSV/JSON/Parquet readers and `unnest` from 7 before metadata/admin. Keep collations (9c) as a single generated slice; it is 28% of the raw name count but one mechanism.

## 5. Existing scaffolding / gaps summary

- **Types (`types/types.blood`):** `Boolean, TinyInt, SmallInt, Integer, BigInt, HugeInt, UTinyInt, USmallInt, UInteger, UBigInt, Float, Double, Decimal, Varchar, Date, Time, Timestamp, Interval, Uuid, Blob, Null, List, Map, Struct, Enum, Union`. Missing 2.0-new types: `array` (fixed), `tuple`, `type`, `timestamp with time zone`, `time with time zone`, `timestamptz_ns`, `geometry`, `PARQUET_VARIANT`; plus existing-but-absent `JSON`, `BIT`, `VARIANT`, `BIGNUM`, `UHUGEINT`, `TIMESTAMP_NS`/`TIME_NS` and aliases (`int16..`, unsigned aliases, `nvarchar`, `char/bpchar`, `binary/varbinary`, `timestamptz`, `timetz`). `resolve_type_go` in `planner/bind_expr.blood` only knows a short alias set.
- **Parser:** `parser/parse.blood` tokenizer supports only 2-char operators `<= <> >= != || :: := => //` and a few single chars; no lambda `->`, no bitshift/bitwise/containment/JSON operators, no `IS DISTINCT FROM`; `AST` has `WindowFrame` but no lambda node/list higher-order; type suffix `T[n]` fixed-array parsing is absent. `parser/ast.blood` `BinaryOp` has Add/Sub/Mul/Div/IntDiv/Mod/Eq/NotEq/Less/LessEq/Greater/GreaterEq/And/Or/Concat.
- **Exec/casts:** `exec/exec.blood` `cast_value`/`cast_value_from` + `types/types.blood` cast helpers cover existing types; each new logical type needs value representation, casts, comparison/hash/order, display and JSON/parquet plumbing. `functions/eval.blood` has 106 scalar dispatch arms and `null_special`; `functions/aggregate.blood` has 23 `AggKind`s and one `AggState`; `functions/regex.blood` is reusable; `functions/datetime.blood` is reusable.
- **Table functions:** `planner/bind.blood` has exactly four (`read_csv`, `read_parquet`, `generate_series`, `range`), file readers require a constant literal path and only CSV/Parquet formats; no table macro machinery, no dynamic `query`/`query_table`, no metadata virtual tables.
- **Catalog setting/extensions:** 2.0.1 statically links only `core_functions`, `icu`, `json`, `parquet`; the other 28 extensions are `NOT_INSTALLED` (so functions requiring extensions such as `spatial` extension functions are not in this catalog; the 2.0 geometry `st_*` names are core/catalog entries). New settings and extensions are listed in §1.2.

_End of catalog. Scratch artifact: `/home/garrett/.hermes/cache/scratch/missing-functions-2.0.md`; supporting JSONs `duck20_catalog.json`, `duck14_catalog.json`, `final_cats.json`, `doc_stats.json` in the same scratch directory._
