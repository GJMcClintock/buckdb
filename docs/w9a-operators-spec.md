# W9a — Operators (23): exact inventory, DuckDB 2.0.1 semantics, coverage, slices

Wave spec for **W9a = operators, 23 names** (`docs/duckdb-2.0-parity-plan.md` §4,
"Operators missing (23)" list, sourced from `docs/audits/duckdb-2.0-missing-functions.md`).
Design/probe only — no code or test edits in this doc's production.

Probes: DuckDB **2.0.1** (`~/.venvs/duckdb-2.0/bin/python`) and current buckdb
`./bloodduck-bin` (HEAD `d1a669c` + uncommitted W4/W5 work, binary rebuilt 04:52 today,
so probe results reflect the working tree). Raw results:
`~/.hermes/cache/scratch/w9a_probe_results.json`, `w9a_probe2-5.py`, `w9a_buck_probes.sh`.

**Oracle note:** `duckdb_operators()` does **not exist** in 2.0.1 (Catalog Error:
`Table Function with name duckdb_operators does not exist`). Operator evidence comes
from SQL probes plus the binder's candidate-function error text, which prints the
catalog function name DuckDB binds each operator to (e.g. `"@>"(list1 T[], list2 T[])`).

---

## 1. The exact 23-name inventory

The wave counts operator **symbols**, not functions. Categories follow the plan
(arithmetic / list / string / JSON / bit / struct-map / date-time-none):

| # | Symbol | Arity | Category | DuckDB 2.0.1 internal mapping | Result type |
|--:|--------|-------|----------|-------------------------------|-------------|
| 1 | `!` (postfix) | unary postfix | arithmetic | `factorial(INTEGER) -> HUGEINT` | HUGEINT |
| 2 | `~` (unary) | unary prefix | bit | `bit_not(T)` — width-preserving | same as operand |
| 3 | `&` | binary | bit | catalog op-function `"&"(T, T)` (candidate text) | wider signed int |
| 4 | `|` | binary | bit | `"|"(T, T)` | wider signed int |
| 5 | `^` | binary | arithmetic | `pow(...) -> DOUBLE` (probe: `2^3` → 8.0, `6^3` → 216.0) | DOUBLE |
| 6 | `**` | binary | arithmetic | `pow(...) -> DOUBLE` | DOUBLE |
| 7 | `<<` | binary | bit | `"<<"(T, INTEGER)`; shift ≥ 64 → `Out of Range Error: Left-shift value 63 is out of range` | left operand type |
| 8 | `>>` | binary | bit | `">>"(T, INTEGER)` | left operand type |
| 9 | `@` (unary) | unary prefix | arithmetic | `abs(T)` — all numeric types; probe `@ -3` → 3, `@ NULL` → NULL | operand type |
| 10 | `^@` | binary | string | `starts_with(VARCHAR, VARCHAR) -> BOOLEAN` | BOOLEAN |
| 11 | `&&` | binary | list (geometry too) | `list_has_any(list1 T[], list2 T[]) -> BOOLEAN` + GEOMETRY overload | BOOLEAN |
| 12 | `->>` | binary | JSON / struct / map | `json_extract_string(json_or_struct_or_map, VARCHAR) -> VARCHAR` | VARCHAR |
| 13 | `<->` | binary | list | `array_distance(FLOAT[], FLOAT[]) -> FLOAT` / `DOUBLE[] -> DOUBLE` | FLOAT/DOUBLE |
| 14 | `<=>` | binary | list | `array_cosine_distance(FLOAT[]/DOUBLE[])` (probe: `[1,2] <=> [2,3]` → 0.00772…) | FLOAT/DOUBLE |
| 15 | `@>` | binary | list | `"@>"(list1 T[], list2 T[]) -> BOOLEAN` (right-operand swap of `list_has_all`) | BOOLEAN |
| 16 | `<@` | binary | list | `"<@"(list1 T[], list2 T[])` (same, operands swapped) | BOOLEAN |
| 17 | `~~` | binary | string | LIKE node → `like` | BOOLEAN |
| 18 | `~~*` | binary | string | ILIKE node → `ilike` | BOOLEAN |
| 19 | `!~~` | binary | string | NOT LIKE | BOOLEAN |
| 20 | `!~~*` | binary | string | NOT ILIKE | BOOLEAN |
| 21 | `~~~` | binary | string | **GLOB node** → `glob(pattern [VARCHAR|ANY[]|VARIANT])` (probes: `'abc' ~~~ 'a*'` → True, `'a?c'` → True, `'a.c'` → False, case-sensitive) | BOOLEAN |
| 22 | `IS DISTINCT FROM` | binary predicate | comparison | AST predicate (NULL-safe equality), not a catalog function | BOOLEAN |
| 23 | `IS NOT DISTINCT FROM` | binary predicate | comparison | negation of 22 | BOOLEAN |

