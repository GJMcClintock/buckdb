"""Wave W4 golden cases for tests/parity_v02.py (DuckDB 2.0.1 oracle).

List/array, struct/map, conditional/generic, and bit functions. Lambda-taking
names (list_transform, list_filter, apply, ...) are deferred until the parser
and planner gain a lambda expression; see functions/w4_ext.blood.
"""

CASES = [
    # ---- list/array shape ----------------------------------------------------
    {"name": "w4_list_append_prepend",
     "query": "SELECT list_append([1,2],3), list_append(NULL,1), list_prepend(0,[1,2]), "
              "array_push_front([1,2],0), array_prepend(0,[1,2])",
     "note": "append/prepend NULL list and argument order variants"},
    {"name": "w4_list_concat_cat",
     "query": "SELECT list_concat([1],[2],[3]), list_concat(NULL,[4]), list_cat([1,2],[3]), "
              "array_cat([1,2],[3]), array_concat([1,2],[3],[4])",
     "note": "list_concat/cat ignore NULL lists and concatenate variadically"},
    {"name": "w4_list_pop_reverse",
     "query": "SELECT array_pop_back([1,2,3]), array_pop_front([1,2,3]), "
              "list_reverse([1,2,3]), array_reverse([1,2,3]), array_pop_back([])",
     "note": "pop back/front and reverse"},
    {"name": "w4_list_slice",
     "query": "SELECT list_slice([1,2,3,4,5],2,4), list_slice([1,2,3,4,5],-3,-2), "
              "array_slice([1,2,3,4,5],5,1,-2), list_slice([1,2,3,4,5],1,3,2), list_slice('abcdef',2,4)",
     "note": "1-based clamped slices, negative indices, step, string slicing"},
    {"name": "w4_list_slice_empty",
     "query": "SELECT list_slice([1,2,3],2,4,-1), list_slice([1,2,3],3,1), list_slice([1,2,3],0,2)",
     "note": "empty slices and begin=0 clamp"},
    {"name": "w4_list_sort",
     "query": "SELECT list_sort([3,1,2]), list_sort([3,1,2],'DESC'), list_sort([3,1,2],'ASCENDING'), "
              "array_sort([3,1,2],'descending'), list_reverse_sort([3,1,2])",
     "note": "sort order synonyms and default"},
    {"name": "w4_list_grade_up",
     "query": "SELECT grade_up([30,10,20]), grade_up([3,1,3]), list_grade_up([30,10,20]), "
              "array_grade_up([30,10,20],'DESC')",
     "note": "stable grade_up index lists"},
    {"name": "w4_list_distinct_unique",
     "query": "SELECT list_distinct([1,1,2,3,3]), list_distinct([1,2,1]), array_distinct([2,2,1]), "
              "list_unique([1,2,1]), array_unique([1,1,2])",
     "note": "DuckDB list_distinct sql_value_map_t (libstdc++ unordered_map) iteration order; NULLs dropped"},
    {"name": "w4_list_has_predicates",
     "query": "SELECT list_has([1,2,3],2), list_has([1,2,3],9), array_has([1,2,3],2), "
              "list_has_all([1,2,3],[2,3]), list_has_all([1,2,3],[2,9]), "
              "list_has_any([1,2,3],[9,2]), list_has_any([1,2,3],[])",
     "note": "contains/all/any predicates"},
    {"name": "w4_list_indexof_position",
     "query": "SELECT list_indexof([10,20,30],20), list_position([10,20,30],30), "
              "list_indexof([1,2],9), array_indexof([10,20,30],20), array_position([1,2],9)",
     "note": "1-based indexof/position, NULL when missing"},
    {"name": "w4_list_intersect",
     "query": "SELECT list_intersect([1,2,3],[2,3,4]), array_intersect([1,2,3],[2,3,4]), "
              "list_intersect([1,2],[]), list_intersect([1,2],NULL)",
     "note": "intersect distinct values; NULL right list yields empty"},
    {"name": "w4_list_resize",
     "query": "SELECT list_resize([1,2],4,9), list_resize([1,2,3,4],2), array_resize([1,2],4,9), "
              "list_resize([1,2],0)",
     "note": "resize extend with fill value, shrink, zero"},
    {"name": "w4_list_select_pack",
     "query": "SELECT list_select([10,20,30,40],[2,4]), list_pack(1,2,3), list_pack(), "
              "unpivot_list(1,2,3), unpivot_list([1,2,3])",
     "note": "select by index list, list_pack, unpivot_list"},
    {"name": "w4_list_select_oob",
     "query": "SELECT list_extract(list_select([10,20,30],[0,4]),1) IS NULL, "
              "list_extract(list_select([10,20,30],[0,2]),2)",
     "note": "out-of-range select indexes become NULL"},
    {"name": "w4_list_zip",
     "query": "SELECT array_length(list_zip([1,2],[3,4]),1), "
              "struct_extract_at(list_extract(list_zip([1,2],[3,4]),2),2), "
              "struct_extract_at(list_extract(list_zip([1],[2]),1),1), "
              "struct_extract_at(list_extract(array_zip([1,2],[3,4]),1),2)",
     "note": "zip into tuples inspected positionally (tuple display is JSON-list in child oracle)"},
    {"name": "w4_list_zip_pad",
     "query": "SELECT array_length(list_zip([1,2,3],[4,5]),1), "
              "struct_extract_at(list_extract(list_zip([1,2,3],[4,5]),3),2) IS NULL",
     "note": "unequal zip pads shorter lists with NULL"},
    {"name": "w4_flatten",
     "query": "SELECT flatten([[1,2],[3],[4,5]]), flatten([[]]), flatten([]), flatten([[1],[2,3]])",
     "note": "flatten nested lists one level"},
    {"name": "w4_array_length",
     "query": "SELECT array_length([1,2,3],1), array_length([1,2,3]), "
              "array_length(CAST([1,2,3] AS INTEGER[3]),1), array_length([])",
     "note": "array_length dimension 1"},
    {"name": "w4_array_to_string",
     "query": "SELECT array_to_string([1,2,3],', '), array_to_string([1,NULL,3],','), "
              "array_to_string_comma_default([1,2,3]), array_to_string_comma_default([1,2],'-')",
     "note": "array_to_string skips NULLs; comma default alias"},
    {"name": "w4_array_to_string_empty",
     "query": "SELECT '[' || array_to_string(CAST([] AS INTEGER[]), ',') || ']', "
              "'[' || array_to_string_comma_default(CAST([] AS INTEGER[]), ',') || ']', "
              "array_to_string(CAST([NULL] AS INTEGER[]), ','), "
              "'[' || array_to_string(CAST([] AS INTEGER[]), NULL) || ']'",
     "note": "empty list -> '' (not NULL); all-NULL list -> NULL"},
    {"name": "w4_equi_width_bins",
     "query": "SELECT equi_width_bins(CAST(0.0 AS DOUBLE),CAST(10.0 AS DOUBLE),5,true), "
              "equi_width_bins(CAST(0.0 AS DOUBLE),CAST(10.0 AS DOUBLE),5,false), "
              "equi_width_bins(CAST(1.0 AS DOUBLE),CAST(103.0 AS DOUBLE),10,true), "
              "equi_width_bins(CAST(0.0 AS DOUBLE),CAST(1.0 AS DOUBLE),4,true)",
     "note": "nice vs raw bin boundaries"},
    {"name": "w4_equi_width_bins_types",
     "query": "SELECT equi_width_bins(1,1,1::BIGINT,true), "
              "typeof(equi_width_bins(1,1,1::BIGINT,true)), "
              "equi_width_bins(1::BIGINT,1::BIGINT,1::BIGINT,true), "
              "typeof(equi_width_bins(1::BIGINT,1::BIGINT,1::BIGINT,true)), "
              "CAST(equi_width_bins(TIMESTAMP '2020-01-01 00:00:00', "
              "TIMESTAMP '2020-01-01 00:00:00', 1::BIGINT, true) AS VARCHAR), "
              "typeof(equi_width_bins(TIMESTAMP '2020-01-01 00:00:00', "
              "TIMESTAMP '2020-01-01 00:00:00', 1::BIGINT, true))",
     "note": "result element type follows max arg: INTEGER[]/BIGINT[]/TIMESTAMP[]"},
    {"name": "w4_equi_width_bins_integer",
     "query": "SELECT equi_width_bins(1,10,3::BIGINT,true), equi_width_bins(1,10,3::BIGINT,false), "
              "equi_width_bins(-5,-1,4::BIGINT,true), "
              "equi_width_bins(0::BIGINT,100::BIGINT,7::BIGINT,false), "
              "typeof(equi_width_bins(1,10,3::BIGINT,true))",
     "note": "integer path uses scaled int128 boundaries and nice rounding"},
    {"name": "w4_equi_width_bins_temporal",
     "query": "SELECT CAST(equi_width_bins(DATE '2020-01-01', DATE '2020-02-01', 2::BIGINT, true) AS VARCHAR), "
              "CAST(equi_width_bins(TIMESTAMP '2020-01-01 00:00:00', "
              "TIMESTAMP '2020-01-01 02:00:00', 3::BIGINT, true) AS VARCHAR), "
              "CAST(equi_width_bins(TIMESTAMP '2020-01-01 00:00:00', "
              "TIMESTAMP '2020-01-01 00:00:10', 3::BIGINT, false) AS VARCHAR), "
              "typeof(equi_width_bins(DATE '2020-01-01', DATE '2020-02-01', 2::BIGINT, true))",
     "note": "DATE/TIMESTAMP bins use timestamp path and keep temporal result type"},
    {"name": "w4_is_histogram_other_bin",
     "query": "SELECT is_histogram_other_bin('a'), is_histogram_other_bin(3)",
     "note": "histogram other-bin marker is always false"},
    {"name": "w4_list_element_extract",
     "query": "SELECT list_element([10,20,30],2), list_element([10,20,30],-1), "
              "list_element('abc',2), array_extract([10,20,30],2), list_element([1,2],0)",
     "note": "element extraction with negative and out-of-range index"},
    {"name": "w4_list_element_empty_string",
     "query": "SELECT '[' || list_element('',1) || ']', '[' || array_extract('',1) || ']', "
              "'[' || list_element('',0) || ']', '[' || list_element('',-1) || ']', "
              "'[' || list_element('',2) || ']', '[' || array_extract('',-2) || ']'",
     "note": "empty string base returns '' for zero/negative/out-of-range indexes"},

    # ---- list aggregates -----------------------------------------------------
    {"name": "w4_list_aggregate_core",
     "query": "SELECT list_sum([1,2,3]), list_avg([1,2,3]), list_count([1,2,3]), "
              "list_max([1,5,3]), list_min([1,5,3]), list_product([2,3,4])",
     "note": "typed list_<agg> macros"},
    {"name": "w4_list_aggregate_edges",
     "query": "SELECT list_count([]), list_sum([]), list_first([10,20]), list_last([10,20]), "
              "list_any_value([1,2,3]), list_first([])",
     "note": "empty-list aggregates and first/last/any_value"},
    {"name": "w4_list_aggregate_string",
     "query": "SELECT list_string_agg(['a','b','c']), list_string_agg([1,2,3]), "
              "list_aggregate([1,2,3],'sum'), aggregate([1,2,3],'sum'), "
              "list_aggregate([1,2,3],'string_agg',',')",
     "note": "string_agg default separator and aggregate dispatchers"},
    {"name": "w4_list_aggregate_bool_bit",
     "query": "SELECT list_bool_and([true,true,false]), list_bool_or([false,false,true]), "
              "list_bit_and([7,3,1]), list_bit_or([1,2,4]), list_bit_xor([1,2,4])",
     "note": "boolean and bit aggregates"},
    {"name": "w4_list_aggregate_stats",
     "query": "SELECT list_median([1,2,3,4]), list_mode([1,1,2]), "
              "list_approx_count_distinct([1,1,2,3]), map_extract_value(list_histogram([1,1,2]),1), "
              "list_entropy([1,1,2]), list_mad([1,2,3,10])",
     "note": "median/mode/distinct/histogram/entropy/mad"},
    {"name": "w4_list_aggregate_moments",
     "query": "SELECT list_skewness([1,2,3,4,5]), list_kurtosis([1,2,3,4,5]), "
              "list_kurtosis_pop([1,2,3,4,5]), list_sem([1,2,3,4]), "
              "list_stddev_pop([1,2,3,4]), list_var_samp([1,2,3,4])",
     "note": "sample vs population moments"},
    {"name": "w4_list_aggregate_aliases",
     "query": "SELECT array_aggregate([1,2,3],'sum'), list_aggr([1,2,3],'sum'), "
              "array_aggr([1,2,3],'sum')",
     "note": "aggregate alias spellings"},

    # ---- vector math ---------------------------------------------------------
    {"name": "w4_list_vector_math",
     "query": "SELECT list_distance([0,0],[3,4]), list_dot_product([1,2],[3,4]), "
              "list_inner_product([1,2],[3,4]), list_negative_dot_product([1,2],[3,4]), "
              "list_negative_inner_product([1,2],[3,4])",
     "note": "list_* vector functions"},
    {"name": "w4_list_cosine",
     "query": "SELECT list_cosine_distance([1,0],[0,1]), list_cosine_similarity([1,0],[1,0]), "
              "list_cosine_similarity([1.0,0.0],[1.0,2.0]), list_distance([],[])",
     "note": "cosine distance/similarity and empty list"},
    {"name": "w4_array_vector_math",
     "query": "SELECT array_distance(CAST([0,0] AS DOUBLE[2]),CAST([3,4] AS DOUBLE[2])), "
              "array_dot_product(CAST([1,2] AS DOUBLE[2]),CAST([3,4] AS DOUBLE[2])), "
              "array_cosine_similarity(CAST([1,0] AS DOUBLE[2]),CAST([1,2] AS DOUBLE[2])), "
              "array_distance(CAST([0,0] AS FLOAT[2]),CAST([3,4] AS FLOAT[2]))",
     "note": "fixed-ARRAY vector functions, float vs double"},
    {"name": "w4_array_cross_product",
     "query": "SELECT list_element(array_cross_product([1,0,0],[0,1,0]),1), "
              "list_element(array_cross_product([1,0,0],[0,1,0]),2), "
              "list_element(array_cross_product([1,0,0],[0,1,0]),3), "
              "typeof(array_distance(CAST([0,0] AS FLOAT[2]),CAST([3,4] AS FLOAT[2])))",
     "note": "cross product accepts lists; elements inspected positionally"},

    # ---- struct/map ----------------------------------------------------------
    {"name": "w4_struct_keys_values",
     "query": "SELECT array_to_string(struct_keys(struct_pack(a := 1, b := 2)), ','), "
              "struct_extract_at(struct_values(struct_pack(a := 1, b := 2)),2), "
              "array_to_string(struct_keys(struct_pack(x := 5)), ',')",
     "note": "struct_keys/values (keys joined, tuple inspected positionally)"},
    {"name": "w4_struct_extract_at",
     "query": "SELECT struct_extract_at(struct_pack(a := 1, b := 2),1), "
              "struct_extract_at(struct_pack(a := 1, b := 2),2), "
              "struct_extract_at(row(1,'x'),2), struct_extract_at(row(1,2),1)",
     "note": "1-based positional struct/tuple extraction"},
    {"name": "w4_struct_unnamed_preds",
     "query": "SELECT struct_contains(row(1,2),1), struct_contains(row(1,2),9), "
              "struct_has(row(1,2),2), struct_indexof(row(1,2),2), struct_position(row(1,2),9)",
     "note": "struct contains/has/indexof/position on unnamed structs (tuples)"},
    {"name": "w4_struct_concat",
     "query": "SELECT array_to_string(struct_keys(struct_concat(struct_pack(a := 1), struct_pack(b := 2))), ','), "
              "struct_extract_at(struct_concat(struct_pack(a := 1), struct_pack(b := 2)),2)",
     "note": "variadic struct_concat field merge"},
    {"name": "w4_map_ops",
     "query": "SELECT map_contains(map([1,2],[10,20]),2), map_contains(map([1,2],[10,20]),3), "
              "map_contains_entry(map([1,2],[10,20]),2,20), map_contains_entry(map([1,2],[10,20]),2,10), "
              "map_contains_value(map([1,2],[10,20]),20)",
     "note": "map containment predicates"},
    {"name": "w4_map_ops2",
     "query": "SELECT map_extract_value(map([1,2],[10,20]),2), map_extract_value(map([1,2],[10,20]),9), "
              "map_keys(map_concat(map([1],[10]), map([2],[20]))), "
              "map_values(map_concat(map([1],[10]), map([2],[20])))",
     "note": "map_extract_value and map_concat ordering"},
    {"name": "w4_map_concat_null",
     "query": "SELECT map_extract_value(map_concat(NULL, map([1],[10])),1), "
              "map_contains_entry(map([1,2],[10,20]), NULL, 20)",
     "note": "map_concat NULL handling, map_contains_entry NULL key is false"},
    {"name": "w4_map_entries_from_entries",
     "query": "SELECT array_length(map_entries(map([1,2],[10,20])),1), "
              "struct_extract_at(list_extract(map_entries(map([1,2],[10,20])),2),1), "
              "map_keys(map_from_entries([struct_pack(key := 1, value := 10), "
              "struct_pack(key := 2, value := 20)])), "
              "map_extract_value(map_from_entries([struct_pack(key := 1, value := 10), "
              "struct_pack(key := 2, value := 20)]),2)",
     "note": "map_entries and map_from_entries"},

    # ---- conditional/generic -------------------------------------------------
    {"name": "w4_switch",
     "query": "SELECT switch('b', MAP{'a':1,'b':2}, -1), switch('zzz', MAP{'a':1,'b':2}, -1), "
              "switch('b', MAP{'a':1,'b':2}), switch(NULL, MAP{'a':1,'b':2}, 9), "
              "switch(1, MAP{1:10,2:20}, 0)",
     "note": "switch const map lookup, missing key default, NULL key"},
    {"name": "w4_switch_map_forms",
     "query": "SELECT switch(MAP{1:10}), switch(MAP{2:20}), switch(MAP{0:10}), "
              "switch(MAP{1:10}, 99), switch(MAP{0:10}, 99), switch(MAP{'true':10}), "
              "switch(MAP{2:20}, 99)",
     "note": "switch(MAP) looks up boolean true against map keys cast to BOOL"},
    {"name": "w4_switch_decimal_default",
     "query": "SELECT switch(MAP{1:10}, 2.5), typeof(switch(MAP{1:10}, 2.5))",
     "note": "map default unifies INTEGER with DECIMAL to DECIMAL(11,1)"},
    {"name": "w4_switch_const_map_exprs",
     "query": "SELECT switch('a', MAP{'a': 1+1}, -1), switch('a', MAP{'a': abs(-1)}, -1), "
              "switch(2, MAP{1:10, 1+1:20}, -1), switch('a', MAP{'a':1}, 5), "
              "switch('a', CAST(MAP{'a':1} AS MAP(VARCHAR,INTEGER)), -1), "
              "switch('a', MAP(['a'], [2]), -1), switch('a', map(['a'], [3]), -1)",
     "note": "foldable case-map expressions, casts and map(...) call forms stay constant"},
    {"name": "w4_switch_col_default_allowed",
     "query": "SELECT switch('a', MAP{'a': 1}, k), switch('b', MAP{'a': 1}, k) "
              "FROM (VALUES (5)) t(k)",
     "note": "only the case map must be constant; key/default may reference columns"},
    {"name": "w4_conditional_generic",
     "query": "SELECT constant_or_null(1,2), constant_or_null(1,NULL), can_cast_implicitly('INTEGER','BIGINT'), "
              "replace_type([1,2],'INTEGER','DOUBLE'), assert_true(1 = 1)",
     "note": "constant_or_null, can_cast_implicitly, replace_type, assert_true"},
    {"name": "w4_cast_to_type",
     "query": "SELECT cast_to_type(5,'VARCHAR'), cast_to_type('5','INTEGER'), cast_to_type(5,2), "
              "typeof(cast_to_type(5,'VARCHAR'))",
     "note": "cast_to_type targets the type of the second argument"},
    {"name": "w4_type_functions",
     "query": "SELECT typeof(get_type(1)), typeof(get_type([1,2])), typeof(make_type('INTEGER')), "
              "typeof(make_type('integer')), typeof(get_type('abc'))",
     "note": "get_type/make_type return TYPE values; make_type normalizes"},
    {"name": "w4_enum_code",
     "setup": ["CREATE TYPE sz AS ENUM ('small', 'medium', 'large')"],
     "query": "SELECT enum_code(CAST('medium' AS sz)), enum_code(CAST('small' AS sz)), "
              "enum_code(CAST('large' AS sz))",
     "note": "enum_code 0-based index"},
    {"name": "w4_enum_range_boundary",
     "setup": ["CREATE TYPE sz AS ENUM ('small', 'medium', 'large')"],
     "query": "SELECT array_to_string(enum_range_boundary(CAST('small' AS sz), CAST('large' AS sz)), ','), "
              "array_length(enum_range_boundary(CAST('medium' AS sz), CAST('small' AS sz)), 1), "
              "array_to_string(enum_range_boundary(CAST('medium' AS sz), CAST('medium' AS sz)), ',')",
     "note": "enum_range_boundary inclusive range, empty when reversed"},

    # ---- bit -----------------------------------------------------------------
    {"name": "w4_bit_count",
     "query": "SELECT bit_count(BIT '1011'), bit_count(45::UBIGINT), bit_count(5::TINYINT), "
              "bit_count(-1::BIGINT), bit_count(5::HUGEINT)",
     "note": "bit_count on BIT and integer widths"},
    {"name": "w4_bit_position",
     "query": "SELECT bit_position(BIT '0010', BIT '01001010'), bit_position(BIT '111', BIT '01001010'), "
              "bit_position(BIT '0', BIT '0000')",
     "note": "bit_position 1-based, 0 when absent"},
    {"name": "w4_bitstring",
     "query": "SELECT bitstring('1010',8), bitstring('1010',6), bitstring('1',4), "
              "typeof(bitstring('1010',8))",
     "note": "bitstring zero-pads on the left"},
    {"name": "w4_bitstring_byte_comparable",
     "query": "SELECT octet_length(bitstring_byte_comparable(BIT '1010')), "
              "typeof(bitstring_byte_comparable(BIT '1010')), "
              "octet_length(bitstring_byte_comparable(BIT '0'))",
     "note": "byte-comparable BIT blob size and type"},
    {"name": "w4_bit_get_set",
     "query": "SELECT get_bit(BIT '0001',3), get_bit(BIT '0001',0), set_bit(BIT '0010',0,1), "
              "set_bit(BIT '0010',1,0), typeof(set_bit(BIT '0010',0,1))",
     "note": "get_bit leftmost index 0; set_bit"},
    {"name": "w4_xor",
     "query": "SELECT xor(3,5), xor(6,5), typeof(xor(3,5)), xor(BIT '1010', BIT '0110'), "
              "typeof(xor(BIT '1010', BIT '0110')), xor(3::TINYINT, 5::TINYINT)",
     "note": "xor integer and fixed-width BIT strings"},

    # ---- NULL propagation ----------------------------------------------------
    {"name": "w4_null_propagation",
     "query": "SELECT list_append(NULL,1), list_concat(NULL,NULL), list_intersect([1,2],NULL), "
              "bit_count(NULL::BIT), list_aggregate(NULL,'sum'), struct_keys(NULL), "
              "map_extract_value(NULL,1)",
     "note": "shared NULL propagation matrix entries for W4"},

    # ---- error cases ---------------------------------------------------------
    {"name": "w4_err_error",
     "query": "SELECT error('boom')",
     "expect_error": "Invalid Input Error: boom",
     "note": "error() raises Invalid Input with message"},
    {"name": "w4_err_assert_true",
     "query": "SELECT assert_true(false)",
     "expect_error": "Assertion failed",
     "note": "assert_true false"},
    {"name": "w4_err_assert_true_msg",
     "query": "SELECT assert_true(false, 'custom')",
     "expect_error": "Assertion: custom",
     "note": "assert_true custom message"},
    {"name": "w4_err_sort_order",
     "query": "SELECT list_sort([3,1,2], 'DESC NULLS FIRST')",
     "expect_error": "unrecognized value",
     "note": "invalid order enum string"},
    {"name": "w4_err_get_bit_range",
     "query": "SELECT get_bit(BIT '0010', 9)",
     "expect_error": "bit index 9 out of valid range (0..3)",
     "note": "get_bit bounds"},
    {"name": "w4_err_bitstring_char",
     "query": "SELECT bitstring('101012', 8)",
     "expect_error": "Invalid character encountered",
     "note": "bitstring invalid digit"},
    {"name": "w4_err_bitstring_len",
     "query": "SELECT bitstring('1010', 2)",
     "expect_error": "Length must be equal or larger than input string",
     "note": "bitstring target shorter than input"},
    {"name": "w4_err_array_length_dim",
     "query": "SELECT array_length([1,2,3], 2)",
     "expect_error": "array_length for lists with dimensions other than 1",
     "note": "list array_length only supports dimension 1"},
    {"name": "w4_err_struct_named",
     "query": "SELECT struct_has(struct_pack(a := 1), 'a')",
     "expect_error": "can only be used on unnamed structs",
     "note": "struct predicates reject named structs"},
    {"name": "w4_err_struct_extract_at_range",
     "query": "SELECT struct_extract_at(struct_pack(a := 1), 9)",
     "expect_error": "Key index 9 for struct_extract out of range",
     "note": "struct_extract_at out-of-range index"},
    {"name": "w4_err_list_distance_dims",
     "query": "SELECT list_distance([0,0],[3,4,5])",
     "expect_error": "list dimensions must be equal",
     "note": "list vector dimension mismatch"},
    {"name": "w4_err_list_distance_empty_dims",
     "query": "SELECT list_dot_product([1,2,3], [1,2])",
     "expect_error": "list dimensions must be equal",
     "note": "wrong list length in dot product"},
    {"name": "w4_err_array_vec_dims",
     "query": "SELECT array_distance(CAST([0,0] AS DOUBLE[2]), CAST([3,4,5] AS DOUBLE[3]))",
     "expect_error": "Array arguments must be of the same size",
     "note": "fixed ARRAY vector dimension mismatch"},
    {"name": "w4_err_list_agg_unknown",
     "query": "SELECT list_aggregate([1,2,3],'nope')",
     "expect_error": "Aggregate Function with name nope does not exist",
     "note": "unknown aggregate name"},
    {"name": "w4_err_xor_bit_lengths",
     "query": "SELECT xor(BIT '1010', BIT '011')",
     "expect_error": "Cannot XOR bit strings of different sizes",
     "note": "BIT xor requires equal widths"},
    {"name": "w4_err_switch_const_map",
     "query": "SELECT switch('b', NULL, 9)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "switch requires constant map"},
    {"name": "w4_err_switch_null_map_key_null",
     "query": "SELECT switch(NULL, CAST(NULL AS MAP(INTEGER, INTEGER)))",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "NULL case map errors even when key is NULL"},
    {"name": "w4_err_switch_empty_map",
     "query": "SELECT switch(1, CAST(MAP {} AS MAP(INTEGER, INTEGER)))",
     "expect_error": "No values provided for SWITCH expression",
     "note": "empty case map is a Binder error"},
    {"name": "w4_err_switch_empty_map_default",
     "query": "SELECT switch(1, CAST(MAP {} AS MAP(INTEGER, INTEGER)), 5)",
     "expect_error": "No values provided for SWITCH expression",
     "note": "empty case map errors even with default"},
    {"name": "w4_err_switch_col_map",
     "query": "SELECT switch('a', m, -1) FROM (VALUES (MAP{'a':1})) t(m)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "column case map is not constant"},
    {"name": "w4_err_switch_col_map_two_arg",
     "query": "SELECT switch('a', m) FROM (VALUES (MAP{'a':1})) t(m)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "column case map (2-arg form) is not constant"},
    {"name": "w4_err_switch_col_in_map_literal",
     "query": "SELECT switch('a', MAP{'a': k}, -1) FROM (VALUES (1)) t(k)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "map literal referencing a column is not constant"},
    {"name": "w4_err_switch_col_nested_map",
     "query": "SELECT switch('a', MAP{'a': 1, 'b': k}, -1) FROM (VALUES (1)) t(k)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "nested column inside case map is not constant"},
    {"name": "w4_err_switch_cast_col_map",
     "query": "SELECT switch('a', CAST(MAP{'a': k} AS MAP(VARCHAR, INTEGER)), -1) "
              "FROM (VALUES (1)) t(k)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "cast of non-constant map is not constant"},
    {"name": "w4_err_switch_scalar_subquery_map",
     "query": "SELECT switch(true, (SELECT MAP{true:1,false:2}))",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "scalar subquery case map is not constant"},
    {"name": "w4_err_switch_scalar_subquery_const_map",
     "query": "SELECT switch('a', (SELECT MAP{'a':1}), -1)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "scalar subquery wrapping a constant map is still not foldable"},
    {"name": "w4_err_switch_col_subquery_in_literal",
     "query": "SELECT switch('a', MAP{'a': (SELECT 1)}, -1)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "subquery inside a map literal is not constant"},
    {"name": "w4_err_switch_cte_map",
     "query": "WITH c AS (SELECT MAP{'a':1} AS m) SELECT switch('a', m) FROM c",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "CTE column case map is not constant"},
    {"name": "w4_err_switch_map_first_col",
     "query": "SELECT switch(MAP{'a': k}) FROM (VALUES (1)) t(k)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "map-first form with a column in the map is not constant"},
    {"name": "w4_err_switch_map_first_col_default",
     "query": "SELECT switch(MAP{'a': k}, 9) FROM (VALUES (1)) t(k)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "map-first 2-arg form with a column in the map is not constant"},
    {"name": "w4_err_switch_agg_map",
     "query": "SELECT switch('a', MAP{'a': sum(k)}) FROM (VALUES (1)) t(k)",
     "expect_error": "SWITCH expected a constant map for the cases",
     "note": "aggregate in case map is not constant"},
    {"name": "w4_err_cast_to_type_typearg",
     "query": "SELECT cast_to_type(5, make_type('VARCHAR'))",
     "expect_error": "Unimplemented type for cast (INTEGER -> TYPE)",
     "note": "cast_to_type cannot target TYPE values"},
    {"name": "w4_err_cast_to_type_null",
     "query": "SELECT cast_to_type(5, NULL)",
     "expect_error": "cast_to_type cannot be used to cast to NULL",
     "note": "cast_to_type rejects NULL target"},
    {"name": "w4_err_array_value_empty",
     "query": "SELECT array_value()",
     "expect_error": "array_value requires at least one argument",
     "note": "array_value needs at least one element"},
    {"name": "w4_err_struct_keys_tuple",
     "query": "SELECT struct_keys(row(1,'x'))",
     "expect_error": "struct_keys() expects a STRUCT",
     "note": "struct_keys rejects tuples"},
    {"name": "w4_err_map_duplicate_keys",
     "query": "SELECT map_from_entries([struct_pack(key := 1, value := 'a'), struct_pack(key := 1, value := 'b')])",
     "expect_error": "Map keys must be unique.",
     "note": "map_from_entries duplicate keys"},
    {"name": "w4_err_list_select_null_index",
     "query": "SELECT list_select([10,20],[NULL])",
     "expect_error": "NULLs are not allowed as list elements",
     "note": "list_select rejects NULL indexes"},
    {"name": "w4_err_slice_zero_step",
     "query": "SELECT list_slice([1,2,3], 1, 2, 0)",
     "expect_error": "Slice step cannot be zero",
     "note": "list_slice step 0"},
    {"name": "w4_err_make_type_unknown",
     "query": "SELECT make_type('BOGUS')",
     "expect_error": "Type with name BOGUS does not exist!",
     "note": "make_type unknown type name"},
    {"name": "w4_err_list_concat_bad_type",
     "query": "SELECT list_concat(1, 2)",
     "expect_error": "No function matches",
     "note": "list_concat requires lists"},
    {"name": "w4_err_bitstring_empty",
     "query": "SELECT bitstring('', 8)",
     "expect_error": "Cannot cast empty string to BIT",
     "note": "empty bitstring input"},
    {"name": "w4_err_set_bit_value",
     "query": "SELECT set_bit(BIT '0010', 0, 2)",
     "expect_error": "The new bit must be 1 or 0",
     "note": "set_bit validates new bit"},
    {"name": "w4_err_grade_up_scalar",
     "query": "SELECT grade_up(5)",
     "expect_error": "No function matches",
     "note": "grade_up requires a list"},
    {"name": "w4_err_struct_concat_null",
     "query": "SELECT struct_concat(NULL, struct_pack(a := 1))",
     "expect_error": "is not a STRUCT",
     "note": "struct_concat rejects NULL argument"},
    {"name": "w4_err_list_resize_negative",
     "query": "SELECT list_resize([1,2], -1)",
     "expect_error": "can't be cast",
     "note": "negative resize size is out of range for UINT64"},

    # ---- finding fixes: UTF-8 boundary safety ---------------------------------
    {"name": "w4_utf8_lower_upper_boundary",
     "query": "SELECT lower('ABCé'), upper('abc'), array_to_string(list_append(['é😀'], 'x'), '|'), ['é😀,x']",
     "note": "multibyte strings at char boundaries: lower/upper/list append/nested escape"},
    {"name": "w4_err_make_type_utf8",
     "query": "SELECT make_type('é')",
     "expect_error": "Type with name é does not exist!",
     "note": "make_type multibyte name is a clean Catalog error, no UTF-8 trap"},
    {"name": "w4_err_list_sort_utf8_order",
     "query": "SELECT list_sort([1,2],'é')",
     "expect_error": "unrecognized value",
     "note": "list_sort multibyte order literal is a clean error"},
    {"name": "w4_err_cast_to_type_utf8",
     "query": "SELECT cast_to_type('é', true)",
     "expect_error": "Could not convert string 'é' to BOOL",
     "note": "cast_to_type multibyte string to BOOL is a clean Conversion error"},

    # ---- finding fixes: list_aggregate literal return types -------------------
    {"name": "w4_list_aggregate_matrix",
     "query": "SELECT list_aggregate([1,2],'avg'), typeof(list_aggregate([1,2],'avg')), "
              "list_aggregate([1,2],'median'), typeof(list_aggregate([1,2],'median')), "
              "list_aggregate([1,2],'string_agg'), typeof(list_aggregate([1,2],'string_agg')), "
              "list_aggregate([1,2],'count'), typeof(list_aggregate([1,2],'count'))",
     "note": "avg->DOUBLE 1.5, median->DOUBLE 1.5, string_agg->VARCHAR '1,2', count->BIGINT"},
    {"name": "w4_list_aggregate_types_extended",
     "query": "SELECT list_aggregate([1.5,2.5],'sum'), typeof(list_aggregate([1.5,2.5],'sum')), "
              "list_aggregate([1.5,2.5],'median'), typeof(list_aggregate([1.5,2.5],'median')), "
              "list_aggregate([1,2],'sum_no_overflow'), typeof(list_aggregate([1,2],'sum_no_overflow')), "
              "list_aggregate([1,2],'fsum'), typeof(list_aggregate([1,2],'fsum')), "
              "list_aggregate([1,2],'product'), typeof(list_aggregate([1,2],'product'))",
     "note": "decimal sum/median keep DECIMAL, sum_no_overflow HUGEINT, fsum/product DOUBLE"},
    {"name": "w4_list_aggregate_aliases_values",
     "query": "SELECT list_aggregate([1,2],'mean'), list_aggregate([1,2],'arbitrary'), "
              "list_aggregate([1,2],'group_concat'), list_aggregate([1,2],'array_agg'), "
              "list_aggregate([true,false],'count_if'), typeof(list_aggregate([true,false],'count_if')), "
              "list_aggregate(['a','b','c'],'median')",
     "note": "aggregate aliases: mean/arbitrary/group_concat/array_agg/count_if/string median"},
    {"name": "w4_list_aggregate_signature_errors",
     "query": "SELECT list_aggregate([1,2],'bool_and')",
     "expect_error": "No matching aggregate function",
     "note": "bool_and rejects integer element type at bind"},
    {"name": "w4_list_aggregate_bit_error",
     "query": "SELECT list_aggregate(['a'],'bit_and')",
     "expect_error": "No matching aggregate function",
     "note": "bit_and rejects varchar element type at bind"},
    {"name": "w4_err_list_aggregate_nonconst",
     "query": "SELECT list_aggregate([1,2], x) FROM (VALUES ('sum')) t(x)",
     "expect_error": "must be a constant expression",
     "note": "list_aggregate aggregate name must be a constant"},
    {"name": "w4_err_list_aggregate_arity",
     "query": "SELECT list_aggregate([1,2])",
     "expect_error": "No function matches",
     "note": "list_aggregate requires 2 or 3 arguments"},
    {"name": "w4_err_list_aggregate_extra_arg",
     "query": "SELECT list_aggregate([1,2],'sum',1)",
     "expect_error": "No matching aggregate function",
     "note": "only string_agg accepts a third separator argument"},

    # ---- finding fixes: distinct/intersect ordering ---------------------------
    {"name": "w4_list_distinct_hash_order_multi",
     "query": "SELECT list_distinct([6,4,1,3]), list_distinct([1,2,3,4,5,6,7,8,9,10]), "
              "list_distinct([1,2,3,4,5,6,7,8,9,10,11,12,13]), "
              "array_to_string(list_distinct(['a','b','c','d','e','f']), ','), "
              "array_distinct([6,4,1,3]), list_distinct([[1],[2],[1]])",
     "note": "DuckDB sql_value_map_t iteration order (libstdc++ unordered_map, MurmurHash64)"},
    {"name": "w4_list_intersect_order_multi",
     "query": "SELECT list_intersect([3,1,2],[2,3,1]), list_intersect([1,2,3,4],[2,4]), "
              "list_intersect([2,4],[1,2,3,4]), list_intersect([1,2,3],[2,4,3]), "
              "list_intersect([NULL,1,2],[2,NULL,3]), list_intersect([[1,2],[3]],[[3],[1,2]])",
     "note": "DuckDB list_intersect hashes shorter side, iterates longer side (ties iterate right)"},

    # ---- finding fixes: missing overloads / validations -----------------------
    {"name": "w4_array_extract_struct_tuple",
     "query": "SELECT array_extract(struct_pack(a:=1),'a'), array_extract(struct_pack(A:=1),'a'), "
              "array_extract(row(1,'x'),2)",
     "note": "array_extract STRUCT (case-insensitive key) and TUPLE (1-based index)"},
    {"name": "w4_err_array_extract_struct_missing",
     "query": "SELECT array_extract(struct_pack(a:=1),'zz')",
     "expect_error": "Could not find key",
     "note": "array_extract struct missing key is a Binder error"},
    {"name": "w4_err_array_extract_struct_int_key",
     "query": "SELECT array_extract(struct_pack(a:=1), 1::INTEGER)",
     "expect_error": "struct_extract with an integer key can only be used on unnamed structs",
     "note": "named struct requires a string key"},
    {"name": "w4_bitstring_bit_and_widths",
     "query": "SELECT bitstring(BIT '1010', 8), bit_count(45::UBIGINT), typeof(bit_count(45::UBIGINT)), "
              "typeof(bit_count(NULL))",
     "note": "bitstring(BIT,INTEGER); bit_count(UBIGINT)->SMALLINT, bit_count(NULL)->TINYINT"},
    {"name": "w4_err_bitstring_bigint_len",
     "query": "SELECT bitstring(BIT '1010', 8::BIGINT)",
     "expect_error": "No function matches",
     "note": "bitstring only accepts narrow INTEGER length, not BIGINT"},
    {"name": "w4_xor_hugeint_uhugeint",
     "query": "SELECT xor(1::UHUGEINT, 2::UHUGEINT), typeof(xor(1::UHUGEINT,2::UHUGEINT)), "
              "xor(1::HUGEINT, 2), typeof(xor(1::HUGEINT,2)), "
              "xor(170141183460469231731687303715884105727::HUGEINT, 1::HUGEINT)",
     "note": "xor accepts HUGEINT/UHUGEINT and returns wide values"},
    {"name": "w4_err_map_from_entries_3_fields",
     "query": "SELECT map_from_entries([struct_pack(a:=1,b:=2,c:=3)])",
     "expect_error": "No function matches",
     "note": "map_from_entries requires exactly 2-field struct entries"},
    {"name": "w4_equi_width_bins_errors",
     "query": "SELECT equi_width_bins(0.0, 10.0, 0, true)",
     "expect_error": "there must be > 0 bins",
     "note": "equi_width_bins count <= 0 is Invalid Input"},
    {"name": "w4_err_equi_width_bins_max_lt_min",
     "query": "SELECT equi_width_bins(10.0, 0.0, 5, true)",
     "expect_error": "max value is smaller than min value",
     "note": "equi_width_bins max < min is Invalid Input"},
    {"name": "w4_switch_null_map_and_default",
     "query": "SELECT switch(NULL, MAP{1:2}), typeof(switch(NULL, MAP{1:2})), switch(NULL, MAP{1:2}, 9)",
     "note": "switch NULL key with map returns NULL/default"},
    {"name": "w4_map_contains_entry_null_value",
     "query": "SELECT map_contains_entry(map([1],[NULL]), 1, NULL), "
              "map_contains_entry(map([1,2],[NULL,20]), 1, NULL)",
     "note": "map NULL value matches NULL search value"},
    {"name": "w4_list_mode_ties",
     "query": "SELECT list_mode([1,1,2,2]), list_mode([1,2,2,3,3]), list_mode([3,3,1,1])",
     "note": "mode ties resolve to the smaller value"},
    {"name": "w4_err_list_slice_string_step",
     "query": "SELECT list_slice('abc', 1, 3, 2)",
     "expect_error": "Slice with steps has not been implemented for string types",
     "note": "string slices do not support steps"},
    {"name": "w4_err_list_slice_bound_conversion",
     "query": "SELECT list_slice([1,2,3], 'a', 2)",
     "expect_error": "Could not convert string 'a' to INT64",
     "note": "non-integer slice bound conversion error"},
    {"name": "w4_list_slice_decimal_bound",
     "query": "SELECT list_slice([1,2,3], 1.5, 2)",
     "note": "decimal bound rounds to BIGINT like DuckDB"},
    {"name": "w4_err_list_select_varchar_index",
     "query": "SELECT list_select([1,2,3], 'x')",
     "expect_error": "No function matches",
     "note": "list_select index list must be integer typed"},
    {"name": "w4_err_list_select_decimal_index",
     "query": "SELECT list_select([1,2,3], [1.5])",
     "expect_error": "No function matches",
     "note": "list_select rejects DECIMAL index lists"},
    {"name": "w4_list_element_coercion",
     "query": "SELECT array_extract(list_append([1],2.5),1), array_extract(list_append([1],2.5),2), "
              "typeof(list_append([1],2.5)), list_append([1],true), "
              "list_has([1],true), array_extract(list_pack(1,2.5),2), typeof(list_pack(1,2.5)), "
              "array_extract(array_value(1,2.5),2), typeof(array_value(1,2.5))",
     "note": "element coercion: decimal promotion, bool into integer"},
    {"name": "w4_err_list_append_varchar",
     "query": "SELECT list_append([1],'a')",
     "expect_error": "Cannot concatenate lists of types INTEGER[] and VARCHAR[]",
     "note": "list_append requires explicit cast between integer and varchar"},
    {"name": "w4_err_list_prepend_varchar",
     "query": "SELECT list_prepend('a',[1])",
     "expect_error": "Cannot concatenate lists of types VARCHAR[] and INTEGER[]",
     "note": "list_prepend error lists types in argument order"},
    {"name": "w4_err_list_pack_varchar",
     "query": "SELECT list_pack(1,'a')",
     "expect_error": "Could not convert string 'a' to INT32",
     "note": "list_pack coerces to first argument type"},
    {"name": "w4_err_array_value_varchar",
     "query": "SELECT array_value(1,'a')",
     "expect_error": "Cannot combine types INTEGER and VARCHAR - an explicit cast is required",
     "note": "array_value heterogeneous types need explicit cast"},
    {"name": "w4_err_list_has_varchar",
     "query": "SELECT list_has([1],'true')",
     "expect_error": "Could not convert string 'true' to INT32",
     "note": "list_has coerces needle to element type"},
    {"name": "w4_err_list_sum_varchar",
     "query": "SELECT list_sum(['1','2'])",
     "expect_error": "No matching aggregate function",
     "note": "sum bind rejects varchar elements"},
    {"name": "w4_err_list_avg_varchar",
     "query": "SELECT list_avg(['1','2'])",
     "expect_error": "No matching aggregate function",
     "note": "avg bind rejects varchar elements"},
    {"name": "w4_err_list_bool_and_int",
     "query": "SELECT list_bool_and([1,2])",
     "expect_error": "No matching aggregate function",
     "note": "bool_and bind requires BOOLEAN elements"},
    {"name": "w4_err_list_bit_and_varchar",
     "query": "SELECT list_bit_and(['a','b'])",
     "expect_error": "No matching aggregate function",
     "note": "bit_and bind rejects varchar elements"},
    {"name": "w4_list_median_varchar",
     "query": "SELECT list_median(['1','2']), typeof(list_median(['1','2'])), "
              "list_aggregate(['a','b','c'],'median')",
     "note": "median on strings is a binder-valid VARCHAR lower median"},

    # ---- finding fixes: NULL/arity/type machinery -----------------------------
    {"name": "w4_can_cast_implicitly_matrix",
     "query": "SELECT can_cast_implicitly(NULL,'INTEGER'), can_cast_implicitly('a',1), "
              "can_cast_implicitly('INTEGER','BIGINT'), "
              "can_cast_implicitly(NULL::INTEGER, NULL::BIGINT), "
              "can_cast_implicitly(NULL::BIGINT, NULL::INTEGER), "
              "can_cast_implicitly(NULL::INTEGER, NULL::VARCHAR)",
     "note": "runtime implicit-cast check: NULL source casts, numeric widening only"},
    {"name": "w4_constant_or_null_variadic",
     "query": "SELECT constant_or_null(1,2,3), constant_or_null(1,NULL,3), "
              "constant_or_null(1,2,3,NULL), constant_or_null(NULL,2)",
     "note": "constant_or_null variadic: returns arg0 unless any other arg is NULL"},
    {"name": "w4_err_assert_true_arity",
     "query": "SELECT assert_true(true,'x','y')",
     "expect_error": "Macro assert_true() does not support the supplied arguments",
     "note": "assert_true takes 1 or 2 arguments"},
    {"name": "w4_err_list_zip_arity",
     "query": "SELECT list_zip()",
     "expect_error": "Provide at least one argument to list_zip",
     "note": "list_zip requires at least one list"},
    {"name": "w4_err_array_zip_arity",
     "query": "SELECT array_zip()",
     "expect_error": "Provide at least one argument to array_zip",
     "note": "array_zip requires at least one array"},
    {"name": "w4_list_zip_truncate",
     "query": "SELECT array_length(list_zip([1,2],[3,4,5],true)), "
              "array_length(list_zip([1,2],[3,4,5])), "
              "array_extract(array_extract(list_zip([1,2],[3,4,5],true), 1), 1), "
              "array_extract(array_extract(list_zip([1,2],[3,4,5],true), 2), 2)",
     "note": "list_zip optional trailing truncate flag"},
    {"name": "w4_err_map_concat_arity",
     "query": "SELECT map_concat()",
     "expect_error": "please provide 2 or more maps",
     "note": "map_concat requires at least two maps"},
    {"name": "w4_err_map_concat_single",
     "query": "SELECT map_concat(MAP{1:2})",
     "expect_error": "please provide 2 or more maps",
     "note": "map_concat rejects a single map"},
    {"name": "w4_make_type_timestamp_tz",
     "query": "SELECT typeof(make_type('TIMESTAMP WITH TIME ZONE')), typeof(make_type('TIMESTAMPTZ'))",
     "note": "make_type resolves timestamp with time zone aliases"},
    {"name": "w4_err_make_type_decimal_args",
     "query": "SELECT make_type('decimal(10,2)')",
     "expect_error": "Type with name decimal(10,2) does not exist!",
     "note": "make_type does not parse parameterized DECIMAL names in DuckDB 2.0"},
    # ---- re-review fixes: sort-key hash order, literal aggregate matrix, ------
    # ---- overload/validation tail, NULL/type gaps ------------------------------
    {"name": "w4_distinct_sortkey_order",
     "query": "SELECT CAST(list_distinct([1,2,3,4,5,6,7,8,9,10]) AS VARCHAR), "
              "CAST(list_distinct([[1],[2],[3],[4],[5],[6],[7],[8],[9],[10]]) AS VARCHAR)",
     "note": "list_distinct order = libstdc++ unordered_map iteration over DuckDB hashes/sort keys"},
    {"name": "w4_distinct_sortkey_wide",
     "query": "SELECT CAST(list_distinct([5::UHUGEINT,2::UHUGEINT,3::UHUGEINT,1::UHUGEINT]) AS VARCHAR), "
              "CAST(list_distinct([1::DECIMAL(38,0),2::DECIMAL(38,0),3::DECIMAL(38,0),4::DECIMAL(38,0),5::DECIMAL(38,0)]) AS VARCHAR), "
              "CAST(list_distinct([5::HUGEINT,2::HUGEINT,3::HUGEINT,1::HUGEINT]) AS VARCHAR)",
     "note": "UHUGEINT/DECIMAL(38)/HUGEINT hash via sort-key blobs (no reverse fallback)"},
    {"name": "w4_distinct_sortkey_temporal_map",
     "query": "SELECT CAST(list_distinct([TIMESTAMP '2024-01-01 00:00:01', TIMESTAMP '2020-05-05 10:10:10', TIMESTAMP '1999-12-31 23:59:59', TIMESTAMP '2000-06-06 06:06:06']) AS VARCHAR), "
              "CAST(list_distinct([MAP{1:2},MAP{3:4},MAP{5:6},MAP{7:8},MAP{9:10}]) AS VARCHAR), "
              "CAST(list_intersect([[1],[2],[3],[4]],[[4],[5],[2]]) AS VARCHAR)",
     "note": "temporal raw-int hash, MAP entries sort-keyed as STRUCT(key,value)"},
    {"name": "w4_median_bool_temporal",
     "query": "SELECT list_median([true,false,true]), typeof(list_median([true,false,true])), "
              "CAST(list_median([TIMESTAMP '2024-01-01 00:00:00', TIMESTAMP '2024-01-03 12:00:00']) AS VARCHAR), "
              "CAST(list_median([TIME '01:00:00', TIME '03:00:00']) AS VARCHAR), "
              "typeof(list_median([DATE '2024-01-01', DATE '2024-01-04'])), "
              "CAST(list_median([DATE '2024-01-01', DATE '2024-01-04']) AS VARCHAR)",
     "note": "median BOOLEAN -> BOOLEAN, temporal median -> averaged TIMESTAMP/TIME"},
    {"name": "w4_median_avg_mad_interval",
     "query": "SELECT CAST(list_median([INTERVAL '1 day', INTERVAL '3 days']) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '1 day', INTERVAL '3 days']) AS VARCHAR), "
              "CAST(list_aggregate([TIMESTAMP '2024-01-01 00:00:00', TIMESTAMP '2024-01-03 12:00:00'],'mad') AS VARCHAR), "
              "typeof(list_aggregate([TIMESTAMP '2024-01-01 00:00:00', TIMESTAMP '2024-01-03 12:00:00'],'mad'))",
     "note": "temporal median/avg/mad -> day-normalized INTERVAL"},
    {"name": "w4_avg_temporal_types",
     "query": "SELECT typeof(list_avg([TIMESTAMP '2024-01-01 00:00:00', TIMESTAMP '2024-01-03 12:00:00'])), "
              "CAST(list_avg([TIME '01:00:00', TIME '03:00:00']) AS VARCHAR), "
              "typeof(list_avg([TIMESTAMP_NS '2024-01-01 00:00:00.000000001', TIMESTAMP_NS '2024-01-01 00:00:00.000000003']))",
     "note": "avg TIMESTAMP -> TIMESTAMP, TIME -> TIME, TIMESTAMP_NS -> TIMESTAMP_NS"},
    {"name": "w4_string_agg_temporal",
     "query": "SELECT list_string_agg([DATE '2024-01-01', DATE '2024-02-02']), "
              "list_string_agg([TIMESTAMP '2024-01-01 10:00:00']), "
              "list_aggregate([TIME '09:30:00'], 'string_agg', '-'), "
              "list_aggregate([1,2,3],'string_agg',NULL), "
              "list_aggregate([DATE '2024-01-01'],'string_agg',NULL)",
     "note": "string_agg ISO-formats temporal elements; NULL separator defaults to ','"},
    {"name": "w4_group_concat_listagg_literal",
     "query": "SELECT group_concat([DATE '2024-01-01']), listagg([1,2]), group_concat([1,2,3])",
     "note": "bare group_concat/listagg over a list literal = 1-row aggregate (list cast)"},
    {"name": "w4_empty_agg_null",
     "query": "SELECT list_aggregate([], 'count_if'), list_aggregate([], 'array_agg'), "
              "list_aggregate([], 'histogram'), list_aggregate([], 'median')",
     "note": "aggregates over zero rows are NULL (only count() itself yields 0)"},
    {"name": "w4_arbitrary_vs_any_value",
     "query": "SELECT list_aggregate([NULL,2,4],'arbitrary'), list_aggregate([NULL,2,4],'any_value'), "
              "list_aggregate([1,2,3],'arbitrary')",
     "note": "arbitrary = first value INCLUDING NULL; any_value skips NULLs"},
    {"name": "w4_sum_uhugeint_double",
     "query": "SELECT list_sum([1::UHUGEINT,2::UHUGEINT]), typeof(list_sum([1::UHUGEINT,2::UHUGEINT]))",
     "note": "sum(UHUGEINT[]) is DOUBLE per DuckDB"},
    {"name": "w4_zip_truncate_flag",
     "query": "SELECT CAST(list_zip([1,2],[3,4,5],false) AS VARCHAR), CAST(list_zip([1,2],[3,4,5],true) AS VARCHAR), "
              "array_length(list_zip([1,2],[3,4,5],false))",
     "note": "3rd arg false pads with NULL; non-bool 3rd arg zips as another list"},
    {"name": "w4_list_pack_literal_unify",
     "query": "SELECT typeof(list_pack('1',2)), list_pack('1',2), CAST(list_pack('a','b') AS VARCHAR)",
     "note": "string literals convert to the unified non-string type"},
    {"name": "w4_list_resize_fill_cast",
     "query": "SELECT list_resize([1,2],4,2.5), list_resize([1,2],4,2.4), "
              "CAST(list_resize(['a'],4,2.5) AS VARCHAR)",
     "note": "fill casts to the element type: DECIMAL rounds half away, 2.5 -> '2.5'"},
    {"name": "w4_array_pop_back_varchar",
     "query": "SELECT array_pop_back('abc'), array_pop_front('abc'), typeof(array_pop_back('a'))",
     "note": "array_pop_back/front keep DuckDB's VARCHAR overload"},
    {"name": "w4_null_type_gaps",
     "query": "SELECT typeof(constant_or_null(1,NULL,3)), typeof(constant_or_null(1,2,3,NULL)), "
              "typeof(list_sort(NULL)), typeof(list_distinct(NULL)), typeof(list_reverse(NULL)), "
              "typeof(list_slice(NULL,1,2)), typeof(list_concat(NULL)), typeof(list_select(NULL,[1])), "
              "typeof(list_resize(NULL,2)), typeof(flatten(NULL)), typeof(list_reverse_sort(NULL)), "
              "typeof(equi_width_bins(NULL,1.0,2,true))",
     "note": "NULL arguments give plain NULL result types, not NULL[]"},
    {"name": "w4_null_type_gaps2",
     "query": "SELECT typeof(list_element(NULL,1)), typeof(array_extract(NULL,1)), "
              "typeof(array_extract([1,2],NULL)), typeof(xor(NULL,NULL)), "
              "typeof(map_from_entries(NULL)), typeof(map_concat(NULL,NULL)), "
              "typeof(struct_values(NULL))",
     "note": "array_extract(NULL,1) -> VARCHAR; xor(NULL,NULL) -> BIGINT; map/struct NULL"},
    {"name": "w4_replace_type_null",
     "query": "SELECT replace_type({'a':1}, 'a', NULL)",
     "expect_error": "replace_type cannot be used to replace type with NULL",
     "note": "replace_type with a NULL target type is Invalid Input"},
    {"name": "w4_err_list_pack_unconvertible",
     "query": "SELECT list_pack('a',true)",
     "expect_error": "Could not convert string 'a' to BOOL",
     "note": "string literal that cannot cast to the unified type"},
    {"name": "w4_err_list_pack_unconvertible_int",
     "query": "SELECT list_pack('a',1)",
     "expect_error": "Could not convert string 'a' to INT32",
     "note": "string literal that cannot cast to INT32"},
    {"name": "w4_err_list_has_deduce",
     "query": "SELECT list_has(['a'],1)",
     "expect_error": "Cannot deduce template type 'T'",
     "note": "needle incompatible with the inferred element type"},
    {"name": "w4_err_list_has_deduce_indexof",
     "query": "SELECT list_indexof(['a'],1)",
     "expect_error": "Cannot deduce template type 'T'",
     "note": "indexof uses the same template binder as list_has"},
    {"name": "w4_err_needle_conversion",
     "query": "SELECT list_indexof([1,2],'a')",
     "expect_error": "Could not convert string 'a' to INT32",
     "note": "unparseable string needle -> Conversion error with short type name"},
    {"name": "w4_err_extract_index_conversion",
     "query": "SELECT array_extract([1,2],'a')",
     "expect_error": "Could not convert string 'a' to INT64",
     "note": "index targets INT64"},
    {"name": "w4_err_extract_no_match",
     "query": "SELECT list_element([1,2],1.5)",
     "expect_error": "No function matches the given name and argument types",
     "note": "non-integer index type is a no-match binder error"},
    {"name": "w4_err_array_length_index",
     "query": "SELECT array_length([1,2,3],'a')",
     "expect_error": "Could not convert string 'a' to INT64",
     "note": "array_length 2nd argument type validation"},
    {"name": "w4_err_array_extract_varchar_bool",
     "query": "SELECT array_extract('a',true)",
     "expect_error": "No function matches the given name and argument types",
     "note": "array_extract(STRING, BOOLEAN) has no overload"},
    {"name": "w4_err_list_resize_fill",
     "query": "SELECT list_resize([1,2],4,'a')",
     "expect_error": "Could not convert string 'a' to INT32",
     "note": "fill cast to element type with short type names"},
    {"name": "w4_err_bit_position_ints",
     "query": "SELECT bit_position(1,2)",
     "expect_error": "No function matches the given name and argument types",
     "note": "bit_position requires BIT arguments"},
    {"name": "w4_err_equi_width_bins_nice",
     "query": "SELECT equi_width_bins(0.0,10.0,5,1)",
     "expect_error": "No function matches the given name and argument types",
     "note": "4th argument must be BOOLEAN"},
    {"name": "w4_err_array_to_string_sep",
     "query": "SELECT array_to_string([1,2],1)",
     "expect_error": "No matching aggregate function",
     "note": "non-VARCHAR separator binds through string_agg's candidate list"},
    {"name": "w4_err_vec_null_null",
     "query": "SELECT list_distance(NULL,NULL)",
     "expect_error": "Could not choose a best candidate function",
     "note": "(NULL,NULL) cannot pick FLOAT vs DOUBLE overload"},
    {"name": "w4_err_agg_count_if_int",
     "query": "SELECT list_aggregate([1,2,3],'count_if')",
     "expect_error": "No matching aggregate function",
     "note": "count_if over INTEGER elements"},
    {"name": "w4_err_list_aggregate_null_name",
     "query": "SELECT list_aggregate([1,2],NULL)",
     "expect_error": "Aggregate Function with name NULL does not exist!",
     "note": "NULL function_name reaches the catalog"},
    {"name": "w4_err_list_aggregate_sep_type",
     "query": "SELECT list_aggregate([1,2,3],'string_agg',1)",
     "expect_error": "No matching aggregate function",
     "note": "non-VARCHAR separator"},
    # ---- re-review-2 fixes: DECIMAL hash, temporal agg types, group_concat,
    # ---- arbitrary, array_to_string temporal, NULL agg types, NULL name, needles, list_pack
    {"name": "w4_decimal_distinct_scales",
     "query": "SELECT CAST(list_distinct([7.5::DECIMAL(4,1),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(9,1),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(18,1),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(19,1),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(20,2),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(38,1),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(38,10),3.5,9.5,1.5,5.5,2.5]) AS VARCHAR), "
              "CAST(list_distinct([7.5::DECIMAL(38,0),3.5::DECIMAL(38,0),9.5::DECIMAL(38,0),1.5::DECIMAL(38,0),5.5::DECIMAL(38,0),2.5::DECIMAL(38,0)]) AS VARCHAR)",
     "note": "DECIMAL distinct hashes/sorts the raw unscaled payload at every width/scale"},
    {"name": "w4_temporal_agg_types2",
     "query": "SELECT typeof(list_avg([DATE '2024-01-01', DATE '2024-01-03'])), "
              "CAST(list_avg([DATE '2024-01-01', DATE '2024-01-03']) AS VARCHAR), "
              "typeof(list_avg([TIMESTAMP_S '2024-01-01 00:00:00', TIMESTAMP_S '2024-01-01 00:00:02'])), "
              "typeof(list_avg([TIMESTAMP_MS '2024-01-01 00:00:00', TIMESTAMP_MS '2024-01-01 00:00:02'])), "
              "typeof(list_avg([TIMESTAMPTZ '2024-01-01 00:00:00+00', TIMESTAMPTZ '2024-01-03 12:00:00+00'])), "
              "typeof(list_avg([TIME_NS '01:00:00.000000001', TIME_NS '01:00:00.000000003'])), "
              "CAST(list_avg([TIME_NS '01:00:00.000000001', TIME_NS '01:00:00.000000003']) AS VARCHAR), "
              "typeof(list_median([TIMESTAMP_S '2024-01-01 00:00:00', TIMESTAMP_S '2024-01-01 00:00:02'])), "
              "CAST(list_median([TIMESTAMP_S '2024-01-01 00:00:00', TIMESTAMP_S '2024-01-01 00:00:01']) AS VARCHAR), "
              "typeof(list_median([TIME_NS '01:00:00.000000001', TIME_NS '01:00:00.000000003'])), "
              "CAST(list_median([TIME_NS '01:00:00.000000001', TIME_NS '01:00:00.000000003']) AS VARCHAR)",
     "note": "avg DATE/TS_S/TS_MS -> TIMESTAMP_NS; median TS_S -> TIMESTAMP_S; TIME_NS preserved"},
    {"name": "w4_group_concat_agg_basics",
     "query": "SELECT group_concat(1), group_concat(1::INTEGER,'|'), typeof(group_concat(1))",
     "note": "group_concat is the string_agg aggregate, not a list scalar"},
    {"name": "w4_group_concat_agg_rows",
     "query": "SELECT group_concat(x,'|'), listagg(x,'|'), group_concat(x) FROM (VALUES (1),(2)) t(x)",
     "note": "one-row aggregation over input rows for group_concat/listagg"},
    {"name": "w4_err_group_concat_sep_type",
     "query": "SELECT group_concat(x, 1) FROM (VALUES (1)) t(x)",
     "expect_error": "No function matches",
     "note": "non-VARCHAR separator binder error"},
    {"name": "w4_list_aggregate_arbitrary_null",
     "query": "SELECT list_aggregate([NULL,NULL],'arbitrary'), typeof(list_aggregate([NULL,NULL],'arbitrary')), "
              "list_aggregate([],'arbitrary'), typeof(list_aggregate([],'arbitrary'))",
     "note": "arbitrary binds on NULL-element lists and returns NULL"},
    {"name": "w4_array_to_string_temporal",
     "query": "SELECT array_to_string([DATE '2024-01-01', DATE '2024-01-02'],'|'), "
              "array_to_string([TIME '01:00:00', TIME '03:30:00'],'|'), "
              "array_to_string([TIMESTAMP '2024-01-01 10:00:00', TIMESTAMP '2024-01-02 11:30:00'],'|')",
     "note": "array_to_string formats temporal elements as ISO, not raw epoch ticks"},
    {"name": "w4_null_agg_macro_types",
     "query": "SELECT typeof(list_median(NULL)), typeof(list_sum(NULL)), typeof(list_avg(NULL)), "
              "typeof(list_count(NULL)), typeof(list_string_agg(NULL)), typeof(list_histogram(NULL)), "
              "typeof(list_product(NULL)), typeof(list_approx_count_distinct(NULL)), "
              "typeof(list_bit_and(NULL)), typeof(list_bool_and(NULL)), typeof(list_entropy(NULL)), "
              "typeof(list_mad(NULL))",
     "note": "list_* aggregate macros over NULL are plain NULL"},
    {"name": "w4_null_agg_aggregate_types",
     "query": "SELECT typeof(list_aggregate(NULL,'sum')), typeof(list_aggregate(NULL,'count')), "
              "typeof(list_aggregate(NULL,'histogram')), typeof(list_aggregate(NULL,'array_agg')), "
              "typeof(list_aggregate(NULL,'string_agg')), typeof(list_aggregate(NULL,'avg')), "
              "typeof(list_aggregate(NULL,'median')), typeof(list_aggregate(NULL,'bool_and'))",
     "note": "list_aggregate over NULL list is plain NULL for every aggregate name"},
    {"name": "w4_list_aggregate_null_list",
     "query": "SELECT list_aggregate(NULL,'arbitrary'), list_aggregate(NULL,NULL), list_aggregate(NULL,'sum')",
     "note": "NULL list short-circuits before aggregate-name validation"},
    {"name": "w4_err_list_aggregate_null_name_3arg",
     "query": "SELECT list_aggregate([1,2],NULL,',')",
     "expect_error": "Aggregate Function with name NULL does not exist!",
     "note": "NULL function_name 3-arg reaches catalog name NULL"},
    {"name": "w4_err_list_aggr_null_name",
     "query": "SELECT list_aggr([1,2],NULL)",
     "expect_error": "Aggregate Function with name NULL does not exist!",
     "note": "list_aggr NULL function_name catalog error"},
    {"name": "w4_err_array_aggregate_null_name",
     "query": "SELECT array_aggregate([1,2],NULL,',')",
     "expect_error": "Aggregate Function with name NULL does not exist!",
     "note": "array_aggregate NULL function_name catalog error"},
    {"name": "w4_err_array_aggr_null_name",
     "query": "SELECT array_aggr([1,2],NULL)",
     "expect_error": "Aggregate Function with name NULL does not exist!",
     "note": "array_aggr NULL function_name catalog error"},
    {"name": "w4_err_aggregate_null_name",
     "query": "SELECT aggregate([1,2],NULL)",
     "expect_error": "Aggregate Function with name NULL does not exist!",
     "note": "aggregate NULL function_name catalog error"},
    {"name": "w4_needle_index_conversions",
     "query": "SELECT list_indexof([1,2],'1'), array_extract([1,2],'1'), list_element([1,2],'2'), "
              "list_has([1,2],1.5), list_indexof([1,2],1.5), list_has([1,2],2.0), "
              "list_has([true,false],1), list_has([true,false],0), list_has([true,false],2), "
              "list_indexof([true,false],1), list_has([1,2],'1.5'), list_indexof([1,2],'1.5')",
     "note": "string index/needle casts, DECIMAL needles compare without rounding, int->bool"},
    {"name": "w4_list_pack_literal_casts",
     "query": "SELECT CAST(list_pack('2.5',1) AS VARCHAR), "
              "CAST(list_pack('2024-01-01',DATE '2024-01-01') AS VARCHAR), "
              "typeof(list_pack('2024-01-01',DATE '2024-01-01')), "
              "CAST(list_pack('1.5',1::FLOAT) AS VARCHAR), "
              "CAST(list_pack('1.5',1.25) AS VARCHAR), "
              "CAST(list_pack('true',false) AS VARCHAR)",
     "note": "string literal casts to inferred T: round-to-int, DATE, FLOAT, DECIMAL, BOOL"},
    {"name": "w4_err_list_pack_range_tiny",
     "query": "SELECT list_pack('300',1::TINYINT)",
     "expect_error": "Could not convert string '300' to INT8",
     "note": "string literal range-checked against TINYINT"},
    {"name": "w4_err_list_pack_range_tiny_cast",
     "query": "SELECT CAST(list_pack('300',1::TINYINT) AS VARCHAR)",
     "expect_error": "Could not convert string '300' to INT8",
     "note": "range error occurs at bind time, also inside CAST AS VARCHAR"},
    # ---- re-review-3 fixes: INTERVAL avg/median field preservation, VARCHAR indexes
    {"name": "w4_interval_avg_months_days",
     "query": "SELECT CAST(list_avg([INTERVAL 1 MONTH, INTERVAL 3 MONTH]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 1 MONTH, INTERVAL 2 MONTH]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 1 YEAR, INTERVAL 3 YEAR]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 1 MONTH]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 1 MONTH, INTERVAL 15 DAYS]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 1 MONTH, INTERVAL 1 DAY]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 1 YEAR, INTERVAL 1 MONTH, INTERVAL 1 DAY]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL 29 DAYS, INTERVAL 31 DAYS]::INTERVAL[]) AS VARCHAR)",
     "note": "interval avg keeps months, remainder months -> days at 30/count"},
    {"name": "w4_interval_avg_neg_micros",
     "query": "SELECT CAST(list_avg([INTERVAL '-1 month', INTERVAL '-2 months']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '1 month', INTERVAL '-2 months']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '-1 day', INTERVAL '-3 days']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '1 month', INTERVAL '-1 day']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '-1 month', INTERVAL '1 month']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '2 microseconds', INTERVAL '1 microsecond', INTERVAL '1 microsecond', INTERVAL '1 microsecond']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '1 month', INTERVAL '1 microsecond']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_avg([INTERVAL '1 year', INTERVAL '1 microsecond']::INTERVAL[]) AS VARCHAR)",
     "note": "negative field division truncates; micros remainder is kept verbatim (q+rem)"},
    {"name": "w4_interval_avg_types_nulls",
     "query": "SELECT typeof(list_avg([INTERVAL 1 MONTH]::INTERVAL[])), "
              "list_avg([]::INTERVAL[]), typeof(list_avg([]::INTERVAL[])), "
              "CAST(list_avg([NULL, INTERVAL 2 MONTH]::INTERVAL[]) AS VARCHAR)",
     "note": "interval list_avg type and NULL/empty handling"},
    {"name": "w4_interval_median_months_days",
     "query": "SELECT CAST(list_median([INTERVAL 1 MONTH, INTERVAL 3 MONTH]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL 1 MONTH, INTERVAL 2 MONTH]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL 1 MONTH, INTERVAL 2 MONTH, INTERVAL 3 MONTH]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '1 month', INTERVAL '1 month', INTERVAL '1 month', INTERVAL '2 months']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '1 month', INTERVAL '2 months', INTERVAL '3 months', INTERVAL '4 months', INTERVAL '5 months']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL 1 MONTH, INTERVAL 15 DAYS]::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '1 month 1 day', INTERVAL '1 month 2 days']::INTERVAL[]) AS VARCHAR)",
     "note": "interval median: odd keeps middle raw value (months), even interpolates -> days"},
    {"name": "w4_interval_median_neg_micros",
     "query": "SELECT CAST(list_median([INTERVAL '1 microsecond', INTERVAL '2 microseconds']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '-1 microsecond', INTERVAL '-2 microseconds']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '-1 microsecond', INTERVAL '0 microseconds']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '1 day', INTERVAL '1 day', INTERVAL '2 days', INTERVAL '2 days']::INTERVAL[]) AS VARCHAR), "
              "CAST(list_median([INTERVAL '-1 month', INTERVAL '3 months']::INTERVAL[]) AS VARCHAR)",
     "note": "interval median even interpolation llround half away from zero"},
    {"name": "w4_varchar_index_literals",
     "query": "SELECT array_extract('abc','2'), list_element('abc','2'), array_extract('abc','2.5'), "
              "list_element('abc',' 2 '), array_extract('abc','+2'), array_extract('abc','-1'), "
              "'[' || list_element('abc','0') || ']', '[' || array_extract('abc',0) || ']', list_element('abc',-1), "
              "list_element('abc',NULL), list_element(NULL,'1'), '[' || list_element('',1) || ']', "
              "list_element([1,2,3],'2'), list_element(['a','b','c'],'-1'), "
              "list_element('a\u00e9\U0001F600z',3), typeof(array_extract('abc','2'))",
     "note": "string formula indexes cast VARCHAR literals to BIGINT; NULL/0/negative/unicode"},
    {"name": "w4_err_varchar_index_literals",
     "query": "SELECT array_extract('abc','a')",
     "expect_error": "Could not convert string 'a' to INT64",
     "note": "unparseable VARCHAR index on VARCHAR"},
    {"name": "w4_err_varchar_index_empty",
     "query": "SELECT list_element('abc','')",
     "expect_error": "Could not convert string '' to INT64",
     "note": "empty VARCHAR index on VARCHAR"},
    {"name": "w4_err_index_decimal_nomatch",
     "query": "SELECT list_element('abc',1.5)",
     "expect_error": "No function matches the given name and argument types",
     "note": "DECIMAL index has no VARCHAR overload"},
    {"name": "w4_err_index_double_nomatch",
     "query": "SELECT array_extract('abc', 2.0::DOUBLE)",
     "expect_error": "No function matches the given name and argument types",
     "note": "DOUBLE index has no VARCHAR overload"},
    {"name": "w4_err_index_bool_nomatch",
     "query": "SELECT list_element('abc', true)",
     "expect_error": "No function matches the given name and argument types",
     "note": "BOOLEAN index has no VARCHAR overload"},
    {"name": "w4_err_index_hugeint_nomatch",
     "query": "SELECT array_extract('abc', 2::HUGEINT)",
     "expect_error": "No function matches the given name and argument types",
     "note": "HUGEINT cannot implicitly cast to BIGINT"},
    {"name": "w4_err_varchar_index_range_hi",
     "query": "SELECT array_extract('abc', 4294967296::BIGINT)",
     "expect_error": "Substring offset outside of supported range (> 4294967295)",
     "note": "VARCHAR index beyond uint32 range is Out of Range"},
    {"name": "w4_err_varchar_index_range_lo",
     "query": "SELECT list_element('abc', -4294967297::BIGINT)",
     "expect_error": "Substring offset outside of supported range (< -4294967296)",
     "note": "VARCHAR index below -uint32 max is Out of Range"},
    # ---- re-review boundary fixes: integer cast overflow, unsigned/HUGEINT needles, NULL index types
    {"name": "w4_cast_int_boundary_ok",
     "query": "SELECT CAST('-128' AS TINYINT), CAST('127' AS TINYINT), CAST('000127' AS TINYINT), CAST(' 127 ' AS TINYINT), "
              "CAST('-32768' AS SMALLINT), CAST('32767' AS SMALLINT), CAST('-2147483648' AS INTEGER), "
              "CAST('2147483647' AS INTEGER), CAST('-9223372036854775808' AS BIGINT), "
              "CAST('9223372036854775807' AS BIGINT), CAST('0009223372036854775807' AS BIGINT), "
              "CAST(' 9223372036854775807 ' AS BIGINT)",
     "note": "integer text casts accept boundary values, leading zeros and whitespace"},
    {"name": "w4_cast_uint_boundary_ok",
     "query": "SELECT CAST('0' AS UTINYINT), CAST('255' AS UTINYINT), CAST('65535' AS USMALLINT), "
              "CAST('4294967295' AS UINTEGER), CAST('18446744073709551615' AS UBIGINT), "
              "CAST('00018446744073709551615' AS UBIGINT), CAST(' 18446744073709551615 ' AS UBIGINT)",
     "note": "unsigned integer boundary strings, leading zeros and whitespace"},
    {"name": "w4_err_cast_i64_below_min",
     "query": "SELECT CAST('-9223372036854775809' AS BIGINT)",
     "expect_error": "Could not convert string '-9223372036854775809' to",
     "note": "pure integer below INT64_MIN is Conversion, not f64-rounded to INT64_MIN"},
    {"name": "w4_err_cast_i64_below_min_roundedge",
     "query": "SELECT CAST('-9223372036854776832' AS BIGINT)",
     "expect_error": "Could not convert string '-9223372036854776832' to",
     "note": "values rounding to INT64_MIN in f64 still fail conversion"},
    {"name": "w4_err_cast_uint_big",
     "query": "SELECT CAST('18446744073709551616' AS UBIGINT)",
     "expect_error": "Could not convert string '18446744073709551616' to",
     "note": "unsigned overflow string is Conversion"},
    {"name": "w4_err_extract_string_index_below_i64",
     "query": "SELECT array_extract('abc', '-9223372036854775809')",
     "expect_error": "Could not convert string '-9223372036854775809' to INT64",
     "note": "string index below INT64_MIN is Conversion, not Out of Range"},
    {"name": "w4_err_extract_string_index_roundedge",
     "query": "SELECT array_extract('abc', '-9223372036854776000')",
     "expect_error": "Could not convert string '-9223372036854776000' to INT64",
     "note": "f64-rounding edge string index still Conversion"},
    {"name": "w4_err_list_element_index_below_i64",
     "query": "SELECT list_element([1,2,3], '-9223372036854775809')",
     "expect_error": "Could not convert string '-9223372036854775809' to INT64",
     "note": "list element string index below INT64_MIN is Conversion"},
    {"name": "w4_err_list_pack_i64_below_min",
     "query": "SELECT list_pack(1::BIGINT, '-9223372036854775809')",
     "expect_error": "Could not convert string '-9223372036854775809' to INT64",
     "note": "list_pack literal cast uses strict integer range"},
    {"name": "w4_needles_unsigned_hugeint",
     "query": "SELECT list_indexof([1,2,3], 2::UTINYINT), list_position([1,2,3], 2::USMALLINT), "
              "array_indexof([1,2,3], 2::UINTEGER), array_position([1,2,3], 2::UBIGINT), "
              "list_indexof([1,2,3], 2::HUGEINT), list_indexof([1,2,3], 2::UHUGEINT), "
              "list_has([1,2,3], 2::UBIGINT), list_indexof([1,2,3], 18446744073709551615::UBIGINT), "
              "list_indexof([1,2,3], (-1)::HUGEINT)",
     "note": "unsigned/HUGEINT needles bind to integer lists with 1-based match or NULL"},
    {"name": "w4_err_uhugeint_needle_range",
     "query": "SELECT list_indexof([1,2,3], 18446744073709551615::UHUGEINT)",
     "expect_error": "Type UINT128 with value 18446744073709551615 can't be cast because the value is out of range for the destination type INT64",
     "note": "UHUGEINT needle unified to BIGINT fails conversion when out of range"},
    {"name": "w4_err_nonliteral_varchar_needle",
     "query": "SELECT list_indexof([1,2,3], concat('2'))",
     "expect_error": "Cannot deduce template type 'T' in function: 'list_indexof(T[], T) -> INTEGER'",
     "note": "non-literal VARCHAR needle is a template binder error, not Conversion of 'VARCHAR'"},
    {"name": "w4_err_nonliteral_varchar_extract",
     "query": "SELECT array_extract([1,2,3], concat('2'))",
     "expect_error": "No function matches the given name and argument types 'array_extract(INTEGER[], VARCHAR)'",
     "note": "non-literal VARCHAR index has no overload"},
    {"name": "w4_null_index_varchar_type",
     "query": "SELECT typeof(array_extract('abc',NULL)), typeof(list_element('abc',NULL)), "
              "typeof(array_extract(NULL::VARCHAR,NULL)), typeof(list_element(NULL,NULL)), "
              "typeof(array_extract([1,2,3],NULL)), typeof(array_extract(NULL::INTEGER[],NULL)), "
              "typeof(list_element('abc',NULL::BIGINT)), array_extract('abc',NULL), list_element('abc',NULL)",
     "note": "NULL index keeps VARCHAR overload type; numeric list NULL index is NULL type"},
    # ---- re-review-5: NULL index base checks, typed NULL struct/tuple keys, empty-list narrowing
    {"name": "w4_err_uhugeint_needle_empty_indexof",
     "query": "SELECT list_indexof([]::INTEGER[], 18446744073709551616::UHUGEINT)",
     "expect_error": "Type UINT128 with value 18446744073709551616 can't be cast because the value is out of range for the destination type INT64",
     "note": "empty list still narrows UHUGEINT needle to INT64"},
    {"name": "w4_err_uhugeint_needle_null_tiny",
     "query": "SELECT list_indexof(NULL::TINYINT[], 18446744073709551616::UHUGEINT)",
     "expect_error": "Type UINT128 with value 18446744073709551616 can't be cast because the value is out of range for the destination type INT16",
     "note": "NULL typed TINYINT list narrows UHUGEINT needle to INT16"},
    {"name": "w4_err_uhugeint_needle_null_only",
     "query": "SELECT list_indexof([NULL]::INTEGER[], 18446744073709551616::UHUGEINT)",
     "expect_error": "Type UINT128 with value 18446744073709551616 can't be cast because the value is out of range for the destination type INT64",
     "note": "NULL-only list narrows needle"},
    {"name": "w4_err_uhugeint_needle_empty_has",
     "query": "SELECT list_has([]::INTEGER[], 18446744073709551616::UHUGEINT)",
     "expect_error": "Type UINT128 with value 18446744073709551616 can't be cast because the value is out of range for the destination type INT64",
     "note": "list_has empty list still narrows needle"},
    {"name": "w4_err_uhugeint_needle_empty_has_all",
     "query": "SELECT list_has_all([]::INTEGER[], [18446744073709551616::UHUGEINT])",
     "expect_error": "Type UINT128 with value 18446744073709551616 can't be cast because the value is out of range for the destination type INT64",
     "note": "list_has_all narrows needle elements before matching"},
    {"name": "w4_err_uhugeint_needle_empty_has_any_tiny",
     "query": "SELECT list_has_any([]::TINYINT[], [32768::UHUGEINT])",
     "expect_error": "Type UINT128 with value 32768 can't be cast because the value is out of range for the destination type INT16",
     "note": "list_has_any narrows needles against TINYINT list to INT16"},
    {"name": "w4_uhugeint_needle_empty_bounds",
     "query": "SELECT list_has([]::SMALLINT[], 2147483647::UHUGEINT), list_has([]::TINYINT[], 32767::UHUGEINT), "
              "list_has([]::INTEGER[], 9223372036854775807::UHUGEINT), "
              "list_has([]::BIGINT[], 170141183460469231731687303715884105727::UHUGEINT), "
              "list_has([NULL]::INTEGER[], 9223372036854775807::UHUGEINT), "
              "list_has_all([]::INTEGER[], [NULL]::UHUGEINT[]), list_has_any([]::INTEGER[], [NULL]::UHUGEINT[]), "
              "list_indexof([]::INTEGER[], NULL::UHUGEINT)",
     "note": "in-range UHUGEINT boundaries and NULL-only needles on empty lists"},
    {"name": "w4_err_null_index_scalar_base",
     "query": "SELECT array_extract(1, NULL)",
     "expect_error": "No function matches the given name and argument types",
     "note": "scalar base with NULL index has no overload"},
    {"name": "w4_err_null_index_struct_list_element",
     "query": "SELECT list_element({'a':1}, NULL)",
     "expect_error": "No function matches the given name and argument types",
     "note": "struct base has no list_element overload"},
    {"name": "w4_err_null_index_tuple_list_element",
     "query": "SELECT list_element((1,2), NULL)",
     "expect_error": "No function matches the given name and argument types",
     "note": "tuple base has no list_element overload"},
    {"name": "w4_err_null_index_map_extract",
     "query": "SELECT array_extract(MAP {'a':1}, NULL)",
     "expect_error": "No function matches the given name and argument types",
     "note": "MAP base has no array_extract overload"},
    {"name": "w4_err_null_index_bit_extract",
     "query": "SELECT array_extract('1010'::BIT, NULL)",
     "expect_error": "No function matches the given name and argument types",
     "note": "BIT base has no array_extract overload"},
    {"name": "w4_err_null_index_null_list_element_varchar",
     "query": "SELECT list_element(NULL, NULL::VARCHAR)",
     "expect_error": "No function matches the given name and argument types",
     "note": "non-literal VARCHAR index has no list_element overload"},
    {"name": "w4_null_index_valid_bases",
     "query": "SELECT array_extract('abc',NULL), list_element('abc',NULL), array_extract(NULL,NULL), "
              "list_element(NULL,NULL::BIGINT), array_extract([]::INTEGER[],NULL), "
              "list_element([1,2],NULL), array_extract({'a':1},NULL), array_extract((1,2),NULL), "
              "array_extract(NULL,'a'), typeof(array_extract('abc',NULL)), "
              "typeof(array_extract([1,2],NULL)), typeof(array_extract({'a':1},NULL))",
     "note": "valid bases with NULL index keep NULL/VARCHAR results"},
    {"name": "w4_typed_null_keys_struct_tuple",
     "query": "SELECT typeof(array_extract({'a':1},NULL::VARCHAR)), "
              "typeof(array_extract((1,2),NULL::BIGINT)), typeof(array_extract((1,2),NULL::INTEGER)), "
              "typeof(array_extract((1,2),NULL::SMALLINT)), "
              "typeof(array_extract((NULL::INTEGER,'x'),NULL::BIGINT)), "
              "typeof(array_extract({'a':NULL::INTEGER},NULL::VARCHAR)), "
              "typeof(array_extract((1,2),NULL)), typeof(array_extract({'a':1},NULL)), "
              "typeof(array_extract(NULL,NULL::VARCHAR)), typeof(array_extract(NULL,'a')), "
              "array_extract({'a':1},NULL::VARCHAR), array_extract((1,2),NULL::BIGINT)",
     "note": "typed NULL struct/tuple keys report NULL type with NULL value"},
    {"name": "w4_err_typed_null_key_tuple_varchar",
     "query": "SELECT array_extract((1,2), NULL::VARCHAR)",
     "expect_error": "struct_extract with a string key cannot be used on an unnamed struct, use a numeric index instead",
     "note": "tuple VARCHAR key (incl. typed NULL) is Binder error"},
    {"name": "w4_err_typed_null_key_struct_bigint",
     "query": "SELECT array_extract({'a':1}, NULL::BIGINT)",
     "expect_error": "struct_extract with an integer key can only be used on unnamed structs",
     "note": "struct integer key (incl. typed NULL) is Binder error"},
    {"name": "w4_err_typed_null_key_double",
     "query": "SELECT array_extract({'a':1}, NULL::DOUBLE)",
     "expect_error": "No function matches the given name and argument types",
     "note": "DOUBLE index has no overload even when NULL"},
    # ---- re-review-6: empty-list NULL needle, NULL-list short-circuit, map key templates
    {"name": "w4_empty_list_null_needle_signed",
     "query": "SELECT list_has([]::TINYINT[], NULL::INTEGER), list_has([]::SMALLINT[], NULL::INTEGER), "
              "list_has([]::INTEGER[], NULL::INTEGER), list_has([]::BIGINT[], NULL::INTEGER), "
              "list_has([]::HUGEINT[], NULL::INTEGER), list_has([]::UTINYINT[], NULL::INTEGER), "
              "list_has([]::USMALLINT[], NULL::INTEGER), list_has([]::UINTEGER[], NULL::INTEGER), "
              "list_has([]::UBIGINT[], NULL::INTEGER), list_has([]::UHUGEINT[], NULL::INTEGER), "
              "list_has([]::BOOLEAN[], NULL::INTEGER)",
     "note": "empty list + typed NULL needle is false for all 11 element widths"},
    {"name": "w4_empty_list_null_needle_uhuge",
     "query": "SELECT list_has([]::TINYINT[], NULL::UHUGEINT), list_has([]::SMALLINT[], NULL::UHUGEINT), "
              "list_has([]::INTEGER[], NULL::UHUGEINT), list_has([]::BIGINT[], NULL::UHUGEINT), "
              "list_has([]::HUGEINT[], NULL::UHUGEINT), list_has([]::UTINYINT[], NULL::UHUGEINT), "
              "list_has([]::USMALLINT[], NULL::UHUGEINT), list_has([]::UINTEGER[], NULL::UHUGEINT), "
              "list_has([]::UBIGINT[], NULL::UHUGEINT), list_has([]::UHUGEINT[], NULL::UHUGEINT), "
              "list_has([]::BOOLEAN[], NULL::UHUGEINT), list_has([], NULL), array_has([], NULL), "
              "array_contains([], NULL), list_has([1], NULL::INTEGER), list_has([NULL], NULL::INTEGER)",
     "note": "empty list + NULL::UHUGEINT/untyped NULL is false; non-empty lists stay NULL"},
    {"name": "w4_null_list_noncastable_needle",
     "query": "SELECT list_has(NULL::TINYINT[], 'a'), array_has(NULL::BOOLEAN[], 'a'), "
              "array_contains(NULL::UINTEGER[], 'a'), list_has(NULL, 'a'), "
              "list_has(NULL::TINYINT[], 32768::UHUGEINT), list_has_all(NULL::TINYINT[], ['a']), "
              "list_has_any(NULL::TINYINT[], ['a']), array_has_all(NULL::BOOLEAN[], [32768::UHUGEINT]), "
              "array_has_any(NULL::BOOLEAN[], [32768::UHUGEINT])",
     "note": "NULL list short-circuits needle validation/evaluation to NULL"},
    {"name": "w4_err_null_list_null_varchar_needle",
     "query": "SELECT list_has(NULL::TINYINT[], NULL::VARCHAR)",
     "expect_error": "Cannot deduce template type 'T' in function: 'list_has(T[], T) -> BOOLEAN'",
     "note": "typed VARCHAR NULL needle is still a template binder error on NULL list"},
    {"name": "w4_map_extract_value_typed_null_keys",
     "query": "SELECT map_extract_value(MAP {'a':1}, NULL::VARCHAR), map_extract_value(MAP {'a':1}, NULL), "
              "map_extract_value(MAP {1:'x'}, NULL::INTEGER), map_extract_value(MAP {1:'x'}, NULL::BIGINT), "
              "map_extract_value(MAP {1:'x'}, NULL::UHUGEINT), map_extract_value(MAP {true:'x'}, NULL::INTEGER), "
              "map_extract_value(NULL::MAP(INTEGER,VARCHAR), NULL::INTEGER)",
     "note": "typed NULL keys compatible with map key type return NULL"},
    {"name": "w4_map_extract_value_key_coercion",
     "query": "SELECT map_extract_value(MAP {1:'x'}, '1'), map_extract_value(MAP {1:'x'}, true), "
              "map_extract_value(MAP {true:'x'}, 1), map_extract_value(MAP {true:'x'}, '1'), "
              "map_extract_value(MAP {1:'x'}, 1::BIGINT), map_extract_value(MAP {1:'x'}, 1::UHUGEINT)",
     "note": "map_extract_value unifies integer/boolean keys and casts string literals"},
    {"name": "w4_err_map_extract_value_null_int_key",
     "query": "SELECT map_extract_value(MAP {'a':1}, NULL::INTEGER)",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "typed integer NULL key on VARCHAR map is a template binder error"},
    {"name": "w4_err_map_extract_value_typeof_null_int_key",
     "query": "SELECT typeof(map_extract_value(MAP {'a':1}, NULL::INTEGER))",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "typeof still binds the inner map_extract_value key template"},
    {"name": "w4_err_map_extract_value_null_varchar_key",
     "query": "SELECT map_extract_value(MAP {1:'x'}, NULL::VARCHAR)",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "typed VARCHAR NULL key on INTEGER map is a template binder error"},
    {"name": "w4_err_map_extract_value_string_key",
     "query": "SELECT map_extract_value(MAP {1:'x'}, 'a')",
     "expect_error": "Could not convert string 'a' to INT32",
     "note": "string key literal casts to the map key type"},
    # ---- re-review-7: map key template/coercion matrix ----------------------
    {"name": "w4_map_key_bool_integer_coercion",
     "query": "SELECT map_extract_value(MAP {true:'x'}, -1), map_extract_value(MAP {true:'x'}, 0), "
              "map_extract_value(MAP {true:'x'}, 2), map_extract_value(MAP {false:'y'}, 2), "
              "map_extract_value(MAP {false:'y'}, 0), map_extract_value(MAP {true:'x'}, 1::HUGEINT), "
              "map_extract_value(MAP {true:'x'}, 2::HUGEINT), map_extract_value(MAP {true:'x'}, 1::UHUGEINT), "
              "map_extract_value(MAP {true:'x'}, 2::UHUGEINT), MAP {true:'x'}[-1], MAP {true:'x'}[2], "
              "MAP {true:'x'}[1::UHUGEINT], MAP {true:'x'}[2::UHUGEINT]",
     "note": "BOOLEAN map keys unify with integers: 0/1 match, other values never coerce to true; UHugeInt handled"},
    {"name": "w4_map_key_numeric_uhuge_matrix",
     "query": "SELECT map_extract_value(MAP {1.0::DOUBLE:'x'}, 1::UHUGEINT), "
              "map_extract_value(MAP {1.0::DOUBLE:'x'}, 2::UHUGEINT), "
              "map_extract_value(MAP {1.0::FLOAT:'x'}, 1::UHUGEINT), "
              "map_extract_value(MAP {1.0::FLOAT:'x'}, 2::UHUGEINT), "
              "map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 1::UHUGEINT), "
              "map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 2::UHUGEINT), "
              "map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 1.5::DOUBLE), "
              "map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 1.5::FLOAT), "
              "map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 1.5::DECIMAL(10,2)), "
              "map_extract_value(MAP {1::UBIGINT:'x'}, -1), map_extract_value(MAP {1::UTINYINT:'x'}, -1), "
              "MAP {1::UBIGINT:'x'}[-1], MAP {1.5::DECIMAL(10,2):'x'}[1.5::DOUBLE]",
     "note": "UHugeInt keys unify with FLOAT/DOUBLE/DECIMAL maps; unsigned maps with negative signed keys are NULL"},
    {"name": "w4_map_key_uhuge_max_float_double",
     "query": "SELECT map_extract_value(MAP {1.0::DOUBLE:'x'}, 340282366920938463463374607431768211455::UHUGEINT), "
              "map_extract_value(MAP {1.0::FLOAT:'x'}, 340282366920938463463374607431768211455::UHUGEINT), "
              "map_extract_value(MAP {1::HUGEINT:'x'}, 170141183460469231731687303715884105728::UHUGEINT)",
     "note": "max UHugeInt compares exactly as NULL against FLOAT/DOUBLE/HUGEINT maps"},
    {"name": "w4_map_key_subscript_null_bool",
     "query": "SELECT MAP {true:'x'}[NULL::BOOLEAN], MAP {true:'x'}[NULL::INTEGER], MAP {true:'x'}[NULL::UHUGEINT]",
     "note": "typed NULL keys compatible with BOOLEAN map key type return NULL"},
    {"name": "w4_err_map_key_bool_double",
     "query": "SELECT map_extract_value(MAP {true:'x'}, 1.5)",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "DOUBLE key on BOOLEAN map fails template deduction"},
    {"name": "w4_err_map_key_bool_double_subscript",
     "query": "SELECT MAP {true:'x'}[1.5]",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "DOUBLE subscript key on BOOLEAN map fails template deduction"},
    {"name": "w4_err_map_key_bool_null_double",
     "query": "SELECT map_extract_value(MAP {true:'x'}, NULL::DOUBLE)",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "typed NULL::DOUBLE key on BOOLEAN map fails template deduction"},
    {"name": "w4_err_map_key_double_bool",
     "query": "SELECT map_extract_value(MAP {CAST(1.5 AS DOUBLE):'x'}, true)",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "BOOLEAN key on DOUBLE map fails template deduction"},
    {"name": "w4_err_map_key_double_bool_subscript",
     "query": "SELECT MAP {CAST(1.5 AS DOUBLE):'x'}[true]",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "BOOLEAN subscript key on DOUBLE map fails template deduction"},
    {"name": "w4_err_map_key_double_null_bool",
     "query": "SELECT map_extract_value(MAP {CAST(1.5 AS DOUBLE):'x'}, NULL::BOOLEAN)",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "typed NULL::BOOLEAN key on DOUBLE map fails template deduction"},
    {"name": "w4_err_map_key_bool_decimal",
     "query": "SELECT map_extract_value(MAP {true:'x'}, 1.5::DECIMAL(10,2))",
     "expect_error": "Cannot deduce template type 'K' in function: 'map_extract_value(MAP(K, V), K) -> V'",
     "note": "DECIMAL key on BOOLEAN map fails template deduction"},
    {"name": "w4_err_map_key_decimal_string_quote",
     "query": "SELECT map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 'a')",
     "expect_error": "Could not convert string \"a\" to DECIMAL(10,2)",
     "note": "DECIMAL string-key conversion error uses DuckDB's double-quoted message"},
    {"name": "w4_err_map_key_uhuge_decimal_overflow",
     "query": "SELECT map_extract_value(MAP {1.5::DECIMAL(10,2):'x'}, 340282366920938463463374607431768211455::UHUGEINT)",
     "expect_error": "Could not cast value 340282366920938463463374607431768211455 to DECIMAL(38,2)",
     "note": "wide UHugeInt keys unify DECIMAL to DECIMAL(38,scale) and overflow as in DuckDB"},
    {"name": "w4_err_map_key_uhuge_tinyint_narrow",
     "query": "SELECT map_extract_value(MAP {1::TINYINT:'x'}, 32768::UHUGEINT)",
     "expect_error": "Type UINT128 with value 32768 can't be cast because the value is out of range for the destination type INT16",
     "note": "UHugeInt keys narrow to INT16 on TINYINT maps"},
    {"name": "w4_list_transform_basic",
     "query": "SELECT list_transform([1,2,3], lambda x: x*2) AS t, "
              "typeof(list_transform([1,2,3], lambda x: x*2)) AS ty",
     "note": "list_transform maps lambda over each element"},
    {"name": "w4_list_transform_index",
     "query": "SELECT list_transform([1,2,3], lambda x, i: x*10 + i) AS t",
     "note": "second lambda parameter is the 1-based BIGINT index"},
    {"name": "w4_list_transform_empty_nulls",
     "query": "SELECT list_transform([], lambda x: x*2) AS e, "
              "list_transform([1,NULL,3], lambda x: x+1)::VARCHAR AS n, "
              "list_transform([1,2], lambda x: NULL)::VARCHAR AS z",
     "note": "empty list keeps element type; NULL elements and NULL results stay in place"},
    {"name": "w4_list_transform_aliases",
     "query": "SELECT apply([1,2], lambda x: x+1) AS a, list_apply([1,2], lambda x: x+1) AS b, "
              "array_transform([1,2], lambda x: x+1) AS c, array_apply([1,2], lambda x: x+1) AS d",
     "note": "apply/list_apply/array_transform/array_apply aliases match list_transform"},
    {"name": "w4_list_transform_null_list",
     "query": "SELECT list_transform(NULL, lambda x: x) IS NULL AS n, "
              "typeof(list_transform(NULL, lambda x: x)) AS t",
     "note": "NULL input list propagates NULL with NULL type"},
    {"name": "w4_list_transform_correlated",
     "query": "SELECT list_transform([1,2], lambda x: x + a) AS t FROM (VALUES (10)) t(a)",
     "note": "lambda bodies can reference correlated outer columns"},
    {"name": "w4_list_transform_nested",
     "query": "SELECT list_transform([1,2], lambda x: list_transform([10,20], lambda y: x+y)) AS t",
     "note": "nested lambdas use separate parameter scopes"},
    {"name": "w4_list_transform_error_list_arg",
     "query": "SELECT list_transform(1, lambda x: x)",
     "expect_error": "failed to bind function, either: Invalid LIST argument during lambda function binding!",
     "note": "non-list first argument rejected during lambda binding"},
    {"name": "w4_list_transform_error_lambda_arg",
     "query": "SELECT list_transform([1,2], 'x')",
     "expect_error": "Invalid lambda expression!",
     "note": "non-lambda second argument rejected"},
    {"name": "w4_list_filter_basic",
     "query": "SELECT list_filter([1,NULL,3,4], lambda x: x > 1) AS t, "
              "list_filter([1,2,3], lambda x, i: i % 2 = 1) AS idx",
     "note": "list_filter drops NULL elements and supports a 2-parameter lambda"},
    {"name": "w4_list_filter_aliases",
     "query": "SELECT filter([0,1,2,-1], lambda x: x) AS a, "
              "array_filter([1,2,3], lambda x: x > 1) AS b, "
              "list_filter([], lambda x: true) AS e",
     "note": "filter/array_filter aliases and truthful integer predicates"},
    {"name": "w4_list_filter_invalid_bool",
     "query": "SELECT list_filter([1,2], lambda x: 'a')",
     "expect_error": "Could not convert string 'a' to BOOL",
     "note": "non-boolean predicate conversion error"},
    {"name": "w4_list_reduce_basic",
     "query": "SELECT list_reduce([1,2,3], lambda x,y: x+y) AS a, "
              "list_reduce([1,2,3], lambda x,y: x+y, 10) AS b, "
              "list_reduce([1], lambda x,y: x+y) AS c, "
              "list_reduce([], lambda x,y: x+y, 7) AS d",
     "note": "list_reduce without/with initial value and single-element list"},
    {"name": "w4_list_reduce_index",
     "query": "SELECT list_reduce([1,2,3], lambda x,y,i: x+y+i) AS a, "
              "list_reduce([1,2,3], lambda x,y,i: x+y+i, 10) AS b",
     "note": "third reduce lambda parameter is the 1-based position of y"},
    {"name": "w4_list_reduce_aliases",
     "query": "SELECT reduce([1,2,3], lambda x,y: x+y) AS a, "
              "array_reduce([1,2,3], lambda x,y: x*y) AS b",
     "note": "reduce/array_reduce aliases match list_reduce"},
    {"name": "w4_list_reduce_empty_error",
     "query": "SELECT list_reduce([], lambda x,y: x+y)",
     "expect_error": "Cannot perform list_reduce on an empty input list",
     "note": "empty list without initial value fails"},
    {"name": "w4_list_reduce_type_error",
     "query": "SELECT list_reduce([1,2], lambda x,y: x || y)",
     "expect_error": "No common super type between list element type INTEGER and lambda return type VARCHAR",
     "note": "element and lambda return types must unify"},
    {"name": "w4_invoke_basic",
     "query": "SELECT invoke(lambda x: x*2, 21) AS a, typeof(invoke(lambda x: x*2, 21)) AS t, "
              "invoke(lambda x,y: x+y, 3, 4) AS b",
     "note": "invoke evaluates a lambda with 1 or more value arguments"},
    {"name": "w4_invoke_correlated",
     "query": "SELECT invoke(lambda x: x + a, 5) AS v FROM (VALUES (10)) t(a)",
     "note": "invoke lambda can reference outer columns"},
    {"name": "w4_invoke_param_count_error",
     "query": "SELECT invoke(lambda x, i: x+i, 21)",
     "expect_error": "The number of lambda parameters does not match the number of arguments passed to the 'invoke' function, expected at least 2, got 1.",
     "note": "invoke lambda parameter count must match value arguments"},
    {"name": "w4_list_where_basic",
     "query": "SELECT list_where([1,2,3], [true,false])::VARCHAR AS a, "
              "list_where([1,2,3], [true,false,true,true])::VARCHAR AS b, "
              "list_where([1,2,3], [])::VARCHAR AS c, list_where([], [true])::VARCHAR AS d",
     "note": "list_where zips mask and pads/truncates to longest input"},
    {"name": "w4_array_where_alias",
     "query": "SELECT array_where([1,2,3], [true,false,true]) AS a, "
              "list_where(NULL, [true]) IS NULL AS n",
     "note": "array_where alias and NULL input propagation"},
    {"name": "w4_list_where_null_mask_element_error",
     "query": "SELECT list_where([1,2,3], [true,NULL,false])",
     "expect_error": "NULLs are not allowed as list elements in the second input parameter.",
     "note": "mask NULL elements are rejected"},
    {"name": "w4_list_where_non_bool_mask_error",
     "query": "SELECT list_where([1,2,3], [1,0,1])",
     "expect_error": "No function matches the given name and argument types 'list_where(INTEGER[], INTEGER[])'. You might need to add explicit type casts.",
     "note": "list_where requires a BOOLEAN mask list"},
    {"name": "w4_generate_subscripts_basic",
     "query": "SELECT generate_subscripts([10,20,30]) AS s",
     "note": "generate_subscripts yields 1..n"},
    {"name": "w4_generate_subscripts_empty_and_null",
     "query": "SELECT generate_subscripts([]) AS e",
     "note": "empty list yields zero rows"},
    {"name": "w4_generate_subscripts_dim_error",
     "query": "SELECT generate_subscripts([10,20], 2)",
     "expect_error": "array_length for lists with dimensions other than 1 not implemented",
     "note": "non-1 dimension is unsupported"},
    {"name": "w4_struct_insert_basic",
     "query": "SELECT struct_insert({'a': 1}, b := 2) AS s, "
              "typeof(struct_insert({'a': 1}, b := 2)) AS t, "
              "struct_insert({'a': 1}, B := 2) AS c",
     "note": "struct_insert appends named fields preserving case"},
    {"name": "w4_struct_insert_duplicate_error",
     "query": "SELECT struct_insert({'a': 1}, a := 2)",
     "expect_error": "Duplicate struct entry name \"a\"",
     "note": "struct_insert rejects existing field names"},
    {"name": "w4_struct_insert_nothing_error",
     "query": "SELECT struct_insert({'a': 1})",
     "expect_error": "Can't insert nothing into a STRUCT",
     "note": "struct_insert requires at least one named field"},
    {"name": "w4_struct_insert_null_error",
     "query": "SELECT struct_insert(NULL, b := 2)",
     "expect_error": "The first argument to struct_insert must be a STRUCT",
     "note": "struct_insert requires a STRUCT first argument"},
    {"name": "w4_struct_update_basic",
     "query": "SELECT struct_update({'a': 1}, a := 2::BIGINT) AS s, "
              "typeof(struct_update({'a': 1}, a := 2::BIGINT)) AS t, "
              "struct_update({'A': 1}, a := 2) AS c, "
              "struct_update({'a': 1}, b := 2, A := 9) AS d",
     "note": "struct_update upserts fields case-insensitively and can retype"},
    {"name": "w4_struct_update_duplicate_named_error",
     "query": "SELECT struct_update({'a': 1}, a := 2, a := 3)",
     "expect_error": "Duplicate named argument \"a\" in function call to \"struct_update\"",
     "note": "duplicate named arguments rejected case-insensitively"},
    {"name": "w4_remap_struct_basic",
     "query": "SELECT remap_struct({'a': 1}, {'c': 0}, {'c':'a'}, NULL) AS s, "
              "remap_struct({'a': 1}, {'c': 0}, NULL, {'c': 5}) AS d",
     "note": "remap_struct renames and supplies defaults"},
    {"name": "w4_remap_struct_missing_target_error",
     "query": "SELECT remap_struct({'a': 1}, {'c': 0}, NULL, NULL)",
     "expect_error": "Missing target value \"c\" for remap",
     "note": "unmapped target field without default fails"},
    {"name": "w4_remap_struct_source_missing_error",
     "query": "SELECT remap_struct({'a': 1}, {'c': 0}, {'c':'q'}, NULL)",
     "expect_error": "Source value q not found",
     "note": "mapping to a missing source field fails"},
    {"name": "w4_remap_struct_default_type_error",
     "query": "SELECT remap_struct({'a': 1}, {'c': 0}, {'c':'a'}, {'c':5})",
     "expect_error": "Duplicate value provided for target c",
     "note": "mapping plus default for same target is rejected"},
    {"name": "w4_remap_struct_default_mismatch_error",
     "query": "SELECT remap_struct({'a': 1}, {'c': 'x'}, NULL, {'c': 0})",
     "expect_error": "Default key c does not match target type VARCHAR - add a cast",
     "note": "default value type must match target field type"},
    {"name": "w4_row_basic",
     "query": "SELECT row(1,'a',true)::VARCHAR AS r, typeof(row(1,'a',true)) AS t, typeof(row()) AS e",
     "note": "row() builds tuples without field names"},
    {"name": "w4_alias_render",
     "query": "SELECT alias(1+2), alias('a'), alias(x), alias([1,2]), alias(-x) FROM (VALUES (5)) t(x)",
     "note": "alias returns the rendered argument expression when there is no select alias"},
    {"name": "w4_alias_honors_select_alias",
     "query": "SELECT alias(1+2) AS a, alias('a') AS b, alias(x) AS z FROM (VALUES (5)) t(x)",
     "note": "alias returns the SELECT alias when one is written"},
    {"name": "w4_vector_type_basic",
     "query": "SELECT vector_type(1+2) AS c, vector_type(random()) AS r, "
              "vector_type(x) AS x, vector_type(x+1) AS e FROM (VALUES (1)) t(x)",
     "note": "vector_type distinguishes constant and flat vectors"},
    {"name": "w4_to_aggregate_state_basic",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',['INTEGER']) AS s, "
              "typeof(to_aggregate_state(5::INTEGER,'sum',['INTEGER'])) AS t, "
              "to_aggregate_state(5::INTEGER,'sum',['INTEGER'])::VARCHAR AS v",
     "note": "to_aggregate_state produces an AGGREGATE_STATE"},
    {"name": "w4_finalize_combine_basic",
     "query": "SELECT finalize(to_aggregate_state(5::INTEGER,'sum',['INTEGER'])) AS f, "
              "typeof(finalize(to_aggregate_state(5::INTEGER,'sum',['INTEGER']))) AS t, "
              "finalize(combine(to_aggregate_state(5::INTEGER,'sum',['INTEGER']), "
              "to_aggregate_state(6::INTEGER,'sum',['INTEGER']))) AS c, "
              "finalize(to_aggregate_state(5::INTEGER,'count',['INTEGER'])) AS n",
     "note": "finalize/combine operate on aggregate states"},
    {"name": "w4_err_combine_non_state",
     "query": "SELECT combine(1,2)",
     "expect_error": "Can only \"combine\" INTEGER, not AGGREGATE_STATE",
     "note": "combine requires aggregate states"},
    {"name": "w4_err_finalize_non_state",
     "query": "SELECT finalize(1)",
     "expect_error": "Can only \"finalize\" INTEGER, not AGGREGATE_STATE",
     "note": "finalize requires an aggregate state"},
    {"name": "w4_err_to_aggregate_state_bogus",
     "query": "SELECT to_aggregate_state(5::INTEGER,'bogus',['INTEGER'])",
     "expect_error": "Aggregate Function with name bogus does not exist!",
     "note": "unknown aggregate name fails at bind"},
    {"name": "w4_err_to_aggregate_state_string_sig",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum','INTEGER')",
     "expect_error": "No function matches the given name and argument types 'to_aggregate_state(INTEGER, VARCHAR, VARCHAR)'",
     "note": "signature must be a list, not a string"},
    {"name": "w4_err_to_aggregate_state_name_null",
     "query": "SELECT to_aggregate_state(5::INTEGER,NULL,['INTEGER'])",
     "expect_error": "The \"name\" argument in function \"to_aggregate_state\" must not be NULL",
     "note": "NULL aggregate name rejected"},
    {"name": "w4_err_to_aggregate_state_sig_null",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',NULL)",
     "expect_error": "The \"signature\" argument in function \"to_aggregate_state\" must not be NULL",
     "note": "NULL signature rejected"},
    {"name": "w4_struct_pack_case_preserved",
     "query": "SELECT struct_pack(a := 1, B := 2) AS s, typeof(struct_pack(a := 1, B := 2)) AS t, "
              "{'a': 1, B: 2} AS l, typeof({'a': 1, B: 2}) AS lt, "
              "struct_insert({'x': 0}, a := 1, B := 2) AS i",
     "note": "struct field names keep their original case"},
    {"name": "w4_err_struct_pack_duplicate_named_arg",
     "query": "SELECT struct_pack(a := 1, A := 2)",
     "expect_error": "Duplicate named argument \"A\" in function call to \"struct_pack\"",
     "note": "duplicate named arguments reject case-insensitively"},
    {"name": "w4_err_struct_literal_duplicate_named_arg",
     "query": "SELECT {'a': 1, A: 2}",
     "expect_error": "Duplicate named argument \"A\" in function call to \"struct_pack\"",
     "note": "struct literal duplicate field names reject case-insensitively"},
    {"name": "w4_err_struct_update_duplicate_named_arg_case",
     "query": "SELECT struct_update({'a': 1}, a := 2, A := 3)",
     "expect_error": "Duplicate named argument \"A\" in function call to \"struct_update\"",
     "note": "struct_update reports the later raw spelling"},
    {"name": "w4_struct_insert_update_nonstruct_error",
     "query": "SELECT struct_insert(1, b := 2)",
     "expect_error": "Invalid Input Error: The first argument to struct_insert must be a STRUCT",
     "note": "struct_insert requires a STRUCT first argument"},
    {"name": "w4_struct_update_nonstruct_error",
     "query": "SELECT struct_update('x', b := 2)",
     "expect_error": "Invalid Input Error: The first argument to struct_update must be a STRUCT",
     "note": "struct_update requires a STRUCT first argument"},
    {"name": "w4_err_combine_sig_mismatch",
     "query": "SELECT combine(to_aggregate_state(5::INTEGER,'sum',['INTEGER']), "
              "to_aggregate_state(6::INTEGER,'sum',['BIGINT']))",
     "expect_error": "Cannot COMBINE aggregate states of \"sum\" that were created with different parameters: [INTEGER] <> [BIGINT]",
     "note": "aggregate-state combine checks stored parameter signatures"},
    {"name": "w4_to_aggregate_state_sig_case_normalized",
     "query": "SELECT combine(to_aggregate_state(5::INTEGER,'sum',['integer']), "
              "to_aggregate_state(6::INTEGER,'sum',['INT'])), "
              "finalize(to_aggregate_state(5::INTEGER,'count',[]))",
     "note": "signature type names are canonicalized and count accepts an empty signature"},
    {"name": "w4_err_to_aggregate_state_empty_sig",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',[])",
     "expect_error": "Could not re-bind exported aggregate sum: Binder Error: No function matches the given name and argument types 'sum()'. You might need to add explicit type casts.\n\tCandidate functions:\n\tsum(arg DECIMAL) -> DECIMAL\n\tsum(arg BOOLEAN, /) -> HUGEINT\n\tsum(arg SMALLINT, /) -> HUGEINT\n\tsum(arg INTEGER, /) -> HUGEINT\n\tsum(arg BIGINT, /) -> HUGEINT\n\tsum(arg HUGEINT, /) -> HUGEINT\n\tsum(arg DOUBLE, /) -> DOUBLE\n\tsum(arg BIGNUM, /) -> BIGNUM",
     "note": "empty signature fails aggregate rebind"},
    {"name": "w4_err_to_aggregate_state_two_elem_sig",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',['INTEGER','INTEGER'])",
     "expect_error": "Could not re-bind exported aggregate sum: Binder Error: No function matches the given name and argument types 'sum(INTEGER, INTEGER)'. You might need to add explicit type casts.",
     "note": "two-element signature for unary aggregate fails rebind"},
    {"name": "w4_err_to_aggregate_state_wrong_type_sig",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',['VARCHAR'])",
     "expect_error": "Could not re-bind exported aggregate sum: Binder Error: No function matches the given name and argument types 'sum(VARCHAR)'. You might need to add explicit type casts.",
     "note": "signature type mismatch fails aggregate rebind"},
    {"name": "w4_err_to_aggregate_state_nontext_sig",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',[1])",
     "expect_error": "to_aggregate_state: the signature must be a list of types",
     "note": "signature list entries must be type names"},
    {"name": "w4_err_to_aggregate_state_null_sig_entry",
     "query": "SELECT to_aggregate_state(5::INTEGER,'sum',[NULL])",
     "expect_error": "to_aggregate_state: the signature cannot contain NULL values",
     "note": "NULL signature entries rejected"},
    {"name": "w4_remap_struct_default_decimal_mismatch",
     "query": "SELECT remap_struct({'a':1},{'c':0.0},NULL,{'c':5})",
     "expect_error": "Default key c does not match target type DECIMAL(2,1) - add a cast",
     "note": "defaults must exactly match target type, even for implicit casts"},
    {"name": "w4_err_remap_struct_nonstruct_mapping",
     "query": "SELECT remap_struct({'a':1},{'c':0},1,NULL)",
     "expect_error": "Struct remap can only remap nested types, not 'INTEGER'",
     "note": "scalar mapping argument uses nested-types wording"},
    {"name": "w4_err_remap_struct_target_missing",
     "query": "SELECT remap_struct({'a':1},{'a':1},{'z':'a'},NULL)",
     "expect_error": "Target value z not found",
     "note": "mapping key must exist in target struct"},
    {"name": "w4_row_single_element_tuple_render",
     "query": "SELECT row(1)::VARCHAR AS a, row(1,2)::VARCHAR AS b, row(row(1))::VARCHAR AS c, "
              "row()::VARCHAR AS d, row(row(row(1)))::VARCHAR AS e, [row(1)]::VARCHAR AS f, "
              "{'a': row(1)}::VARCHAR AS g",
     "note": "single-element tuples render with a trailing comma"},
    {"name": "w4_err_row_field_extract",
     "query": "SELECT (row(1)).x",
     "expect_error": "Cannot extract field 'x' from expression \"\"row\"(1)\" because it is not a struct, union, map, json or geometry",
     "note": "field extraction on a tuple is a binder error, not NULL"},
    {"name": "w4_err_tuple_field_extract",
     "query": "SELECT (1,2).x",
     "expect_error": "Cannot extract field 'x' from expression \"\"row\"(1, 2)\" because it is not a struct, union, map, json or geometry",
     "note": "field extraction on a tuple literal is a binder error"},
    {"name": "w4_vector_type_setseed_constant",
     "query": "SELECT vector_type(setseed(0.5)) AS s, vector_type(random()) AS r, "
              "vector_type(1+2) AS c, vector_type(uuid()) AS u, vector_type(NULL) AS n",
     "note": "setseed folds to a constant vector; random/uuid stay flat"},
]
