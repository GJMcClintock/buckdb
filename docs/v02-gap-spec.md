# v0.2 gap spec: types, grouping sets, COPY, table functions, ALTER DROP

Scope: the 39 assigned failing cases in `tests/cases_v02.py` (types 22, grouping
sets/rollup/cube 9, COPY 4, table functions 3, `ddl_alter_drop_col` 1). The
remaining 41 v0.2 failures are 25 window-function cases and 16 functions-lane
cases (two of those, `fn_agg_list`/`fn_agg_list_filter`, are unlocked by the
LIST work here; `fn_date_add` is unlocked by the INTERVAL parser work).

Ground truth: DuckDB 1.4.0 via
`/home/garrett/workspace/goose/.venv-gt/bin/python` (all outputs below were run
there). Current failures were run against the HEAD binary
(`bloodduck-bin`, 60/140 on `tests/parity_v02.py`). HEAD is commit `dd91974`;
the concurrently edited window/functions files are ignored — all line
references name HEAD functions, not in-flight edits.

Dependency order for implementation:

1. DECIMAL width cap (`type_decimal_arithmetic`) — smallest, isolated.
2. Shared type/value/column foundation + LIST (list cases; then `fn_agg_list*`).
3. STRUCT + MAP (named args/postfix/functions; builds on 2).
4. ENUM + UNION (catalog type registry, `CREATE TYPE`, user type resolution).
5. INTERVAL (parser numeric units, 3-component value, temporal arithmetic).
6. HUGEINT (big integer literals, 128-bit pair value/arithmetic).
7. GROUPING SETS/ROLLUP/CUBE + `GROUPING()` + HAVING.
8. COPY TO CSV/Parquet + options.
9. Table functions `generate_series`/`range`.
10. `ddl_alter_drop_col`: no engine change; test-harness/CLI CSV ambiguity fix.

---

## 1. Exact HEAD surface (what exists today)

`types/types.blood`:

- `LogicalType` (currently `@derive(Copy, Eq)`): `Boolean`, `TinyInt`,
  `SmallInt`, `Integer`, `BigInt`, **`HugeInt`**, `UTinyInt`, `USmallInt`,
  `UInteger`, `UBigInt`, `Float`, `Double`, **`Decimal { width: u8, scale: u8 }`**,
  `Varchar`, `Date`, `Time`, `Timestamp`, **`Interval`**, `Uuid`, `Blob`, `Null`.
  Missing: `List`, `Map`, `Struct`, `Enum`, `Union`.
- `Value` (affine, not Copy): `Null`, `Bool(bool)`, `Int(i64)`, `UInt(u64)`,
  `Double(f64)`, `Decimal { value: i64, scale: u8 }`, `Text(str)`, `Blob(Vec<u8>)`.
  Missing: 128-bit HugeInt value, Interval value, List/Struct/Map/Union values.
  Date/Time/Timestamp (and, nominally, Interval) are typed `Int`; `uses_int_storage`
  currently includes all temporal types.
- `Column` is a flat struct with separate `bools/ints/uints/doubles/texts/blobs`
  vectors plus a validity bitset. No vector can hold nested values.
- `Value.format(v, ty)`, `Value.compare(a,b)`, `Value.sql_eq`, `into_column_value`,
  `Column.push_value/get/slice`, `Catalog` (only `tables`, `views`).
- `resolve_type` (`planner/bind_expr.blood`) knows only built-in type strings and
  `decimal(p,s)`; `parse_type_name` (`parser/parse.blood`) flattens type syntax
  to a lowercase string with no spaces inside `(...)`.

Parser/plan/exec/storage at HEAD:

- Lexer lacks `[` `]` `{` `}` `:` and `:=`; `parse_postfix` only accepts `::`;
  `parse_primary` has no list/struct/map literals; `parse_type_name` loses field
  names for `UNION(i INTEGER, ...)`; `parse_create` accepts TABLE/VIEW only.
- `parse_select` parses only a comma `GROUP BY <expr>` list; no grouping sets,
  rollup, cube. `TableRef::TableFunction` and generic `name(args)` already parse.
- Plan has `Node::Aggregate { input, groups, aggs }` (single grouping set),
  `Node::Values`, `Node::SetOp`, `ExprKind::Func/Cast/...`. No COPY statement,
  no table-function node, no unnest node.
- `bind_from` `.TableFunction` only handles `read_csv('const path')` and
  `read_parquet('const path')`; anything else is
  `Catalog Error: Table Function with name X does not exist`.
- `functions/scalar.blood` `scalar_exists` / `scalar_return_type` and
  `functions/eval.blood` `eval_scalar_typed` dispatch have no list/map/struct/
  enum/union functions; `len`, `list_extract`, `list_contains`,
  `cardinality`, `map_extract`, `map_keys`, `map_values`, `struct_extract`,
  `struct_pack`, `map`, `enum_range`, `union_value`, `grouping`, `unnest` are absent.
- `storage/storage.blood` exposes `read_csv`, `read_parquet`,
  `parquet_schema`, `write_csv`, `write_parquet`; both writers exist but are
  not reachable from SQL (no COPY). `csv_write` always writes a header.

---

## 2. Shared type/value/column changes (all composite work)

### 2.1 `LogicalType` and `Value` (`types/types.blood`)

Add variants:

```blood
List(Box<LogicalType>)
Map(Box<LogicalType>, Box<LogicalType>)   // key, value
Struct(Vec<Field>)                        // Field { name, ty } in declaration order
Enum { name: str, labels: Vec<str> }
Union(Vec<Field>)                         // member name + member type, tag = index
```

`LogicalType` must drop `@derive(Copy, Eq)` and keep `@derive(Eq)` (structural
`.clone()` is built-in in Blood). This is the one cross-cutting mechanical
change: ~216 `LogicalType` mention sites in HEAD pass it by value; every
move site needs `.clone()` (compiler-guided; do it as a single types-lane
commit before the feature lanes consume the new variants). Do not try to keep
`Copy` with a global type table: lists/structs/enums carry owned labels/fields
and `Value.format(v, ty)` must work without a catalog.

Add `Value` variants:

```blood
HugeInt { hi: i64, lo: u64 }              // two's-complement signed 128-bit
Interval { months: i32, days: i32, micros: i64 }
List(Vec<Value>)
Struct(Vec<Value>)                        // positional, matches LogicalType.Struct
Map(Vec<(Value, Value)>)                  // insertion order; unique, non-NULL keys
Union { tag: u32, value: Box<Value> }     // tag indexes LogicalType.Union fields
```

Enums stay `Value.Int(index)` (0-based declaration index); `LogicalType.Enum`
holds labels for formatting/casting, so no `Value.Enum` is needed. Add
`Column.vals: Vec<Value>` for `List/Struct/Map/Union/Interval/HugeInt`
(`uses_nested_storage`), keep `ints` for signed ints/decimal/temporal/Enum;
update `Column.new/push_null/push_value/get/slice` and `push_typed` fallback.
`LogicalType.uses_int_storage` should exclude `Interval` and `HugeInt`, include
`Enum` (index stored in ints).

`LogicalType.name()` must produce DuckDB `typeof` text exactly:

- `List(e)` → `e.name() ++ "[]"`; `List(Null)` → `"\"NULL\"[]"`
  (`SELECT typeof([])` = `"NULL"[]`; normal `Null.name()` stays `NULL` for
  existing errors/tests).
- `Map(k,v)` → `MAP(VARCHAR, INTEGER)` (comma + space).
- `Struct` → `STRUCT(k VARCHAR, n INTEGER)`; `Enum` → `ENUM('sad', 'ok', 'happy')`
  (labels in single quotes, comma+space); `Union` → `UNION(i INTEGER, s VARCHAR)`.

`Value.format(v, ty)` additions (verified display):

- `List`: `[1, 2, 3]`, `[1, NULL]`, empty `[]`.
- `Struct`: `{'a': 1, 'b': x}` (string fields unquoted in display); `Map`:
  `{a=1, b=2}`.
- `Enum`: index → label; `Union`: member value formatted with the tagged
  member type; `HugeInt`: decimal string; `Interval`: `2 days 03:00:00`,
  `-1 day 02:00:00`, `1 month 2 days 03:04:05`, pure time `01:30:00`.