**Not operators in 2.0.1 (deliberately not counted):** `#` and the `XOR` keyword are
parser errors (probe: `6 # 3` → `Parser Error: syntax error at or near "#"`; `6 XOR 3`
→ syntax error); bitwise xor exists only as the `xor(a, b)` function. `similar_to_escape`
does not exist as a 2.0.1 function (`SIMILAR TO` binds elsewhere); it stays out of the 23.
`+`/`-` on lists are covered as adjacent behavior (§4) but are not W9a names
(`-` on lists has no overload; `+` on lists is new 2.0 behavior).

Date-time: W9a has **no date-time operators** (interval `+`/`-`/`*` already bind via
`make_binary` in buckdb; not part of the 23). Struct/map appear only through the
`->`/`->>` overloads. Bitstring/geometry `&&` is out of scope until W8.

## 2. Precedence and binding (DuckDB 2.0.1, verified)

Ladder, low → tight (DuckDB grammar; matches `parser/parse_expr.blood` header comment
and the implemented ladder):

```
OR < AND < NOT < IS-tests/ISNULL/NOTNULL < comparison (= <> < <= > >=, + ANY/ALL)
  < [NOT] IN / [NOT] BETWEEN / [NOT] LIKE/ILIKE/SIMILAR TO/GLOB
  < "other operators" (regex/LIKE/GLOB/JSON-extract): ~~ ~~* !~~ !~~* ~~~ ~ ~* !~ !~* ->
  < || @> <@ && ^@ <-> <=> ->>   (one shared left-assoc level)
  < | & << >> < unary ~ @ < + - < * / // % < ^ ** < unary (- +) < postfix (:: [] .)
```

Verified binding facts:

- **`^`/`**` are left-associative and bind below unary:** `2 ^ 3 ^ 2` → 64.0 (i.e.
  `(2^3)^2`); `-2 ** 2` → 4.0 (unary binds tighter than pow). buckdb's `parse_pow`
  loop is left-assoc and `parse_postfix` handles unary → **same, no change needed**.
- `**` result DOUBLE (`typeof(2 ** 3)` → DOUBLE); `2 ** -1` → 0.5 (no negative-exponent error).
- **`||` shares one left-assoc level with `@> <@ && ^@ <-> <=> ->>`** (verified with
  `json_serialize_sql` in both operand orders plus value probes): `[1] @> [1] || [2]`
  → Binder Error `Cannot concatenate types BOOLEAN and INTEGER[] - an explicit cast
  is required` (parses `([1] @> [1]) || [2]`); `[1] || [2] @> [1]` → True;
  `'abc' ^@ 'a' || 'b'` → `'trueb'`; `'{"a":1}' ->> 'a' || 'x'` → `'1x'`;
  `'x' || '{"a":1}' ->> 'a'` → Malformed JSON (parses `('x' || '{"a":1}') ->> 'a'`).
- **Regex/LIKE/GLOB and `->` bind looser than `||` but tighter than comparison:**
  `'ab' ~~ 'a' || 'b'` → True (parses `'ab' ~~ ('a' || 'b')`);
  `'{"a":{"b":2}}' -> '$.a' || '.b'` → `'2'`; `'{"a":1}' -> 'a' || 'x'` → NULL;
  `'abc' ~ 'b' = TRUE` → True; `[1,2] && [2,3] IS TRUE` → True.
- The `~`-family shares the regex/LIKE/GLOB level: chains are left-folded and `->`
  chains work (`'{"a":{"b":2}}' -> '$.a' -> '$.b'` → `2`).
