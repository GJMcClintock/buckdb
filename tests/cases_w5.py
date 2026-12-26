"""Wave W5 golden cases: JSON functions (DuckDB 2.0.1 oracle)."""

CASES = [
    {"name": "w5_extract_nested",
     "query": "SELECT json_extract('{\"a\":[1,{\"b\":2}]}', '$.a') AS v, json_extract('{\"a\":{\"b\":[true,null]}}', '$.a.b[0]') AS w",
     "note": "json_extract keeps JSON encoding and index paths"},
    {"name": "w5_extract_index_and_path",
     "query": "SELECT json_extract('[1,2,3]', '$[0]') AS a, json_extract('[1,2,3]', '$[-1]') AS b, json_extract('[1,2,3]', 1) AS c, json_extract('{\"a\":1}', '$.z') AS d",
     "note": "path index, bigint index, missing key"},
    {"name": "w5_extract_string_values",
     "query": "SELECT json_extract_string('{\"s\":\"x\",\"n\":1.50,\"b\":true,\"o\":{\"c\":1},\"z\":null}', '$.s') AS s, json_extract_string('{\"s\":\"x\",\"n\":1.50,\"b\":true,\"o\":{\"c\":1},\"z\":null}', '$.n') AS n, json_extract_string('{\"s\":\"x\",\"n\":1.50,\"b\":true,\"o\":{\"c\":1},\"z\":null}', '$.b') AS b, json_extract_string('{\"s\":\"x\",\"n\":1.50,\"b\":true,\"o\":{\"c\":1},\"z\":null}', '$.o') AS o, json_extract_string('{\"s\":\"x\",\"n\":1.50,\"b\":true,\"o\":{\"c\":1},\"z\":null}', '$.z') AS z",
     "note": "extract_string unquotes scalars, keeps compact containers, null -> NULL"},
    {"name": "w5_value_vs_extract",
     "query": "SELECT json_value('{\"s\":\"x\",\"n\":1,\"z\":null,\"a\":[1]}', '$.s') AS s, json_value('{\"s\":\"x\",\"n\":1,\"z\":null,\"a\":[1]}', '$.n') AS n, json_value('{\"s\":\"x\",\"n\":1,\"z\":null,\"a\":[1]}', '$.z') AS z, json_value('{\"s\":\"x\",\"n\":1,\"z\":null,\"a\":[1]}', '$.a') AS a",
     "note": "json_value returns JSON-quoted strings and NULL for containers"},
    {"name": "w5_extract_path_arrays",
     "query": "SELECT to_json(json_extract('{\"a\":1,\"b\":2}', ['$.a','$.b','$.z'])) AS e, to_json(json_extract_string('{\"a\":1,\"b\":2}', ['$.a','$.b'])) AS s, json_extract_path('{\"a\":{\"b\":2}}', '$.a.b') AS p, json_extract_path_text('{\"a\":{\"b\":2}}', '$.a.b') AS pt",
     "note": "array-of-paths returns per-path lists; path/text helpers"},
    {"name": "w5_extract_wildcards",
     "query": "SELECT to_json(json_extract('{\"a\":[1,2]}', '$.a[*]')) AS arr, to_json(json_extract('{\"a\":1,\"b\":2}', '$.*')) AS obj, to_json(json_extract('{\"a\":[{\"b\":1},{\"c\":2},{\"b\":3}]}', '$.a[*].b')) AS only_present",
     "note": "wildcard extraction lists and object-only projection"},
    {"name": "w5_extract_recursive",
     "query": "SELECT to_json(json_extract('{\"a\":{\"b\":1},\"x\":[{\"b\":2}]}', '$..b')) AS d",
     "note": "recursive descent"},
    {"name": "w5_extract_unicode_escaped_key",
     "query": "SELECT json_extract('{\"k with space\":1}', '$.\"k with space\"') AS q, json_extract('{\"\\u00e9\":1}', '$.\"é\"') AS u, json_extract('{\"a\\\"b\":2}', '$.\"a\\\"b\"') AS esc",
     "note": "quoted path keys and escaped key names"},
    {"name": "w5_type_of_values",
     "query": "SELECT json_type('{\"a\":1}') AS obj, json_type('[1]') AS arr, json_type('\"s\"') AS s, json_type('1') AS ui, json_type('-1') AS si, json_type('1.5') AS d, json_type('true') AS b, json_type('null') AS n, json_type('{\"a\":1}', '$.a') AS p, json_type('{\"a\":1}', '$.b') AS miss",
     "note": "json_type names and missing path"},
    {"name": "w5_keys_order",
     "query": "SELECT to_json(json_keys('{\"b\":1,\"a\":2}')) AS k, to_json(json_keys('{\"a\":1,\"a\":2}')) AS dup, to_json(json_keys('[1,2]')) AS arr, to_json(json_keys('1')) AS sc, json_keys('{\"a\":1}', '$.b') IS NULL AS miss_null",
     "note": "json_keys preserves order and duplicates"},
    {"name": "w5_keys_paths",
     "query": "SELECT to_json(json_keys('{\"a\":{\"x\":1,\"y\":2}}', '$.a')) AS k, to_json(json_keys('{\"a\":{\"x\":1}}', ['$.a','$.b'])) AS kp, to_json(json_keys('{\"a\":1}', '$.a')) AS empty",
     "note": "json_keys with path and path array"},
    {"name": "w5_array_length",
     "query": "SELECT json_array_length('[1,2,3]') AS a, json_array_length('{\"a\":[1,2]}', '$.a') AS b, json_array_length('[1,2,3]', '$.z') IS NULL AS c, json_array_length('{\"a\":1}') AS d, json_array_length('null') AS e",
     "note": "json_array_length scalar and path"},
    {"name": "w5_exists_cases",
     "query": "SELECT json_exists('{\"a\":1}', '$.a') AS a, json_exists('{\"a\":1}', '$.b') AS b, json_exists('{\"a\":null}', '$.a') AS n, json_exists('{\"a\":1}', 'bad') AS bad, to_json(json_exists('{\"a\":1}', ['$.a','$.b'])) AS arr, to_json(json_exists('{\"a\":[1,2]}', '$.a[*]')) AS wild",
     "note": "json_exists truth table and wildcard booleans"},
    {"name": "w5_valid_cases",
     "query": "SELECT json_valid('{\"a\":1}') AS a, json_valid('') AS b, json_valid('{bad') AS c, json_valid('{\"a\":1} x') AS d, json_valid('{\"a\":1,}') AS e, json_valid('[1,]') AS f, json_valid('01') AS g, json_valid('NaN') AS h, json_valid('  {\"a\":1}  ') AS i, json_valid(NULL) IS NULL AS j",
     "note": "json_valid incl trailing commas, extended literals, NULL"},
    {"name": "w5_contains_cases",
     "query": "SELECT json_contains('{\"a\":{\"b\":2}}', '2') AS a, json_contains('[1,2]', '1') AS b, json_contains('[1,2]', '3') AS c, json_contains('{\"a\":1}', '{\"a\":1}') AS d, json_contains('[1,[2,3]]', '[2,3]') AS e, json_contains('{\"a\":1}', '{}') AS f, json_contains('{}', '[]') AS g, json_contains('1.0', '1') AS h, json_contains('[1,1]', '[1,1,1]') AS i",
     "note": "json_contains multiset/type-strict semantics"},
    {"name": "w5_json_array_constructor",
     "query": "SELECT json_array() AS a, json_array(1, 'a', NULL, true) AS b, json_array([1,2]) AS c, json_array(1.50::DECIMAL(10,2)) AS d",
     "note": "json_array variadic mixed elements"},
    {"name": "w5_json_object_constructor",
     "query": "SELECT json_object() AS a, json_object('a', 1, 'b', 'x') AS b, json_object('a', 1, 'a', 2) AS c, json_object('k', NULL) AS d",
     "note": "json_object duplicate keys and NULL values"},
    {"name": "w5_json_quote",
     "query": "SELECT json_quote('ab\"c') AS s, json_quote(1) AS n, json_quote(true) AS b, json_quote(NULL) IS NULL AS z, json_quote('[1]') AS list, json_quote('1.50'::JSON) AS j",
     "note": "json_quote escapes strings and passes JSON through canonicalised"},
    {"name": "w5_json_macro_normalizes",
     "query": "SELECT json('{ \"a\" : 1 }') AS a, json('[ 1 , 2 ]') AS b, json('1.50') AS c, json(' true ') AS d",
     "note": "json() validates and canonicalises"},
    {"name": "w5_pretty",
     "query": "SELECT json_pretty('{\"a\":1,\"b\":[1,2]}') AS p, json_pretty('{}') AS e, json_pretty('[1,2]') AS a, json_pretty('{\"a\":{},\"b\":[1]}') AS n",
     "note": "json_pretty 4-space layout"},
    {"name": "w5_normalize_sorted",
     "query": "SELECT json_normalize('{ \"b\" : 2, \"a\" : 1 }') AS a, json_normalize('{\"B\":1,\"a\":2,\"A\":3,\"b\":4}') AS b, json_normalize('{\"b\":1,\"a\":2,\"a\":3}') AS c, json_normalize('1.50') AS d, json_normalize('{\"z\":{\"y\":1,\"x\":2}}') AS e",
     "note": "json_normalize sorts keys, keeps duplicate order, canonicalises numbers"},
    {"name": "w5_strip_nulls",
     "query": "SELECT json_strip_nulls('{\"a\":1,\"b\":null,\"c\":{\"d\":null,\"e\":2}}') AS a, json_strip_nulls('[1,null,2]') AS b, json_strip_nulls('{\"a\":[1,null,{\"b\":null}]}') AS c, json_strip_nulls('null') AS d",
     "note": "json_strip_nulls removes object members only"},
    {"name": "w5_structure_basic",
     "query": "SELECT json_structure('{\"b\":1,\"a\":2}') AS a, json_structure('[{\"k\":\"s\"}]') AS b, json_structure('1') AS c, json_structure('null') AS d, json_structure('true') AS e, json_structure('{}') AS f, json_structure('[]') AS g",
     "note": "json_structure type names and empty containers"},
    {"name": "w5_structure_unify",
     "query": "SELECT json_structure('[1,-1]') AS a, json_structure('[1,18446744073709551615]') AS b, json_structure('[-1,-2]') AS c, json_structure('[1.5,-1]') AS d, json_structure('[1,null]') AS e, json_structure('[1,\"x\"]') AS f, json_structure('{\"a\":1,\"a\":\"x\"}') AS g, json_structure('[{\"a\":1},{\"b\":2},{\"a\":\"x\"}]') AS h",
     "note": "numeric widening and heterogeneous JSON fallback"},
    {"name": "w5_merge_patch",
     "query": "SELECT json_merge_patch('{\"a\":1,\"b\":2}', '{\"b\":null,\"c\":3}') AS a, json_merge_patch('{\"a\":{\"b\":1}}', '{\"a\":{\"c\":2}}') AS b, json_merge_patch('{\"a\":1}', 'null') AS c, json_merge_patch(NULL, '{\"a\":1}') AS d, json_merge_patch('{\"a\":1}', NULL) IS NULL AS e",
     "note": "RFC7396 merge patch and NULL document handling"},
    {"name": "w5_deep_merge",
     "query": "SELECT json_deep_merge('{\"a\":{\"b\":1}}', '{\"a\":{\"c\":2}}') AS a, json_deep_merge('{\"a\":1}', '{\"a\":2}') AS b, json_deep_merge('{\"a\":1}', '{\"a\":null,\"b\":2}') AS c, json_deep_merge('{}', '{\"a\":{\"b\":null}}') AS d, json_deep_merge('{\"b\":1,\"a\":2}', '{\"c\":3,\"a\":4}') AS e, json_deep_merge('{\"a\":1}', NULL) IS NULL AS f",
     "note": "json_deep_merge ordering and null rules"},
    {"name": "w5_merge_patch_diff",
     "query": "SELECT json_merge_patch_diff('{\"a\":1,\"b\":2}', '{\"a\":1,\"c\":3}') AS a, json_merge_patch_diff('{\"a\":1}', '{\"a\":1}') AS b, json_merge_patch_diff('{\"a\":{\"b\":1,\"c\":2}}', '{\"a\":{\"b\":1,\"d\":3}}') AS c, json_merge_patch_diff('{\"a\":1}', '{\"a\":\"1\"}') AS d, json_merge_patch_diff(NULL, '{\"a\":1}') AS e, json_merge_patch_diff('{\"a\":1}', NULL) IS NULL AS f",
     "note": "json_merge_patch_diff emits a patch"},
    {"name": "w5_insert",
     "query": "SELECT json_insert('{\"a\":1}', '$.b', '2'::JSON) AS a, json_insert('{\"a\":1}', '$.a', '9'::JSON) AS b, json_insert('{\"a\":1}', '$.b.c', '2'::JSON) AS c, json_insert('[1,2]', '$[2]', '3'::JSON) AS d, json_insert('[1,2]', '$[0]', '9'::JSON) AS e, json_insert('[]', '$[2]', '1'::JSON) AS f, json_insert('{\"a\":1}', '$.b', NULL) IS NULL AS g",
     "note": "json_insert only adds absent paths"},
    {"name": "w5_replace_set",
     "query": "SELECT json_replace('{\"a\":1}', '$.a', '9'::JSON) AS a, json_replace('{\"a\":1}', '$.b', '9'::JSON) AS b, json_set('{\"a\":1}', '$.a', '9'::JSON) AS c, json_set('{\"a\":1}', '$.b', '9'::JSON) AS d, json_set('[1,2]', '$[-1]', '9'::JSON) AS e, json_set('[]', '$[0]', '1'::JSON) AS f, json_set('[]', '$[2]', '1'::JSON) AS g, json_set('{\"a\":{\"b\":1}}', '$.a.c', '9'::JSON) AS h",
     "note": "json_replace vs json_set path creation and boundaries"},
    {"name": "w5_remove",
     "query": "SELECT json_remove('{\"a\":1,\"b\":2}', '$.a') AS a, json_remove('{\"a\":1}', '$.b') AS b, json_remove('[1,2,3]', '$[1]') AS c, json_remove('[1,2,3]', '$[-1]') AS d, json_remove('{\"a\":{\"b\":1,\"c\":2}}', '$.a.b') AS e, json_remove('{\"a\":1}', 'a') AS f, json_remove('{\"a\":1}', '$') IS NULL AS g",
     "note": "json_remove root and missing path"},
    {"name": "w5_to_json_scalars",
     "query": "SELECT to_json(1) AS i, to_json(1.5) AS d, to_json(true) AS b, to_json('x') AS s, to_json(NULL) IS NULL AS z, to_json('ab\"c') AS esc, to_json('2020-01-01'::DATE) AS dt, to_json('2020-01-02 10:00:00'::TIMESTAMP) AS ts, to_json('3.140'::DECIMAL(10,3)) AS dec",
     "note": "to_json scalar encoding"},
    {"name": "w5_to_json_containers",
     "query": "SELECT to_json([1,NULL,2]) AS l, to_json({'a':1,'b':'x'}) AS st, to_json(MAP{'a':1}) AS m, to_json('{\"a\":1}'::JSON) AS j",
     "note": "to_json lists, structs, maps, JSON passthrough"},
    {"name": "w5_array_to_json",
     "query": "SELECT array_to_json([]::INT[]) AS a, array_to_json([1,NULL,2]) AS b, array_to_json([[1,2],[3]]) AS c",
     "note": "array_to_json"},
    {"name": "w5_row_to_json",
     "query": "SELECT row_to_json({'a':1,'b':'x'}) AS a, row_to_json({'a':NULL,'b':[1,2]}) AS b",
     "note": "row_to_json struct encoding"},
    {"name": "w5_strftime_macros",
     "query": "SELECT json_copy_strftime_if_date('2020-01-02'::DATE, '%Y-%m-%d') AS d, json_copy_strftime_if_date('2020-01-02 10:00:00'::TIMESTAMP, '%Y') AS ts_pass, json_copy_strftime_if_timestamp('2020-01-02 10:00:00'::TIMESTAMP, '%Y-%m-%d %H') AS ts, json_copy_strftime_if_timestamp('2020-01-02'::DATE, '%Y') AS date_pass",
     "note": "json_copy_strftime_if_date/_timestamp pass-through rules"},
    {"name": "w5_number_formatting",
     "query": "SELECT json_extract('{\"a\":1e3}', '$.a') AS a, json_extract('{\"a\":1.2300}', '$.a') AS b, json_extract('{\"a\":1e20}', '$.a') AS c, json_extract('{\"a\":1e21}', '$.a') AS d, json_extract('{\"a\":1e-7}', '$.a') AS e, json_extract('{\"a\":0.000001}', '$.a') AS f, json_extract('{\"a\":5e-324}', '$.a') AS g, json_extract('{\"a\":1e999}', '$.a') AS h, json_extract('{\"a\":-0}', '$.a') AS i, json_extract('{\"a\":-0.0}', '$.a') AS j, json_extract('{\"a\":9007199254740993}', '$.a') AS k",
     "note": "JSON number canonicalisation thresholds and overflow text"},
    {"name": "w5_unicode_escapes",
     "query": "SELECT json_extract('{\"a\":\"x\\u00e9\"}', '$.a') AS a, json_extract_string('{\"a\":\"x\\u00e9\"}', '$.a') AS b, json_extract('{\"a\":\"\\u00e9\\u4e2d\\ud83d\\ude00\"}', '$.a') AS c, json_extract('{\"a\":\"a\\/b\"}', '$.a') AS d, json_extract('{\"a\":\"\\u0001\"}', '$.a') AS e, json_quote('é') AS f",
     "note": "unicode decode, surrogate pairs, escapes"},
    {"name": "w5_duplicate_keys",
     "query": "SELECT json_extract('{\"a\":1,\"a\":2}', '$.a') AS e, to_json(json_keys('{\"a\":1,\"a\":2}')) AS k, json_object('a', 1, 'a', 2) AS o, json_structure('{\"a\":1,\"a\":\"x\"}') AS st",
     "note": "duplicate key handling across functions"},
    {"name": "w5_null_propagation",
     "query": "SELECT json_extract(NULL, '$') IS NULL AS a, json_type(NULL) IS NULL AS b, json_valid(NULL) IS NULL AS c, json_pretty(NULL) IS NULL AS d, json_contains(NULL, '1') IS NULL AS e, json_merge_patch('{\"a\":1}', NULL) IS NULL AS f",
     "note": "NULL arguments propagate"},
    # ---- errors ----------------------------------------------------------
    {"name": "w5_err_malformed_extract",
     "query": "SELECT json_extract('{bad', '$.a')",
     "expect_error": "Malformed JSON at byte 1 of input: unexpected character",
     "note": "extract reports invalid input with byte offset"},
    {"name": "w5_err_malformed_convert",
     "query": "SELECT json_pretty('{bad')",
     "expect_error": "Malformed JSON at byte 1 of input: unexpected character",
     "note": "conversion-class function reports malformed JSON"},
    {"name": "w5_err_bad_path",
     "query": "SELECT json_extract('{\"a\":1}', '$[')",
     "expect_error": "JSON path error near '['",
     "note": "path syntax error"},
    {"name": "w5_err_wildcard_multi",
     "query": "SELECT json_extract('{\"a\":[1,2]}', ['$.a[*]'])",
     "expect_error": "Cannot have wildcards in JSON path when supplying multiple paths",
     "note": "wildcards not allowed in path arrays"},
    {"name": "w5_err_object_odd",
     "query": "SELECT json_object('a', 1, 'b')",
     "expect_error": "json_object() requires an even number of arguments",
     "note": "json_object arity parity"},
    {"name": "w5_err_object_key_type",
     "query": "SELECT json_object(1, 2)",
     "expect_error": "json_object() keys must be VARCHAR",
     "note": "json_object key type check"},
    {"name": "w5_err_object_null_key",
     "query": "SELECT json_object(CAST(NULL AS VARCHAR), 1)",
     "expect_error": "JSON key cannot be NULL",
     "note": "runtime NULL key"},
    {"name": "w5_err_row_to_json_type",
     "query": "SELECT row_to_json(1)",
     "expect_error": "row_to_json() argument type must be STRUCT",
     "note": "row_to_json requires STRUCT"},
    {"name": "w5_err_array_to_json_type",
     "query": "SELECT array_to_json(1)",
     "expect_error": "array_to_json() argument type must be LIST or ARRAY",
     "note": "array_to_json requires LIST/ARRAY"},
    {"name": "w5_modify_varchar_coercion",
     "query": "SELECT json_insert('{\"a\":1}', '$.b', '2') AS a, json_set('{}', '$.a', [1,2]) AS b, json_replace('{\"a\":1}', '$.a', true) AS c, json_set('{}', '$.a', {'x':1}) AS d",
     "note": "modifiers implicitly cast VARCHAR/composites to JSON"},
    {"name": "w5_err_modify_value_type",
     "query": "SELECT json_insert('{\"a\":1}', '$.b', 1)",
     "expect_error": "No function matches",
     "note": "integer value args are not implicitly castable to JSON"},
    {"name": "w5_err_type_int_path",
     "query": "SELECT json_type('{\"a\":1}', 1)",
     "expect_error": "No function matches",
     "note": "json_type only accepts string/list paths"},
    # ---- fix wave: wildcard/recursive binding + results --------------------
    {"name": "w5_wild_types",
     "query": "SELECT typeof(json_extract('{\"a\":1,\"b\":2}', '$.*')) AS a, typeof(json_extract('{\"a\":[1,2]}', '$.a[*]')) AS b, typeof(json_extract('{\"a\":{\"b\":1}}', '$..a')) AS c, typeof(json_exists('{\"a\":1}', '$.*')) AS d, typeof(json_array_length('{\"a\":[[1]]}', '$.a[*]')) AS e, typeof(json_extract_string('{\"a\":[\"x\"]}', '$.a[*]')) AS f, typeof(json_value('{\"a\":[1]}', '$.a[*]')) AS g, typeof(json_type('{\"a\":[1]}', '$.a[*]')) AS h, typeof(json_keys('{\"a\":{\"x\":1}}', '$.*')) AS i",
     "note": "wildcard/recursive paths bind list result types directly"},
    {"name": "w5_wild_results_direct",
     "query": "SELECT json_array_length('{\"a\":[[1,2],[3]]}', '$.a[*]') AS a, json_exists('{\"a\":1,\"b\":2}', '$.*')::VARCHAR AS b, json_extract('{\"a\":1,\"b\":2}', '$.*')::VARCHAR AS c, json_extract_string('{\"a\":[\"x\",\"y\"]}', '$.a[*]')::VARCHAR AS d, json_keys('{\"a\":{\"x\":1},\"b\":{\"y\":2}}', '$.*')::VARCHAR AS e, json_extract('{\"a\":{\"b\":1}}', '$..b')::VARCHAR AS f",
     "note": "direct wildcard results (no to_json wrapping)"},
    {"name": "w5_recursive_paths",
     "query": "SELECT typeof(json_extract('{\"a\":{\"b\":1},\"x\":[{\"b\":2}]}', '$..*')) AS a, to_json(json_extract('{\"a\":{\"b\":1},\"x\":[{\"b\":2}]}', '$..*')) AS b, json_extract('{\"a\":[1,2],\"x\":{\"b\":[3,4]}}', '$..[1]')::VARCHAR AS c, to_json(json_extract('{\"a\":[[1,2],[3,4]]}', '$..[1]')) AS d, json_extract('{\"a\":[1,2,3]}', '$..[-1]')::VARCHAR AS e, to_json(json_extract('{\"a\":{\"b\":{\"b\":1}},\"x\":{\"b\":2}}', '$..b')) AS f, json_extract('{\"a\":{\"b\":1},\"x\":[{\"b\":2}]}', '$..[*].b')::VARCHAR AS g, json_extract('{\"a\":[1,2]}', '$..[*]')::VARCHAR AS h, length(json_extract('{\"a\":{\"b\":1},\"x\":[{\"b\":2}]}', '$..*')) AS i",
     "note": "$..* / $..[i] / $..[*] recursive descent (breadth-first)"},
    {"name": "w5_err_modify_wildcard",
     "query": "SELECT json_insert('{\"a\":1}', '$.*', '2'::JSON)",
     "expect_error": "JSON path wildcards are not supported in JSON modification functions",
     "note": "wildcards rejected in modify functions"},
    {"name": "w5_modify_duplicate_keys",
     "query": "SELECT json_set('{\"b\":3,\"a\":1,\"a\":2,\"c\":4}', '$.a', '9'::JSON) AS a, json_replace('{\"b\":3,\"a\":1,\"a\":2,\"c\":4}', '$.a', '9'::JSON) AS b, json_remove('{\"b\":3,\"a\":1,\"a\":2,\"c\":4}', '$.a') AS c, json_insert('{\"a\":1,\"a\":2}', '$.c', '3'::JSON) AS d, json_set('{\"a\":1,\"a\":2,\"a\":3}', '$.a', '9'::JSON) AS e, json_set('{\"o\":{\"a\":1,\"a\":2}}', '$.o.a', '9'::JSON) AS f, json_remove('{\"o\":{\"a\":1,\"a\":2}}', '$.o.a') AS g, json_set('{\"a\":{\"x\":1},\"a\":{\"y\":2}}', '$.a.z', '9'::JSON) AS h",
     "note": "duplicate-key modify semantics (set/replace collapse, remove drops all)"},
    {"name": "w5_merge_variadic",
     "query": "SELECT json_merge_patch('{\"a\":1}', '{\"b\":2}', '{\"a\":3}') AS a, json_merge_patch('{\"a\":1}', '{\"b\":2}', '{\"c\":3}', '{\"d\":4}') AS b, json_deep_merge('{\"a\":{\"b\":1}}', '{\"a\":{\"c\":2}}', '{\"a\":{\"d\":3}}') AS c, json_merge_patch('{\"a\":1}', NULL, '{\"b\":2}') AS d, json_deep_merge('{\"a\":1}', NULL, '{\"b\":2}') AS e, json_merge_patch('{\"a\":1}', '{\"b\":2}', NULL) AS f",
     "note": "2+ variadic merge args like 2.0.1"},
    {"name": "w5_mdiff_equal_scalars",
     "query": "SELECT json_merge_patch_diff('[1,2]', '[1,2]') AS a, json_merge_patch_diff('1', '1') AS b, json_merge_patch_diff('NaN', 'NaN') AS c, json_merge_patch_diff('null', 'null') AS d, json_merge_patch_diff('{\"a\":[1,2]}', '{\"a\":[1,2]}') AS e, json_merge_patch_diff('{\"a\":[1,2]}', '{\"a\":[1,3]}') AS f, json_merge_patch_diff('{\"a\":1}', '{\"a\":1,\"b\":2}') AS g, json_merge_patch_diff('1', '{\"a\":1}') AS h, json_merge_patch_diff('{\"a\":1}', '2') AS i",
     "note": "equal non-objects diff to the right-hand value"},
    {"name": "w5_contains_duplicates",
     "query": "SELECT json_contains('{\"a\":1,\"a\":2}', '{\"a\":1,\"a\":2}') AS a, json_contains('{\"a\":2,\"a\":1}', '{\"a\":1,\"a\":2}') AS b, json_contains('{\"a\":1,\"a\":2}', '{\"a\":2,\"a\":1}') AS c, json_contains('{\"a\":1,\"a\":2}', '{\"a\":1}') AS d, json_contains('{\"a\":1,\"a\":2}', '{\"a\":2}') AS e, json_contains('{\"a\":1}', '{\"a\":1,\"a\":1}') AS f, json_contains('{\"a\":1,\"b\":2,\"a\":2}', '{\"b\":2,\"a\":1,\"a\":2}') AS g",
     "note": "duplicate-key object equality is order-sensitive"},
    {"name": "w5_strftime_null_format",
     "query": "SELECT json_copy_strftime_if_date(42, NULL) AS a, json_copy_strftime_if_date(42, 'x') AS b, json_copy_strftime_if_timestamp(42, NULL) AS c, json_copy_strftime_if_date('abc', NULL) AS d, json_copy_strftime_if_date('2020-01-02'::DATE, NULL) AS e, json_copy_strftime_if_timestamp('2020-01-02 10:00:00'::TIMESTAMP, NULL) IS NULL AS f",
     "note": "non-temporal input passes through with NULL format"},
    {"name": "w5_nan_json",
     "query": "SELECT json('NaN') AS a, json('nan') AS b, json('-Infinity') AS c, to_json('NaN'::DOUBLE) AS d, to_json('Infinity'::DOUBLE) AS e, to_json('-Infinity'::DOUBLE) AS f, json_extract('{\"a\":NaN}', '$.a') AS g, json_extract_string('{\"a\":NaN}', '$.a') AS h, json_array('Infinity'::DOUBLE) AS i, json_array('NaN'::DOUBLE) AS j, json_quote('NaN'::DOUBLE) AS k, json_merge_patch('NaN', 'NaN') AS l, 'NaN'::JSON AS m, 'Infinity'::JSON AS n, 'inf'::JSON AS o, '-inf'::JSON AS p, ('NaN'::DOUBLE)::JSON AS q, ('Infinity'::DOUBLE)::JSON AS r, (1e20::DOUBLE)::JSON AS s, (1e21::DOUBLE)::JSON AS t, (1e-7::DOUBLE)::JSON AS u, json_valid('NaN') AS v, json_type('Infinity') AS w, json_structure('[NaN,Infinity]') AS x",
     "note": "NaN/Infinity survive JSON validation, casts and functions"},
]

