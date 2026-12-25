# W5 JSON functions — oracle-verified probe matrix (DuckDB 2.0.1)

Docs-only artifact for wave W5 (JSON, 41 names) per `docs/duckdb-2.0-parity-plan.md` §3.6/§4
and `docs/audits/duckdb-2.0-missing-functions.md` §2.8/§2.14. Every claim below was probed
against **DuckDB 2.0.1** (`/home/garrett/.venvs/duckdb-2.0/bin/python`, 2026-12-24). No code changed.

Scope: the 41 W5 wave names (35 scalar + 6 macros), the `->`/`->>` operator question, cast
chains VARCHAR↔JSON, JSON→ARRAY/STRUCT/MAP/VARIANT, and the read_json/read_ndjson boundary
(**P6-only, marked, not implemented in W5**). Adjacent-but-not-W5 names are flagged cross-lane.

---

## 1. Name inventory

Catalog query (`duckdb_functions()` filtered to `json%` + `to_json/from_json*/array_to_json/row_to_json`)
returns **108 signature rows / 44 unique names** in 2.0.1. Split:

| Bucket | Names | Wave |
|---|---:|---|
| W5 scalar (35): array_to_json, from_json, from_json_strict, json_array, json_array_length, json_contains, json_deep_merge, json_deserialize_sql, json_exists, json_extract, json_extract_path, json_extract_path_text, json_extract_string, json_insert, json_keys, json_merge_patch, json_merge_patch_diff, json_normalize, json_object, json_pretty, json_quote, json_remove, json_replace, json_serialize_plan, json_serialize_sql, json_set, json_strip_nulls, json_structure, json_transform, json_transform_strict, json_type, json_valid, json_value, row_to_json, to_json | 35 | W5 |
| W5 macros (6): json (= `json_extract(x,'$')`), json_group_array, json_group_object, json_group_structure, json_copy_strftime_if_date, json_copy_strftime_if_timestamp | 6 | W5 |
| Table/pragma JSON: json_each, json_tree (table); json_execute_serialized_sql (pragma + table) | 3 | json_each/tree → **W7** (audit §2.14); json_execute_serialized_sql → **W7** metadata/pragma |
| Readers: read_json, read_json_auto, read_json_objects, read_json_objects_auto, read_ndjson, read_ndjson_auto, read_ndjson_objects, read_ndjson_objects_auto, read_single_json_file | 9 | **P6 only** |
| `json_get` | — | **does not exist** in 2.0.1 (catalog probe empty); use `->`/`json_extract` |

`name_count` for W5 = **41** (35 scalar + 6 macro), matching the audit.

**DuckDB 2.0 deltas (10 new in 2.0, per audit §2.8, confirmed present in 2.0.1 catalog):**
`json_deep_merge`, `json_insert`, `json_merge_patch_diff`, `json_normalize`, `json_remove`,
`json_replace`, `json_set`, `json_strip_nulls`, and macros `json_copy_strftime_if_date` /
`json_copy_strftime_if_timestamp`. `json_serialize_sql`/`json_serialize_plan`/`json_deserialize_sql`
are the 2.0 SQL/plan introspection surface (serialize_plan takes 6 args incl. `optimize`).

---

## 2. Catalog signatures (2.0.1, exact)

Key overloads from `duckdb_functions()` (VARCHAR and JSON first-arg overloads exist for nearly
every accessor — the JSON type is a VARCHAR alias with logical_type `JSON`, type_size 16,
`duckdb_types()` row: `JSON / logical VARCHAR / alias-of-STRING`):