- Note: parity compares CSV cells to Python `str()` of DuckDB values; numeric
  list values (`[1]`, `[]`, `[1, 2, 3]`) match DuckDB display exactly. For
  text containers DuckDB CLI prints unquoted elements while Python `str()` adds
  quotes; no golden case selects a string-containing container whole.

Equality/comparison helpers (in `types/types.blood`; exec delegates):

- Top-level `=` still returns NULL if either side is NULL. For non-NULL compound
  values use `nested_eq`: NULL vs NULL is true, NULL vs non-NULL false, else
  recurse. Verified: `[1,NULL] = [1,NULL]` → true; `{'a':NULL} = {'a':NULL}` →
  true; `MAP{'a':NULL} = MAP{'a':NULL}` → true; `{'a':NULL} = {'a':1}` → false.
- List/Struct compare lexicographically/field-wise; Map equality is
  **order-sensitive** (verified `MAP {'a':1,'b':2} = MAP {'b':2,'a':1}` →
  false); Map compare compares pair sequence. `Value.Interval` compares by
  `(months*30 + days)*86_400_000_000 + micros`. `HugeInt` compares signed
  `(hi, lo)`; Union compares tag then value. `Value.as_f64` gains HugeInt /
  Interval (micros total); `Value.as_i64` only if it fits i64.
- `into_column_value` handles each new type recursively (List coerces elements
  to elem type; Struct positions to field types; Map keys/values, rejecting
  duplicate/NULL keys with `InvalidInput`; Enum text label → index; Union
  scalar cast chooses member by source type; HugeInt numeric casts with range
  check; Interval text never reaches here — cast layer parses it).
- `Catalog` gains `enums: Vec<EnumType>` (`EnumType { name: str, labels: Vec<str> }`)
  plus `add_enum/find_enum`; `Catalog.new()` initializes it.
  `resolve_type` gains a catalog-aware entry (keep the old built-in wrapper if
  callers need it) so `::mood`, `CAST(... AS mood)`, column types and
  `CREATE TABLE` resolve user enum names; unknown name keeps
  `Catalog Error: Type with name X does not exist`.

### 2.2 Parser type names / AST additions

- Keep `parse_type_name` output for `decimal(10,2)` unchanged (existing parser
  test asserts `"decimal(10,2)"`). Special-case `union(...)`/`struct(...)`/
  `map(...)` to retain spaces between tokens (`union(i integer, s varchar)`),
  or add a structured type-name arm; the flat no-space form caused current
  `type_union_basic` error `Type with name union(iinteger,svarchar) does not exist`.
  Optionally accept `type[]` list suffix in `parse_type_name` (needed only for
  explicit list casts, not golden).
- AST additions: `Literal.BigInt(str)` (integer token beyond i64, see §3.8);
  `Expr.List(Vec<Expr>)`, `Expr.Index { base: Box<Expr>, index: Box<Expr> }`,
  `Expr.Field { base: Box<Expr>, name: str }` (or desugar `.a` to
  `struct_extract(base,'a')`), `Expr.NamedArg { name: str, value: Box<Expr> }`
  usable inside `Expr.Func.args`, and `Expr.StructLiteral`/map literal can be
  desugared to `Func` nodes (`__struct_pack`, `map`) by the parser; an explicit
  AST variant is also fine. Add `Stmt.CreateType { name, labels }`,
  `Stmt.Copy` (§5), `Stmt.GroupingSets` is not a statement: extend `Select`
  with `grouping_sets: Vec<Vec<Expr>>` (empty = ordinary `group_by`) or a
  `GroupBy` enum; see §4.

---

## 3. Area A — types

### 3.1 DECIMAL arithmetic (`type_decimal_arithmetic`)

| case | exact SQL | DuckDB 1.4.0 output | current failure (HEAD) | packages / functions | minimal design |
|---|---|---|---|---|---|
| `type_decimal_arithmetic` | `SELECT CAST(1.5 AS DECIMAL(10,1)) + CAST(2.5 AS DECIMAL(10,1)) AS add, CAST(2.1 AS DECIMAL(10,1)) * CAST(3.2 AS DECIMAL(10,1)) AS mul, typeof(CAST(2.1 AS DECIMAL(10,1)) * CAST(3.2 AS DECIMAL(10,1))) AS ty, 10.00::DECIMAL(10,2) / 4 AS div, typeof(10.00::DECIMAL(10,2) / 4) AS divty` | `4.0, 6.72, DECIMAL(18,2), 2.5, DOUBLE` | row mismatch: `4.0, 6.720000000000001, DOUBLE, 2.5, DOUBLE`; `planner/bind_expr.blood decimal_arith_type` falls back to `Double` when `wa+wb=20 > 18` | planner (`bind_expr`), types constants | cap result widths at 18 when both operand widths <= 18 instead of falling to Double: `Mul` width `min(wa+wb,18)` when `wa,wb<=18` (38-wide inputs unsupported already), scale `sa+sb`; `Add/Sub` width `min(max(ida,idb)+max(sa,sb)+1,18)` (DuckDB caps `18,1+18,1` to `DECIMAL(18,1)`); `Mod` width `min(max(ida,idb)+max(sa,sb),18)`. `Div` is always `DOUBLE` (existing). Keep existing overflow/width check in exec (`check_decimal_width`) and exact `imul`. |

Verified DuckDB width rules (column probes): for widths <=18, `(10,1)*(10,1)`→`(18,2)`,
`(9,1)*(9,1)`→`(18,2)`, `(18,2)*(18,2)`→`(18,4)`; when an operand width >18 (unsupported
in bloodduck because `resolve_type` rejects >18) results use 38. `add/sub` cap at 18
(`(10,1)+(10,1)`→`(11,1)`, `(18,1)+(18,1)`→`(18,1)`). `decimal//decimal` and `/`
are DOUBLE; `%` returns decimal `(max int digits + max scale, max scale)` capped 18.

### 3.2 LIST (`type_list_*`)

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `type_list_literal` | `SELECT [1,2,3] AS l, list_value(1,2,3) AS lv, len([1,2,3]) AS n, [1,2,3][2] AS second, typeof([1,2,3]) AS ty, typeof(['a','b']) AS tys` | `[1, 2, 3], [1, 2, 3], 3, 2, INTEGER[], VARCHAR[]` | Parser Error byte 7 unexpected char (`[`) | parser, planner, types, functions, exec | §3.2a |
| `type_list_indexing` | `SELECT [10,20,30][1] AS first, [10,20,30][3] AS third, list_extract([10,20,30], -1) AS neg, list_extract([10,20,30], 4) AS oob, len([10,20,30]) AS n` | `10, 30, 30, NULL, 3` | Parser Error byte 7 unexpected char (`[`) | same | §3.2a |
| `type_list_functions` | `SELECT len(['a','b']) AS l, list_extract(['a','b','c'], 2) AS e, list_contains(['a','b'], 'b') AS c1, list_contains(['a','b'], 'z') AS c2, list_contains([1,2,3], 2) AS c3` | `2, b, true, false, true` | Parser Error byte 11 unexpected char (`[`) | same | §3.2a |
| `type_list_null_handling` | `SELECT list_contains([1,2], NULL) AS c1, list_contains([1,NULL], NULL) AS c2, len([1,NULL,3]) AS n, list_extract([1,2,3], 0) AS z` | `NULL, NULL, 3, NULL` | Parser Error byte 21 unexpected char (`[`) | functions, types | §3.2a |
| `type_list_unnest` | `SELECT unnest([3,1,2]) AS u ORDER BY u` | rows `1`, `2`, `3` | Parser Error byte 14 unexpected char (`[`) | parser, planner, exec | §3.2b |

