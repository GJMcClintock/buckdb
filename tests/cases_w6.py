"""Wave W6 aggregate + window golden cases (DuckDB 2.0.1 oracle).

Conventions:
- LIST/MAP results are wrapped with to_json() so oracle python repr and our CSV
  text compare as the same string.
- No mode ties, no unordered DISTINCT aggregates, no list-q quantiles: oracle
  ties and unimplemented list-q forms are not deterministic/available.
- `nth_value` null treatment goes after the last argument (2.0.1 grammar):
  `nth_value(x, 2 IGNORE NULLS)`.
"""

CASES = [
    # ---------------- basic / aliases (W6-A) --------------------------------
    {"name": "w6_any_value_skips_null",
     "query": "SELECT any_value(x) AS a, typeof(any_value(x)) AS t, "
              "(SELECT any_value(y) FROM (VALUES (NULL),(NULL)) t2(y)) IS NULL AS all_null "
              "FROM (VALUES (NULL),(5),(7)) t(x)",
     "note": "any_value returns first non-NULL; all-NULL group is NULL"},
    {"name": "w6_any_value_decimal_type",
     "query": "SELECT any_value(x) AS a, typeof(any_value(x)) AS t "
              "FROM (VALUES (CAST(1.25 AS DECIMAL(10,2))),(CAST(2.50 AS DECIMAL(10,2)))) t(x)",
     "note": "any_value DECIMAL passthrough type"},
    {"name": "w6_arbitrary_includes_null",
     "query": "SELECT (SELECT arbitrary(x) FROM (VALUES (NULL),(2)) t(x)) AS a, "
              "(SELECT arbitrary(x) FROM (VALUES (NULL),(2)) t(x)) IS NULL AS n, "
              "(SELECT arbitrary(x) FROM (VALUES ('abc'),('abc')) t(x)) AS s, "
              "(SELECT typeof(arbitrary(x)) FROM (VALUES ('abc'),('abc')) t(x)) AS t",
     "note": "arbitrary keeps NULL unlike any_value; varchar passthrough"},
    {"name": "w6_last_ignores_nulls",
     "query": "SELECT first(x) AS f, last(x) AS l, "
              "(SELECT last(y) FROM (VALUES (NULL),(NULL)) t2(y)) IS NULL AS all_null "
              "FROM (VALUES (1),(NULL),(3)) t(x)",
     "note": "first includes NULL, last skips NULLs"},
    {"name": "w6_arg_max_min_null",
     "query": "SELECT arg_max_null(x, y) AS a, arg_max_null(x, y) IS NULL AS an, "
              "arg_min_null(x, y) AS b, arg_min_null(x, y) IS NULL AS bn "
              "FROM (VALUES ('a',1),('b',NULL),('c',3)) t(x,y)",
     "note": "arg_max_null/arg_min_null keep NULL keys in play"},
    {"name": "w6_arg_max_min_nulls_last",
     "query": "SELECT arg_max_nulls_last(x, y) AS a, arg_min_nulls_last(x, y) AS b "
              "FROM (VALUES ('a',1),('b',NULL),('c',3)) t(x,y)",
     "note": "nulls-last arg variants pick non-NULL keys"},
    {"name": "w6_argmax_argmin_alias",
     "query": "SELECT argmax(x, y) AS a, argmax(x, y) IS NULL AS an, "
              "argmin(x, y) AS b, argmin(x, y) IS NULL AS bn "
              "FROM (VALUES ('a',1),('b',NULL),('c',3)) t(x,y)",
     "note": "argmax/argmin aliases of arg_max/arg_min"},
    {"name": "w6_max_by_min_by",
     "query": "SELECT max_by(x, y) AS a, min_by(x, y) AS b, "
              "typeof(max_by(x, y)) AS t1, typeof(min_by(x, y)) AS t2 "
              "FROM (VALUES ('a',1),('b',3),('c',2)) t(x,y)",
     "note": "max_by/min_by return arg of extreme key"},
    {"name": "w6_max_by_null_key",
     "query": "SELECT max_by(x, y) AS a, min_by(x, y) AS b "
              "FROM (VALUES ('a',1),('b',NULL),('c',3)) t(x,y)",
     "note": "NULL keys ignored by max_by/min_by"},
    {"name": "w6_decimal_average",
     "query": "SELECT decimal_average(x) AS a, typeof(decimal_average(x)) AS t, "
              "(SELECT decimal_average(x) FROM (VALUES (CAST(1.00 AS DECIMAL(10,2))),(CAST(1.01 AS DECIMAL(10,2)))) t2(x)) AS half_even, "
              "(SELECT decimal_average(x) FROM (VALUES (CAST(1.0 AS DECIMAL(5,1))),(CAST(2.0 AS DECIMAL(5,1))),(CAST(2.0 AS DECIMAL(5,1))),(CAST(2.0 AS DECIMAL(5,1)))) t3(x)) AS banker "
              "FROM (VALUES (CAST(1.25 AS DECIMAL(10,2))),(CAST(2.50 AS DECIMAL(10,2)))) t(x)",
     "note": "decimal_average keeps width/scale, banker's rounding"},
    {"name": "w6_fsum_favg",
     "query": "SELECT fsum(x) AS a, favg(x) AS b, typeof(fsum(x)) AS t1, typeof(favg(x)) AS t2 "
              "FROM (VALUES (0.1),(0.2)) t(x)",
     "note": "Kahan float sum/avg of 0.1,0.2"},
    {"name": "w6_product",
     "query": "SELECT product(x) AS a, typeof(product(x)) AS t, "
              "(SELECT product(x) FROM (VALUES (2),(3)) t2(x)) AS ints "
              "FROM (VALUES (CAST(2.5 AS DECIMAL(5,1))),(CAST(3 AS DECIMAL(5,1)))) t(x)",
     "note": "product always DOUBLE"},
    {"name": "w6_countif",
     "query": "SELECT countif(x > 1) AS a, typeof(countif(x > 1)) AS t "
              "FROM (VALUES (1),(2),(3)) t(x)",
     "note": "countif alias returns HUGEINT"},
    {"name": "w6_mean",
     "query": "SELECT mean(x) AS a, typeof(mean(x)) AS t, "
              "(SELECT mean(x) FROM (VALUES (CAST(1.5 AS DECIMAL(10,2))),(CAST(2.5 AS DECIMAL(10,2)))) t2(x)) AS dec_mean "
              "FROM (VALUES (1),(2),(3)) t(x)",
     "note": "mean alias of avg"},
    {"name": "w6_sum_no_overflow",
     "query": "SELECT sum_no_overflow(a) AS ia, typeof(sum_no_overflow(a)) AS it, "
              "sum_no_overflow(b) AS ba, typeof(sum_no_overflow(b)) AS bt, "
              "sum_no_overflow(c) AS da, typeof(sum_no_overflow(c)) AS dt "
              "FROM (VALUES (1, CAST(2 AS BIGINT), CAST(1.25 AS DECIMAL(10,2))),(3, CAST(4 AS BIGINT), CAST(2.50 AS DECIMAL(10,2)))) t(a,b,c)",
     "note": "sum_no_overflow types match sum (HUGEINT/DECIMAL(38,s))"},
    {"name": "w6_count_star_forms",
     "query": "SELECT count_star() AS a, count_star(*) AS b, "
              "count_star() FILTER (WHERE x > 1) AS c, typeof(count_star()) AS t "
              "FROM (VALUES (1),(2),(3)) t(x)",
     "note": "0-arg count_star(), star form, FILTER, BIGINT type"},
    {"name": "w6_group_concat_1arg",
     "query": "SELECT group_concat(x) AS a, listagg(x) AS b "
              "FROM (VALUES ('a'),('b'),(NULL),('c')) t(x)",
     "note": "1-arg group_concat/listagg skip NULLs"},
    {"name": "w6_group_concat_distinct_order",
     "query": "SELECT group_concat(DISTINCT x ORDER BY x) AS a, "
              "listagg(DISTINCT x, ',' ORDER BY x) AS b "
              "FROM (VALUES ('b'),('a'),('c')) t(x)",
     "note": "DISTINCT + ORDER BY inside group_concat/listagg"},
    {"name": "w6_group_concat_null_sep",
     "query": "SELECT group_concat(x, NULL) AS a, listagg(x, NULL) AS b "
              "FROM (VALUES ('a'),('b')) t(x)",
     "note": "NULL separator yields NULL result"},
    {"name": "w6_group_concat_const_sep",
     "query": "SELECT group_concat(x, ',' || '|') AS a, listagg(x, CAST(',' AS VARCHAR)) AS b "
              "FROM (VALUES ('a'),('b')) t(x)",
     "note": "constant-expression separator accepted"},
    {"name": "w6_listagg_order_by",
     "query": "SELECT string_agg(x, ',' ORDER BY y DESC) AS a, "
              "listagg(x, ',' ORDER BY y DESC) AS b "
              "FROM (VALUES ('a',1),('b',2),('c',3)) t(x,y)",
     "note": "ORDER BY inside string_agg/listagg"},

    # ---------------- statistics / regression (W6-B) -------------------------
    {"name": "w6_corr_covar",
     "query": "SELECT corr(x,y) AS c, covar_pop(x,y) AS p, covar_samp(x,y) AS s "
              "FROM (VALUES (1,2),(2,4),(3,5),(4,4)) t(x,y)",
     "note": "corr / covar_pop / covar_samp values"},
    {"name": "w6_corr_small_n",
     "query": "SELECT corr(x,y) AS c, covar_pop(x,y) AS p, covar_samp(x,y) AS s, "
              "regr_count(x,y) AS rc FROM (VALUES (1,2)) t(x,y)",
     "note": "single row: nan corr, 0 covar_pop, NULL covar_samp"},
    {"name": "w6_entropy",
     "query": "SELECT entropy(x) AS e, typeof(entropy(x)) AS t, "
              "(SELECT entropy(y) FROM (VALUES ('a')) t2(y) WHERE false) AS empty "
              "FROM (VALUES ('a'),('a'),('b')) t(x)",
     "note": "entropy log2; empty group 0.0"},
    {"name": "w6_kurtosis_n4",
     "query": "SELECT kurtosis(x) AS k, kurtosis_pop(x) AS kp, skewness(x) AS s, sem(x) AS sem "
              "FROM (VALUES (1),(2),(3),(4)) t(x)",
     "note": "n=4 sample excess kurtosis / pop kurtosis / skewness / sem"},
    {"name": "w6_kurtosis_small_n",
     "query": "SELECT skewness(x) AS s, kurtosis(x) AS k, kurtosis_pop(x) AS kp, sem(x) AS sem "
              "FROM (VALUES (1),(2),(4)) t(x)",
     "note": "n=3: sample kurtosis NULL, pop kurtosis -1.5"},
    {"name": "w6_mad_vals",
     "query": "SELECT mad(x) AS m, typeof(mad(x)) AS t "
              "FROM (VALUES (1),(2),(3),(4),(10)) t(x)",
     "note": "mad median absolute deviation, DOUBLE"},
    {"name": "w6_mad_date",
     "query": "SELECT typeof(mad(x)) AS t, mad(x) = INTERVAL '2 days' AS eq "
              "FROM (VALUES (DATE '2020-01-01'),(DATE '2020-01-03'),(DATE '2020-01-10')) t(x)",
     "note": "temporal mad returns INTERVAL (equality avoids INTERVAL text formatting)"},
    {"name": "w6_regr_all",
     "query": "SELECT regr_avgx(x,y) AS ax, regr_avgy(x,y) AS ay, regr_count(x,y) AS cnt, "
              "typeof(regr_count(x,y)) AS ct, regr_intercept(x,y) AS ic, regr_r2(x,y) AS r2, "
              "regr_slope(x,y) AS sl, regr_sxx(x,y) AS sxx, regr_sxy(x,y) AS sxy, regr_syy(x,y) AS syy "
              "FROM (VALUES (1,2),(2,4),(3,5),(4,4)) t(x,y)",
     "note": "regr_* family values; regr_count is UINTEGER"},
    {"name": "w6_stats_types",
     "query": "SELECT typeof(corr(x,y)) AS c, typeof(covar_pop(x,y)) AS p, typeof(entropy(x)) AS e, "
              "typeof(kurtosis(x)) AS k, typeof(kurtosis_pop(x)) AS kp, typeof(mad(x)) AS m, "
              "typeof(regr_avgx(x,y)) AS ax, typeof(regr_avgy(x,y)) AS ay, typeof(regr_intercept(x,y)) AS ic, "
              "typeof(regr_r2(x,y)) AS r2, typeof(regr_slope(x,y)) AS sl, typeof(regr_sxx(x,y)) AS sxx, "
              "typeof(regr_sxy(x,y)) AS sxy, typeof(regr_syy(x,y)) AS syy, typeof(sem(x)) AS sem, "
              "typeof(skewness(x)) AS sk "
              "FROM (VALUES (1,2),(2,4),(3,5)) t(x,y)",
     "note": "all stats/regression return DOUBLE"},

    # ---------------- approx / quantile / histogram (W6-C) -------------------
    {"name": "w6_approx_count_distinct",
     "query": "SELECT approx_count_distinct(x) AS a, typeof(approx_count_distinct(x)) AS t "
              "FROM (VALUES (1),(1),(2),(3),(3)) t(x)",
     "note": "approx_count_distinct small exact-ish count, BIGINT"},
    {"name": "w6_approx_quantile",
     "query": "SELECT approx_quantile(x, 0.5) AS a, approx_quantile(x, 0.0) AS b, "
              "approx_quantile(x, 1.0) AS c, typeof(approx_quantile(x, 0.5)) AS t "
              "FROM (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10)) t(x)",
     "note": "approx_quantile scalar q keeps input type"},
    {"name": "w6_approx_top_k",
     "query": "SELECT to_json(approx_top_k(x, 2)) AS a, typeof(approx_top_k(x, 2)) AS t "
              "FROM (VALUES (1),(1),(1),(2),(2),(3)) t(x)",
     "note": "approx_top_k list result"},
    {"name": "w6_histogram_int",
     "query": "SELECT to_json(histogram(x)) AS h, typeof(histogram(x)) AS t "
              "FROM (VALUES (1),(1),(2),(NULL)) t(x)",
     "note": "histogram MAP(INTEGER, UBIGINT), NULL dropped"},
    {"name": "w6_histogram_exact_int",
     "query": "SELECT to_json(histogram_exact(x, [1, 2, 3])) AS h, "
              "typeof(histogram_exact(x, [1, 2, 3])) AS t "
              "FROM (VALUES (1),(1),(2),(3)) t(x)",
     "note": "histogram_exact with explicit bin list"},
    {"name": "w6_mode_int",
     "query": "SELECT mode(x) AS m, typeof(mode(x)) AS t "
              "FROM (VALUES (NULL),(1),(2),(2)) t(x)",
     "note": "mode clear winner, NULLs ignored"},
    {"name": "w6_quantile_2arg",
     "query": "SELECT quantile(x, 0.5) AS a, quantile(x, 0.25) AS b, typeof(quantile(x, 0.5)) AS t "
              "FROM (VALUES (1),(2),(3),(4)) t(x)",
     "note": "quantile alias is discrete, keeps input type"},
    {"name": "w6_reservoir_quantile",
     "query": "SELECT reservoir_quantile(x, 0.5) AS a, reservoir_quantile(x, 0.5, 100) AS b, "
              "typeof(reservoir_quantile(x, 0.5)) AS t "
              "FROM (VALUES (1),(2),(3),(4),(5)) t(x)",
     "note": "reservoir_quantile with default and explicit sample size"},

    # ---------------- bit / kahan / macros (W6-D) ----------------------------
    {"name": "w6_bit_ops",
     "query": "SELECT bit_and(x) AS a, bit_or(x) AS b, bit_xor(x) AS c, "
              "typeof(bit_and(x)) AS ta, typeof(bit_or(x)) AS tb, typeof(bit_xor(x)) AS tc "
              "FROM (VALUES (3),(5),(6)) t(x)",
     "note": "bit_and/or/xor preserve integer type"},
    {"name": "w6_bit_ops_empty",
     "query": "SELECT bit_and(x) AS a, bit_or(x) AS b, bit_xor(x) AS c "
              "FROM (VALUES (1)) t(x) WHERE false",
     "note": "empty group bit aggregates are NULL"},
    {"name": "w6_bitstring_agg_1arg",
     "setup": ["CREATE TABLE bs(x INTEGER)", "INSERT INTO bs VALUES (1),(3),(7)"],
     "query": "SELECT bitstring_agg(x) AS b, typeof(bitstring_agg(x)) AS t FROM bs",
     "note": "1-arg bitstring_agg over a table column yields BIT"},
    {"name": "w6_kahan_sum",
     "query": "SELECT kahan_sum(x) AS a, sumkahan(x) AS b, "
              "typeof(kahan_sum(x)) AS t1, typeof(sumkahan(x)) AS t2 "
              "FROM (VALUES (0.1),(0.2)) t(x)",
     "note": "kahan_sum/sumkahan aliases"},
    {"name": "w6_geomean",
     "query": "SELECT geomean(x) AS a, geometric_mean(x) AS b, "
              "typeof(geomean(x)) AS t1, typeof(geometric_mean(x)) AS t2 "
              "FROM (VALUES (1),(4),(16)) t(x)",
     "note": "geomean/geometric_mean aggregate macros"},
    {"name": "w6_wavg",
     "query": "SELECT wavg(x, y) AS a, weighted_avg(x, y) AS b, "
              "typeof(wavg(x, y)) AS t1, typeof(weighted_avg(x, y)) AS t2 "
              "FROM (VALUES (1,1),(3,3)) t(x,y)",
     "note": "wavg/weighted_avg weighted mean"},

    # ---------------- window (W6-E) ------------------------------------------
    {"name": "w6_cume_dist_vals",
     "query": "SELECT x, cume_dist() OVER (ORDER BY x) AS cd "
              "FROM (VALUES (1),(1),(2),(3)) t(x) ORDER BY x, cd",
     "order_sensitive": True,
     "note": "cume_dist peer-group cumulative fraction"},
    {"name": "w6_percent_rank_vals",
     "query": "SELECT x, percent_rank() OVER (ORDER BY x) AS pr "
              "FROM (VALUES (1),(1),(2),(3)) t(x) ORDER BY x, pr",
     "order_sensitive": True,
     "note": "percent_rank (rank-1)/(n-1)"},
    {"name": "w6_rank_dense_vals",
     "query": "SELECT x, rank_dense() OVER (ORDER BY x) AS rd, "
              "dense_rank() OVER (ORDER BY x) AS dr "
              "FROM (VALUES (1),(1),(2),(3)) t(x) ORDER BY x, rd",
     "order_sensitive": True,
     "note": "rank_dense alias of dense_rank"},
    {"name": "w6_percent_cume_types",
     "query": "SELECT typeof(percent_rank() OVER (ORDER BY x)) AS p, "
              "typeof(cume_dist() OVER (ORDER BY x)) AS c, "
              "typeof(rank_dense() OVER (ORDER BY x)) AS r "
              "FROM (VALUES (1),(2)) t(x)",
     "note": "percent_rank/cume_dist DOUBLE, rank_dense BIGINT"},
    {"name": "w6_percent_rank_partition",
     "query": "SELECT g, x, percent_rank() OVER (PARTITION BY g ORDER BY x) AS pr, "
              "cume_dist() OVER (PARTITION BY g ORDER BY x) AS cd "
              "FROM (VALUES ('a',1),('a',2),('a',2),('b',5)) t(g,x) ORDER BY g, x, pr",
     "order_sensitive": True,
     "note": "percent_rank/cume_dist per partition with ties"},
    {"name": "w6_nth_value_frame",
     "query": "SELECT x, nth_value(x, 2) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS nv "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "nth_value over full frame"},
    {"name": "w6_nth_value_ignore_respect_nulls",
     "query": "SELECT x, nth_value(x, 2 IGNORE NULLS) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS ig, "
              "nth_value(x, 2 RESPECT NULLS) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS rs "
              "FROM (VALUES (NULL),(2),(NULL),(4)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "nth_value IGNORE/RESPECT NULLS"},
    {"name": "w6_fill_interp",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,1),(2,NULL),(3,3)) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "fill linear interpolation of interior NULL"},
    {"name": "w6_fill_leading_trailing",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,NULL),(2,5),(3,NULL),(4,9),(5,NULL)) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "fill interpolates and clamps leading/trailing NULLs"},
    {"name": "w6_first_last_lag_lead",
     "query": "SELECT x, first_value(x) OVER (ORDER BY x) AS fv, "
              "last_value(x) OVER (ORDER BY x) AS lv, lag(x) OVER (ORDER BY x) AS lg, "
              "lead(x) OVER (ORDER BY x) AS ld "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "first_value/last_value default frame plus lag/lead"},
    {"name": "w6_lag_lead_ignore_respect_nulls",
     "query": "SELECT x, lag(x IGNORE NULLS) OVER (ORDER BY x) AS lig, "
              "lead(x IGNORE NULLS) OVER (ORDER BY x) AS ldg, "
              "lag(x RESPECT NULLS) OVER (ORDER BY x) AS lrs, "
              "lead(x RESPECT NULLS) OVER (ORDER BY x) AS lds "
              "FROM (VALUES (1),(NULL),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "lag/lead IGNORE vs RESPECT NULLS"},
    {"name": "w6_first_last_value_ignore_nulls",
     "query": "SELECT x, first_value(x IGNORE NULLS) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS fv, "
              "last_value(x IGNORE NULLS) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS lv "
              "FROM (VALUES (NULL),(2),(NULL)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "first_value/last_value IGNORE NULLS over full frame"},
    {"name": "w6_groups_frame_exclude",
     "query": "SELECT x, sum(x) OVER (ORDER BY x GROUPS BETWEEN 1 PRECEDING AND 1 FOLLOWING EXCLUDE CURRENT ROW) AS s "
              "FROM (VALUES (1),(2),(2),(4)) t(x) ORDER BY x, s",
     "order_sensitive": True,
     "note": "GROUPS frame with EXCLUDE CURRENT ROW"},
    {"name": "w6_exclude_current_row",
     "query": "SELECT x, sum(x) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING EXCLUDE CURRENT ROW) AS s "
              "FROM (VALUES (1),(2)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "EXCLUDE CURRENT ROW on full ROWS frame"},
    {"name": "w6_exclude_group",
     "query": "SELECT x, sum(x) OVER (ORDER BY x GROUPS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING EXCLUDE GROUP) AS s "
              "FROM (VALUES (1),(2),(2)) t(x) ORDER BY x, s",
     "order_sensitive": True,
     "note": "EXCLUDE GROUP drops peer group"},
    {"name": "w6_exclude_ties",
     "query": "SELECT x, sum(x) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING EXCLUDE TIES) AS s "
              "FROM (VALUES (1),(2),(2)) t(x) ORDER BY x, s",
     "order_sensitive": True,
     "note": "EXCLUDE TIES keeps current row, drops its peers"},
    {"name": "w6_range_frame",
     "query": "SELECT x, sum(x) OVER (ORDER BY x RANGE BETWEEN 1 PRECEDING AND CURRENT ROW) AS s "
              "FROM (VALUES (1),(2),(4)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "RANGE offset frame"},
    {"name": "w6_rows_frame",
     "query": "SELECT x, sum(x) OVER (ORDER BY x ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) AS s "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "ROWS offset frame"},

    # ---------------- ordered aggregates / window aggregates -----------------
    {"name": "w6_agg_order_by_list",
     "query": "SELECT to_json(list(x ORDER BY y DESC)) AS a "
              "FROM (VALUES (1,1),(2,2),(3,3)) t(x,y)",
     "note": "ORDER BY inside list aggregate"},
    {"name": "w6_agg_order_by_sum",
     "query": "SELECT sum(x ORDER BY y) AS s FROM (VALUES (1,3),(2,1),(3,2)) t(x,y)",
     "note": "ORDER BY inside sum aggregate"},
    {"name": "w6_agg_order_by_list_distinct",
     "query": "SELECT to_json(list(DISTINCT x ORDER BY x)) AS a, "
              "to_json(list(DISTINCT x ORDER BY x DESC)) AS b "
              "FROM (VALUES (2),(1),(2),(3)) t(x)",
     "note": "DISTINCT + ORDER BY inside list aggregate"},
    {"name": "w6_agg_order_by_string_agg",
     "query": "SELECT string_agg(x, ',' ORDER BY y DESC) AS a "
              "FROM (VALUES ('a',1),('b',2),('c',3)) t(x,y)",
     "note": "ORDER BY inside string_agg"},
    {"name": "w6_window_order_by_in_agg",
     "query": "SELECT x, to_json(list(x ORDER BY x DESC) OVER ()) AS l "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "ORDER BY inside aggregate over window"},
    {"name": "w6_window_agg_over_frame",
     "query": "SELECT x, sum(x) OVER (ORDER BY x ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) AS s, "
              "to_json(list(x) OVER (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)) AS l "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "aggregate-over-window sum/list over ROWS frame"},

    # ---------------- fill NULL-key / rounding + huge bounds (W6 fixes) ------
    {"name": "w6_fill_null_key_nulls_first",
     "query": "SELECT t, fill(x) OVER (ORDER BY t NULLS FIRST) AS f "
              "FROM (VALUES (NULL,5),(1,NULL),(2,9)) t(t,x) ORDER BY t NULLS FIRST",
     "order_sensitive": True,
     "note": "NULL order-key row is not an anchor and NULL-key NULL stays NULL"},
    {"name": "w6_fill_null_key_leading",
     "query": "SELECT t, fill(x) OVER (ORDER BY t NULLS FIRST) AS f "
              "FROM (VALUES (1,NULL),(NULL,-10)) t(t,x) ORDER BY t NULLS FIRST",
     "order_sensitive": True,
     "note": "NULL-key non-null value must not anchor the next row"},
    {"name": "w6_fill_null_key_nulls_last",
     "query": "SELECT t, fill(x) OVER (ORDER BY t NULLS LAST) AS f "
              "FROM (VALUES (1,5),(NULL,10),(3,NULL)) t(t,x) ORDER BY t NULLS LAST",
     "order_sensitive": True,
     "note": "NULL-key row ignored as anchor; interior NULL still fills from non-null keys"},
    {"name": "w6_fill_int_round_interior",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (0,-6),(2,NULL),(3,9)) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "integer interior fma rounding truncates just-below-integer to 3"},
    {"name": "w6_fill_int_round_interior2",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,28),(2,NULL),(3,NULL),(5,NULL),(6,-17)) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "integer interior interpolation rounding over longer gap"},
    {"name": "w6_fill_int_extrap_round",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (8,42),(20,12),(27,NULL)) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "integer extrapolation half-even offset gives -5 not -6"},
    {"name": "w6_fill_decimal_interior",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,CAST(0.01 AS DECIMAL(10,2))),(2,NULL),(3,NULL),(4,CAST(0.04 AS DECIMAL(10,2)))) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "decimal interior interpolation in unscaled domain gives 0.02/0.03"},
    {"name": "w6_fill_decimal_fma",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (0,CAST(-6 AS DECIMAL(10,2))),(2,NULL),(3,CAST(9 AS DECIMAL(10,2)))) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "decimal interior fma rounding yields 3.99"},
    {"name": "w6_fill_decimal_extrap",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,NULL),(2,CAST(10 AS DECIMAL(10,2))),(4,CAST(15 AS DECIMAL(10,2)))) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "decimal extrapolation half-even offset yields 7.50"},
    {"name": "w6_fill_date_extrap",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,NULL),(2,DATE '2020-01-10'),(4,DATE '2020-01-15')) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "date interpolation uses raw-day half-even offset -> 2020-01-08"},
    {"name": "w6_fill_timestamp_extrap",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,NULL),(2,TIMESTAMP '2020-01-01 00:00:00'),(4,TIMESTAMP '2020-01-01 00:00:14')) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "timestamp extrapolation in microsecond raw units (integer seconds)"},
    {"name": "w6_fill_decimal38_interior",
     "query": "SELECT t, fill(x) OVER (ORDER BY t) AS f "
              "FROM (VALUES (1,NULL),(2,CAST(10 AS DECIMAL(38,2))),(4,CAST(15 AS DECIMAL(38,2)))) t(t,x) ORDER BY t",
     "order_sensitive": True,
     "note": "wide DECIMAL(38,s) uses double truncation path (7.50)"},
    {"name": "w6_lead_lag_huge_offsets",
     "query": "SELECT x, "
              "lead(x, 9223372036854775807) OVER (ORDER BY x) AS ld, "
              "lag(x, -9223372036854775807) OVER (ORDER BY x) AS lg, "
              "lead(x, -9223372036854775807) OVER (ORDER BY x) AS ldn, "
              "lag(x, 9223372036854775807) OVER (ORDER BY x) AS lgn, "
              "lead(x, 9223372036854775807, 99) OVER (ORDER BY x) AS ldd "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "huge lead/lag offsets return NULL/default instead of overflowing"},
    {"name": "w6_window_huge_bounds",
     "query": "SELECT x, "
              "sum(x) OVER (ORDER BY x ROWS BETWEEN 9223372036854775807 FOLLOWING AND 9223372036854775807 FOLLOWING) AS a, "
              "sum(x) OVER (ORDER BY x ROWS BETWEEN 9223372036854775807 PRECEDING AND 9223372036854775807 PRECEDING) AS b, "
              "sum(x) OVER (ORDER BY x ROWS BETWEEN 1 PRECEDING AND 9223372036854775807 FOLLOWING) AS c, "
              "sum(x) OVER (ORDER BY x ROWS BETWEEN 9223372036854775807 PRECEDING AND CURRENT ROW) AS d, "
              "sum(x) OVER (ORDER BY x GROUPS BETWEEN 9223372036854775807 FOLLOWING AND 9223372036854775807 FOLLOWING) AS e, "
              "sum(x) OVER (ORDER BY x GROUPS BETWEEN 1 PRECEDING AND 9223372036854775807 FOLLOWING) AS f, "
              "sum(x) OVER (ORDER BY x GROUPS BETWEEN 9223372036854775807 PRECEDING AND CURRENT ROW) AS g "
              "FROM (VALUES (1),(2),(3)) t(x) ORDER BY x",
     "order_sensitive": True,
     "note": "huge ROWS/GROUPS frame bounds clamp to empty/full frame"},
    {"name": "w6_agg_order_by_multigroup_list",
     "query": "SELECT to_json(list(k ORDER BY k DESC)) AS a FROM read_parquet('tests/fixtures/multigroup.parquet')",
     "note": "ORDER BY inside list aggregate sorted globally across 4 Parquet row groups"},
    {"name": "w6_agg_order_by_multigroup_string_agg",
     "query": "SELECT string_agg(s, ',' ORDER BY k DESC) AS a FROM read_parquet('tests/fixtures/multigroup.parquet')",
     "note": "ORDER BY inside string_agg across Parquet row groups"},
    {"name": "w6_agg_order_by_multigroup_filter",
     "query": "SELECT to_json(list(k ORDER BY k DESC) FILTER (WHERE k > 2)) AS a FROM read_parquet('tests/fixtures/multigroup.parquet')",
     "note": "FILTER + ORDER BY inside aggregate across Parquet row groups"},
    {"name": "w6_agg_order_by_multigroup_group",
     "query": "SELECT k % 2 AS g, to_json(list(k ORDER BY k DESC)) AS a FROM read_parquet('tests/fixtures/multigroup.parquet') GROUP BY k % 2 ORDER BY g",
     "order_sensitive": True,
     "note": "GROUP BY + ORDER BY inside aggregate across Parquet row groups"},

    # ---------------- error parity -------------------------------------------
    {"name": "w6_err_count_star_arg",
     "query": "SELECT count_star(x) FROM (VALUES (1)) t(x)",
     "expect_error": "No function matches the given name and argument types 'count_star(INTEGER)'",
     "note": "count_star takes no arguments"},
    {"name": "w6_err_quantile_range",
     "query": "SELECT quantile(x, 1.5) FROM (VALUES (1)) t(x)",
     "expect_error": "QUANTILE can only take parameters in the range [-1, 1]",
     "note": "quantile range argument out of bounds"},
    {"name": "w6_err_scalar_order_by",
     "query": "SELECT abs(x ORDER BY x) FROM (VALUES (1),(2)) t(x)",
     "expect_error": "Function \"abs\" is a Scalar Function. \"DISTINCT\", \"FILTER\", and \"ORDER BY\" are only applicable to window and aggregate functions.",
     "note": "scalar function rejects ORDER BY"},
    {"name": "w6_err_scalar_distinct",
     "query": "SELECT abs(DISTINCT x) FROM (VALUES (1),(2)) t(x)",
     "expect_error": "Function \"abs\" is a Scalar Function. \"DISTINCT\", \"FILTER\", and \"ORDER BY\" are only applicable to window and aggregate functions.",
     "note": "scalar function rejects DISTINCT"},
    {"name": "w6_err_scalar_filter",
     "query": "SELECT upper(x) FILTER (WHERE x > 'a') FROM (VALUES ('a'),('b')) t(x)",
     "expect_error": "Function \"upper\" is a Scalar Function. \"DISTINCT\", \"FILTER\", and \"ORDER BY\" are only applicable to window and aggregate functions.",
     "note": "scalar function rejects FILTER"},
    {"name": "w6_err_scalar_coalesce_order",
     "query": "SELECT coalesce(x,1 ORDER BY x) FROM (VALUES (1),(2)) t(x)",
     "expect_error": "Parser Error: syntax error at or near \"ORDER\"",
     "note": "coalesce grammar rejects ORDER BY at parse time"},
    {"name": "w6_err_scalar_within_group",
     "query": "SELECT abs(x) WITHIN GROUP (ORDER BY x) FROM (VALUES (1),(2)) t(x)",
     "expect_error": "Unknown ordered aggregate \"abs\"",
     "note": "WITHIN GROUP only valid for ordered-set aggregates"},
]