- `IS DISTINCT FROM` / `IS NOT DISTINCT FROM` sit at the IS-tests level:
  `1 IS DISTINCT FROM NULL` → True; `NULL IS DISTINCT FROM NULL` → False;
  `(1,NULL) IS DISTINCT FROM (1,NULL)` → False (NULL-safe recursively);
  `typeof(...)` → BOOLEAN. Both are keywords, not punct — no lexer change.
- Postfix `!` binds tightest: `5!` → 120; `typeof(5!)` → HUGEINT; `NULL!` → NULL;
  `0!` → 1; `171!` → `Out of Range Error: Value out of range`.
- Unary `~` preserves width: `~CAST(6 AS BIGINT)` → BIGINT, `~CAST(6 AS UTINYINT)` →
  UTINYINT (249), `~NULL` keeps the operand's type (NULL INTEGER stays INTEGER).

### buckdb current parser state (`parser/parse_expr.blood`)

Ladder is level-for-level equivalent to the above:
`parse_comparison` (cmp + IS + IN/BETWEEN/LIKE/SIMILAR/GLOB) → `parse_other`
(regex/LIKE/GLOB/`~`/`->`) → `parse_concat` (`||` + `@> <@ && ^@ <-> <=> ->>`
in one left-assoc loop) → `parse_bitwise` (`|`, `&`, `<<`, `>>`
desugared to `bit_or`/`bit_and`/`bitshiftleft`/`bitshiftright`) → `parse_add` →
`parse_mul` → `parse_pow` (`^`, `**` → `pow`) → `parse_postfix` (unary `- + ~`,
`::`, `AT TIME ZONE`, `[]`, postfix `!` → `factorial`).

Exact current desugar table (buckdb → function):

| Operator | buckdb desugar | Status |
|---|---|---|
| `~~` `~~*` `!~~` `!~~*` | `Expr.Like {negated, ilike}` (binds via `like_match`) | ✅ works |
| `~` `~*` `!~` `!~*` | `regexp_matches(... [, 'i'])` wrapped in `NOT` | ✅ works |
| `@>` `<@` | `list_has_all(a, b)` / `list_has_all(b, a)` | ✅ works |
| `&&` | `list_has_overlap(a, b)` | ❌ wrong function name — DuckDB binds `list_has_any`; `list_has_overlap` doesn't exist in either product (Catalog Error) |
| `^@` | `starts_with(a, b)` | ✅ works |
| `->` `->>` | `json_extract` / `json_extract_string` | ✅ parses+binds for JSON/VARCHAR; struct/map overloads missing (binder error) |
| `<->` `<=>` | function call with **literal name** `"<->"` / `"<=>"` | ❌ Catalog Error — should desugar to `array_distance` / `array_cosine_distance` |
| `@` (binary position, parse_other) | function call named `"@"` | ❌ Catalog Error — DuckDB `@` is **unary** `abs`; the binary fallback should be removed |
| `|` `&` `<<` `>>` | `bit_or` / `bit_and` / `bitshiftleft` / `bitshiftright` | ✅ parses; ❌ none of the four scalar functions exist (Catalog Error) |
| `^` `**` | `pow(a, b)` | ✅ works |
| `!` postfix | `factorial(a)` | ✅ works |
| unary `~` | `bit_not(a)` | ❌ parses; `bit_not` scalar missing (Catalog Error) |
| `~~~` | **not handled** — lexer splits into `~`,`~`,`~`; parses as `regexp_matches(l, bit_not(r))` → Catalog Error `bit_not does not exist` | ❌ mis-parse; must become GLOB (`Expr.Like` glob variant or `glob()` desugar) |
| `IS [NOT] DISTINCT FROM` | `mk_not_distinct` desugar to `IS NULL`/`=`/OR/NOT | ✅ works (observable results match DuckDB on all probes) |
| `+`/`-` binary | `Expr.Binary .Add/.Sub` | ❌ no list path — `[1,2] + [3]` → `Conversion Error: cannot cast BIGINT to INTEGER[]` (DuckDB → `[1, 2, 3]`); `[1,2] - [1]` same (DuckDB: binder error) |

## 3. Coverage matrix (implemented / missing / divergent)