# Deep-nesting goldens (oracle probed: valid/type/json/pretty survive 100k
# nesting; pretty is O(n^2) spaces so 100k pretty is OutOfMemory on the oracle
# and is asserted only at 2000).


def _w5_deep_arr(n):
    return "[" * n + "1" + "]" * n


def _w5_deep_obj(n):
    return "{\"a\":" * n + "1" + "}" * n


_arr2000 = "repeat('[', 2000) || '1' || repeat(']', 2000)"
CASES.append({
    "name": "w5_deep_nesting_2000",
    "query": "SELECT json_valid(" + _arr2000 + ") AS a, json_type(" + _arr2000 + ") AS b,"
             " length(json(" + _arr2000 + ")) AS c, length(json_pretty(" + _arr2000 + ")) AS d,"
             " length(CAST(" + _arr2000 + " AS JSON)) AS e, length(json_extract(" + _arr2000 + ", '$')) AS f",
    "note": "2000-level nesting: valid/type/json/pretty/cast/extract like the oracle",
})

_arr100k = "repeat('[', 100000) || '1' || repeat(']', 100000)"
CASES.append({
    "name": "w5_deep_nesting_100k",
    "query": "SELECT json_valid(" + _arr100k + ") AS a, json_type(" + _arr100k + ") AS b,"
             " length(json(" + _arr100k + ")) AS c, length(CAST(" + _arr100k + " AS JSON)) AS d,"
             " length(json_extract(" + _arr100k + ", '$')) AS e",
    "note": "100k-level nesting succeeds iteratively (no crash/trap/hang)",
})
_obj100k = "repeat('{\"a\":', 100000) || '1' || repeat('}', 100000)"