- `json_extract(json, VARCHAR) -> JSON`; `json_extract(json, VARCHAR[]) -> JSON[]`; `(json, BIGINT) -> JSON` (index)
- `json_extract_string(json, VARCHAR|BIGINT) -> VARCHAR`; `VARCHAR[]` path → `VARCHAR[]`
- `json_extract_path(json, VARCHAR|VARCHAR[]|BIGINT) -> JSON|JSON[]`; `_text` variants → `VARCHAR|VARCHAR[]`
- `json_array_length(json[, VARCHAR|VARCHAR[]]) -> UBIGINT|UBIGINT[]`
- `json_keys(json[, VARCHAR|VARCHAR[]]) -> VARCHAR[]|VARCHAR[][]`
- `json_type(json[, VARCHAR|VARCHAR[]]) -> VARCHAR|VARCHAR[]`
- `json_exists(json, VARCHAR|VARCHAR[]) -> BOOLEAN|BOOLEAN[]`
- `json_value(json, VARCHAR|VARCHAR[]|BIGINT) -> VARCHAR|VARCHAR[]`
- `json_valid(json) -> BOOLEAN` (VARCHAR/JSON overloads)
- `json_contains(haystack, needle)` — all 4 (VARCHAR|JSON)² overloads → BOOLEAN
- `json_array()` / `json_object()` / `json_quote()` / `array_to_json()` / `row_to_json()` / `to_json()` — varargs `ANY` → JSON
- `json_merge_patch(json, json) -> JSON`; `json_deep_merge(json, json) -> JSON`; `json_merge_patch_diff(json, json) -> JSON`
- `json_insert/replace/set(json, VARCHAR, JSON) -> JSON`; `json_remove(json, VARCHAR) -> JSON`
- `json_strip_nulls(json) -> JSON`; `json_normalize(json) -> VARCHAR`; `json_pretty(json) -> VARCHAR`; `json_structure(json) -> JSON`
- `json_transform(json, VARCHAR) -> ANY`; `json_transform_strict(json, VARCHAR) -> ANY`
- `from_json(json, VARCHAR) -> ANY`; `from_json_strict(json, VARCHAR) -> ANY`
- `json_serialize_sql(VARCHAR, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN) -> JSON` (skip_null/skip_empty/skip_default/format)
- `json_serialize_plan(VARCHAR, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN) -> JSON` (extra `optimize`)
- `json_deserialize_sql(json) -> VARCHAR`
- `json_group_array(x) — macro: CAST('[' || string_agg(CASE WHEN x IS NULL THEN 'null' ELSE to_json(x) END, ',') || ']' AS JSON)`
- `json_group_object(n, v) — macro: string_agg(to_json(n) || ':' || to_json(v))`; **NULL key raises** `Invalid Input Error: json_group_object key cannot be NULL`
- `json_group_structure(x) — macro: json_structure(json_group_array(x)) -> 0`
- `json_copy_strftime_if_{date,timestamp}(x, format)` — passthrough macros; DATE/TIMESTAMP(+NS/TZ variants) → `strftime(x, format)`, all other types → `x`

---

## 3. Golden examples (2.0.1, verified)

```sql
-- accessors
json_extract('{"a":[1,{"b":2}]}','$.a')            -- [1,{"b":2}]        (JSON)
json_extract('[1,2,3]','$[0]')                     -- 1
json_extract('[{"k":1},{"k":2}]','$[*].k')         -- ["1","2"]          (JSON[])  wildcard ok
json_extract('{"a":{"b":1}}','$..b')               -- ["1"]              recursive descent ok
json_extract('{"k with space":1}','$."k with space"')  -- 1              quoted key ok
json_extract('{"a":1}','a')                        -- 1                  ($ prefix optional; no $ → treated as path from root, missing key → NULL)
json_extract('{"a":1}','.a')                       -- NULL               (leading dot = no match, NOT an error)
json_extract('{"a":1,"b":2}',['$.a','$.b'])        -- ["1","2"]          (VARCHAR[] path → JSON[])
json_extract_path('{"a":{"b":2}}',['$.a','$.b'])   -- ["{"b":2}", NULL]  (paths applied independently, not chained)
json_extract_string('{"a":1.50}','$.a')            -- "1.5"              (number canonicalized then stringified)
json_extract_string('{"a":null}','$.a')            -- NULL               (SQL NULL, not 'null')
json_value('{"a":"x"}','$.a')                      -- "\"x\""            (json_value returns JSON-quoted text; differs from extract_string!)
json_type('{"a":{"b":1}}','$.a')                   -- OBJECT
json_type('1.5') / ('"s"') / ('null')              -- DOUBLE / VARCHAR / NULL
json_keys('{"b":1,"a":2}')                         -- ["b","a"]          (document order, NOT sorted)
json_array_length('[1,2,3]') / ('{"a":1}') / ('null') -- 3 / 0 / 0
json_array_length('[1,2,3]','$[0]')                -- 0                  (path selects scalar; array_length of scalar = 0)
json_exists('{"a":1}','bad')                       -- false              (bad path ≠ error)
json_valid('') / ('{bad') / (NULL)                 -- false / false / NULL
json_contains('{"a":{"b":2}}','2')                 -- true               (recursive containment)
```

