"""P3-H profiling settings/pragma error wording cases vs DuckDB 2.0.1.

Positive emission (file/stdout documents) lives in tests/profile_parity.py;
these cases fit the shared value/expect_error harness.
"""

CASES = [
    {"name": "p3h_pragma_enable_profiling_no_equals_parser_error",
     "setup": [],
     "query": "PRAGMA enable_profiling json",
     "expect_error": "syntax error",
     "note": "2.0.1 requires '=' for PRAGMA enable_profiling='json'"},

    {"name": "p3h_pragma_enable_profiling_bogus_format",
     "setup": [],
     "query": "PRAGMA enable_profiling='bogus'",
     "expect_error": "\"bogus\" is not a valid FORMAT argument, valid options are: default, text, query_tree, query_tree_optimizer, no_output, json, html, graphviz, yaml, mermaid, compact",
     "note": "invalid FORMAT argument error text"},

    {"name": "p3h_set_enable_profiling_invalid_format",
     "setup": [],
     "query": "SET enable_profiling='detailed'",
     "expect_error": "\"detailed\" is not a valid FORMAT argument",
     "note": "detailed is a profiling_mode value, not an enable_profiling format"},

    {"name": "p3h_set_enable_profiling_bool_rejected",
     "setup": [],
     "query": "SET enable_profiling=true",
     "expect_error": "\"true\" is not a valid FORMAT argument",
     "note": "2.0.1 does not accept boolean enable_profiling"},

    {"name": "p3h_set_profiling_mode_invalid",
     "setup": [],
     "query": "SET profiling_mode='default'",
     "expect_error": "Unrecognized profiling mode \"default\", supported formats: [standard, detailed, all]",
     "note": "legacy profiling_mode accepts standard|detailed|all only"},

    {"name": "p3h_pragma_profiling_mode_bare_catalog_error",
     "setup": [],
     "query": "PRAGMA profiling_mode",
     "expect_error": "Pragma Function with name profiling_mode does not exist!",
     "note": "profiling_mode has no bare pragma/table function"},

    {"name": "p3h_set_custom_profiling_settings_unrecognized",
     "setup": [],
     "query": "SET custom_profiling_settings='{}'",
     "expect_error": "unrecognized configuration parameter \"custom_profiling_settings\"",
     "note": "custom_profiling_settings does not exist in 2.0.1"},

    {"name": "p3h_pragma_custom_profiling_settings_unrecognized",
     "setup": [],
     "query": "PRAGMA custom_profiling_settings='{}'",
     "expect_error": "unrecognized configuration parameter \"custom_profiling_settings\"",
     "note": "assignment PRAGMA goes through the settings store"},

    {"name": "p3h_set_disable_timings_unrecognized",
     "setup": [],
     "query": "SET disable_timings=true",
     "expect_error": "unrecognized configuration parameter \"disable_timings\"",
     "note": "disable_timings is not a DuckDB 2.0.1 setting"},

    {"name": "p3h_set_profile_mode_unrecognized",
     "setup": [],
     "query": "SET profile_mode='detailed'",
     "expect_error": "unrecognized configuration parameter \"profile_mode\"",
     "note": "legacy name is profiling_mode, not profile_mode"},

    {"name": "p3h_set_profiling_coverage_bad_enum",
     "setup": [],
     "query": "SET profiling_coverage='BOGUS'",
     "expect_error": "Enum value: unrecognized value \"BOGUS\" for enum \"ProfilingCoverage\"",
     "note": "profiling_coverage enum error"},

    {"name": "p3h_pragma_profiling_output_bare_error",
     "setup": [],
     "query": "PRAGMA profiling_output",
     "expect_error": "Pragma Function with name profiling_output does not exist!",
     "note": "profiling_output has no bare pragma"},

    {"name": "p3h_set_profiling_output_extension_mismatch",
     "setup": [],
     "query": "SET profiling_output='/tmp/p3h_case.json'",
     "expect_error": "Profiler file type (/tmp/p3h_case.json) must either have the same file extension as the profiling output type (query_tree), or be a '.txt' file",
     "note": "default query_tree format rejects .json before enable_profiling='json'"},

    {"name": "p3h_set_profiling_renderer_settings_bad_map",
     "setup": [],
     "query": "SET profiling_renderer_settings='bogus'",
     "expect_error": "can't be cast to the destination type MAP(VARCHAR, VARCHAR)",
     "note": "MAP(VARCHAR,VARCHAR) cast error"},

    {"name": "p3h_set_profiling_renderer_settings_quoted_colon_rejected",
     "setup": [],
     "query": "SET profiling_renderer_settings='{''max_extra_lines'': ''0''}'",
     "expect_error": "can't be cast to the destination type MAP(VARCHAR, VARCHAR)",
     "note": "VARCHAR map text uses {k=v}, colon/JSON form is a cast error"},

    {"name": "p3h_set_profiling_renderer_settings_map_literal_accepted",
     "setup": [],
     "query": "SET profiling_renderer_settings={'max_extra_lines': '0'}; SELECT 1 AS one",
     "note": "MAP literal form binds to canonical {max_extra_lines=0}"},

    {"name": "p3h_set_profiling_renderer_settings_equals_text_accepted",
     "setup": [],
     "query": "SET profiling_renderer_settings='{max_extra_lines=0}'; SELECT 1 AS one",
     "note": "canonical {k=v} text accepted"},

    {"name": "p3h_set_profiling_renderer_settings_empty_map_accepted",
     "setup": [],
     "query": "SET profiling_renderer_settings='{}'; SELECT 1 AS one",
     "note": "empty MAP literal accepted"},

    {"name": "p3h_set_profiling_output_graphviz_dot_rejected",
     "setup": ["SET enable_profiling='graphviz'"],
     "query": "SET profiling_output='/tmp/p3h_case.dot'",
     "expect_error": "Invalid output file type: dot",
     "note": "graphviz expects .graphviz, not .dot/.gv/.mmd"},

    {"name": "p3h_set_profiling_output_mermaid_mmd_rejected",
     "setup": ["SET enable_profiling='mermaid'"],
     "query": "SET profiling_output='/tmp/p3h_case.mmd'",
     "expect_error": "Invalid output file type: mmd",
     "note": "mermaid expects .mermaid, not .mmd"},

    {"name": "p3h_positive_mode_disable_query",
     "setup": [],
     "query": "SET profiling_mode='detailed'; PRAGMA disable_profiling; SELECT 1 AS one",
     "note": "legacy mode accepted; disable_profiling restores no-output"},

    {"name": "p3h_positive_no_output_query",
     "setup": [],
     "query": "SET enable_profiling='json'; SET enable_profiling='no_output'; SELECT 1 AS one",
     "note": "no_output is a valid format and emits nothing"},
]
