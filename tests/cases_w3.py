"""Wave W3 golden cases for tests/parity_v02.py.

Auto-loaded after cases_v02.CASES_V02 when present (cases_w3.py ... cases_w9.py),
so a wave lane adds cases here without editing cases_v02.py or parity_v02.py.
Expose CASES using the cases_v02 dict shape:

    {"name": str,                 # unique; lowercase with a w3_ prefix
     "query": sql,
     "setup": [sql, ...],         # optional, run before query
     "order_sensitive": bool,     # optional, default False (multiset compare)
     "expect_error": str,         # optional, both engines must fail; bloodduck stderr contains it
     "skip_duckdb": bool,         # optional, skip in --check-duckdb and parity runs
     "note": str}                 # optional, why the case exists

`{TMP}` in setup/query is replaced with a fresh per-run temp dir under /tmp.
"""

CASES = [
    # {"name": "w3_example_fn",
    #  "query": "SELECT w3_example_fn(1)",
    #  "note": "example only; replace with real W3 cases"},
]