```sql
-- constructors
json_array(1,'a',NULL)                             -- [1,"a",null];  json_array() → [];  json_array([1,2]) → [[1,2]]
json_object('a',1,'a',2)                           -- {"a":1,"a":2}      (duplicate keys kept)
json_quote('ab"c') / (1) / (NULL)                  -- "ab\"c" / 1 / NULL
json_pretty('{"a":1,"b":[1,2]}')                   -- 4-space indent, keys in document order
json_strip_nulls('{"a":1,"b":null,"c":{"d":null,"e":2}}')  -- {"a":1,"c":{"e":2}}   (nested objects stripped; arrays keep null: [1,null,2] unchanged)
json_structure('{"a":1,"b":[2,3]}')                -- {"a":"UBIGINT","b":["UBIGINT"]}
json_structure('[{"k":"s"}]') / ('1') / ('null')   -- [{"k":"VARCHAR"}] / "UBIGINT" / "NULL"
```

```sql
-- patch / merge / modify
json_merge_patch('{"a":1,"b":2}','{"b":null,"c":3}')   -- {"a":1,"c":3}   (RFC 7396; null deletes)
json_merge_patch('{"a":1}','null')                     -- null
json_deep_merge('{"a":{"b":1}}','{"a":{"c":2}}')       -- {"a":{"b":1,"c":2}}  (recursive object merge)
json_deep_merge('{"a":1}','{"a":2}')                   -- {"a":2}         (non-object overwrites)
json_merge_patch_diff('{"a":1,"b":2}','{"a":1,"c":3}') -- {"b":null,"c":3}
json_insert('{"a":1}','$.b','2')  / '$.a'              -- {"a":1,"b":2} / unchanged (insert never overwrites)
json_replace('{"a":1}','$.a','9') / '$.b'              -- {"a":9} / unchanged
json_set('{"a":1}','$.a','9') / '$.b'                  -- {"a":9} / {"a":1,"b":9}  (upsert)
json_remove('{"a":1,"b":2}','$.a') / ('{"a":1}','$.b') -- {"b":2} / unchanged (no error)
```

```sql
-- transform / from_json / serialize
json_transform('{"a":1,"b":[2]}','{"a":"INTEGER","b":"VARCHAR[]"}')   -- {"a":1,"b":["2"]}
json_transform('{"a":1}','{"a":"VARCHAR"}')                           -- {"a":"1"}  (stringly cast, non-strict keeps extra keys)
json_transform_strict('{"a":1,"b":2}','{"a":"INTEGER"}')              -- {"a":1}    (extra keys dropped)
json_transform('{"a":1}','{"a":"NOSUCHTYPE"}')                        -- Catalog Error: Type with name NOSUCHTYPE does not exist!
from_json('[1,2]','["INTEGER"]')                                      -- [1,2]
from_json('{"a":1,"b":2}','{"a":"INTEGER","b":"VARCHAR"}')            -- {"a":1,"b":"2"}
from_json_strict('[1,"a"]','["INTEGER"]')                             -- Invalid Input Error: Failed to cast value to numerical: "a"
from_json_strict('[null,1]','["INTEGER"]')                            -- [NULL,1]
json_serialize_sql('SELECT 1+1 AS x')     -- {"error":false,"statements":[{"node":{"type":"SELECT_NODE",...}}] }  (raw AST JSON)
json_serialize_sql('SELEC 1')             -- {"error":true,"error_type":"parser","error_message":"syntax error at or near \"SELEC\"","location":"[0,5]","position":"0","error_subtype":"SYNTAX_ERROR"}
json_serialize_sql('SELECT 1', skip_null:=true, skip_empty:=true, skip_default:=true, format:=true)  -- pretty-printed, pruned AST
json_serialize_plan('SELECT 1+1 AS x')    -- {"error":false,"plans":[{"type":"LOGICAL_PROJECTION",...}]}
json_deserialize_sql(json_serialize_sql('SELECT 1+1 AS x'))  -- SELECT (1 + 1) AS x   (roundtrip)
to_json(1) / (DATE '2020-01-01') / ('x') / (true) / (UUID) / (BLOB) / (TIMESTAMP) / (MAP{'a':1}) / ([1,NULL])
-- 1 / "2020-01-01" / "x" / true / "01234567-..." / "A" / "2020-01-01 10:00:00" / {"a":1} / [1,null]
array_to_json([[1,2],[3]])                -- [[1,2],[3]]
row_to_json(1,'a')                        -- Binder Error: row_to_json() takes exactly one argument  (row_to_json(row-expr))
json_group_array(v) over (NULL),(1)       -- [null,1]      (SQL NULL → JSON null)
json_group_object over ('a',1),('a',2)    -- {"a":1,"a":2}  (duplicate keys kept)
json_group_structure(k,v) over ('a',1),('b',[1])   -- NotImplementedException: Cannot combine types INTEGER and INTEGER[] — heterogeneous values fail
```