CASES.append({
    "name": "w5_deep_nesting_obj_100k",
    "query": "SELECT json_valid(" + _obj100k + ") AS a, json_type(" + _obj100k + ") AS b,"
             " length(json(" + _obj100k + ")) AS c",
    "note": "100k-level object nesting succeeds iteratively",
})

# Direct JSON[] rendering (no to_json masking): elements are raw JSON text,
# joined with ", ", SQL NULL entries uppercase.
CASES.append({
    "name": "w5_wild_json_array_render",
    "query": "SELECT json_extract('{\"a\":{\"b\":1}}','$..a')::VARCHAR AS a, json_extract('[\"x\"]','$[*]')::VARCHAR AS b, json_extract('{\"a\":[1,2]}','$.*')::VARCHAR AS c, json_extract('{\"a\":[1,\"x\",true,null,3.5,[4],{\"k\":5}]}','$.a[*]')::VARCHAR AS d, json_extract('{\"a\":\"str\",\"b\":2,\"c\":null}','$.*')::VARCHAR AS e, json_extract('{\"a\":{\"b\":1},\"c\":{\"b\":[2,3]},\"d\":[\"x\",null]}','$..b')::VARCHAR AS f, json_extract('{\"a\":[[1],[2,3]]}','$..[*]')::VARCHAR AS g",
    "note": "wildcard/recursive JSON[] cast to VARCHAR prints raw JSON elements",
})
CASES.append({
    "name": "w5_wild_json_array_render_more",
    "query": "SELECT json_extract('{\"a\":[[1],[2,3]]}','$..a')::VARCHAR AS a, json_extract('{\"a\":[{\"b\":\"x,y\"}]}','$.a[*]')::VARCHAR AS b, json_extract('{\"a\":[]}','$.a[*]')::VARCHAR AS c, json_extract('{\"a\":[1,null]}','$.a[*]')::VARCHAR AS d, json_extract('{\"a\":1}', ['$.a','$.z'])::VARCHAR AS e, json_extract('{\"a\":[1,2]}','$.a[*]')::JSON AS f, CAST(json_extract('{\"a\":[1,2]}','$.a[*]')::VARCHAR[] AS VARCHAR) AS g",
    "note": "JSON[] rendering edge shapes: nested, comma string, empty, null, path array NULL",
})
CASES.append({
    "name": "w5_merge_patch_diff_dupkeys",
    "query": "SELECT json_merge_patch_diff('{\"a\":1,\"a\":2}','{\"a\":1,\"a\":2}') AS a, json_merge_patch_diff('{\"b\":1,\"a\":1,\"a\":2}','{\"b\":1,\"a\":1,\"a\":2}') AS b, json_merge_patch_diff('{\"a\":1,\"a\":2}','{\"a\":2}') AS c, json_merge_patch_diff('{\"a\":2}','{\"a\":1,\"a\":2}') AS d, json_merge_patch_diff('{\"a\":1,\"a\":2}','{\"a\":1}') AS e, json_merge_patch_diff('{\"a\":1,\"a\":2}','{\"a\":1,\"a\":3}') AS f, json_merge_patch_diff('{\"a\":1,\"a\":2}','{\"b\":1}') AS g, json_merge_patch_diff('{\"a\":{\"x\":1,\"x\":2}}','{\"a\":{\"x\":1,\"x\":2}}') AS h, json_merge_patch_diff('{\"a\":[1,2]}','{\"a\":[1,2]}') AS i",
    "note": "duplicate-key objects diff to effective values; equal arrays still collapse",
})

