"""P3-D typed hash aggregate golden cases vs DuckDB 2.0.1.

Covers grouped aggregates with mixed/NULL/float keys (NaN, -0.0, decimal
scale, temporal, bool, UTF-8 text), product-sum aggregates, empty input,
ungrouped aggregates, expression keys and the DISTINCT/FILTER/ordered
fallback paths. Results are values-only and ORDER BY makes them deterministic.
"""

CASES = [
    {"name": "p3d_int_keys_null_grouped",
     "setup": [
         "CREATE TABLE t(k INTEGER, v INTEGER)",
         "INSERT INTO t VALUES (1, 10), (2, 20), (1, 30), (NULL, 40), (3, NULL), (2, 5)",
     ],
     "query": "SELECT k, count(*), count(v), sum(v), min(v), max(v) FROM t GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "int group keys with NULL key and NULL values"},

    {"name": "p3d_uint_keys_grouped",
     "setup": [
         "CREATE TABLE u(k UBIGINT, v INTEGER)",
         "INSERT INTO u VALUES (18446744073709551615, 1), (0, 2), "
         "(18446744073709551615, 3), (NULL, 4), (9223372036854775808, 5)",
     ],
     "query": "SELECT k, count(*), sum(v), min(v), max(v) FROM u GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "UBIGINT keys above i64::MAX and NULL"},

    {"name": "p3d_double_nan_zero_grouped",
     "setup": [
         "CREATE TABLE d(k DOUBLE, v INTEGER)",
         "INSERT INTO d VALUES (0.0, 1), (-0.0, 2), ('nan'::DOUBLE, 4), "
         "('nan'::DOUBLE, 8), (1.5, 16), (NULL, 32), (1.5, 64), ('-inf'::DOUBLE, 128)",
     ],
     "query": "SELECT k, count(*), sum(v), min(v), max(v) FROM d GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "0.0/-0.0 coalesce, all NaNs group together"},

    {"name": "p3d_decimal_scale_grouped",
     "setup": [
         "CREATE TABLE dec(k DECIMAL(10,2), v INTEGER)",
         "INSERT INTO dec VALUES (1.25, 1), (-1.25, 2), (1.25, 3), "
         "(0.00, 4), (NULL, 5), (99999999.99, 6)",
     ],
     "query": "SELECT k, count(*), sum(v), sum(k) FROM dec GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "decimal keys keep scale and SUM(decimal) stays DECIMAL(38,2)"},

    {"name": "p3d_temporal_bool_keys_grouped",
     "setup": [
         "CREATE TABLE tb(d DATE, t TIMESTAMP, b BOOLEAN, v INTEGER)",
         "INSERT INTO tb VALUES "
         "(DATE '2024-01-01', TIMESTAMP '2024-01-01 00:00:00', true, 1), "
         "(DATE '2024-01-01', TIMESTAMP '2024-01-01 00:00:00', false, 2), "
         "(DATE '2024-01-02', TIMESTAMP '2024-01-01 00:00:00', true, 3), "
         "(NULL, TIMESTAMP '2024-01-01 00:00:00', NULL, 4), "
         "(DATE '2024-01-01', NULL, true, 5)",
     ],
     "query": "SELECT d, t, b, count(*), sum(v) FROM tb GROUP BY d, t, b "
              "ORDER BY d NULLS LAST, t NULLS LAST, b NULLS LAST",
     "order_sensitive": True,
     "note": "DATE/TIMESTAMP/BOOLEAN typed keys with NULLs"},

    {"name": "p3d_varchar_utf8_null_grouped",
     "setup": [
         "CREATE TABLE s(k VARCHAR, v INTEGER)",
         "INSERT INTO s VALUES ('a', 1), ('é', 2), ('a', 3), ('empty', 4), "
         "('é', 5), (NULL, 6), ('Ωmega', 7), (NULL, 8)",
     ],
     "query": "SELECT k, count(*), sum(v), min(v), max(v) FROM s GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "UTF-8 text keys with empty string and NULL keys"},

    {"name": "p3d_mixed_keys_null_float_grouped",
     "setup": [
         "CREATE TABLE m(a INTEGER, b VARCHAR, c DOUBLE, v INTEGER)",
         "INSERT INTO m VALUES "
         "(1, 'x', 0.0, 1), (1, 'x', -0.0, 2), (1, 'y', 'nan'::DOUBLE, 3), "
         "(NULL, 'x', 2.5, 4), (1, NULL, 'nan'::DOUBLE, 5), "
         "(1, 'x', 1.0, 6), (NULL, 'x', 2.5, 7), (2, 'z', NULL, 8)",
     ],
     "query": "SELECT a, b, c, count(*), sum(v), min(v), max(v) FROM m "
              "GROUP BY a, b, c ORDER BY a NULLS LAST, b NULLS LAST, c NULLS LAST",
     "order_sensitive": True,
     "note": "mixed int/text/nullable/float keys with NaN and -0.0"},

    {"name": "p3d_empty_grouped",
     "setup": ["CREATE TABLE e(k INTEGER, v INTEGER)"],
     "query": "SELECT k, count(*), sum(v), min(v), max(v) FROM e GROUP BY k ORDER BY k",
     "order_sensitive": True,
     "note": "empty input with GROUP BY yields zero rows"},

    {"name": "p3d_empty_ungrouped",
     "setup": ["CREATE TABLE e(k INTEGER, v INTEGER)"],
     "query": "SELECT count(*), count(v), sum(v), min(v), max(v) FROM e",
     "note": "empty input with no GROUP BY yields one aggregate row"},

    {"name": "p3d_ungrouped_aggregates",
     "setup": [
         "CREATE TABLE t(k INTEGER, v INTEGER)",
         "INSERT INTO t VALUES (1, 10), (2, NULL), (3, 30), (4, 5)",
     ],
     "query": "SELECT count(*), count(v), sum(v), min(v), max(v), avg(v) FROM t",
     "note": "ungrouped typed fast path with NULL values"},

    {"name": "p3d_distinct_filter_grouped",
     "setup": [
         "CREATE TABLE f(k INTEGER, v INTEGER)",
         "INSERT INTO f VALUES (1, 5), (1, 5), (1, -3), (2, 7), (2, NULL), (2, 2), (NULL, 4)",
     ],
     "query": "SELECT k, sum(DISTINCT v), count(DISTINCT v), "
              "sum(v) FILTER (WHERE v > 0), count(*) FILTER (WHERE v IS NULL) "
              "FROM f GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "DISTINCT and FILTER per-row fallback inside grouped aggregates"},

    {"name": "p3d_ordered_string_agg_grouped",
     "setup": [
         "CREATE TABLE o(k INTEGER, x VARCHAR, y INTEGER)",
         "INSERT INTO o VALUES (1, 'b', 2), (1, 'a', 3), (1, 'c', 1), "
         "(2, 'z', 9), (2, 'm', 4), (NULL, 'n', 5)",
     ],
     "query": "SELECT k, string_agg(x, ',' ORDER BY y DESC), "
              "string_agg(x, ',' ORDER BY y) FROM o GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "ordered aggregate fallback sorts per chunk/input order"},

    {"name": "p3d_arg_min_arg_max_grouped",
     "setup": [
         "CREATE TABLE a(k INTEGER, v VARCHAR, ord INTEGER)",
         "INSERT INTO a VALUES (1, 'x', 3), (1, 'y', 1), (1, 'z', 2), "
         "(2, 'p', 5), (2, 'q', NULL), (2, 'r', 4)",
     ],
     "query": "SELECT k, arg_min(v, ord), arg_max(v, ord) FROM a GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "two-argument step_pair fallback inside grouped aggregates"},

    {"name": "p3d_group_by_product_sum",
     "setup": [
         "CREATE TABLE q(flag VARCHAR, status VARCHAR, price DOUBLE, disc DOUBLE)",
         "INSERT INTO q VALUES ('A','O',10.0,0.05), ('A','O',20.0,0.07), "
         "('N','F',30.0,0.06), ('N','F',40.0,0.05), ('R','O',50.0,0.07), "
         "('A','F',60.0,0.05), ('R','O',70.0,0.06)",
     ],
     "query": "SELECT flag, status, sum(price * disc), count(*) FROM q "
              "GROUP BY flag, status ORDER BY flag, status",
     "order_sensitive": True,
     "note": "2-key string group-by with product vector summed (q6 shape)"},

    {"name": "p3d_group_by_expr_key",
     "setup": [
         "CREATE TABLE t(k INTEGER, v INTEGER)",
         "INSERT INTO t VALUES (1, 10), (2, 20), (3, 30), (4, 40), (NULL, 50)",
     ],
     "query": "SELECT k % 2 AS p, count(*), sum(v) FROM t GROUP BY k % 2 ORDER BY p NULLS LAST",
     "order_sensitive": True,
     "note": "complex group expression projected then typed-hashed"},

    {"name": "p3d_bool_sum_grouped",
     "setup": [
         "CREATE TABLE b(k INTEGER, flag BOOLEAN)",
         "INSERT INTO b VALUES (1, true), (1, false), (1, NULL), (2, true), (2, true)",
     ],
     "query": "SELECT k, sum(flag), min(flag), max(flag), count(flag) FROM b GROUP BY k ORDER BY k",
     "order_sensitive": True,
     "note": "vector sum over BOOLEAN promotes to HUGEINT like DuckDB"},
]