NULL/empty/malformed rules (exact error text, 2.0.1):

| Input | Result |
|---|---|
| `'{bad'::JSON` | `Conversion Error: Malformed JSON at byte 1 of input: unexpected character.  Input: "{bad"` |
| `json_type/json_extract/json_normalize('{bad',...)` | `Invalid Input Error` (type/extract) or `Conversion Error` (normalize) — same `Malformed JSON at byte 1 ...` message |
| `''::JSON` | `Conversion Error: Malformed JSON at byte 0 of input: input length is 0.  Input: ""` |
| `'{"a":1} x'::JSON` | `Malformed JSON at byte 8 of input: unexpected content after document.` |
| `'  {"a":1}  '::JSON` | OK — leading/trailing whitespace allowed |
| `json(NULL)`-family | SQL NULL propagates everywhere (no error) |
| `json_extract(path '$.[')` | `Binder Error: JSON path error near '.['` |
| `json_extract('{"a":1}','$.b')` | NULL (missing key ≠ error) |

---

## 4. Cast chains (verified)

| Cast | Result / behavior |
|---|---|
| `VARCHAR → JSON` | Parses + validates; malformed → error above. `"{"a":1,"a":2}'::JSON` keeps duplicates; whitespace/key order preserved verbatim |
| `JSON → VARCHAR` | Verbatim round-trip of the parsed text; unicode escapes are **kept escaped** (`é` stays `\u00e9`), `"` stays escaped — VARCHAR output is not re-pretty-printed |
| `JSON → STRUCT(a INTEGER, b VARCHAR)` | Works (`{"a":1,"b":"x"}` → `{a:1,b:x}`); wrong inner type → `Conversion Error: Failed to cast value to numerical: "zz"`; ARRAY value → `Conversion Error: Expected OBJECT, but got ARRAY: [1,2]` |
| `JSON → INTEGER[]` / `MAP(VARCHAR,INTEGER)` | Works (`[1,2,3]` → `[1,2,3]`; object → map) |
| `STRUCT/LIST/MAP/TIMESTAMP/UUID/BLOB/BOOL → JSON` | Works via `::JSON`; NULL → NULL |
| `VARCHAR → JSON` of non-JSON scalar ('x') | `Conversion Error: Malformed JSON at byte 0 of input: unexpected character. Input: "x"` — **`'x'::JSON` is a parse, not a quote**; use `to_json('x')` |
| `JSON → BOOLEAN/DOUBLE` via `('{"a":true}'::JSON -> 'a')::BOOLEAN` | Works (note: parens required — `'a'::BOOLEAN` binds to the literal) |
| `JSON → VARIANT` | Works; `VARIANT → JSON`, `VARIANT → VARCHAR` round-trip exactly |
| `JSON → PARQUET_VARIANT` | **Fails**: `Conversion Error: Object {"a":1} has unknown key "a"` — PARQUET_VARIANT (iceberg variant, STRUCT logical type, `parquet` alias) does not accept arbitrary keys via JSON cast; `VARCHAR → PARQUET_VARIANT` fails too (`can't be cast to the destination type`). Treat as P6/W8 surface, not W5 |
| `JSON → TUPLE` | `duckdb_types()` has TUPLE (lowercase `tuple`), but no probeable cast syntax found; `{'a':1}::TUPLE` → Parser Error. **Unverified** — park with P1 types lane |