# Non-constant wildcard path must raise DuckDB's constant-parameter error.
_W5_CONST_WILD = "JSON path cannot contain wildcards if the path is not a constant parameter"
_w5_wild_cases = [
    ("json_extract", "{\"a\":1,\"b\":2}", "$.*"),
    ("json_extract_path", "{\"a\":1,\"b\":2}", "$.*"),
    ("json_extract_string", "{\"a\":[1,2]}", "$.a[*]"),
    ("json_extract_path_text", "{\"a\":[1,2]}", "$..a"),
    ("json_value", "{\"a\":[1,2]}", "$.a[*]"),
    ("json_type", "{\"a\":[1,2]}", "$.a[*]"),
    ("json_keys", "{\"a\":{\"x\":1}}", "$.*"),
    ("json_array_length", "{\"a\":[[1,2]]}", "$.a[*]"),
    ("json_exists", "{\"a\":1}", "$.*"),
]
for _fn, _doc, _path in _w5_wild_cases:
    CASES.append({
        "name": "w5_nonconst_wildcard_" + _fn,
        "query": "SELECT " + _fn + "(j,p) FROM (VALUES ('" + _doc + "','" + _path + "')) t(j,p)",
        "expect_error": _W5_CONST_WILD,
        "note": "non-constant wildcard path rejected for " + _fn,
    })