**§3.2a LIST mechanism.** Parser: add `[` `]` to lexer punctuation;
`parse_primary` on `[` parses comma-separated expressions until `]` into
`Expr.List`; `list_value(a,b,...)` can bind to the same mechanism. Add `[` to
`parse_postfix`: `base[index]` → `Expr.Index`. `list_extract` is a normal scalar
call. Binder: list literal/list_value unifies element types with
`coerce_unify` (left fold, starting from first non-Null; all NULL → `List(Null)`;
`[1,2.5]` → `List(Decimal(11,1))` as DuckDB types `DECIMAL(11,1)[]`), wraps each
element in `to_cast` to the element type, and emits `Func { name: "__list", args }`
or a plan `List` variant; index expression lowers to `Func "list_extract"` with
return type element type. `len` joins `scalar_exists` as alias of `length` for
lists (`scalar_return_type`: `.List(_) -> .BigInt`; string still BigInt).
`list_extract` return type elem; `list_contains` Boolean. Functions/eval:
`__list`/`list_value` must be excluded from generic `null_special` NULL
propagation (NULL elements are preserved); `list_extract(list, idx)`: 1-based,
negative counts from end (`-1` last, `-3` first), index 0 / out-of-range /
NULL list / NULL index → NULL; `len(list)` = element count (NULL list → NULL);
`list_contains(list, needle)`: NULL needle → NULL even if the list contains
NULL, NULL list → NULL, else SQL-equality scan ignoring NULL elements (verified
`list_contains([NULL],1)` false). Exec `Value.List` plus Column nested storage
and `Value.format`; `run_project` already pushes evaluated values through
`Column.push_value`. Add `List` to `LogicalType.unify`/`unify_types` recursively
(List+Null → List; List+List → unify elems). Edge: empty `[]` prints `[]`,
typeof `"NULL"[]`; list equality is null-safe (§2.1); `[1,2] < [1,3]` true.

**§3.2b unnest.** Golden shape is a lone top-level select item
`unnest(list_expr)`. Minimal: in `bind_select` non-aggregate path, detect a
single item whose AST is `Func("unnest",[arg])`; bind arg, require type
`List(elem)`, build `Node::Unnest { input: cur_where, list: arg_expr }` with
schema `[Field(alias_or_"unnest", elem)]`, and continue ordering/projection over
its one column. Exec `run_rel .Unnest`: for each input row evaluate list; NULL
list or empty list emits 0 rows (verified `unnest(NULL::INTEGER[])` and empty
list → no rows); otherwise emit one row per element (NULL elements preserved).
`SELECT unnest([1,2]) AS u, unnest([3,4]) AS v` zips elementwise in DuckDB but
is not golden; document as `NotImplemented` for multiple unnest items rather
than silently wrong. `unnest` in WHERE/FROM is out of scope.

### 3.3 STRUCT (`type_struct_*`)

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `type_struct_fields` | `SELECT {'a': 1, 'b': 'x'}.a AS fa, struct_extract({'a': 1, 'b': 'x'}, 'b') AS fb, struct_pack(k := 'v').k AS fk` | `1, x, v` | Parser Error byte 7 unexpected char (`{`) | parser, planner, types, functions, exec | §3.3a |
| `type_struct_pack` | `SELECT struct_pack(a := 1, b := 'x').a AS a, struct_pack(a := 1, b := 'x').b AS b, typeof(struct_pack(k := 'v', n := 2)) AS ty` | `1, x, STRUCT(k VARCHAR, n INTEGER)` | Parser Error byte 21 unexpected char (`:`/`:=`) | parser, planner, exec/types | §3.3a |
| `type_struct_equality` | `SELECT {'a': 1} = {'a': 1} AS e1, {'a': 1} = {'a': 2} AS e2, {'a': 1, 'b': 2} = {'a': 1, 'b': 2} AS e3` | `true, false, true` | Parser Error byte 7 unexpected char (`{`) | parser, planner, types | §3.3a |