JSON type identity: `duckdb_types()` logical row is `JSON, alias-of-VARCHAR (STRING), 16 bytes` —
it is a VARCHAR alias, which is why `->`/`->>` and most functions accept VARCHAR directly.

---

## 5. Arrow operators (parser question answered)

2.0.1 **supports `->` and `->>` natively** (they are *not* in `duckdb_functions()` as catalog
names — `->` is parser syntax, `->>` maps to `json_extract_string`; `->>` is the one operator
name in audit §2.17). Probed behavior:

```sql
'{"a":1}'::JSON -> 'a'        -- 1      (JSON)
'{"a":1}'::JSON ->> 'a'       -- 1      (VARCHAR — JSON null value → SQL NULL: '{"a":null}' ->> 'a' IS NULL)
'{"a":1}' -> 'a'              -- works on plain VARCHAR (implicit cast)
'[1,2,3]'::JSON -> 1          -- 2      (BIGINT index)
'{"a":1}'::JSON -> '$.a'      -- 1      (path string; but '1' (VARCHAR index) on an array → NULL, unlike BIGINT 1)
'{"a":1}'::JSON -> 'b'        -- NULL (JSON), typeof JSON — missing key is NULL not error
'{"a":null}'::JSON -> 'a'     -- "null" (JSON) vs ->> 'a' → NULL
'{"a":{"b":{"c":7}}}'::JSON -> 'a' -> 'b' -> 'c'   -- 7  (chainable)
```

buckdb **needs a parser change** for `->`/`->>` (tokenizer currently rejects both). Sketch:
lex `->` and `->>` as binary ops at precedence just above comparison; lower `->` to
`json_extract(cast_to_json(lhs), path_or_index)` (auto-cast VARCHAR lhs), `->>` to
`json_extract_string(...)`. Overload resolution mirrors §2 (VARCHAR|JSON × VARCHAR|BIGINT).
`->> ` with a `$`-path returns the scalar text; without `$` a key returns raw text of the value.

---

## 6. Canonicalization & ordering rules (verified)

1. **Text is canonical verbatim**: `json()`/`::JSON` preserve key order (document order), duplicate
   keys, whitespace inside values, and number formatting as written (`1.0` stays `1.0`, `1e3`
   becomes `1000.0`, `-0.0` stays, huge ints `12345678901234567890123` stay verbatim; `1e999`
   stays `1e999`, `-1e999` stays, `0.1e-999` → `0.0`).
2. **No normalization on cast** — the JSON type stores the input text; equality is textual
   (`'{"a":1}'::JSON = '{"a" : 1}'::JSON` → **false**).
3. **Number → string** in extract_string/transform uses canonicalized numeric text (`1.50` → `1.5`).
4. **Arrays keep order**; `json_group_array` preserves input row order (unnest([3,1,2]) → [3,1,2]).
   No ORDER BY support inside json_group_array in 2.0.1 (use ordered subquery).
5. **Objects in json_group_object/json_object**: duplicate keys preserved, no sorting.
6. **JSON null vs SQL NULL**: distinct everywhere — `-> 'a'` yields JSON `null` text for a JSON null
   value, SQL NULL for missing keys; `->>` collapses JSON null → SQL NULL.
7. **Unicode**: `\uXXXX` escapes are preserved in JSON text; `json('"é"')` returns the UTF-8 bytes;
   `\u0000` stays as escaped sequence (length counts escaped chars: `length(json('"\u0000"')) = 8`).

---

## 7. DuckDB 2.0 deltas (W5-relevant)

- 10 new names (§1 list). Semantics probed above; the modify family (insert/replace/set/remove)
  uses the same `->`-style path parser as json_extract.
- `json_serialize_sql`/`_plan`/`json_deserialize_sql` are new-generation introspection: serialize
  returns error-object JSON (never throws on bad SQL), deserialize parses back to SQL text.
