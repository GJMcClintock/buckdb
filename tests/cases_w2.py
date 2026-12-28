"""Wave W2 residual golden cases (bundle/cast/encoding/index_key/LIMIT side effects).

Oracle: DuckDB 2.0.1. These pin the lane-Q residual fixes: blob display/cast
escaping, STRING->BLOB validation, parse_formatted_bytes wording/exponents,
from_base64 padding diagnostics, index_key NULL/empty path validation order, and
sequence calls inside LIMIT/OFFSET expressions.
"""

CASES = [
    # ---- blob cast / display ------------------------------------------------
    {"name": "w2_blob_varchar_cast_escaping",
     "query": "SELECT 'ab'::BLOB::VARCHAR AS a, unhex('DEADBEEF')::VARCHAR AS b, "
              "unhex('61FF62')::VARCHAR AS c, unhex('61C3A962')::VARCHAR AS d, "
              "unhex('5C22')::VARCHAR AS e, length(unhex('DEADBEEF')::VARCHAR) AS n",
     "note": "printable ASCII stays literal; quote/backslash/control/non-ASCII are uppercase \\xHH"},
    {"name": "w2_blob_string_cast_hex_escape",
     "query": "SELECT hex('a\\x41b'::BLOB) AS h, 'a\\x41b'::BLOB::VARCHAR AS s, "
              "hex('\\xFF\\xFE'::BLOB) AS n, hex('\\x00'::BLOB) AS z",
     "note": "\\xHH escapes decode in STRING->BLOB casts"},
    {"name": "w2_blob_string_cast_non_ascii_error",
     "query": "SELECT 'é'::BLOB",
     "expect_error": "Invalid byte encountered in STRING -> BLOB conversion",
     "note": "non-ASCII string bytes need \\xHH escapes in STRING->BLOB casts"},
    {"name": "w2_blob_string_cast_bad_escape_error",
     "query": "SELECT 'a\\xGG'::BLOB",
     "expect_error": "Invalid hex escape code encountered in string -> blob conversion",
     "note": "malformed hex escape wording"},
    {"name": "w2_decode_base64_non_ascii_cast_error",
     "query": "SELECT decode('é')",
     "expect_error": "Invalid byte encountered in STRING -> BLOB conversion",
     "note": "BLOB-typed parameters reject non-ASCII STRING implicit casts"},

    # ---- parse_formatted_bytes ----------------------------------------------
    {"name": "w2_parse_formatted_bytes_exponent",
     "query": "SELECT parse_formatted_bytes('1e3GB') AS a, parse_formatted_bytes('1E3MB') AS b, "
              "parse_formatted_bytes('1e-3KB') AS c",
     "note": "exponent support (upper/lower, negative exponent)"},
    {"name": "w2_parse_formatted_bytes_exponent_values",
     "query": "SELECT parse_formatted_bytes('1e3GB') AS a, parse_formatted_bytes('1E3MB') AS b, "
              "parse_formatted_bytes('1.5.5GB' || '') AS c",
     "expect_error": "Invalid memory limit",
     "note": "exponent parsed before failing malformed mantissa"},
    {"name": "w2_parse_formatted_bytes_trailing_token",
     "query": "SELECT parse_formatted_bytes('1GB extra') AS a, parse_formatted_bytes('1 GB x') AS b, "
              "parse_formatted_bytes('1GB 2') AS c",
     "note": "trailing tokens after the unit token are ignored"},
    {"name": "w2_parse_formatted_bytes_bad_mantissa_error",
     "query": "SELECT parse_formatted_bytes('1.5.5GB')",
     "expect_error": "Invalid memory limit: '1.5.5'",
     "note": "malformed mantissa keeps the numeric prefix in the message"},
    {"name": "w2_parse_formatted_bytes_bad_unit_error",
     "query": "SELECT parse_formatted_bytes('1e3')",
     "expect_error": "Unknown unit for memory: ''",
     "note": "missing unit is an empty unit token"},
    {"name": "w2_parse_formatted_bytes_negative_zero",
     "query": "SELECT parse_formatted_bytes('-0GB') AS z, parse_formatted_bytes('1.999999999999999GB') AS f, "
              "parse_formatted_bytes('9007199254740993B') AS big",
     "note": "negative zero allowed, fractional floor, integer precision above 2^53"},

    # ---- from_base64 --------------------------------------------------------
    {"name": "w2_from_base64_padding_valid",
     "query": "SELECT from_base64('YQ==')::VARCHAR AS a, from_base64('YWJ=')::VARCHAR AS b, "
              "from_base64('YR==')::VARCHAR AS c",
     "note": "non-canonical padding bits accepted"},
    {"name": "w2_from_base64_padding_after_error",
     "query": "SELECT from_base64('YQ=A')",
     "expect_error": "data after the padding at position 3",
     "note": "padding may only be followed by padding"},
    {"name": "w2_from_base64_early_padding_error",
     "query": "SELECT from_base64('Y=AA')",
     "expect_error": "invalid byte value '61' at position 1",
     "note": "padding outside the final two positions reports ASCII = as 61"},

    # ---- index_key ----------------------------------------------------------
    {"name": "w2_index_key_null_name_returns_null",
     "query": "SELECT index_key({'table':'t'}, NULL) AS a, index_key({'table':NULL}, NULL) AS b",
     "note": "NULL index name short-circuits path validation"},
    {"name": "w2_index_key_empty_table_error",
     "query": "SELECT index_key({'table':'','schema':'other'}, 'x')",
     "expect_error": "index_key: path field \"table\" cannot be empty",
     "note": "empty path field validated before schema/catalog lookups"},
    {"name": "w2_index_key_empty_schema_error",
     "query": "SELECT index_key({'table':'t','schema':'','catalog':'c'}, 'x')",
     "expect_error": "index_key: path field \"schema\" cannot be empty",
     "note": "empty schema checked in canonical field order"},
    {"name": "w2_index_key_missing_table_error",
     "query": "SELECT index_key({'schema':'main'}, 'x')",
     "expect_error": "path must contain a 'table' field",
     "note": "missing table field"},

    # ---- LIMIT/OFFSET side effects -----------------------------------------
    {"name": "w2_limit_nextval_after_child",
     "setup": ["CREATE SEQUENCE s"],
     "query": "SELECT i, nextval('s') AS v FROM range(3) t(i) ORDER BY i DESC LIMIT nextval('s')",
     "order_sensitive": True,
     "note": "LIMIT nextval evaluates after the child projection; oracle returns 3 rows with v 3,2,1"},
    {"name": "w2_offset_nextval_after_child",
     "setup": ["CREATE SEQUENCE s"],
     "query": "SELECT i FROM range(5) t(i) ORDER BY i DESC LIMIT 2 OFFSET nextval('s')",
     "order_sensitive": True,
     "note": "OFFSET nextval evaluates after the child"},
]