CASES.append({
    "name": "w5_nonconst_plain_path_ok",
    "query": "SELECT json_extract(j,p) AS v FROM (VALUES ('{\"a\":1}','$.a')) t(j,p)",
    "note": "non-constant non-wildcard path still resolves",
})
CASES.append({
    "name": "w5_variant_nan_inf_render",
    "query": "SELECT 'NaN'::JSON::VARIANT::VARCHAR AS a, ('NaN'::DOUBLE)::VARIANT::VARCHAR AS b, 'Infinity'::JSON::VARIANT::VARCHAR AS c, ('Infinity'::DOUBLE)::VARIANT::VARCHAR AS d, '-Infinity'::JSON::VARIANT::VARCHAR AS e, ('-Infinity'::DOUBLE)::VARIANT::VARCHAR AS f, 'inf'::JSON::VARIANT::VARCHAR AS g, '-inf'::JSON::VARIANT::VARCHAR AS h, '{\"a\":NaN,\"b\":Infinity,\"c\":-Infinity,\"d\":[1,NaN]}'::JSON::VARIANT::VARCHAR AS i",
    "note": "VARIANT renders NaN/Inf as nan/inf/-inf (nested too)",
})


# Deferred W5 JSON names: from_json/json_transform, SQL/plan serialize/deserialize, json_group_* aggregates.