- `json_execute_serialized_sql` exists as **pragma and table function** — table form executes a
  serialized AST and returns rows (`SELECT * FROM json_execute_serialized_sql(...) → 7` for
  `SELECT 7 AS v`). Scalar use → `Binder Error: ... used as a scalar function ... FROM clause`.
  Owner: W7 (pragma/table), not W5.
- `row_to_json` takes exactly one row argument (arity error message probed).
- PARQUET_VARIANT is a distinct type (STRUCT logical, `parquet` alias) with restrictive casts
  (§4) — W8/P6 territory.
- `read_json` gained `VARIANT`-typed path overload + 2.0 knobs (`case_insensitive_keys`,
  `maximum_depth`, `field_appearance_threshold`, `convert_strings_to_integers`,
  `map_inference_threshold`, `maximum_sample_files`) — P6.

---

## 8. Current buckdb state (probed from repo)

- **Types (P1b, landed)**: `types/types.blood` has `.Json`/`.Variant`/`.ParquetVariant` logical
  variants + names; `types/structured.blood` has VARIANT display (`render_variant`), scalar text
  for casts, and JSON/ParquetVariant cast hooks (line ~771, ~841); `planner/bind_expr.blood`
  binds `"json" => .Json` type alias. Storage/parquet writer maps JSON→ physical type 6.
- **Functions: none.** `functions/` has regex/string_ext/scalar/encoding_ext/eval/aggregate/
  uuid_ext/system_ext/math_ext/datetime — **no `json_ext.blood`**.
- **Parser**: no `->`/`->>` tokens (audit §2.17 confirms; grep shows none).
- **No JSON path engine**, no JSON parser in the engine (bux_backend has a small ad-hoc
  `extract_json_object`, unrelated to the SQL surface).

## 9. Implementation sketch

**New file `functions/json_ext.blood`** (~S–M; estimate 3–5 days incl. golden cases):

1. **Parser layer** (shared, in json_ext or a `json_path.blood` helper): parse JSON text into
   buckdb's existing JSON *value* form — reuse `types/structured.blood`'s variant-style JSON
   document representation (VARIANT is already stored as JSON text; the parser is the same one
   W8 VARIANT needs). Must produce: byte-offset error reporting (`Malformed JSON at byte N of
   input: <reason>.  Input: "..."`) to match oracle error text verbatim, and handle deep nesting
   iteratively (oracle survives 100k depth — no recursion crash → **no rc=101**).
2. **Path engine**: `$`, `.key`, `"quoted key"`, `[i]`, `[*]`, `..key` (recursive), `$`-less
   fallback (§3: `a` ≡ root-relative key, `.a` = no-match, `[0:2]` slices → `Binder Error: JSON
   path error near '[0:2]'`). VARCHAR[] paths → element-wise mapped results. Missing key → NULL.
3. **Scalar registry** in json_ext following the string_ext/scalar_ext pattern: all 35 scalars
   with the VARCHAR/JSON dual overloads (bind via implicit VARCHAR↔JSON cast — types.blood
   already treats JSON as VARCHAR alias). Aggregates `json_group_array/object/structure` are
   **macros** in DuckDB — register them as buckdb macros (`functions/package.blood` macro path)
   rather than native aggregates; NULL-key check for json_group_object must raise
   `json_group_object key cannot be NULL`.
4. **Cast hooks**: extend `types/structured.blood` cast table for JSON→STRUCT/LIST/MAP (route
   through existing structured cast machinery) and STRUCT/LIST/MAP→JSON serialization.
5. **Operators**: parser + planner lowering of `->`/`->>` (§5).
6. **Defer to other lanes**: json_each/json_tree/json_execute_serialized_sql (W7),
   read_json*/read_ndjson* + sniffer + COPY/reader boundary (P6), serialize_sql/plan need P2's
   full AST dump (W5 can register the names returning the error-object shape for unparseable SQL
   and NotImplemented otherwise), PARQUET_VARIANT casts (W8/P6).

Size: **S–M** for the 41 names themselves (~1 day narrow slice for accessors+constructors; +2–4
days for modify/transform/structure family + path engine edge cases), separate P2 dependency for
serialize_sql goldens.

## 10. Engine dependencies & cross-lane items

