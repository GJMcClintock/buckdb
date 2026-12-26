"""Wave W8 golden cases: variant + spatial functions (DuckDB 2.0.1 oracle).

Conventions forced by the oracle/harness pair:
- VARIANT outputs are wrapped with ::JSON or to_json() (duckdb-python renders
  VARIANT objects as python dicts, so raw display is not comparable).
- List results (VARCHAR[]/BOOLEAN[]/...) are wrapped with to_json() for the same
  reason (python str() quotes strings and prints True/None).
- Golden cases only feed already-canonical JSON into ::VARIANT (key order sorted,
  numbers canonical) because the oracle's JSON->VARIANT cast canonicalizes
  (sorts keys, dedupes, rewrites numbers) while ours keeps the stored text.
- BLOB outputs are compared via roundtrips/equality, never displayed (python
  bytes repr vs our \\x text). Blob literals like '\\x00' are avoided: the
  bloodduck parser does not support \\xHH escapes in literals.
"""

CASES = [
    # ---- variant typeof / type ---------------------------------------------
    {"name": "w8_variant_typeof_json_scalars",
     "query": "SELECT variant_typeof('\"abc\"'::JSON::VARIANT) AS s, variant_typeof('\"\"'::JSON::VARIANT) AS e, "
              "variant_typeof('1'::JSON::VARIANT) AS u, variant_typeof('-1'::JSON::VARIANT) AS i, "
              "variant_typeof('1.5'::JSON::VARIANT) AS d, variant_typeof('0.1'::JSON::VARIANT) AS d2, "
              "variant_typeof('true'::JSON::VARIANT) AS t, variant_typeof('false'::JSON::VARIANT) AS f, "
              "variant_typeof('18446744073709551615'::JSON::VARIANT) AS umax, "
              "variant_typeof('18446744073709551616'::JSON::VARIANT) AS uover, "
              "variant_typeof('-9223372036854775808'::JSON::VARIANT) AS imin, "
              "variant_typeof('-9223372036854775809'::JSON::VARIANT) AS iover",
     "note": "variant_typeof JSON-provenance type names (UINT64/INT64/DOUBLE rules)"},
    {"name": "w8_variant_typeof_containers_null",
     "query": "SELECT variant_typeof('[]'::JSON::VARIANT) AS e, variant_typeof('[1,\"x\",null,true]'::JSON::VARIANT) AS a, "
              "variant_typeof('{}'::JSON::VARIANT) AS o, variant_typeof('{\"a\":{\"b\":[1]}}'::JSON::VARIANT) AS n, "
              "variant_typeof('{\"a\":1,\"b\":2,\"c\":3}'::JSON::VARIANT) AS keys, "
              "variant_typeof(NULL::VARIANT) AS nl, variant_typeof('null'::JSON::VARIANT) AS jn",
     "note": "ARRAY(n)/OBJECT(keys)/VARIANT_NULL incl SQL NULL input"},
    {"name": "w8_variant_type_paths",
     "query": "SELECT variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT) AS root, "
              "variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, 'a') AS a, "
              "variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, 'c') AS c, "
              "variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, 's') AS s, "
              "variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, 't') AS t, "
              "variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, 'z') AS z, "
              "variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, 'q') AS q, "
              "to_json(variant_type('{\"a\":{\"b\":1},\"c\":[1],\"s\":\"hi\",\"t\":true,\"z\":null}'::JSON::VARIANT, ['a','c','q','z','s'])) AS arr",
     "note": "variant_type with field path and path array"},
    # ---- keys / array_length / exists ---------------------------------------
    {"name": "w8_variant_keys",
     "query": "SELECT to_json(variant_keys('{\"b\":1,\"a\":2}'::JSON::VARIANT)) AS sorted, "
              "to_json(variant_keys('\"str\"'::JSON::VARIANT)) AS scalar, "
              "to_json(variant_keys('[1,2]'::JSON::VARIANT)) AS arr, "
              "to_json(variant_keys('true'::JSON::VARIANT)) AS bool, "
              "to_json(variant_keys('{\"b\":1,\"a\":2}'::JSON::VARIANT, 'a')) AS path_scalar_at_obj, "
              "to_json(variant_keys('{\"a\":{\"x\":1,\"w\":2}}'::JSON::VARIANT, 'a')) AS nested, "
              "to_json(variant_keys('{\"a\":1}'::JSON::VARIANT, ['a','q'])) AS paths",
     "note": "variant_keys sorts keys; scalar roots give []; missing path NULL"},
    {"name": "w8_variant_array_length",
     "query": "SELECT variant_array_length('[1,2,3]'::JSON::VARIANT) AS a, "
              "variant_array_length('{\"c\":[1,2,3]}'::JSON::VARIANT, 'c') AS p, "
              "variant_array_length('{\"a\":1}'::JSON::VARIANT) AS obj, "
              "variant_array_length('\"s\"'::JSON::VARIANT) AS str, "
              "variant_array_length('[]'::JSON::VARIANT) AS e, "
              "to_json(variant_array_length('{\"c\":[1,2,3]}'::JSON::VARIANT, ['c','a','q'])) AS paths, "
              "variant_array_length('null'::JSON::VARIANT) IS NULL AS jn",
     "note": "array length root and path forms; non-arrays 0; missing NULL"},
    {"name": "w8_variant_exists",
     "query": "SELECT variant_exists('{\"a\":1,\"z\":null}'::JSON::VARIANT, 'a') AS a, "
              "variant_exists('{\"a\":1,\"z\":null}'::JSON::VARIANT, 'z') AS z, "
              "variant_exists('{\"a\":1,\"z\":null}'::JSON::VARIANT, 'q') AS q, "
              "variant_exists('{\"a\":1,\"z\":null}'::JSON::VARIANT, '$') AS dollar, "
              "variant_exists('[1]'::JSON::VARIANT, 'a') AS non_obj, "
              "to_json(variant_exists('{\"a\":1}'::JSON::VARIANT, ['a','q'])) AS paths",
     "note": "exists sees null-valued fields; top-level field names only"},
    # ---- extract -------------------------------------------------------------
    {"name": "w8_variant_extract_fields",
     "query": "SELECT (variant_extract('{\"a\":{\"b\":2},\"c\":[10,20],\"s\":\"hi\"}'::JSON::VARIANT, 'a'))::JSON AS obj, "
              "(variant_extract('{\"a\":{\"b\":2},\"c\":[10,20],\"s\":\"hi\"}'::JSON::VARIANT, 'c'))::JSON AS arr, "
              "(variant_extract('{\"a\":{\"b\":2},\"c\":[10,20],\"s\":\"hi\"}'::JSON::VARIANT, 'q'))::JSON AS missing, "
              "variant_extract('{\"a\":null}'::JSON::VARIANT, 'a') IS NULL AS jn",
     "note": "field extract returns VARIANT; null value -> SQL NULL"},
    {"name": "w8_variant_extract_index",
     "query": "SELECT (variant_extract('[10,20,30]'::JSON::VARIANT, 1))::JSON AS i1, "
              "(variant_extract('[10,20,30]'::JSON::VARIANT, 3))::JSON AS i3, "
              "(variant_extract('[10,20,30]'::JSON::VARIANT, 4))::JSON AS oob, "
              "(variant_extract('{\"a\":1}'::JSON::VARIANT, 1))::JSON AS on_obj",
     "note": "1-based index extraction; out-of-range and object roots NULL"},
    {"name": "w8_variant_extract_index_zero_error",
     "query": "SELECT variant_extract('[10,20,30]'::JSON::VARIANT, 0)",
     "expect_error": "indexes are 1-based",
     "note": "index 0 is rejected with a binder-style error"},
    {"name": "w8_variant_extract_string_scalars",
     "query": "SELECT variant_extract_string('{\"s\":\"hi\",\"n\":1.50,\"t\":true,\"z\":null}'::JSON::VARIANT, 's') AS s, "
              "variant_extract_string('{\"s\":\"hi\",\"n\":1.50,\"t\":true,\"z\":null}'::JSON::VARIANT, 'n') AS n, "
              "variant_extract_string('{\"s\":\"hi\",\"n\":1.50,\"t\":true,\"z\":null}'::JSON::VARIANT, 't') AS t, "
              "variant_extract_string('{\"s\":\"hi\",\"n\":1.50,\"t\":true,\"z\":null}'::JSON::VARIANT, 'z') AS z, "
              "variant_extract_string('{\"s\":\"hi\",\"n\":1.50,\"t\":true,\"z\":null}'::JSON::VARIANT, 'q') AS q",
     "note": "extract_string unquotes scalars; containers/null/missing -> NULL"},
    {"name": "w8_variant_extract_string_containers",
     "query": "SELECT variant_extract_string('{\"a\":{\"b\":2},\"c\":[10,20,30]}'::JSON::VARIANT, 'a') AS o, "
              "variant_extract_string('{\"a\":{\"b\":2},\"c\":[10,20,30]}'::JSON::VARIANT, 'c') AS a, "
              "to_json(variant_extract_string('{\"s\":\"hi\",\"a\":{\"b\":2},\"n\":1.5,\"t\":true,\"z\":null}'::JSON::VARIANT, ['s','a','q','z','n','t'])) AS paths",
     "note": "containers render compact JSON; path-array form"},
    # ---- contains / normalize -------------------------------------------------
    {"name": "w8_variant_contains",
     "query": "SELECT variant_contains('{\"a\":{\"b\":2}}'::JSON::VARIANT, '{\"a\":{\"b\":2}}'::JSON::VARIANT) AS eq, "
              "variant_contains('[10,20,30]'::JSON::VARIANT, '20'::JSON::VARIANT) AS arr, "
              "variant_contains('[10,20,30]'::JSON::VARIANT, '21'::JSON::VARIANT) AS miss, "
              "variant_contains('{\"a\":1}'::JSON::VARIANT, 'true'::VARIANT) AS vs_str, "
              "variant_contains(NULL::VARIANT, '1'::JSON::VARIANT) IS NULL AS nl, "
              "variant_contains('1'::JSON::VARIANT, NULL::VARIANT) IS NULL AS nr",
     "note": "array membership and top-level equality; NULL propagation"},
    {"name": "w8_variant_normalize_objects",
     "query": "SELECT variant_normalize('{\"b\":1,\"a\":2}'::JSON::VARIANT)::JSON AS sorted, "
              "variant_normalize('{\"a\":{\"d\":2,\"c\":1},\"b\":[3,1]}'::JSON::VARIANT)::JSON AS nested, "
              "variant_normalize('{\"a\":1,\"a\":2}'::JSON::VARIANT)::JSON AS dup, "
              "variant_normalize('{\"z\":null,\"a\":1}'::JSON::VARIANT)::JSON AS nulls",
     "note": "normalize sorts keys, dedupes last-wins, keeps JSON nulls"},
    {"name": "w8_variant_normalize_numbers",
     "query": "SELECT variant_normalize('1'::JSON::VARIANT)::JSON AS i, "
              "variant_normalize('1.50'::JSON::VARIANT)::JSON AS d, "
              "variant_normalize('[1.50,2e1,3.0]'::JSON::VARIANT)::JSON AS arr, "
              "variant_normalize('\"abc\"'::JSON::VARIANT)::JSON AS s, "
              "variant_normalize('true'::JSON::VARIANT)::JSON AS b, "
              "variant_normalize('-0.0'::JSON::VARIANT)::JSON AS z",
     "note": "canonical number rendering (integral doubles keep .0)"},
    # ---- comparator / bytes / parquet -----------------------------------------
    {"name": "w8_variant_comparator_identity",
     "query": "SELECT variant_comparator('abc'::VARIANT) = variant_comparator('abc'::VARIANT) AS eq, "
              "variant_comparator('abc'::VARIANT) = variant_comparator('abd'::VARIANT) AS ne, "
              "variant_comparator('1'::JSON::VARIANT) = variant_comparator('1'::JSON::VARIANT) AS num, "
              "variant_comparator('null'::JSON::VARIANT) IS NULL AS jn, "
              "variant_comparator(NULL::VARIANT) IS NULL AS nl",
     "note": "comparator is a deterministic sort key (equality view)"},
    {"name": "w8_variant_comparator_order",
     "query": "SELECT variant_comparator('abc'::VARIANT) < variant_comparator('abd'::VARIANT) AS lt, "
              "variant_comparator('abd'::VARIANT) < variant_comparator('abc'::VARIANT) AS gt, "
              "variant_comparator('1'::JSON::VARIANT) < variant_comparator('2'::JSON::VARIANT) AS nums, "
              "variant_comparator('-1'::JSON::VARIANT) < variant_comparator('1'::JSON::VARIANT) AS signed",
     "note": "comparator orders like the variant logical order"},
    {"name": "w8_variant_bytes_to_variant_errors",
     "query": "SELECT variant_bytes_to_variant(variant_comparator('abc'::VARIANT))",
     "expect_error": "Only version 1 of the Variant encoding scheme is supported, found version: 4",
     "note": "comparator blobs are version-4 encodings; only v1 decodes"},
    {"name": "w8_variant_bytes_to_variant_null",
     "query": "SELECT variant_bytes_to_variant(NULL::BLOB) IS NULL AS nl",
     "note": "NULL blob -> NULL variant"},
    {"name": "w8_variant_to_parquet_typeof",
     "query": "SELECT typeof(variant_to_parquet_variant('1'::JSON::VARIANT)) AS t1, "
              "typeof(variant_to_parquet_variant('\"s\"'::JSON::VARIANT)) AS t2, "
              "typeof(variant_to_parquet_variant('[]'::JSON::VARIANT)) AS t3, "
              "variant_to_parquet_variant(NULL::VARIANT) IS NULL AS nl",
     "note": "parquet-variant struct return type; NULL propagation"},
    # ---- stats -----------------------------------------------------------------
    {"name": "w8_stats_scalars",
     "query": "SELECT stats(42)::JSON AS i, stats(-7)::JSON AS neg, stats(1.5)::JSON AS d, "
              "stats(true)::JSON AS b, stats(NULL)::JSON AS n, stats(18446744073709551615)::JSON AS u",
     "note": "stats objects for numeric/bool/null scalars"},
    {"name": "w8_stats_strings",
     "query": "SELECT stats('abc')::JSON AS a, stats('')::JSON AS e, stats('abc ')::JSON AS sp, "
              "stats('abc')::JSON = stats('abc')::JSON AS stable",
     "note": "string stats: byte lengths and has_unicode=false"},
    {"name": "w8_stats_lists",
     "query": "SELECT stats([1,2])::JSON AS nums, stats([])::JSON AS empty, "
              "stats([1,NULL])::JSON AS withnull, stats([[[1]]])::JSON AS deep",
     "note": "list child_stats incl empty/null/nested"},
    {"name": "w8_stats_structs",
     "query": "SELECT stats({'a':1})::JSON AS one, stats({'a':1,'b':{'c':2}})::JSON AS nested",
     "note": "struct child_stats recurse per field"},
    {"name": "w8_stats_date",
     "query": "SELECT stats(date '2020-01-01')::JSON AS d",
     "note": "temporal stats render ISO strings"},
    # ---- spatial WKT -------------------------------------------------------------
    {"name": "w8_st_as_wkt_basic",
     "query": "SELECT st_astext('POINT(1 2)'::GEOMETRY) AS p, st_astext('POINT(1.5 2.5)'::GEOMETRY) AS pf, "
              "st_aswkt('POINT(1 2)'::GEOMETRY) AS alias, st_astext('LINESTRING(1 2, 3 4)'::GEOMETRY) AS l, "
              "st_astext('POLYGON((0 0, 4 0, 4 4, 0 4, 0 0))'::GEOMETRY) AS pg, "
              "st_astext('POLYGON((0 0, 4 0, 4 4, 0 4, 0 0), (1 1, 1 2, 2 2, 1 1))'::GEOMETRY) AS hole",
     "note": "st_astext/st_aswkt on WKT literals"},
    {"name": "w8_st_as_wkt_multi_z",
     "query": "SELECT st_astext('MULTILINESTRING((1 2, 3 4), (5 6, 7 8))'::GEOMETRY) AS ml, "
              "st_astext('MULTIPOLYGON(((0 0, 1 0, 1 1, 0 0)), ((2 2, 3 2, 3 3, 2 2)))'::GEOMETRY) AS mp, "
              "st_astext('POINT Z (1 2 3)'::GEOMETRY) AS z, st_astext('POINT M (1 2 3)'::GEOMETRY) AS m, "
              "st_astext('POINT ZM (1 2 3 4)'::GEOMETRY) AS zm, st_astext('POINT EMPTY'::GEOMETRY) AS pe, "
              "st_astext('MULTILINESTRING EMPTY'::GEOMETRY) AS mle",
     "note": "multi/2.5D/empty WKT forms (multipoint via GeoJSON lane only)"},
    {"name": "w8_st_as_wkb_roundtrip",
     "query": "SELECT st_astext(st_geomfromwkb(st_aswkb('POINT(1 2)'::GEOMETRY))) AS p, "
              "st_astext(st_geomfromwkb(st_aswkb('LINESTRING(1 2, 3 4)'::GEOMETRY))) AS l, "
              "st_astext(st_geomfromwkb(st_aswkb('POLYGON((0 0, 1 0, 1 1, 0 0))'::GEOMETRY))) AS pg, "
              "st_aswkb('POINT(1 2)'::GEOMETRY) = st_asbinary('POINT(1 2)'::GEOMETRY) AS alias_eq",
     "note": "st_aswkb/st_asbinary byte roundtrip and alias equality"},
    # ---- GeoJSON -----------------------------------------------------------------
    {"name": "w8_st_asgeojson_basic",
     "query": "SELECT st_asgeojson('POINT(1 2)'::GEOMETRY) AS p, st_asgeojson('LINESTRING(1 2, 3 4)'::GEOMETRY) AS l, "
              "st_asgeojson('POLYGON((0 0, 4 0, 4 4, 0 4, 0 0))'::GEOMETRY) AS pg, "
              "st_asgeojson('POINT EMPTY'::GEOMETRY) AS pe, st_asgeojson('LINESTRING EMPTY'::GEOMETRY) AS le, "
              "st_asgeojson('POLYGON EMPTY'::GEOMETRY) AS pge",
     "note": "GeoJSON coords keep .0; empties give []"},
    {"name": "w8_st_asgeojson_multi_collection",
     "query": "SELECT st_asgeojson(st_geomfromgeojson('{\"type\":\"MultiPoint\",\"coordinates\":[[1,2],[3,4]]}')) AS mp, "
              "st_asgeojson(st_geomfromgeojson('{\"type\":\"MultiLineString\",\"coordinates\":[[[1,2],[3,4]]]}')) AS ml, "
              "st_asgeojson(st_geomfromgeojson('{\"type\":\"MultiPolygon\",\"coordinates\":[[[[0,0],[1,0],[1,1],[0,0]]]]}')) AS mpoly, "
              "st_asgeojson(st_geomfromgeojson('{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"Point\",\"coordinates\":[1,2]}]}')) AS gc, "
              "st_asgeojson('MULTIPOINT EMPTY'::GEOMETRY) IS NOT NULL AS mpe_not_null",
     "note": "multi* and GeometryCollection GeoJSON (built via GeoJSON lane)"},
    {"name": "w8_st_geomfromgeojson_roundtrip",
     "query": "SELECT st_astext(st_geomfromgeojson('{\"type\":\"Point\",\"coordinates\":[1,2]}')) AS p, "
              "st_asgeojson(st_geomfromgeojson('{\"type\":\"LineString\",\"coordinates\":[[1,2],[3,4]]}')) AS l, "
              "st_astext(st_geomfromgeojson('{\"type\":\"Point\",\"coordinates\":[1,2,3]}')) AS z, "
              "st_asgeojson(st_geomfromgeojson('{\"type\":\"Point\",\"coordinates\":[1,2,3]}')) AS zj, "
              "st_astext(st_geomfromgeojson('{\"type\":\"Point\",\"coordinates\":[]}')) AS e, "
              "st_astext(st_geomfromgeojson('{\"type\":\"LineString\",\"coordinates\":[[1,2]]}')) AS one",
     "note": "GeoJSON -> WKB -> text roundtrips; 3-elem positions become Z"},
    {"name": "w8_st_geomfromgeojson_errors",
     "query": "SELECT st_geomfromgeojson('{bad')",
     "expect_error": "Malformed JSON",
     "note": "malformed GeoJSON JSON"},
    {"name": "w8_st_geomfromgeojson_unknown_type",
     "query": "SELECT st_geomfromgeojson('{\"type\":\"Bogus\",\"coordinates\":[]}')",
     "expect_error": "unknown geometry type",
     "note": "unknown GeoJSON geometry type"},
    {"name": "w8_st_geomfromgeojson_bad_position",
     "query": "SELECT st_geomfromgeojson('{\"type\":\"Point\",\"coordinates\":[\"a\",2]}')",
     "expect_error": "position must contain only numbers",
     "note": "non-numeric position member"},
    {"name": "w8_st_geomfromgeojson_short_position",
     "query": "SELECT st_geomfromgeojson('{\"type\":\"Point\",\"coordinates\":[1]}')",
     "expect_error": "position must be an array of at least 2 numbers",
     "note": "position arity check"},
    {"name": "w8_st_geomfromgeojson_not_object",
     "query": "SELECT st_geomfromgeojson('[1,2]')",
     "expect_error": "geometry must be an object",
     "note": "non-object GeoJSON root"},
    # ---- CRS -----------------------------------------------------------------------
    {"name": "w8_st_crs_setcrs",
     "query": "SELECT st_crs('POINT(1 2)'::GEOMETRY) AS dflt, "
              "st_crs(st_setcrs('POINT(1 2)'::GEOMETRY, 'EPSG:4326')) AS set, "
              "st_crs(st_setcrs('POINT(1 2)'::GEOMETRY, '')) AS empty, "
              "st_astext(st_setcrs('POINT(1 2)'::GEOMETRY, 'EPSG:4326')) AS wkt, "
              "st_crs(st_geomfromwkb(st_aswkb(st_setcrs('POINT(1 2)'::GEOMETRY, 'EPSG:4326')))) AS stripped, "
              "st_setcrs(NULL, 'x') IS NULL AS nl",
     "note": "CRS default NULL, set/get, empty CRS, wkb roundtrip strips"},
    # ---- extent / vertex ------------------------------------------------------------
    {"name": "w8_st_intersects_extent",
     "query": "SELECT st_intersects_extent('POINT(1 2)'::GEOMETRY, 'POINT(1 2)'::GEOMETRY) AS same, "
              "st_intersects_extent('POINT(1 2)'::GEOMETRY, 'POINT(5 5)'::GEOMETRY) AS far, "
              "st_intersects_extent('POINT(1 2)'::GEOMETRY, 'LINESTRING(0 0, 3 3)'::GEOMETRY) AS bbox_hit, "
              "st_intersects_extent('POINT(1 2)'::GEOMETRY, 'POLYGON((2 2, 3 2, 3 3, 2 2))'::GEOMETRY) AS bbox_miss, "
              "st_intersects_extent('LINESTRING EMPTY'::GEOMETRY, 'POINT(1 1)'::GEOMETRY) AS empty, "
              "st_intersects_extent('POINT Z (1 2 3)'::GEOMETRY, 'POINT(1 2)'::GEOMETRY) AS zed",
     "note": "bounding-box intersection incl empty geoms"},
    {"name": "w8_vertex_extract",
     "query": "SELECT vertex_extract('POINT(1 2)'::GEOMETRY, 'x') AS x, vertex_extract('POINT(1 2)'::GEOMETRY, 'y') AS y, "
              "vertex_extract('POINT(1 2)'::GEOMETRY, 'z') AS z, vertex_extract('POINT(1 2)'::GEOMETRY, 'm') AS m, "
              "vertex_extract('POINT(1 2)'::GEOMETRY, 'X') AS upper, "
              "vertex_extract('POINT Z (1 2 3)'::GEOMETRY, 'z') AS zz, "
              "vertex_extract('POINT M (1 2 3)'::GEOMETRY, 'm') AS mm, "
              "vertex_extract('LINESTRING(1 2, 3 4)'::GEOMETRY, 'x') AS nonpoint, "
              "vertex_extract('POINT EMPTY'::GEOMETRY, 'x') AS empty",
     "note": "vertex access is point-only, case-insensitive, m from M dim"},
    {"name": "w8_vertex_extract_bad_key",
     "query": "SELECT vertex_extract('POINT(1 2)'::GEOMETRY, 'q')",
     "expect_error": "invalid vertex argument",
     "note": "unknown vertex key errors"},
    {"name": "w8_st_null_args",
     "query": "SELECT st_astext(NULL::GEOMETRY) IS NULL AS t1, st_aswkb(NULL::GEOMETRY) IS NULL AS t2, "
              "st_asgeojson(NULL::GEOMETRY) IS NULL AS t3, st_crs(NULL::GEOMETRY) IS NULL AS t4, "
              "st_geomfromwkb(NULL::BLOB) IS NULL AS t5, st_geomfromgeojson(NULL) IS NULL AS t6, "
              "st_intersects_extent(NULL::GEOMETRY, 'POINT(1 2)'::GEOMETRY) IS NULL AS t7, "
              "vertex_extract(NULL::GEOMETRY, 'x') IS NULL AS t8",
     "note": "NULL propagation across the spatial family"},
    {"name": "w8_variant_binder_errors",
     "query": "SELECT variant_keys(1)",
     "expect_error": "No function matches the given name and argument types 'variant_keys(",
     "note": "non-VARIANT argument rejected by the binder"},
    {"name": "w8_variant_binder_errors_path",
     "query": "SELECT variant_exists('{\"a\":1}'::JSON::VARIANT, 1)",
     "expect_error": "No function matches the given name and argument types 'variant_exists(",
     "note": "integer path rejected by the binder"},
    # ---- review fixes ------------------------------------------------------------
    {"name": "w8_variant_to_parquet_text",
     "query": "SELECT variant_to_parquet_variant('1'::JSON::VARIANT)::VARCHAR AS one, "
              "variant_to_parquet_variant(NULL::VARIANT)::VARCHAR AS nl, "
              "variant_to_parquet_variant('null'::JSON::VARIANT)::VARCHAR AS jn, "
              "variant_to_parquet_variant('\"abc\"'::JSON::VARIANT)::VARCHAR AS s, "
              "variant_to_parquet_variant('{\"a\":1}'::JSON::VARIANT)::VARCHAR AS o",
     "note": "PARQUET_VARIANT text projection; NULL/JSON-null encode 01 00 00 + 00"},
    {"name": "w8_variant_bytes_to_variant_decode",
     "query": "SELECT variant_bytes_to_variant(from_hex('0100000d616263'))::JSON AS s, "
              "variant_bytes_to_variant(from_hex('01000000'))::JSON AS n, "
              "variant_typeof(variant_bytes_to_variant(from_hex('01000000'))) AS nt, "
              "variant_bytes_to_variant(from_hex('010000180100000000000000'))::JSON AS i, "
              "variant_bytes_to_variant(from_hex('010200010261620202000100090b1801000000000000000573'))::JSON AS o, "
              "variant_bytes_to_variant(from_hex('010000030200090d1801000000000000000d616263'))::JSON AS arr",
     "note": "valid v1 variant blobs decode to scalar/object/array/JSON-null"},
    {"name": "w8_variant_bytes_to_variant_empty_error",
     "query": "SELECT variant_bytes_to_variant(from_hex(''))",
     "expect_error": "Corrupted VARIANT 'metadata' buffer, empty or nullptr",
     "note": "empty metadata buffer error text matches oracle"},
    {"name": "w8_variant_bytes_to_variant_truncated_error",
     "query": "SELECT variant_bytes_to_variant(from_hex('0100000d'))",
     "expect_error": "read of length_in_bytes (3) would exceed buffer capacity",
     "note": "short string payload truncated -> read-length error"},
    {"name": "w8_variant_empty_path_roots",
     "query": "SELECT variant_type('\"abc\"'::JSON::VARIANT,'') AS st, "
              "variant_extract_string('\"abc\"'::JSON::VARIANT,'') AS ss, "
              "variant_exists('\"abc\"'::JSON::VARIANT,'') AS se, "
              "to_json(variant_keys('\"abc\"'::JSON::VARIANT,'')) AS sk, "
              "variant_array_length('\"abc\"'::JSON::VARIANT,'') AS sl, "
              "variant_type('[1,2]'::JSON::VARIANT,'') AS at, "
              "variant_array_length('[1,2]'::JSON::VARIANT,'') AS al, "
              "variant_type('{\"a\":1}'::JSON::VARIANT,'') AS ot, "
              "to_json(variant_keys('{\"a\":1}'::JSON::VARIANT,'')) AS ok",
     "note": "empty VARCHAR path '' addresses the root for scalar/array/object roots"},
    {"name": "w8_variant_empty_path_list",
     "query": "SELECT to_json(variant_keys('{\"a\":1}'::JSON::VARIANT, [])) AS k, "
              "to_json(variant_type('{\"a\":1}'::JSON::VARIANT, [])) AS t, "
              "to_json(variant_array_length('[1,2]'::JSON::VARIANT, [])) AS l, "
              "to_json(variant_exists('{\"a\":1}'::JSON::VARIANT, [])) AS e, "
              "to_json(variant_extract_string('{\"a\":1}'::JSON::VARIANT, [])) AS x",
     "note": "empty VARCHAR[] literal [] accepted as an empty path list"},
    {"name": "w8_stats_string_escaping",
     "query": "SELECT stats('é')::JSON AS e, stats(chr(1))::JSON AS c, stats(chr(10))::JSON AS n, "
              "stats(chr(127))::JSON AS d, stats('a\\b')::JSON AS bs, stats('a\"b')::JSON AS q",
     "note": "stats string min/max escape non-printable and multibyte bytes as JSON \\xNN"},
    {"name": "w8_st_setcrs_return_type",
     "query": "SELECT typeof(st_setcrs('POINT(1 2)'::GEOMETRY,'EPSG:4326')) AS t, "
              "typeof(st_setcrs('POINT(1 2)'::GEOMETRY,'')) AS e, "
              "typeof(st_setcrs(NULL::GEOMETRY,'EPSG:4326')) AS n, "
              "typeof(st_setcrs('POINT(1 2)'::GEOMETRY,NULL)) AS nc, "
              "st_crs(st_setcrs('POINT(1 2)'::GEOMETRY,'EPSG:4326')) AS c",
     "note": "constant non-empty CRS yields GEOMETRY('crs'); empty/NULL/geometry-NULL stay GEOMETRY"},
    {"name": "w8_vertex_extract_key_validation",
     "query": "SELECT vertex_extract('LINESTRING(1 2,3 4)'::GEOMETRY,'x') AS lx, "
              "vertex_extract('POINT EMPTY'::GEOMETRY,'x') AS ex, "
              "vertex_extract(NULL::GEOMETRY,'x') AS nx",
     "note": "valid key on non-point/empty/NULL geometry still returns NULL"},
    {"name": "w8_vertex_extract_invalid_key_nonpoint_error",
     "query": "SELECT vertex_extract('LINESTRING(1 2,3 4)'::GEOMETRY,'a')",
     "expect_error": "vertex_extract: invalid vertex argument 'a'",
     "note": "key validated before non-point geometry check"},
    {"name": "w8_vertex_extract_null_key_error",
     "query": "SELECT vertex_extract('POINT(1 2)'::GEOMETRY,NULL)",
     "expect_error": "The \"coordinate\" argument in function \"vertex_extract\" must not be NULL",
     "note": "NULL coordinate argument rejected with binder error"},
    {"name": "w8_st_geomfromgeojson_nested_gc",
     "query": "SELECT st_astext(st_geomfromgeojson('{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"GeometryCollection\",\"geometries\":[]}]}')) AS empty_gc, "
              "st_astext(st_geomfromgeojson('{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"Point\",\"coordinates\":[1,2]}]}]}')) AS nested_gc, "
              "st_asgeojson(st_geomfromgeojson('{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"GeometryCollection\",\"geometries\":[]}]}')) AS gj",
     "note": "nested GeometryCollection parsed and roundtripped"},
    {"name": "w8_variant_group_array_basic",
     "query": "SELECT variant_group_array(x)::VARCHAR AS v, variant_group_array(x)::JSON AS j, "
              "typeof(variant_group_array(x)) AS t FROM (VALUES (1),(2),(NULL)) t(x)",
     "note": "variant_group_array builds a VARIANT list preserving NULLs"},
    {"name": "w8_variant_group_array_strings_json",
     "query": "SELECT variant_group_array(x)::JSON AS j FROM (VALUES ('a'),(NULL)) t(x)",
     "note": "strings and NULL serialize through VARIANT JSON"},
    {"name": "w8_variant_group_array_empty",
     "query": "SELECT variant_group_array(x) IS NULL AS n, typeof(variant_group_array(x)) AS t "
              "FROM (SELECT 1 AS x WHERE false) t(x)",
     "note": "empty input yields NULL VARIANT"},
    {"name": "w8_variant_group_array_grouped",
     "query": "SELECT x % 2 AS k, variant_group_array(x)::JSON AS v FROM (VALUES (1),(2),(3)) t(x) "
              "GROUP BY x % 2 ORDER BY k",
     "note": "variant_group_array aggregates per group"},
    {"name": "w8_err_variant_group_array_distinct",
     "query": "SELECT variant_group_array(DISTINCT x) FROM (VALUES (1),(2)) t(x)",
     "expect_error": "Function \"variant_group_array\" is a Macro Function. \"DISTINCT\", \"FILTER\", and \"ORDER BY\" are only applicable to window and aggregate functions.",
     "note": "variant_group_array rejects DISTINCT"},
    {"name": "w8_variant_group_array_decimal_scale",
     "query": "SELECT variant_group_array(x)::JSON AS j, variant_group_array(x)::VARCHAR AS v, "
              "typeof(variant_group_array(x)) AS t FROM (VALUES (1.5),(2.25)) t(x)",
     "note": "variant_group_array preserves DECIMAL scale through VARIANT serialization"},
    {"name": "w8_variant_group_array_decimal_scale_cast",
     "query": "SELECT variant_group_array(x)::JSON AS j FROM "
              "(VALUES (1.50::DECIMAL(4,2)),(2.25::DECIMAL(4,2))) t(x)",
     "note": "variant_group_array preserves explicit DECIMAL(4,2) scale"},
    {"name": "w8_variant_cast_structured_scale",
     "query": "SELECT [1.50::DECIMAL(3,2),2.25]::VARIANT::JSON AS j, "
              "['a',NULL]::VARIANT::JSON AS s, "
              "{'a':1,'b':1.50::DECIMAL(3,2)}::VARIANT::JSON AS o, "
              "MAP {1:'a'}::VARIANT::JSON AS m",
     "note": "structured values cast to VARIANT serialize as JSON preserving DECIMAL scale"},
]
