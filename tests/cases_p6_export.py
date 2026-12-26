"""P6j EXPORT/IMPORT DATABASE golden cases vs DuckDB 2.0.1.

Every case exports into a fresh {TMP} directory, drops the source table, then
imports the same directory and selects rows; oracle and bloodduck each run their
own export/import round-trip. Error cases assert the probed 2.0.1 error text.
"""

_TYPES_SETUP = [
    "CREATE TABLE t(i INTEGER, v VARCHAR, n INTEGER, d DECIMAL(10,2), b BOOLEAN, "
    "dt DATE, ts TIMESTAMP, f DOUBLE, bi BIGINT)",
    "INSERT INTO t VALUES "
    "(1, 'hi', NULL, 12.34, true, DATE '2024-01-02', "
    "TIMESTAMP '2024-01-02 03:04:05.123456', 1.5, 9000000000), "
    "(2, 'line1\nline2 \"q\" ''s''', 7, NULL, false, DATE '1999-12-31', "
    "TIMESTAMP '1999-12-31 23:59:59', -0.25, -42), "
    "(3, '', 0, -0.50, NULL, NULL, NULL, NULL, NULL)",
]

_TYPES_SELECT = "SELECT i, v || '!' AS vx, n, d, b, dt, ts, f, bi FROM t ORDER BY i"

CASES = [
    {"name": "p6exp_export_import_parquet_roundtrip",
     "setup": _TYPES_SETUP + ["EXPORT DATABASE '{TMP}/exp_pq' (FORMAT parquet)"],
     "query": "DROP TABLE t; IMPORT DATABASE '{TMP}/exp_pq'; " + _TYPES_SELECT,
     "order_sensitive": True,
     "note": "EXPORT DATABASE parquet -> fresh IMPORT DATABASE roundtrip"},

    {"name": "p6exp_export_import_csv_roundtrip",
     "setup": _TYPES_SETUP + ["EXPORT DATABASE '{TMP}/exp_csv' (FORMAT csv)"],
     "query": "DROP TABLE t; IMPORT DATABASE '{TMP}/exp_csv'; " + _TYPES_SELECT,
     "order_sensitive": True,
     "note": "EXPORT DATABASE csv (header + allow_quoted_nulls false load.sql)"},

    {"name": "p6exp_export_import_default_roundtrip",
     "setup": _TYPES_SETUP + ["EXPORT DATABASE '{TMP}/exp_def'"],
     "query": "DROP TABLE t; IMPORT DATABASE '{TMP}/exp_def'; " + _TYPES_SELECT,
     "order_sensitive": True,
     "note": "default FORMAT on DuckDB 2.0.1 is CSV"},

    {"name": "p6exp_export_import_weird_name_roundtrip",
     "setup": [
         'CREATE TABLE "Weird Name!"(x INTEGER)',
         'INSERT INTO "Weird Name!" VALUES (3), (1)',
         "EXPORT DATABASE '{TMP}/exp_w' (FORMAT parquet)",
     ],
     "query": 'DROP TABLE "Weird Name!"; IMPORT DATABASE \'{TMP}/exp_w\'; '
              'SELECT x FROM "Weird Name!" ORDER BY x',
     "order_sensitive": True,
     "note": "sanitised filename weird_name_.parquet + quoted load.sql identifier"},

    {"name": "p6exp_import_oracle_csv_dir",
     "setup": [],
     "query": "IMPORT DATABASE 'tests/fixtures/p6exp_oracle_csv'; "
              "SELECT i, v || '!' AS vx, n, d, b, dt, ts, f, bi FROM t1 ORDER BY i",
     "order_sensitive": True,
     "note": "oracle-exported CSV dir (schema.sql + load.sql relative path) imported"},

    {"name": "p6exp_export_bogus_format_error",
     "setup": ["CREATE TABLE t(a INTEGER)"],
     "query": "EXPORT DATABASE '{TMP}/exp_bogus' (FORMAT bogus)",
     "expect_error": "Copy Function with name bogus does not exist",
     "note": "2.0.1 Catalog Error text for unknown export format"},

    {"name": "p6exp_export_nested_dir_error",
     "setup": ["CREATE TABLE t(a INTEGER)"],
     "query": "EXPORT DATABASE '{TMP}/a/b' (FORMAT parquet)",
     "expect_error": "Failed to create directory",
     "note": "2.0.1 creates only the leaf directory (parents must exist)"},

    {"name": "p6exp_import_missing_dir_error",
     "setup": [],
     "query": "IMPORT DATABASE '{TMP}/nope'",
     "expect_error": "Cannot open file",
     "note": "missing schema.sql gives 2.0.1 IO Error text"},

    {"name": "p6exp_import_conflict_error",
     "setup": ["CREATE TABLE t(a INTEGER)", "INSERT INTO t VALUES (1)",
               "EXPORT DATABASE '{TMP}/exp_conflict' (FORMAT parquet)"],
     "query": "IMPORT DATABASE '{TMP}/exp_conflict'",
     "expect_error": "already exists",
     "note": "IMPORT into non-empty db fails on duplicate table from schema.sql"},
]
