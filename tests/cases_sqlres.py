"""SQL/engine residuals wave goldens vs DuckDB 2.0.1."""

VC = "tests/fixtures/v20/view_cte_order.duckdb"
TC = "tests/fixtures/v20/types_comments.duckdb"
VW = "tests/fixtures/v20/sqlres_views_v2.duckdb"
NS = "tests/fixtures/v20/sqlres_nested.duckdb"
WN = "tests/fixtures/v20/wal_overlay_nested.duckdb"
P_MULTI = "tests/fixtures/p3/i_multi_rg.parquet"

CASES = [
    {"name": 'sqlres_temp_sequence_metadata',
     "setup": ['CREATE TEMP SEQUENCE s'],
     "query": 'SELECT database_name, schema_name, sequence_name, temporary, start_value, min_value, max_value, increment_by, cycle, last_value FROM duckdb_sequences()',
     "note": 'TEMP SEQUENCE appears under temp with temporary=true'
    },
    {"name": 'sqlres_temp_sequence_options_metadata',
     "setup": ['CREATE TEMP SEQUENCE s2 START 5 INCREMENT 2 MINVALUE 1 MAXVALUE 99 CYCLE'],
     "query": 'SELECT database_name, schema_name, sequence_name, temporary, start_value, min_value, max_value, increment_by, cycle, last_value FROM duckdb_sequences()',
     "note": 'TEMP SEQUENCE custom options metadata'
    },
    {"name": 'sqlres_duplicate_sequence_start',
     "setup": [],
     "query": 'CREATE SEQUENCE s START 1 START 2',
     "expect_error": 'Start should be passed at most once',
     "note": 'duplicate sequence option error'
    },
    {"name": 'sqlres_duplicate_sequence_increment',
     "setup": [],
     "query": 'CREATE SEQUENCE s INCREMENT BY 2 INCREMENT BY 3',
     "expect_error": 'Increment should be passed at most once',
     "note": 'duplicate sequence increment error'
    },
    {"name": 'sqlres_duplicate_sequence_cycle',
     "setup": [],
     "query": 'CREATE SEQUENCE s CYCLE NO CYCLE',
     "expect_error": 'Cycle should be passed at most once',
     "note": 'duplicate cycle/nocycle error'
    },
    {"name": 'sqlres_index_unknown_using_type',
     "setup": ['CREATE TABLE t(a INT)'],
     "query": 'CREATE INDEX i ON t USING BTree(a)',
     "expect_error": 'Unknown index type: BTree',
     "note": 'unknown index USING type binder error'
    },
    {"name": 'sqlres_copy_parquet_brotli_roundtrip',
     "setup": [],
     "query": "COPY (SELECT range AS id, 'row-' || range AS s FROM range(100)) TO '{TMP}/b.parquet' (FORMAT parquet, COMPRESSION 'brotli'); SELECT count(*), sum(id), min(s), max(s) FROM read_parquet('{TMP}/b.parquet')",
     "note": 'COPY parquet COMPRESSION brotli writes readable file'
    },
    {"name": 'sqlres_copy_parquet_uncompressed_roundtrip',
     "setup": [],
     "query": "COPY (SELECT range AS id FROM range(20)) TO '{TMP}/u.parquet' (FORMAT parquet, COMPRESSION 'uncompressed'); SELECT count(*), sum(id) FROM read_parquet('{TMP}/u.parquet')",
     "note": 'COPY parquet explicit uncompressed option'
    },
    {"name": 'sqlres_max_execution_time_timeout',
     "setup": [],
     "query": 'SET max_execution_time=50; SELECT count(*) FROM range(50000) a, range(50000) b',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'max_execution_time interrupts long query'
    },
    {"name": 'sqlres_max_execution_time_fast_query',
     "setup": ['SET max_execution_time=2000'],
     "query": 'SELECT sum(range) FROM range(1000)',
     "note": 'fast query under limit succeeds'
    },
    {"name": 'sqlres_max_execution_time_per_statement',
     "setup": ['SET max_execution_time=50', 'SELECT sum(range) FROM range(1000)'],
     "query": 'SELECT sum(range) FROM range(1000)',
     "note": 'deadline resets per statement; second fast query succeeds'
    },
    {"name": 'sqlres_attach_view_cte_select',
     "setup": ["ATTACH 'tests/fixtures/v20/view_cte_order.duckdb' AS vc (READ_ONLY)"],
     "query": 'SELECT grp, s FROM vc.vcte ORDER BY grp',
     "note": 'attached view with CTE body loads and executes'
    },
    {"name": 'sqlres_attach_view_order_by_select',
     "setup": ["ATTACH 'tests/fixtures/v20/view_cte_order.duckdb' AS vc (READ_ONLY)"],
     "query": 'SELECT id, grp FROM vc.vord ORDER BY id',
     "note": 'attached view with ORDER BY body loads and executes'
    },
    {"name": 'sqlres_attach_view_cte_order_both',
     "setup": ["ATTACH 'tests/fixtures/v20/view_cte_order.duckdb' AS vc (READ_ONLY)"],
     "query": 'SELECT id FROM vc.vboth ORDER BY id',
     "note": 'attached view with CTE + ORDER BY loads and executes'
    },
    {"name": 'sqlres_attach_user_types_metadata',
     "setup": ["ATTACH 'tests/fixtures/v20/types_comments.duckdb' AS u (READ_ONLY)"],
     "query": "SELECT database_name, schema_name, type_name, type_size, logical_type, type_category, comment, labels[1] AS l1, labels[2] AS l2, len(labels) AS nl, parameters, parameter_types FROM duckdb_types() WHERE database_name = 'u' AND type_name IN ('mood','pair','myint') ORDER BY type_name",
     "note": 'ENUM/STRUCT/alias user types and type comments loaded from file'
    },
    {"name": 'sqlres_attach_table_comments_metadata',
     "setup": ["ATTACH 'tests/fixtures/v20/types_comments.duckdb' AS u (READ_ONLY)"],
     "query": "SELECT table_name, comment FROM duckdb_tables() WHERE database_name = 'u' AND table_name IN ('t','empty_pair') ORDER BY table_name",
     "note": 'table comments loaded from file'
    },
    {"name": 'sqlres_attach_column_comments_metadata',
     "setup": ["ATTACH 'tests/fixtures/v20/types_comments.duckdb' AS u (READ_ONLY)"],
     "query": "SELECT table_name, column_name, comment, data_type FROM duckdb_columns() WHERE database_name = 'u' AND table_name = 't' ORDER BY column_name",
     "note": 'column comments loaded from file'
    },
    {"name": 'sqlres_attach_struct_type_table_describe',
     "setup": ["ATTACH 'tests/fixtures/v20/types_comments.duckdb' AS u (READ_ONLY)"],
     "query": 'DESCRIBE u.empty_pair',
     "note": 'table with STRUCT user-type column opens and describes'
    },
    {"name": 'sqlres_attach_table_select',
     "setup": ["ATTACH 'tests/fixtures/v20/types_comments.duckdb' AS u (READ_ONLY)"],
     "query": 'SELECT id, note FROM u.t ORDER BY id',
     "note": 'attached table with comments still reads rows'
    },
    {"name": 'sqlres_bare_parquet_path_predicate',
     "setup": [],
     "query": "SELECT count(*), sum(id) FROM 'tests/fixtures/p3/i_multi_rg.parquet' WHERE id > 5000",
     "note": 'bare path FROM parquet applies row-group stats pruning'
    },
    {"name": 'sqlres_duckdb_types_temp_rows',
     "setup": [],
     "query": "SELECT database_name, database_oid, schema_name, schema_oid, type_name, type_size, logical_type, type_category, internal FROM duckdb_types() WHERE database_name = 'temp' ORDER BY 1,2,3,4,5,6,7,8,9",
     "note": 'temp database/schema oids and varchar rows match oracle'
    },
    {"name": 'sqlres_max_execution_time_i64_max',
     "setup": [],
     "query": 'SET max_execution_time=9223372036854775807; SELECT sum(range) FROM range(100)',
     "note": 'i64 max setting saturates instead of overflowing'
    },
    {"name": 'sqlres_max_execution_time_large_overflow',
     "setup": [],
     "query": 'SET max_execution_time=4611686018427388; SELECT sum(range) FROM range(100)',
     "note": 'ms to ns conversion saturates at u64 max'
    },
    {"name": 'sqlres_max_execution_time_negative',
     "setup": [],
     "query": 'SET max_execution_time=-1; SELECT sum(range) FROM range(100)',
     "note": 'negative max_execution_time disables the deadline'
    },
    {"name": 'sqlres_max_execution_time_i64_min',
     "setup": [],
     "query": 'SET max_execution_time=-9223372036854775808; SELECT sum(range) FROM range(100)',
     "note": 'i64 min setting disables the deadline without trapping'
    },
    {"name": 'sqlres_max_execution_time_zero',
     "setup": [],
     "query": 'SET max_execution_time=0; SELECT sum(range) FROM range(100)',
     "note": 'zero max_execution_time disables the deadline'
    },
    {"name": 'sqlres_max_execution_time_string_ms_error',
     "setup": [],
     "query": "SET max_execution_time='500ms'; SELECT 1",
     "expect_error": "Could not convert string '500ms' to INT64",
     "note": 'duration string rejected like oracle INT64 cast'
    },
    {"name": 'sqlres_max_execution_time_copy_timeout',
     "setup": [],
     "query": "SET max_execution_time=20; COPY (SELECT count(*) FROM range(50000) a, range(50000) b) TO '{TMP}/timeout.csv'",
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'COPY source query honors statement deadline'
    },
    {"name": 'sqlres_max_execution_time_ctas_timeout',
     "setup": [],
     "query": 'SET max_execution_time=20; CREATE TABLE x AS SELECT count(*) AS c FROM range(50000) a, range(50000) b',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'CREATE TABLE AS source query honors statement deadline'
    },
    {"name": 'sqlres_max_execution_time_insert_timeout',
     "setup": [],
     "query": 'SET max_execution_time=20; CREATE TABLE x(c BIGINT); INSERT INTO x SELECT count(*) FROM range(50000) a, range(50000) b',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'INSERT SELECT source query honors statement deadline'
    },
    {"name": 'sqlres_max_execution_time_explain_analyze_timeout',
     "setup": [],
     "query": 'SET max_execution_time=20; EXPLAIN ANALYZE SELECT count(*) FROM range(50000) a, range(50000) b',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'EXPLAIN ANALYZE execution honors statement deadline'
    },
    {"name": 'sqlres_max_execution_time_explain_no_analyze',
     "setup": [],
     "query": 'SET max_execution_time=50; EXPLAIN SELECT count(*) FROM range(50000) a, range(50000) b; SELECT 1',
     "note": 'EXPLAIN without ANALYZE does not execute or time out'
    },
    {"name": 'sqlres_timeout_big_hashjoin',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=5; SELECT count(*) FROM big a JOIN big b ON a.k=b.k',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'equi hash join build/probe honors short deadline'
    },
    {"name": 'sqlres_timeout_big_sort',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=5; SELECT k FROM big ORDER BY v',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'ORDER BY sort honors short deadline'
    },
    {"name": 'sqlres_timeout_big_groupby',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=1; SELECT g, count(*) FROM big GROUP BY g',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'GROUP BY hash aggregate honors short deadline'
    },
    {"name": 'sqlres_timeout_big_update',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=1; UPDATE big SET v=v+1',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'UPDATE row loop honors short deadline'
    },
    {"name": 'sqlres_timeout_big_delete_using',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=5; DELETE FROM big USING big b WHERE big.k=b.k',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'DELETE USING join loop honors short deadline'
    },
    {"name": 'sqlres_timeout_big_merge',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=5; MERGE INTO big USING big b ON big.k=b.k WHEN MATCHED THEN UPDATE SET v=b.v',
     "expect_error": 'Query exceeded maximum execution time',
     "note": 'MERGE source/action loops honor short deadline'
    },
    {"name": 'sqlres_timeout_big_fast_query',
     "setup": ['CREATE TABLE big AS SELECT range AS k, range % 1000 AS g, range * 2 AS v FROM range(400000)'],
     "query": 'SET max_execution_time=5000; SELECT count(*) FROM big',
     "note": 'generous deadline does not false-timeout the same table'
    },
    {"name": 'sqlres_replace_sequence_resets_state',
     "setup": [],
     "query": "CREATE SEQUENCE seq1 START 5; SELECT nextval('seq1'); CREATE OR REPLACE SEQUENCE seq1 START 100; SELECT nextval('seq1')",
     "note": 'replaced sequence restarts from new start value'
    },
    {"name": 'sqlres_replace_sequence_metadata',
     "setup": [],
     "query": "CREATE SEQUENCE seq2 START 1; CREATE OR REPLACE SEQUENCE seq2 START 7 INCREMENT 3; SELECT sequence_name, start_value, increment_by FROM duckdb_sequences() WHERE sequence_name='seq2'",
     "note": 'OR REPLACE updates sequence metadata in place'
    },
    {"name": 'sqlres_seq_dup_minvalue_nominvalue',
     "setup": [],
     "query": 'CREATE SEQUENCE s MINVALUE 1 NO MINVALUE',
     "expect_error": 'Minvalue should be passed at most once',
     "note": 'MINVALUE then NO MINVALUE is a Minvalue conflict'
    },
    {"name": 'sqlres_seq_dup_nominvalue_twice',
     "setup": [],
     "query": 'CREATE SEQUENCE s NO MINVALUE NO MINVALUE',
     "expect_error": 'Nominvalue should be passed at most once',
     "note": 'duplicate NO MINVALUE reports Nominvalue'
    },
    {"name": 'sqlres_seq_dup_nominvalue_minvalue',
     "setup": [],
     "query": 'CREATE SEQUENCE s NO MINVALUE MINVALUE 2',
     "expect_error": 'Minvalue should be passed at most once',
     "note": 'NO MINVALUE then MINVALUE is a Minvalue conflict'
    },
    {"name": 'sqlres_seq_dup_maxvalue_nomaxvalue',
     "setup": [],
     "query": 'CREATE SEQUENCE s MAXVALUE 9 NO MAXVALUE',
     "expect_error": 'Maxvalue should be passed at most once',
     "note": 'MAXVALUE then NO MAXVALUE is a Maxvalue conflict'
    },
    {"name": 'sqlres_seq_dup_nomaxvalue_twice',
     "setup": [],
     "query": 'CREATE SEQUENCE s NO MAXVALUE NO MAXVALUE',
     "expect_error": 'Nomaxvalue should be passed at most once',
     "note": 'duplicate NO MAXVALUE reports Nomaxvalue'
    },
    {"name": 'sqlres_seq_dup_minvalue_then_both_max',
     "setup": [],
     "query": 'CREATE SEQUENCE s MAXVALUE 9 NO MAXVALUE MINVALUE 1 NO MINVALUE',
     "expect_error": 'Minvalue should be passed at most once',
     "note": 'min conflict reported before max conflict'
    },
    {"name": 'sqlres_seq_dup_cycle_beats_min_conflict',
     "setup": [],
     "query": 'CREATE SEQUENCE s MINVALUE 1 NO MINVALUE CYCLE CYCLE',
     "expect_error": 'Cycle should be passed at most once',
     "note": 'exact duplicate error precedes cross-form conflict'
    },
    {"name": 'sqlres_seq_dup_nominvalue_beats_start_dup',
     "setup": [],
     "query": 'CREATE SEQUENCE s NO MINVALUE NO MINVALUE START 1 START 2',
     "expect_error": 'Nominvalue should be passed at most once',
     "note": 'first exact duplicate in statement order wins'
    },
    {"name": 'sqlres_seq_dup_increment',
     "setup": [],
     "query": 'CREATE SEQUENCE s INCREMENT 1 INCREMENT 2',
     "expect_error": 'Increment should be passed at most once',
     "note": 'duplicate INCREMENT error'
    },
    {"name": 'sqlres_seq_dup_owned_by',
     "setup": [],
     "query": 'CREATE SEQUENCE s OWNED BY t.a OWNED BY t.b',
     "expect_error": 'Owned should be passed at most once',
     "note": 'duplicate OWNED BY error'
    },
    {"name": 'sqlres_temp_seq_same_name_as_memory_seq',
     "setup": ['CREATE TEMP SEQUENCE s', 'CREATE SEQUENCE s'],
     "query": 'SELECT database_name, schema_name, sequence_name, temporary FROM duckdb_sequences()',
     "order_sensitive": True,
     "note": 'temp.s and memory.s coexist; metadata sorted memory then temp'
    },
    {"name": 'sqlres_temp_seq_nextval_precedence',
     "setup": ['CREATE TEMP SEQUENCE s', 'CREATE SEQUENCE s'],
     "query": "SELECT nextval('s') AS n1, nextval('s') AS n2, nextval('memory.s') AS m, nextval('temp.s') AS t, currval('s') AS c, currval('memory.s') AS cm, currval('temp.s') AS ct",
     "note": 'bare nextval/currval resolve temp first; catalog-qualified hit their catalog'
    },
    {"name": 'sqlres_memory_seq_first_nextval_precedence',
     "setup": ['CREATE SEQUENCE s', 'CREATE TEMP SEQUENCE s'],
     "query": "SELECT nextval('main.s') AS a, nextval('temp.s') AS t, nextval('memory.s') AS m",
     "note": 'schema-qualified main.s also resolves temp first'
    },
    {"name": 'sqlres_temp_seq_catalog_qualified_name',
     "setup": ['CREATE TEMP SEQUENCE temp.main.s'],
     "query": 'SELECT database_name, schema_name, sequence_name, temporary FROM duckdb_sequences()',
     "note": 'CREATE TEMP SEQUENCE temp.main.s stores sequence_name s under temp.main'
    },
    {"name": 'sqlres_temp_seq_catalog_qualified_nextval',
     "setup": ['CREATE TEMP SEQUENCE temp.main.s'],
     "query": "SELECT nextval('s') AS a, nextval('temp.main.s') AS b, nextval('temp.s') AS c",
     "note": 'all spellings reach temp.main.s'
    },
    {"name": 'sqlres_temp_seq_two_part_temp_s',
     "setup": ['CREATE TEMP SEQUENCE temp.s'],
     "query": 'SELECT database_name, schema_name, sequence_name, temporary FROM duckdb_sequences()',
     "note": 'CREATE TEMP SEQUENCE temp.s stores temp.main.s'
    },
    {"name": 'sqlres_temp_seq_memory_catalog_error',
     "setup": [],
     "query": 'CREATE TEMP SEQUENCE memory.main.s',
     "expect_error": 'TEMPORARY table names can *only* use the "temp" catalog',
     "note": 'temp sequence in memory catalog is a parser error'
    },
    {"name": 'sqlres_temp_seq_non_temp_temp_catalog_error',
     "setup": [],
     "query": 'CREATE SEQUENCE temp.main.s',
     "expect_error": 'Only TEMPORARY table names can use the "temp" catalog',
     "note": 'non-temp sequence cannot use temp catalog'
    },
    {"name": 'sqlres_temp_seq_non_temp_temp_catalog_schema_precedence',
     "setup": [],
     "query": 'CREATE SEQUENCE temp.noschema.s',
     "expect_error": 'Only TEMPORARY table names can use the "temp" catalog',
     "note": 'temp catalog check precedes schema lookup error'
    },
    {"name": 'sqlres_temp_seq_non_temp_temp_two_part_error',
     "setup": [],
     "query": 'CREATE SEQUENCE temp.s',
     "expect_error": 'Only TEMPORARY table names can use the "temp" catalog',
     "note": 'two-part temp.s for non-temp sequence rejected'
    },
    {"name": 'sqlres_temp_seq_or_replace_restarts_values',
     "setup": ['CREATE TEMP SEQUENCE s'],
     "query": "SELECT nextval('s'), nextval('s'); CREATE OR REPLACE TEMP SEQUENCE s; SELECT nextval('s')",
     "note": 'OR REPLACE TEMP SEQUENCE restarts at start value'
    },
    {"name": 'sqlres_temp_seq_or_replace_start_option',
     "setup": ['CREATE TEMP SEQUENCE s'],
     "query": "SELECT nextval('s'), nextval('s'); CREATE OR REPLACE TEMP SEQUENCE s START 5; SELECT nextval('s')",
     "note": 'OR REPLACE TEMP SEQUENCE honors new START'
    },
    {"name": 'sqlres_temp_seq_drop_bare_resolves_temp',
     "setup": ['CREATE SEQUENCE s', 'CREATE TEMP SEQUENCE s'],
     "query": 'DROP SEQUENCE s; SELECT database_name, schema_name, sequence_name FROM duckdb_sequences()',
     "note": 'bare DROP SEQUENCE drops the temp sequence'
    },
    {"name": 'sqlres_temp_seq_drop_main_resolves_temp',
     "setup": ['CREATE TEMP SEQUENCE s', 'CREATE SEQUENCE s'],
     "query": 'DROP SEQUENCE main.s; SELECT database_name, sequence_name FROM duckdb_sequences()',
     "note": 'schema-only qualified drop searches temp catalog first'
    },
    {"name": 'sqlres_temp_seq_drop_memory_keeps_temp',
     "setup": ['CREATE TEMP SEQUENCE s', 'CREATE SEQUENCE s'],
     "query": 'DROP SEQUENCE memory.s; SELECT database_name, sequence_name FROM duckdb_sequences()',
     "note": 'memory-qualified drop removes only memory.s'
    },
    {"name": 'sqlres_temp_seq_if_not_exists_other_catalog',
     "setup": ['CREATE TEMP SEQUENCE s START 7'],
     "query": 'CREATE SEQUENCE IF NOT EXISTS s; SELECT database_name, sequence_name, start_value FROM duckdb_sequences()',
     "note": 'IF NOT EXISTS creates memory.s when only temp.s exists'
    },
    {"name": 'sqlres_temp_seq_if_not_exists_same_catalog',
     "setup": ['CREATE TEMP SEQUENCE s START 7', 'CREATE TEMP SEQUENCE IF NOT EXISTS s START 9'],
     "query": 'SELECT database_name, sequence_name, start_value FROM duckdb_sequences()',
     "note": 'IF NOT EXISTS leaves existing temp sequence untouched'
    },
    {"name": 'sqlres_temp_seq_alter_unsupported',
     "setup": ['CREATE TEMP SEQUENCE s'],
     "query": 'ALTER SEQUENCE s INCREMENT 2',
     "expect_error": 'ALTER SEQUENCE option not yet supported',
     "note": 'ALTER SEQUENCE on temp hits same not-implemented error'
    },
    {"name": 'sqlres_temp_seq_alter_rename_unsupported',
     "setup": ['CREATE TEMP SEQUENCE s'],
     "query": 'ALTER SEQUENCE s RENAME TO s2',
     "expect_error": 'Renaming sequences is not yet supported',
     "note": 'ALTER SEQUENCE RENAME error matches oracle'
    },
    {"name": 'sqlres_temp_seq_alter_restart_syntax',
     "setup": ['CREATE TEMP SEQUENCE s'],
     "query": 'ALTER SEQUENCE s RESTART',
     "expect_error": 'syntax error at or near "RESTART"',
     "note": 'ALTER SEQUENCE RESTART is a syntax error in DuckDB'
    },
    {"name": 'sqlres_temp_seq_metadata_order',
     "setup": ['CREATE TEMP SEQUENCE zz', 'CREATE TEMP SEQUENCE aa', 'CREATE SEQUENCE zzz', 'CREATE SEQUENCE aaa'],
     "query": 'SELECT database_name, schema_name, sequence_name FROM duckdb_sequences()',
     "order_sensitive": True,
     "note": 'duckdb_sequences sorted by database, schema, name (case-insensitive)'
    },
    {"name": 'sqlres_attach_view_window_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, b, rn, s FROM vw.v_window ORDER BY a',
     "note": 'attached view with window functions loads and executes'
    },
    {"name": 'sqlres_attach_view_window_lag_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, prev, rnk FROM vw.v_window_lag ORDER BY a',
     "note": 'attached view with lag offset/default and rank loads'
    },
    {"name": 'sqlres_attach_view_window_frame_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, w FROM vw.v_window_frame ORDER BY a',
     "note": 'attached view with window frame/exclude loads'
    },
    {"name": 'sqlres_attach_view_setop_union_all',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a FROM vw.v_union_all ORDER BY a',
     "note": 'attached view with UNION ALL body loads'
    },
    {"name": 'sqlres_attach_view_setop_union_distinct',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a FROM vw.v_union ORDER BY a',
     "note": 'attached view with UNION distinct body loads'
    },
    {"name": 'sqlres_attach_view_cte_union',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a FROM vw.v_cte_union ORDER BY a',
     "note": 'attached view with CTE plus set operation loads'
    },
    {"name": 'sqlres_attach_view_join_on',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, b, c FROM vw.v_join_on ORDER BY a',
     "note": 'attached view with JOIN ON body loads'
    },
    {"name": 'sqlres_attach_view_join_using',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, b, c FROM vw.v_join_using ORDER BY a',
     "note": 'attached view with LEFT JOIN USING body loads'
    },
    {"name": 'sqlres_attach_view_subquery_ref',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, b FROM vw.v_subquery ORDER BY a',
     "note": 'attached view with FROM subquery ref loads'
    },
    {"name": 'sqlres_attach_view_range_ref',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT r FROM vw.v_range ORDER BY r',
     "note": 'attached view with range() table function loads'
    },
    {"name": 'sqlres_attach_view_values_ref',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT x, y FROM vw.v_values ORDER BY x',
     "note": 'attached view with VALUES expression list loads'
    },
    {"name": 'sqlres_attach_view_recursive_cte',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT n FROM vw.v_recursive ORDER BY n',
     "note": 'attached view with recursive CTE loads'
    },
    {"name": 'sqlres_attach_view_agg_order_limit',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT b, n, s FROM vw.v_agg ORDER BY b',
     "note": 'attached view with GROUP BY/HAVING/ORDER/LIMIT loads'
    },
    {"name": 'sqlres_attach_view_list_tolerates_unsupported',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": "SELECT view_name FROM duckdb_views() WHERE database_name = 'vw' ORDER BY view_name",
     "note": 'all views listed; one unsupported pivot view does not abort ATTACH'
    },
    {"name": 'sqlres_attach_view_unsupported_other_still_works',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, w FROM vw.v_case ORDER BY a',
     "note": 'supported views still work alongside one unsupported view'
    },
    {"name": 'sqlres_attach_view_after_unsupported_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_views_v2.duckdb' AS vw (READ_ONLY)"],
     "query": 'SELECT a, b FROM vw.v_zz_zzz ORDER BY a',
     "note": 'supported view serialized after the unsupported pivot still loads and executes'
    },
    {"name": 'sqlres_attach_nested_struct_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": "SELECT id, struct_extract(s, 'a') AS sa, struct_extract(s, 'b') AS sb FROM ns.t_struct ORDER BY id",
     "note": 'STRUCT table with nulls reads rows and fields'
    },
    {"name": 'sqlres_attach_nested_list_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": 'SELECT id, l FROM ns.t_list ORDER BY id',
     "note": 'LIST table with empty/null lists reads rows'
    },
    {"name": 'sqlres_attach_nested_array_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": 'SELECT id, a[1], a[2], a[3] FROM ns.t_array ORDER BY id',
     "note": 'ARRAY table with null reads rows and elements'
    },
    {"name": 'sqlres_attach_nested_union_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": 'SELECT id, u FROM ns.t_union ORDER BY id',
     "note": 'UNION table with tags and null reads rows'
    },
    {"name": 'sqlres_attach_nested_map_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": "SELECT id, cardinality(m), m['a'], m['b'] FROM ns.t_map ORDER BY id",
     "note": 'MAP table with entries, empty map and null reads rows and lookups'
    },
    {"name": 'sqlres_attach_nested_combo_select',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": "SELECT id, len(struct_extract(c, 'x')) AS nx, struct_extract(c, 'x')[2] AS x2, struct_extract(c, 'm')['k'] AS mk FROM ns.t_combo ORDER BY id",
     "note": 'STRUCT containing LIST and MAP reads rows and nested fields'
    },
    {"name": 'sqlres_attach_nested_describe_types',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": 'DESCRIBE ns.t_map',
     "note": 'DESCRIBE MAP table column type'
    },
    {"name": 'sqlres_attach_nested_describe_union',
     "setup": ["ATTACH 'tests/fixtures/v20/sqlres_nested.duckdb' AS ns (READ_ONLY)"],
     "query": 'DESCRIBE ns.t_union',
     "note": 'DESCRIBE UNION table column type'
    },
    {"name": 'sqlres_attach_wal_nested_schema',
     "setup": ["ATTACH 'tests/fixtures/v20/wal_overlay_nested.duckdb' AS wn (READ_ONLY)"],
     "query": 'DESCRIBE wn.wn',
     "note": 'WAL-created MAP/UNION table schema attaches and describes'
    },
    {"name": 'sqlres_attach_wal_nested_select_empty',
     "setup": ["ATTACH 'tests/fixtures/v20/wal_overlay_nested.duckdb' AS wn (READ_ONLY)"],
     "query": 'SELECT count(*) FROM wn.wn',
     "note": 'WAL-created nested table selects with zero rows'
    },
    {"name": 'sqlres_attach_wal_base_rows',
     "setup": ["ATTACH 'tests/fixtures/v20/wal_overlay_nested.duckdb' AS wn (READ_ONLY)"],
     "query": 'SELECT a FROM wn.base ORDER BY a',
     "note": 'WAL overlay replays scalar INSERT alongside nested DDL'
    },
]
