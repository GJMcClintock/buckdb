# Review findings — composite types + COPY/table functions (73edc34..f5c7705)

Reviewer verdict: **REJECT** (10 blocking). Gates at review: check ok; 378/378 package tests + bux VM 11; parity 128/128; parity_v02 139/140; robustness 130/130.

| # | Area | Finding | Status |
| --- | --- | --- | --- |
| D1 | planner/bind_expr, exec | Decimal result width not checked/capped: DECIMAL(18,0)+1 returns 1000000000000000000 (DuckDB Out of Range); DECIMAL(10,10)*DECIMAL(10,10) ty DOUBLE not DECIMAL(20,20); DECIMAL(10,9)*DECIMAL(10,9) ty (18,18) vs (20,18); DECIMAL(18,1)%DECIMAL(10,2) ty (18,2) vs (19,2); DECIMAL(19,0) rejected (DuckDB up to 38). | fixing (Lane B) |
| D2 | types/types, planner, exec | Struct cast/compare positional not name-based: CAST({'a':1,'b':2} AS STRUCT(b,a)) swaps values; {'a':1}={'b':1} errors vs false; CAST({'a':1} AS STRUCT(b INT)) succeeds vs Binder error; {'A':1}.a case-insensitive lookup; typeof STRUCT(A INT) lowercased. | fixing (types: Lane A; planner: Lane B) |
| D3 | planner/exec enum | 'ok'::mood = 'zzz' errors vs false; CASE WHEN true THEN 'sad' ELSE 'ok'::mood → ENUM vs VARCHAR; CAST('ok'::mood AS INTEGER) → 1 vs Conversion Error. | fixing (Lane B) |
| D4 | exec CreateType | CREATE TYPE x AS ENUM ('a','a') accepted; DuckDB Invalid Input duplicate value. | fixing (Lane B) |
| D5 | planner/exec | INTERVAL - TIMESTAMP / INTERVAL - DATE bind and produce bogus timestamps; DuckDB Binder error. 1 + INTERVAL 1 DAY error class. | fixing (Lane B) |
| D6 | storage/csv_writer | COPY CSV writes '' as empty field (reads back NULL); DuckDB writes "" quoted. | fixing (Lane A) |
| D7 | types/types Value.format | Nested strings unquoted in CSV/list/struct/map rendering: ['a','b,c'] → [a, b,c] vs [a, 'b,c']; {'a':'x,y'} → {'a': x,y} vs {'a': 'x,y'}; MAP {'a,b':1} → {a,b=1} vs {'a,b'=1}. | fixing (Lane A) |
| D8 | planner/bind, exec | unnest(NULL) errors vs 0 rows; SELECT 10, unnest([1,2,3]) Catalog error vs 3 rows; multiple unnests NotImplemented vs zip-with-NULL. | fixing (Lane B) |
| D9 | parser | Table function column alias list not parsed: FROM generate_series(1,3) t(x). | fixing (Lane B) |
| D10 | exec tests / .gitignore | exec tests leave untracked tests/fixtures/copy_out*.{csv,parquet}; use temp paths or gitignore. | fixing (Lane B) |

Nits (non-blocking): COPY returns Done not Count; DELIMITER / COPY (cols) / FORMAT json unsupported; float exponents `1e20` vs `1e+20`; parquet UNCOMPRESSED/PLAIN vs SNAPPY, unsigned→BIGINT, no HUGEINT, metadata key; generate_series DATE/TIMESTAMP overloads + scalar list generate_series + boundary overflow row; list slice `[1:2]`, struct subscript, string indexing, FROM unnest(list), map key implicit cast, DROP TYPE; INTERVAL * /, TIME ± INTERVAL.