**§3.3a STRUCT mechanism.** Lexer adds `{` `}` `:` `:=`. Parser:
`{'a': 1, 'b': 'x'}` → `struct_pack` named args (field names are identifiers/
strings; preserve order; duplicate names → Binder error `Duplicate struct entry
name "a"`); `struct_pack(k := expr, ...)` empty args → InvalidInput `Can't pack
nothing into a struct`; `parse_postfix` `.ident` on an arbitrary primary →
Plan `Func "struct_extract"(base, Literal.Text("field"))` (existing qualified
column parsing stays in `parse_primary`). Binder: `__struct_pack`/`struct_pack`
unifies nothing across fields (each field keeps its argument's own type), builds
`LogicalType.Struct([Field(name, ty)])`, emits args alternating name/value or
a dedicated plan node; `struct_extract` resolves the field by name at bind time
against the first argument's `.Struct` type, fails with `Binder Error: Could not
find key "z" in struct` if absent, returns that field's type. Exec/functions:
`__struct_pack` constructs `Value.Struct(values)` (NULL values allowed); field
extraction indexes the vector (base NULL → NULL). Equality: `Value.sql_eq` uses
`nested_eq` per field; different arity/types compare false when evaluated (see
§2 edge; DuckDB `{'a':1}={'b':1}` and `{'a':1}={'a':1,'b':2}` both false).
`null_special` must include struct_pack so NULL fields survive.

### 3.4 MAP (`type_map_*`)

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `type_map_basic` | `SELECT MAP {'a': 1, 'b': 2}['a'] AS va, map_extract(MAP {'a': 1}, 'a') AS ex, cardinality(MAP {'a': 1, 'b': 2}) AS n, map_extract(MAP {'a': 1}, 'z') AS missing` | `1, [1], 2, []` | Parser Error byte 11 unexpected char (`{`) | parser, planner, types, functions, exec | §3.4a |
| `type_map_functions` | `SELECT list_extract(map_keys(MAP {'a': 1, 'b': 2}), 1) AS k1, list_extract(map_values(MAP {'a': 1, 'b': 2}), 2) AS v2, map(['a','b'], [1,2]) = MAP {'a': 1, 'b': 2} AS eq, map(['x'], [7])['x'] AS vx` | `a, 2, true, 7` | Parser Error byte 33 unexpected char (`{`) | same | §3.4a |
| `type_map_typeof` | `SELECT typeof(MAP {'a': 1}) AS t1, typeof(map(['a'], [1])) AS t2, typeof(map_keys(MAP {'a': 1})) AS t3` | `MAP(VARCHAR, INTEGER), MAP(VARCHAR, INTEGER), VARCHAR[]` | Parser Error byte 18 unexpected char (`{`) | parser, planner/types | §3.4a |

**§3.4a MAP mechanism.** Parser: when keyword `map` is followed by `{` (not
`(`), parse `{ key: value, ... }` into `map( [keys...], [values...] )`
desugared AST (empty map allowed); `map(keys_list, values_list)` is a scalar
call; `map[key]` is `Expr.Index` whose base type is Map. Binder: map literal
element exprs unify key and value types separately with `coerce_unify`;
`map(k,v)` requires both args `.List`, returns
`LogicalType.Map(elem(k), elem(v))`; `map_extract(map,key)` returns
`List(value_ty)`; **map subscript** lowers to a distinct internal
`__map_get(map,key)` returning `value_ty` (missing key → NULL), while
`map_extract` returns a list (`[1]`, missing → `[]`); `cardinality(map)` returns
`UBIGINT` (verified; `Value.UInt`); `map_keys` → `List(key_ty)`; `map_values` →
`List(value_ty)`. Exec/functions constructors: reject NULL keys (`InvalidInput:
Map keys can not be NULL.`), duplicate keys (`Map keys must be unique.`), and
`map` with mismatched list lengths (`The map key list does not align with the map
value list.`). Values may be NULL; missing subscript NULL. Equality is ordered
pair sequence with null-safe values (`nested_eq`), so order matters. Types
unify Map+Map recursively; Null coerces to Map. Column nested storage and
`Value.format` (`{a=1, b=2}`).

### 3.5 ENUM (`type_enum_*`)

| case | exact SQL | setup | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|---|
| `type_enum_basic` | `SELECT 'ok'::mood AS m, CAST('sad'::mood AS VARCHAR) AS s, 'ok'::mood = 'ok'::mood AS eq, typeof('ok'::mood) AS ty` | `CREATE TYPE mood AS ENUM ('sad', 'ok', 'happy')` | `ok, sad, true, ENUM('sad', 'ok', 'happy')` | Parser Error byte 7 near `type` expected `table` (`parse_create`) | parser, types, planner, exec | §3.5a |
| `type_enum_ordering` | `SELECT 'sad'::mood < 'ok'::mood AS lt, 'happy'::mood > 'ok'::mood AS gt, 'ok'::mood = 'sad'::mood AS eq` | same | `true, true, false` | Parser Error byte 7 near `type` expected `table` | same | §3.5a |
| `type_enum_range` | `SELECT list_extract(enum_range(NULL::mood), 1) AS first, list_extract(enum_range(NULL::mood), 3) AS last, len(enum_range(NULL::mood)) AS n` | same | `sad, happy, 3` | Parser Error byte 7 near `type` expected `table` | parser, planner, functions/types | §3.5a |

**§3.5a ENUM mechanism.** Parser: `CREATE TYPE <name> AS ENUM ('a','b',...)`
statement (AST `Stmt.CreateType`/plan `Statement.CreateType`); labels preserved
in declaration order. Planner `resolve_type` catalog lookup returns
`LogicalType.Enum { name, labels }` for `mood`; `CAST`/`::` to enum binds target
type. Exec `CREATE TYPE` inserts into `Catalog.enums`, duplicate name errors
`Catalog Error: Type with name "mood" already exists!`; Drop type not needed.
Values are `Value.Int(index)` with enum indexing; ordering/equality/grouping
compare index (declaration order sad<ok<happy); `Value.format(Int(i), Enum)`
prints labels[i]; cast enum→Varchar formats label; cast Varchar→enum finds label
else `Conversion Error: Could not convert string '...' to UINT8` (or at minimum
a `.Conversion` error; golden only valid labels); cast enum to enum same type is
clone. Comparing enum to Varchar unifies to enum (cast text side), verified
`'sad'::mood = 'sad'` true. `enum_range(arg)` returns
`List(Varchar)` of all labels in order for both `NULL::mood` and a valid enum
value (1-arg only; DuckDB 1.4 rejects 2-arg enum_range: Binder error). It must
be in `null_special` so NULL input still returns labels; eval needs the
`LogicalType.Enum` from `arg_types[0]` to get labels. `typeof` uses
`Enum.name()`.

### 3.6 UNION (`type_union_*`)

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `type_union_basic` | `SELECT 42::UNION(i INTEGER, s VARCHAR) AS v, typeof(42::UNION(i INTEGER, s VARCHAR)) AS ty` | `42, UNION(i INTEGER, s VARCHAR)` | Catalog Error: `Type with name union(iinteger,svarchar) does not exist` (`parse_type_name` flattened type); `resolve_type` has no union | parser, planner, types, exec | §3.6a |
| `type_union_equality` | `SELECT 1::UNION(i INTEGER, s VARCHAR) = 1::UNION(i INTEGER, s VARCHAR) AS eq1, 1::UNION(i INTEGER, s VARCHAR) = 2::UNION(i INTEGER, s VARCHAR) AS eq2, union_value(s := 'hi')::UNION(i INTEGER, s VARCHAR) = 'hi'::UNION(i INTEGER, s VARCHAR) AS eq3` | `true, false, true` | Parser Error byte 165 unexpected char (`:` in `:=`), then union type/function gaps | parser, planner, types, functions, exec | §3.6a |

**§3.6a UNION mechanism.** Parser: `parse_type_name` preserves
`union(i integer, s varchar)` fields/order (see §2.2); `union_value(s := 'hi')`
uses named-arg support (`:=` token, `Expr.NamedArg`). Planner `resolve_type`
parses `union(` fields into `LogicalType.Union(Vec<Field>)` (member names as
written/lowercased; member types resolved recursively); `union_value` with one
named arg returns `Union([(name, value_ty)])` (DuckDB `typeof(union_value(s :=
'hi'))` = `UNION(s VARCHAR)`), plan `Func "__union_value"` with tag/name +
value. Exec: cast scalar → Union picks the first member whose type matches the
source type/coercion (`42` INTEGER → `i`, `'hi'` VARCHAR → `s`), producing
`Value.Union { tag, value }`; cast Union→Union remaps by member name (find
source tag's field name in target fields, cast value to target field type;
`union_value(s:='hi')::UNION(i,s)` keeps `s`); NULL cast stays NULL.
`Value.format(Union)` prints the member value (`42`, `hi`); equality compares
tag and nested value (`42` union vs `'42'` union false; `1 union` vs `1` scalar
true via scalar cast). `unify` Union+same-Union returns it; Union+Null → Union.
`union_tag`/`union_extract` are optional future functions (DuckDB returns
ENUM tag/selected field).

### 3.7 INTERVAL (`type_interval_*`)

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `type_interval_date_add` | `SELECT DATE '2020-01-01' + INTERVAL 1 DAY AS a, DATE '2020-01-31' + INTERVAL 1 MONTH AS b, DATE '2020-03-31' - INTERVAL 1 MONTH AS c, DATE '2020-01-01' + 1 AS d` | `2020-01-02 00:00:00, 2020-02-29 00:00:00, 2020-02-29 00:00:00, 2020-01-02` | Parser Error byte 36 near `1` (`INTERVAL 1 DAY` unsupported; only `INTERVAL '...'`) | parser, planner, types, exec, functions | §3.7a |
| `type_interval_timestamp_sub` | `SELECT TIMESTAMP '2020-01-01 12:00:00' - INTERVAL '2 hours' AS a, TIMESTAMP '2020-01-01 00:00:00' + INTERVAL '1 hour 30 minutes' AS b, TIMESTAMP '2020-01-01 00:00:00' + INTERVAL 90 MINUTE AS c` | `2020-01-01 10:00:00, 2020-01-01 01:30:00, 2020-01-01 01:30:00` | Parser Error byte 178 near `90` (quoted intervals parse; numeric-unit `INTERVAL 90 MINUTE` does not) | same | §3.7a |
| `type_interval_compare_and_typeof` | `SELECT INTERVAL '1 day 2 hours' = INTERVAL '26 hours' AS e1, TIMESTAMP '2020-01-01 00:00:00' + INTERVAL 1 DAY = TIMESTAMP '2020-01-02 00:00:00' AS e2, DATE '2020-01-01' - DATE '2019-12-25' = 7 AS e3, typeof(INTERVAL '1 day' + INTERVAL '2 hours') AS t1, CAST(INTERVAL '2 days 3 hours' AS VARCHAR) AS s, typeof(DATE '2020-01-01') AS t2, typeof(TIMESTAMP '2020-01-01 00:00:00') AS t3` | `true, true, true, INTERVAL, 2 days 03:00:00, DATE, TIMESTAMP` | Parser Error byte 104 near `1` (`INTERVAL 1 DAY`); then planner/exec lack interval add/eq/cast | parser, planner, types, exec | §3.7a |

**§3.7a INTERVAL mechanism.** Value: `Value.Interval { months: i32, days: i32,
micros: i64 }` (needed because months are calendar months; `2020-01-31 + 1
month = 2020-02-29` vs `+ 30 days = 2020-03-01`, verified). Parser:
`INTERVAL 'text'` already desugars to `Cast(Literal.Text, "interval")`; add
unquoted units: after word `interval`, if next token is not a string, parse
optional sign, number (`Number`/`NumberF`), unit word
(`day(s)/hour(s)/minute(s)/second(s)/month(s)/year(s)/week(s)/millisecond(s)/
microsecond(s)`) and desugar to `Cast(Literal.Text("<num> <unit>"), "interval")`.
Keep current quoted-string path unchanged (`INTERVAL '1 day 2 hours'`).
Cast/parse (`exec/exec.blood cast_value_from` or `types` helper): parse string
into components (support `N unit`, plural, decimals e.g. `1.5 hours` →
1h30m, multiple fields `1 day 2 hours`, `90 minute`); reject empty/`'0'` with
`Conversion Error: Could not convert string '0' to INTERVAL`. Typed literal
`DATE '...'` / `TIMESTAMP '...'` remain casts to Date/Timestamp.
`Value.format(Interval)`/cast to Varchar: `months` as `N month(s)`, `days` as
`N day(s)`, then `HH:MM:SS[.ffffff]` if time part nonzero; verified
`2 days 03:00:00`, `-1 day 02:00:00`, `1 month 2 days 03:04:05`, `01:30:00`.
Comparison: total micros = `(months*30 + days)*86_400_000_000 + micros`; so
`INTERVAL '1 month' = INTERVAL '30 days'` true, `< '31 days'` true,
`'1 day 2 hours' = '26 hours'` true, `'1 day' = '24 hours'` true. Planner
`make_binary`/`unify_types` additions: Date/Timestamp ± Interval → Timestamp
(DuckDB returns TIMESTAMP even for DATE+INTERVAL, verified); Date + integer
stays Date; Date−Date → BigInt (exists); Timestamp−Timestamp, Timestamp−Date,
Date−Timestamp → Interval (remove HEAD `NotImplemented` guard at
`bind_expr_in` ~line 1002); Interval±Interval → Interval; Interval*int / int
→ Interval; comparisons/equality unify to Interval. Exec eval_arith: implement
interval component add/sub (calendar month add clamps day to target month's last
day), timestamp/date + interval (months calendar first, then days/micros,
DATE promoted to midnight timestamp), timestamp differences → Interval micros
(or days when whole? DuckDB `TIMESTAMP 2020-01-02 - 2020-01-01` displays 1 day;
producing `{months:0, days: diff_days, micros: remainder}` formats identically),
interval scalar multiply/divide. Keep `DATE + 1` path returning Date.
`typeof` already prints INTERVAL from LogicalType.name.

### 3.8 HUGEINT (`type_hugeint_bounds`, `type_hugeint_division`)

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `type_hugeint_bounds` | `SELECT 170141183460469231731687303715884105727::HUGEINT AS mx, -170141183460469231731687303715884105727::HUGEINT AS mn, typeof(1::HUGEINT) AS ty` | `170141183460469231731687303715884105727, -170141183460469231731687303715884105727, HUGEINT` | Conversion Error: `Type DOUBLE with value 1.7014118346046923e38 can't be cast ... destination HUGEINT` — `parse_number` overflows i64 → Float; `resolve/cast` has no 128-bit value | parser, planner, types, exec | §3.8a |
| `type_hugeint_division` | `SELECT 5::HUGEINT / 2 AS fdiv, 5::HUGEINT // 2 AS idiv, typeof(5::HUGEINT / 2) AS ty1, typeof(5::HUGEINT // 2) AS ty2, 100000000000000000000::HUGEINT > 99999999999999999999::HUGEINT AS gt` | `2.5, 2, DOUBLE, HUGEINT, true` | Conversion Error: `Type DOUBLE with value 1e20 can't be cast ... HUGEINT` (literal >i64 parsed as Float) | parser, planner, types, exec | §3.8a |

(`type_hugeint_arithmetic` already passes on HEAD because its values fit i64; it is
a regression gate after adding 128-bit storage/ops. `type_hugeint_bounds` max/min
and `type_hugeint_division` big literals are the actual gaps.)

**§3.8a HUGEINT mechanism.** Blood has no built-in 128-bit integer (checked
docs/std; only i8–i64/u8–u64), so store `Value.HugeInt { hi: i64, lo: u64 }`
(two's-complement i128) and implement helpers in `types/types.blood`:
parse decimal text (sign, overflow bounds `−2^127 .. 2^127−1`), format decimal,
add/sub/mul with checked overflow, signed compare, truncating div/mod, to_f64
(for `/`, cast DOUBLE), to/from i64/u64. Parser: `Literal.BigInt(str)` for a
`Number` token that fails `parse_i64` and has no `.`/`e` exponent (keep
`Literal.Float` for NumberF/exponent); planner `literal_expr` parses BigInt text
into `Value.HugeInt` with type `.HugeInt` (if > i128 max: DuckDB types it
UHUGEINT; out of scope — emit a clean Conversion error for cast or fall back to
Double only if later needed). Planner/resolve already maps `"hugeint"` →
`.HugeInt`; `rank=5` exists. Column: `HugeInt` uses nested storage (not i64
`ints`), `Column.get` returns Value.HugeInt; `into_column_value` converts
Int/UInt/decimal/Double/Text → HugeInt with range checks (cast text via new
parser; cast out-of-range `170...728::HUGEINT` errors Conversion like DuckDB).
Exec `eval_arith`: when result type is `.HugeInt` and values are
Int/HugeInt, use 128-bit helpers for Add/Sub/Mul/IntDiv/Mod; `Div` stays
`DOUBLE` (existing `make_binary .Div` returns Double; `as_f64` needed for
HugeInt); `IntDiv`/`Mod` with HugeInt return `.HugeInt` (probe `typeof(5::HUGEINT
// 2)` = HUGEINT, `%` HUGEINT; `/0` → DOUBLE inf, `//0`/`%0` → NULL). Overflow
errors: `OutOfRange: Overflow in addition of INT128 (a + b)!` (DuckDB says
INT128; existing helpers say HUGEINT — align or keep OutOfRange). Comparisons
exact signed; `Value.format` decimal; `Column`/`append_key` handled. Default
`Column.new(.HugeInt)` and projection outputs need the nested path.

---

## 4. GROUPING SETS / ROLLUP / CUBE

| case | exact SQL | DuckDB output rows | current failure | packages | design |
|---|---|---|---|---|---|
| `grouping_sets_all` | `SELECT a, b, sum(v) AS s, grouping(a) AS ga, grouping(b) AS gb FROM s GROUP BY GROUPING SETS ((a,b),(a),(b),()) ORDER BY a NULLS LAST, b NULLS LAST, ga, gb, s` | 12 rows: `(x,p,1,0,0) (x,q,2,0,0) (x,NULL,5,0,0) (x,NULL,8,0,1) (y,p,3,0,0) (y,NULL,3,0,1) (NULL,p,4,1,0) (NULL,q,4,0,0) (NULL,q,6,1,0) (NULL,NULL,4,0,1) (NULL,NULL,5,1,0) (NULL,NULL,15,1,1)` | Parser Error byte 221 near `sets` (`parse_select` does not parse GROUPING SETS) | parser, planner, exec | §4a |
| `grouping_sets_subset` | `SELECT a, b, sum(v) AS s, grouping(a) AS ga, grouping(b) AS gb FROM s GROUP BY GROUPING SETS ((a),(b)) ORDER BY a NULLS LAST, b NULLS LAST, ga, gb, s` | 6 rows: `(x,NULL,8,0,1) (y,NULL,3,0,1) (NULL,p,4,1,0) (NULL,q,6,1,0) (NULL,NULL,4,0,1) (NULL,NULL,5,1,0)` | Parser Error byte 221 near `sets` | parser, planner, exec | §4a |
| `grouping_sets_single` | `SELECT a, b, sum(v) AS s FROM s GROUP BY GROUPING SETS ((a, b)) ORDER BY a NULLS LAST, b NULLS LAST` | `(x,p,1) (x,q,2) (x,NULL,5) (y,p,3) (NULL,q,4)` | Parser Error byte 183 near `sets` | parser, planner, exec | §4a |
| `grouping_sets_grand_total` | `SELECT sum(v) AS s, count(*) AS n FROM s GROUP BY GROUPING SETS (())` | `(15,5)` | Parser Error byte 192 near `sets` | parser, planner, exec | §4a |
| `grouping_sets_grouping_bitmask` | `SELECT a, b, grouping(a, b) AS g FROM s GROUP BY GROUPING SETS ((a),(b),()) ORDER BY a NULLS LAST, b NULLS LAST, g` | 7 rows: `(x,NULL,1) (y,NULL,1) (NULL,p,2) (NULL,q,2) (NULL,NULL,1) (NULL,NULL,2) (NULL,NULL,3)` | Parser Error byte 191 near `sets` | parser, planner, exec | §4a |
| `rollup_two` | `SELECT a, b, sum(v) AS s, grouping(a) AS ga, grouping(b) AS gb FROM s GROUP BY ROLLUP (a, b) ORDER BY a NULLS LAST, b NULLS LAST, ga, gb, s` | 9 rows: `(x,p,1,0,0) (x,q,2,0,0) (x,NULL,5,0,0) (x,NULL,8,0,1) (y,p,3,0,0) (y,NULL,3,0,1) (NULL,q,4,0,0) (NULL,NULL,4,0,1) (NULL,NULL,15,1,1)` | Catalog Error: Scalar Function `rollup` does not exist (parsed as normal GROUP BY `rollup(a,b)`) | parser, planner, exec | §4a |
| `cube_two` | `SELECT a, b, sum(v) AS s, grouping(a) AS ga, grouping(b) AS gb FROM s GROUP BY CUBE (a, b) ORDER BY a NULLS LAST, b NULLS LAST, ga, gb, s` | 11 rows: `(x,p,1,0,0) (x,q,2,0,0) (x,NULL,5,0,0) (x,NULL,8,0,1) (y,p,3,0,0) (y,NULL,3,0,1) (NULL,p,4,1,0) (NULL,q,4,0,0) (NULL,q,6,1,0) (NULL,NULL,4,0,1) (NULL,NULL,5,1,0) (NULL,NULL,15,1,1)` | Catalog Error: Scalar Function `cube` does not exist | parser, planner, exec | §4a |
| `grouping_sets_having_grouping` | `SELECT a, sum(v) AS s FROM s GROUP BY GROUPING SETS ((a),()) HAVING grouping(a) = 1 ORDER BY a NULLS LAST` | `(NULL,15)` | Parser Error byte 180 near `sets` | parser, planner, exec | §4a |
| `rollup_having_sum` | `SELECT a, sum(v) AS s FROM s GROUP BY ROLLUP (a) HAVING sum(v) > 3 ORDER BY a NULLS LAST` | `(x,8) (NULL,15) (NULL,4)` (exact tie order from DuckDB) | Catalog Error: Scalar Function `rollup` does not exist | parser, planner, exec | §4a |

**§4a mechanism.**

AST/parser: add `Select.grouping_sets: Vec<Vec<Expr>>` (empty = ordinary
`group_by`). In `parse_select` after `GROUP BY`:
`GROUPING SETS ( (e,...), (e), () )` → preserve written set order, each element
list parsed as expressions (empty parens = empty set); `ROLLUP (e1,...,en)` →
expand to sets of prefixes (include empty; recommended emission order
`[(), (e1), (e1,e2), ...]` — see ordering note); `CUBE (e1,...,en)` → all
subsets (empty through full); ordinary comma list stays `group_by`. Update
`agg_flag = !group_by.is_empty() || !grouping_sets.is_empty() || having/select/
order has agg`. `render.blood` must render grouping_sets for `CREATE VIEW`
round-trip; `parser_tests`/`planner_tests` add syntax/bind cases.

Planner `bind_select`: when `grouping_sets` non-empty, build one union group
list `groups: Vec<Group>` = distinct bound group expressions across all sets in
first-seen order; map each set to `Vec<u64>` of union-group indices. Bind
projection/HAVING/ORDER exactly as today with `groups` = union list (so a
column present in any set is accepted; omitted columns become NULL per branch).
`GROUPING(args...)` handling in `bind_expr_in` (`agg_mode` only): each arg must
match a union group expression (`expr_same`; else Binder error); bit order is
first arg most significant: value = `Σ (missing(gi) << (nargs-1-j))`; verified
`grouping(a,b)`: missing a → 2, missing b → 1, both → 3; `grouping(a,b,c)`: a=4,
b=2, c=1. To avoid knowing aggregate count while binding, put hidden missing
flags **between groups and aggs**: `Aggregate.schema = groups G ++ flags G ++
aggs A`; extend `Ctx` with `flag_cols: u64` (0 normally, G for grouping sets)
and change the existing agg-column index from `groups.len()+use_idx` to
`groups.len()+ctx.flag_cols+use_idx`. `grouping(gi)` lowers to arithmetic on
`Column(G+gi)` flags (`0 or 1` BigInt): sum of `flag * 2^(nargs-1-j)`; no new
plan `ExprKind` needed. Hidden schema fields named `__grouping_<i>`; final
`order_tail` projection already trims to visible fields. HAVING still binds
against the aggregate output (groups, flags, aggs) and is applied as `Filter`
before projection; ORDER BY aliases/numeric positions work unchanged.

Exec `run_rel .Aggregate` / `run_aggregate`: extend `Node::Aggregate` with
`grouping_sets: Vec<Vec<u64>>` (empty means legacy single set over all groups).
When non-empty, loop over sets independently (fresh `gmap`/states per set so
sets are never merged even when NULL group values coincide), using only that
set's group expressions as keys, and output schema order G groups, G flags, A
aggs: for each output group row, omitted group columns are `Null`, included
group columns are key values, flag k is `1` if k not in the set else `0`.
Empty input behavior (verified): a set with >=1 grouping columns emits 0 rows;
the empty grouping set `()` has 0 group columns and emits one row with NULL
group columns, NULL aggregates (sum/count over zero rows: sum NULL, count 0),
flags all 1. Normal `GROUP BY` (`grouping_sets` empty) keeps existing layout
and output order. Extend exec tests/constructors of `.Aggregate` with
`grouping_sets: Vec.new()`.

Ordering note: `rollup_having_sum` has only `ORDER BY a NULLS LAST` and two
NULL rows; DuckDB 1.4.0 deterministically emits `(NULL,15)` (grand total) before
`(NULL,4)` (actual NULL group). With a stable sort that requires emitting
ROLLUP sets in `[(), (a)]` order (or sorting ties by grouping mask descending).
The golden has `order_sensitive: true`, so either emission order MUST match
those three rows; other grouping golden cases sort by enough columns that set
order is not observable. `GROUPING()` args are evaluated in SELECT, HAVING and
ORDER BY; `grouping` must be recognized before generic scalar lookup (HEAD
would otherwise emit `Catalog Error: Scalar Function grouping does not exist`).

---

## 5. COPY TO CSV / Parquet

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `copy_csv_header_roundtrip` | setup `COPY (SELECT 1 AS a, 'x' AS b UNION ALL SELECT 2, 'y') TO '{TMP}/out.csv' (HEADER)`; query `SELECT a, b FROM read_csv('{TMP}/out.csv') ORDER BY a` | `(1, x)`, `(2, y)` | Parser Error byte 0 near `copy` (expected `select`) — no COPY grammar | parser, planner, exec, storage | §5a |
| `copy_csv_types_roundtrip` | setup `COPY (SELECT * FROM (VALUES (1, 2.5, true), (2, 3.5, false)) t(a, b, c)) TO '{TMP}/nums.csv' (HEADER)`; query `SELECT a, b, c FROM read_csv('{TMP}/nums.csv') ORDER BY a` | `(1, 2.5, true)`, `(2, 3.5, false)`; read_csv types BIGINT, DOUBLE, BOOLEAN | Parser Error byte 0 near `copy` | parser, planner, exec, storage | §5a |
| `copy_parquet_roundtrip` | setup `COPY (SELECT 1 AS a, 'x' AS b UNION ALL SELECT 2, 'y') TO '{TMP}/out.parquet' (FORMAT parquet)`; query `SELECT a, b FROM read_parquet('{TMP}/out.parquet') ORDER BY a` | `(1, x)`, `(2, y)`; types INTEGER, VARCHAR | Parser Error byte 0 near `copy` | parser, planner, exec, storage | §5a |
| `copy_parquet_types_roundtrip` | setup `COPY (SELECT * FROM (VALUES (1, 2.5), (2, 3.5)) t(i, d)) TO '{TMP}/types.parquet' (FORMAT parquet)`; query `SELECT i, d FROM read_parquet('{TMP}/types.parquet') ORDER BY i` | `(1, 2.5)`, `(2, 3.5)`; types INTEGER, DECIMAL(2,1) | Parser Error byte 0 near `copy` | parser, planner, exec, storage | §5a |

**§5a mechanism.** Parser: `parse_stmt` dispatch `copy`:
`COPY ( <query> ) TO <string-literal path> [ ( <options> ) ]`. Options
case-insensitive, comma-optional: `FORMAT <word|string>` (`csv`/`parquet`),
`HEADER [true|false|0|1]` (bare `HEADER` = true); reject unknown options with
a clean Binder/Parser error (DuckDB has many; not golden). AST `Stmt.Copy
{ query, target, format: Option<str>, header: Option<bool> }`; `COPY ... FROM`
is not in golden — leave unsupported with a clear `NotImplemented` error.
Planner: bind query to `Rel`; `Statement::Copy { query: Rel, path: str, format:
FileFormat, header: bool }`. Defaults verified on DuckDB 1.4.0: format defaults
to CSV, except a `.parquet` target path selects parquet automatically (golden
always specifies `FORMAT parquet`); CSV header defaults true (`HEADER false`
suppresses). `HEADER` is ignored for parquet. Exec `.Copy`: run query (like
`.Query`), build `Batch` from returned columns, call
`bd.storage.write_parquet(path, schema, batch)` or `write_csv` with header flag.
Storage: existing `parquet_write` already supports the golden column types
(Boolean/Integer/BigInt/Double/Varchar/Decimal width<=18, flat one row group,
optional/required nulls) and `parquet_reader` reads them with exact types
(INTEGER stays INTEGER, DECIMAL(2,1) stays DECIMAL(2,1)). Existing `csv_write`
always writes a header; add `write_csv_options(path, schema, batch, header)`
(or a `header: bool` parameter) and keep `write_csv` as `header=true` wrapper
so existing storage tests/callers remain valid. CSV writer formats values with
`Value.format` and writes NULL as empty field; CSV reader re-infers text
(`1`→BIGINT, `2.5`→DOUBLE, `true`→BOOLEAN) which matches golden read_csv
columns. Parquet writer limitation: nested types (List/Struct/Map/Enum/Union)
are unsupported — return `NotImplemented` (golden only flat primitives).

---

## 6. Table functions `generate_series` / `range`

| case | exact SQL | DuckDB output | current failure | packages | design |
|---|---|---|---|---|---|
| `fn_table_generate_series` | `SELECT * FROM generate_series(1, 5) ORDER BY 1` | rows `1,2,3,4,5`; column `generate_series BIGINT` | Catalog Error: Table Function with name `generate_series` does not exist (`bind_from` only read_csv/read_parquet) | planner, exec, (parser already parses) | §6a |
| `fn_table_generate_series_step` | `SELECT * FROM generate_series(1, 10, 3) ORDER BY 1` | rows `1,4,7,10`; column `generate_series BIGINT` | same Catalog Error | planner, exec | §6a |
| `fn_table_range` | `SELECT * FROM range(1, 5) ORDER BY 1` | rows `1,2,3,4`; column `range BIGINT` | Catalog Error: Table Function with name `range` does not exist | planner, exec | §6a |

**§6a mechanism.** `parser/parse.blood` already produces
`TableRef::TableFunction { name, args, alias }` for any `name(expr,...)`; no
lexer change. Planner `bind.blood` `.TableFunction` branch: keep read_csv/
read_parquet; add `generate_series` and `range`. Bind args with
`bind_expr_in` (constant expressions; empty scope), require integer-typed args
(`TinyInt/SmallInt/Integer/BigInt/HugeInt/unsigned` supported by casting to
BigInt; decimals/floats rejected with `Binder Error: No function matches the
given name and argument types '...'` as DuckDB does). Add `Node::TableFunction
{ name: str, args: Vec<Expr>, inclusive: bool }` (or a dedicated
`Node::GenerateSeries { start, stop, step, inclusive }`) with schema one field
named function name (`generate_series`/`range`) and type `BigInt`; table alias
`FROM range(1,5) r(x)`? Parser does not parse column alias list; golden doesn't
use one; support `r` table alias via existing `single_scope` (golden uses no
alias). Exec `run_rel`: evaluate args against empty input row (NULL args →
0 rows; DuckDB returns no rows if any arg NULL); arities verified: `range(1..3
args)`: 1 arg `(stop)` = `0..stop` exclusive, 2 `(start,stop)`, 3
`(start,stop,step)`; `generate_series`: 1 arg `(stop)` = `0..=stop`
inclusive (verified `generate_series(5)` → 0,1,2,3,4,5), 2/3 args same with
inclusive end. Loop: step default 1; step 0 → `Binder Error: interval cannot be
0!` (DuckDB message; validate at bind if constant else exec); positive step
while `v < stop` (range) / `v <= stop` (generate_series); negative step while
`v > stop` / `v >= stop`; sign mismatch yields 0 rows. Values are `Value.Int`
pushed to a BigInt column (`Int` fits i64; output BIGINT). Optional
DATE/TIMESTAMP/INTERVAL `generate_series` overloads are out of golden scope;
return `NotImplemented` rather than wrong values. (Also note DuckDB exposes
scalar `generate_series` returning BIGINT[]; `typeof(generate_series(1,3))`
probe — not required by golden, functions lane can add later.)

---

## 7. `ddl_alter_drop_col` — root cause is the CSV harness, not ALTER

Exact SQL (setup + query):
`T_BASE` = `CREATE TABLE t(a INTEGER, b VARCHAR)`; `INSERT INTO t VALUES
(1,'x'),(2,'y'),(NULL,'z'),(2,NULL)`; query:
`ALTER TABLE t DROP COLUMN b; SELECT a FROM t ORDER BY a NULLS LAST`.

DuckDB expected: `1, 2, 2, NULL` (4 rows). Bloodduck actual through parity:
`1, 2, 2` (3 rows). Investigation:

- Run `./bloodduck-bin --csv -c "CREATE TABLE t(a INTEGER, b VARCHAR); INSERT
  INTO t VALUES (1,'x'),(2,'y'),(NULL,'z'),(2,NULL); ALTER TABLE t DROP COLUMN
  b; SELECT count(*) FROM t; SELECT a FROM t ORDER BY a NULLS LAST;"` → count
  4; the second result's CSV bytes are `a\n1\n2\n2\n\n` (header + 3 numeric rows
  + one empty line for the NULL row).
  `tests/parity.py parse_last_csv_block` does `text.strip("\n")`, which removes
  the final row's empty line, then `csv.reader` returns only 3 data rows.
  Verified DuckDB's own `COPY (SELECT a FROM t ORDER BY a NULLS LAST) TO
  csv` produces exactly the same bytes `'a\n1\n2\n2\n\n'`. If a NULL row is not
  last, `re.split(r"\n\s*\n", ...)` splits the block at the blank row. Thus
  **`exec/exec.blood` `AlterAction.DropColumn` semantics are already correct**
  (it removes schema/batch column b, keeps all 4 rows, rejects dropping the
  last column, handles IF EXISTS) and no engine ALTER change is needed.
- Two minimal fixes (pick one, test lane):
  1. Preferred `tests/parity.py`: stop using blank-line splitting for the
     single-result CSV stream (e.g. split result sets by statement count, or
     pass a sentinel final statement / run the query with known result
     statements); preserve an empty single-column row as `[None]` rather than
     treating it as a block separator.
  2. If only `cli/format.blood` may change: for `ncols == 1` and a NULL value,
     write a quoted empty field `""` instead of an empty line; csv.reader maps
     it back to empty → harness maps `""` cell to None, and the row is no longer
     a blank line. (Cosmetic CSV difference from DuckDB's raw writer; no golden
     compares raw `--csv` output.)
- Gate: `python3 tests/parity_v02.py -k ddl_alter_drop_col` → 1/1.

---

## 8. DuckDB 1.4.0 edge behaviour worth encoding (all verified)

- **NULL propagation:** ordinary scalar funcs return NULL on any NULL
  arg; constructors (`list_value`, `struct_pack`, `map`, `union_value`) and
  `enum_range` must be exempt. List/struct/map equality is null-safe inside
  elements/fields (`[1,NULL]=[1,NULL]` true, `{'a':NULL}={'a':NULL}` true),
  while a top-level NULL operand yields SQL NULL (`NULL::INTEGER[]=[1]` →
  NULL). Map equality is order-sensitive; list/struct compare lexicographically/
  field-wise.
- **Lists:** index 1-based, negative from end, 0/out-of-range/NULL → NULL;
  `len(NULL::list)` NULL; `list_contains` with NULL needle → NULL even if list
  has NULL, NULL list → NULL, `list_contains([NULL],1)` false; empty literal
  `[]` type `"NULL"[]`; `list_value(1,2.5)` → `DECIMAL(11,1)[]`; unnest NULL/
  empty list → 0 rows, NULL elements preserved; multi-unnest zips (optional).
- **Structs:** `struct_pack()` empty → `Invalid Input Error: Can't pack nothing
  into a struct`; duplicate field → Binder duplicate entry; missing field →
  `Binder Error: Could not find key "z" in struct`; `{'a':1}={'b':1}` and
  different arity → false; `typeof` includes field names/types.
- **Maps:** literal/`map` duplicate key → `Invalid Input Error: Map keys must be
  unique.`; NULL key → `Invalid Input Error: Map keys can not be NULL.`;
  mismatched lists → `The map key list does not align with the map value
  list.`; `map_extract` always returns a list (`[]` when missing) while
  subscript returns value/NULL; `cardinality` is `UBIGINT`;
  `map_keys`/`map_values` return lists; `map(['a'],[1])` typeof `MAP(VARCHAR,
  INTEGER)`; empty map typeof `MAP("NULL", "NULL")` (edge).
- **Enums:** declaration order defines comparison; `enum_range(NULL::mood)` and
  `enum_range(value)` return all labels as `VARCHAR[]` (2-arg form unsupported
  in 1.4); invalid label cast → Conversion error (`Could not convert string
  'nope' to UINT8`); `'sad'::mood = 'sad'` casts text side to enum; duplicate
  `CREATE TYPE` → Catalog Error.
- **Unions:** literal cast picks exact/coercible member type; value displays as
  payload; equality is tag + value (`42 union ≠ '42' union`, `union_value(s :=
  'hi')::UNION(i,s) = 'hi'::UNION(i,s)` true); NULL cast stays NULL; `typeof`
  preserves member names/types; `union_value` inferred type is `UNION(s
  VARCHAR)`.
- **Hugeint:** 128-bit signed range `[-170141183460469231731687303715884105727,
  170141183460469231731687303715884105727]`; `/` → DOUBLE 2.5, `//`/`%` →
  HUGEINT; `//0`/`%0` NULL, `/0` DOUBLE inf; overflow errors OutOfRange
  (`Overflow in addition of INT128 (a + b)!`, DuckDB's wording); casting one
  past max (`...728::HUGEINT`) is a Conversion error mentioning UINT128→INT128;
  text cast `'170...'::HUGEINT` works; cast to DOUBLE works.
- **Decimals:** width cap 18 for <=18-digit operands (see §3.1); `/` always
  DOUBLE; decimal literal typing from shortest decimal text; casts round
  half-away? Verified `CAST(2.99 AS DECIMAL(5,1))` = 3.0 (existing passes);
  integer→decimal width formulas above; `typeof(1.5::DECIMAL(5,1)+2)` =
  `DECIMAL(12,1)` existing.
- **Intervals:** months are calendar months for date addition (clamp to end of
  target month), but comparison treats month = 30 days and day = 24 hours;
  DATE + INTERVAL returns TIMESTAMP; DATE + integer returns DATE; DATE−DATE is
  BIGINT days; TIMESTAMP−TIMESTAMP/DATE is INTERVAL; cast display formats
  `N month(s) N day(s) HH:MM:SS`, pure-time `HH:MM:SS`, negative `-1 day
  02:00:00`; `'0'` invalid interval text.
- **Grouping:** `GROUPING(a1,...,an)` bit order is first argument most
  significant (2-arg: a=2,b=1; 3-arg: a=4,b=2,c=1); omitted group columns are
  NULL in output while actual NULL group keys also appear, so each grouping set
  must keep separate groups (do not dedupe across sets); empty input: a set
  with grouping columns yields 0 rows, only `()` yields one NULL row with flags
  all 1; HAVING can reference `GROUPING()` and aggregates; ROLLUP(a,b) sets
  `(a,b),(a),()`; CUBE(a,b) sets `(a,b),(a),(b),()`; tie order note §4a.
- **COPY:** CSV default format and header true; `.parquet` extension implies
  parquet when FORMAT omitted; CSV writes DuckDB display text with empty NULL
  field; CSV read re-infers BIGINT/DOUBLE/BOOLEAN; parquet preserves exact
  schema primitive types; `(HEADER false)` suppresses CSV header; options are
  case-insensitive and comma-optional.
- **Table functions:** `range` is start-inclusive/end-exclusive; `generate_series`
  is inclusive both ends; `range(5)`→0..4; `generate_series(5)`→0..5; default
  step 1; negative step supported, sign mismatch empty; step 0 Binder Error
  `interval cannot be 0!`; column name is function name; args integer, output
  BIGINT; non-integer args Binder error.

---

## 9. Recommended lane split (disjoint package ownership) and gates

Respect current ownership: the window lane owns parser/planner/exec right now
and the functions lane owns functions/. Land/merge those before dispatching
overlapping packages below (or keep one package owner at a time). Each lane
owns only its package directory; types' non-Copy migration (§2.1) must land
first because every other package clones types. No lane edits another package
or `docs/v02-gap-spec.md`.

| lane | owns | cases unlocked | acceptance gate |
|---|---|---|---|
| **T — types-core** | `types/types.blood`, `types/types_tests.blood` | foundation for all type cases; §2.1 LogicalType/Value/Column/format/compare/cast/Enum catalog; helpers for HugeInt/Interval/List/Map/Struct/Union | `blood check types && blood test types` |
| **F — functions** | `functions/scalar.blood`, `functions/eval.blood`, `functions/aggregate.blood`, `functions/datetime.blood`, `functions/functions_tests.blood` | list/map/struct/enum/union/interval scalar+eval functions (`len`, `list_extract`, `list_contains`, `__list`, `map*`, `struct_*`, `enum_range`, `union_value`, `__map_get`), list agg `fn_agg_list`/`fn_agg_list_filter` | `blood check functions && blood test functions` |
| **P — parser** | `parser/ast.blood`, `parser/parse.blood`, `parser/parser_tests.blood` | lexer `[ ] { } : :=`; list/struct/map/index/field/named args; BigInt literal; interval numeric units; CREATE TYPE; UNION type-name spacing; GROUPING SETS/ROLLUP/CUBE AST; COPY statement; every type syntax case + grouping/copy parse | `blood check parser && blood test parser` |
| **B — planner** | `planner/plan.blood`, `planner/bind.blood`, `planner/bind_expr.blood`, `planner/render.blood`, `planner/planner_tests.blood` | decimal width cap; resolve composite/user types; literal binding; make_binary/unify for List/Map/Struct/Enum/Union/Interval; grouping sets binder + GROUPING(); COPY plan; generate_series/range plan; unnest lowering; HugeInt literal/plan | `blood check planner && blood test planner` |
| **E — exec** | `exec/exec.blood`, `exec/exec_tests.blood` | eval of new values/types, interval/hugeint arithmetic/casts/format, grouping-set aggregate loop, TableFunction generation, Copy execution via storage, unnest execution | `blood check exec && blood test exec` |
| **S — storage** | `storage/csv_writer.blood` (+ `storage.blood` wrapper; tests) | only COPY CSV `header: false` option (golden uses HEADER true so optional if CLI/exec passes true); verify parquet decimal roundtrip | `blood check storage && blood test storage` |
| **Q — harness/tests** | `tests/parity.py` (or `tests/parity_v02.py`) | `ddl_alter_drop_col` empty-row CSV parsing fix (§7) | `python3 tests/parity_v02.py -k ddl_alter_drop_col` |

Implementation order across lanes: T → (P,F in parallel against T surface) → B
→ E/S → Q; integration rebuild and parity after each merge. Suggested parity
gates once binary is built with `blood build cli -o bloodduck-bin`:

- `python3 tests/parity_v02.py --summary-only` (full target; eventually 140/140)
- `python3 tests/parity_v02.py -k type_decimal_arithmetic`
- `python3 tests/parity_v02.py -k type_list`
- `python3 tests/parity_v02.py -k type_struct`
- `python3 tests/parity_v02.py -k type_map`
- `python3 tests/parity_v02.py -k type_enum`
- `python3 tests/parity_v02.py -k type_union`
- `python3 tests/parity_v02.py -k type_interval`
- `python3 tests/parity_v02.py -k type_hugeint` (bounds + division; arithmetic regression)
- `python3 tests/parity_v02.py -k grouping_sets`
- `python3 tests/parity_v02.py -k rollup`
- `python3 tests/parity_v02.py -k cube`
- `python3 tests/parity_v02.py -k copy_`
- `python3 tests/parity_v02.py -k fn_table`
- `python3 tests/parity.py` (v0.1 regression, currently 128/128)

Shared/overlap notes: `fn_agg_list` and `fn_agg_list_filter` are functions-lane
cases but require LIST type support from this spec (functions lane can add the
`list` aggregate once T/P/F surface lands); `fn_date_add` is functions-lane but
requires the INTERVAL numeric unit parser and interval arithmetic above.
`type_decimal_literal_ops`, `type_decimal_typeof`, `type_decimal_explicit`,
`type_hugeint_arithmetic`, `type_date_roundtrip`, `type_timestamp_roundtrip`
currently pass and are regression gates for T/B/E.