Legend: ✅ implemented + matching; ⚠️ divergent (runs but wrong); ❌ missing.

| Item | buckdb today | DuckDB 2.0.1 evidence | Verdict |
|---|---|---|---|
| `~~`/`~~*`/`!~~`/`!~~*` | `'Abc' ~~* 'a%'` → true; NULL pattern → NULL | identical; `'abc' LIKE NULL` → NULL | ✅ |
| `~` `~*` `!~` `!~*` | `'abc' ~ 'b'` → true; `'ABC' ~* 'a'` → true | identical; non-VARCHAR rhs → Binder Error `regexp_matches(STRING_LITERAL, INTEGER_LITERAL)` with candidate list (buckdb reports same class of error via function binding) | ✅ |
| `^@` | `'abc' ^@ 'a'` → true; `NULL` → NULL | `'abc' ^@ ''` → True; `^@ NULL` → NULL | ✅ |
| `@>` `<@` | `[1,2] @> [1]` → true; `[1] @> NULL` → NULL | `[NULL] @> [NULL]` → True; `[1] @> [NULL]` → True (list_has_all NULL-in-list tolerance); struct/map rejected: `No function matches ... '@>(STRUCT(a INTEGER), STRUCT(a INTEGER))'` | ✅ for lists |
| `^` `**` | `pow(2, 3)` → 8.0, typeof DOUBLE | `2^3^2` → 64.0; `-2**2` → 4.0 | ✅ |
| `!` postfix | `factorial(5)` → 120, HUGEINT; `NULL!` → NULL; `0!` → 1; `171!` → `Out of Range Error: Value out of range` | identical | ✅ |
| `IS [NOT] DISTINCT FROM` | desugar works; `NULL IS NOT DISTINCT FROM NULL` → true; row `(1,NULL) ISDF (1,NULL)` → false | identical results | ✅ (see tuple-`=` caveat §5) |
| `\|\|` strings | `'a' \|\| NULL` → NULL; `'a' \|\| 1` → a1 | `\|\|` propagates NULL operands (unlike `concat()` which skips): `'a' \|\| NULL` → NULL | ✅ |
| `\|\|` BLOB | — | `'\x41'::BLOB \|\| 'B'::BLOB` → `b'AB'` | ❌ blob path not probed in buckdb; add to goldens |
| `\|\|` lists | **⚠️ stringifies**: `[1,2] \|\| [3]` → `[1, 2][3]` (binder casts both sides to VARCHAR) | `[1,2] \|\| [3]` → `[1, 2, 3]` (list_concat); `[1,NULL] \|\| [3]` → `[1, None, 3]`; `[1,2] \|\| NULL` → NULL; mixed → `Binder Error: Cannot concatenate types VARCHAR and INTEGER[] - an explicit cast is required`; nested mismatch → `Cannot concatenate lists of types INTEGER[][] and INTEGER[]` | ⚠️ **highest-impact divergence** |
| `+` on lists | ❌ `Conversion Error: cannot cast BIGINT to INTEGER[]` | `[1,2] + [3]` → `[1,2,3]`; `[1] + NULL` → `[1]` (list_concat skips NULL lists — differs from `\|\|`!); `[1,2] + 3` → Binder Error | ❌ |
| `&&` | ❌ Catalog Error `list_has_overlap does not exist` | binds `list_has_any` (already implemented in W4!): `[1] && [2,3]` → False, `[NULL] && [1]` → False | ❌ (fix = rename) |
| `<->` | ❌ Catalog Error `Scalar Function with name <-> does not exist` | `array_distance`; error text on wrong types: `No function matches ... '<->(INTEGER_LITERAL, INTEGER_LITERAL)'` + candidates `FLOAT[]/DOUBLE[]` | ❌ |
| `<=>` | ❌ Catalog Error `Scalar Function with name <=> does not exist` | `array_cosine_distance`: `[1.0,2.0] <=> [3.0,4.0]` → 0.01613… | ❌ |
| `&` `|` | ❌ Catalog Error `bit_and/bit_or does not exist` | ints only: `6 & 3` → 2, `6 | 3` → 7, typeof INTEGER; NULL → NULL (typeof BIGINT when one side BIGINT); decimal/float rejected: `No function matches ... '&(DECIMAL(2,1), INTEGER_LITERAL)'` + int candidates; string operands → `Could not choose a best candidate function for the function call "&(STRING_LITERAL, STRING_LITERAL)"` | ❌ |
| `<<` `>>` | ❌ Catalog Error `bitshiftleft does not exist` | `1 << 3` → 8; result type = **left operand's type** (`typeof(1 << 3)` → INTEGER — no widening!); `1 << -1` and `1 << 63` → `Out of Range Error: Left-shift value 63 is out of range` (shift operand ≥ width is an error regardless of types); NULL → NULL | ❌ |
| unary `~` | ❌ Catalog Error `bit_not does not exist` | width-preserving (`~6` → -7 INTEGER; `~UTINYINT` → UTINYINT) | ❌ |
| `@` unary abs | ❌ binary `"@"` Catalog Error | `@ -3` → 3, `@ NULL` → NULL, typeof = operand type | ❌ |
| `~~~` | ❌ mis-parse → `bit_not` Catalog Error | GLOB: `'abc' ~~~ 'a*'` → True, `'a?c'` → True, `'a.c'` → False, `'a[bc]c'` → True | ❌ |
| `->` | JSON/VARCHAR ✅ (typeof JSON); struct ❌ `No function matches ... 'json_extract(STRUCT(a INTEGER), VARCHAR)'` | struct → JSON (`{'a':1} -> 'a'` → 1); `{'a':NULL} -> 'a'` → `'null'` (JSON null text); missing key → NULL; non-JSON VARCHAR → `Invalid Input Error: Malformed JSON at byte 0 of input: unexpected character. Input: "hello"`; map: `map(['k'],[2]) -> 'k'` → `'2'` (JSON) | ⚠️ struct/map overload missing |
| `->>` | JSON/VARCHAR ✅ (VARCHAR out) | struct → VARCHAR (`{'a':1} ->> 'a'` → `'1'`); map → VARCHAR; `NULL ->> '$.a'` → NULL | ⚠️ same |
| `SIMILAR TO` | ❌ Catalog Error `similar_to_escape does not exist` (function absent from 2.0.1 catalog too — DuckDB binds differently) | `'abc' SIMILAR TO 'a.c'` → True | ❌ (needs own impl, not the missing fn) |
| `GLOB` keyword | ❌ Catalog Error `glob does not exist` | `'abc' GLOB 'a*'` → True; `'abc' GLOB NULL` → NULL | ❌ |
| tuple `=` NULL semantics | `(1,NULL) = (1,NULL)` → **true** | NULL (element-wise three-valued) | ⚠️ observable only through `IS DISTINCT FROM` compositions; currently masked by the desugar, will surface if ISDF is ever made a native predicate |

