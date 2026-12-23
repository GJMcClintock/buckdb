# bloodduck subagent contract

Read `PLAN.md` first. Every agent owns exactly one package directory (`<pkg>/**`) and must not edit another package, `workspace.blood`, `PLAN.md`, or this file. If another package's API blocks you, implement against the contract below and note the gap in your final report.

## Ground rules

- Toolchain: `blood` is on PATH (`~/.blood/bin/blood`, also `~/.local/bin/blood`); `clang` is on PATH (wrapper in `~/.local/bin`). Run commands from `/home/garrett/workspace/bloodduck`.
- Inner loop: `blood test <pkg>` (e.g. `blood test parser`). Finish gate for your package: `blood check <pkg>` and `blood test <pkg>` both green.
- Blood pre-alpha syntax/value rules: read `docs/blood-skill.md` and `docs/blood-references/language.md`, `errors.md`, `traps.md` before writing code. `blood guide language|ownership|effects|testing|std|style` and `blood show --docs <sym>` are offline references. Copy idioms from `~/.hermes/cache/scratch/blood-src/pkg/` (e.g. `pkg/sql`, `pkg/bsqlite`, `pkg/parquet`) when unsure.
- Blood language traps that cost time:
  - No `let mut` (locals are mutable); params take `mut` / `move`.
  - `needs { ... }` goes before `fails { ... }`: `fn f(x: T) -> U needs { S } fails { E }`.
  - One statement per line, no `/* */` comments, `//` only.
  - Returning an owned value built from a borrowed parameter needs `move` on the parameter or `.clone()`.
  - `match` arms are `.Variant(payload)` / `.Variant { field, .. }`; `is` tests `.Some(x)` etc.
  - `std.num.parse_*` fail; convert with `match try std.num.parse_i64(t) { .Ok(x) => ..., .Err(_) => ... }`.
  - Closure literals are passed directly, not stored.
  - No `as`: use `.to_i64()`, `.to_u64()`, `.to_f64()`, `.to_u8()`.
  - Strings: `"hi $name"`, `"${expr}"`; no `+` on `str` (use `mut .push(str)` on a `let out = ""`).
- Frozen files (do not edit): `types/types.blood`, `parser/ast.blood`, `planner/plan.blood`, `functions/scalar.blood` + `functions/aggregate.blood` signatures, `exec/exec.blood` signature, `storage/storage.blood` signatures, `planner/bind.blood` `plan_sql` signature. You implement bodies and add new files/private helpers in your own package. Public additions are fine; changing an existing frozen signature or type is not.
- Errors: `bd.types.DbError` (`DbError.new(kind, msg)`), kinds `Parser`, `Binder`, `Catalog`, `Conversion`, `InvalidInput`, `OutOfRange`, `Execution`, `Io`, `NotImplemented`, `Internal`. Messages should read like DuckDB's, prefixed through `DbError.format` ("Binder Error: ...").
- No panics on user input: `v[i]` traps; use `.get_view(i)` / `is` checks in user-facing paths.
- Ground truth for DuckDB semantics: `/home/garrett/workspace/goose/.venv-gt/bin/python -c "import duckdb; print(duckdb.sql('select 1+1').fetchall())"` (duckdb 1.4.0). `~/workspace/cfbdlt/.venv/bin/python` has 1.5.5. Never guess a semantic — check it.
- SQL semantics follow DuckDB, not PostgreSQL: `/` on integers yields DOUBLE, `//` is integer division, `%` truncates like C, div-by-zero yields NULL, `||` concatenates (NULL propagates), double-quoted = identifier, single-quoted = string, booleans print `true`/`false`, NULL sorts last in ASC (first in DESC) unless NULLS FIRST/LAST is given, three-valued logic for AND/OR/NOT, `= NULL` yields NULL.

## Package ownership and frozen APIs

