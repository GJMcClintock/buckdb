# Golden SQL parity cases for bloodduck vs duckdb 1.4.0.
# Each case: {"name": str, "setup": [sql, ...], "query": sql, "order_sensitive": bool (optional)}
# Expected values come from duckdb at runtime; cases only need to be valid SQL there.
# Kept inside v0.1 parity scope: no window functions, no UPDATE/DELETE, no subqueries,
# no decimal-literal subtleties (decimal literals are cast to DOUBLE where rounding matters),
# no LIKE backslash-escapes (duckdb does not support them; the bloodduck contract does).

# Shared fixtures (each case gets a fresh catalog/connection).
T_NULLS = [
    "CREATE TABLE t(a INTEGER, b VARCHAR)",
    "INSERT INTO t VALUES (1,'x'),(2,NULL),(NULL,'y'),(2,'z'),(3,'x')",
]
G_V = [
    "CREATE TABLE g(k VARCHAR, v INTEGER)",
    "INSERT INTO g VALUES ('a',1),('a',2),('b',5),('b',NULL),(NULL,7),('a',NULL)",
]
ORDERS_CUST = [
    "CREATE TABLE orders(id INTEGER, cid INTEGER)",
    "INSERT INTO orders VALUES (1,10),(2,20),(3,10),(4,NULL)",
    "CREATE TABLE customers(id INTEGER, name VARCHAR)",
    "INSERT INTO customers VALUES (10,'ann'),(20,'bob'),(30,'cat')",
]
NUMS = [
    "CREATE TABLE nums(x INTEGER)",
    "INSERT INTO nums VALUES (1),(2),(3),(4),(5)",
]
DUP = [
    "CREATE TABLE d(a INTEGER, s VARCHAR)",
    "INSERT INTO d VALUES (1,'p'),(1,'q'),(2,'p'),(2,'p'),(NULL,'p'),(NULL,NULL)",
]
EMPTY = ["CREATE TABLE e(a INTEGER, b DOUBLE)"]
ALL_NULLS = [
    "CREATE TABLE n(a INTEGER, b DOUBLE)",
    "INSERT INTO n VALUES (NULL, NULL), (NULL, NULL)",
]
NULL_THEN_VAL = [
    "CREATE TABLE f(x INTEGER)",
    "INSERT INTO f VALUES (NULL), (NULL), (7), (NULL)",
]
DOUBLES = [
    "CREATE TABLE dv(v DOUBLE)",
    "INSERT INTO dv VALUES (1.5),(2.5),(NULL),(0.5)",
]
J_NULL_KEYS = [
    "CREATE TABLE j1(k INTEGER, v1 VARCHAR)",
    "INSERT INTO j1 VALUES (1,'a'),(NULL,'b')",
    "CREATE TABLE j2(k INTEGER, v2 VARCHAR)",
    "INSERT INTO j2 VALUES (1,'x'),(NULL,'y')",
]