Summary: **12 of 23 fully working** (`!`, `^`, `**`, `@>`, `<@`, `^@`, the `~~`/`~~*`/
`!~~`/`!~~*` family, `IS DISTINCT FROM`, `IS NOT DISTINCT FROM`), **1 divergent**
(`->>`/`->` work on JSON/VARCHAR but lack the struct/map overloads; plus the
unprobed-in-2.0.1-shaped `list ||` stringify divergence), **10 missing** (`~`, `&`,
`|`, `<<`, `>>`, `@`, `&&`, `<->`, `<=>`, `~~~`), with `GLOB`/`SIMILAR TO` keyword
bindings also failing on the missing `glob`/`similar_to_escape` functions.

## 4. List/array/struct/map operators — emphasis section

- **`||` (list)**: DuckDB binds to `list_concat`, but with operator NULL semantics:
  **NULL operand propagates** (`[1,2] || NULL` → NULL), while inner NULLs are kept
  (`[1,NULL] || [3]` → `[1, NULL, 3]`). Mixed list/scalar → Binder Error
  `Cannot concatenate types INTEGER[] and INTEGER - an explicit cast is required`.
  Nested mismatch → `Cannot concatenate lists of types INTEGER[][] and INTEGER[]`.
  buckdb currently casts both sides to VARCHAR and stringifies — must instead bind
  `.Concat` to `list_concat` when either side is a LIST/ARRAY, with NULL propagation.
