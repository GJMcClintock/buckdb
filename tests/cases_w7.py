"""Wave W7 golden cases: metadata/introspection table functions + pragma probes.

Oracle: DuckDB 2.0.1. The W7 catalog names are table/metadata/pragma-only (no
scalar names); these cases cover the table-function dispatch hook and the
oracle-matched in-memory catalog metadata/pragma subset implemented in
functions/w7_tables.blood. OID columns and system/internal views are excluded or
filtered because buckdb synthesizes OIDs and does not materialize DuckDB's
internal catalog views; see docs/w7-scope.md.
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
]
