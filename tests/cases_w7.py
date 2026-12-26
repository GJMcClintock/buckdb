"""Wave W7 golden cases: metadata/introspection table functions + pragma probes.

Oracle: DuckDB 2.0.1. The W7 catalog names are table/metadata/pragma-only (no
scalar names); these cases cover the table-function dispatch hook and the
oracle-matched in-memory catalog metadata/pragma subset implemented in
functions/w7_tables.blood. duckdb_functions()/duckdb_types()/duckdb_keywords()
are the full DuckDB 2.0.1 snapshots (functions/w7_catalog_data.blood); duckdb_views()
includes the 47 internal system views plus user/attached views. OID columns remain
excluded or filtered because buckdb synthesizes OIDs (except static system views).
"""

CASES = [
    {"name": "w7_scalar_version_and_catalog",
     "query": "SELECT version() AS v, current_schema() AS s, current_catalog() AS c, "
              "current_database() AS d, current_schemas(false) AS ss, "
              "current_schemas(true)[1] AS s1, current_schemas(true)[4] AS s2",
     "note": "W2 scalar session metadata values; W7 probes these and adds no duplicate scalar"},
    {"name": "w7_scalar_typeof_introspection",
     "query": "SELECT typeof(1) AS a, pg_typeof(1) AS b, pg_typeof(1.5::DOUBLE) AS c, "
              "pg_typeof('x') AS d, pg_typeof(NULL) AS e, pg_typeof(true) AS f, "
              "pg_typeof(1.5::DECIMAL(10,2)) AS g",
     "note": "core typeof and W9 pg_typeof lowercased type names"},
    {"name": "w7_scalar_roles_and_setting",
     "query": "SELECT current_user() AS u, session_user() AS s, "
              "current_setting('timezone') AS tz",
     "note": "W2 role/session shims and timezone setting"},
    {"name": "w7_scalar_metadata_helpers",
     "query": "SELECT pg_size_pretty(1024) AS a, format_type(23, NULL) AS b, "
              "format_pg_type('DOUBLE','x') AS c, map_to_pg_oid('int') AS d, "
              "map_type_id_to_pg_oid(13) AS e, in_search_path('memory','main') AS f, "
              "get_block_size('memory') AS g, pg_my_temp_schema() AS h, "
              "pg_is_other_temp_schema(1) AS i, typeof(version()) AS tv, "
              "typeof(current_schemas(true)) AS tss",
     "note": "W9/W2 metadata helpers and result types"},
    {"name": "w7_scalar_table_func_misuse_error",
     "query": "SELECT pragma_version()",
     "expect_error": "pragma_version",
     "note": "DuckDB binds pragma_version as a table function; scalar position errors in both"},
    {"name": "w7_scalar_duckdb_table_misuse_error",
     "query": "SELECT duckdb_functions()",
     "expect_error": "duckdb_functions",
     "note": "duckdb_* introspection is table-only in 2.0.1; scalar position errors in both"},

    # --- table-function dispatch + catalog metadata ---
    {"name": "w7_pragma_version_table_fn",
     "query": "SELECT * FROM pragma_version()",
     "note": "table function dispatch: static version row"},
    {"name": "w7_pragma_platform_table_fn",
     "query": "SELECT * FROM pragma_platform()",
     "note": "table function dispatch: static platform row"},
    {"name": "w7_pragma_user_agent_table_fn",
     "query": "SELECT * FROM pragma_user_agent()",
     "note": "table function dispatch: static user agent row"},
    {"name": "w7_pragma_database_size_table_fn",
     "query": "SELECT database_name, database_size, block_size, total_blocks, used_blocks, "
              "free_blocks, wal_size, memory_usage FROM pragma_database_size()",
     "note": "deterministic columns of pragma_database_size (memory_limit is host-dependent)"},
    {"name": "w7_duckdb_databases",
     "query": "SELECT database_name, database_oid, internal, type, readonly, encrypted "
              "FROM duckdb_databases() ORDER BY database_oid, database_name",
     "note": "seeded memory/system/temp catalog databases with probed OIDs"},
    {"name": "w7_duckdb_schemas",
     "query": "SELECT database_name, schema_name, internal, sql, parent_schema "
              "FROM duckdb_schemas() ORDER BY database_name, schema_name",
     "note": "seeded catalog schemas; OIDs are synthesized"},
    {"name": "w7_duckdb_tables",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)"],
     "query": "SELECT database_name, schema_name, table_name, comment, internal, temporary, "
              "has_primary_key, estimated_size, column_count, index_count, "
              "check_constraint_count, sql FROM duckdb_tables() ORDER BY table_name",
     "note": "runtime table rendered into duckdb_tables metadata"},
    {"name": "w7_duckdb_columns",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)"],
     "query": "SELECT database_name, schema_name, table_name, column_name, column_index, "
              "comment, internal, column_default, is_nullable, data_type, data_type_id, "
              "character_maximum_length, numeric_precision, numeric_precision_radix, "
              "numeric_scale, is_generated, generation_expression "
              "FROM duckdb_columns() WHERE table_name = 't' ORDER BY column_index",
     "note": "runtime table columns with probed type ids/precision"},
    {"name": "w7_duckdb_views",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)", "CREATE VIEW v AS SELECT a, b FROM t"],
     "query": "SELECT database_name, schema_name, view_name, comment, internal, temporary, "
              "is_bound FROM duckdb_views() WHERE NOT internal ORDER BY view_name",
     "note": "user view metadata; sql/column_count excluded (engine-rendered SQL)"},
    {"name": "w7_duckdb_empty_catalog_tables",
     "query": "SELECT (SELECT count(*) FROM duckdb_sequences()) AS seqs, "
              "(SELECT count(*) FROM duckdb_constraints()) AS cons, "
              "(SELECT count(*) FROM duckdb_indexes()) AS idxs",
     "note": "sequences/constraints/indexes are empty in the supported catalog model"},
    {"name": "w7_duckdb_types_subset",
     "query": "SELECT database_name, type_oid, type_name, type_size, logical_type, "
              "type_category, internal, extension_name, varargs "
              "FROM duckdb_types() WHERE database_name = 'memory' "
              "AND type_name IN ('int', 'integer', 'bigint', 'bool', 'varchar', 'double', 'date') "
              "ORDER BY type_name",
     "note": "curated probed builtin type rows"},
    {"name": "w7_duckdb_settings_subset",
     "query": "SELECT name, value, description, input_type, scope FROM duckdb_settings() "
              "WHERE name IN ('TimeZone', 'access_mode', 'default_order', "
              "'default_null_order', 'enable_profiling') ORDER BY name",
     "note": "honored deterministic settings subset"},
    {"name": "w7_duckdb_keywords_subset",
     "query": "SELECT keyword_name, keyword_category FROM duckdb_keywords() "
              "WHERE keyword_name IN ('select', 'from', 'where', 'table', 'join', 'null', "
              "'int', 'varchar', 'by', 'and') ORDER BY keyword_name",
     "note": "curated static keyword subset"},
    {"name": "w7_duckdb_functions_subset",
     "query": "SELECT function_name, function_type, return_type, description "
              "FROM duckdb_functions() WHERE function_name IN ('version', 'lower') "
              "ORDER BY function_name, return_type",
     "note": "probed static rows for registered core functions"},
    {"name": "w7_pragma_table_info_fn",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)"],
     "query": "SELECT * FROM pragma_table_info('t') ORDER BY cid",
     "note": "pragma_table_info from runtime table schema"},
    {"name": "w7_pragma_show_fn",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)"],
     "query": "SELECT * FROM pragma_show('t') ORDER BY column_name",
     "note": "pragma_show from runtime table schema"},
    {"name": "w7_pragma_table_info_missing_error",
     "query": "SELECT * FROM pragma_table_info('missing_table')",
     "expect_error": "does not exist",
     "note": "pragma_table_info missing table is a Catalog error in both"},
    {"name": "w7_show_tables",
     "setup": ["CREATE TABLE t(a INT)", "CREATE VIEW v AS SELECT a FROM t"],
     "query": "SHOW TABLES",
     "note": "SHOW TABLES statement dispatch -> name column"},
    {"name": "w7_show_databases",
     "query": "SHOW DATABASES",
     "note": "SHOW DATABASES statement dispatch -> non-internal databases"},
    {"name": "w7_show_schemas",
     "query": "SHOW SCHEMAS",
     "note": "SHOW SCHEMAS statement dispatch"},
    {"name": "w7_pragma_version_stmt",
     "query": "PRAGMA version",
     "note": "PRAGMA version statement alias"},
    {"name": "w7_pragma_table_info_stmt",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)"],
     "query": "PRAGMA table_info('t')",
     "note": "PRAGMA table_info statement alias"},
    {"name": "w7_pragma_show_tables_stmt",
     "setup": ["CREATE TABLE t(a INT)"],
     "query": "PRAGMA show_tables",
     "note": "PRAGMA show_tables statement alias"},
    {"name": "w7_table_fn_alias_and_columns",
     "query": "SELECT p.library_version AS v FROM pragma_version() AS p",
     "note": "table function alias scoping"},
    {"name": "w7_named_args_settings",
     "query": "SELECT name FROM duckdb_settings(debug => false) WHERE name = 'TimeZone'",
     "note": "named-argument dispatch onto w7_table_params slots"},
    {"name": "w7_table_fn_column_aliases",
     "query": "SELECT * FROM pragma_version() AS p(a, b, c)",
     "note": "table function column alias list"},
    {"name": "w7_table_fn_ordinality",
     "query": "SELECT * FROM pragma_version() WITH ORDINALITY",
     "note": "table function WITH ORDINALITY"},

    # --- W7 review fixes: PRAGMA functions, typed_value, arg validation ---
    {"name": "w7_pragma_functions_arg_error",
     "query": "PRAGMA functions('x')",
     "expect_error": "No function matches",
     "note": "PRAGMA functions is a zero-arg pragma command (6-col schema is unit-tested; "
             "oracle returns 2958 rows vs buckdb's implemented-function subset)"},
    {"name": "w7_duckdb_settings_typed_value_strings",
     "query": "SELECT name, typed_value FROM duckdb_settings() WHERE name IN "
              "('TimeZone', 'access_mode', 'default_null_order', "
              "'default_order', 'enable_external_access', 'enable_profiling') ORDER BY name",
     "note": "VARIANT typed_value: strings render as JSON strings (Etc/UTC, automatic, ...); "
             "default_collation's empty-string typed_value is unit-tested (CSV maps '' to NULL)"},
    {"name": "w7_duckdb_settings_debug_true_count",
     "query": "SELECT count(*) AS n FROM duckdb_settings(debug => true)",
     "note": "debug => true returns the 41 debug_* settings rows"},
    {"name": "w7_duckdb_settings_debug_true_rows",
     "query": "SELECT name, value, input_type, typed_value, scope FROM duckdb_settings(debug => true) "
              "WHERE name IN ('debug_checkpoint_abort', 'debug_checkpoint_sleep_ms', "
              "'debug_verify_stats', 'enable_caching_operators', 'force_variant_shredding') "
              "ORDER BY name",
     "note": "debug settings rows with bool/int/string typed_value and aliased names"},
    {"name": "w7_duckdb_settings_debug_false_subset",
     "query": "SELECT name FROM duckdb_settings(debug => false) WHERE name = 'TimeZone'",
     "note": "debug => false returns the default (non-debug) subset"},
    {"name": "w7_pragma_version_extra_arg_error",
     "query": "SELECT * FROM pragma_version('x')",
     "expect_error": "No function matches",
     "note": "zero-arg table function rejects positional args like oracle"},
    {"name": "w7_pragma_version_two_args_error",
     "query": "SELECT * FROM pragma_version(1,2)",
     "expect_error": "No function matches",
     "note": "zero-arg table function arity error"},
    {"name": "w7_duckdb_tables_arg_error",
     "query": "SELECT * FROM duckdb_tables(1)",
     "expect_error": "No function matches",
     "note": "duckdb_tables takes no arguments"},
    {"name": "w7_pragma_table_info_extra_arg_error",
     "setup": ["CREATE TABLE t(a INTEGER, b VARCHAR)"],
     "query": "SELECT * FROM pragma_table_info('t','x')",
     "expect_error": "No function matches",
     "note": "pragma_table_info max arity 1 via VARCHAR positional"},
    {"name": "w7_pragma_table_info_int_arg_error",
     "query": "SELECT * FROM pragma_table_info(123)",
     "expect_error": "No function matches",
     "note": "pragma_table_info parameter type is VARCHAR; INTEGER does not bind"},
    {"name": "w7_pragma_table_info_no_arg_error",
     "query": "SELECT * FROM pragma_table_info()",
     "expect_error": "No function matches",
     "note": "pragma_table_info requires 1 positional argument"},
    {"name": "w7_duckdb_settings_positional_error",
     "query": "SELECT * FROM duckdb_settings(1,2,3,4)",
     "expect_error": "No function matches",
     "note": "duckdb_settings only accepts named options (**\"options\" ANY)"},
    {"name": "w7_duckdb_settings_named_cast_error",
     "query": "SELECT * FROM duckdb_settings(debug => 'x')",
     "expect_error": "Could not cast value 'x'",
     "note": "named BOOLEAN option casts like DuckDB named parameter binding"},
    {"name": "w7_duckdb_settings_duplicate_named_error",
     "query": "SELECT * FROM duckdb_settings(debug => true, debug => false)",
     "expect_error": "Duplicate named argument",
     "note": "duplicate named arguments are a Binder Error"},
    {"name": "w7_duckdb_settings_mixed_args_error",
     "query": "SELECT * FROM duckdb_settings(true, debug => false)",
     "expect_error": "No function matches",
     "note": "positional + named mix renders DuckDB's named-arg signature"},
    {"name": "w7_duckdb_settings_unknown_named_error",
     "query": "SELECT * FROM duckdb_settings(foo => true)",
     "expect_error": "Invalid named parameter",
     "note": "unknown named option is a Binder Error"},
    {"name": "w7_duckdb_settings_include_all_combine_error",
     "query": "SELECT * FROM duckdb_settings(include_all => true, debug => false)",
     "expect_error": "Cannot combine include_all",
     "note": "include_all cannot combine with debug/deprecated filters"},
    {"name": "w7_pragma_table_info_named_arg_error",
     "query": "SELECT * FROM pragma_table_info(table_name => 't')",
     "expect_error": "Invalid named parameter",
     "note": "pragma_table_info does not accept named parameters"},
    {"name": "w7_pragma_show_named_arg_error",
     "query": "SELECT * FROM pragma_show(table_name => 't')",
     "expect_error": "Invalid named parameter",
     "note": "pragma_show does not accept named parameters"},
    {"name": "w7_pragma_show_unquoted_parser_error",
     "query": "PRAGMA show('t')",
     "expect_error": "syntax error at or near",
     "note": "PRAGMA show is a parser error in DuckDB 2.0.1 ('show' keyword)"},
    {"name": "w7_pragma_pragma_show_catalog_error",
     "query": "PRAGMA pragma_show('t')",
     "expect_error": "Pragma Function with name",
     "note": "pragma_show is a table function, not a pragma command"},
    {"name": "w7_pragma_pragma_version_catalog_error",
     "query": "PRAGMA pragma_version",
     "expect_error": "Pragma Function with name",
     "note": "pragma_version is a table function, not a pragma command"},
    {"name": "w7_pragma_version_stmt_arg_error",
     "query": "PRAGMA version('x')",
     "expect_error": "No function matches",
     "note": "PRAGMA version takes no args; candidate renders PRAGMA \"version\""},
    {"name": "w7_pragma_table_info_stmt_two_args_error",
     "query": "PRAGMA table_info('t','x')",
     "expect_error": "No function matches",
     "note": "PRAGMA table_info arity error candidate renders PRAGMA table_info(table_name VARCHAR, /)"},
    {"name": "w7_duckdb_columns_user_only",
     "setup": ["CREATE TABLE t(a INTEGER, b VARCHAR)"],
     "query": "SELECT count(*) AS n FROM duckdb_columns() WHERE NOT internal",
     "note": "duckdb_columns materializes user columns only; DuckDB's 536 internal "
             "information_schema/pg_catalog columns are omitted (docs/w7-scope.md)"},

    # --- W7 metadata/pragma follow-up: collations, extensions, memory, optimizers,
    # --- triggers, variables, secrets, full settings, profiling/checkpoint rows
    {"name": "w7_pragma_collations_count",
     "query": "SELECT count(*) AS n FROM pragma_collations()",
     "note": "pragma_collations() has 144 collname rows"},
    {"name": "w7_pragma_collations_rows",
     "query": "SELECT collname FROM pragma_collations() "
              "WHERE collname IN ('aa','icu_noaccent','nfc','nocase','zh_tw','zu') "
              "ORDER BY collname",
     "note": "curated oracle collation names"},
    {"name": "w7_duckdb_extensions_count",
     "query": "SELECT count(*) AS n FROM duckdb_extensions()",
     "note": "32 static extension names"},
    {"name": "w7_duckdb_extensions_builtins",
     "query": "SELECT extension_name, loaded, installed, install_path, description, "
              "extension_version, install_mode FROM duckdb_extensions() "
              "WHERE extension_name IN ('core_functions','icu','json','parquet') "
              "ORDER BY extension_name",
     "note": "statically linked builtin extensions"},
    {"name": "w7_duckdb_extensions_aliases",
     "query": "SELECT extension_name, description, array_to_string(aliases, ',') AS aliases "
              "FROM duckdb_extensions() "
              "WHERE extension_name IN ('httpfs','motherduck','sqlite_scanner','unity_catalog') "
              "ORDER BY extension_name",
     "note": "stable descriptions and aliases; installed/path are host-dependent"},
    {"name": "w7_duckdb_memory_rows",
     "query": "SELECT tag, memory_usage_bytes, temporary_storage_bytes "
              "FROM duckdb_memory() ORDER BY tag",
     "note": "16 memory tag rows with zero counters on a fresh connection"},
    {"name": "w7_duckdb_optimizers_count",
     "query": "SELECT count(*) AS n FROM duckdb_optimizers()",
     "note": "47 optimizer pass rows"},
    {"name": "w7_duckdb_optimizers_rows",
     "query": "SELECT name FROM duckdb_optimizers() "
              "WHERE name IN ('expression_rewriter','filter_pushdown','join_order','self_join_aggregate') "
              "ORDER BY name",
     "note": "curated optimizer names"},
    {"name": "w7_duckdb_triggers_empty",
     "query": "SELECT count(*) AS n FROM duckdb_triggers()",
     "note": "triggers subsystem not modelled; schema unit-tested"},
    {"name": "w7_duckdb_variables_empty",
     "query": "SELECT count(*) AS n FROM duckdb_variables()",
     "note": "no session variables in runtime catalog"},
    {"name": "w7_duckdb_secrets_redact_error",
     "query": "SELECT * FROM duckdb_secrets(redact => false)",
     "expect_error": "Displaying unredacted secrets is disabled",
     "note": "redact => false is an Invalid Input Error in both"},
    {"name": "w7_duckdb_secrets_filtered_empty",
     "query": "SELECT count(*) AS n FROM duckdb_secrets() WHERE type = 'buckdb_no_such_type'",
     "note": "host persisted secrets omitted; filtered count is zero in both"},
    {"name": "w7_duckdb_secret_types_rows",
     "query": "SELECT type, default_provider FROM duckdb_secret_types() "
              "WHERE type = 'http'",
     "note": "builtin http secret type (extension '' is omitted: CSV maps '' to NULL)"},
    {"name": "w7_duckdb_secret_type_parameters_count",
     "query": "SELECT count(*) AS n FROM duckdb_secret_type_parameters() WHERE type = 'http'",
     "note": "http secret type parameters"},
    {"name": "w7_duckdb_secret_type_parameters_rows",
     "query": "SELECT type, provider, name, parameter_type, description "
              "FROM duckdb_secret_type_parameters() WHERE type = 'http' "
              "AND provider IN ('env','config') "
              "AND name IN ('bearer_token','verify_ssl','http_proxy') "
              "ORDER BY provider, name",
     "note": "curated secret type parameters"},
    {"name": "w7_duckdb_functions_fuller_rows",
     "query": "SELECT function_name, function_type, return_type, description, "
              "array_to_string(parameters, ',') AS params, "
              "array_to_string(parameter_types, ',') AS ptypes, varargs, "
              "has_side_effects, extension_name, function_oid, "
              "array_to_string(examples, ' | ') AS examples, stability "
              "FROM duckdb_functions() "
              "WHERE function_name IN ('count','length','lower','string_agg','trim','version') "
              "AND array_to_string(parameters, ',') <> '' "
              "ORDER BY function_name, function_type, return_type",
     "note": "fuller static core-function rows with non-empty parameters (empty "
             "array_to_string renders NULL in CSV; counted in unit tests)"},
    {"name": "w7_duckdb_functions_starts_with_alias",
     "query": "SELECT function_name, alias_of FROM duckdb_functions() "
              "WHERE function_name = 'starts_with'",
     "note": "starts_with is registered as the infix ^@ operator alias in DuckDB 2.0.1"},
    {"name": "w7_duckdb_functions_alias_count",
     "query": "SELECT count(*) AS n FROM duckdb_functions() "
              "WHERE function_name IN ('bool_and','concat','count','count_if',"
              "'current_setting','histogram','length','list','list_value','lower',"
              "'max','md5','min','regexp_matches','repeat','reverse','sha256',"
              "'starts_with','string_agg','trim','typeof','upper','version') "
              "AND alias_of IS NOT NULL",
     "note": "across the 40 implemented rows only starts_with has a non-NULL alias_of"},
    {"name": "w7_duckdb_settings_default_count",
     "query": "SELECT count(*) AS n FROM duckdb_settings()",
     "note": "full 167 default settings rows"},
    {"name": "w7_duckdb_settings_default_names",
     "query": "SELECT name FROM duckdb_settings() ORDER BY name",
     "note": "full default setting name set"},
    {"name": "w7_duckdb_settings_deprecated_count",
     "query": "SELECT count(*) AS n FROM duckdb_settings(deprecated => true)",
     "note": "16 deprecated settings rows"},
    {"name": "w7_duckdb_settings_deprecated_names",
     "query": "SELECT name FROM duckdb_settings(deprecated => true) ORDER BY name",
     "note": "full deprecated setting name set"},
    {"name": "w7_duckdb_settings_deprecated_rows",
     "query": "SELECT name, value, input_type, scope, typed_value "
              "FROM duckdb_settings(deprecated => true) "
              "WHERE name IN ('delim_join_as_cte','enable_object_cache',"
              "'error_on_division_by_zero','profiling_mode') ORDER BY name",
     "note": "deprecated setting values and typed_value"},
    {"name": "w7_duckdb_settings_include_all_count",
     "query": "SELECT count(*) AS n FROM duckdb_settings(include_all => true)",
     "note": "full 224 include_all settings rows"},
    {"name": "w7_duckdb_settings_include_all_names",
     "query": "SELECT name FROM duckdb_settings(include_all => true) ORDER BY name",
     "note": "full include_all setting name set"},
    {"name": "w7_duckdb_settings_include_all_rows",
     "query": "SELECT name, value, input_type, scope, typed_value "
              "FROM duckdb_settings(include_all => true) "
              "WHERE name IN ('TimeZone','debug_checkpoint_abort',"
              "'error_on_division_by_zero','default_null_order') ORDER BY name",
     "note": "include_all mixes default, debug and deprecated rows (default_collation's "
             "empty-string typed_value is unit-tested; CSV maps '' to NULL)"},
    {"name": "w7_duckdb_settings_debug_deprecated_empty",
     "query": "SELECT count(*) AS n FROM duckdb_settings(debug => true, deprecated => true)",
     "note": "debug and deprecated categories are disjoint"},
    {"name": "w7_force_checkpoint_table_fn_error",
     "query": "SELECT * FROM force_checkpoint()",
     "expect_error": "Cannot FORCE CHECKPOINT",
     "note": "force_checkpoint() table overload errors inside an active transaction"},
    {"name": "w7_force_checkpoint_named_db_error",
     "query": "SELECT * FROM force_checkpoint('memory')",
     "expect_error": "Cannot FORCE CHECKPOINT",
     "note": "explicit memory database still errors in Python transaction context"},
    {"name": "w7_force_checkpoint_missing_db_error",
     "query": "SELECT * FROM force_checkpoint('nosuch')",
     "expect_error": "Database \"nosuch\" not found",
     "note": "unknown database is a Binder Error"},
    {"name": "w7_enable_profiling_table_fn",
     "query": "SELECT * FROM enable_profiling()",
     "note": "enable_profiling() table overload returns Success schema with no rows"},
    {"name": "w7_enable_profiling_arg_table_fn",
     "query": "SELECT * FROM enable_profiling('json')",
     "note": "enable_profiling(metrics VARCHAR) no-op table overload"},
    {"name": "w7_disable_profiling_table_fn",
     "query": "SELECT * FROM disable_profiling()",
     "note": "disable_profiling() table overload returns Success schema with no rows"},
    {"name": "w7_disable_profiling_arg_error",
     "query": "SELECT * FROM disable_profiling('x')",
     "expect_error": "No function matches",
     "note": "disable_profiling accepts no arguments"},
    {"name": "w7_enable_profiling_int_error",
     "query": "SELECT * FROM enable_profiling(1)",
     "expect_error": "No function matches",
     "note": "enable_profiling metrics must be VARCHAR/VARCHAR[]"},

    # --- W7 metadata/pragma follow-up: plain SQL PRAGMA statement dispatch ---
    {"name": "w7_pragma_collations_stmt",
     "query": "PRAGMA collations",
     "note": "PRAGMA collations statement -> 144 collname rows"},
    {"name": "w7_pragma_collations_stmt_arg_error",
     "query": "PRAGMA collations('x')",
     "expect_error": "No function matches",
     "note": "PRAGMA collations takes no args; candidate PRAGMA \"collations\""},
    {"name": "w7_pragma_database_list_stmt",
     "query": "PRAGMA database_list",
     "note": "PRAGMA database_list -> non-internal databases (memory 20746, NULL file)"},
    {"name": "w7_pragma_database_list_stmt_arg_error",
     "query": "PRAGMA database_list('x')",
     "expect_error": "No function matches",
     "note": "PRAGMA database_list takes no args"},
    {"name": "w7_pragma_show_tables_expanded_stmt",
     "query": "PRAGMA show_tables_expanded",
     "note": "PRAGMA show_tables_expanded on empty catalog (0 rows); table rows with VARCHAR[] "
             "column lists are unit-tested because the CSV harness does not compare Python list reprs"},
    {"name": "w7_pragma_show_tables_expanded_stmt_arg_error",
     "query": "PRAGMA show_tables_expanded(1)",
     "expect_error": "No function matches",
     "note": "PRAGMA show_tables_expanded takes no args"},
    {"name": "w7_pragma_verify_parallelism_stmt",
     "query": "PRAGMA verify_parallelism",
     "note": "PRAGMA verify_parallelism -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_force_checkpoint_stmt",
     "query": "PRAGMA force_checkpoint",
     "note": "PRAGMA force_checkpoint -> Success BOOLEAN zero-row no-op (table overload still errors)"},
    {"name": "w7_pragma_enable_checkpoint_on_shutdown_stmt",
     "query": "PRAGMA enable_checkpoint_on_shutdown",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_checkpoint_on_shutdown_stmt",
     "query": "PRAGMA disable_checkpoint_on_shutdown",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_object_cache_stmt",
     "query": "PRAGMA enable_object_cache",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_object_cache_stmt",
     "query": "PRAGMA disable_object_cache",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_optimizer_stmt",
     "query": "PRAGMA enable_optimizer",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_optimizer_stmt",
     "query": "PRAGMA disable_optimizer",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_print_progress_bar_stmt",
     "query": "PRAGMA enable_print_progress_bar",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_print_progress_bar_stmt",
     "query": "PRAGMA disable_print_progress_bar",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_profile_stmt",
     "query": "PRAGMA enable_profile",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_profile_stmt",
     "query": "PRAGMA disable_profile",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_profiling_stmt",
     "query": "PRAGMA enable_profiling",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_profiling_stmt",
     "query": "PRAGMA disable_profiling",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_progress_bar_stmt",
     "query": "PRAGMA enable_progress_bar",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_progress_bar_stmt",
     "query": "PRAGMA disable_progress_bar",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_enable_verification_stmt",
     "query": "PRAGMA enable_verification",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_verification_stmt",
     "query": "PRAGMA disable_verification",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_disable_verify_parallelism_stmt",
     "query": "PRAGMA disable_verify_parallelism",
     "note": "toggle pragma -> Success BOOLEAN, zero rows"},
    {"name": "w7_pragma_verify_parallelism_stmt_arg_error",
     "query": "PRAGMA verify_parallelism(1)",
     "expect_error": "No function matches",
     "note": "PRAGMA verify_parallelism takes no args"},
    {"name": "w7_pragma_force_checkpoint_stmt_arg_error",
     "query": "PRAGMA force_checkpoint(1)",
     "expect_error": "No function matches",
     "note": "PRAGMA force_checkpoint statement takes no args"},
    {"name": "w7_which_secret_empty",
     "query": "SELECT * FROM which_secret('https://example.com','http')",
     "note": "which_secret returns empty when no matching secret"},
    {"name": "w7_which_secret_temp_secret",
     "setup": ["CREATE SECRET s (TYPE http, BEARER_TOKEN 'x')"],
     "query": "SELECT * FROM which_secret('https://example.com','http')",
     "note": "which_secret resolves a temporary http secret"},
    {"name": "w7_secret_meta_temporary",
     "setup": ["CREATE SECRET s (TYPE http, BEARER_TOKEN 'x')"],
     "query": "SELECT name, type, provider, persistent, storage, scope, secret_string LIKE '%bearer_token=redacted%' AS redacted FROM duckdb_secrets() WHERE name='s'",
     "note": "duckdb_secrets metadata and redaction for temporary secret"},
    # --- full catalog introspection snapshots (DuckDB 2.0.1) ---
    {"name": "w7_intro_functions_null_param_list",
     "query": "SELECT count(*) AS n FROM duckdb_functions() WHERE parameter_types = [NULL::VARCHAR]",
     "note": "singleton [NULL] parameter_types lists decode as one NULL item (67 rows)"},
    {"name": "w7_intro_functions_catalog_counts",
     "query": "SELECT count(*) AS rows, count(DISTINCT function_name) AS names FROM duckdb_functions()",
     "note": "full 3327-row / 1166-name function/macro/pragma catalog snapshot"},
    {"name": "w7_intro_functions_type_split",
     "query": "SELECT function_type, count(*) AS n FROM duckdb_functions() GROUP BY function_type ORDER BY function_type",
     "note": "scalar/aggregate/table/macro/pragma/window/table_macro split"},
    {"name": "w7_intro_functions_alias_casing",
     "query": "SELECT function_name, alias_of, function_type, return_type, "
              "array_to_string(parameters, ',') AS params, extension_name "
              "FROM duckdb_functions() WHERE function_name IN ('formatReadableSize','format_bytes','repeat_row','parquet_metadata','parquet_schema','pg_get_viewdef') "
              "ORDER BY function_name, function_type",
     "note": "camelCase alias names and macro/table entries preserved"},
    {"name": "w7_intro_types_catalog_counts",
     "query": "SELECT count(*) AS rows, count(DISTINCT type_name) AS names, "
              "count(DISTINCT logical_type) AS logicals FROM duckdb_types()",
     "note": "full 317-row / 85-type-name / 41-logical-type type snapshot"},
    {"name": "w7_intro_types_sampled_rows",
     "query": "SELECT database_name, type_name, type_size, logical_type, type_category, "
              "extension_name, varargs FROM duckdb_types() WHERE type_name IN "
              "('int','integer','bigint','double','list','map','struct','json','timestamp with time zone') "
              "ORDER BY database_name, type_name, type_size, logical_type",
     "note": "sampled builtin type rows across memory/system databases"},
    {"name": "w7_intro_keywords_catalog_counts",
     "query": "SELECT count(*) AS rows, count(DISTINCT keyword_name) AS names FROM duckdb_keywords()",
     "note": "full 508-row / 502-distinct-name keyword table (6 dual-category)"},
    {"name": "w7_intro_keywords_sampled_rows",
     "query": "SELECT keyword_name, keyword_category FROM duckdb_keywords() WHERE keyword_name IN "
              "('select','from','and','int','varchar','by','join','null','struct','columns','try_cast','generated','tuple','map') "
              "ORDER BY keyword_name, keyword_category",
     "note": "reserved/column_name/type_function/unreserved and dual-category keywords"},
    {"name": "w7_intro_system_views_rows",
     "query": "SELECT database_name, schema_name, view_name, internal, temporary, column_count, is_bound "
              "FROM duckdb_views() WHERE internal ORDER BY schema_name, view_name",
     "note": "47 internal information_schema/main/pg_catalog views on a fresh database"},
    {"name": "w7_intro_user_view_columns",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)", "CREATE VIEW v AS SELECT a, b FROM t"],
     "query": "SELECT database_name, schema_name, view_name, internal, temporary, column_count, is_bound "
              "FROM duckdb_views() WHERE NOT internal ORDER BY view_name",
     "note": "user view column_count/is_bound from the bound query"},
    {"name": "w7_intro_pg_get_viewdef",
     "setup": ["CREATE TABLE t(a INT, b VARCHAR)", "CREATE VIEW v AS SELECT a, b FROM t"],
     "query": "SELECT view_name, sql, pg_get_viewdef(view_oid) AS def FROM duckdb_views() "
              "WHERE NOT internal ORDER BY view_name",
     "note": "pg_get_viewdef returns the literal oracle CREATE VIEW text"},
    {"name": "w7_intro_pg_get_viewdef_null",
     "query": "SELECT pg_get_viewdef(NULL) IS NULL AS n1, pg_get_viewdef(1) IS NULL AS n2",
     "note": "pg_get_viewdef returns NULL for NULL or unknown oid"},
    {"name": "w7_intro_pg_get_constraintdef",
     "setup": ["CREATE TABLE t(a INTEGER PRIMARY KEY, b VARCHAR NOT NULL CHECK (a > 0))"],
     "query": "SELECT constraint_type, pg_get_constraintdef((table_oid*1000000)+constraint_index) AS def "
              "FROM duckdb_constraints() ORDER BY constraint_type, def",
     "note": "pg_get_constraintdef composites (table_oid*1e6)+constraint_index"},
    {"name": "w7_intro_temporary_files_empty",
     "query": "SELECT count(*) AS n FROM duckdb_temporary_files()",
     "note": "fresh session has no spill temp files (oracle 0 rows)"},
    {"name": "w7_intro_repeat_row_values",
     "query": "SELECT column0, column1, column2, column3 FROM repeat_row(1, 'x', true, NULL, num_rows := 3)",
     "note": "repeat_row variadic constants repeated num_rows times"},
    {"name": "w7_intro_repeat_row_decimal_bigint",
     "query": "SELECT typeof(column0) AS t0, column0, typeof(column1) AS t1, column1, "
              "typeof(column2) AS t2, column2, typeof(column3) AS t3, column3 "
              "FROM repeat_row(1.5, 3000000000, -1.5, 1.50, num_rows := 1)",
     "note": "repeat_row literal typing mirrors normal literals: DECIMAL and BIGINT"},
    {"name": "w7_intro_repeat_row_zero",
     "query": "SELECT count(*) AS n FROM repeat_row('a', num_rows := 0)",
     "note": "num_rows 0 yields zero rows"},
    {"name": "w7_intro_repeat_row_missing_named_error",
     "query": "SELECT * FROM repeat_row('a')",
     "expect_error": "No function matches",
     "note": "num_rows named argument is required"},
    {"name": "w7_intro_repeat_row_no_columns_error",
     "query": "SELECT * FROM repeat_row(num_rows := 3)",
     "expect_error": "requires at least one column",
     "note": "repeat_row requires at least one value column"},
    {"name": "w7_intro_repeat_row_negative_error",
     "query": "SELECT * FROM repeat_row('a', num_rows := -1)",
     "expect_error": "num_rows cannot be less than zero",
     "note": "negative num_rows is a binder error"},
    {"name": "w7_intro_parquet_metadata_sampled",
     "query": "SELECT file_name, row_group_id, row_group_num_rows, row_group_num_columns, "
              "row_group_bytes, column_id, file_offset, num_values, path_in_schema, type, "
              "stats_min, stats_max, stats_null_count, stats_distinct_count, stats_min_value, "
              "stats_max_value, compression, encodings, index_page_offset, dictionary_page_offset, "
              "data_page_offset, total_compressed_size, total_uncompressed_size, min_is_exact, "
              "max_is_exact, row_group_compressed_bytes "
              "FROM parquet_metadata('tests/fixtures/v20/p6_codec_snappy.parquet') "
              "ORDER BY row_group_id, column_id",
     "note": "parquet_metadata sampled columns from the flat footer parser"},
    {"name": "w7_intro_parquet_metadata_encoding_stats",
     "query": "SELECT row_group_id, column_id, path_in_schema, CAST(encoding_stats AS VARCHAR) AS encoding_stats, stats_nan_count "
              "FROM parquet_metadata('tests/fixtures/v20/p6_codec_snappy.parquet') "
              "ORDER BY row_group_id, column_id",
     "note": "footer encoding_stats and DOUBLE stats_nan_count from Statistics field 9"},
    {"name": "w7_intro_parquet_metadata_encoding_dict",
     "query": "SELECT row_group_id, column_id, path_in_schema, CAST(encoding_stats AS VARCHAR) AS encoding_stats, stats_nan_count "
              "FROM parquet_metadata('tests/fixtures/dict.parquet') "
              "ORDER BY row_group_id, column_id",
     "note": "DICTIONARY_PAGE PLAIN + DATA_PAGE RLE_DICTIONARY encoding_stats"},
    {"name": "w7_intro_attached_view_sql",
     "setup": ["ATTACH 'tests/fixtures/v20/duckdb2_v2.duckdb' AS fx (READ_ONLY)"],
     "query": "SELECT schema_name, view_name, sql FROM duckdb_views() WHERE NOT internal "
              "ORDER BY schema_name, view_name",
     "note": "attached view SQL unquotes simple identifiers, quotes keywords/parenthesizes"},
    {"name": "w7_intro_attached_views_sql",
     "setup": ["ATTACH 'tests/fixtures/v20/w7_attach_views.duckdb' AS av (READ_ONLY)"],
     "query": "SELECT database_name, schema_name, view_name, sql, pg_get_viewdef(view_oid) AS def "
              "FROM duckdb_views() WHERE NOT internal ORDER BY schema_name, view_name",
     "note": "attached views from main and non-main schemas with oracle schema-only prefix"},
    {"name": "w7_intro_attached_utf8_view_sql",
     "setup": ["ATTACH 'tests/fixtures/v20/w7_attach_views.duckdb' AS av (READ_ONLY)"],
     "query": "SELECT database_name, schema_name, view_name, sql, pg_get_viewdef(view_oid) AS def "
              "FROM duckdb_views() WHERE NOT internal AND view_name = 'vcafe'",
     "note": "attached oracle view over quoted non-ASCII table/column"},
    {"name": "w7_intro_view_utf8_quoted_body",
     "setup": ["CREATE TABLE \"café\"(\"café\" INT)",
               "CREATE VIEW v AS SELECT \"café\" FROM \"café\"",
               "CREATE VIEW \"v café\" AS SELECT 1 AS a"],
     "query": "SELECT view_name, sql FROM duckdb_views() WHERE NOT internal ORDER BY view_name",
     "note": "runtime CREATE VIEW keeps quoted non-ASCII identifiers and names without trapping"},
    {"name": "w7_intro_view_name_quoting",
     "setup": ["CREATE TABLE qt(a INT, b INT)",
               "CREATE VIEW plainv AS SELECT a, b FROM qt",
               "CREATE VIEW \"select\" AS SELECT 2 AS b",
               "CREATE VIEW \"My View\" AS SELECT 3 AS c",
               "CREATE VIEW \"a\"\"b\" AS SELECT 4 AS d",
               "CREATE VIEW \"MixedCase\" AS SELECT 5 AS e",
               "CREATE VIEW \"order\" AS SELECT 6 AS f",
               "CREATE VIEW \"1v\" AS SELECT 7 AS g",
               "CREATE SCHEMA \"order\"",
               "CREATE VIEW \"order\".\"select\" AS SELECT 8 AS h",
               "CREATE VIEW \"order\".plainw AS SELECT 9 AS i",
               "CREATE SCHEMA \"My Schema\"",
               "CREATE VIEW \"My Schema\".\"My View\" AS SELECT 10 AS j",
               "CREATE VIEW \"My Schema\".simple2 AS SELECT 11 AS k"],
     "query": "SELECT schema_name, view_name, sql FROM duckdb_views() WHERE NOT internal "
              "ORDER BY schema_name, view_name",
     "note": "CREATE VIEW names quote keywords/spaces/quotes/non-plain; schema prefix quoted when needed"},
    {"name": "w7_intro_attached_runtime_views_sql",
     "setup": ["ATTACH ':memory:' AS rv",
               "USE rv",
               "CREATE TABLE t(a INT)",
               "CREATE VIEW v AS SELECT a FROM t",
               "CREATE VIEW v2 AS SELECT a FROM main.t",
               "CREATE SCHEMA s2",
               "CREATE TABLE s2.t(a INT)",
               "CREATE VIEW s2.vs AS SELECT a FROM s2.t",
               "CREATE VIEW \"select\" AS SELECT 2 AS b",
               "ATTACH ':memory:' AS rv2",
               "CREATE TABLE rv2.main.t2 AS SELECT 3 AS a",
               "CREATE VIEW main.v_from_rv2 AS SELECT a FROM rv2.main.t2",
               "CREATE VIEW rv2.main.v_in_rv2 AS SELECT a FROM rv2.main.t2"],
     "query": "SELECT database_name, schema_name, view_name, sql, pg_get_viewdef(view_oid) AS def "
              "FROM duckdb_views() WHERE NOT internal ORDER BY database_name, schema_name, view_name",
     "note": "runtime views in attached db: db prefix stripped from name and own-db body refs, other db kept"},
    {"name": "w7_intro_parquet_metadata_multirg",
     "query": "SELECT file_name, row_group_id, column_id, stats_min, stats_max, compression, "
              "encodings, row_group_bytes, row_group_compressed_bytes "
              "FROM parquet_metadata('tests/fixtures/v20/w7_multirg.parquet') "
              "ORDER BY row_group_id, column_id",
     "note": "multi-row-group parquet metadata rows"},
    {"name": "w7_intro_parquet_schema_sampled",
     "query": "SELECT file_name, name, type, type_length, repetition_type, num_children, "
              "converted_type, scale, precision, field_id, logical_type, duckdb_type, column_id "
              "FROM parquet_schema('tests/fixtures/v20/p6_codec_snappy.parquet') "
              "ORDER BY column_id",
     "note": "parquet_schema elements with converted/duckdb type names"},
]