CASES.append({
    "name": "w5_from_json_basic",
    "query": "SELECT to_json(from_json('[1,2]','[\"INTEGER\"]')) AS a, typeof(from_json('[1,2]','[\"INTEGER\"]')) AS at, to_json(from_json('{\"a\":1,\"b\":2}','{\"a\":\"INTEGER\",\"b\":\"VARCHAR\"}')) AS b, typeof(from_json('{\"a\":1,\"b\":2}','{\"a\":\"INTEGER\",\"b\":\"VARCHAR\"}')) AS bt, to_json(from_json_strict('[null,1]','[\"INTEGER\"]')) AS c, to_json(from_json('{\"a\":{\"b\":1}}','{\"a\":{\"b\":\"INTEGER\"}}')) AS d, to_json(from_json('[{\"b\":1},{\"b\":2}]','[{\"b\":\"INTEGER\"}]')) AS e, to_json(from_json('{\"a\":1}','{\"a\":\"JSON\"}')) AS f",
    "note": "from_json/json_transform_sql: structure JSON -> LIST/STRUCT/JSON types and values",
})
CASES.append({
    "name": "w5_from_json_lenient_and_strict",
    "query": "SELECT to_json(from_json('[1,\"a\",null,true]','[\"INTEGER\"]')) AS a, to_json(from_json('{\"a\":1}','{\"a\":\"INTEGER\",\"b\":\"INTEGER\"}')) AS b, to_json(from_json('{\"a\":1}','[\"INTEGER\"]')) AS c, to_json(from_json('{\"a\":1}','{\"a\":{\"b\":\"INTEGER\"}}')) AS d, to_json(from_json('[1,2,3]','\"INTEGER[2]\"')) AS e, to_json(from_json('null','\"INTEGER\"')) AS f, to_json(json_transform('[1,\"a\"]','[\"INTEGER\"]')) AS g, to_json(json_transform_strict('{\"a\":1}','{\"a\":\"INTEGER\"}')) AS h, to_json(json_transform('{\"a\":[1,2]}','{\"a\":\"INTEGER[]\"}')) AS i, to_json(json_transform('{\"a\":1}','{\"a\":\"VARCHAR\"}')) AS j, to_json(json_transform('{\"a\":1,\"b\":2}','{\"b\":\"INTEGER\",\"a\":\"INTEGER\"}')) AS k",
    "note": "from_json lenient NULLs / shape fallbacks and strict success",
})
CASES.append({
    "name": "w5_from_json_types",
    "query": "SELECT typeof(from_json('1','\"DECIMAL(4,2)\"')) AS a, to_json(from_json('\"2020-01-01\"','\"DATE\"')) AS b, typeof(from_json('\"2020-01-01T10:00:00\"','\"TIMESTAMP\"')) AS c, to_json(from_json('{\"a\":1}','{\"a\":\"JSON\"}')) AS d, to_json(from_json('[1,2]','[\"UBIGINT\"]')) AS e, to_json(from_json('{\"a\":1}','{\"a\":\"MAP(VARCHAR, INTEGER)\"}')) AS f, from_json('1','\"DECIMAL(4,2)\"') AS g, to_json(from_json('true','\"BOOLEAN\"')) AS h, to_json(from_json('1','\"BOOLEAN\"')) AS i",
    "note": "from_json target types: DECIMAL, DATE, TIMESTAMP, JSON, UBIGINT, MAP, BOOLEAN",
})
CASES.append({
    "name": "w5_err_from_json_strict_cast",
    "expect_error": "Failed to cast value to numerical",
    "query": "SELECT from_json_strict('[1,\"a\"]','[\"INTEGER\"]')",
    "note": "strict cast failure message",
})
CASES.append({
    "name": "w5_err_from_json_strict_key",
    "expect_error": "does not have key",
    "query": "SELECT json_transform_strict('{\"a\":1}','{\"a\":\"INTEGER\",\"b\":\"INTEGER\"}')",
    "note": "strict missing key",
})
CASES.append({
    "name": "w5_err_from_json_shape",
    "expect_error": "Expected ARRAY, but got OBJECT",
    "query": "SELECT from_json_strict('{\"a\":1}','[\"INTEGER\"]')",
    "note": "strict array/object shape mismatch",
})
CASES.append({
    "name": "w5_err_from_json_array_size",
    "expect_error": "Expected array of size 2",
    "query": "SELECT from_json_strict('[1,2,3]','\"INTEGER[2]\"')",
    "note": "fixed array size mismatch",
})
CASES.append({
    "name": "w5_err_from_json_struct_too_many",
    "expect_error": "Too many values in array of JSON structure",
    "query": "SELECT from_json('1','[\"INTEGER\",\"VARCHAR\"]')",
    "note": "structure array must hold one element type",
})
CASES.append({
    "name": "w5_err_from_json_struct_empty",
    "expect_error": "Empty object in JSON structure",
    "query": "SELECT from_json('1','{}')",
    "note": "empty structure object",
})
CASES.append({
    "name": "w5_err_from_json_struct_bad",
    "expect_error": "invalid JSON structure",
    "query": "SELECT from_json('1','1')",
    "note": "invalid JSON structure",
})
CASES.append({
    "name": "w5_err_from_json_unknown_type",
    "expect_error": "Type with name NOSUCHTYPE does not exist",
    "query": "SELECT from_json('1','\"NOSUCHTYPE\"')",
    "note": "unknown type in structure",
})
CASES.append({
    "name": "w5_err_from_json_nonconst_structure",
    "expect_error": "must be a constant expression",
    "query": "SELECT from_json(j,s) FROM (VALUES ('[1]','[\"INTEGER\"]')) t(j,s)",
    "note": "structure argument must be a constant expression",
})
CASES.append({
    "name": "w5_err_from_json_malformed",
    "expect_error": "Malformed JSON at byte 1 of input: unexpected character",
    "query": "SELECT from_json('{bad','[\"INTEGER\"]')",
    "note": "malformed input document",
})
CASES.append({
    "name": "w5_err_json_transform_unknown_type",
    "expect_error": "Type with name NOSUCHTYPE does not exist",
    "query": "SELECT json_transform('{\"a\":1}','{\"a\":\"NOSUCHTYPE\"}')",
    "note": "unknown type in json_transform",
})
CASES.append({
    "name": "w5_json_group_array",
    "query": "SELECT json_group_array(x) AS a, typeof(json_group_array(x)) AS t FROM (VALUES (1),(2)) t(x)",
    "note": "json_group_array aggregate and JSON type",
})
CASES.append({
    "name": "w5_json_group_array_nulls_empty",
    "query": "SELECT (SELECT json_group_array(x) FROM (VALUES (NULL),(1)) t(x))::VARCHAR AS a, (SELECT json_group_array(x) IS NULL FROM (SELECT 1 AS x WHERE false)) AS b, (SELECT json_group_array(x) FROM (VALUES ('a'),('b')) t(x))::VARCHAR AS c, (SELECT json_group_array(x) FROM (VALUES ([1,2])) t(x))::VARCHAR AS d, (SELECT json_group_array(x) FROM (VALUES (DATE '2020-01-01')) t(x))::VARCHAR AS e, (SELECT json_group_array(x) FROM (VALUES (1::DECIMAL(10,2))) t(x))::VARCHAR AS f",
    "note": "json_group_array NULL rows, empty group, strings/lists/dates/decimals",
})
CASES.append({
    "name": "w5_json_group_object",
    "query": "SELECT (SELECT json_group_object(k,v) FROM (VALUES ('a',1),('b',2)) t(k,v))::VARCHAR AS a, (SELECT json_group_object(k,v) FROM (VALUES ('a',1),('a',2)) t(k,v))::VARCHAR AS b, (SELECT json_group_object(k,v) FROM (VALUES ('a',NULL)) t(k,v))::VARCHAR AS c, (SELECT json_group_object(k,v) FROM (VALUES (1,2)) t(k,v))::VARCHAR AS d, (SELECT json_group_object(k,v) FROM (VALUES ('a',[1,2])) t(k,v))::VARCHAR AS e, (SELECT json_group_object(k,v) IS NULL FROM (SELECT 'a' AS k, 1 AS v WHERE false)) AS f, typeof((SELECT json_group_object(k,v) FROM (VALUES ('a',1)) t(k,v))) AS g",
    "note": "json_group_object keys/values, duplicates, empty",
})
CASES.append({
    "name": "w5_err_json_group_object_null_key",
    "expect_error": "json_group_object key cannot be NULL",
    "query": "SELECT json_group_object(k,v) FROM (VALUES (NULL,1)) t(k,v)",
    "note": "json_group_object NULL key",
})
CASES.append({
    "name": "w5_json_group_structure",
    "query": "SELECT (SELECT json_group_structure(x) FROM (VALUES (1),(2)) t(x))::VARCHAR AS a, (SELECT json_group_structure(x) FROM (VALUES (1),(2.5)) t(x))::VARCHAR AS b, (SELECT json_group_structure(x) FROM (VALUES ('a'),('b')) t(x))::VARCHAR AS c, (SELECT json_group_structure(x) FROM (VALUES ([1,2])) t(x))::VARCHAR AS d, (SELECT json_group_structure(x) FROM (VALUES ({'a':1}),({'a':2,'b':'x'})) t(x))::VARCHAR AS e, (SELECT json_group_structure(x) IS NULL FROM (SELECT 1 AS x WHERE false)) AS f, typeof((SELECT json_group_structure(x) FROM (VALUES (1)) t(x))) AS g",
    "note": "json_group_structure scalar/list/struct structures",
})
CASES.append({
    "name": "w5_json_serialize_sql_basic",
    "query": "SELECT json_serialize_sql('SELECT 1') AS a, json_serialize_sql('SELECT 1+1 AS x') AS b, json_serialize_sql('SELECT 1 AS a, ''x'' AS b FROM t WHERE a > 2') AS c, json_serialize_sql('VALUES (1, ''a''), (2, ''b'')') AS d",
    "note": "AST JSON for simple SELECT/VALUES",
})
CASES.append({
    "name": "w5_json_serialize_sql_more",
    "query": "SELECT json_serialize_sql('SELECT * FROM t') AS a, json_serialize_sql('SELECT a FROM t ORDER BY a DESC LIMIT 3') AS b, json_serialize_sql('SELECT lower(''A'')') AS c, json_serialize_sql('SELECT * FROM t AS x') AS d, json_serialize_sql('SELECT a AS x FROM db.sch.t') AS e, json_serialize_sql('SELECT 1.5, true, NULL, -1, ''a''''b'' AS q, a.b, t.*') AS f, json_serialize_sql('SELECT a FROM t WHERE a = 1 AND b <> 2') AS g, json_serialize_sql('SELECT a FROM t ORDER BY a ASC, b DESC NULLS FIRST LIMIT 3 OFFSET 1') AS h",
    "note": "AST JSON for columns/star/functions/where/order/limit",
})
CASES.append({
    "name": "w5_json_serialize_sql_errors_and_flags",
    "query": "SELECT json_serialize_sql('') AS a, json_serialize_sql('SELEC 1') AS b, json_serialize_sql('CREATE TABLE t (a INTEGER)') AS c, json_serialize_sql(NULL) IS NULL AS d, json_serialize_sql('SELECT 1', skip_null := true) AS e, json_serialize_sql('SELECT 1', skip_empty := true) AS f, json_serialize_sql('SELECT 1', skip_default := true) AS g, json_serialize_sql('SELECT 1', format := true) AS h, json_serialize_sql('SELECT 1', skip_null := true, skip_empty := true, skip_default := true, format := true) AS i",
    "note": "serialize_sql error objects, flags and pretty format",
})
CASES.append({
    "name": "w5_json_deserialize_sql",
    "query": "SELECT json_deserialize_sql(json_serialize_sql('SELECT 1+1 AS x')) AS a, json_deserialize_sql(json_serialize_sql('VALUES (1, ''a''), (2, ''b'')')) AS b, json_deserialize_sql(json_serialize_sql('SELECT a FROM t WHERE a > 2')) AS c, json_deserialize_sql(json_serialize_sql('SELECT a FROM t ORDER BY a DESC LIMIT 3')) AS d, json_deserialize_sql(json_serialize_sql('SELECT 1.5, true, NULL, -1, ''a''''b'' AS q, a.b, t.*')) AS e, json_deserialize_sql(json_serialize_sql('SELECT a AS x FROM db.sch.t')) AS f",
    "note": "json_deserialize_sql roundtrips",
})
CASES.append({
    "name": "w5_err_json_deserialize_bad",
    "expect_error": "no statements array",
    "query": "SELECT json_deserialize_sql('{}')",
    "note": "deserialize error: no statements array",
})
CASES.append({
    "name": "w5_err_json_deserialize_malformed",
    "expect_error": "Malformed JSON at byte 1 of input",
    "query": "SELECT json_deserialize_sql('{bad')",
    "note": "deserialize error: malformed JSON",
})
CASES.append({
    "name": "w5_json_serialize_plan",
    "query": "SELECT json_serialize_plan('SELECT 1') AS a, json_serialize_plan('SELECT 1+1 AS x') AS b, json_serialize_plan('SELECT ''x'' AS s') AS c, json_serialize_plan('SELECT 1.5 AS d') AS d, json_serialize_plan('SELECT NULL AS n') AS e, json_serialize_plan('SELECT true AS b') AS f, json_serialize_plan('') AS g, json_serialize_plan('SELEC 1') AS h, json_serialize_plan('SELECT 1+1 AS x', optimize := true) AS i, json_serialize_plan('SELECT 1+1 AS x', skip_default := true) AS j, json_serialize_plan('SELECT 1', format := true) AS k, json_serialize_plan('SELECT 1+1 AS x', skip_null := true, skip_empty := true, skip_default := true, format := true, optimize := true) AS l",
    "note": "json_serialize_plan constant SELECT plans, optimize and flags",
})

