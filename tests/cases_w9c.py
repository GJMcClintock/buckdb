"""Wave W9c collation sort-key golden cases (DuckDB 2.0.1 oracle).

The 282 collate_*/icu_collate_* names are registered mechanically; noaccent
ASCII sort keys and the empty-string keys of every locale are exact.
Non-ASCII / non-empty locale keys need ICU/UCA data and fail NotImplemented
(unit-tested, not parity-compared because the oracle has the data).
"""

CASES = [
    {"name": "w9c_noaccent_ascii_keys",
     "query": "SELECT hex(collate_noaccent('')) AS a, hex(collate_noaccent('a')) AS b, "
              "hex(collate_noaccent('A')) AS c, hex(collate_noaccent('ab')) AS d, "
              "hex(collate_noaccent('10')) AS e, hex(collate_noaccent('Hello')) AS f, "
              "hex(collate_noaccent('HelloWorld')) AS g, hex(collate_noaccent('ABc')) AS h, "
              "hex(collate_noaccent('HELLO')) AS i, hex(collate_noaccent('A1 b2')) AS j, "
              "hex(collate_noaccent('a-zA-Z0-9')) AS k, hex(collate_noaccent('!~-_')) AS l",
     "note": "noaccent ASCII primary + case-level sort keys match oracle bytes"},

    {"name": "w9c_noaccent_icu_hex_keys",
     "query": "SELECT icu_collate_noaccent('') AS a, icu_collate_noaccent('a') AS b, "
              "icu_collate_noaccent('A') AS c, icu_collate_noaccent('Hello') AS d, "
              "icu_collate_noaccent('HelloWorld') AS e, icu_collate_noaccent('A1 b2') AS f, "
              "icu_collate_noaccent('ABc') AS g, icu_collate_noaccent('!~-_') AS h",
     "note": "icu_collate_* wraps the same sort key as uppercase hex text"},

    {"name": "w9c_noaccent_types_nulls",
     "query": "SELECT typeof(collate_noaccent(NULL)) AS a, typeof(icu_collate_noaccent(NULL)) AS b, "
              "collate_noaccent(NULL) IS NULL AS c, icu_collate_noaccent(NULL) IS NULL AS d, "
              "typeof(collate_noaccent('')) AS e, typeof(icu_collate_noaccent('')) AS f, "
              "octet_length(collate_noaccent('a')) AS g, octet_length(collate_noaccent('Hello')) AS h, "
              "octet_length(collate_noaccent('')) AS i",
     "note": "BLOB vs VARCHAR result types, NULL propagation and key sizes"},

    {"name": "w9c_locale_empty_keys",
     "query": "SELECT hex(collate_en('')) AS a, icu_collate_en('') AS b, "
              "hex(collate_cu('')) AS c, icu_collate_cu('') AS d, "
              "hex(collate_zh_hk('')) AS e, icu_collate_zh_hk('') AS f, "
              "hex(collate_de_at('')) AS g, icu_collate_de_at('') AS h, "
              "hex(collate_noaccent('')) AS i, icu_collate_noaccent('') AS j, "
              "typeof(collate_en('')) AS k, typeof(icu_collate_en('')) AS l",
     "note": "empty-string keys: cu has 3 separators, all other locales 0101"},

    {"name": "w9c_noaccent_blob_compare",
     "query": "SELECT collate_noaccent('a') = collate_noaccent('a') AS a, "
              "collate_noaccent('a') < collate_noaccent('b') AS b, "
              "collate_noaccent('A') = collate_noaccent('a') AS c, "
              "collate_noaccent('A') < collate_noaccent('a') AS d, "
              "collate_noaccent('') = from_hex('01') AS e, "
              "collate_noaccent('a') = from_hex('2B01') AS f",
     "note": "blob sort-key equality and ordering"},

    {"name": "w9c_removed_yue_err",
     "query": "SELECT collate_yue('a')",
     "expect_error": "does not exist",
     "note": "collate_yue was removed in 2.0 (only yue is absent from the 282)"},

    {"name": "w9c_removed_icu_yue_err",
     "query": "SELECT icu_collate_yue('a')",
     "expect_error": "does not exist",
     "note": "icu_collate_yue was removed in 2.0"},

    {"name": "w9c_collate_err_int",
     "query": "SELECT collate_en(1)",
     "expect_error": "No function matches the given name and argument types 'collate_en(",
     "note": "integer argument is a binder error like the oracle"},

    {"name": "w9c_collate_err_arity",
     "query": "SELECT collate_noaccent('a', 'b')",
     "expect_error": "No function matches the given name and argument types 'collate_noaccent(",
     "note": "collation key functions take exactly one VARCHAR argument"},

    {"name": "w9c_icu_collate_err_int",
     "query": "SELECT icu_collate_af(42)",
     "expect_error": "No function matches the given name and argument types 'icu_collate_af(",
     "note": "integer argument rejected for the hex wrapper too"},
]