- **`+` (list)**: 2.0-new; binds `list_concat` but **skips NULL lists**
  (`[1] + NULL` → `[1]` — deliberately different from `||`). No `-` overload
  (`[1,2] - [1]` → Binder Error listing arithmetic candidates only).
  buckdb: needs a binder branch in `make_binary(.Add, ...)` for LIST operands;
  `.Sub` must keep failing with the DuckDB arithmetic-candidates error.
- **`@>` / `<@` / `&&`**: list-only in core (geometry overload exists for `&&` via
  spatial ext). `list_has_all` treats NULL *elements* as matching (`[1] @> [NULL]` →
  True, `[NULL] @> [NULL]` → True); NULL *operand* → NULL. `&&` = `list_has_any`
  (`[NULL] && [1]` → False). Structs/maps are rejected with candidate-list errors.
- **`<->` / `<=>`**: only `FLOAT[]`/`FLOAT[ANY]`/`DOUBLE[]` overloads
  (`array_distance` / `array_cosine_distance`); element NULLs not allowed by contract
  ("The array elements can not be NULL"); integer lists auto-cast to DOUBLE
  (`[1,2] <-> [2,3]` → 1.41421…). `<=>` is cosine distance, not "null-safe equals"
  (PG trivia trap): `[1.0,2.0] <=> [3.0,4.0]` → 0.01613.
- **`->` / `->>`**: overloads on JSON, VARCHAR (auto-parsed as JSON), STRUCT (key or
  path), MAP (key). `->` returns JSON-typed (`'null'` text for a JSON null member,
  NULL for missing key); `->>` returns VARCHAR. Non-JSON VARCHAR input →
  `Invalid Input Error: Malformed JSON at byte 0 of input: unexpected character.  Input: "hello"`.
  Map probe: `map(['k'],[2]) -> 'k'` → `'2'` (JSON), `-> 'j'` → NULL. `@>`/`<@` on
  maps are rejected in 2.0.1 (keep rejected).

## 5. NULL rules (consolidated, all probed on 2.0.1)

| Expression | Result |
|---|---|
| any of `& \| << >> ~` with a NULL operand | NULL (same width typing as non-NULL) |
| `6.0 & 3` / `'a' & 'b'` | Binder Error (no candidates / ambiguous candidates) |
| `<<`/`>>` with shift ≥ 64 or < 0 | `Out of Range Error: Left-shift value 63 is out of range` |
| `\|\|` with NULL operand (string, blob, list) | NULL (NULL **propagates**; only `concat()` skips) |
| `+` on lists with NULL list | NULL skipped → `[1] + NULL` = `[1]` |
| `@>`, `&&`, `^@`, LIKE-family with NULL operand | NULL |
| `@>`/`&&` with NULL *inside* lists | per-element tolerance as above |
| `!` on NULL | NULL (HUGEINT type preserved) |
| `->`/`->>` on NULL, missing key | NULL |
| `IS [NOT] DISTINCT FROM` | never NULL; NULL-safe equality (False for `NULL ISDF NULL`) |

## 6. Minimal shared-code change plan — disjoint slices

Each slice is independently shippable and reviewable; no slice edits another slice's
files. Order below is dependency-safe but the split is disjoint.