- **JSON logical type in exec/csv/parquet**: JSON is a VARCHAR alias in DuckDB — CSV writer will
  emit JSON columns as text automatically once the type exists; parquet writer already maps
  `.Json` (storage/parquet_writer.blood line 90); **flag**: DuckDB writes JSON parquet columns
  with logical annotation `JSON` — verify against P6 parquet fixtures.
- **Cross-lane:**
  - **P1**: JSON/VARIANT/PARQUET_VARIANT type completion (TUPLE cast syntax — §4 unverified).
  - **P2**: parser tokens `->`/`->>`; `json_serialize_sql` needs full AST node serialization.
  - **W7**: json_each/json_tree/json_execute_serialized_sql (table/pragma dispatch).
  - **W6**: aggregates consuming JSON (histogram/variant_group_array family; variant_group_array
    is macro `CAST(list(x) AS VARIANT)` — W8 owner, probed 1-arity here, 2-arg forms error).
  - **W8**: VARIANT/PARQUET_VARIANT casts and functions (JSON→PARQUET_VARIANT fails in 2.0.1 —
    do not attempt).
  - **P6**: read_json/read_ndjson* readers + sniffer + COPY INTO JSON/`maximum_object_size`
    knob family (30 named params for read_json, 14 for read_json_objects — see §2 catalog rows);
    read_json auto-detect works on NDJSON fixture (`records=false` returns one JSON object per row).
  - **P3**: vectorized eval of JSON accessors is just VARCHAR text ops — no special vector path.

## 11. Hostile-input checklist (all probed on 2.0.1; requirement: buckdb must produce the same
clean error, exit code 0, **never rc=101/crash**)

- [ ] `'{bad'`, `''`, `'{'`, `'{"a":1} x'`, `'{"a":1}\n{"a":2}'` (NDJSON into ::JSON) → Conversion/InvalidInput `Malformed JSON at byte N ...` with exact byte offset + `Input: "..."` tail
- [ ] Invalid UTF-8 bytes (`\xff\xfe`) → `Malformed JSON at byte 0 ...` (no panic)
- [ ] UTF-8 BOM (`\ufeff{...}`) → error at byte 0 (BOM not stripped)
- [ ] Deep nesting: 2,000 levels OK (length 12001); 100,000 levels OK (`json_type` → OBJECT) — **iterative parser, no stack recursion**
- [ ] Huge payloads: 10 MB string via `json()` and via `::JSON` round-trip OK — no hard size cap in the scalar path (readers' `maximum_object_size` is P6)
- [ ] Huge/edge numbers: `1e999`/`-1e999` preserved as text; `0.1e-999` → `0.0`
- [ ] Unicode: `\u00e9\u4e2d\ud83d\ude00` passthrough; `\u0000` preserved as escape
- [ ] Trailing whitespace OK; leading BOM/zero-width not stripped
- [ ] Duplicate keys, key order preserved (never silently deduped/sorted)
- [ ] JSON null vs missing key distinction in `->`/`->>`/extract_string
- [ ] `json_group_object` NULL key → `Invalid Input Error: json_group_object key cannot be NULL`
- [ ] Bad path syntax (`$.`, `.['`, `[0:2]`) → `Binder Error: JSON path error near '<tail>'`
- [ ] `json_transform` unknown type name → `Catalog Error: Type with name ... does not exist!`
- [ ] Heterogeneous `json_group_structure` values → `NotImplementedException: Cannot combine types ...` (deliberate error, not crash)

## 12. Unverified / open

- `JSON → TUPLE` cast syntax: TUPLE type exists in `duckdb_types()` but no working cast form was
  found (probe returns Parser Errors); needs a follow-up probe or parking with P1.
- Exact full-text of `json_serialize_sql` AST node schema (huge output; only structure + error
  shape captured — full node-type dump needed when P2 lands).
- PARQUET_VARIANT: only the failure modes probed (arbitrary-key JSON rejected); the accepted
  key space (iceberg variant metadata dict) unprobed — W8/P6 scope.
- `json_serialize_plan` `optimize` flag effects not diffed.
- Whether `->`/`->>` appear in the 2.0.1 grammar extension list (`duckdb_grammar_extensions`)
  was not probed.