# ---- W5 deferred-JSON review fixes ------------------------------------------

CASES.append({
    "name": "w5_from_json_wide_integers",
    "query": r"""SELECT from_json('10000000000000000001','"UBIGINT"') AS a, from_json('18446744073709551615','"UBIGINT"') AS b, from_json('170141183460469231731687303715884105727','"HUGEINT"') AS c, from_json('340282366920938463463374607431768211455','"UHUGEINT"') AS d, from_json('1e2','"BIGINT"') AS e, from_json('1.5','"BIGINT"') AS f, from_json('1e2','"UHUGEINT"') AS g, from_json('-1','"UBIGINT"') IS NULL AS h""",
    "note": "wide integer conversion exact above i64 (UBIGINT/HUGEINT/UHUGEINT)",
})
CASES.append({
    "name": "w5_err_from_json_strict_wide_overflow",
    "expect_error": "Failed to cast value to numerical: 18446744073709551616",
    "query": r"""SELECT from_json_strict('18446744073709551616','"UBIGINT"')""",
    "note": "strict wide-integer overflow reports cast numerical error",
})
CASES.append({
    "name": "w5_err_from_json_strict_huge_overflow",
    "expect_error": "Failed to cast value to numerical: 170141183460469231731687303715884105728",
    "query": r"""SELECT from_json_strict('170141183460469231731687303715884105728','"HUGEINT"')""",
    "note": "strict HUGEINT overflow reports cast numerical error",
})
CASES.append({
    "name": "w5_from_json_enum",
    "query": r"""SELECT from_json('"a"','"ENUM(''a'',''b'')"') AS e, typeof(from_json('"a"','"ENUM(''a'',''b'')"')) AS t, to_json(from_json('"a"','"ENUM(''a'',''b'')"')) AS j, from_json('"bad"','"ENUM(''a'',''b'')"') IS NULL AS n""",
    "note": "ENUM structure parsing, value/typeof, lenient invalid NULL",
})
CASES.append({
    "name": "w5_err_from_json_strict_enum_invalid",
    "expect_error": "Could not convert string 'bad' to ENUM('a', 'b')",
    "query": r"""SELECT from_json_strict('"bad"','"ENUM(''a'',''b'')"')""",
    "note": "strict ENUM invalid label error",
})
CASES.append({
    "name": "w5_from_json_union",
    "query": r"""SELECT to_json(from_json('{"i":1}','"UNION(i INTEGER, s VARCHAR)"')) AS j, typeof(from_json('{"i":1}','"UNION(i INTEGER, s VARCHAR)"')) AS t, from_json('{"i":1}','"UNION(i INTEGER, s VARCHAR)"') IS NOT NULL AS ok, from_json('1','"UNION(i INTEGER, s VARCHAR)"') IS NULL AS bad, json_group_array(union_value(i:=1))::VARCHAR AS ga, json_group_structure(union_value(i:=1))::VARCHAR AS gs""",
    "note": "UNION from_json value/typeof/lenient NULL and union aggregates",
})
CASES.append({
    "name": "w5_err_from_json_strict_union_invalid",
    "expect_error": "Expected an object representing a union, got sint",
    "query": r"""SELECT from_json_strict('-1','"UNION(i INTEGER, s VARCHAR)"')""",
    "note": "strict UNION non-object error",
})
CASES.append({
    "name": "w5_err_from_json_strict_union_multi_key",
    "expect_error": "Found object containing more than one key, instead of union",
    "query": r"""SELECT from_json_strict('{"i":1,"s":"x"}','"UNION(i INTEGER, s VARCHAR)"')""",
    "note": "strict UNION multiple keys error",
})
CASES.append({
    "name": "w5_from_json_uuid",
    "query": r"""SELECT from_json('"550E8400-E29B-41D4-A716-446655440000"','"UUID"') AS u, from_json('"bad"','"UUID"') IS NULL AS n, typeof(from_json('"550e8400-e29b-41d4-a716-446655440000"','"UUID"')) AS t""",
    "note": "UUID parsing normalization and lenient invalid NULL",
})
CASES.append({
    "name": "w5_err_from_json_strict_uuid_invalid",
    "expect_error": "Could not convert string 'bad' to UUID",
    "query": r"""SELECT from_json_strict('"bad"','"UUID"')""",
    "note": "strict UUID invalid error",
})
CASES.append({
    "name": "w5_from_json_map_duplicate_keys",
    "query": r"""SELECT from_json('{"a":1,"a":2}','"MAP(VARCHAR, INTEGER)"') IS NULL AS n, to_json(from_json('{"a":1,"b":2}','"MAP(VARCHAR, INTEGER)"')) AS j, typeof(from_json('{"a":1}','"MAP(VARCHAR, INTEGER)"')) AS t""",
    "note": "MAP duplicate keys lenient NULL, valid map to_json/typeof",
})
CASES.append({
    "name": "w5_err_from_json_strict_map_duplicate_keys",
    "expect_error": "Map keys must be unique",
    "query": r"""SELECT from_json_strict('{"a":1,"a":2}','"MAP(VARCHAR, INTEGER)"')""",
    "note": "strict MAP duplicate keys error",
})
CASES.append({
    "name": "w5_json_serialize_sql_operators_spans",
    "query": r"""SELECT json_serialize_sql('SELECT a <= 2, a >= 2 FROM t') AS a, json_serialize_sql('SELECT a*b, 2*3 FROM t') AS b, json_serialize_sql('SELECT NOT a = 1 FROM t') AS c, json_serialize_sql('SELECT a FROM t WHERE (a = 1 OR b = 2) AND c = 3') AS d, json_serialize_sql('SELECT (1+2)*3') AS e""",
    "note": "serialize_sql compare names, operator spans, NOT precedence, paren span",
})
CASES.append({
    "name": "w5_json_serialize_sql_offset_skip_default_coalesce",
    "query": r"""SELECT json_serialize_sql('SELECT a FROM t OFFSET 1') AS a, json_serialize_sql('SELECT a FROM t LIMIT 3', skip_default := true) AS b, json_serialize_sql('SELECT coalesce(a,b)') AS c""",
    "note": "serialize_sql OFFSET, skip_default LIMIT_MODIFIER, OPERATOR_COALESCE",
})
CASES.append({
    "name": "w5_json_serialize_sql_error_shapes",
    "query": r"""SELECT json_serialize_sql('SELECT 1 +') AS a, json_serialize_sql('SELECT') AS b, json_serialize_sql('SELECT ''abc') AS c, json_serialize_sql('SELECT "abc') AS d, json_serialize_sql('SELECT 1 /* unterminated') AS e""",
    "note": "serialize_sql error JSON shapes, location [pos,len], EOF token messages",
})
CASES.append({
    "name": "w5_json_serialize_plan_negative_and_overflow",
    "query": r"""SELECT json_serialize_plan('SELECT -1') AS a, json_serialize_plan('SELECT -1.5') AS b, json_serialize_plan('SELECT 1-2', optimize := true) AS c, json_serialize_plan('SELECT 2*3') AS d, json_serialize_plan('SELECT (1+2)*3') AS e, json_serialize_plan('SELECT 9223372036854775807+1', optimize := true) AS f, json_serialize_plan('SELECT 9223372036854775807*2', optimize := true) AS g, json_serialize_plan('SELECT -9223372036854775808-1', optimize := true) AS h, json_serialize_plan('SELECT -9223372036854775808*-1', optimize := true) AS i, json_serialize_plan('SELECT (1+2)*3', optimize := false) AS j""",
    "note": "serialize_plan signed constants, checked overflow, spans, inner folding",
})
CASES.append({
    "name": "w5_json_deserialize_sql_roundtrip_fixes",
    "query": r"""SELECT json_deserialize_sql(json_serialize_sql('SELECT lower(trim('' A ''))')) AS a, json_deserialize_sql(json_serialize_sql('SELECT a FROM t WHERE NOT a = 1')) AS b, json_deserialize_sql(json_serialize_sql('SELECT coalesce(a,b)')) AS c, json_deserialize_sql(json_serialize_sql('SELECT a FROM t OFFSET 1')) AS d""",
    "note": "deserialize_sql keyword-name quoting, NOT, COALESCE, OFFSET",
})
CASES.append({
    "name": "w5_err_json_deserialize_statement_no_node",
    "expect_error": "no select node found in json",
    "query": r"""SELECT json_deserialize_sql('{"error":false,"statements":[{}]}')""",
    "note": "deserialize malformed AST statement error",
})
CASES.append({
    "name": "w5_json_serialize_sql_non_ascii",
    "query": r"""SELECT json_serialize_sql('SELECT ''é''') AS a, json_serialize_sql('SELECT "é"') AS b, json_serialize_sql('SELECT é') AS c""",
    "note": "UTF-8-safe lexer slices for strings, quoted and bare identifiers",
})
CASES.append({
    "name": "w5_json_serialize_sql_depth_limit",
    "query": "SELECT json_serialize_sql('SELECT " + "(" * 1000 + "1" + ")" * 1000 + "') AS a, json_serialize_sql('SELECT " + "(" * 2000 + "1" + ")" * 2000 + "') AS b",
    "note": "deep paren nesting returns clean parser depth-limit error JSON",
})

