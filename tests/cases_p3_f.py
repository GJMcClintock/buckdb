"""P3-F optimizer differential cases vs DuckDB 2.0.1.

Optimizer-on execution checks: derived filters, Unicode identifiers, filter
cardinality-driven reorder, and ANALYZE no-op preservation.
"""

CASES = [
    {"name": "p3f_unicode_join_repro",
     "setup": [
         'CREATE TABLE "tà"(k BIGINT, j BIGINT)',
         'INSERT INTO "tà" SELECT range + 1, 100 FROM range(10)',
         'CREATE TABLE "tá"(j BIGINT, k BIGINT)',
         'INSERT INTO "tá" SELECT 200, range + 5 FROM range(11)',
     ],
     "query": 'SELECT count(*) AS n, sum("tà".k) AS s1, sum("tá".k) AS s2 '
              'FROM "tà" JOIN "tá" ON "tà".k = "tá".k',
     "note": "non-ASCII table names must not collapse stats keys or derived bounds"},

    {"name": "p3f_unicode_derived_filter_values",
     "setup": [
         'CREATE TABLE "Ωmega"(k BIGINT, v BIGINT)',
         'INSERT INTO "Ωmega" SELECT range + 1, 1000 + range + 1 FROM range(20)',
         'CREATE TABLE "ßeta"(v BIGINT, k BIGINT)',
         'INSERT INTO "ßeta" SELECT 2000 + range + 8, range + 8 FROM range(25)',
     ],
     "query": 'SELECT count(*) AS n, sum("Ωmega".k) AS s1, sum("ßeta".k) AS s2 '
              'FROM "Ωmega" JOIN "ßeta" ON "Ωmega".k = "ßeta".k',
     "note": "UTF-8 identifiers plus overlapping derived min/max filters"},

    {"name": "p3f_derived_filter_join_values",
     "setup": [
         "CREATE TABLE big AS SELECT i AS i, i % 100 AS k FROM range(5000) t(i)",
         "CREATE TABLE small AS SELECT i AS i, i % 100 AS k FROM range(50) t(i)",
     ],
     "query": "SELECT count(*) AS n, sum(big.k) AS s FROM small JOIN big ON big.k = small.k",
     "note": "derived filter k <= 49 must preserve rows"},

    {"name": "p3f_filtered_leaf_join_order",
     "setup": [
         "CREATE TABLE big AS SELECT i AS i, i % 100 AS k FROM range(5000) t(i)",
         "CREATE TABLE small AS SELECT i AS i, i % 100 AS k FROM range(50) t(i)",
     ],
     "query": "SELECT count(*) AS n, sum(b.k) AS s "
              "FROM (SELECT * FROM big WHERE i = 25) b JOIN small s ON b.k = s.k",
     "note": "filtered leaf cardinality drives join order"},

    {"name": "p3f_range_equality_filter_values",
     "setup": [
         "CREATE TABLE big AS SELECT i AS i, i % 100 AS k FROM range(5000) t(i)",
     ],
     "query": "SELECT (SELECT count(*) FROM big WHERE k > 50) AS gt, "
              "(SELECT count(*) FROM big WHERE k = 50) AS eq, "
              "(SELECT count(*) FROM big WHERE k > 50 AND k < 40) AS empty_band",
     "note": "range/equality filters with contradictory bounds"},

    {"name": "p3f_analyze_preserves_tables",
     "setup": [
         "CREATE TABLE t(a INT)",
         "INSERT INTO t VALUES (1), (2), (3)",
         'CREATE TABLE "__bd_analyze_noop__"(x INT)',
         'INSERT INTO "__bd_analyze_noop__" VALUES (9)',
         "ANALYZE",
         "ANALYZE t",
         "ANALYZE __bd_analyze_noop__",
     ],
     "query": "SELECT (SELECT count(*) FROM t) AS t_n, "
              '(SELECT count(*) FROM "__bd_analyze_noop__") AS noop_n',
     "note": "ANALYZE must not drop a table literally named __bd_analyze_noop__"},

    {"name": "p3f_analyze_missing_table_error",
     "setup": [],
     "query": "ANALYZE nonexistent",
     "expect_error": "Table with name nonexistent does not exist",
     "note": "oracle Catalog Error on unknown ANALYZE target"},

    {"name": "p3f_analyze_view_error",
     "setup": [
         "CREATE TABLE t(a INT)",
         "CREATE VIEW v AS SELECT * FROM t",
     ],
     "query": "ANALYZE v",
     "expect_error": "Can only vacuum or analyze base tables",
     "note": "oracle Binder Error for ANALYZE on a view"},
]
