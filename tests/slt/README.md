# Vendored DuckDB sqllogictest subset

Source: https://github.com/duckdb/duckdb tree `test/sql/**` at tag `v2.0.1`
(commit `8d78114e90a53823803660bf821f6073ac87da8c`, DuckDB 2.0.1).

Paths under `tests/slt/` map 1:1 to `test/sql/` in that tree.
Curated for a single-connection, in-memory, non-extension engine: no
extension `require`s, no EXPLAIN-plan-text assertions, no multi-connection
(`con1`/`con2`) files.

Files (49 total, 16 shards): see `docs/v20-p0-slt.md` for the shard table.

- `aggregate/aggregates/test_aggregate_types.test`
- `aggregate/aggregates/test_count_star.test`
- `aggregate/aggregates/test_minmax.test`
- `aggregate/aggregates/test_simple_filter.test`
- `aggregate/group/test_group_null.test`
- `cast/test_exponent_in_cast.test`
- `cast/test_try_cast.test`
- `create/create_as.test`
- `create/create_or_replace.test`
- `create/create_table_as_duplicate_names.test`
- `cte/test_bug_922.test`
- `cte/test_cte.test`
- `cte/test_cte_in_cte.test`
- `delete/test_delete.test`
- `filter/between_nested_exponential.test`
- `filter/test_columns_filter.test`
- `filter/test_constant_comparisons.test`
- `filter/test_illegal_filters.test`
- `filter/test_like_null.test`
- `insert/test_insert.test`
- `insert/test_insert_invalid.test`
- `insert/test_insert_query.test`
- `insert/test_insert_type.test`
- `join/cross_product/test_cross_product.test`
- `join/inner/test_join.test`
- `join/inner/test_join_duplicates.test`
- `join/semianti/test_simple_anti_join.test`
- `limit/limit_exceeds_child_cardinality.test`
- `limit/test_preserve_insertion_order.test`
- `order/negative_offset.test`
- `order/test_order_by.test`
- `order/test_order_by_exceptions.test`
- `select/test_multi_column_reference.test`
- `select/test_positional_reference.test`
- `select/test_projection_names.test`
- `select/test_select_empty_table.test`
- `setops/test_except.test`
- `setops/test_setops.test`
- `setops/test_union_order.test`
- `setops/value_union.test`
- `subquery/any_all/test_simple_not_in.test`
- `subquery/exists/test_scalar_exists.test`
- `subquery/scalar/coalesce_subquery.test`
- `subquery/table/test_aliasing.test`
- `types/nested/array/array_simple.test`
- `update/test_update_from.test`
- `update/test_update_same_string_value.test`
- `window/test_basic_window.test`
- `window/test_window_clause.test`
