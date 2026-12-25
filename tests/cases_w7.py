"""Wave W7 golden cases: scalar metadata/introspection boundary probes (DuckDB 2.0.1).

W7's 140 catalog names (54 table functions + 49 metadata tables + 37 pragma
commands) are all function_type table/table_macro/pragma in DuckDB 2.0.1: none is
scalar-callable. The scalar metadata probes named in the scope task
(version/current_schema/current_catalog/current_database, pg_typeof-style helpers)
are already owned by W2 system_ext and W9 pg_compat; these cases lock that boundary
and the oracle-valid scalar values W7 must not disturb. See docs/w7-scope.md.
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
]