CASES = [
    # --- literals, arithmetic, no FROM ---
    {"name": "no_from_literals", "query": "SELECT 42, -7, 'hi', true, false"},
    {"name": "no_from_arithmetic", "query": "SELECT 1 + 2 * 3, (1 + 2) * 3, -1 + 2, 10 - 4 - 3"},
    {"name": "div_is_double", "query": "SELECT 7 / 2, -7 / 2, 7 / -2, 6 / 3"},
    {"name": "intdiv_truncates", "query": "SELECT 7 // 2, -7 // 2, 7 // -2, -7 // -2, 6 // 3"},
    {"name": "mod_truncates", "query": "SELECT 7 % 3, -7 % 3, 7 % -3, -7 % -3"},
    {"name": "int_div_mod_by_zero_null", "query": "SELECT 1 // 0, 1 % 0, 7 // NULL"},
    {"name": "float_div_zero_inf", "query": "SELECT 1 / 0, CAST(1 AS DOUBLE) / 0"},
    {"name": "boolean_printing", "query": "SELECT true, false, 1 = 1, 1 = 2, 2 > 1, NOT (1 = 2)"},
    {"name": "tvl_and_or_not", "query": "SELECT NULL AND false, NULL AND true, NULL OR true, NULL OR false, NOT NULL, false AND NULL, true OR NULL"},
    {"name": "null_equality", "query": "SELECT 1 = NULL, 1 <> NULL, NULL = NULL, NULL < 1"},
    {"name": "concat_operator_null", "query": "SELECT 'a' || 'b', 'a' || NULL, NULL || NULL, 1 || 2, 'n=' || 3"},
    {"name": "count_star_no_from", "query": "SELECT count(*)"},

    # --- strings ---
    {"name": "case_functions", "query": "SELECT lower('AbC'), upper('AbC'), length('hello'), length(''), length(NULL)"},
    {"name": "trim_family", "query": "SELECT trim('  hi  '), ltrim('  hi'), rtrim('hi  '), ltrim('xxhi', 'x'), rtrim('hixx', 'x'), trim('xyhiyx', 'xy')"},
    {"name": "replace_null_args", "query": "SELECT replace('banana', 'na', 'NA'), replace('aaa', 'aa', 'b'), replace(NULL, 'a', 'b'), replace('abc', NULL, 'b')"},
    {"name": "substr_positive", "query": "SELECT substr('abcdef', 2, 3), substring('abcdef', 1, 2), substr('abcdef', 3)"},
    {"name": "substr_edge_offsets", "query": "SELECT substr('abcdef', -3, 2), substr('abcdef', 0, 2), substr('abcdef', -2), substr('abcdef', 2)"},
    {"name": "concat_fn_skips_nulls", "query": "SELECT concat('a', 'b', NULL, 'c'), concat('x', NULL), concat('a')"},
    {"name": "concat_ws", "query": "SELECT concat_ws('-', 'a', NULL, 'b'), concat_ws('', 'a', 'b')"},
    {"name": "string_quote_escape", "query": "SELECT 'it''s', 'a''b'"},
    {"name": "like_case_sensitive", "query": "SELECT 'abc' LIKE 'a%', 'abc' LIKE '%c', 'abc' LIKE '_bc', 'abc' LIKE 'A%', 'abc' NOT LIKE 'a%'"},
    {"name": "ilike_case_insensitive", "query": "SELECT 'AbC' ILIKE 'a%', 'AbC' ILIKE '%C', 'abc' ILIKE 'A_C', 'AbC' NOT ILIKE 'a%'"},

    # --- CASE / CAST / BETWEEN / IN / IS NULL ---
    {"name": "case_searched", "query": "SELECT CASE WHEN 1 > 2 THEN 'a' WHEN 2 > 1 THEN 'b' ELSE 'c' END, CASE WHEN false THEN 1 END, CASE WHEN NULL THEN 1 ELSE 2 END"},
    {"name": "case_simple", "query": "SELECT CASE 2 WHEN 1 THEN 'one' WHEN 2 THEN 'two' ELSE 'other' END, CASE NULL WHEN NULL THEN 'x' ELSE 'y' END"},
    {"name": "case_null_result", "query": "SELECT CASE WHEN 1 = 2 THEN 'a' END, CASE WHEN 1 = 1 THEN 'a' END"},
    {"name": "cast_numbers", "query": "SELECT CAST('42' AS INTEGER), CAST('42' AS BIGINT), CAST(42 AS VARCHAR), CAST(-17 AS SMALLINT)"},
    {"name": "cast_bool_roundtrip", "query": "SELECT CAST('true' AS BOOLEAN), CAST('false' AS BOOLEAN), CAST(true AS VARCHAR)"},
    {"name": "cast_double_and_back", "query": "SELECT CAST('3.5' AS DOUBLE), CAST(2 AS DOUBLE), CAST(CAST(2.75 AS DOUBLE) AS INTEGER)"},
    {"name": "try_cast_null_on_fail", "query": "SELECT TRY_CAST('abc' AS INTEGER), TRY_CAST('42' AS INTEGER), TRY_CAST('x' AS DATE), TRY_CAST(NULL AS INTEGER)"},
    {"name": "cast_date_compare", "query": "SELECT CAST('2024-01-15' AS DATE), CAST('2024-01-15' AS DATE) < CAST('2024-02-01' AS DATE)"},
    {"name": "between_numbers", "query": "SELECT 5 BETWEEN 1 AND 10, 5 BETWEEN 6 AND 10, 5 NOT BETWEEN 1 AND 10, NULL BETWEEN 1 AND 10"},
    {"name": "between_strings_and_dates", "query": "SELECT 'b' BETWEEN 'a' AND 'c', 'B' BETWEEN 'a' AND 'c', DATE '2024-01-15' BETWEEN DATE '2024-01-01' AND DATE '2024-12-31'"},
    {"name": "in_list_basic", "query": "SELECT 2 IN (1,2,3), 4 IN (1,2,3), 2 NOT IN (1,2,3), 'b' IN ('a','b')"},
    {"name": "in_list_three_valued", "query": "SELECT NULL IN (1,2,3), NULL IN (NULL), 1 IN (1, NULL), 2 IN (1, NULL), 2 NOT IN (1, NULL)"},
    {"name": "is_null_checks", "query": "SELECT NULL IS NULL, 1 IS NULL, NULL IS NOT NULL, 1 IS NOT NULL, NULL IS NULL AND NOT (1 IS NULL)"},

    # --- scalar functions ---
    {"name": "coalesce_ifnull_nullif", "query": "SELECT coalesce(NULL, NULL, 5, 6), coalesce(NULL, NULL), ifnull(NULL, 'x'), ifnull('y', 'x'), nullif(3, 3), nullif(3, 4)"},
    {"name": "if_conditional", "query": "SELECT if(true, 'y', 'n'), if(false, 1, 2), if(NULL, 'y', 'n')"},
    {"name": "math_int", "query": "SELECT abs(-5), abs(5), mod(7, 3), mod(-7, 3), sign(-3), sign(0), sign(9)"},
    {"name": "math_double", "query": "SELECT abs(CAST(-2.5 AS DOUBLE)), sqrt(16), sqrt(2), sqrt(NULL)"},
    {"name": "round_half_away_from_zero", "query": "SELECT round(CAST(2.5 AS DOUBLE)), round(CAST(-2.5 AS DOUBLE)), round(CAST(0.5 AS DOUBLE)), round(CAST(-0.5 AS DOUBLE)), round(CAST(2.4 AS DOUBLE)), round(CAST(-2.4 AS DOUBLE))"},
    {"name": "round_with_digits", "query": "SELECT round(CAST(3.14159 AS DOUBLE), 2), round(CAST(1234.5678 AS DOUBLE), -2), round(CAST(2.675 AS DOUBLE), 2)"},
    {"name": "ceil_floor_trunc", "query": "SELECT ceil(2.1), ceiling(-2.1), floor(2.9), floor(-2.9), trunc(2.7), trunc(-2.7)"},
    {"name": "greatest_least", "query": "SELECT greatest(1, 5, 3), least(1, 5, 3), greatest('a', 'b'), least('a', 'b')"},
    {"name": "scalar_null_args", "query": "SELECT abs(NULL), upper(NULL), substr(NULL, 1, 2), round(NULL), coalesce(NULL, upper(NULL))"},

    # --- VALUES ---
    {"name": "values_basic", "query": "VALUES (1, 'a'), (2, 'b'), (3, NULL)"},
    {"name": "values_mixed", "query": "VALUES (CAST(1 AS DOUBLE), 'x', true), (NULL, 'y', false)"},

    # --- DDL/DML ---
    {"name": "create_insert_select", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY a, b", "order_sensitive": True},
    {"name": "insert_column_list", "setup": ["CREATE TABLE t(a INT, b INT, c VARCHAR)", "INSERT INTO t (c, a) VALUES ('x', 1), ('y', 2)"], "query": "SELECT a, b, c FROM t ORDER BY a", "order_sensitive": True},
    {"name": "insert_omit_columns", "setup": ["CREATE TABLE t(a INT, b INT, c VARCHAR)", "INSERT INTO t (a) VALUES (3)"], "query": "SELECT * FROM t ORDER BY a", "order_sensitive": True},
    {"name": "create_table_as", "setup": ["CREATE TABLE t AS SELECT 1 AS a, 'x' AS b", "INSERT INTO t VALUES (2, 'y')"], "query": "SELECT * FROM t ORDER BY a", "order_sensitive": True},
    {"name": "create_if_not_exists", "setup": ["CREATE TABLE t(a INT)", "CREATE TABLE IF NOT EXISTS t(a INT)", "INSERT INTO t VALUES (5)"], "query": "SELECT * FROM t"},
    {"name": "drop_then_recreate", "setup": ["CREATE TABLE t(a INT)", "INSERT INTO t VALUES (1)", "DROP TABLE t", "CREATE TABLE t(b VARCHAR)", "INSERT INTO t VALUES ('ok')"], "query": "SELECT * FROM t"},
    {"name": "insert_select_from_table", "setup": ["CREATE TABLE s(a INT)", "INSERT INTO s VALUES (1),(2),(3)", "CREATE TABLE t(a INT)", "INSERT INTO t SELECT a * 10 FROM s WHERE a > 1"], "query": "SELECT * FROM t ORDER BY a", "order_sensitive": True},
    {"name": "quoted_identifiers", "setup": ['CREATE TABLE "MyT"("ColA" INTEGER, colb INTEGER)', 'INSERT INTO "MyT" VALUES (1, 2)'], "query": 'SELECT "COLA", colb FROM "MyT" ORDER BY 1', "order_sensitive": True},

    # --- WHERE / DISTINCT / ORDER BY / LIMIT ---
    {"name": "where_simple", "setup": T_NULLS, "query": "SELECT a, b FROM t WHERE a > 1 ORDER BY a, b", "order_sensitive": True},
    {"name": "where_and_or_precedence", "setup": T_NULLS, "query": "SELECT a FROM t WHERE a = 1 OR a = 3 AND b = 'x' ORDER BY a", "order_sensitive": True},
    {"name": "where_not_excludes_null", "setup": T_NULLS, "query": "SELECT a FROM t WHERE NOT (a > 2) ORDER BY a", "order_sensitive": True},
    {"name": "where_like_and_is_null", "setup": T_NULLS, "query": "SELECT a, b FROM t WHERE b LIKE '%x' OR b IS NULL ORDER BY a, b", "order_sensitive": True},
    # NOTE: queries must avoid rows where EVERY selected column is NULL — a
    # single-column NULL row prints as an empty CSV line, indistinguishable from
    # the blank line that separates result blocks. Add a non-NULL co-column instead.
    {"name": "distinct_with_nulls", "setup": T_NULLS, "query": "SELECT DISTINCT b, a FROM t ORDER BY b, a", "order_sensitive": True},
    {"name": "distinct_multi_col", "setup": DUP, "query": "SELECT DISTINCT a, s FROM d ORDER BY a, s", "order_sensitive": True},
    {"name": "order_by_alias", "setup": T_NULLS, "query": "SELECT a * 10 AS d, a FROM t ORDER BY d DESC, a", "order_sensitive": True},
    {"name": "order_by_ordinal", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY 2, 1", "order_sensitive": True},
    {"name": "order_by_expression", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY coalesce(a, 0) DESC, a", "order_sensitive": True},
    {"name": "order_nulls_default_asc", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY a, b", "order_sensitive": True},
    {"name": "order_nulls_default_desc", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY a DESC, b DESC", "order_sensitive": True},
    {"name": "order_nulls_first_explicit", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY a ASC NULLS FIRST, b", "order_sensitive": True},
    {"name": "order_nulls_last_explicit", "setup": T_NULLS, "query": "SELECT a, b FROM t ORDER BY a DESC NULLS LAST, b DESC", "order_sensitive": True},
    {"name": "order_two_keys", "setup": G_V, "query": "SELECT k, v FROM g ORDER BY k DESC, v ASC", "order_sensitive": True},
    {"name": "limit_offset", "setup": T_NULLS, "query": "SELECT a FROM t ORDER BY a LIMIT 2 OFFSET 1", "order_sensitive": True},
    {"name": "limit_only", "setup": T_NULLS, "query": "SELECT a FROM t ORDER BY a DESC LIMIT 3", "order_sensitive": True},
    {"name": "limit_zero_empty", "setup": T_NULLS, "query": "SELECT a FROM t LIMIT 0"},

    # --- aggregates ---
    {"name": "count_star_vs_count_col", "setup": G_V, "query": "SELECT count(*), count(v), count(k) FROM g"},
    {"name": "group_by_count", "setup": G_V, "query": "SELECT k, count(*) AS c, count(v) FROM g GROUP BY k ORDER BY k", "order_sensitive": True},
    {"name": "group_by_sum_avg_min_max", "setup": G_V, "query": "SELECT k, sum(v) AS s, avg(v) AS m, min(v), max(v) FROM g GROUP BY k ORDER BY k", "order_sensitive": True},
    {"name": "group_by_having_count", "setup": G_V, "query": "SELECT k, count(*) AS c FROM g GROUP BY k HAVING count(*) > 1 ORDER BY k", "order_sensitive": True},
    {"name": "group_by_having_sum", "setup": G_V, "query": "SELECT k, sum(v) AS s FROM g GROUP BY k HAVING sum(v) >= 5 ORDER BY s", "order_sensitive": True},
    {"name": "group_by_ordinal", "setup": G_V, "query": "SELECT k, count(*) FROM g GROUP BY 1 ORDER BY 1", "order_sensitive": True},
    {"name": "empty_table_aggregates", "setup": EMPTY, "query": "SELECT count(*), count(a), sum(a), avg(a), min(a), max(a), first(a) FROM e"},
    {"name": "empty_table_aggregates_double", "setup": EMPTY, "query": "SELECT sum(b), avg(b), count(b) FROM e"},
    {"name": "empty_table_group_by", "setup": EMPTY, "query": "SELECT a, count(*) FROM e GROUP BY a"},
    {"name": "sum_of_nulls_is_null", "setup": ALL_NULLS, "query": "SELECT count(*), count(a), sum(a), avg(a), min(a), max(a), first(a) FROM n"},
    {"name": "sum_of_nulls_double", "setup": ALL_NULLS, "query": "SELECT sum(b), avg(b) FROM n"},
    {"name": "first_ignores_nulls", "setup": NULL_THEN_VAL, "query": "SELECT first(x), min(x), max(x), count(x) FROM f"},
    {"name": "aggregate_distinct", "setup": G_V, "query": "SELECT count(DISTINCT v), sum(DISTINCT v), avg(DISTINCT v) FROM g"},
    {"name": "aggregate_distinct_dup", "setup": DUP, "query": "SELECT count(DISTINCT a), count(DISTINCT s), sum(DISTINCT a) FROM d"},
    {"name": "count_distinct_all_null", "setup": ALL_NULLS, "query": "SELECT count(DISTINCT a), sum(DISTINCT a) FROM n"},
    {"name": "aggregate_filter", "setup": G_V, "query": "SELECT count(*) FILTER (WHERE v > 1), sum(v) FILTER (WHERE v > 1), sum(v) FILTER (WHERE false), count(*) FILTER (WHERE k IS NULL) FROM g"},
    {"name": "aggregate_filter_group_by", "setup": G_V, "query": "SELECT k, sum(v) FILTER (WHERE v > 2) AS big FROM g GROUP BY k ORDER BY k", "order_sensitive": True},
    {"name": "aggregate_double_types", "setup": DOUBLES, "query": "SELECT sum(v), avg(v), min(v), max(v), count(v) FROM dv"},

    # --- joins ---
    {"name": "join_inner", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o JOIN customers c ON o.cid = c.id ORDER BY o.id", "order_sensitive": True},
    {"name": "join_left_null_padding", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o LEFT JOIN customers c ON o.cid = c.id ORDER BY o.id", "order_sensitive": True},
    {"name": "join_right_unmatched", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o RIGHT JOIN customers c ON o.cid = c.id ORDER BY c.name, o.id", "order_sensitive": True},
    {"name": "join_full_outer", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o FULL JOIN customers c ON o.cid = c.id ORDER BY o.id, c.name", "order_sensitive": True},
    {"name": "join_cross", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o CROSS JOIN customers c ORDER BY o.id, c.name", "order_sensitive": True},
    {"name": "join_comma_with_where", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o, customers c WHERE c.id = o.cid OR o.cid IS NULL ORDER BY o.id, c.name", "order_sensitive": True},
    {"name": "join_self", "setup": NUMS, "query": "SELECT l.x, r.x FROM nums l JOIN nums r ON r.x = l.x + 1 ORDER BY l.x", "order_sensitive": True},
    {"name": "join_left_on_extra_condition", "setup": ORDERS_CUST, "query": "SELECT o.id, c.name FROM orders o LEFT JOIN customers c ON o.cid = c.id AND c.id > 15 ORDER BY o.id", "order_sensitive": True},
    {"name": "join_full_null_keys", "setup": J_NULL_KEYS, "query": "SELECT j1.v1, j2.v2 FROM j1 FULL JOIN j2 ON j1.k = j2.k ORDER BY j1.v1, j2.v2", "order_sensitive": True},

    # --- CTEs ---
    {"name": "cte_basic", "setup": T_NULLS, "query": "WITH x AS (SELECT a FROM t WHERE a > 1) SELECT a FROM x ORDER BY a", "order_sensitive": True},
    {"name": "cte_chain", "setup": T_NULLS, "query": "WITH x AS (SELECT a FROM t WHERE a IS NOT NULL), y AS (SELECT a * 10 AS d FROM x) SELECT d FROM y ORDER BY d", "order_sensitive": True},
    {"name": "cte_referenced_twice", "setup": T_NULLS, "query": "WITH x AS (SELECT a FROM t WHERE a IS NOT NULL) SELECT l.a, r.a FROM x l JOIN x r ON r.a = l.a + 1 ORDER BY l.a, r.a", "order_sensitive": True},
    {"name": "cte_with_union", "setup": T_NULLS, "query": "WITH x AS (SELECT a FROM t WHERE a <= 2) SELECT a FROM x UNION SELECT a FROM x ORDER BY 1", "order_sensitive": True},

    # --- set operations ---
    {"name": "union_distinct_literals", "query": "SELECT 1 AS x UNION SELECT 2 UNION SELECT 1 ORDER BY x", "order_sensitive": True},
    {"name": "union_all_literals", "query": "SELECT 1 AS x UNION ALL SELECT 1 UNION ALL SELECT 2 ORDER BY x", "order_sensitive": True},
    {"name": "union_tables_distinct", "setup": T_NULLS, "query": "SELECT a FROM t WHERE a <= 2 UNION SELECT a FROM t WHERE a >= 2 ORDER BY 1", "order_sensitive": True},
    {"name": "union_all_tables", "setup": T_NULLS, "query": "SELECT a FROM t WHERE a <= 2 UNION ALL SELECT a FROM t WHERE a >= 2 ORDER BY 1", "order_sensitive": True},
    {"name": "intersect_tables", "setup": T_NULLS, "query": "SELECT a FROM t INTERSECT SELECT a FROM t WHERE a > 1 ORDER BY 1", "order_sensitive": True},
    {"name": "except_tables", "setup": T_NULLS, "query": "SELECT a, b FROM t EXCEPT SELECT a, b FROM t WHERE a > 1 ORDER BY 1, 2", "order_sensitive": True},
    {"name": "union_dedupes_null", "query": "SELECT NULL AS x, 'a' AS tag UNION SELECT NULL, 'a'"},
    {"name": "union_all_strings", "query": "SELECT 'a' AS s UNION ALL SELECT 'b' UNION ALL SELECT 'a' ORDER BY s", "order_sensitive": True},

    # --- misc traps ---
    {"name": "where_between_on_table", "setup": T_NULLS, "query": "SELECT a FROM t WHERE a BETWEEN 2 AND 3 ORDER BY a", "order_sensitive": True},
    {"name": "where_in_on_table", "setup": T_NULLS, "query": "SELECT a FROM t WHERE a IN (1, 3, NULL) ORDER BY a", "order_sensitive": True},
    {"name": "where_not_in_null_trap", "setup": T_NULLS, "query": "SELECT a FROM t WHERE a NOT IN (1, 2) ORDER BY a", "order_sensitive": True},
    {"name": "select_star_order", "setup": T_NULLS, "query": "SELECT * FROM t ORDER BY a, b", "order_sensitive": True},

    # --- temporal / numeric coercion ---
    {"name": "date_timestamp_compare", "query": "SELECT DATE '2020-01-01' = TIMESTAMP '2020-01-01 00:00:00', DATE '2020-01-01' < TIMESTAMP '2020-01-02 00:00:00', TIMESTAMP '2020-01-01 00:00:00' = DATE '2020-01-01', DATE '2020-01-01' IN (TIMESTAMP '2020-01-01 00:00:00')"},
    {"name": "date_string_compare", "query": "SELECT DATE '2020-01-01' = '2020-01-01', '2020-01-02' > DATE '2020-01-01', TIMESTAMP '2020-01-01 00:00:00' = '2020-01-01', TIME '12:00:00' = '12:00:00'"},
    {"name": "date_arithmetic", "query": "SELECT DATE '2020-01-01' + 3, 3 + DATE '2020-01-01', DATE '2020-01-03' - 2, DATE '2020-01-03' - DATE '2020-01-01', DATE '2020-01-01' - DATE '2020-01-02'"},
    {"name": "temporal_casts", "query": "SELECT CAST(DATE '2020-01-01' AS TIMESTAMP), CAST(TIMESTAMP '2020-01-01 12:30:45' AS DATE), CAST(TIMESTAMP '2020-01-01 12:30:45' AS TIME), CAST(DATE '2020-01-01' AS VARCHAR), CAST(TIMESTAMP '2020-01-01 12:30:45' AS VARCHAR), CAST(TIME '12:34:56.12' AS VARCHAR)"},
    {"name": "text_to_temporal_casts", "query": "SELECT CAST('2020-01-01 10:20:30' AS DATE), CAST('2020-01-01' AS TIMESTAMP), CAST('2020-01-01T10:20:30' AS TIMESTAMP), CAST('10:20:30' AS TIME), CAST('2020-01-01 10:20:30.123456' AS TIMESTAMP) = TIMESTAMP '2020-01-01 10:20:30.123456'"},
    {"name": "try_cast_invalid_temporal", "query": "SELECT TRY_CAST('2020-02-30' AS DATE), TRY_CAST('2021-02-29' AS DATE), TRY_CAST('2020-13-01' AS DATE), TRY_CAST('nope' AS TIMESTAMP), TRY_CAST('2020-02-29' AS DATE)"},
    {"name": "case_coalesce_date_timestamp", "query": "SELECT CASE WHEN true THEN DATE '2020-01-01' ELSE TIMESTAMP '2020-01-02 00:00:00' END, COALESCE(DATE '2020-01-01', TIMESTAMP '2020-01-02 00:00:00'), CASE WHEN false THEN DATE '2020-01-01' ELSE '2020-01-02' END"},
    {"name": "values_date_timestamp", "query": "VALUES (DATE '2020-01-01'), (TIMESTAMP '2020-01-02 00:00:00')"},
    {"name": "numeric_string_compare", "query": "SELECT 1 = '1', 1 = '1.0', 1 = CAST('1.5' AS INTEGER), 1.5 = '1.5', 1 IN ('1', '2'), 2 IN ('1', '2'), 1 BETWEEN '0' AND '2', '1' BETWEEN 0 AND 2"},
    {"name": "integer_width_compare", "query": "SELECT CAST(-1 AS INTEGER) < CAST(1 AS UINTEGER), CAST(-1 AS INTEGER) < CAST(1 AS UBIGINT), CAST(-1 AS BIGINT) < CAST(1 AS UBIGINT), CAST(-1 AS SMALLINT) < CAST(1 AS UTINYINT), CAST(1 AS INTEGER) = CAST(1 AS BIGINT)"},
    {"name": "integer_width_arithmetic", "query": "SELECT CAST(1 AS SMALLINT) + CAST(1 AS UTINYINT), CAST(-1 AS BIGINT) + CAST(1 AS UINTEGER), CAST(1 AS TINYINT) + CAST(1 AS INTEGER)"},
    {"name": "join_date_timestamp_coerce", "setup": ["CREATE TABLE d(dt DATE, v INTEGER)", "INSERT INTO d VALUES (DATE '2020-01-01', 1), (DATE '2020-01-02', 2)", "CREATE TABLE ts(ts TIMESTAMP, w INTEGER)", "INSERT INTO ts VALUES (TIMESTAMP '2020-01-01 00:00:00', 10), (TIMESTAMP '2020-01-03 00:00:00', 30)"], "query": "SELECT d.v, ts.w FROM d JOIN ts ON d.dt = ts.ts ORDER BY d.v", "order_sensitive": True},
    {"name": "where_date_timestamp_column", "setup": ["CREATE TABLE dw(dt DATE, tag VARCHAR)", "INSERT INTO dw VALUES (DATE '2020-01-01', 'a'), (DATE '2020-06-15', 'b'), (DATE '2021-01-01', 'c')"], "query": "SELECT tag FROM dw WHERE dt >= TIMESTAMP '2020-01-01 00:00:00' AND dt < DATE '2021-01-01' ORDER BY tag", "order_sensitive": True},
    {"name": "where_date_varchar_column", "setup": ["CREATE TABLE dv(d DATE, s VARCHAR)", "INSERT INTO dv VALUES (DATE '2020-01-01', '2020-01-01'), (DATE '2020-01-02', '2020-01-03')"], "query": "SELECT d FROM dv WHERE d = s", "order_sensitive": True},
    {"name": "ordinality_range", "query": "SELECT * FROM range(3) WITH ORDINALITY"},
    {"name": "ordinality_range_alias", "query": "SELECT * FROM range(3) WITH ORDINALITY t(a, n)"},
    {"name": "cte_column_alias", "query": "WITH c(x) AS (SELECT 1, 2) SELECT * FROM c"},
    {"name": "cte_duplicate_column_alias", "query": "WITH c(x, x) AS (SELECT 1, 2) SELECT * FROM c"},
    {"name": "cte_duplicate_column_alias_ref", "query": "WITH c(x, x) AS (SELECT 1, 2) SELECT x, x_1 FROM c ORDER BY x"},
    {"name": "cte_duplicate_column_alias_three", "query": "WITH c(x, x, x) AS (SELECT 1, 2, 3) SELECT x_2 FROM c"},
    {"name": "cte_duplicate_column_alias_casing", "query": "WITH c(X, x) AS (SELECT 1, 2) SELECT x_1 FROM c"},
    {"name": "select_alias_keyword_lateral", "query": "SELECT 1 AS lateral"},
    {"name": "select_alias_keyword_from", "query": "SELECT 1 AS from"},
    {"name": "select_alias_keyword_end_quoted", "query": "SELECT 1 AS \"end\""},
    {"name": "table_alias_as_over", "query": "SELECT x FROM (SELECT 1 AS x) AS over"},
]
