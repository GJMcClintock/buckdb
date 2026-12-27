"""P3-I parallel aggregate golden cases vs DuckDB 2.0.1.

All queries read the 4-row-group fixture tests/fixtures/p3/i_multi_rg.parquet so
the parallel morsel path (threads>1, default 8) is exercised. Run the same cases
with BLOODDUCK_THREADS=1/2/4/8 to check the thread matrix is serial-equivalent.
"""
from __future__ import annotations

P = "tests/fixtures/p3/i_multi_rg.parquet"

CASES = [
    {"name": "p3i_group_by_int_keys",
     "setup": [],
     "query": f"SELECT k, count(*), count(v), sum(v), min(v), max(v), avg(v) "
              f"FROM read_parquet('{P}') GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "multi-row-group grouped aggregate, int key with NULL group"},

    {"name": "p3i_group_by_string_keys",
     "setup": [],
     "query": f"SELECT s, count(*), sum(v), min(v), max(v), avg(v) "
              f"FROM read_parquet('{P}') WHERE s <> '' "
              f"GROUP BY s ORDER BY s NULLS LAST",
     "order_sensitive": True,
     "note": "string group key incl. UTF-8 (empty/NULL skipped: CSV prints both blank)"},

    {"name": "p3i_ungrouped_aggregates",
     "setup": [],
     "query": f"SELECT count(*), count(v), sum(v), min(v), max(v), avg(v) "
              f"FROM read_parquet('{P}')",
     "note": "ungrouped aggregate merged across morsels"},

    {"name": "p3i_statistical_aggregates",
     "setup": [],
     "query": f"SELECT k, stddev_samp(v), stddev_pop(v), variance(v), "
              f"var_pop(v), median(v) FROM read_parquet('{P}') "
              f"GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "Welford/Chan partial merge and median buffer merge across morsels"},

    {"name": "p3i_statistical_ungrouped",
     "setup": [],
     "query": f"SELECT stddev_samp(v), var_pop(v), median(d), count(v) "
              f"FROM read_parquet('{P}')",
     "note": "ungrouped statistical + median combine with NULLs"},

    {"name": "p3i_filter_project_group_by",
     "setup": [],
     "query": f"SELECT k, s, count(*), sum(v) FROM read_parquet('{P}') "
              f"WHERE v IS NOT NULL AND k >= 0 AND s <> '' GROUP BY 1, 2 "
              f"ORDER BY 1 NULLS LAST, 2 NULLS LAST",
     "order_sensitive": True,
     "note": "scan -> filter -> aggregate across row groups"},

    {"name": "p3i_group_expr_and_product_sum",
     "setup": [],
     "query": f"SELECT abs(k) % 3 AS g, sum(d * v) AS p, count(*) "
              f"FROM read_parquet('{P}') WHERE d IS NOT NULL AND v IS NOT NULL "
              f"GROUP BY 1 ORDER BY 1 NULLS LAST",
     "order_sensitive": True,
     "note": "expression group key and double product-sum partial merge"},

    {"name": "p3i_limit_without_order_preserves_serial_order",
     "setup": [],
     "query": f"SELECT s, count(*), sum(v) FROM read_parquet('{P}') "
              f"WHERE s <> '' GROUP BY s ORDER BY s NULLS LAST LIMIT 4",
     "order_sensitive": True,
     "note": "ordered group-by + LIMIT stays stable (unordered pio check is in parallel_tests)"},

    {"name": "p3i_filter_aggregate",
     "setup": [],
     "query": f"SELECT count(*) FILTER (WHERE v > 0) AS pos, "
              f"count(*) FILTER (WHERE v IS NULL) AS nulls, "
              f"sum(v) FILTER (WHERE k > 0) AS s "
              f"FROM read_parquet('{P}')",
     "note": "FILTER clauses inside combinable aggregates"},

    {"name": "p3i_ordered_aggregate_serial_fallback",
     "setup": [],
     "query": f"SELECT k, string_agg(s, ',' ORDER BY id) "
              f"FROM read_parquet('{P}') GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "ordered aggregate excluded from parallel path"},

    {"name": "p3i_distinct_aggregate_serial_fallback",
     "setup": [],
     "query": f"SELECT k, sum(DISTINCT v), count(DISTINCT v) "
              f"FROM read_parquet('{P}') GROUP BY k ORDER BY k NULLS LAST",
     "order_sensitive": True,
     "note": "DISTINCT aggregate stays serial"},

    {"name": "p3i_empty_selection_grouped",
     "setup": [],
     "query": f"SELECT k, count(*), sum(v) FROM read_parquet('{P}') "
              f"WHERE v > 1000000 GROUP BY k ORDER BY k",
     "order_sensitive": True,
     "note": "empty input with GROUP BY yields no rows"},

    {"name": "p3i_empty_selection_ungrouped",
     "setup": [],
     "query": f"SELECT count(*), count(v), sum(v), min(v), max(v) "
              f"FROM read_parquet('{P}') WHERE v > 1000000",
     "note": "empty input ungrouped yields one row with count 0"},

    {"name": "p3i_limit_parquet_unchanged",
     "setup": [],
     "query": f"SELECT id, k FROM read_parquet('{P}') LIMIT 5",
     "order_sensitive": True,
     "note": "streaming LIMIT path unchanged by P3-I"},

    {"name": "p3i_single_row_group_fallback",
     "setup": [],
     "query": "SELECT id, count(*), sum(id) FROM read_parquet('tests/fixtures/typed.parquet') GROUP BY id ORDER BY id",
     "order_sensitive": True,
     "note": "single-row-group Parquet falls back to serial"},

    {"name": "p3i_range_step_i64_min_range",
     "setup": [],
     "query": "SELECT * FROM range(5, -9223372036854775808, -9223372036854775808) t(i)",
     "order_sensitive": True,
     "note": "step i64.MIN advances one checked add before the range ends"},

    {"name": "p3i_range_step_i64_min_generate_series",
     "setup": [],
     "query": "SELECT * FROM generate_series(0, -9223372036854775808, -9223372036854775808) t(i)",
     "order_sensitive": True,
     "note": "inclusive generate_series lands on i64.MIN as second row"},

    {"name": "p3i_range_step_i64_min_cross_boundary",
     "setup": [],
     "query": "SELECT * FROM generate_series(9223372036854775807, -1, -9223372036854775808) t(i)",
     "order_sensitive": True,
     "note": "step i64.MIN wraps across zero to -1"},

    {"name": "p3i_range_step_i64_min_aggregate",
     "setup": [],
     "query": "SELECT count(*), sum(i), min(i), max(i) FROM range(5, -9223372036854775808, -9223372036854775808) t(i)",
     "note": "vectorized chunk marks only emitted rows valid (no bounds trap)"},

    {"name": "p3i_range_step_i64_min_streaming_limit",
     "setup": [],
     "query": "SELECT i FROM generate_series(0, -9223372036854775808, -9223372036854775808) t(i) LIMIT 5",
     "order_sensitive": True,
     "note": "streaming range chunk emits exactly emitted rows, no blank row"},
]
