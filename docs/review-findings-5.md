# Review findings — composite types + COPY/table functions (73edc34..f5c7705)

Reviewer verdict: **REJECT** (10 blocking). Gates at review: check ok; 378/378 package tests + bux VM 11; parity 128/128; parity_v02 139/140; robustness 130/130.

Status: **D1–D10 fixed** (`318cf89`, with decimal follow-ups `7532037` and `e8751e1`); second-round items **P1/P2/E1/E2 fixed** (`3cbecca`) and verified in the third-round review (APPROVE pending this doc update).

| # | Area | Finding | Status |
| --- | --- | --- | --- |
| D1 | planner/bind_expr, exec | Decimal result width not checked/capped: DECIMAL(18,0)+1 returns 1000000000000000000 (DuckDB Out of Range); DECIMAL(10,10)*DECIMAL(10,10) ty DOUBLE not DECIMAL(20,20); DECIMAL(10,9)*DECIMAL(10,9) ty (18,18) vs (20,18); DECIMAL(18,1)%DECIMAL(10,2) ty (18,2) vs (19,2); DECIMAL(19,0) rejected (DuckDB up to 38). | fixed (`318cf89`; decimal scaling/overflow follow-ups `7532037`, `e8751e1`) |
| D2 | types/types, planner, exec | Struct cast/compare positional not name-based: CAST({'a':1,'b':2} AS STRUCT(b,a)) swaps values; {'a':1}={'b':1} errors vs false; CAST({'a':1} AS STRUCT(b INT)) succeeds vs Binder error; {'A':1}.a case-insensitive lookup; typeof STRUCT(A INT) lowercased. | fixed (`318cf89`; `eq_ascii_ci` symmetry follow-up `7532037`) |
| D3 | planner/exec enum | 'ok'::mood = 'zzz' errors vs false; CASE WHEN true THEN 'sad' ELSE 'ok'::mood → ENUM vs VARCHAR; CAST('ok'::mood AS INTEGER) → 1 vs Conversion Error. | fixed (`318cf89`) |
| D4 | exec CreateType | CREATE TYPE x AS ENUM ('a','a') accepted; DuckDB Invalid Input duplicate value. | fixed (`318cf89`) |
| D5 | planner/exec | INTERVAL - TIMESTAMP / INTERVAL - DATE bind and produce bogus timestamps; DuckDB Binder error. 1 + INTERVAL 1 DAY error class. | fixed (`318cf89`) |
| D6 | storage/csv_writer | COPY CSV writes '' as empty field (reads back NULL); DuckDB writes "" quoted. | fixed (`318cf89`) |
| D7 | types/types Value.format | Nested strings unquoted in CSV/list/struct/map rendering: ['a','b,c'] → [a, b,c] vs [a, 'b,c']; {'a':'x,y'} → {'a': x,y} vs {'a': 'x,y'}; MAP {'a,b':1} → {a,b=1} vs {'a,b'=1}. | fixed (`318cf89`) |
| D8 | planner/bind, exec | unnest(NULL) errors vs 0 rows; SELECT 10, unnest([1,2,3]) Catalog error vs 3 rows; multiple unnests NotImplemented vs zip-with-NULL. | fixed (`318cf89`) |
| D9 | parser | Table function column alias list not parsed: FROM generate_series(1,3) t(x). | fixed (`318cf89`) |
| D10 | exec tests / .gitignore | exec tests leave untracked tests/fixtures/copy_out*.{csv,parquet}; use temp paths or gitignore. | fixed (`318cf89`) |

D1 judgment: the i64-backed DECIMAL representation is accepted (result typing/capping reaches width 38; out-of-range widths/values raise checked `OutOfRange`/`Conversion` errors rather than silently saturating or wrapping, and scales above 18 error honestly). Literal precision loss is fixed separately under P2 below.

## Second review round

| # | Area | Finding | Status |
| --- | --- | --- | --- |
| P1 | planner/bind_expr | COALESCE/IFNULL/GREATEST/LEAST/IF with an ENUM and VARCHAR argument typed VARCHAR but skipped the enum→VARCHAR cast whenever the unified type already equalled the declared return type, so enum args stayed internal INT ordinals (`ok` printed as `1`). Always cast every value arg to the unified type. | fixed (`3cbecca`; planner tests + DuckDB probes for COALESCE/IFNULL/LEAST/GREATEST/IF, CASE, IN, list literals; enum+enum stays ENUM) |
| P2 | parser/parse, planner/bind_expr | Decimal literals were parsed through f64, losing precision (`123456789012345678.9` became DOUBLE, `1.234567890123456789` became DECIMAL(17,16)). Parser now keeps raw text in `Literal.Decimal`; planner types DECIMAL(width,scale) from raw digits (width > 38 or exponent → DOUBLE; unscaled values wider than i64 stay DECIMAL-typed and fail at exec instead of truncating). | fixed (`3cbecca`; parser/planner tests + DuckDB probes) |
| E1 | types/types, exec | Nested/composite ENUM values and casts: enum ordinals in lists/structs/maps must format as labels, and non-ENUM (integer/unsigned/composite) sources must be rejected rather than reinterpreted as ordinals. | fixed (`3cbecca`; types/exec tests + DuckDB probes) |
| E2 | types/types, exec | Explicit nested/composite → VARCHAR casts must render with the source element/field types (dates, times, decimals, intervals, HUGEINT, enum labels) instead of falling back to default scalar formatting. | fixed (`3cbecca`; types/exec tests + DuckDB probes) |

Nits (non-blocking): COPY returns Done not Count; DELIMITER / COPY (cols) / FORMAT json unsupported; float exponents `1e20` vs `1e+20`; parquet UNCOMPRESSED/PLAIN vs SNAPPY, unsigned→BIGINT, no HUGEINT, metadata key; generate_series DATE/TIMESTAMP overloads + scalar list generate_series + boundary overflow row; list slice `[1:2]`, struct subscript, string indexing, FROM unnest(list), map key implicit cast, DROP TYPE; INTERVAL * /, TIME ± INTERVAL.