### `types` (parent-owned, frozen)
`namespace bd.types`: `LogicalType`, `Value`, `Field`, `Schema`, `DbError`, `ErrorKind`, `Column`, `Batch`, `Table`, `Catalog`, `ResultSet`, `Outcome`. Read `types/types.blood` for the exact surface. `blood map --sig 'bd.types.*'` lists it. Key points:
- `Value`: `Null | Bool(bool) | Int(i64) | UInt(u64) | Double(f64) | Decimal { value: i64, scale: u8 } | Text(str) | Blob(Vec<u8>)`. Typed ints/date/time/timestamp/interval/decimal are stored as `Int`/`Decimal`; the logical type lives in the column/schema.
- `Column`: flat struct, one populated typed vector + validity bitset; `push_value(Value)` coerces to the column type (`fails { DbError }`), `get(i) -> Value`, `is_valid(i)`, `push_null()`, `push_bool/int/uint/double/text/blob`, `len()`, `slice(start, end)`.
- `Batch`: `Vec<Column>`, `len()`, `push_column(move c)`, `push_row(Vec<Value>)`. `Table { name, schema, batch }` with `Table.new(move name, move schema)`, `push_row`, `row_count`, `value(row, col)`.
- `Catalog { tables: Vec<Table> }` (fields are pub): `find(name) -> Option<u64>`, `contains`, `schema_of`, `names`, `add_table(move t)`, `remove_table(name) -> bool`.
- `Value` helpers: `sql_eq`, `sql_ne`, `compare`, `as_f64/as_i64/as_bool/as_text/as_blob`, `exact_i64`, `format(v, ty)` (DuckDB display), `into_column_value(v, ty)`.

### `parser` (lane A) — `namespace bd.parser`
`parser/ast.blood` is frozen. Implement in `parser/parse.blood` (+ helpers):
```blood
pub fn parse_sql(sql: str) -> Vec<Stmt> fails { bd.types.DbError }
```
- Lexer: identifiers (fold unquoted to lowercase, keep `"quoted"`), single-quoted strings with `''` escape, numbers (int/decimal/exponent), operators `+ - * / // % = <> != < <= > >= || ::`, punctuation, comments `--` and `//`? (SQL `--` at least), keywords case-insensitive.
- Grammar: full `ast.blood`, including CTEs, set ops (UNION [ALL] / INTERSECT / EXCEPT, left-assoc), subqueries, joins (`[INNER|LEFT [OUTER]|RIGHT [OUTER]|FULL [OUTER]|CROSS] JOIN ... ON ...`), `read_csv('..')`/`read_parquet('..')` table functions, VALUES, ORDER BY ... ASC/DESC NULLS FIRST/LAST, LIMIT/OFFSET, DISTINCT, `*`/`t.*`, aliases with optional `AS`, CASE (simple + searched), CAST(x AS type) and `x::type`, TRY_CAST, BETWEEN, IN (list)/IN (subquery), LIKE/ILIKE/NOT, IS [NOT] NULL, EXISTS/NOT EXISTS, scalar subqueries, tuples.
- Type names accepted (kept as lowercase string in `ColumnDef.type_name`): boolean/bool, tinyint/int1, smallint/int2, integer/int/int4, bigint/int8, hugeint, utinyint, usmallint, uinteger, ubigint, float/real/float4, double/float8, decimal(p,s)/numeric(p,s), varchar/text/string, date, time, timestamp/datetime, interval, uuid, blob/bytea.
- Aliases: table alias, column alias (with or without AS; an expression followed by a bare identifier only when unambiguous), `select 1 a` style.
- Statements separated by `;`; trailing `;` optional; empty input → `[]`.
- Errors: `DbError.new(.Parser, "syntax error at ...")` with position; never trap on malformed input.
- Tests: `parser/parser_tests.blood` covering every AST construct, precedence (`1+2*3`, `NOT a = b`, `a OR b AND c`, `-1 + 2`, `||`), escapes, and error cases.