# ---- W5 deferred-JSON numeric conversion: half-to-even ties and unsigned negatives ----

_W5_NUM_TYPES = ["BIGINT", "INTEGER", "SMALLINT", "TINYINT", "HUGEINT", "UBIGINT", "UINTEGER", "USMALLINT", "UTINYINT", "UHUGEINT"]
_W5_NUM_UNSIGNED = ["UBIGINT", "UINTEGER", "USMALLINT", "UTINYINT", "UHUGEINT"]
_W5_NUM_VALS = ["0.5", "1.5", "2.5", "3.5", "4.5", "-0.5", "-1.5", "-2.5", "-4.5", "0.4", "-0.4", "-0.0"]
_W5_NUM_OK_UNSIGNED = ["0.5", "1.5", "2.5", "3.5", "4.5", "-0.5", "-0.4", "-0.0", "0.4"]
_W5_NUM_STRUCT_TYPES = ["BIGINT", "INTEGER", "UBIGINT", "UTINYINT"]
_W5_NUM_STRUCT_VALS = ["0.5", "2.5", "-0.5", "-0.4"]

for _ty in _W5_NUM_TYPES:
    _cols = []
    _ci = 0
    for _fn in ["from_json", "json_transform"]:
        for _v in _W5_NUM_VALS:
            _cols.append(_fn + "('" + _v + "','\"" + _ty + "\"') AS c" + str(_ci))
            _ci += 1
    CASES.append({
        "name": "w5_from_json_rounding_lenient_" + _ty.lower(),
        "query": "SELECT " + ", ".join(_cols),
        "note": _ty + " JSON numeric conversion half-to-even matrix (lenient)",
    })

for _ty in _W5_NUM_TYPES:
    _vals = _W5_NUM_VALS if _ty not in _W5_NUM_UNSIGNED else _W5_NUM_OK_UNSIGNED
    _cols = []
    _ci = 0
    for _fn in ["from_json_strict", "json_transform_strict"]:
        for _v in _vals:
            _cols.append(_fn + "('" + _v + "','\"" + _ty + "\"') AS c" + str(_ci))
            _ci += 1
    CASES.append({
        "name": "w5_from_json_rounding_strict_" + _ty.lower(),
        "query": "SELECT " + ", ".join(_cols),
        "note": _ty + " JSON numeric conversion half-to-even matrix (strict)",
    })

for _ty in _W5_NUM_UNSIGNED:
    for _v in ["-0.9", "-1.5"]:
        _tag = _v.replace("-", "m").replace(".", "_")
        CASES.append({
            "name": "w5_err_from_json_strict_neg_" + _ty.lower() + "_" + _tag,
            "expect_error": "Failed to cast value to numerical: " + _v,
            "query": "SELECT from_json_strict('" + _v + "','\"" + _ty + "\"')",
            "note": _ty + " strict negative fractional error",
        })

CASES.append({
    "name": "w5_err_json_transform_strict_neg_ubigint",
    "expect_error": "Failed to cast value to numerical: -0.9",
    "query": r"""SELECT json_transform_strict('-0.9','"UBIGINT"')""",
    "note": "json_transform_strict negative fractional error",
})
CASES.append({
    "name": "w5_from_json_rounding_exponents_and_wide",
    "query": r"""SELECT from_json('25e-1','"BIGINT"') AS a, from_json('1e3','"BIGINT"') AS b, from_json('-0.5e0','"UBIGINT"') AS c, from_json('9007199254740993','"BIGINT"') AS d, from_json('9007199254740993.0','"BIGINT"') AS e, from_json('123456789012345678.5','"HUGEINT"') AS f, from_json('18446744073709551615.0','"UBIGINT"') AS g""",
    "note": "exponent forms and double-rounded wide values",
})
CASES.append({
    "name": "w5_err_from_json_strict_neg_exp_ubigint",
    "expect_error": "Failed to cast value to numerical: -1.5",
    "query": r"""SELECT from_json_strict('-1.5e0','"UBIGINT"')""",
    "note": "strict negative fractional exponent to unsigned",
})
CASES.append({
    "name": "w5_err_from_json_strict_fractional_ubigint_overflow",
    "expect_error": "Failed to cast value to numerical: 18446744073709552000.0",
    "query": r"""SELECT from_json_strict('18446744073709551615.0','"UBIGINT"')""",
    "note": "fractional UBIGINT overflow reports double-rounded value",
})

for _ty in _W5_NUM_STRUCT_TYPES:
    _cols = []
    _ci = 0
    for _fn in ["from_json", "from_json_strict", "json_transform", "json_transform_strict"]:
        for _v in _W5_NUM_STRUCT_VALS:
            _cols.append(_fn + "('{\"a\":" + _v + "}','{\"a\":\"" + _ty + "\"}') AS c" + str(_ci))
            _ci += 1
    CASES.append({
        "name": "w5_from_json_rounding_struct_" + _ty.lower(),
        "query": "SELECT " + ", ".join(_cols),
        "note": _ty + " struct field JSON numeric conversion half-to-even",
    })

CASES.append({
    "name": "w5_err_from_json_strict_struct_neg_ubigint",
    "expect_error": "Failed to cast value to numerical: -1.5",
    "query": r"""SELECT from_json_strict('{"a":-1.5}','{"a":"UBIGINT"}')""",
    "note": "strict struct field negative fractional error",
})

CASES.append({
    "name": "w5_json_serialize_sql_upper_named_flags",
    "query": "SELECT json_serialize_sql('SELECT 1', SKIP_NULL := true) AS a, "
             "json_serialize_sql('SELECT 1', Skip_Null := true) AS b, "
             "json_serialize_sql('SELECT 1', SKIP_EMPTY := true, SKIP_DEFAULT := true, FORMAT := true) AS c",
    "note": "json_serialize_sql named flags match case-insensitively",
})
CASES.append({
    "name": "w5_json_serialize_plan_upper_named_flags",
    "query": "SELECT json_serialize_plan('SELECT 1', OPTIMIZE := true, FORMAT := false) AS a, "
             "json_serialize_plan('SELECT 1', SKIP_NULL := true) AS b",
    "note": "json_serialize_plan named flags match case-insensitively",
})
CASES.append({
    "name": "w5_err_json_serialize_duplicate_named_arg_case",
    "query": "SELECT json_serialize_sql('SELECT 1', skip_null := true, SKIP_NULL := false)",
    "expect_error": 'Duplicate named argument "SKIP_NULL" in function call to "json_serialize_sql"',
    "note": "duplicate named arguments are rejected case-insensitively",
})