**S1 — parser: `~~~` + `@` arity (P/lex, P/parse)**
- Files: `parser/lex.blood` (if `~~~` needs a punct), `parser/parse_expr.blood`.
- Add `~~~` handling in `parse_concat` beside the `~~` block: GLOB semantics — reuse
  the `glob` keyword path (`parse_comparison`'s `glob` tail) by desugaring to the
  same `glob(a, b)` call (or `Expr.Like{glob:true}` if that variant is cheaper — the
  keyword tail already proves the shape).
- Remove the `"@"` binary fallback in `parse_concat` (line ~339): DuckDB `@` is unary
  `abs`; the binary form has no overload and its Catalog Error text should come from
  the binder, not a fake function call.
- No precedence changes anywhere (ladder already matches DuckDB; `^`/`**`
  associativity and unary-vs-pow binding verified equal).

**S2 — scalar functions W9a set (functions/)**
- Files: `functions/eval.blood`, `functions/scalar.blood` (registry + dispatch),
  reusing W4/W5 helpers. Add exactly: `bit_not`, `bit_and`, `bit_or`,
  `bitshiftleft`, `bitshiftright` (int-only; width-preserving; DuckDB candidate error
  text for float/decimal/string operands), `glob`, `similar_to_escape`,
  `array_distance`, `array_cosine_distance` (FLOAT/DOUBLE fixed-size arrays; reuse
  W4 list-distance math where present). Shift out-of-range error text:
  `Left-shift value ${n} is out of range`. Factorial already ✅.
- Rename-only fix: nothing registers `list_has_overlap`; change parser desugar to
  `list_has_any` (S1 file, one token) since W4 already implements it.

**S3 — binder: operator binding rules (planner/bind_expr.blood)**
- `.Concat`: bind to `list_concat` when either operand is LIST/ARRAY (result element
  type = `list_concat`'s unify), NULL-propagating; keep VARCHAR path for strings;
  mixed → `Cannot concatenate types ${l} and ${r} - an explicit cast is required`;
  nested → `Cannot concatenate lists of types ...`.
- `.Add` list branch: LIST+LIST → `list_concat` NULL-skipping semantics; `.Sub` on
  lists → Binder Error matching DuckDB's arithmetic-candidates text.
- `<->`/`<=>` desugar targets from S1 become `array_distance`/`array_cosine_distance`
  with DuckDB's candidate-list error for non-array operands.
- Struct/map overloads for `->`/`->>`: bind `json_extract`/`json_extract_string` over
  STRUCT (member lookup) and MAP (key lookup) in the scalar-function type resolution,
  keeping the DuckDB malformed-JSON error for VARCHAR inputs.
- Keep `IS [NOT] DISTINCT FROM` desugar as-is (observable parity; do NOT make it a
  native predicate this wave).

**S4 — exec: evaluation paths (exec/exec.blood)**
- `eval_arith`/`eval` gain no new operator kinds — everything rides existing
  `.Binary/.Concat` and scalar dispatch; only add: list `.Concat` vector path (call
  the list_concat eval), NULL-propagation check for list `||`, and preserve
  `.Add`-on-list NULL-skip. Bit ops/shifts/factorial flow through existing scalar
  evaluation, so S2 is most of the work; exec changes stay ≤ ~50 lines.

**S5 — tests + goldens (tests/)**
- New `tests/cases_w9a.py` for `tests/parity_v02.py` (~35 cases), grouped:
  (a) bit: `6&3`, `6|3`, `~6`, `~UTINYINT`, `NULL&3`, `6.0&3` (error), `1<<3`,
  `1<<-1`/`1<<63` (error text), typeof each; (b) pow/factorial/abs: `2^3^2`,
  `-2**2`, `typeof(2**3)`, `5!`, `0!`, `NULL!`, `171!` (error), `@ -3`, `@ NULL`;
  (c) regex/string: all 4 `~~` shorthands, `~~~` = glob cases (`'a*'`, `'a?c'`,
  `'a.c'`), `GLOB NULL`, `SIMILAR TO 'a.c'`, `^@ ''`; (d) JSON/struct/map:
  `->`/`->>` over struct key, missing key, `{'a':NULL} -> 'a'` = `'null'`, map key,
  malformed-JSON error, typeof JSON vs VARCHAR; (e) lists: `[1,2]||[3]`,
  `[1,NULL]||[3]`, `[1,2]||NULL` = NULL vs `[1]+NULL` = `[1]`, mixed-type error texts
  (both), `@>`/`<@`/`&&` incl. `[NULL] @> [NULL]` = True, `[1] @> [NULL]` = True,
  `[NULL] && [1]` = False; (f) distances: `[1,2]<->[2,3]`, `[1,2]<=>[2,3]`, wrong-type
  candidate errors; (g) ISDF matrix incl. nested `(1,NULL)` row and `[1,NULL]` list.
- Golden rule: every error case pins the **exact DuckDB 2.0.1 error text** quoted in
  §2/§3; every NULL case pins NULL; run through `tests/parity_v02.py` so the 2.0.1
  oracle re-checks automatically.

Size estimate: S1+S2+S3+S4 ≈ M (2–3 days); S5 ≈ S (½ day, mostly transcription of
this doc's probe table).