### `functions` (lane B) — `namespace bd.functions`
Implement the frozen surface in `functions/scalar.blood` and `functions/aggregate.blood` (you own the bodies; keep the public signatures).
```blood
pub fn scalar_exists(name: str) -> bool
pub fn scalar_return_type(name: str, arg_types: Vec<bd.types.LogicalType>) -> bd.types.LogicalType fails { bd.types.DbError }
pub fn eval_scalar(name: str, args: Vec<bd.types.Value>) -> bd.types.Value fails { bd.types.DbError }
pub fn like_match(text: str, pattern: str, case_insensitive: bool) -> bool
pub enum AggKind { Count, CountStar, Sum, Avg, Min, Max, First }
pub fn agg_return_type(kind: AggKind, arg_ty: bd.types.LogicalType) -> bd.types.LogicalType
pub fn AggState.new(kind: AggKind, arg_ty: bd.types.LogicalType) -> AggState
pub fn AggState.step(mut s: AggState, v: bd.types.Value)
pub fn AggState.finish(s: AggState) -> bd.types.Value
```
- Names are matched lowercase (callers pass lowercase; also lowercase internally).
- NULL handling: `eval_scalar` owns it — any NULL argument returns `Value.Null`, except `coalesce`, `ifnull`, `nullif`, `concat`, `concat_ws`, `if` which follow DuckDB rules (check duckdb).
- Minimum scalar set (all with DuckDB semantics, verify edge cases against duckdb):
  - string: `lower`, `upper`, `length` (alias `char_length`, `character_length`), `substr`/`substring` (1-based, negative offsets, optional length), `concat` (variadic), `concat_ws`, `trim`/`ltrim`/`rtrim` (optional chars arg), `replace`, `reverse`, `repeat`, `left`, `right`, `strpos`/`instr`, `lpad`/`rpad`, `contains`, `starts_with`, `ends_with`
  - math: `abs`, `ceil`/`ceiling`, `floor`, `round` (1 or 2 args, DuckDB rounding), `trunc`, `sqrt`, `pow`/`power`, `exp`, `ln`, `log`/`log10`, `sign`, `greatest`, `least`, `mod`, `sin`, `cos`, `tan`, `pi`, `radians`, `degrees`
  - conditional: `coalesce`, `ifnull`, `nullif`, `if`
  - misc: `typeof` (returns `LogicalType.name` of the value's natural type), `safe_divide`? optional
- Return types: follow duckdb (`length` → BigInt, `substr` → Varchar, `round(double)` → Double, `abs(int)` → same int type, `greatest/least` → unified arg type, etc.). Verify with `duckdb.sql(...).types`.
- `like_match`: SQL LIKE with `%`, `_`, backslash escape `\%` `\_` `\\`; case-insensitive flag for ILIKE (ASCII case folding is fine; note it).
- Aggregates: ignore NULL inputs (except CountStar, which the executor handles by never passing NULL... CountStar output = number of rows and `step` is called with a non-null dummy or count logic works when `step` gets `Value.Null` — define: `CountStar.step` increments on every call, including NULL; `Count` ignores NULL. Document it). `Sum`: ints summed exactly in i64 (HugeInt return); floats in f64; empty/all-null → NULL (except count → 0). `Avg` → Double (null on empty/all-null). `Min`/`Max` via `Value.compare`; `First` = first non-null (DuckDB `first` ignores nulls by default). `Sum` of boolean/interval: keep to numeric.
- Tests: `functions/functions_tests.blood` with duckdb-checked expectations.

### `storage` (lane C) — `namespace bd.storage`
```blood
pub fn read_csv(path: str) -> bd.types.Table needs { std.sys.Fs } fails { bd.types.DbError }
pub fn read_parquet(path: str) -> bd.types.Table needs { std.sys.Fs } fails { bd.types.DbError }
pub fn parquet_schema(path: str) -> bd.types.Schema needs { std.sys.Fs } fails { bd.types.DbError }
```
- `read_csv`: RFC4180 CSV with header row (column names exactly as written, trimmed), type inference over the data: empty field → NULL; else try BigInt, then Double, then Boolean (`true`/`false` case-insensitive), else Varchar; DATE `YYYY-MM-DD` may stay Varchar (document). Use `csv` package (`pkg/csv`, already a dep: `csv.for_each_row` / `csv.Cursor`; `blood map --sig 'csv.*'`), reading file bytes via `std.sys.Fs.read(path)`. Table name = `path`.
- `read_parquet`: full column decode for flat columns using `parquet` package (`pkg/parquet`, already a dep) plus what you need to write yourself: Thrift metadata is public (`parquet.read_metadata_slice(file)` returns `FileMetaData` with row groups/column chunks/schema elements — check `blood map --sig 'parquet.*'` and read the package source in `.blood/pkgs/`). Support physical types BOOLEAN, INT32, INT64, FLOAT, DOUBLE, BYTE_ARRAY, with PLAIN, RLE_DICTIONARY/PLAIN_DICTIONARY, and page encodings DATA_PAGE v1 + DATA_PAGE_V2, definition levels (nulls), codecs UNCOMPRESSED/SNAPPY/ZSTD/GZIP (parquet package has snappy/zstd/gzip helpers but they may be private — reimplement or copy the minimal logic from `.blood/pkgs/<parquet>/`; MIT-licensed same repo). Map to logical types: INT32→Integer, INT64→BigInt, DOUBLE→Double, FLOAT→Float, BOOLEAN→Boolean, BYTE_ARRAY→Varchar (UTF8), INT32+converted_type DATE→Date, INT64+TIMESTAMP_MICROS→Timestamp, other logical/decimal → best-effort or clear `NotImplemented` error. Table name = `path`. If a construct is unsupported, fail with `DbError.new(.NotImplemented, "...")`, never wrong values.
- `parquet_schema`: same mapping without decoding data rows (enough to bind).
- Tests: `storage/storage_tests.blood`. Generate fixtures with the duckdb python (`/home/garrett/workspace/goose/.venv-gt/bin/python`) into `tests/fixtures/` (commit small ones as `.parquet` / `.csv` next to the test or under `tests/fixtures/`), e.g. a 5-row typed table, nulls, dictionary-encoded strings, a multi-row-group file. Tests use `provide { std.sys.Host } { ... }` or MemFs (`provide { std.sys.MemFs } { std.sys.write_text(...) }` — check what MemFs accepts; real files in `tests/fixtures/` via Host is fine for test_caps if declared; add `test_caps` to your `package.blood` if needed, it's your package file).

### `planner` (lane D) — `namespace bd.plan`, package `planner`
`planner/plan.blood` is frozen. Implement `plan_sql` (+ `pub fn plan_stmt(...)` and helpers) in `planner/bind.blood` and new files.
```blood
pub fn plan_sql(sql: str, catalog: bd.types.Catalog) -> Vec<Statement> needs { std.sys.Fs } fails { bd.types.DbError }
```
- Parses with `bd.parser.parse_sql`, binds every statement into `bd.plan.Statement`.
- Binding rules:
  - Catalog lookup uses `catalog.schema_of(name)`; unknown table → `DbError.new(.Catalog, "Table with name X does not exist")`. Case: parser already lowercases unquoted identifiers.
  - Scopes: FROM tables get alias = alias or table name (qualified `t.c` resolves through alias; `read_parquet('x')` alias defaults to function name). Comma/sources cross-join left-to-right as `Node::Join { kind: .Cross, on: .None }`. Explicit joins produce `Join` nodes; output schema of a Join = left.schema ++ right.schema. `USING` is out of scope (report).
  - Unqualified column resolves over all sources; ambiguous → `Binder Error: Ambiguous reference to column name "x"`. Qualified `t.x` → binder error if `t` unknown. Unknown column → `Binder Error: Referenced column "x" not found in FROM clause`.
  - `*` expands to all columns in source order; `t.*` to that source's columns.
  - Plan pipeline for a SELECT: FROM (source Rel) → Filter(WHERE) → Aggregate(GROUP BY + aggregates in projection/HAVING/ORDER BY) if needed → Filter(HAVING) → Project(projection expressions) → Distinct → Order → Limit. ORDER BY may reference projection aliases, output ordinals (`ORDER BY 1`), or input columns (when not aggregated); resolve into a projection over the pre-project scope or add extra expressions to the Project (keep only output columns in the final Rel schema: build an inner Project with extra order-key columns, then Order, then a final Project trimming to the visible schema — or whatever is simplest while keeping the public Rel output schema exactly the projection columns in order). NULLS default: `nulls_first = !desc` when not explicitly given (NULL sorts last ASC, first DESC).
  - Expressions: literals typed (Int→.Integer, Float→.Double unless it fits... check duckdb: `select typeof(1)`=INTEGER, `typeof(1.0)`=DECIMAL(2,1)?! Verify! In duckdb `select typeof(1.0)` gives DECIMAL(2,1); to keep it simple use Double for non-integer literals and document the divergence, or implement decimals if cheap. Prefer `Double` and note it in your report). Column → `ExprKind.Column(idx)` with column type. Arithmetic: `Div` (/) → Double result unless both float; `IntDiv` (//) → integer; `Mod`; int ops keep the wider integer type (min .Integer); float involved → Double. Comparisons: operands coerced via `types.unify` (insert `Cast` to unified type when needed); result Boolean. Logical ops → Boolean. `Concat` (`||`) → Varchar. `UnaryOp.Neg` keeps numeric type; `Not` → Boolean. `Cast` → target type (resolve type_name strings; unknown type → `Catalog Error: Type with name X does not exist`). `IsNull` → Boolean. `InList` → Boolean with operand/list coerced to unified type. `Like` → Boolean. `Case`: unify result types of all THEN/ELSE branches; operand form compares operand to WHEN exprs. `Between` → `arg >= low AND arg <= high`.
  - Function calls: lowercase name; if `bd.functions.scalar_exists(name)` → `ExprKind.Func` with `ty = bd.functions.scalar_return_type(name, arg_types)`. Aggregate names (count, sum, avg, min, max, first) are only legal in aggregate context: in SELECT/HAVING/ORDER BY, produce `AggCall` (count(*) → `.CountStar` with `arg: .None`); aggregates inside WHERE → `Binder Error: aggregate functions are not allowed in WHERE`; nested aggregates → binder error. Unknown function → `Catalog Error: Scalar Function with name X does not exist`. `count(DISTINCT x)` sets `distinct`. `FILTER (WHERE ...)` supported for aggregates. Names: `AggCall.name` = input alias if the projection item has one, else e.g. `count(x)` / `sum(x)` style; Project exprs names likewise (alias, else column name, else function-call text-ish or "col" — keep deterministic).
  - HAVING expressions may use aggregates and GROUP BY expressions/columns.
  - GROUP BY: expressions (or ordinals/aliases); group columns come first in `Aggregate` output schema (names: alias if the group expr has one? use name like the input column name or "groupN"), then agg calls in order of appearance across projection then HAVING.
  - Subqueries: scalar subquery (`(SELECT ...)` in expression) and IN (subquery) and EXISTS/NOT EXISTS are lowered: scalar subquery → out of scope if correlated; uncorrelated scalar subquery can be evaluated... The plan IR has no subquery node — implement by pre-evaluating uncorrelated scalar/IN subqueries is executor territory. Simplest supported set: `EXISTS (SELECT ... WHERE correl)` in WHERE → planner rewrites to Semi/Anti Join; `IN (subquery)` → Semi join; uncorrelated scalar subquery → `Subquery`/`InSubquery` are NOT in the bound ExprKind, so planner should lower to a `Cross` join with aggregation? Too much. Declare subqueries (scalar / IN / EXISTS) out of scope for v0.1 in your report; `Subquery`/`Exists`/`InSubquery` AST nodes return `NotImplemented` binder errors. Correlated EXISTS as semi/anti join: optional stretch.
  - CTEs: bind each CTE in order; `Node::Scan` can only scan catalog tables, so inline a CTE by cloning its bound Rel wherever referenced (it's a plan tree; `Rel` clones work). Recursive CTEs → NotImplemented.
  - Set ops: bind left and right; column counts must match (else `Binder Error: Set operations can only apply to expressions with the same number of result columns`); cast each side's columns to unified types by wrapping in a `Project` with `Cast` exprs; output schema names from the left; `UNION` → `SetOpKind.Union` (distinct), `UNION ALL` → `.UnionAll`, `INTERSECT`/`EXCEPT` distinct; `ALL` variants → map to NotImplemented or same distinct semantics? (DuckDB supports INTERSECT ALL/EXCEPT ALL; map to distinct and note).
  - Query-level ORDER BY/LIMIT/OFFSET wrap the body Rel (after set ops). `Values` binds to `Node::Values` with `ExprKind.Literal` cells and schema names `col0`, `col1`, ... (`col1`? DuckDB names VALUES columns col0, col1... verify). Single-row `VALUES` used in INSERT.
  - File scans: `read_csv('p')` → `Rel { schema: ?, node: Node::ScanFile { path, format: .Csv } }` — schema requires reading the file: `parquet_schema(p)` for parquet; for CSV there is no schema function — you may need to add one to storage... you cannot edit storage. Constraint: for CSV, call `bd.storage.read_csv(p)` and wrap as a `Node::Values`? No. Workaround: planner can represent CSV scan as `ScanFile { path, format: .Csv }` with schema left empty and let the executor fill it? Exec has to produce Rel.schema correctly. Better: planner calls `bd.storage.read_csv(path)` at bind time, takes its schema, and emits `Node::ScanFile`; executor calls `read_csv` again for data (fine for v0.1). That works without editing storage. Do that for parquet too (`parquet_schema` for schema, exec reads rows). Table function alias name = alias or `read_csv`/`read_parquet`.
  - DDL: `CREATE TABLE t (col type, ...)` → `Statement.CreateTable` with `Schema` (nullable = true always), `IF NOT EXISTS` flag; `CREATE TABLE t AS <query>` → `CreateTableAs`; `DROP TABLE [IF EXISTS] t`.
  - DML: `INSERT INTO t [(cols)] VALUES ...` → build a single `Values` Rel with coerced/cast column values in **table column order** (a column list reorders; omitted table columns become `ExprKind.Literal(Null)`; duplicates/unknown columns → binder error). `INSERT INTO t [(cols)] SELECT ...` → bind the query, wrap in a `Project` that casts/reorders to the table schema. `Statement.Insert { table, source }`.
- Tests: `planner/planner_tests.blood`. Build AST values directly and call `plan_stmt` on a catalog built from `bd.types` tables (no parser needed), and also `plan_sql` end-to-end with inline `VALUES`-only or simple SQL once the parser lane lands (if parser is still a stub, skip and note). Test error messages, name resolution, star expansion, aggregates, ordering keys, set ops.

### `exec` (lane E) — `namespace bd.exec`, package `exec`
```blood
pub fn execute(mut catalog: bd.types.Catalog, stmt: bd.plan.Statement) needs { std.sys.Fs } fails { bd.types.DbError } -> bd.types.Outcome
```
- Walks a `bd.plan.Rel` tree bottom-up producing `blocks`/columnar batches of `bd.types.Column` aligned with `Rel.schema`. Simplest first: materialize each Rel as a `bd.types.Batch` (column-wise) — no need for streaming/selection vectors in v0.1, but keep it columnar (don't build rows of Values except per-row scalar evaluation when needed).
- Expression evaluation: implement `eval(expr: Expr, input: Batch, row: u64) -> Value` (row-at-a-time is acceptable for v0.1) plus helpers for `ExprKind`:
  - `Column(i)` → `input.columns[i].get(row)`;
  - `Literal` → value clone; `Cast` → `bd.types.Value.into_column_value(v, ty)` but with TRY_CAST semantics: `ExprKind.Cast` is strict (fail on conversion error with `.Conversion`), planner emits Cast for implicit coercions where no failure is expected — handle conversion failure as `DbError`. For explicit SQL `CAST` with invalid text DuckDB errors; `TRY_CAST` needs a way to signal null-on-failure: planner emits... `ExprKind::Cast` only. Extend contract: planner represents TRY_CAST as a `Func` named `try_cast`? No — instead bound `ExprKind::Cast { arg, ty }` is cast (strict) and planner wraps TRY_CAST as `ExprKind::Case`? Simplest: planner emits a `Func` named `"__try_cast"`? Ugly. Alternative: add `try_: bool` to bound Cast? That changes frozen plan.blood — I'll add it now before dispatch: `Cast { arg: Box<Expr>, ty: LogicalType, try_: bool }`. Let me update plan.blood accordingly. Exec: `try_` true → on conversion error return Null.
  - numeric/compare/logical operators with DuckDB semantics (three-valued logic; int vs float comparisons via Value.compare/sql_eq; AND/OR/Kleene; `Concat` returns NULL if any side NULL; `Div` by zero → NULL; `IntDiv`/`Mod` by zero → NULL; `/` always Double when either side int).
  - `Func` → evaluate args then `bd.functions.eval_scalar(name, args)`.
  - `Case`, `IsNull`, `InList` (three-valued: NULL operand → NULL; `x IN (1, NULL)` with no match → NULL; NOT IN flips; follow DuckDB), `Like` → `bd.functions.like_match`.
- Node execution:
  - `Scan`: find table in catalog by name; clone its batch/schema (or project only needed columns? no column pruning needed v0.1). Missing table → Catalog Error.
  - `ScanFile`: `bd.storage.read_csv(path)` / `bd.storage.read_parquet(path)` → batch. (CSV parsed once at bind time by planner is not reused; read again here.)
  - `Values`: one row per `Vec<Expr>` evaluated with an empty batch.
  - `Filter`: eval predicate per row; keep rows where value is Bool(true).
  - `Project`: eval each expr per row into output columns typed per `expr.ty` using `Column.push_value` (or push_null when null); output schema = Rel.schema.
  - `Aggregate`: hash/sort groups by group-expr values (use a `Map<str, u64>` keyed on a canonical formatted key of the group values — delimiter-safe encoding, e.g. type-tagged; equality follows DuckDB `IS NOT DISTINCT FROM` i.e. NULL groups with NULL), one `bd.functions.AggState` per aggregate per group; `distinct` aggregates: only step once per distinct value per group (key set of formatted value); `filter`: skip rows where filter != true; empty input with no GROUP BY still yields one group (COUNT=0, SUM/AVG/MIN/MAX/FIRST=NULL). Output columns: group columns then aggs in `Aggregate` order with types per `expr.ty` / `AggCall.ty`.
  - `Join`: nested loop over left×right (materialized batches); kinds Inner/Left/Right/Full/Cross/Semi/Anti. `on` evaluated on the concatenated row (left cols ++ right cols); unmatched sides padded with NULLs for outer joins. Semi/Anti emit only left columns (one left row per match at most / no match). Output schema = Rel.schema (left ++ right, or left for semi/anti).
  - `Order`: stable sort by keys (`Rel.schema` unchanged). Key comparison: NULLs ordered by `nulls_first` (NULL groups together before/after non-nulls); non-nulls by `Value.compare`, multiply by -1 for desc. Use `std.sort` or `Vec.sort_by` with an Ordering-returning comparator; check the API (`blood map --sig 'std.Vec.sort_by'`, `std.sort.*`). Multi-key: compare key 0 first.
  - `Limit`: slice rows `[offset, offset+limit)`; LIMIT/OFFSET may be constant expressions (evaluate as literal ints; NULL → no limit / no offset; negative → error like DuckDB or clamp, verify).
  - `Distinct`: keep first row per key (same canonical key encoding as Aggregate).
  - `SetOp`: Union (distinct, dedupe concatenated rows), UnionAll, Intersect (distinct rows in both), Except (distinct rows in left not in right). Column types already unified by planner.
  - `Empty`: zero rows with Rel.schema columns.
- Statements:
  - `Query(rel)` → execute rel → `Outcome.Rows(ResultSet { schema: rel.schema, batch })`.
  - `CreateTable { name, schema, if_not_exists }`: if exists and !if_not_exists → `Catalog Error: Table with name X already exists!`; else `catalog.add_table(Table.new(move name, move schema))` → `Done`.
  - `CreateTableAs { name, query, if_not_exists, or_replace }`: execute query; existing table + !if_not_exists + !or_replace → catalog error; if or_replace and exists: remove then add; add as `Table` with query schema and batch; `Done`.
  - `DropTable { name, if_exists }`: missing + !if_exists → catalog error; remove; `Done`.
  - `Insert { table, source }`: find table (missing → catalog error); execute source rel; for each row push values into table columns in order via `Table.push_row` (coerces to column type; conversion errors fail the statement; DuckDB leaves table unchanged on error — validate all rows by building the appended batch first, then commit to the table). `Done`.
- Tests: `exec/exec_tests.blood`, hand-built plans, catalog with a table; covers filters, arithmetic semantics, aggregates + group by + null groups, joins incl. null padding, order/null placement, limit/offset, distinct, set ops, DDL/DML, error paths.

### `cli` (lane F, later) — `namespace bd.cli`, package `cli` (entry `bd.cli.main`)
`bloodduck [-c SQL] [--csv] [SQL]` plus a line-oriented REPL on stdin. Prints DuckDB-style box tables (default) or CSV (`--csv`, header row, RFC4180 quoting, NULL as empty). Errors: `Error: <message>` on stderr, exit 1. `-c` runs all statements and prints the rows of each query. REPL prompts `D `, supports `.quit`/`quit` and multi-line statements ending in `;`.

## Parity target (v0.1)

In scope: SELECT (projection, WHERE, GROUP BY, HAVING, ORDER BY, LIMIT/OFFSET, DISTINCT), INNER/LEFT/RIGHT/FULL/CROSS joins, CTEs, UNION [ALL]/INTERSECT/EXCEPT, VALUES, CASE, CAST/TRY_CAST, BETWEEN, LIKE/ILIKE, IN (list), IS [NOT] NULL, scalar functions list, aggregates COUNT/SUM/AVG/MIN/MAX/FIRST (+DISTINCT, FILTER), CREATE TABLE [IF NOT EXISTS], CREATE TABLE AS, DROP TABLE, INSERT (VALUES + SELECT), read_csv/read_parquet table functions.

Out of scope, documented not hidden: compression codecs, WAL/transactions, indexes, ALTER/UPDATE/DELETE, window functions, PIVOT, ATTACH, extensions, prepared statements, `.duckdb` file format read/write, correlated/uncorrelated scalar subqueries and IN (subquery) unless cheap.
