# P2 — parser/grammar completion and catalog model: design + gap ledger

Status: **design and gap ledger only** (2026-12-24). No code, test, or fixture was
modified by this lane. Repo `/home/garrett/workspace/buckdb` at `aaaa716` (`main`);
working tree had uncommitted P1a edits (`types`, `parser`, `planner`, `functions`,
`exec`, `storage`) while this was written, so line numbers drift — entries below
cite symbols, not just lines. P1a fixed the `DOUBLE PRECISION` alias and `CHAR(3)`
failures cited in §1.4/TY-06; line refs below were refreshed against the P1a tree.

Oracle: `/home/garrett/.venvs/duckdb-2.0/bin/python` (`duckdb.__version__ == '2.0.1'`,
`version()` = `v2.0.1 / 8d78114e90 / Cyanoptera`). Grammar source: DuckDB
`v2.0.1` tree at `/tmp/duckdb-src-201` (PEG grammar under
`src/parser/peg/grammar/statements/*.gram` + `keywords/*.list`, transformers under
`src/parser/peg/transformer/`, default views in
`src/catalog/default/default_views.cpp`).

Probe artifacts (scratch, not committed): `/tmp/p2probe/probe.py` (`out_stmts.txt`),
`probe2.py` (`out_expr.txt`), `probe3.py` (`out3.txt`), `probe4.py` (`out4.txt`),
`probe5.py` (`out5.txt`), `probe6.py` (`out6.txt`), `run*.py` runners,
`failmap.txt` (per-failing-statement map of the sqllogictest baseline), `slt_all.txt`.
Every "current" claim in §5 is backed by a probe run or a code read; every "2.0.1"
claim by an oracle probe or the grammar file named.

Baseline gates at this commit:
- `blood test parser` → `ok listed=0 picked=79 executed=0 passed=79 failed=0 skipped=0 refused=0 cached=79`.
- `python3 tests/sqllogictest.py --json` (recorded in `docs/v20-p0-slt.md`, re-run
  verbose here): `tests=573 files=49 pass=356 fail=215 skip=2`; classes:
  `error:Parser Error=96`, `error:Catalog Error=45`, `error_message_mismatch=35`,
  `result_mismatch=21`, `unexpected_success=8`, `error:Binder Error=8`,
  `error:Not implemented Error=1`, `timeout=1`.
- `bloodduck-bin --version` → `bloodduck 0.1.0`; parser/catalog code unchanged since
  05:34 while the binary is 17:52, so parser/catalog probes reflect the current tree.

---

## 0. Audit corrections and non-gaps (verified)

The 2026-12-24 engine audit (`docs/audits/duckdb-2.0-missing-engine.md`) is the base
inventory. These rows were wrong or imprecise; this ledger supersedes them:

| Audit claim | Verified 2.0.1 / buckdb fact |
|---|---|
| `TRUNCATE` multiple tables supported | 2.0.1 grammar `TruncateStatement <- 'TRUNCATE' 'TABLE'? BaseTableName TruncateOptions?`; probe `TRUNCATE a, b` → `Parser Error: syntax error at or near ","`. `TRUNCATE TABLE a` → ok (returns a `Count` row `0`). `TRUNCATE t CASCADE` parses → `NotImplemented: TRUNCATE ... CASCADE is not implemented`. |
| Statement list omitted `CREATE FUNCTION` | 2.0.1 `CreateMacroStmt <- MacroOrFunction ...`, `MacroOrFunction <- 'MACRO' / 'FUNCTION'`; probe `CREATE FUNCTION add1(x) AS x + 1` → ok; `DROP FUNCTION f` → ok. `FUNCTION` is an alias of `MACRO`, scalar or table. |
| `CREATE OR REPLACE TYPE` rejected | 2.0.1 probe `CREATE OR REPLACE TYPE e AS ENUM ('a','b')` → ok. Buckdb rejects it (`OR REPLACE is not supported for CREATE TYPE`, `parse.blood:508`). |
| `CREATE TYPE ... AS ENUM (SELECT ...)` unsupported in 2.0 | Probe `CREATE TYPE e AS ENUM (SELECT * FROM (VALUES ('a'),('b')))` → ok; `duckdb_types().labels = ['a','b']`. Grammar `EnumSelectType <- 'ENUM' Parens(SelectStatementInternal)`. |
| `ALTER VIEW` has more forms / `ALTER VIEW` AS/query | 2.0.1 grammar `AlterViewStmt <- 'VIEW' IfExists? BaseTableName RenameAlter`; probe `ALTER VIEW v RENAME TO w` ok; `ALTER VIEW v AS SELECT ...` → Parser Error; `ALTER VIEW v RENAME COLUMN a TO b` → Parser Error. |
| `ALTER SEQUENCE` options / rename work | 2.0.1 parses both; binder returns `Not implemented Error: ALTER SEQUENCE option not yet supported` and `Renaming sequences is not yet supported`; `ALTER SEQUENCE seq RESTART WITH 3` is a syntax error. `ALTER SCHEMA s RENAME TO s2` parses → `Not implemented Error: Altering schemas is not yet supported`. `ALTER DATABASE` grammar is only `'DATABASE' IfExists? Identifier 'SET' 'ALIAS' 'TO' Identifier`. |
| `CREATE SCHEMA s.t` nested schema works | Probe `CREATE SCHEMA a.b` → `Catalog Error: "a" is not a catalog or schema`; it is `catalog.schema`, only valid for an attached catalog: `ATTACH ':memory:' AS d2; CREATE SCHEMA d2.s` → ok. |
| `U&'...'` token uncertainty | Not supported by 2.0.1: `SELECT U&'d\0061t...'` → `Binder Error: Referenced column "U" was not found`. Non-gap. |
| `0x10`, `0b101` numeric literals | 2.0.1 returns `0` for both; they are parsed as `0` with implicit alias `x10` / `b101` (same as buckdb: header `x10`, value `0`). The real numeric gap is `1_000_000` (oracle 1000000; buckdb returns `1` aliased `_000_000`), `.5` and `1.`. |
| Internal views = 33 (22 pg_catalog + 11 information_schema) | Probe: **47** internal views = 22 `pg_catalog` + 11 `information_schema` + 14 default-schema views (`duckdb_tables`, `duckdb_columns`, `duckdb_constraints`, `duckdb_databases`, `duckdb_indexes`, `duckdb_schemas`, `duckdb_types`, `duckdb_views`, `duckdb_logs`, `pragma_database_list`, `sqlite_master`, `sqlite_schema`, `sqlite_temp_master`, `sqlite_temp_schema`). Source: `default_views.cpp`. `duckdb_tables()` is a table function; `main.duckdb_tables` is a view over it. |
| `duckdb_optimizers()` 46 | Probe count **47**. `duckdb_functions()` rows **3327**: scalar 1781, aggregate 1177, table 174, macro 140, table_macro 4, pragma 38, window 13. `duckdb_keywords()` 508; `duckdb_settings()` 167; loaded extensions 4 (`core_functions`, `icu`, `json`, `parquet`); 32 total. |
| `POSITIONAL/ASOF/SEMI/ANTI/NEAREST` absent | Absent *and* silently misparsed: `SEMI`, `ANTI`, `ASOF`, `POSITIONAL`, `NEAREST` are consumed as a table alias by `opt_alias` (`parse.blood:364-373`), then the normal `JOIN` parses as INNER. Probe with `a=(1,2)`, `b=(2)`: `SELECT * FROM a ANTI JOIN b USING (x)` → 2.0.1 `[1]`, buckdb `[2]`. `ASOF JOIN ... ON a.t >= b.t` → `Binder Error: Referenced table "a" not found!` because `a` was aliased `asof`. This is a correctness bug, not a missing feature. |
| Dependency tracking blocks view drops | Views are **lazy-bound**: `DROP TABLE t` with `CREATE VIEW v AS SELECT * FROM t` succeeds; `SELECT * FROM v` then fails `Catalog Error: Table with name t does not exist!`. Views do not appear in `duckdb_dependencies()` (probe: one row only, table↔index). Dependencies *are* enforced for schema entries, types used by tables, indexes on columns/table rename, FK parents. |
| `duckdb_secret_types` / secrets | `CREATE SECRET s (TYPE S3, ...)` works; `duckdb_secret_types()` lists only `http`. 2.0.1 default `default_secret_storage = 'local_file'`, so `CREATE SECRET` is persistent by default and `CREATE SECRET` without `TYPE` errors `secret must have a type defined`. Probe side effect `~/.duckdb/stored_secrets/s.duckdb_secret` was removed; use `TEMPORARY SECRET` or isolated `secret_directory` in future probes. |
| Triggers "2.0 new, L/XL" | 2.0.1 parses the full grammar but only **statement-level AFTER** triggers execute: `CREATE TRIGGER tr AFTER INSERT ON t FOR EACH STATEMENT INSERT INTO log VALUES (1)` fires; `AFTER DELETE ... FOR EACH STATEMENT` fires; `BEFORE INSERT ... FOR EACH ROW` → `Not implemented Error: BEFORE FOR EACH ROW triggers are not yet supported`; row triggers need `NEW`/`OLD` references (`FOR EACH ROW trigger ... must reference at least one NEW or OLD column`, binder error). |
| `CREATE VIEW` column list missing in audit | `CREATE VIEW v(x) AS SELECT a FROM t` supported; fewer aliases than columns allowed (remaining keep query names); more aliases → `Binder Error: More VIEW aliases than columns in query result`; duplicate aliases accepted. `duckdb_views().sql` stores `CREATE VIEW v (x) AS SELECT a FROM t;`. |
| `CREATE TABLE t(cols) AS` / `WITH NO DATA` / `WITH DATA` | CTAS accepts identifier-list column names before `AS` (`CREATE TABLE tbl4(col1, col2) AS SELECT 1, 'hello'`), not typed columns (`CREATE TABLE t(a INT, b INT) AS SELECT 1` → Parser Error); `WITH NO DATA` / `WITH DATA` after the query; fewer names than query columns allowed, more → `Binder Error: Target table has more column names than query result.` Buckdb accepts `(typed cols) AS` and silently drops the list (`create_table_cols_as` probe ok; oracle parser rejects). |

Non-gaps verified already working (keep in regression set): nested block comments
(`/* a /* b */ c */`), line comments, `''`/`""` escapes, `EXTRACT(part FROM expr)`
and `EXTRACT('part' FROM expr)`, `TRY_CAST`, `CAST`, `IN` list/subquery, `EXISTS`,
scalar subquery, `FILTER (WHERE ...)`, `DISTINCT` aggregate args, `GROUP BY
GROUPING SETS/ROLLUP/CUBE` (GROUPING_ID function itself is missing — P4),
`QUALIFY` (but DuckDB additionally rejects QUALIFY without a window function in
SELECT/QUALIFY: probe `SELECT 1 AS a QUALIFY a = 1` → Binder Error in 2.0.1, buckdb
returns a row), `VALUES` in FROM with alias, derived-table column aliases
`t(x,y)`, table-function column aliases, `ORDER BY ... NULLS FIRST/LAST`,
`LIMIT/OFFSET` expressions, `SELECT ALL`, `JOIN ... USING ('x')`, `UNION/INTERSECT/
EXCEPT` basic, `CREATE OR REPLACE VIEW`, `IF NOT EXISTS`, multi-statement `-c`.

---

## 1. DuckDB 2.0.1 ground truth (what the parser must mirror)

### 1.1 Statement grammar (40 `.gram` files, `TopLevelStatement` order)

`common.gram` lists 34 alternatives: ExternalResource, ExtensionRepository,
Create, Select, Set, Pragma, Call, Insert, Drop, Copy, Explain, Update, Prepare,
Execute, Alter, Transaction, Delete, Attach, Use, Detach, Checkpoint, Vacuum,
Reset, Export, Import, Comment, Deallocate, Truncate, Load, Install,
UpdateExtensions, Analyze, MergeInto, Connect, Disconnect. Each has a `.gram` file
under `src/parser/peg/grammar/statements/` (e.g. `create_table.gram`,
`create_macro.gram`, `create_view.gram`, `create_type.gram`, `create_sequence.gram`,
`create_index.gram`, `create_secret.gram`, `create_trigger.gram`,
`create_schema.gram`, `alter.gram`, `drop.gram`, `insert.gram`, `update.gram`,
`delete.gram`, `copy.gram`, `merge_into.gram`, `pivot.gram`, `set.gram`,
`transaction.gram`, `prepare.gram`, `execute.gram`, `deallocate.gram`,
`attach.gram`, `use.gram`, `detach.gram`, `checkpoint.gram`, `vacuum.gram`,
`analyze.gram`, `load.gram`, `install.gram`, `comment.gram`, `describe.gram`,
`explain.gram`, `external_resource.gram`, `connect.gram`, `load.gram`). P2 should
mirror the grammar node names and error shape rather than inventing syntax.

### 1.2 Keyword model

2.0.1 has 508 keywords with categories in
`src/parser/peg/grammar/keywords/`: `reserved_keyword.list` (75),
`unreserved_keyword.list` (342), `column_name_keyword.list` (54),
`type_name_keyword.list` (31), `func_name_keyword.list` (29),
`bare_label_keyword.list` (358). The *categories*, not a flat reserved list, decide
what may be an alias, a column name, a function name without `(`, or a type name.
Buckdb instead has two hardcoded arrays (`RESERVED_ALIAS` 56 at `parse.blood:36`,
`RESERVED_EXPR` 34 at `:39`) plus ad-hoc special cases in `parse_primary`
(`cast`/`try_cast` always take `(` at `:1623-1632`, so `SELECT try_cast FROM
try_cast` fails while 2.0.1 accepts it as an identifier/table: probe). Every new
keyword must be slotted into the right category or existing identifiers regress.

### 1.3 Expression grammar (16 levels)

From `expression.gram` (lowest→highest): `OR`; `AND`; `NOT`; `IS [NOT]
TRUE/FALSE/NULL/UNKNOWN`, `ISNULL`, `NOTNULL`; `IS [NOT] DISTINCT FROM`;
comparisons (`=`, `==`, `!=`, `<>`, `<`, `>`, `<=`, `>=`); `BETWEEN/IN/LIKE`
(`BETWEEN [ASYMMETRIC]`, `LIKE/ILIKE/GLOB/SIMILAR TO/~/~*/!~/!~*/~~/~~*/!~~/
!~~*/~~~` with `ESCAPE`, `IN (...)`/`IN (subquery)`); other operators
(`ANY/ALL/SOME`, `@`, `^@`, `<->`, `<=>`, `&&`, `@>`, `<@`, `OPERATOR(...)`,
`->`/`->>` JSON chain, custom operator identifiers, `!` postfix); bitwise
(`& | << >>`); tilde prefix (`~`, unary); additive; multiplicative (`* / // %`);
exponentiation (`^ **`); `COLLATE`; `AT TIME ZONE`; unary `- +`; base expression +
indirection (`::`, `.field`, `.method(args)`, slices `[a:b:c]`). Base includes
`#n` positional expressions, `?`, `?n`, `$n`, `$name`, `DEFAULT`, `COLUMNS(...)`,
`LAMBDA ... :`, `TRY(...)`, `ROW(...)`, `GROUPING/GROUPING_ID(...)`,
`SUBSTRING/POSITION/TRIM/OVERLAY` special syntax, `[comprehension FOR x IN list IF
cond]`, `ARRAY[...]`, `ARRAY(subquery)`, `{struct}`, `MAP {k: v}`, `INTERVAL`
forms, `TYPE 'literal'` (any type), `CASE`, `CAST/TRY_CAST`, and subqueries.

Note `^` is **exponentiation** in DuckDB (`SELECT 2 ^ 3` → `8.0`), not xor;
`6 ^ 3` → `216.0`; `6 & 3` → 2; `~6` → -7; `5!` → 120. `//` already works in
buckdb. `<=>` and `@` parse as operators but have no default binding for ints in
2.0.1 (probe: `No function matches ... '@(INTEGER_LITERAL, INTEGER_LITERAL)'`),
so parser support only.

### 1.4 Type-name grammar (`common.gram`)

`Type <- TypeVariations ArrayBounds*`; `TimeType` = `TIME|TIMESTAMP [TypeModifiers]
[WITH|WITHOUT TIME ZONE]`; `IntervalType` = `INTERVAL [range/to-list | simple]`;
`BitType` = `BIT [VARYING] [(n)]`; `GeometryType` = `GEOMETRY [(expr)]`;
`VariantType`; `NumericType` (`DOUBLE PRECISION`, `FLOAT [(p)]`, `DEC/DECIMAL/
NUMERIC [(p,s)]`); `SimpleType` = `CHARACTER VARYING/CHAR VARYING/NATIONAL CHAR/
NCHAR/VARCHAR [modifiers]` or `QualifiedTypeName` (`catalog.schema.type`);
`RowType` = `ROW|STRUCT (...)`; `UnionType` = `UNION (...)`; `MapType`; `TupleType
<- TUPLE (...)`; `SetofType`; `ArrayBounds` = `[expr?]` or `ARRAY`/`ARRAY[...]`.
Buckdb flattens all of this into one lowercased `str` (`parse_type_name`,
`parse.blood:2015-2102`) and `resolve_type_go` (`planner/bind_expr.blood:786-914`)
has no multiword, qualified, tuple, bound, or expression-modifier representation.
P1a fixed the cited `SELECT 1::DOUBLE PRECISION` alias bug (now `1.0`, no stray
`precision` column) and `'a'::CHAR(3)` (now `VARCHAR` `a`). Remaining verified
failures: `SELECT typeof([1,2,3]::INT[3])` → `INTEGER[]` vs oracle `INTEGER[3]`;
`::TIMESTAMP WITH TIME ZONE` → syntax error.

### 1.5 Catalog / introspection surface (probed)

- `duckdb_databases()`: `memory` (main, oid 20746), `system` (0), `temp` (22528).
- `duckdb_schemas()`: `memory.main`, `memory.<user>`, `system.information_schema`,
  `system.main`, `system.pg_catalog`, `temp.main`; columns `oid, database_name,
  database_oid, schema_name, comment, tags, internal, sql, parent_schema,
  parent_schema_oid`.
- Table functions (38 `duckdb_*`): approx_database_count, available_metrics,
  columns, connection_count, constraints, coordinate_systems, databases,
  dependencies, dialects, eviction_queues, extension_repositories, extensions,
  external_file_cache, external_resource_types, external_resources, functions,
  grammar_extensions, indexes, keywords, live_query_metrics, log_contexts, logs,
  memory, optimizers, prepared_statements, schemas, secret_type_parameters,
  secret_types, secrets, sequences, settings, table_sample, tables,
  temporary_files, triggers, types, variables, views.
- `pragma_*` table functions (9 names): `pragma_collations`,
  `pragma_database_size`, `pragma_metadata_info`, `pragma_platform`, `pragma_show`,
  `pragma_storage_info`, `pragma_table_info`, `pragma_user_agent`,
  `pragma_version`; in `duckdb_functions()` there are 38 rows with
  `function_type='pragma'`.
- Column sets are fixed contracts (see §5 CT rows; probe `out4.txt`): e.g.
  `duckdb_tables()` 17 columns including `comment VARCHAR, tags
  MAP(VARCHAR,VARCHAR), has_primary_key BOOLEAN, estimated_size BIGINT,
  column_count BIGINT, index_count BIGINT, check_constraint_count BIGINT, sql
  VARCHAR`; `duckdb_columns()` 21 columns including `column_default,
  is_nullable, data_type, numeric_precision, numeric_scale, tags, is_generated,
  generation_expression`; `duckdb_constraints()` 15 columns `constraint_index,
  constraint_type, constraint_text, expression, constraint_column_indexes,
  constraint_column_names, constraint_name, referenced_table,
  referenced_column_names`; `duckdb_dependencies()` 7 columns (`classid, objid,
  objsubid, refclassid, refobjid, refobjsubid, deptype`).
- Internal views: 47 total (`information_schema` 11, `pg_catalog` 22, default
  schema 14), all defined as SQL text in `default_views.cpp`; e.g.
  `information_schema.tables` unions `duckdb_tables()` and `duckdb_views()`;
  `pg_catalog.pg_class` is a real view (47 rows in a fresh DB).
- `SHOW`/`DESCRIBE` result contracts: `SHOW SCHEMAS` = (`database_name`,
  `schema_name`, `current`); `SHOW TABLES` = (`name`); `SHOW ALL TABLES` =
  (`database`, `schema`, `name`, `column_names`, `column_types`, `temporary`);
  `SHOW DATABASES` = (`database_name`); `DESCRIBE t` = (`column_name`,
  `column_type`, `null`, `key`, `default`, `extra`); `SUMMARIZE` = 12 columns
  (`column_name, column_type, min, max, approx_unique, avg, std, q25, q50, q75,
  count, null_percentage`).
- Catalog facts: OIDs are monotonic and **not reused after rollback**
  (`CREATE TABLE t`→22532; txn `CREATE TABLE u` rolled back; next `CREATE TABLE v`
  →22544). `duckdb_tables().sql` is normalized DDL
  (`CREATE TABLE t(a INTEGER DEFAULT(5) NOT NULL);`). `PRAGMA table_info('t')` =
  (`cid, name, type, notnull, dflt_value, pk`); `PRAGMA version` = (`library_version,
  source_id, codename`).
- `current_schemas(true)` on a fresh memory connection = `['main','main','main',
  'pg_catalog']`; `current_database()` = `memory`; `current_schema()` = `main`.
- CREATE SECRET default storage `local_file`; `CREATE SECRET` persists a file in
  `~/.duckdb/stored_secrets`; `TEMPORARY SECRET` stays in memory.

---

## 2. P2 scope boundary

P2 is **not** P3/P5/P7. Its exit gate (`docs/duckdb-2.0-parity-plan.md:77`) is: every
audit §1 statement parse+binds or returns a deliberate `NotImplemented`, and catalog
introspection exists. To keep the phase landable in slices and avoid rewriting the
executor before P3, classify each feature:

| Class | Meaning | Examples |
|---|---|---|
| **A — P2 owns end to end** | parse + AST + bind + catalog/metadata + minimal exec | all DDL/catalog statements (schema/db metadata, table constraints/defaults/generated metadata, views column lists, sequences metadata, indexes metadata, macros catalog/expansion, user types catalog, comments, OIDs, dependency graph, catalog txn undo), name resolution (`db.schema.table`, multi-part columns, search_path/temp), metadata `duckdb_*`/`pragma_*`/`SHOW`/`DESCRIBE`/`SUMMARIZE`/`EXPLAIN` text, `PRAGMA`/`CALL` dispatch, `SET`/`RESET` parse + settings stub, DML grammar/binder for INSERT extensions (DEFAULT/DEFAULT VALUES/BY NAME/OR/ON CONFLICT), `UPDATE FROM`/tuple-set parse+bind (exec slice), `DELETE USING`, `MERGE` parse+NotImplemented, CTAS columns/`WITH DATA`, star expansion (`EXCLUDE/REPLACE/RENAME/COLUMNS`), `GROUP BY ALL`, `ORDER BY ALL`, `#n`, named windows, `DISTINCT ON`, `FETCH/LIMIT %/LIMIT ALL`, `TABLE`, parenthesized queries, CTE column aliases, experimental operators/literals parser, generic type-name parser |
| **B — P2 parse + bind, deliberate NotImplemented (matching DuckDB error where DuckDB also NotImplemented)** | AST/grammar done now, execution later phase | recursive CTE (exec P7), `MATERIALIZED` CTE flag (exec P3), LATERAL (P3/P7), ASOF/NEAREST joins (P7), sampling (P7), PIVOT/UNPIVOT (P7), MERGE exec (P7), `UPDATE FROM` exec if not done in P2 (P7), `DELETE USING` exec (P7), COPY FROM/options (P6), `EXPORT/IMPORT DATABASE` (P6), ATTACH real file DBs (P5), `CONNECT`/`DISCONNECT` (protocol, out of scope), extension repositories/external resources (P8), `LOAD/INSTALL` (P8 no-op/static), triggers row-level (P7), prepared statement execution/plan cache (P3), sequences `nextval` evaluation if mutable-catalog threading slips (P5), lambdas/list comprehensions eval (P3/P4), `query()/query_table()` if table-function options slice slips (P4/W7) |
| **C — parse only (lexer/parser accepts, binder rejects)** | grammar completeness without plan support | niche grammar that DuckDB itself rejects at bind/parse (e.g. `TRUNCATE ... CASCADE`, `CREATE TABLE ... GENERATED ... STORED`, partial index, `CREATE SCHEMA ... WITH (...)`, `ALTER ... ADD CHECK`, `SAVEPOINT`) — match DuckDB's error class/message where practical |

Everything marked `NotImplemented` must be a real `bd.types.DbError.new(.NotImplemented,
...)` from the binder, not a generic parse error; the exit gate and sqllogictest
`statement error <REGEX>Not implemented` tests depend on the class matching.

---

## 3. Target AST and grammar design

### 3.1 Lexer changes (`parser/parse.blood:81-208`, `lex_number :211-244`)

1. Token kinds stay `Word/QIdent/Str/Number/NumberF/Punct/Eof`; add a `keyword_category`
   lookup (generated tables in new `parser/keywords.blood`): `is_reserved_w`,
   `is_col_name_w`, `is_type_name_w`, `is_func_name_w`, `is_bare_label_w`. Replace
   `is_reserved_alias`/`is_reserved_expr` (`:41-54`) with category checks plus
   lookahead. Keep raw-case `raw` (already present) for quoted identifiers / struct
   field names.
2. New string token forms (produce a `Str`-like token with decoded text, plus an
   internal marker for B/X bitstring/blob where needed):
   - `$tag$...$tag$` and `$$...$$` dollar quotes (tag `[A-Za-z_][A-Za-z0-9_]*`; no
     escape processing; closing tag exact) — `SELECT $$abc$$` → `abc`;
     `SELECT $tag$ab'c$tag$` → `ab'c`.
   - `E'...'` escape strings (`\n \t \\ \' \xHH \uHHHH \UHHHHHHHH` at minimum; probe
     `SELECT E'a\nb'` → `a` newline `b`; DuckDB's exact escape table to copy from
     `src/parser/peg`/literal code).
   - `B'0101'` bitstring (yields BIT literal once P1 type lands; AST
     `Literal.BitString(str)` or `Literal.Text` + cast marker);
   - `X'4142'` blob hex (`SELECT X'4142'` → blob `AB`) → `Literal.BlobHex(str)`.
   - Keep `'...'` `''` escaping; treat backslash literally (standard conforming).
3. Numeric literal changes: allow `_` digit separators anywhere between digits
   (`1_000_000` → 1000000); allow leading `.5` (number token if `.` followed by
   digit at expression start) and trailing `1.` (digits followed by `.` not followed
   by digit or identifier); exponent already handled. Do **not** add `0x`/`0b`
   special cases (2.0.1 treats them as `0` + alias; probes confirm buckdb already
   produces identical header/value).
4. Punct/operator tokens: add `#`, `~`, `&`, `|`, `^`, `!`, `?`, `$` (for params;
   dollar-quote handled first), `@`, and multi-char `||`, `<<`, `>>`, `<=`, `>=`,
   `<>`, `!=`, `==`, `::`, `:=`, `=>`, `->`, `->>`, `**`, `//`, `~~`, `~~*`, `!~~`,
   `!~~*`, `~~~`, `~*`, `!~`, `!~*`, `@>`, `<@`, `^@`, `&&`, `<->`, `<=>`. Longest
   match (3-char before 2-char before 1-char). `$` followed by digits/identifier
   is a parameter token; `$tag$`/`$$` is a string token.
5. Add `TokKind.BitStr`, `TokKind.EStr`? The current `Str` slot + a `quote` marker
   is enough; if AST needs to distinguish `B'..'` from `'..'`, add explicit
   `LiteralKind` on `Literal.Text`/new literal variants (see §3.2).
6. Comments/whitespace unchanged (nested block comments already match).

### 3.2 AST (`parser/ast.blood`) — new types

```blood
pub struct ObjectName {            // replaces dotted-in-one-string names
    catalog: Option<str>
    schema: Option<str>
    name: str
}
pub enum NameParts { Unqualified(str), Qualified(Vec<str>) } // binder uses parts for 3/4-part column refs

pub struct TypeName {
    name: ObjectName               // s.mood / d2.s.mood / int
    modifiers: Vec<Expr>           // DECIMAL(10,2), VARCHAR(10), BIT VARYING(5), INTERVAL qualifiers
    args: Vec<TypeName>            // STRUCT/UNION/MAP/TUPLE/ARRAY element types
    fields: Vec<(str, TypeName)>   // STRUCT/UNION named fields (casing preserved)
    bounds: Vec<Option<Expr>>      // INT[3], INT[] (None bound = list)
    with_tz: Option<bool>          // TIMESTAMP/TIME WITH|WITHOUT TIME ZONE
}
```

Statement enum (`Stmt`) additions/reshapes (keep `Query(Query)` first):
- `CreateTable { name: ObjectName, columns: Vec<ColumnDef>, constraints: Vec<TableConstraint>, if_not_exists, or_replace, temp: bool, on_commit: Option<OnCommit>, as_query: Option<Query>, as_columns: Vec<str>, with_data: bool }`
  — folds CTAS into one node or keep `CreateTableAs` with `as_columns`, `with_data`,
  `temp`, `on_commit`, `partitioned_by`, `sorted_by` (recommended: keep both to limit
  binder churn; CTAS gains the missing fields).
- `ColumnDef { name: str, type_name: Option<TypeName>, default: Option<Expr>, not_null: bool, constraints: Vec<ColumnConstraint>, generated: Option<GeneratedCol>, collation: Option<str> }` (replaces `{name, type_name: str}`; `Option` for `CREATE TABLE t(a AS (...))` generated columns).
- `ColumnConstraint` / `TableConstraint { name: Option<str>, kind }`; `kind = PrimaryKey(Vec<str>) | Unique(Vec<str>) | Check(Expr) | ForeignKey { columns, ref_table: ObjectName, ref_columns: Vec<str>, on_update: KeyAction, on_delete: KeyAction }`.
- `GeneratedCol { expr: Expr, stored: bool }` (parser accepts STORED; binder returns
  `InvalidInput: Can not create a STORED generated column!` like 2.0.1).
- `CreateView { name, columns: Vec<str>, query, or_replace, if_not_exists, secure: bool, recursive: bool, temp: bool }`.
- `CreateType { name: ObjectName, def: TypeDef, if_not_exists: bool, or_replace: bool }`; `TypeDef = Enum(Vec<str>) | EnumQuery(Query) | Alias(TypeName)` (STRUCT/UNION expressions parse as `TypeName`).
- `CreateSchema { name: ObjectName, if_not_exists: bool, options: Vec<(str, Option<Expr>)> }`.
- `CreateSequence { name: ObjectName, if_not_exists: bool, start/min/max/increment: Option<Expr>, cycle: Option<bool>, owned_by: Option<ObjectName> }`.
- `CreateIndex { name: Option<str>, table: ObjectName, unique: bool, concurrently: bool, if_not_exists: bool, using: Option<str>, elements: Vec<OrderItem>, where_: Option<Expr>, options: Vec<(str, Option<Expr>)> }`.
- `CreateMacro { name: ObjectName, params: Vec<MacroParam>, table: bool, body: MacroBody, if_not_exists, or_replace }`; `MacroParam { name, ty: Option<TypeName>, default: Option<Expr> }`; `MacroBody = Expr(Expr) | Query(Query)`.
- `CreateSecret { name: Option<str>, in_storage: Option<str>, if_not_exists, temporary: bool, options: Vec<(str, Option<Expr>)> }`.
- `CreateTrigger { name, table: ObjectName, timing: TriggerTiming, event: TriggerEvent, columns: Vec<str>, referencing: Option<TriggerRefs>, for_each_row: bool, body: Box<Stmt>, if_not_exists, or_replace }`.
- `Drop { kind: DropKind, names: Vec<ObjectName>, if_exists: bool, behavior: Option<bool> }` (`DropKind = Table|View|Schema|Index|Sequence|Type|Macro|Function|Secret|Trigger|Collation`); replace `DropTable`/`DropView` or keep wrappers mapping to it.
- `AlterTable { table: ObjectName, action: AlterAction }` with expanded `AlterAction`: `AddColumn { name, type_name: TypeName, default: Option<Expr>, not_null: bool, constraints: Vec<ColumnConstraint>, generated: Option<GeneratedCol>, if_not_exists }`, `DropColumn`, `RenameColumn`, `RenameTable`, `AlterColumn { name, kind: AlterColKind }` (`SetDefault`, `DropDefault`, `SetNotNull`, `DropNotNull`, `Type { ty, using_: Option<Expr>, collation: Option<str> }`), `AddConstraint(TableConstraint)`, `DropConstraint { name, if_exists, behavior }`, `SetPartitionedBy/Reset...`, `SetOptions/ResetOptions`.
- `AlterView { name: ObjectName, if_exists: bool, action: Rename(ObjectName) }`; `AlterSequence`, `AlterSchema`, `AlterDatabase { name, alias }`.
- `Insert { table: ObjectName, alias: Option<str>, or_action: Option<InsertOr { Replace, Ignore }>, by_name: Option<ByName { Name, Position }>, columns: Vec<str>, overriding: Option<Overriding>, source: InsertSource, on_conflict: Option<OnConflict>, returning: Vec<SelectItem> }`; `InsertSource = Values(Vec<Vec<Expr>>) | Query(Query) | DefaultValues`.
- `OnConflict { target: Option<ConflictTarget>, action: OnConflictAction }` (`DoNothing | DoUpdate { assignments: Vec<SetItem>, where_: Option<Expr> }`).
- `Update { table, alias, assignments: Vec<SetItem>, from: Vec<TableRef>, where_, returning }`; `SetItem = Single { col: Vec<str>, expr } | Tuple { cols: Vec<str>, expr }`.
- `Delete { table, alias, using_: Vec<TableRef>, where_, returning }`.
- `Truncate { table: ObjectName, behavior: Option<bool> }` (parser accepts only one table; `CASCADE/RESTRICT` produced then binder NotImplemented).
- `Merge { target, alias, using_: TableRef, on: Expr, clauses: Vec<MergeClause>, returning }`.
- `Copy { source: CopySource, direction: CopyDirection, target: CopyTarget, options: Vec<(str, Option<Expr>)>, legacy_delim: Option<str> }`; `CopySource = Query(Query) | Table { name: ObjectName, columns: Vec<str> }`; `target` either a path expression/identifier or database names for `COPY FROM DATABASE`; keep `CopyDatabase` fields.
- `Attach { path: Expr, alias: Option<str>, or_replace, if_not_exists, options: Vec<(str, Option<Expr>)> }`, `Detach { name: str, if_exists: bool }`, `Use { catalog: Option<str>, schema: Option<str> }`.
- `Set { scope: Option<Scope>, target: SetTarget, values: Vec<Expr> }`, `SetTarget = Setting(str) | Variable(str) | Schema(str) | TimeZone(Expr)`; `Reset { scope: Option<Scope>, target: ResetTarget }`.
- `Pragma { name: str, args: Vec<Expr> }` | `PragmaAssign { name: str, values: Vec<Expr> }`.
- `Call { name: ObjectName, args: Vec<Expr> }`.
- `ExportDatabase { path: str, options: Vec<(str, Option<Expr>)> }`, `ImportDatabase { path: str }`.
- `Transaction { kind: TransactionKind }` (`Begin { read_only: Option<bool> } | Commit | Rollback`).
- `Checkpoint { force: bool, db: Option<str> }`, `Vacuum { options: Vec<str>, target: Option<ObjectName> }`, `Analyze { verbose: bool, target: Option<ObjectName>, columns: Vec<str> }`.
- `Comment { kind: CommentKind, target: ObjectName, value: Option<str> }`.
- `Explain { analyze: bool, options: Vec<(str, Option<Expr>)>, stmt: Box<Stmt> }`.
- `Describe { target: DescribeTarget, query: Option<Query>, verbose: bool }`, `Show { target: ShowTarget }` (or lower SHOW/DESCRIBE/SUMMARIZE to query specs in binder; see §4.4), `Summarize { query: Option<Query>, table: Option<ObjectName> }`.
- `Prepare { name: str, types: Vec<TypeName>, stmt: Box<Stmt> }`, `Execute { name: str, args: Vec<Expr> }`, `Deallocate { name: str }`.
- `Load/Install/UpdateExtensions/Connect/Disconnect/ExternalResource/CreateExtensionRepository` — represent as a small `Stmt.Utility { kind: str, options: Vec<(str, Option<Expr>)> }` **or** dedicated variants; recommended dedicated minimal variants only for Load/Install (P8 uses them), and parse-acknowledge + binder `NotImplemented` for repository/external-resource/CONNECT (no plan model needed in P2).
- `CreateTableAs` (existing) gains `as_columns: Vec<str>`, `with_data: bool`, `temp`, `on_commit`, `partitioned_by: Vec<Expr>`, `sorted_by: Vec<OrderItem>`.
- `Cte { name: str, columns: Vec<str>, materialized: Option<bool>, query: CteBody }`, `CteBody = Query(Query) | Dml(Box<Stmt>)`; `Query.recursive: bool`.
- `Query { ctes, recursive, body, order_by, limit: LimitClause, offset }`; `LimitClause = None | Limit(Expr) | All | Percent(Expr) | Fetch { count: Option<Expr>, with_ties: bool }`.
- `SetExpr` add `Paren(Query)`, `Table(ObjectName)`; `SetOp { op, all, by_name: bool, .. }`.
- `Select { distinct: DistinctKind, projection: Vec<SelectItem>, from: Vec<TableRef>, where_, group_by: Vec<Expr>, group_by_all: bool, grouping_sets, having, windows: Vec<WindowDef>, qualify, from_first: bool, sample: Option<SampleClause> }`; `DistinctKind = None | All | Distinct | DistinctOn(Vec<Expr>)`; `WindowDef { name: str, spec: WindowSpec }`.
- `SelectItem`: `Star(StarExpr)` (fold `QualifiedStar` into it), `Expr { expr, alias }`; `StarExpr { qualifier: Vec<str>, exclude: Vec<Vec<str>>, replace: Vec<(Expr, str)>, rename: Vec<(str, str)> }`; add `SelectItem.Columns { selector: Expr }` for `COLUMNS(*)`/`COLUMNS('re')`? — `COLUMNS(...)` can be an `Expr.Special` used in projection/filter/having/qualify/order; see §3.2 Expr.
- `TableRef` additions: `Table { name: ObjectName, alias, at: Option<AtClause>, sample: Option<SampleClause> }`; `Subquery { query, alias: Option<str>, columns, lateral: bool, sample: Option<SampleClause> }`; `TableFunction { name: ObjectName, args: Vec<FunctionArg>, alias, columns, lateral: bool, ordinality: bool, sample, at }`; `Join { left, right, kind: JoinKind, constraint, by_type: Option<(str)> }`; `Lateral(Box<TableRef>)`; `Pivot`/`Unpivot` nodes (or `TableRef.Pivot` fields).
- `JoinKind` add `Semi`, `Anti`, `Asof`, `Positional`, `Nearest { approx_exact: Option<...>, k: Option<Expr>, by: Expr }` (parser level; binder maps only supported ones, returns NotImplemented for the rest).
- `FunctionArg` = `Positional(Expr) | Named { name: str, value: Expr }` (reuse for table functions + macros); `Expr.NamedArg` remains for calls.
- `Expr` additions: `Param { kind: ParamKind, index: Option<u64>, name: Option<str> }`, `Positional(u64)` (`#n`), `Lambda { params: Vec<str>, body: Box<Expr> }`, `Slice { base, from, to, step }`, `ListComprehension { expr, vars, list, filter }`, `IsTest { arg, kind: IsTestKind (Null|True|False|Unknown), negated }`, `IsDistinct { left, right, negated }`, `AnyAll { left, op: BinaryOp, quant: AnyAllKind (Any|All), rhs: AnyAllRhs (Subquery(Query) | List(Expr)) }`, `AtTimeZone { arg, zone }`, `Collate { arg, collation }`, `Grouping { id: bool, args }`, `Columns { selector: Expr }`, `Default`, `Tuple(Vec<Expr>)` (existing), `Array(Vec<Expr>)` (for `ARRAY[...]`), `ArraySubquery(Query)` (for `ARRAY(SELECT ...)`), `StructLit`/`MapLit` (existing desugars are fine), `MethodCall { base, name, args }` or desugar to `Func`, `Case`, `Cast` unchanged; `Func` gains `order_by: Vec<OrderItem>`, `ignore_nulls: Option<bool>`, `export_state: bool`, `within_group: Vec<OrderItem>`; `Window` gains `name: Option<str>` / `over_name: Option<str>` and `exclude: Option<WindowExclude>`; `FrameMode` add `Groups`.
- `Literal` additions: `BitString(str)`, `BlobHex(str)`, `EscapeText(str)` (or keep `Text` + tag), `Typed { type_name: TypeName, text: str }` for generic `TYPE 'literal'`, `Interval { value: Expr, unit/qualifier }` or desugar to Cast text at parse (current pattern) with qualifier text appended.
- `OrderItem` / `OrderByAll` flag on Query/Window; `NullsOrder`.

Keep naming close to DuckDB grammar nodes (`ObjectName`, `TypeName`, `ColumnDef`,
`TableConstraint`, `OnConflict`, `StarExpr`, `SampleClause`, `WindowDef`) so the
binder/grammar diff is reviewable against the `.gram` files.

### 3.3 Bound plan (`planner/plan.blood`)

- `Statement` mirrors every new DDL/catalog/txn variant. DDL payloads that also
  live in the catalog should be **shared structs** from `types/catalog.blood`
  (`ColumnSpec`, `TableConstraint`, `IndexDef`, `SequenceOp`, `TxnOp`, `CommentOp`)
  rather than duplicated in `parser`→`planner`→`exec`; `plan.Statement` refers to
  them. This is the main anti-drift decision: catalog metadata is the single model,
  parser AST converts to it in bind, exec applies it.
- Keep existing `Statement` variants' field names where possible (`CreateTable`,
  `CreateTableAs`, `CreateView`, `Insert`, `Update`, `Delete`, `Truncate`,
  `AlterTable`, `Copy`, `Query`) and add fields; add new variants for new families.
  `Insert` unifies to one `Statement.Insert { table, source, returning, ... }`;
  `Statement.CreateView` adds `columns: Vec<str>, secure, recursive, temp`.
- `ExprKind` additions: `Tuple(Vec<Expr>)`, `SequenceNext { name: str }` (or
  `Func("nextval")` special-cased), `Param { kind, ordinal }`, `IsDistinct`,
  `AnyAll`, `AtTimeZone`, `Collate`, `Lambda { params, body }` (only if bound in
  P2; otherwise parser+bind NotImplemented), `Slice` (lower to `list_slice` if the
  function exists; else `Func("list_slice", ...)` plan node is fine and P4 registers
  the function), `Default` is resolved during binding (never reaches plan),
  `Columns` is expanded during binding. `ExprKind.SequenceNext` is a plan node only
  when sequences are evaluated semantically; metadata/DDL does not need it.
- `Node` additions only for bind-time constructs that cannot be lowered to existing
  nodes: `Values` already covers metadata tables; star/`GROUP BY ALL`/`DISTINCT ON`
  lower to existing `Project/Window/Filter/Aggregate`; `TableFunction` needs
  `args` generalized to named args + options, and a `Node.Sample` / `Node.Lateral`
  only when P7/P3 executes them (P2 binds to NotImplemented before planning them).
- `Rel`/`Schema` unchanged; `Expr.ty` must handle new logical types from P1.
- `render.blood`: every new AST construct needs a rendering path because
  `Statement.CreateView` stores `render_query(query)` (`bind.blood:276-279`) and
  `render_query` is the only persisted view representation. Add round-trip tests
  (`parse(render(parse(sql)))` equivalence on shapes) for every construct accepted
  in a view body. `render_ident` must quote new keyword-category names; `render`
  must emit CTE columns/materialized, window clauses, star modifiers, `#n`, params,
  etc. Risk: a view created with a construct whose renderer drops a clause corrupts
  stored SQL silently (no error until view use).

### 3.4 `parser/parse.blood` structural split (enables disjoint lanes)

`parse.blood` is one 2,097-line file; any two parser slices conflict. Before the
grammar slices, do a **pure move** (no behavior change, one commit, parser gate):
- `parser/lex.blood` — token types, keyword tables import, `lex`, `lex_number`
- `parser/parse_stmt.blood` — statement dispatch + DDL/utility statements
- `parser/parse_query.blood` — Query/Select/from/joins/CTEs/setops/windows
- `parser/parse_expr.blood` — expression ladder, special functions, literals
- `parser/parse_type.blood` — `TypeName` parser
All stay `namespace bd.parser` (same package `parser`, like `types` already spans
`types.blood` + `int128.blood`); parser callers keep calling `bd.parser.parse_sql`.
Then each slice owns distinct parser files. Gate: `blood test parser`,
`blood test planner`, `blood check`, parity.

---

## 4. Catalog model design

### 4.1 Current state (verified)

- `struct Catalog { tables: Vec<Table>, views: Vec<View>, enums: Vec<EnumType> }`
  (`types/types.blood` symbol `Catalog`; grep shows the literal is constructed only
  in `Catalog.new`). Flat single namespace; table names are arbitrary strings
  including dotted names (`parse.blood:1246-1253`), lookup is linear with a
  case-insensitive second pass (`Catalog.find` exact; `bind.blood:413-426`
  `catalog_lookup`; `view_lookup :359-372`). `Catalog.find_enum`/`resolve_enum`
  use ASCII lower compare.
- `Table { name, schema: Schema, batch: Batch }`; `Table.new` is the only
  constructor except `storage/parquet_reader.blood:511` which builds a literal
  (`Table { name, schema, batch }`). Callers: `exec/exec.blood:3453,3480`,
  `storage/duckdb_reader.blood:1017`, `storage/csv_reader.blood:133`.
  No OID, schema/db, owner, comment, constraints, defaults, generated columns,
  indexes, stats, persistence, temp flag, or SQL text.
- `View { name, sql }` (`View.new`; constructed in `exec/exec.blood:3751,3757`);
  no column list, schema, OID, comment, secure/recursive, dependencies; binding
  reparses SQL on every reference (`bind.blood:1437-1470`) with an `active` list
  for recursion detection.
- `EnumType { name, labels }` global only (`Catalog.add_enum`, `resolve_enum`);
  no schema, OID, structured/union types, or `DROP TYPE`.
- `CreateTable` binder builds `Schema` from `ColumnDef { name, type_name }` only
  (`bind.blood:64-75`); parser `skip_column_constraints` (`parse.blood:581-591`)
  discards DEFAULT/NOT NULL/PK/UNIQUE/CHECK/REFERENCES/GENERATED silently. Probe:
  `CREATE TABLE t(a INT DEFAULT 5, b INT); INSERT INTO t(b) VALUES (1); SELECT a,b
  FROM t` → buckdb `,1` (NULL) vs 2.0.1 `5,1`; `CREATE TABLE t(a INT PRIMARY KEY)`
  + duplicate insert succeeds in buckdb, 2.0.1 `Constraint Error: Duplicate key`.
- DDL execution mutates this catalog in place (`exec/exec.blood:3434-3799`);
  no transaction boundary or rollback (`exec/exec.blood:3434` has no txn arg;
  `execute(mut catalog, stmt)` per statement; CLI `cli/main.blood:67` / REPL
  `cli/repl.blood:8` / `bux_backend/backend.blood:109` each own a `Catalog`).
  `CreateTable` lacks `or_replace` (probe `CREATE OR REPLACE TABLE t(a INT)` on
  existing t → Catalog Error; CTAS has it and works).
- `exec/exec.blood` directly indexes `catalog.tables[idx]` in `run_rel_m`
  (`:3229`), scan arm, Insert/Update/Delete/Truncate/AlterTable arms
  (`:3504-3736`) and `run_insert`-like code; any `Catalog` change that removes or
  repack tables with different indices breaks exec. Design below keeps `tables`,
  `views`, `enums` vectors as the storage arrays (names resolved through the new
  schema layer).
- `planner/scope.blood` `Scope.add(alias, schema)` takes one alias + schema;
  multi-part column refs are `Expr.Column { table: Option<str>, name }` only
  (parser emits two-part `w.col` at `parse.blood:1651-1655`, otherwise treats
  `a.b.c` badly: `SELECT t.t.t FROM t.t` fails Catalog/Binder).
- No system catalog views: `duckdb_tables()`, `pragma_table_info`, `SHOW`,
  `DESCRIBE`, `EXPLAIN` all parse-fail today.

### 4.2 Target structures (new file `types/catalog.blood`, namespace `bd.types`)

Move `Table`, `View`, `Catalog`, `EnumType`, and all `Catalog.*` methods out of
`types/types.blood` into `types/catalog.blood` as a **pure move** first (after P1a
lands, to avoid editing the same struct concurrently). Then extend:

```blood
pub struct ObjectName { catalog: Option<str>, schema: Option<str>, name: str }
// canonical string key for exec compatibility: "db.schema.name" or "schema.name";
// helper canonical(catalog) -> str

pub struct DatabaseEntry {
    name: str, oid: u64, path: Option<str>, typ: str,   // duckdb, sqlite, postgres...
    comment: Option<str>, internal: bool, readonly: bool,
    options: Map<str, str>,                              // encrypted/cipher/attach options
}
pub struct SchemaEntry {
    database: str, name: str, oid: u64, parent: Option<str>,
    comment: Option<str>, internal: bool, sql: Option<str>,
}
pub struct SequenceDef {
    database: str, schema: str, name: str, oid: u64,
    start: i64, min: i64, max: i64, increment: i64, cycle: bool,
    last_value: Option<i64>, temporary: bool, comment: Option<str>, sql: str,
}
pub struct IndexDef {
    database: str, schema: str, name: str, oid: u64,
    table: str, unique: bool, primary: bool,
    expressions: Vec<str>,       // rendered index expressions
    sql: str, comment: Option<str>,
}
pub struct MacroDef {
    database: str, schema: str, name: str, oid: u64,
    params: Vec<MacroParam>,     // name, optional type, optional default
    table: bool,                 // function_type table_macro vs macro
    body_sql: str,               // rendered body (macro_definition)
    sql: str, comment: Option<str>,
}
pub enum UserTypeKind { Enum(Vec<str>), Struct(Vec<Field>), Union(Vec<Field>), Alias(LogicalType) }
pub struct UserType {
    database: str, schema: str, name: str, oid: u64, kind: UserTypeKind,
    comment: Option<str>, sql: str,
}
pub struct ColMeta {
    comment: Option<str>, default: Option<Expr>, default_sql: Option<str>,
    generated: Option<Expr>, generated_sql: Option<str>, is_generated: bool,
}
pub struct TableConstraint {
    index: u64, name: Option<str>, kind: ConstraintKind,
    sql: str, expression_sql: Option<str>, column_indexes: Vec<u64>,
    column_names: Vec<str>, referenced_table: Option<str>, referenced_columns: Vec<str>,
}
pub enum ConstraintKind { NotNull, PrimaryKey, Unique, Check(Expr), ForeignKey }
pub struct Dependency { classid: u64, objid: u64, objsubid: u32, refclassid: u64, refobjid: u64, refobjsubid: u32, deptype: str }
pub struct SecretEntry { ... } // P8; parse AST only in P2
pub struct TxnState { active: bool, undo: Vec<CatalogUndo>, data_undo: Vec<DataUndo> }
```

Extend existing structs (constructor touch points limited):
- `Table` add `database: str`, `schema_name: str`, `oid: u64`, `comment:
  Option<str>`, `tags: Map<str,str>`, `temporary: bool`, `sql: str`,
  `constraints: Vec<TableConstraint>`, `col_meta: Vec<ColMeta>`,
  `index_ids: Vec<u64>`. Only `Table.new` and the one literal at
  `storage/parquet_reader.blood:511` need defaults (`database: "memory"`,
  `schema_name: "main"`, `oid: 0`, empty meta, `sql: ""`).
- `View` add `database`, `schema_name`, `oid`, `columns: Vec<str>`, `comment`,
  `secure: bool`, `recursive: bool`, `temporary: bool`, `sql: str` (existing `sql`
  is body; keep `sql` as full CREATE text or keep body + add `create_sql`; simpler:
  keep `sql` = rendered `CREATE VIEW ...`? Existing `bind.blood:1437` reparses
  `vsql` expecting a query statement; keep `sql` as query text and add
  `columns`, `database`, `schema_name`, `oid`, `comment`, `secure`, `recursive`,
  `temporary`; metadata `sql` column synthesized as `CREATE VIEW ...`).
- `Catalog` add: `databases: Vec<DatabaseEntry>`, `schemas: Vec<SchemaEntry>`,
  `sequences: Vec<SequenceDef>`, `indexes: Vec<IndexDef>`, `macros: Vec<MacroDef>`,
  `types: Vec<UserType>` (replace `enums` storage; keep `find_enum`/`add_enum`/
  `resolve_enum` methods delegating for callers), `deps: Vec<Dependency>`,
  `next_oid: u64`, `default_db: str`, `default_schema: str`,
  `search_path: Vec<str>`, `txn: TxnState`. `Catalog.new()` seeds:
  databases `memory` (oid 20746? arbitrary ≥20000; tests shouldn't assert exact
  values, use stable ordering), `temp` (internal, main schema), `system` (internal,
  `main` + `information_schema` + `pg_catalog`); schemas; `next_oid = 20000`.
  If a metadata test asserts OIDs numerically, set `next_oid` matching DuckDB's
  observed floor; otherwise only stability/ordering is contractual.
- Because `Catalog` is passed by value to binder/exec (borrow), adding vectors is
  cheap; `Catalog.new()` is the only literal builder (tests use it).

### 4.3 Name resolution

Introduce `planner/name_resolve.blood` (new file) used by `bind.blood` and
`bind_expr.blood`:

1. Parser preserves source parts in `ObjectName`/`TableRef`; binder receives
   `db: Option<str>, schema: Option<str>, name: str`. Canonical keys:
   - table/view/sequence/index/type/macro: database + schema + name, each compared
     ASCII case-insensitively for unquoted identifiers; quoted identifiers keep
     case but lookup is still case-insensitive in duckdb? Probe `CREATE TABLE "T"`
     stored `T`; `SELECT * FROM "T"` works; `SELECT * FROM t` also works (2.0.1
     lowercases unquoted request and folds). Store original `name` for output and a
     folded key for lookup (do not lowercase stored names).
2. Search path for unqualified names: `temp.<default_schema>` (if temp table exists),
   current schema (default `main`), `main`, then `pg_catalog` for functions/types;
   `SET search_path='s'` makes `only_in_s` resolve (probe). `USE s` sets current
   schema for the session (probe). `USE db.main` sets database+schema.
3. Relation name lookup order (from slt `test_multi_column_reference.test`):
   `part1.part2.part3...` — **schema** first (3+ parts), then **table** (alias/table
   name), then **column** (struct field chain). `test.tbl.col` with alias `t`
   must fail `Binder Error: ... table "test.tbl" not found`-style; `t.t.t` with
   schema=t table=t column t resolves column `t.t` then struct field; verify
   error text against 2.0.1 probes in that file.
4. Column resolution stays in `Scope`; extend `Scope.resolve`/`Expr.Column` to a
   parts vector `Vec<str>` and resolve longest alias/table prefix then struct field
   chain on the remaining parts (struct extract desugar to `struct_extract` chain,
   already used by `parse_postfix:1552-1561` for `.field`). `Scope` stores aliases
   per `(db, schema, table)`; ambiguity errors match DuckDB (`Ambiguous reference to
   column ...`; check messages in slt error tests).
5. `#n` positional refs resolve in the binder to column `n-1` of the innermost
   FROM scope (0 → `Parser Error: Positional reference node needs to be at least 1`;
   out of range → `Binder Error: Positional reference ... out of range`; in a
   subquery it is a correlated reference to the outer position when aliased:
   probe `SELECT #2 AS x FROM t WHERE (SELECT x) IS NULL` → NULL). No plan node:
   lower to `Column(index)` using `Scope`.
6. Qualified DDL names: `CREATE TABLE s.t`, `INSERT INTO s.t` need schema existing
   (`s` must be created); error messages: 2.0.1 `Catalog Error: Schema with name
   "s" does not exist` etc; check via probes before locking text.

### 4.4 Metadata emission (`duckdb_*`, `pragma_*`, `SHOW`/`DESCRIBE`/`EXPLAIN`)

Do **not** add a generic table function framework in P2. Bind metadata functions to
`Node.Values` at bind time from the current `Catalog` snapshot (single-threaded,
no concurrency in P2). New `planner/bind_meta.blood`:

- `bind_meta(name, args, catalog) -> Option<Rel>` for:
  - catalog-derived: `duckdb_databases`, `duckdb_schemas`, `duckdb_tables`,
    `duckdb_columns`, `duckdb_constraints`, `duckdb_indexes`, `duckdb_views`,
    `duckdb_sequences`, `duckdb_types`, `duckdb_dependencies`, `duckdb_triggers`,
    `duckdb_variables`, `duckdb_prepared_statements`, `duckdb_memory`,
    `duckdb_temporary_files`;
  - static tables: `duckdb_keywords` (from keyword tables), `duckdb_optimizers`
    (static 47-name list; P3 fills real list), `duckdb_extensions` (static 32
    names, loaded = 4), `duckdb_secret_types` (`http`), `duckdb_available_metrics`
    (empty), `duckdb_connection_count`/`duckdb_approx_database_count`;
  - `pragma_*`: `pragma_table_info` (6 cols), `pragma_version` (3 cols),
    `pragma_show` (lists tables/views), `pragma_database_size`, `pragma_collations`
    (empty/UTF8), `pragma_storage_info`/`pragma_metadata_info` stubs,
    `pragma_platform`/`pragma_user_agent`;
  - `PRAGMA name(args)` / `PRAGMA name = value` dispatch to the same providers;
    config pragmas (`enable_verification`, `verify_parallelism`,
    `debug_force_external`, `order_by_non_integer_literal`, `preserve_insertion_order`,
    `max_execution_time`, `default_null_order`) accepted as settings stubs
    (§4.7); unknown names → `Catalog Error: unrecognized configuration parameter`.
  - `duckdb_functions()` is a **hybrid**: static built-in registry (P4 grows it,
    P2 returns current 154-ish declared names + catalog macros as `function_type
    macro`/`table_macro` with `macro_definition`, `parameters`, `parameter_types`,
    `return_type`, `function_oid`). Keep schema of 21 columns from §1.5; columns
    not populated are NULL (verify tests only rely on named columns).
- `SHOW`/`DESCRIBE`/`SUMMARIZE`:
  - `DESCRIBE table` lower to a projection over `duckdb_columns`/`pragma_table_info`
    producing exactly 6 columns (`column_name, column_type, null, key, default,
    extra`); `DESCRIBE SELECT ...` binds the query and emits column types;
    `Summarize` can be a binder-generated aggregate projection over 12 columns
    (min/max/approx_unique/avg/std/q25/q50/q75/count/null_percentage) — P2 can
    return NotImplemented for summarize values it cannot compute yet, but slt
    doesn't have summarize; implement table column names/types now and compute
    via existing aggregates if cheap.
  - `SHOW TABLES` / `SHOW ALL TABLES` / `SHOW DATABASES` / `SHOW SCHEMAS` /
    `SHOW <setting>` lower to metadata projections with exact column names from
    §1.5. `SHOW <name>` falls back to DESCRIBE table if not a setting (probe
    `SHOW foo` → Catalog Error table foo does not exist).
  - `EXPLAIN` (P2): render the bound plan via existing `bux_backend.Session.explain`
    logic or a shared `planner/explain.blood`; produce one column `physical_plan`
    (or `logical_plan`?) — probe says 2.0.1 returns one column `physical_plan`
    for `EXPLAIN SELECT 1`; `EXPLAIN (FORMAT JSON)` returns `physical_plan` with
    JSON text; `EXPLAIN ANALYZE` returns `analyzed_plan`. P2 can return a plan
    text with the right column name; JSON/ANALYZE timings in P3. `EXPLAIN` accepts
    any explainable statement (grammar list) — bind must bind the inner statement
    and wrap.
- `information_schema`/`pg_catalog`: seed as views with SQL from
  `default_views.cpp` (copy the 33 SQL strings into a new
  `planner/system_views.blood` or `types/system_views.blood` const table). At
  `Catalog.new`, add `system.main` 14 default views + `information_schema` 11 +
  `pg_catalog` 22 as `View` entries with `internal=true` and `database="system"`.
  They only bind when queried, and depend on the metadata functions being bound
  first; once `bind_meta` is in, they work without hand-written relation code.
  `occurrences`: `pg_catalog.pg_class` uses `duckdb_*()` functions; verify each
  view binds after `bind_meta` lands (write a test that selects `count(*)` from
  all 47 internal views).

### 4.5 Dependencies and DDL validation

Verified 2.0.1 rules to implement (all in `exec` DDL arms + catalog helpers):

| Action | 2.0.1 behavior (probe) | P2 rule |
|---|---|---|
| `DROP TABLE t` with dependent view v | ok; `SELECT * FROM v` later → Catalog Error table t does not exist | views not tracked; lazy binder already gives this once names are resolved |
| `DROP TABLE t` with index i | ok; index removed (`duckdb_indexes()` count 0) | drop owned indexes with table (or table↔index dependency edge auto) |
| `ALTER TABLE t RENAME TO t2` with index | `Dependency Error: Cannot alter entry "t" because there are entries that depend on it.` | index/constraint dependency blocks rename |
| `ALTER TABLE t DROP COLUMN a` with index on a | `Catalog Error: Cannot drop this column: an index depends on it!` | check index expressions/columns; block |
| `DROP TABLE p` referenced by FK from c | `Catalog Error: Could not drop the table because this table is main key table of the table "c"` | FK dependency edge blocks; CASCADE? probe not done → verify |
| `DROP TYPE e` used by table column | `Dependency Error: Cannot drop entry "e" because there are entries that depend on it.` | type dependency blocks; `CASCADE` drops dependent columns (probe: `duckdb_columns` for t empty after `DROP TYPE e CASCADE`) |
| `DROP SCHEMA s` with table | `Dependency Error: Cannot drop entry "s" because there are entries that depend on it.`; `CASCADE` drops contents (`count` 0) | schema dependency blocks; CASCADE recursive drop |
| `DROP VIEW v` used by v2 | ok; v2 errors on next use | lazy views |
| `DROP MACRO m` used by view | ok; view errors on next use (`Scalar Function with name m does not exist!`) | lazy |
| `ALTER TABLE t RENAME` with view | ok; view errors on next use | lazy |
| `ALTER TABLE t ADD COLUMN` with view `SELECT *` | not directly probed for new column visibility (my probe used `v()` incorrectly); views are lazy so re-bind sees new column — verify with `SELECT * FROM v` probe before coding | lazy binder |
| `ALTER TABLE t ADD PRIMARY KEY (a)` duplicates | `Constraint Error: Data contains duplicates on indexed column(s)` | validate existing rows before add |
| `CREATE INDEX i ON t(a) WHERE ...` | parses; binder `Not implemented Error: Creating partial indexes is not supported currently` | parse + NotImplemented |
| `CREATE INDEX ON t(a)` (no name) | `Not implemented Error: Please provide an index name, e.g., CREATE INDEX my_name ...` | parse + NotImplemented |
| `CREATE VIEW` dependency error | none on create/macro; binding happens on use | lazy |

Implement `deps: Vec<Dependency>` with `(classid, objid, refclassid, refobjid,
deptype)` matching `duckdb_dependencies()` rows: table→index edge (probe had one
row between table t oid 22532 and index i), table→type, table→FK parent,
schema→children implicit, trigger→table. `duckdb_dependencies()` returns the
vector; names/classes are OIDs only (tests use joins with `duckdb_tables()` etc).
Helper `catalog.check_drop(kind, name, cascade) -> Result<(), DbError>` called by
every DROP/ALTER; error classes `DbError.Catalog` for messages above or a new
`DbError.Dependency`? Verified 2.0.1 messages carry `Dependency Error:`, which maps
to `.Catalog`? Check `types/types.blood` `DbError` variants: it prints "Catalog
Error" for `.Catalog`; need a `.Dependency` variant printing "Dependency Error"
(or map error class; sqllogictest error regex expects "Dependency Error"). Adding
`DbError.Dependency` touches error formatting; small.

### 4.6 Catalog transactions / versioning

Current: no transactions, `execute` mutates catalog per statement; no undo.
DuckDB 2.0.1 probes: DDL and DML are transactional (`BEGIN; CREATE TABLE u;
ROLLBACK` leaves only t; `BEGIN; INSERT; ROLLBACK` leaves count 0; commit sees u);
nested `BEGIN` → `TransactionContext Error: cannot start a transaction within a
transaction`; `SAVEPOINT s` parse error; rolled-back OIDs are not reused.

P2 design (in-memory, single connection; P5 swaps in MVCC/WAL later):

```blood
pub enum CatalogUndo {
    TableAdded(u64)                    // remove at index
    TableRemoved(u64, Table)           // reinsert/replace old table (owns batch)
    TableUpdated(u64, Table)           // restore old Table (schema/meta/name/batch)
    ViewAdded(u64) | ViewRemoved(u64, View) | ViewUpdated(u64, View)
    EnumAdded(u64) | ...
    SchemaAdded(u64) | SequenceAdded(u64) | IndexAdded(u64) | MacroAdded(u64) | TypeAdded(u64)
    TypeRemoved(u64, UserType) | ...   // same pattern for every vector
    NextOid(u64)                       // restore monotonic watermark if desired? DuckDB does NOT reuse OIDs -> keep next_oid monotonic across rollback (probe)
}
pub enum DataUndo { RowsAppended { table: u64, old_len: u64 }, BatchReplaced { table: u64, old_batch: Batch } }
pub struct TxnState { active: bool, undo: Vec<CatalogUndo>, data_undo: Vec<DataUndo> }
```

- `Statement.Begin`: if `txn.active` → fail `.TransactionContext` ("cannot start a
  transaction within a transaction"); else set active and clear undo. `Commit`:
  require active, clear undo/logs. `Rollback`: require active, apply undo in
  reverse, clear.
- Every DDL arm in `exec` records the inverse op before mutating (`Catalog.add_*`
  call sites -> wrap in `catalog.tx_add_*` or record in exec). For `exec` DML arms:
  Insert records `RowsAppended` before appending (already builds `tmp` then pushes);
  Update/Delete record `BatchReplaced` with the old batch (they already build new
  columns; keep old columns in undo); Truncate records full old batch. ALTER TABLE
  add/drop/rename records `TableUpdated` with cloned old `Table`.
- Keep `next_oid` monotonic on rollback (matches DuckDB: OIDs 22538 skipped).
- Memory: undo holds old batches until commit; in-memory tables are inherently
  materialized, P3/P5 replace this with MVCC. Document limit in code comment:
  `shortcut: full-table undo snapshots for UPDATE/DELETE, replace with MVCC in P5`.
- Keep `TxnState` inside `Catalog` so existing `execute(mut catalog, stmt)` signature
  is unchanged; CLI multi-statement (`-c "BEGIN; ...; COMMIT"`) works because the
  same catalog is passed across statements.
- Auto-commit behavior: if a statement runs outside `BEGIN`, no undo is kept (or
  clear after successful statement). On error inside a transaction, DuckDB aborts
  the transaction; P2 can leave txn active with partial undo and let `ROLLBACK`
  restore (safer than auto-rollback on error? Match DuckDB: probe `BEGIN; CREATE
  TABLE t; CREATE TABLE t; ROLLBACK` showed error and then ... need probe of
  post-error COMMIT/ROLLBACK semantics; mark unverified, default to DuckDB's
  "transaction aborted, only ROLLBACK allowed" if tests require).

### 4.7 Defaults, generated columns, constraints enforcement

P2 stores metadata and implements in-memory enforcement (small, no index needed):
- **DEFAULT**: parser stores `ColumnDef.default`; binder evaluates constant
  defaults (already has `ast_default_flags` / `bind_expr` default path for ALTER
  ADD COLUMN at `bind.blood:218-234`, currently only `ALTER TABLE ADD COLUMN`).
  Apply on INSERT for omitted columns and `DEFAULT` keyword in VALUES; `INSERT INTO
  t DEFAULT VALUES` builds one row of defaults. Probe: `CREATE TABLE t(a INT DEFAULT
  5); INSERT INTO t VALUES (DEFAULT)` → 5. `nextval('seq')` defaults deferred until
  sequence eval slice.
- **NOT NULL**: reject NULL on INSERT/UPDATE with `Constraint Error: NOT NULL
  constraint failed: t.a` (probe). **CHECK**: evaluate expression per row; error
  `Constraint Error: CHECK constraint failed on table "t" with expression
  CHECK((a > 0))`. **PRIMARY KEY/UNIQUE**: linear scan of existing rows on
  INSERT/UPDATE (single-threaded); duplicate error `Constraint Error: Duplicate key
  ... violates primary key constraint.`; **FOREIGN KEY**: scan referenced table
  and reject; on DELETE/UPDATE of parent, `NO ACTION/RESTRICT/CASCADE/SET NULL/SET
  DEFAULT` actions parsed; implement RESTRICT/NO ACTION + CASCADE basics; this is a
  behavior change with probe tests. Timings: `t` materialized; scan O(n²) for
  inserts into big tables — acceptable P2; P5 ART index makes it O(log n).
  `shortcut: linear constraint scans for PK/UNIQUE/FK, replace with ART indexes in P5`.
- **Generated columns**: `GENERATED ALWAYS AS (expr) VIRTUAL` (parser also accepts
  STORED → binder error like 2.0.1); evaluate expression on read/insert; reject
  explicit insert/update of generated column (`Binder Error: Cannot insert into a
  generated column`, probe); metadata `is_generated=true`, `generation_expression`,
  `column_default` = `CAST((a * 2) AS INTEGER)` (probe).
- **Identity**: 2.0.1 rejects `GENERATED ALWAYS AS IDENTITY` (`Parser Error: syntax
  error at or near "IDENTITY"`); parser must not accept identity as valid; keep
  error close enough. (`GENERATED BY DEFAULT` grammar exists for generated columns,
  not identity.)
- **Constraint metadata ordering** (probe): `CREATE TABLE t(a INT PRIMARY KEY, b
  INT)` yields rows `constraint_index 0 PRIMARY KEY ['a']`, `1 NOT NULL ['a']`;
  column constraints emitted after table constraints for table with explicit
  `PRIMARY KEY (a)` at end (probe: `ck` index 4, FK 5, NOT NULL a 2, PK 6, UNIQUE
  3): reproduce deterministic ordering by declaration/collection order. Lock
  ordering via probe tests, not assumptions.

### 4.8 Sequences

P2: `CREATE SEQUENCE [IF NOT EXISTS] name [INCREMENT [BY] n] [MINVALUE|MAXVALUE
n|NO ...] [START [WITH] n] [CYCLE|NO CYCLE] [OWNED BY table.col]`; metadata
`SequenceDef`; `duckdb_sequences()` columns from §1.5; `DROP SEQUENCE`;
`ALTER SEQUENCE` binder returns NotImplemented (matching 2.0.1). `DEFAULT
nextval('seq')` stored as expression text; create-time validation of default
expression can allow `nextval` of existing sequence.
Evaluation: `nextval`/`currval`/`setval` need mutable sequence state. Exec
`eval(cat: Catalog, ...)` receives catalog by immutable borrow; threading `mut`
through all eval/run_* signatures is broad. Two options (pick at slice start):
1. Recommended P2: bind `nextval('s')` to `ExprKind.SequenceNext { name }`;
   evaluate in a pre-pass at the `Project`/`Values`/`Insert` arm, where the row
   count is known (`run_project` has `inrows`; `Insert` source is a `Values`
   rel/rows) and `exec` can mutate `catalog.sequences` via `mut catalog` if the
   arm is reached from `execute(mut catalog)` — but `run_rel`/`run_project` take
   `cat` by value/borrow; changing only the arms that support nextval to receive
   `mut cat` (through `run_rel_m` chain) is the mechanical cost. Implement in a
   separate slice after catalog metadata; tests `nextval`/`currval`/`setval` from
   probes.
2. Defer all nextval evaluation to P5; P2 binds to `NotImplemented: nextval requires
   sequence state` (documented; sequence DDL/metadata still lands). Slt corpus has
   zero sequence statements (grep: no `CREATE SEQUENCE`), so this does not hurt the
   slt target.

### 4.9 Views

- Store `columns: Vec<str>` (view column aliases) because `SELECT * FROM v` and
  `duckdb_views().sql` need them; binder applies aliases before scope; fewer aliases
  than query columns keep query names; more → `Binder Error: More VIEW aliases than
  columns in query result`; duplicate aliases allowed (probe).
- `SECURE` parses and stores flag (no semantic restriction implemented in P2);
  `CREATE RECURSIVE VIEW` requires a column list in 2.0.1 (`Parser Error: CREATE
  RECURSIVE VIEW requires a column list`), parse flag; recursive view execution
  P7.
- Keep lazy re-parse (matches 2.0.1 behavior for views over dropped/renamed tables);
  dependencies for views are *not* stored (verified).
- `render_query` must round-trip everything allowed in a view body (see §3.3);
  view body parentheses (`CREATE VIEW va AS (WITH ...)`) need `SetExpr.Paren`
  adoption; current `parse_create` fails at `(`+`with` (probe).
- `CREATE OR REPLACE VIEW` works; `CREATE VIEW IF NOT EXISTS` with existing table
  → error message parity (exec currently says "View with name ... already exists!"
  for table when not or_replace; 2.0.1 says `Existing object ... is of type Table,
  trying to replace with type View` only for OR REPLACE; check `create_view_on_table`
  error text probes; fix where mismatched).

### 4.10 Macro expansion

`MacroDef` stores params (name, optional type, optional default), body AST? We
store `body_sql` + reparse on expansion, or store `parser.Expr`/`parser.Query` in
catalog? `types` cannot depend on `parser` (package deps: `parser` depends on
`types`; `types` can't import parser). Store body as SQL string, like views; binder
parses/expands on use (late binding, matches 2.0.1 lazy break when macro dropped).
Macro lookup order: user macros **shadow built-in functions** (probe `CREATE MACRO
abs(x) AS x; SELECT abs(-1)` → `-1`); expansion in binder before builtin scalar
dispatch; recursive macros rejected (`max macro depth` error; probe needed if
tests). Table macros: bind table function `t(...)` from macro body `SELECT` with
substituted args; `duckdb_functions()` rows `macro` / `table_macro`,
`macro_definition` rendered, `parameters` names. P2 size M/L; parser+AST is S,
binder macro expansion M, table macro binding M.

### 4.11 Comments / tags

`COMMENT ON <kind> <name> IS 'text' | NULL`; kinds TABLE, COLUMN (dotted
`t.a`), VIEW, SEQUENCE, FUNCTION, MACRO, MACRO TABLE, DATABASE, INDEX, SCHEMA,
TYPE. `COMMENT ON SCHEMA` parses then 2.0.1 binder `Not implemented Error: Adding
comments to schemas is not implemented` (probe). Store `comment: Option<str>` on the
target entry; `COMMENT ON ... IS NULL` clears; `duckdb_*` metadata `comment`
column. `tags MAP(VARCHAR,VARCHAR)` columns exist in metadata (`duckdb_tables`,
`columns`, `views`, `indexes`, `sequences`, `schemas`, `databases`, `types`,
`functions`, `triggers`) but no SQL statement to set tags was found in the 2.0.1
grammar (`comment.gram` only `IS` value); emit empty maps (`Map` literal) in P2;
revisit if DuckDB exposes a tag function.

### 4.12 Settings / session variables (P2 stub, P8 full)

`SET [LOCAL|SESSION|GLOBAL] name = expr | name TO expr`; `SET VARIABLE name =
expr`; `SET SCHEMA 'x'`; `SET TIME ZONE ...`; `RESET name`/`RESET TIME ZONE`;
`SET search_path='s'`; `SHOW name` reads setting; unknown setting → `Catalog Error:
unrecognized configuration parameter "foo"`. P2 adds a **minimal settings registry**
in new `planner/settings.blood` (or `types/settings.blood`): names → default +
type, honoring at least: `threads`, `default_null_order`, `order_by_non_integer_literal`,
`search_path`, `preserve_insertion_order`, `debug_force_external`,
`max_execution_time`, `enable_verification`, `verify_parallelism`,
`default_secret_storage` (storage only), `allow_persistent_secrets`. `SET` stores
per-session values in `Catalog`/session state; behavior implemented by the owning
phase (`threads` P3, `max_execution_time` P3, order settings P3/P8). This is
deliberately a stub (Ponytail: don't build 167 settings here; accept the test
pragmas/settings so `statement ok` passes; list `duckdb_settings()` from a static
table in P4/W7).

---

## 5. Gap ledger

Legend — **files**: `P/ast`=`parser/ast.blood`, `P/parse`=`parser/parse.blood`,
`P/tests`=`parser/parser_tests.blood`, `P/lex` etc = split files from §3.4,
`Pl/plan`=`planner/plan.blood`, `Pl/bind`=`planner/bind.blood`,
`Pl/bindexpr`=`planner/bind_expr.blood`, `Pl/scope`=`planner/scope.blood`,
`Pl/render`=`planner/render.blood`, `Pl/name`=`planner/name_resolve.blood` (new),
`Pl/meta`=`planner/bind_meta.blood` (new), `T/types`=`types/types.blood`,
`T/catalog`=`types/catalog.blood` (new), `E/exec`=`exec/exec.blood`,
`E/tests`=`exec/exec_tests.blood`, `Pl/tests`=`planner/planner_tests.blood`.
Sizes: S ≤1 day, M a few days, L 1–2 weeks, XL multi-week.

All "current" statements below were verified against the binary or code; "2.0.1"
probes are in `/tmp/p2probe/out*.txt` unless stated. `→` separates query and result.

### 5.1 Statements / DDL grammar

| ID | Feature | Current state (verified) | DuckDB 2.0.1 expected (probe) | AST / plan node | Files | Size / phase |
|---|---|---|---|---|---|---|
| ST-01 | Statement dispatch | `parse_stmt` (`P/parse:394-404`) dispatches only create/drop/insert/update/delete/truncate/alter/copy; every other leading keyword falls into `parse_query` → `Parser Error ... (expected 'select')` (probes: set,begin,show,explain,pragma,attach,use,merge,pivot,comment,describe,summarize,checkpoint,vacuum,analyze,load,install,export,import,call,commit,abort...) | `TopLevelStatement` 34 alternatives (`common.gram`); each `.gram` file under `src/parser/peg/grammar/statements/`; probes all return ok or bind-level errors | full `Stmt` enum (§3.2); one `parse_stmt` dispatch table; render support | P/ast, P/parse, P/tests, Pl/plan, Pl/bind, E/exec | M structural; risk: every exhaustive `match Stmt` must be updated (parser_tests show_*, bind, exec) |
| ST-02 | CREATE SCHEMA / DROP SCHEMA | `CREATE SCHEMA s` → `Parser Error at byte 7 ... (expected 'table')`; `DROP SCHEMA` same; no `SchemaEntry`/schema concept in `Catalog` | `CREATE SCHEMA [IF NOT EXISTS] s` ok; `CREATE SCHEMA s WITH (...)` → Catalog Error (with clause unsupported); `CREATE SCHEMA a.b` → Catalog Error `"a" is not a catalog or schema`; `DROP SCHEMA s` with table → `Dependency Error: ... entries depend`; `DROP SCHEMA s CASCADE` drops table (probe); `CREATE SCHEMA s` twice → `Schema with name "s" already exists!` | `Stmt.CreateSchema`, `Stmt.Drop { kind: Schema, behavior }`; `Statement.CreateSchema`/`Drop`; `SchemaEntry` | P/ast, P/parse, T/catalog, Pl/plan, Pl/bind, E/exec, tests | M; P2 |
| ST-03 | CREATE/ALTER/DROP SEQUENCE; nextval/currval/setval | `CREATE SEQUENCE` → parser expects `table` at byte 7; `nextval` unknown function; no sequence metadata | `CREATE SEQUENCE seq [START 5 INCREMENT 2 MINVALUE 1 MAXVALUE 10 CYCLE]` ok; `SELECT nextval('seq')` → `1`; `currval` before use → `Sequence Error: currval: sequence is not yet defined in this session`; `DROP SEQUENCE seq` ok; `CREATE SEQUENCE seq` twice → `Sequence with name "seq" already exists!`; `DROP SEQUENCE IF EXISTS`?; `ALTER SEQUENCE ... INCREMENT BY`/`RENAME` parse then `Not implemented Error`; `duckdb_sequences()` row (`start_value,min_value,max_value,increment_by,cycle,last_value`) probe | `Stmt.CreateSequence`, `Drop{Sequence}`, `AlterSequence`; `SequenceDef`; `ExprKind.SequenceNext` (or `Func("nextval")` special case) | P/ast, P/parse, T/catalog, Pl/bind, E/exec, tests | M metadata + S/M eval (§4.8); P2 metadata, eval P2 optional/P5 |
| ST-04 | CREATE/DROP INDEX | `CREATE INDEX i ON t(a)` → parser at byte 30 near `index` (expected table); no index model; `DROP INDEX` fails at byte 5 | `CREATE [UNIQUE] INDEX [CONCURRENTLY] [IF NOT EXISTS] name ON table [USING ART] (expr [ASC/DESC] [NULLS ...]) [WHERE ...]`; ok variants probed; no-name → `Not implemented Error: Please provide an index name, e.g., CREATE INDEX my_name ...`; `WHERE` partial → `Not implemented Error: Creating partial indexes is not supported currently`; `CREATE INDEX i ON t(a)` populates `duckdb_indexes()` (14 cols) and `duckdb_tables().index_count`; `DROP INDEX i`; `CREATE INDEX i ON t(a+1)` ok | `Stmt.CreateIndex`, `Drop{Index}`; `IndexDef`; `Statement.CreateIndex/DropIndex` | P/ast, P/parse, T/catalog, Pl/plan, Pl/bind, E/exec, tests | M metadata; real ART index L in P5 |
| ST-05 | CREATE MACRO / FUNCTION, DROP MACRO/FUNCTION | `CREATE MACRO` → parser expected table at byte 7; `CREATE FUNCTION` same; `CREATE OR REPLACE MACRO` fails; no macro catalog | `CREATE MACRO add1(x) AS x + 1; SELECT add1(4)` → 5; `CREATE OR REPLACE MACRO`; typed/default params (`m(x, y := 2)`, `m(x INT)`); table macro `CREATE MACRO tm() AS TABLE SELECT 1 AS x`; `CREATE FUNCTION add1(x) AS x+1` ok (alias), `DROP FUNCTION f` ok; shadow builtin: `CREATE MACRO abs(x) AS x; SELECT abs(-1)` → -1; `duckdb_functions()` rows `function_type='macro'` (140 rows)/`table_macro` (4) with `macro_definition`, `parameters`; 2.0.1 has 121 macro names | `Stmt.CreateMacro`, `Drop{Macro/Function}`; `MacroDef`; binder macro expansion before builtin scalar/table lookup; `Statement.CreateMacro/Drop` | P/ast, P/parse, T/catalog, Pl/bind, Pl/bindexpr, E/exec, tests | Parser S, catalog M, expansion M/L (table macros); P2 |
| ST-06 | CREATE/DROP TYPE (ENUM/STRUCT/UNION/ENUM SELECT) | `CREATE TYPE e AS ENUM ('a','b')` works, global `enums` only; `AS STRUCT(x INT,y INT)` → parser `(expected 'enum')`; `AS UNION(...)` same; `AS ENUM (SELECT ...)` → parser expected enum label; `CREATE TYPE IF NOT EXISTS` fails; `DROP TYPE e` → parser expected table; `CREATE OR REPLACE TYPE` rejected by parser | `CREATE TYPE pt AS STRUCT(x INT, y INT)` ok; `CREATE TYPE u AS UNION(a INT, b VARCHAR)` ok; `CREATE TYPE e AS ENUM (SELECT * FROM (VALUES ('a'),('b')))` ok; `CREATE OR REPLACE TYPE e AS ENUM ('a','b')` ok; `CREATE TYPE IF NOT EXISTS e ...` ok; `DROP TYPE e` ok; `DROP TYPE e CASCADE` drops dependent columns; `DROP TYPE e` with table column → `Dependency Error`; `duckdb_types()` rows `type_name, logical_type='ENUM'/'STRUCT'/'UNION', labels`; enum cast invalid → `Conversion Error: Could not convert string 'c' to ENUM('a','b')`; `CREATE TYPE s.mood` (after schema) works | `Stmt.CreateType { name: ObjectName, def: TypeDef, if_not_exists, or_replace }`, `Drop{Type}`; `UserType`; binder resolve user types from catalog | P/ast, P/parse, T/catalog, Pl/bind, Pl/bindexpr, E/exec, tests | M/L; P2 (type value semantics STORED as `LogicalType.Enum/Struct/Union` already exist; P1 may extend) |
| ST-07 | CREATE/DROP TRIGGER | `CREATE TRIGGER` → parser expected table at byte 30; no trigger AST/metadata | Grammar `create_trigger.gram`: `TRIGGER [IF NOT EXISTS] name BEFORE\|AFTER\|INSTEAD OF INSERT\|DELETE\|UPDATE [OF cols] ON table [REFERENCING NEW\|OLD TABLE AS alias]... [FOR EACH ROW\|STATEMENT] <Insert/Update/Delete/Merge stmt>`; probe `AFTER INSERT ON t FOR EACH STATEMENT INSERT INTO log VALUES (1)` + insert → fires (log=1); `AFTER DELETE ... FOR EACH STATEMENT` fires; `BEFORE INSERT ... FOR EACH ROW` → `Not implemented Error: BEFORE FOR EACH ROW triggers are not yet supported`; row trigger without NEW/OLD refs → `Binder Error: FOR EACH ROW trigger ... must reference at least one NEW or OLD column`; `duckdb_triggers()` 15 cols | `Stmt.CreateTrigger` (grammar fields), `Drop{Trigger}`; `TriggerDef` catalog entry; `Statement.CreateTrigger/DropTrigger` | P/ast, P/parse, T/catalog, Pl/bind, E/exec, tests | Parser M; catalog M; execution L/XL P7 (P2: parse, store metadata, binder NotImplemented for execution or statement-level hook if deferred; slt has no trigger tests) |
| ST-08 | CREATE/DROP SECRET | `CREATE SECRET` → parser expected table at byte 7; `CREATE PERSISTENT SECRET` fails at persistent; no secret catalog | `CREATE SECRET s (TYPE S3, KEY_ID 'k', SECRET 'v')` ok; `CREATE PERSISTENT SECRET` ok; no TYPE → `Parser Error: Failed to create secret - secret must have a type defined`; default storage `local_file` (persistent) → `duckdb_secrets()` shows `persistent=True, storage='local_file'`; `duckdb_secret_types()` → only `http` in probe; `DROP SECRET s` ambiguity error when same name in multiple storages; `TEMPORARY SECRET` memory storage (probe / setting `default_secret_storage`) | AST `Stmt.CreateSecret`, `Drop{Secret}`; catalog `SecretEntry` (P8); binder maps to `Statement.CreateSecret` and P2 returns `NotImplemented` (or in-memory metadata if cheap) | P/ast, P/parse, Pl/plan, Pl/bind, E/exec (stub) | Parser S/M; full L P8; P2 parse only |
| ST-09 | COMMENT ON | `COMMENT ON TABLE t IS 'hi'` → parser at `comment` expected select; `duckdb_tables` has `comment` but no way to set | `COMMENT ON TABLE t IS 'hello'` ok; `COMMENT ON COLUMN t.a IS 'hi'` ok; `COMMENT ON VIEW/SEQUENCE/MACRO/FUNCTION/MACRO TABLE/DATABASE/INDEX/TYPE` ok; `COMMENT ON SCHEMA s IS ...` → `Not implemented Error: Adding comments to schemas is not implemented`; `COMMENT ON TABLE t IS NULL` clears; metadata `duckdb_tables.comment`/`duckdb_columns.comment` reflect | `Stmt.Comment { kind, target, value }`; `Statement.Comment`; `comment` fields on all catalog entries | P/ast, P/parse, T/catalog, Pl/bind, E/exec, tests | M; P2 |
| ST-10 | ATTACH / DETACH / USE | `ATTACH ':memory:' AS m2` → parser expected select at byte 0; `DETACH`, `USE` same; no database/session model | `ATTACH [OR REPLACE] [IF NOT EXISTS] path AS alias (options)` ok (`TYPE duckdb`, `READ_ONLY` on memory errors); `ATTACH ':memory:' AS d2; CREATE TABLE d2.main.t(a); SELECT * FROM duckdb_tables()` → database `d2`, schema `main`; `DETACH d2` with table → ok; `USE s` then unqualified resolves `s.only_in_s`; `USE d2.main` sets `current_database()='d2'`; `SHOW DATABASES` → memory; `duckdb_databases()` 10 cols | `Stmt.Attach/Detach/Use`; `Statement.Attach/Detach/Use`; `DatabaseEntry`, `SchemaEntry`; session `default_db/default_schema` | P/ast, P/parse, T/catalog, Pl/bind, E/exec, tests | M metadata (multi-db file attach P5 L); P2 |
| ST-11 | CONNECT / DISCONNECT | `CONNECT 'quack:...'` → parser expected select at byte 0 | parses; probe with no token → `Invalid Input Error: Could not find a Quack authentication token`; `DISCONNECT` grammar | parse-acknowledge `Stmt.Utility{Connect}` → binder `NotImplemented` (no plan model) | P/parse, P/bind | S parser; XL protocol out of scope |
| ST-12 | COPY TO (options, column list, formats) | `parse_copy` (`P/parse:406-497`) accepts only `(query or table) TO path [(FORMAT csv\|parquet, HEADER ...)]`; other options → `unsupported COPY option`; formats other than csv/parquet → `unsupported COPY format`; `COPY table (cols) TO` fails at `(` expected `to`; `COPY t TO path (FORMAT json)` rejected | Grammar `copy.gram`: `COPY table (cols)? FROM\|TO path options`; `COPY (query) TO path options`; options: FORMAT/HEADER/DELIMITER/QUOTE/ESCAPE/NULL/COMPRESSION/ROW_GROUP_SIZE/... generic name+value list; legacy `USING DELIMITERS`; `COPY t TO '/x.csv' (FORMAT csv, HEADER true, DELIMITER ';')` ok; `COPY ... FORMAT json` works in 2.0.1 | `Stmt.Copy { source: Query\|Table{name,columns}, direction: From\|To, target, options: Vec<(str, Option<Expr>)>, legacy_delim }`; `Statement.Copy` generic options; binder rejects unsupported options/formats not implemented yet (`NotImplemented` for JSON/PARQUET options until P6) | P/ast, P/parse, Pl/plan, Pl/bind, E/exec, tests | Parser M; execution options L/XL P6; P2 parser + keep csv/parquet simple behavior |
| ST-13 | COPY FROM | explicit parser `NotImplemented: COPY ... FROM is not supported` (`P/parse:443-445`); probe | `COPY t FROM '/x.csv'` → `IO Error: No files found ...` (parses, executes reader); CSV/Parquet load incl. nested/decimal20 probed in audit | `Stmt.Copy` direction From; `Statement.Copy`; binder binds target schema; exec reader P6 | P/ast, P/parse, Pl/bind, E/exec | Parser S; L/XL exec P6 |
| ST-14 | EXPORT / IMPORT DATABASE | `EXPORT DATABASE '/tmp/...'` → parser expected select at byte 0; `IMPORT DATABASE` same | `EXPORT DATABASE '/tmp/p2probe/exp'` ok; `EXPORT DATABASE dir (FORMAT parquet)` grammar `export.gram`; `IMPORT DATABASE dir` reads `schema.sql`; probe missing dir → `IO Error: Cannot open file .../schema.sql` | `Stmt.ExportDatabase/ImportDatabase`; `Statement.*`; binder `NotImplemented` until P6 writes/reads files | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser S; M/L P6 |
| ST-15 | SET / RESET (settings, variables, schema, time zone) | `SET threads = 2` → parser at set expected select; `SET GLOBAL threads = 2`, `RESET threads`, `SET VARIABLE x = 5`, `getvariable`, `SHOW VARIABLES`, `SET SCHEMA 's'` all parser errors; lexer has no `$` so `SELECT $x` errors `unexpected character` | `SET threads = 2` ok; `SET threads TO 2` ok; `SET GLOBAL threads = 2` ok; `RESET threads` ok; `SET VARIABLE x = 5; SELECT getvariable('x')` → 5; `SET VARIABLE x = 5; SELECT $x` → 5; `SET SCHEMA 's'` ok then unqualified resolves s; `SET search_path='s'` ok; `SET TIME ZONE 'UTC'` ok; `SET foo = 1` → `Catalog Error: unrecognized configuration parameter "foo"`; `SHOW threads` → 8; `SHOW VARIABLES`; `SHOW foo` falls to table describe → Catalog Error table foo does not exist; `RESET ALL` parse error | `Stmt.Set { scope, target: Setting\|Variable\|Schema\|TimeZone, values }`, `Stmt.Reset`; `Statement.Set/Reset`; minimal `Settings` registry (§4.12); `Expr.Param`/`$var` resolution in binder | P/ast, P/parse, T/catalog (session state), Pl/bind, E/exec, tests | Parser S/M; settings stub S/M P2; full 167 settings P8 M/L |
| ST-16 | PRAGMA / CALL | `PRAGMA version` → parser at pragma expected select; `CALL pragma_version()` → same at call; no pragma dispatch | `PRAGMA version` → `('v2.0.1','8d78114e90','Cyanoptera')`; `PRAGMA table_info('t')` → 6 cols (`cid,name,type,notnull,dflt_value,pk`); `PRAGMA show_tables` → `name`; `PRAGMA enable_verification` → `Success`; `PRAGMA show`/`database_size`/`metadata_info`/`storage_info`/`collations`; 9 `pragma_*` table function names; `CALL pragma_version()` → same row; `CALL range(3)` → 0,1,2; `CALL version()` → Catalog Error (not a table function); `PRAGMA` assign form `PRAGMA name = values` (grammar) | `Stmt.Pragma { name, args }` / `Stmt.PragmaAssign`, `Stmt.Call { name, args }`; `Statement.Pragma/Call`; binder dispatch to §4.4 providers (`pragma_*` table functions) and `bind_meta` | P/ast, P/parse, Pl/bind, Pl/meta, E/exec, tests | M; P2 |
| ST-17 | EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON | `EXPLAIN SELECT 1` → parser at explain expected select; no SQL EXPLAIN; only `bux_backend.Session.explain` plan text (`bux_backend/backend.blood:567-640`) | `EXPLAIN SELECT 1` → 1 row `('physical_plan', '╭─ Projection ...')`; `EXPLAIN ANALYZE SELECT 1` → `('analyzed_plan', ...)`; `EXPLAIN (FORMAT JSON) SELECT 1` → `physical_plan` JSON; `EXPLAIN (ANALYZE false, FORMAT JSON)` ok; explainable statements list in `explain.gram` (create/alter/drop/insert/update/delete/merge/copy/set/pragma/call/checkpoint/transaction/...) | `Stmt.Explain { analyze, options, stmt }`; `Statement.Explain`; P2 shared plan-text renderer (`planner/explain.blood` or reuse bux renderer) with correct column name; JSON/ANALYZE P3 | P/ast, P/parse, Pl/plan, Pl/bind, Pl/render (or new explain), E/exec | Parser S; plan text M P2; JSON/ANALYZE L P3 |
| ST-18 | DESCRIBE / SHOW / SUMMARIZE | `DESCRIBE t` → parser at describe expected select; `SHOW TABLES` same; `SUMMARIZE` same; no metadata relations | `DESCRIBE t` → (`column_name, column_type, null, key, default, extra`); `DESCRIBE SELECT 1 AS a`; `DESCRIBE TABLE t`; `SHOW TABLES` → (`name`); `SHOW ALL TABLES` → (`database,schema,name,column_names,column_types,temporary`); `SHOW SCHEMAS` → (`database_name,schema_name,current`); `SHOW DATABASES` → (`database_name`); `SHOW threads` → setting; `SHOW VARIABLES`; `SUMMARIZE SELECT 1 AS a` → 12 cols; `SHOW` deprecated select form parses | `Stmt.Describe/Show/Summarize`; `Statement.Show/Describe`; binder lowers SHOW/DESCRIBE to metadata projections (§4.4); `SUMMARIZE` binder projection | P/ast, P/parse, Pl/bind, Pl/meta, E/exec, tests | M; P2 |
| ST-19 | Transaction statements | `BEGIN TRANSACTION` / `BEGIN` / `START TRANSACTION` / `COMMIT` / `END` / `ROLLBACK` / `ABORT` all parser expected select; no txn state | grammar `transaction.gram`: `START\|BEGIN [TRANSACTION\|WORK] [READ ONLY\|READ WRITE]`; `COMMIT\|END [TRANSACTION\|WORK]`; `ROLLBACK\|ABORT [TRANSACTION\|WORK]`; probes: `BEGIN; COMMIT`, `BEGIN; ROLLBACK`, `START TRANSACTION READ ONLY` ok; nested `BEGIN; BEGIN` → `TransactionContext Error: cannot start a transaction within a transaction`; `ABORT` with none → `cannot rollback - no transaction is active`; `SAVEPOINT` syntax error; DDL/DML rollback works (§4.6); OIDs not reused | `Stmt.Transaction { kind }`; `Statement.Begin/Commit/Rollback`; `Catalog.txn` + undo (§4.6); `DbError.TransactionContext` | P/ast, P/parse, T/catalog, Pl/plan, Pl/bind, E/exec, tests | Parser S; in-memory undo M P2; WAL/MVCC XL P5 |
| ST-20 | CHECKPOINT / FORCE CHECKPOINT / VACUUM / ANALYZE / ANALYSE | all parser expected select (probe checkpoint, force checkpoint, vacuum, analyze, analyse) | `CHECKPOINT` ok; `FORCE CHECKPOINT` ok; `VACUUM` ok; `ANALYZE` ok; `ANALYSE` ok; `VACUUM (FULL)`/`ANALYZE table (cols)` grammar; `FORCE CHECKPOINT db` | `Stmt.Checkpoint/Vacuum/Analyze`; `Statement.*`; P2: parse; bind returns success/no-op for in-memory (checkpoint/vacuum/analyze with no stats) or `NotImplemented` where DuckDB has real behavior; storage P5, stats P3 | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | S parse; P5/P3 execution |
| ST-21 | MERGE INTO | `MERGE INTO` → parser at merge expected select at byte 46; no AST/plan | Both `MERGE` probe with `WHEN MATCHED THEN UPDATE SET a=s.a`, `WHEN NOT MATCHED THEN INSERT VALUES (s.a)` ok; `WHEN MATCHED THEN DELETE` ok; `RETURNING *` ok; grammar `merge_into.gram` includes WHEN NOT MATCHED BY SOURCE/TARGET, DO NOTHING/ERROR, INSERT BY NAME/POSITION | `Stmt.Merge { target, alias, using_, on, clauses: Vec<MergeClause>, returning }`; `Statement.Merge`; P2 parse + binder `NotImplemented`; P7 exec | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser M; exec L P7 |
| ST-22 | PIVOT / UNPIVOT | `PIVOT`/`UNPIVOT`/`PIVOT_WIDER`/`PIVOT_LONGER` parser expected select; no AST | grammar `pivot.gram`: statement `PIVOT tbl ON cols USING agg [GROUP BY ...]`, `UNPIVOT tbl ON cols INTO NAME n VALUE v`; table ref `t PIVOT (...)`, `t UNPIVOT (...)`; SHOW tests not in slt subset; probe `PIVOT` syntax accepted | `Stmt.Pivot/Unpivot`; `TableRef.Pivot/Unpivot`; `Statement.Pivot`; P2 parse only; P7 bind/exec | P/ast, P/parse, Pl/plan, Pl/bind | Parser M; execution L P7 |
| ST-23 | LOAD / INSTALL / FORCE INSTALL / UPDATE EXTENSIONS / extension repositories / external resources | `LOAD parquet` → parser at load expected select; `INSTALL httpfs` same; `CREATE EXTENSION REPOSITORY r` → parser at extension expected table; `CREATE EXTERNAL RESOURCE` → parser at external; `SHOW EXTERNAL RESOURCES` parser; `UPDATE EXTENSIONS` parser | `LOAD parquet` ok; `INSTALL httpfs` ok; `FORCE INSTALL`; `INSTALL ... FROM ... VERSION ...`; `UPDATE EXTENSIONS` ok (returns rows); `CREATE EXTENSION REPOSITORY r` binder error host name; `CREATE EXTERNAL RESOURCE` binder error `requires a name (AS <name>)`; `SHOW EXTERNAL RESOURCES` ok; `SHOW EXTERNAL RESOURCE TYPES` | `Stmt.Load/Install/UpdateExtensions` (small utility variants) or parse-ack; external resource/repository parse-ack → `NotImplemented` | P/parse, Pl/plan, Pl/bind, E/exec | Parser S/M; static registry P8 XL |
| ST-24 | ALTER TABLE / VIEW / SEQUENCE / SCHEMA / DATABASE | `ALTER TABLE` only add/drop/rename column, rename table (`P/parse:712-775`); rejects constraints on ADD; `ALTER COLUMN TYPE/SET DEFAULT/DROP DEFAULT/SET NOT NULL/DROP NOT NULL` → parser error at byte (expected ADD, DROP or RENAME); `ADD CONSTRAINT ... CHECK` error "Adding columns with constraints not yet supported"; `ALTER VIEW` fails expected table; `ALTER SEQUENCE/SCHEMA/DATABASE` fail | `ALTER TABLE` grammar `alter.gram`: add/drop column (optional COLUMN, IF [NOT] EXISTS, CASCADE/RESTRICT), alter column (SET/DROP DEFAULT, SET/DROP NOT NULL, TYPE [USING expr]), add constraint (PK/UNIQUE/FK work on data; CHECK → `Not implemented Error: No support for adding CHECK constraints with ALTER TABLE`), drop constraint (`Not implemented Error: No support for that ALTER TABLE option yet!`), rename column/table, SET/RESET partitioned/sorted/options; probe `ALTER TABLE t ADD PRIMARY KEY (a)` ok empty, duplicate → `Constraint Error: Data contains duplicates on indexed column(s)`; `ALTER TABLE t ALTER COLUMN a TYPE VARCHAR USING a::VARCHAR` ok; `ALTER TABLE t ALTER COLUMN a SET DEFAULT 5` ok and future insert gets 5; multiple comma options → `Parser Error: Only one ALTER command per statement is supported`; `ALTER VIEW v RENAME TO w` ok; sequence/schema NotImplemented; `ALTER DATABASE d SET ALIAS TO x` parses | `Stmt.AlterTable` expanded `AlterAction` list, `Stmt.AlterView/Sequence/Schema/Database`; `Statement.AlterTable` with shared constraint/type metadata; binder/exec per action | P/ast, P/parse, T/catalog, Pl/plan, Pl/bind, E/exec, tests | Parser M; binder/exec M/L; P2 implements table/view actions, sequence/schema/db NotImplemented |
| ST-25 | CREATE TABLE full (constraints, defaults, generated, temp, OR REPLACE, CTAS forms) | `parse_create` table columns are name+type; `skip_column_constraints` (`P/parse:581-591`) silently skips DEFAULT/NOT NULL/PK/UNIQUE/CHECK/REFERENCES/GENERATED; `Stmt.CreateTable` has no `or_replace`; `CREATE TEMP TABLE` fails expected table; `CREATE OR REPLACE TABLE t(a)` on existing → `Catalog Error: Table with name "t" already exists!`; `CREATE TABLE t(a DOUBLE PRECISION)` silently type DOUBLE (skips precision); CTAS `(col list)` typed accepted; `WITH NO DATA` parser error at with; `CREATE TABLE t(a INT)` with constraints probe all succeeded silently (pk duplicate insert succeeded, notnull NULL insert succeeded, default ignored) | `CREATE TABLE t(a INT DEFAULT 5)` then `INSERT INTO t(b) VALUES (1)` → `(5,1)`; PK/UNIQUE/NOT NULL/CHECK/FK enforce with Constraint Errors (§4.7); `CREATE TEMP TABLE t(a INT)` → `database_name='temp', schema_name='main'`; `CREATE OR REPLACE TABLE t(a INT, b INT)` on existing t → replaces (0 rows); on existing view → Catalog Error `Existing object "v" is of type View, trying to replace with type Table`; `CREATE TABLE t(a INT, b INT GENERATED ALWAYS AS (a*2) VIRTUAL)` + insert a=2 → row (2,4); explicit insert into generated col → `Binder Error: Cannot insert into a generated column`; `GENERATED ... STORED` → `Invalid Input Error: Can not create a STORED generated column!`; `CREATE TABLE t(a, b) AS SELECT 1, 2` ok; `AS SELECT 42 WITH NO DATA` → 0 rows; `WITH DATA` → 1 row; `CREATE TABLE t(a COMMENT 'x')` → Parser Error (not supported in 2.0.1); `GENERATED ALWAYS AS IDENTITY` → Parser Error; named table constraint `CONSTRAINT ck CHECK (a>0)` ok; `CREATE TABLE t(a)` no type → `Parser Error: Column a must have a type or be defined as a GENERATED column.`; `CREATE TABLE t(a INT PRIMARY KEY)` metadata order probe | `ColumnDef` extended, `TableConstraint`, `GeneratedCol`, `Stmt.CreateTable`/`CreateTableAs` fields, `Statement.CreateTable` with `columns: Vec<ColumnSpec>`; `Table` metadata + enforcement helpers | P/ast, P/parse, T/catalog, Pl/plan, Pl/bind, E/exec, tests | Parser M; catalog+M enforcement M; P2 |
| ST-26 | CREATE VIEW variants + ALTER VIEW | `CREATE VIEW v(x) AS ...` fails `(` expected as; `CREATE SECURE VIEW` fails expected table; `CREATE TEMP VIEW` fails; `CREATE RECURSIVE VIEW` fails expected table; `CREATE OR REPLACE VIEW` works; `CREATE VIEW IF NOT EXISTS` works? (parser); no ALTER VIEW | `CREATE VIEW v(x) AS SELECT a FROM t` works (fewer aliases fills query names; more → `Binder Error: More VIEW aliases than columns in query result`); duplicate aliases ok; `CREATE SECURE VIEW v AS SELECT 1` ok; `CREATE TEMP VIEW`; `CREATE RECURSIVE VIEW` requires column list (`Parser Error: CREATE RECURSIVE VIEW requires a column list`); `CREATE OR REPLACE VIEW` ok; `ALTER VIEW v RENAME TO w` ok; `duckdb_views().sql` = `CREATE VIEW v (x) AS SELECT a FROM t;` | `Stmt.CreateView { columns, secure, recursive, temp }`, `Stmt.AlterView`; `View` metadata fields; binder/exec | P/ast, P/parse, T/catalog, Pl/plan, Pl/bind, E/exec, tests | S/M; P2 |
| ST-27 | INSERT extensions | parser only `INSERT INTO name [(cols)] VALUES/SELECT [RETURNING]`; `INSERT OR REPLACE` fails at or; `INSERT OR IGNORE` fails; `INSERT INTO t BY NAME VALUES` fails at by; `INSERT INTO t DEFAULT VALUES` fails at default; `INSERT INTO t VALUES (DEFAULT)` binds column `default` → Binder Error referenced column default not found; `INSERT ... ON CONFLICT` fails at on; `WITH ... INSERT` fails at insert (`WITH` only pre-query); `INSERT INTO s.t` parser fails at `.` (qualified names) | `INSERT OR REPLACE INTO t VALUES (1,2)` on existing pk row → `(1,2)`; `INSERT OR IGNORE` keeps old; `INSERT INTO t BY NAME VALUES (...)` / `BY NAME SELECT ...`; `INSERT INTO t DEFAULT VALUES` → defaults; `INSERT INTO t VALUES (DEFAULT)` → 5; `ON CONFLICT (a) DO UPDATE SET b=excluded.b`; `ON CONFLICT DO NOTHING`; `INSERT INTO t VALUES (1) OVERRIDING USER VALUE`; `RETURNING a+1 AS b` works; `INSERT INTO t(a) VALUES (1) RETURNING *` → `(1,NULL)` | `Stmt.Insert` unified with `InsertSource`, `OnConflict`, `ByName`, `Overriding`; `Statement.Insert` extended; binder maps conflict actions to enforcement slice | P/ast, P/parse, Pl/plan, Pl/bind, E/exec, tests | Parser M; binder/exec M/L (ON CONFLICT relies on PK/unique enforcement); P2 for DEFAULT/BY NAME/OR; P7 conflict execution if deferred |
| ST-28 | UPDATE extensions | parser single `SET col = expr` list (rejects qualified col at `.`), optional WHERE, RETURNING; no FROM, no tuple set, no WITH, alias allowed | `UPDATE t SET b = s.b FROM s WHERE t.a = s.a` ok; `UPDATE t SET (a,b) = (1,2)` ok; `UPDATE test t SET a=9 FROM src s WHERE s.a=t.a` ok; `UPDATE ... USING`? grammar has `FromClause` only; `WITH c AS (...) UPDATE ...` ok; `UPDATE t SET t.a = ...`? grammar UpdateSetColumnTarget allows dotted names | `Stmt.Update { from, assignments: Vec<SetItem> }`; `Statement.Update { from: Vec<Rel> or plan }`; binder binds FROM + target row; exec UPDATE FROM P7 (or P2 if single-row join) | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser S/M; binder M; exec L/M P7 (slt update shard 19 fails) |
| ST-29 | DELETE extensions | parser basic `DELETE FROM t [alias] [WHERE] [RETURNING]`; `DELETE FROM t USING s` fails at using; `WITH c AS (...) DELETE` fails at delete | `DELETE FROM t USING s WHERE t.a=s.a` ok; `WITH c AS (...) DELETE FROM t` ok; alias; RETURNING | `Stmt.Delete { using_: Vec<TableRef> }`; `Statement.Delete { using_ }`; binder/exec | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser S; binder M; exec M P7 |
| ST-30 | TRUNCATE | parser `TRUNCATE [TABLE] name` single; `TRUNCATE a, b` fails at comma expected `;`; `TRUNCATE t CASCADE` fails at cascade expected `;`; exec returns `.Done` (2.0.1 returns `Count=0` row? probe `TRUNCATE TABLE a` → `[(0,)]`) | 2.0.1: `TRUNCATE TABLE a` ok returns `(0,)`; `TRUNCATE a, b` → Parser Error; `TRUNCATE t CASCADE` parses then `Not implemented Error: TRUNCATE ... CASCADE is not implemented`; grammar `delete.gram` | `Stmt.Truncate { table, behavior }`; `Statement.Truncate`; parse cascade/restrict then binder NotImplemented; check whether returning `Count` row matters for tests (slt `statement ok` ignores) | P/ast, P/parse, Pl/bind, E/exec | S; P2 |
| ST-31 | DROP generalisation / multi-name / DROP kinds | `parse_drop` (`P/parse:593-615`) handles only `DROP VIEW/TABLE [IF EXISTS] name`; `DROP TYPE/SCHEMA/SEQUENCE/INDEX/MACRO/FUNCTION/TRIGGER/SECRET/COLLATION` fail expected table; `DROP TABLE t CASCADE` fails at cascade; `DROP VIEW v1, v2` fails at comma (2.0.1 parses then `Not implemented Error: Can only drop one object at a time`); `DROP TABLE IF EXISTS nonexistent` works; dropping view via DROP TABLE gives "Existing object v is of type View, trying to drop type Table" (buckdb message differs: missing quotes around v) | grammar `drop.gram`: `DROP [TABLE\|VIEW\|...] [IF EXISTS] List(names) [CASCADE\|RESTRICT]`; 2.0.1 probes: single drops ok; multi → `Not implemented Error: Can only drop one object at a time`; `DROP TABLE IF EXISTS v` (view) → `Catalog Error: Existing object "v" is of type View, trying to drop type Table`; `DROP TABLE ... CASCADE/RESTRICT` ok | `Stmt.Drop { kind: DropKind, names: Vec<ObjectName>, if_exists, behavior }`; `Statement.Drop`; binder single-name rule + dependency checks (§4.5) | P/ast, P/parse, Pl/plan, Pl/bind, E/exec, tests | M; P2 |
| ST-32 | CREATE OR REPLACE for all objects | `Stmt.CreateTable` has no `or_replace`; `CREATE OR REPLACE TABLE t(a)` existing → Catalog Error; `CREATE OR REPLACE TYPE` parser rejects; `CREATE OR REPLACE MACRO` fails at macro; `CREATE OR REPLACE VIEW` ok (CTAS or_replace ok) | grammar `CreateStatement <- 'CREATE' OrReplace? Temporary? ...`; probes: `CREATE OR REPLACE TABLE` replaces; `OR REPLACE TYPE` ok; `OR REPLACE MACRO` ok; `OR REPLACE TABLE IF NOT EXISTS` → Parser Error (`Cannot specify both OR REPLACE and IF NOT EXISTS ...`); `OR REPLACE` with view→table type conflict errors | `or_replace` field on all create AST/plan variants; parser checks conflict; binder/exec replaces (drop+create within txn undo) | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | S/M; P2 |
| ST-33 | CREATE EXTENSION REPOSITORY / EXTERNAL RESOURCE / SHOW EXTERNAL RESOURCES / REGISTER / DESTROY | parser errors at create extension/external/show external (probe) | grammar `external_resource.gram`/repository in `load.gram`: `CREATE [OR REPLACE] EXTENSION REPOSITORY name WITH PREFIX '...' USING PUBLIC KEY ...`; `DROP EXTENSION REPOSITORY`; `CREATE EXTERNAL RESOURCE name AS ... (options)`; `REGISTER EXTERNAL RESOURCE`; `DESTROY EXTERNAL RESOURCE`; `SHOW EXTERNAL RESOURCES [WITH TYPE t]`; probe basic forms give bind errors (e.g. `EXTERNAL RESOURCE requires a name (AS <name>)`) | parse-acknowledge → `NotImplemented` (no AST needed in P2); or small `Stmt.Utility` | P/parse, Pl/bind | Parser S; P8 XL |
| ST-34 | PREPARE / EXECUTE / DEALLOCATE | `PREPARE p AS SELECT $1 + 1` → parser unexpected character at `$`; `EXECUTE p(5)` fails because `prepare` parse; `DEALLOCATE p` would fail at deallocate expected select; no `?`/`$` tokens; no param AST | `PREPARE p AS SELECT $1 + 1` ok; `EXECUTE p(5)` → 6; `DEALLOCATE p`; `PREPARE p INT AS ...` type list grammar; `?` anonymous param; `$name`; missing params → `Invalid Input Error: Values were not provided for the following parameters: 1`; `duckdb_prepared_statements()` 4 cols; nested `PREPARE` in DML? | `Stmt.Prepare/Execute/Deallocate`; `Expr.Param`; `Statement.Prepare/Execute/Deallocate`; `ExprKind.Param`; P2 parser + AST + bind param into plan (params planned but execution of prepared cache P3; `PREPARE` stores AST/SQL, `EXECUTE` binds with args) | P/ast, P/parse, P/lex, Pl/plan, Pl/bind, E/exec | Parser M; binder M; full plan cache/params L P3 |
| ST-35 | SET VARIABLE / SHOW VARIABLES / getvariable / `$var` | `SET VARIABLE` parser at set; `getvariable` unknown function; `SELECT $x` lexer unexpected char; no variables state | `SET VARIABLE x = 5` ok; `SELECT getvariable('x')` → 5; `SET VARIABLE x = 5; SELECT $x` → 5; `SHOW VARIABLES`; `duckdb_variables()` (`name, value, type`) probe | covered by ST-15 + `Stmt.Set` target Variable; variables in session state (`Catalog`/session); `getvariable` scalar function registered in P2 or P4 stub | P/ast, P/parse, T/catalog, Pl/bind, E/exec | S/M; P2 |
| ST-36 | SHOW EXTERNAL RESOURCES / SHOW TYPES (already in ST-18/33) | — | — | — | — | — |
| ST-37 | `CREATE TABLE ... ON COMMIT` | `CREATE TEMP TABLE t(a INT) ON COMMIT DELETE ROWS` → parser error at `temp` (expected table); `ON COMMIT` clause not parsed; grammar `CommitAction <- 'ON' 'COMMIT' PRESERVE\|DELETE ROWS` | 2.0.1 probe: `ON COMMIT DELETE ROWS` → `Not implemented Error: Only ON COMMIT PRESERVE ROWS is supported`; grammar accepts `ON COMMIT PRESERVE ROWS` and `ON COMMIT DELETE ROWS` after the column list | parse `on_commit`; binder NotImplemented matching 2.0.1 message; temp table temp db | P/ast, P/parse, T/catalog, Pl/bind, E/exec | S; P2 |
| ST-38 | `CREATE TABLE ... PARTITIONED/SORTED BY` | `CREATE TABLE t AS SELECT 1 AS a PARTITIONED BY (a)` → parser error at partitioned; grammar `CreateTableAs <- IdentifierList? PartitionSortedOptions? WithList? 'AS' Statement WithData?` (options before AS: `CREATE TABLE t PARTITIONED BY (a) AS SELECT ...` to probe) | 2.0.1 CTAS partition/sort metadata (probe needed for placement); parser accepts; storage P5/P6 | `CreateTableAs { partitioned_by, sorted_by }` | P/ast, P/parse, Pl/bind | S/M parse; P5/P6 storage |

**Audit §1.1 crosswalk:** SELECT/VALUES/WITH → QG rows; INSERT ST-27; UPDATE ST-28;
DELETE ST-29; TRUNCATE ST-30; MERGE ST-21; CREATE TABLE ST-25/ST-32/ST-37/ST-38;
CTAS ST-25; CREATE VIEW ST-26; CREATE TYPE ST-06; CREATE SCHEMA ST-02; SEQUENCE
ST-03; INDEX ST-04; MACRO ST-05; TRIGGER ST-07; SECRET ST-08; EXTENSION REPOSITORY/
EXTERNAL RESOURCE ST-23/ST-33; ATTACH/DETACH ST-10; CONNECT ST-11; USE ST-10;
COPY ST-12/ST-13; EXPORT/IMPORT ST-14; SET/RESET ST-15/ST-35; SET VARIABLE ST-35;
CALL ST-16; PRAGMA ST-16; EXPLAIN ST-17; DESCRIBE ST-18; SHOW ST-18; SUMMARIZE
ST-18; transactions ST-19; PREPARE ST-34; CHECKPOINT ST-20; VACUUM/ANALYZE ST-20;
PIVOT/UNPIVOT ST-22; LOAD/INSTALL ST-23; ALTER DATABASE/VIEW ST-24; COMMENT ON
ST-09; CREATE COLLATION (not a 2.0 statement, non-gap); CREATE ROLE/USER (not in
2.0.1, non-gap); `CREATE OR REPLACE` ST-32; `CREATE FUNCTION` ST-05.

### 5.2 Query-clause / table-ref grammar

| ID | Feature | Current state (verified) | DuckDB 2.0.1 expected (probe) | AST / plan node | Files | Size / phase |
|---|---|---|---|---|---|---|
| QG-01 | `WITH RECURSIVE` | `WITH RECURSIVE t AS (...)` → `Parser Error at byte 15 near 't' (expected 'as')` (parser reads `recursive` as CTE name); binder already has deliberate `NotImplemented: recursive CTE "t" is not implemented` (`Pl/bind:1412`) | `WITH RECURSIVE t AS (SELECT 1 AS n UNION ALL SELECT n+1 FROM t WHERE n<3) SELECT * FROM t` → 1,2,3 | `Query.recursive`, `Cte`; binder `NotImplemented` for recursive body (exec L P7); parse remainder works for non-recursive | P/ast, P/parse, Pl/bind | Parser S; exec L P7 |
| QG-02 | CTE column aliases, MATERIALIZED, nested WITH, CTE shadowing | `WITH cte1(xxx) AS (SELECT 1) SELECT xxx FROM cte1` → `Parser Error at byte 9 near '(' (expected 'as')`; `WITH t AS MATERIALIZED (...)` → parser expected `(` after as; `WITH t AS NOT MATERIALIZED` same; `WITH cte1 AS (WITH b AS (...) SELECT ...)`? nested WITH inside CTE query works via `parse_query` recursion (probe from slt: `with cte1 as (with b as ...)` was parser error? failmap shows `with cte1 as (with b as (Select i as j from a) Select j from b) select x from cte1 t1(x);` fails likely on alias `t1(x)` or CTE list; probe needed) | `WITH cte1(xxx) AS (SELECT 1) SELECT xxx FROM cte1` → 1; `WITH my_list(value) AS (VALUES (1),(2),(3))`; `WITH RECURSIVE rec(a,b,c) AS (...)`; `MATERIALIZED`/`NOT MATERIALIZED` ok; `WITH cte AS (select ...)` duplicate names allowed? test `with cte1 as (select 42), cte1 as (select 42) select * from cte1;` expected error? (slt failure); CTE column alias must rename columns; `FROM cte t1(x)` alias columns works (existing TableRef alias list). | `Cte { name, columns, materialized, query }`; `Query.recursive`; binder applies column aliases to bound CTE schema, tracks env; materialized flag inert until P3 | P/ast, P/parse, Pl/bind, P/tests, Pl/tests | Parser S; binder S/M; P2 (materialization P3) |
| QG-03 | DML CTEs / data-modifying CTEs, COPY in CTE | `WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d` → `Parser Error at byte 60 near 'delete' (expected 'select')` | `CREATE TABLE t(a INT); INSERT ...; WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d` → `(1,)`; `WITH` before INSERT/UPDATE/DELETE works (probe `WITH c AS (SELECT 1 AS a) INSERT INTO t SELECT * FROM c` → 1; `WITH c AS (...) UPDATE/DELETE` ok) | `CteBody = Query(Query) \| Dml(Stmt)`; `Stmt.With { ctes, stmt }` or `ctes` on DML statements; binder binds CTE DML as Rel returning rows | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser M; exec L/XL P7 |
| QG-04 | `LATERAL` subquery / table function | `SELECT * FROM range(3) r, LATERAL (SELECT r.range AS x) s` → `Parser Error at byte 35 near 'select' (expected an expression)` (table atom sees `lateral` as table name then `(` illegal); `LATERAL range(r.range)` fails; no lateral AST | `SELECT * FROM range(3) r, LATERAL (SELECT r.range AS x) s` → (0,0),(1,1),(2,2); `FROM range(2) r, LATERAL range(r.range)` → (1,0); `FROM (VALUES (1),(2)) t(a), LATERAL (SELECT a*2 AS b) s` → (1,2),(2,4) | `TableRef.Lateral`/`lateral` flag on Subquery/TableFunction; parser + binder `NotImplemented` until P3/P7; scope outer refs needed | P/ast, P/parse, Pl/plan, Pl/bind | Parser S; exec L P3/P7 |
| QG-05 | `ASOF JOIN` | `SELECT * FROM a ASOF JOIN b ON a.t >= b.t` → buckdb `Binder Error: Referenced table "a" not found!` (ASOF consumed as alias `a`'s alias, then JOIN parses inner; `a.t` unresolved) — silent misparse | `CREATE TABLE a(t INT,v INT); CREATE TABLE b(t INT,w INT); SELECT * FROM a ASOF JOIN b ON a.t >= b.t` → ok (0 rows); grammar `Asof? JoinType? 'JOIN' TableRef OnClause`; ASOF requires inequality condition (`ON a.t >= b.t`, `a.t > b.t`) | `JoinKind.Asof`; `TableRef.Join`; parser; binder/exec `NotImplemented` (P7 L) | P/ast, P/parse, Pl/plan, Pl/bind, Pl/bind join | Parser S; L P7 |
| QG-06 | `POSITIONAL / SEMI / ANTI / NEAREST` joins, `OUTER JOIN` alone, `JOIN BY (TYPE col)` | `SELECT * FROM a SEMI JOIN b USING (x)` silently succeeds as INNER JOIN with alias `semi`; `ANTI JOIN` same → wrong result (probe: anti with a=(1,2),b=(2) buckdb returns 2, 2.0.1 returns 1); `POSITIONAL JOIN` → parser error `expected ON or USING after JOIN`; `NEAREST BY DISTANCE a.x,b.x` parser error at by (and `a.x` catalog error for query alone); `OUTER JOIN` → parser expected `;` (2.0.1 also parser error); grammar `JoinType` has Semi/Anti; `NearestJoinClause` has APPROX/EXACT, `NEAREST n BY DISTANCE\|SIMILARITY`, `JoinByClause` (`JOIN BY (TYPE col)`) | `SEMI/ANTI` probes ok; `POSITIONAL JOIN` ok; `NEAREST`: probe `SELECT * FROM a JOIN b NEAREST BY DISTANCE ...` errored in my probe due to wrong expression syntax (`a.x, b.x` not allowed?); grammar is authoritative; `OUTER JOIN` bare is parser error in 2.0.1; join `BY (TYPE ...)` grammar | `JoinKind.{Semi,Anti,Positional,Nearest{.., k, approx, metric}}`; `TableRef.Join.by_type`; **fix alias keyword lists** so join keywords are reserved in alias position; binder/exec: Semi/Anti map to existing `plan.JoinKind.Semi/Anti` (parser currently lacks; plan has) — implement in P2 for slt? no slt tests; Positional/Nearest/Asof → NotImplemented P7 | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser S/M; Semi/Anti exec S/M (plan supports); Positional M; Asof/Nearest L P7 |
| QG-07 | Table sampling (`TABLESAMPLE`, `USING SAMPLE`, `REPEATABLE`) | `CREATE TABLE t ...; SELECT * FROM t TABLESAMPLE 50%` → parser error at `50` (expected `;`); `USING SAMPLE reservoir(2 ROWS)` → parser at `using`; `TABLESAMPLE BERNOULLI(50)` → parser error at `bernoulli`; no AST | `SELECT * FROM t TABLESAMPLE 50%` ok; `USING SAMPLE reservoir(2 ROWS)` ok; `USING SAMPLE 50%` ok; `TABLESAMPLE BERNOULLI(50)` with rows count → `Parser Error: Sample method Bernoulli cannot be used with a discrete sample count, either switch to reservoir sampling or use a sample_size`; `REPEATABLE (seed)` grammar `SampleClause`; syntax on CTE/table function | `SampleClause { method: Option<str>, value: Expr, unit: Percent\|Rows, seed: Option<Expr> }` on TableRef/Select; parser; binder/exec `NotImplemented` until P7 (M/L: reservoir/system/bernoulli) | P/ast, P/parse, Pl/plan, Pl/bind | Parser S/M; exec M/L P7 |
| QG-08 | Star expansion `* EXCLUDE/EXCEPT/REPLACE/RENAME`, `COLUMNS(*)`/`COLUMNS('re')` | `SELECT * EXCLUDE (b) FROM t` → parser error at exclude expected `;`; `* EXCEPT (b)` → parser error at `b` expected select (because `except` is set op); `* EXCLUDE b` (single name) fails; `* REPLACE (a+1 AS a)` fails at replace; `* RENAME (a AS x)` fails at rename; `SELECT COLUMNS(*) FROM t` → binder `Scalar Function with name columns does not exist` (parsed as function call with star?); `SELECT COLUMNS('a\|c')` same; `COLUMNS(*)` inside FILTER/HAVING/QUALIFY/ORDER BY same function error; `SELECT * EXCLUDE (s1.t1.t)` fails | `SELECT * EXCLUDE (b) FROM t` ok; `* EXCEPT (b)` ok; `* EXCLUDE b` single ok; `* REPLACE (a+1 AS a)`; `* RENAME (a AS x)`; `SELECT COLUMNS(*) FROM t` expands all columns; `COLUMNS('a\|c')` regex; `COLUMNS(*)` in aggregates/filter/having/qualify/order by (slt filter/test_columns_filter.test: `sum(x) FILTER (WHERE COLUMNS(*) IS NOT NULL)` etc); `SELECT * EXCLUDE (s1.t1.t) FROM s1.t1, s2.t1` (multi-column reference test) | `StarExpr { qualifier, exclude: Vec<Vec<str>>, replace: Vec<(Expr, str)>, rename: Vec<(str, str)> }`; `Expr.Columns { selector }`; binder expands stars at bind time using Scope schema + catalog; no exec change; `render` reproduces | P/ast, P/parse, Pl/bind, Pl/scope, Pl/render, P/tests, Pl/tests | M/L binder; P2 (high slt value) |
| QG-09 | `GROUP BY ALL`, `ORDER BY ALL` | `GROUP BY ALL` → parser treats ALL as column, binder `Referenced column "all" not found`; `ORDER BY ALL` same | `SELECT a,b,count(*) FROM t GROUP BY ALL` ok; `SELECT a,b FROM t ORDER BY ALL` ok; `ORDER BY ALL [ASC/DESC] [NULLS ...]` grammar `OrderByAll` | `Select.group_by_all`, `Query.order_by_all: Option<OrderBySpec>`; binder expands ALL to select expressions (excluding aggregates; for GROUP BY ALL all non-aggregate projection expressions; DuckDB rules for aliases/duplicates); render | P/ast, P/parse, Pl/bind, Pl/render | S/M binder; P2 |
| QG-10 | `QUALIFY` | implemented (`Pl/bind:2084-2536`, tests); probe `SELECT 1 AS a QUALIFY a = 1` returns row; 2.0.1 returns `Binder Error: at least one window function must appear in the SELECT column or QUALIFY clause` | `SELECT 1 AS a QUALIFY a = 1` → Binder Error; `SELECT row_number() OVER () x FROM t QUALIFY x=1` ok; existing tests cover valid cases | no AST change; add binder validation (window function presence check + error text) | Pl/bind, Pl/tests | S; P2 optional parity |
| QG-11 | `WINDOW` clause / named windows / quoted/missing names | `SELECT row_number() OVER w FROM t WINDOW w AS (ORDER BY a)` → parser at `w` expected `(` (OVER won't accept identifier); `OVER (w ORDER BY a)` → parser at w expected `)` (no base window name); `OVER "has""quote"` fails; `OVER none` fails parser (binder error in 2.0.1: `Parser Error: window "none" does not exist`); `WINDOW w AS (...)` clause absent | `WINDOW w AS (ORDER BY a)` works; `OVER (w ORDER BY a)`; `OVER (w)`; `OVER "w"`; quoted window names; `OVER none` → `Parser Error: window "none" does not exist`; `SELECT count(*) OVER w AS x` in window/test_window_clause.test; `OVER cumulativeSum` named windows from earlier WINDOW clause; `ROWS/RANGE/GROUPS ... EXCLUDE ...` | `Select.windows: Vec<WindowDef>`; `Expr.Window.over_name`/`over: WindowSpec`; `WindowSpec { base: Option<str>, partition_by, order_by, frame, exclude }`; `FrameMode.Groups`; binder resolves named windows (error if missing) then reuses existing Window plan/exec; render | P/ast, P/parse, Pl/plan, Pl/bind, Pl/render | M; P2 (window shard +13) |
| QG-12 | `FETCH FIRST/NEXT ... ROWS ONLY`, `LIMIT ALL`, `LIMIT n PERCENT`/`n%`, `OFFSET n ROWS` | `FETCH FIRST 1 ROWS ONLY` → parser expects `;` at fetch; `LIMIT 50 PERCENT` → parser expects `;` at percent; `LIMIT 10%` → parser `%` as modulo expects expression after; `LIMIT ALL` → binder `column all not found` (parsed as expression); `OFFSET 1 ROWS` → parser expects `;` at rows; `LIMIT -1%` etc error message differences | `FETCH FIRST 1 ROWS ONLY` ok; `FETCH NEXT 1 ROW ONLY`; `ORDER BY ... FETCH FIRST` (same); `LIMIT 50 PERCENT` → returns 2 of 4 rows; `LIMIT 10%` parses/execs; `LIMIT ALL` → all rows; `OFFSET 1 ROWS` → rows 2,3; grammar `LimitOffset`/`FetchClause`; negative limit error classes (`Binder Error: cannot be negative`, `Out of Range Error`, `Invalid Input Error` per test) | `LimitClause` enum; `Query.limit`, `offset`; `Statement.Query` plan `Node.Limit` extended `percent: bool`/`all`; exec `run_limit` handles percent (ceil(n*rows/100), DuckDB rounding) and all; `OFFSET ... ROWS` just parse; error messages | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | S/M; P2 (limit shard +3, order negative offset messages) |
| QG-13 | `FROM`-first syntax | `FROM range(3)` → `Parser Error at byte 0 near 'from' (expected 'select')`; `FROM (SELECT 1 AS a) t SELECT a` fails at from; `FROM (VALUES (1))` fails | `FROM range(3)` → 0,1,2; `FROM (VALUES (1,2)) t(a,b) SELECT a+b` → 3; `FROM range(5) t(x) WHERE x > 2 SELECT x` → `Parser Error: syntax error at or near "SELECT"` (projection must come before WHERE); `FROM range(5) t(x) SELECT x WHERE x > 2` → 3,4; `FROM range(3) WHERE range > 1` → 2 (WHERE before a SELECT that is omitted); grammar `FromSelectClause <- FromClause SelectClause?` then `SimpleSelect ... WhereClause?` | `Select.from_first: bool` or `SetExpr.Select` with optional projection; `FromSelectClause` parser; binder uses existing select pipeline (projection omitted means `SELECT *`); render | P/ast, P/parse, Pl/bind, Pl/render | S/M; P2 |
| QG-14 | Replacement scans (`FROM 'file.parquet'`, `FROM 'x.csv'`) | `SELECT * FROM '/tmp/...parquet'` → parser accepts `.Str` as table name (`take_ident`), binder `Catalog Error: Table with name /tmp/... does not exist`; no path detection | `SELECT * FROM '/tmp/...parquet'` → auto-uses parquet reader (`IO Error: No files found...` if missing); JSON auto-installs; CSV; path strings in FROM | `TableRef.Table` path detection in binder; `Node.ScanFile` with format sniff; bind to `NotImplemented` for unsupported ext; P6 full formats | P/parse (TableRef path variant), Pl/bind, E/exec | Parser S; binder/exec M P6 |
| QG-15 | `query('SQL')`, `query_table('t')` | `SELECT * FROM query('SELECT 1 AS a')` → `Catalog Error: Table Function with name query does not exist`; `query_table('t')` same (binder only accepts read_csv/read_parquet/generate_series/range at `Pl/bind:1495-1569`) | `SELECT * FROM query('SELECT 1 AS a')` → 1; `CREATE TABLE t(a INT); SELECT * FROM query_table('t')` ok; `query()`/`query_table()` table functions; also dynamic column aliases | `TableFunction` generic binder; implement at bind time by parsing/rebinding SQL string (`query`) and resolving table (`query_table`) with existing binder; needs view-like recursion guard; supports literal args | Pl/bind, Pl/name, tests | S/M; P2 (can reuse parser/binder) |
| QG-16 | Table functions with named arguments/options | `SELECT * FROM generate_series(start := 1, stop := 3)` → parser error at `:=` (table atom parses `parse_expr`; named args only in `parse_call_named`); `read_csv(path, header=true)` binder says single string path argument; `read_csv` options `header`/`delim` etc rejected; `read_parquet` named args | `read_csv('/x.csv', header=true, delim=',')`; `read_csv(['a.csv','b.csv'], union_by_name=true)`; `generate_series(1,3)`; `SELECT * FROM range(3) t(x)`; `generate_series` named param invalid (`Invalid named parameter "start" for function generate_series`) | `TableRef.TableFunction.args: Vec<FunctionArg>` (`Named{name,value}`); `FunctionArg` parser in table atom; binder accepts known options (read_csv/read_parquet P6) and rejects unknown names with DuckDB's error; generic table function named args handled in P4/P6 | P/ast, P/parse, Pl/bind, P/tests, Pl/tests | Parser S; binder M P2/P6 |
| QG-17 | `UNION [ALL] BY NAME` | `SELECT 1 AS a UNION ALL BY NAME SELECT 2 AS b` → parser at `by` expected select; `SetOp` AST has no by_name; binder `combine_setop` position-only | `UNION ALL BY NAME` → (1,NULL),(NULL,2); `SELECT 1 AS a, 2 AS b UNION ALL BY NAME SELECT 3 AS b, 4 AS c` → (1,2,NULL),(NULL,3,4); `INTERSECT/EXCEPT BY NAME` grammar `SetopClause ... ByName?` | `SetExpr.SetOp.by_name: bool`; binder aligns union columns by name (ordered union of names; missing filled NULL; unify types), then existing `SetOp`; P2 | P/ast, P/parse, Pl/bind, P/tests, Pl/tests | S/M; P2 |
| QG-18 | Named parameters `$1`, `?`, `?n`, `$name` | Lexer rejects `$` (`unexpected character`, `P/parse:205`), `?` unexpected; no `Expr.Param`; probes `SELECT $1+1` → parser error, `SELECT ?+1` parser error, `SELECT $x` parser error | `SELECT $1 + 1` → `Invalid Input Error: Values were not provided for the following parameters: 1` (not parser error); `SELECT ? + 1` same; `SELECT $x` same; `PREPARE/EXECUTE` works; `SET VARIABLE x = 5; SELECT $x` resolves variable 5 | lexer param tokens; `Expr.Param { kind: Positional(n)\|Anonymous\|Named(str), ... }`; `ExprKind.Param { ordinal, name }`; binder marks params; P2: parser + bind params (no-value → binder `NotImplemented`/InvalidInput message matching DuckDB); prepared execution P3 | P/lex, P/ast, P/parse, Pl/plan, Pl/bind | Parser S/M; binder M; full L P3 |
| QG-19 | Lambda syntax (`lambda x, i: expr`, old `->`) | `SELECT list_transform([1,2], lambda x: x+1)` → `Parser Error at byte 36 near 'x' (expected ')')`; `lambda x, i:` same; `x -> x+1` → parser at `>` expected expression | `list_transform([1,2], lambda x: x+1)` → `[2,3]`; `list_transform([1,2], lambda x,i: x+i)` → `[2,4]`; `x -> x+1` → `Binder Error: Deprecated lambda arrow (->) detected. Please transition to the new lambda syntax...` (2.0.1 default rejects); `lambda` is a keyword/word; grammar `LambdaExpression <- 'LAMBDA' List(ColIdOrString) ':' Expression`; `Arrow` parsed as `->` chain operator | `Expr.Lambda { params: Vec<str>, body: Box<Expr> }`; parser accepts `lambda`; `->` token parsed as operator chain then binder emits deprecated error when used as lambda; binder for lambdas (list_transform etc) `NotImplemented` until P4/W4 + P3 eval frames (closures second-class in Blood §plan constraints) | P/lex, P/ast, P/parse, Pl/plan, Pl/bind | Parser S/M; binder M; eval L P3/P4 |
| QG-20 | List slices / comprehensions | `SELECT [1,2,3][2:3]` → parser at `:` expected `]`; `[1:]`; `[1:4:2]`; `[x*2 FOR x IN [1,2,3]]` → parser at for expected `]`; `[x FOR x IN ... IF ...]` → parser at for; `parse_postfix` index only single expr (`P/parse:1544-1551`) | `[1,2,3][2:3]` → `[2,3]`; `[1,2,3][1:]` → `[1,2,3]`; `[1,2,3,4][1:4:2]` → `[1,3]`; `[x*2 FOR x IN [1,2,3]]` → `[2,4,6]`; `[x FOR x IN [1,2,3] IF x>1]` → `[2,3]`; grammar `ListComprehensionExpression`, `SliceExpression`; also list indexing `[1,2,3][2]` works today | `Expr.Slice { base, from, to, step }`, `Expr.ListComprehension { expr, vars, list, filter }`; binder lowers slice to `list_slice`/`list_extract` calls or new ExprKind; comprehension lowers to list_transform/filter once list functions land; P2 parser+desugar; functions W4 | P/ast, P/parse, Pl/bind | Parser S/M; bind S; P2 (functions dependency W4) |
| QG-21 | Vector/list literals `ARRAY[...]`, `ARRAY(SELECT ...)`, struct/map extras | `[1,2]` works; `ARRAY[1,2]` → parser at `,` expected `]` (parses `ARRAY` column then `[...]` index); `MAP {'a':1}` works; `{'a':1}` works; `STRUCT_PACK` etc; `SELECT {'a':1}.a` works via struct_extract? probe? | `ARRAY[1,2]` ok; `ARRAY(SELECT ...)`; `MAP {..}`; `{..}`; list comprehensions; `ARRAY` prefix keyword followed by `[` is list literal, `ARRAY(...)` subquery; `LIST`? | `Expr.Array(Vec<Expr>)`, `Expr.ArraySubquery(Query)`; parser; binder maps to list values/plan; render | P/ast, P/parse, Pl/bind | S parser; bind S/M P2 |
| QG-22 | `INTERVAL` qualifiers and expression forms | `SELECT INTERVAL '1' YEAR` → `Conversion Error: Could not convert string '1' to INTERVAL` (parses cast to interval of text '1', leaves? Actually conversion error means parsed whole? Wait probe: buckdb error is Conversion Error not Parser Error, likely parser consumed `'1'` as interval literal and `YEAR` dropped or used alias? `INTERVAL '1' YEAR` returned Conversion error, so qualifier lost); `SELECT INTERVAL (1+1) DAY` → Catalog Error `Scalar Function with name interval does not exist`; `INTERVAL 1 DAY 2 HOUR` → parser expected `;` at 2; `INTERVAL 1 DAY` numeric works | `INTERVAL '1' YEAR` → `360 days`; `INTERVAL (1+1) DAY` → `2 days`; `INTERVAL '1 day 2 hours'`?; `INTERVAL 1 DAY 2 HOUR` → parser error in 2.0.1 (`syntax error at or near "2"` — grammar only one unit per INTERVAL literal? `IntervalLiteral <- 'INTERVAL' IntervalParameter Interval?` so one unit); `INTERVAL 1 DAY` works; `INTERVAL '1' YEAR` type cast semantics; `INTERVAL (expr) unit`; interval type `INTERVAL DAY TO SECOND` | `Expr` interval literal parse into `Cast(Literal text "${value} ${qualifier}", type_name="interval")` (current technique) extended for quoted+qualifier and expression/paren; `TypeName` interval range for type; binder cast handles; parser S/M | P/parse, P/ast, Pl/bind | Parser S/M; P2 |
| QG-23 | Subqueries: scalar, IN, EXISTS, row-valued IN, ANY/ALL residual, correlated limits | scalar/IN/EXISTS implemented; `(1,2) IN (SELECT ...)` → `Pl/bindexpr:2068` `NotImplemented: row-valued IN (subquery) is not implemented`; `(1,2) < (1,3)` → `NotImplemented: tuple expressions are not implemented`; `SELECT 1 = ANY(SELECT 1)` → parser at select expected expression (grammar `AnyAllSubqueryTail` after comparison operator); `1 = ANY([1,2])` → Catalog Error function any does not exist (buckdb parses `ANY([..])` as function call); correlated subquery in aggregate context `NotImplemented` (`Pl/bindexpr:1545,1567`); correlated depth 1 | `1 = ANY(SELECT 1)` → True; `1 < ALL(SELECT 2)` → True; `1 = ANY([1,2])` → True; row-valued `(1,2) IN ((1,2),(3,4))` → True; tuple comparisons `(1,2) < (1,3)` → True; scalar/IN/EXISTS/correlated behavior | `Expr.AnyAll { left, op, quant, rhs: Subquery\|List\|Expr }`; `Expr.Tuple` already parsed (bind rejected); plan `ExprKind.AnyAll/Tuple`; binder lowers ANY/ALL to OR/AND of comparisons or existing InSubquery (ANY = OR; ALL = NOT ANY; list via unnest/OR); correlated aggregate-beyond requires P3 decorrelation; P2 parser + bind for ANY/ALL, tuple compare using P1 TUPLE/STRUCT | P/ast, P/parse, Pl/plan, Pl/bind | Parser M; bind M/L; P2 for parser+basic ANY/ALL; tuple value semantics depend P1 |
| QG-24 | Row constructors `ROW(...)`, tuple IN/compare | `SELECT (1,'a')` works parser (Tuple) but binder `tuple expressions are not implemented`; `SELECT ROW(1,'a')` → `Catalog Error: Scalar Function with name row does not exist` (parsed as function call); `(1,2) IN ((1,2))` binder row-valued IN NotImplemented | `SELECT (1,'a')` → `(1, 'a')`; `SELECT ROW(1,'a')` → tuple; tuple IN and comparison work; `SELECT (1,2) = (1,2)` | `Expr.Tuple` (exists); `ROW` parsed as `Expr.Tuple`/`Func("row")`; binder builds struct/tuple value per P1 TUPLE type; plan `ExprKind.Tuple` | P/parse (ROW special), Pl/bind, Pl/plan | S/M parse; M/L bind P1-dependent |
| QG-25 | Ordered aggregates / `WITHIN GROUP` / `IGNORE NULLS` / aggregate `ORDER BY` | `SELECT string_agg(a, ',' ORDER BY a DESC)` → parser at `order` expected `)`; `list(a ORDER BY a)` same; `SELECT first_value(a IGNORE NULLS) OVER (...)` → parser at `ignore` expected `)`; `SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY a)` → parser at `(` expected `by`; grammar `FunctionExpressionArgumentList` has `OrderByClause?` and `IgnoreOrRespectNulls?`; `WithinGroupClause` | `string_agg(a, ',' ORDER BY a DESC)` ok (`'b,a'`); `list(a ORDER BY a)` → `[1,2]`; `first_value(a IGNORE NULLS) OVER (...)`; `percentile_cont(0.5) WITHIN GROUP (ORDER BY a)` → 1.5; `string_agg(DISTINCT g::VARCHAR ORDER BY g::VARCHAR DESC)` (slt aggregate fails); `ORDER BY` inside any aggregate/window call; `IGNORE/RESPECT NULLS` | `Expr.Func/Window` gain `order_by`, `within_group`, `ignore_nulls`; `AggCall` plan gains `order_by: Vec<OrderKey>`, `ignore_nulls`; parser; binder; exec ordered aggregation P3 (needs sort/ordered state) — P2 parser only; slt aggregate +2 | P/ast, P/parse, Pl/plan, Pl/bind, E/exec | Parser S/M; binder M; exec L P3 |
| QG-26 | `DISTINCT ON (...)` | `SELECT DISTINCT ON (a) a, b FROM t ORDER BY a, b` → parser at `on` expected expression; `Select.distinct: bool` only; grammar `DistinctOn` supported | probe `DISTINCT ON (a) a,b FROM t ORDER BY a,b` → `(1,1)`; DuckDB semantics first row per distinct key after ORDER BY; `SELECT DISTINCT ON (sum(x) FILTER (WHERE COLUMNS(*) IS NOT NULL)) g, ...` (slt columns_filter) | `Select.distinct: DistinctKind` (`None\|All\|Distinct\|DistinctOn(Vec<Expr>)`); binder lower to row_number partition by keys order by query order? or new `Node.DistinctOn`; existing window + filter lowering P2 (M) | P/ast, P/parse, Pl/bind, Pl/plan | Parser S; binder M; P2 |
| QG-27 | `TABLE t` statement | `TABLE t` → parser at table expected select; `TABLE (SELECT 1)` also parser error in both (2.0.1 `Parser Error near "("`); grammar `TableStatement <- 'TABLE' BaseTableName` | `CREATE TABLE t(a INT); TABLE t` → query returning t rows; `TABLE t` is a query atom usable in set ops; `TABLE (SELECT ...)` not supported | `SetExpr.Table(ObjectName)` or parser lowers `TABLE t` to `SELECT * FROM t` at parse (simplest: parse into `Query` with Star + TableRef.Table); render `TABLE t` optional; S | P/parse, Pl/render | S; P2 |
| QG-28 | Parenthesized query expressions | `(SELECT 1 AS a)` works top-level (parse_set_atom `(` → parse_set_expr); `(SELECT 1 AS a ORDER BY 1 LIMIT 1)` → parser at order expected `)`; `CREATE VIEW va AS (WITH cte AS (...) SELECT ...)` → parser at with expected select; `SELECT 1 UNION ALL (WITH cte AS (SELECT 2) SELECT * FROM cte)` → parser at with; `SELECT * FROM (WITH c AS (...) SELECT * FROM c) t` works (table atom calls parse_query) | top-level parenthesized queries with ORDER/LIMIT work; `CREATE VIEW va AS (WITH ...)` works and `SELECT * FROM va` → 1; `SELECT 1 UNION ALL (WITH cte AS (SELECT 2) SELECT * FROM cte)` → (1),(2); parenthesized set operands can have WITH/ORDER/LIMIT; `(SELECT ...) ORDER BY ...` | `SetExpr.Paren(Query)`; `parse_set_atom` for `(` should call `parse_query` (full Query incl. WITH, ORDER, LIMIT) instead of `parse_set_expr`; binder `bind_set_expr` handles `Paren(q) -> bind_query(q)`; render preserves parens; S/M parser + binder | P/ast, P/parse, Pl/bind, Pl/render | S/M; P2 (high slt value: create/cte/window views) |
| QG-29 | Subquery in FROM without alias; VALUES in FROM without alias | `SELECT * FROM (SELECT 1 AS a)` → `Parser Error: expected alias for subquery in FROM` (`P/parse:1192-1194` mandatory alias); `SELECT * FROM (VALUES (1,2))` same; `SELECT count(*) FROM (SELECT i FROM t ORDER BY i LIMIT 100)` same | `SELECT * FROM (SELECT 1 AS a)` ok; `SELECT * FROM (VALUES (1,2))` ok; `SELECT count(*) FROM (SELECT i FROM t ORDER BY i LIMIT 100)` ok; alias optional on subquery/values; `FROM (WITH ...) t` works | `TableRef.Subquery.alias: Option<str>`; binder generates internal alias if None (`Scope.add` with hidden name not addressable); P2 S | P/ast, P/parse, Pl/bind | S; P2 (limit shard +1) |
| QG-30 | `WITH ORDINALITY` on table refs | `SELECT * FROM range(3) WITH ORDINALITY` → parser at `with` expected `;`; no AST flag | `SELECT * FROM range(3) WITH ORDINALITY` → (0,1),(1,2),(2,3) (1-based ordinal column); grammar `WithOrdinality`; `unnest([1,2]) WITH ORDINALITY` | `TableRef.TableFunction.ordinality: bool`; binder appends BIGINT ordinal column; exec existing TableFunction/Unnest? P2 bind for table functions maybe quick; parser S/M | P/ast, P/parse, Pl/bind | S/M; P2 |
| QG-31 | `AT (VERSION => n)` / `AT (TIMESTAMP => ...)` table ref | unknown syntax; parser sees `at` as alias for table then fails at `(`; no AST | grammar `AtClause <- 'AT' Parens(AtSpecifier)` with `VERSION => expr`, `TIMESTAMP => expr`; time travel on tables; needs versioned storage | `TableRef.Table.at: Option<AtClause>`; parser; binder `NotImplemented` until P5 | P/ast, P/parse, Pl/bind | S parser; XL P5 |
| QG-32 | `JOIN BY (TYPE col)` | parser sees `JOIN` then expects alias/ON/USING; fails on `BY` | grammar `JoinByClause <- 'JOIN' 'BY' Parens('TYPE' ColLabel) TableRef JoinQualifier` | `TableRef.Join.by_type: Option<str>`; parser; binder NotImplemented | P/ast, P/parse, Pl/bind | S; P2 parser |
| QG-33 | Set operation ORDER BY column resolution | `SELECT a-10 AS k FROM test UNION SELECT a-10 AS l FROM test ORDER BY l` → Binder Error (slt order 3 fails); `ORDER BY a-10` on setop; `SELECT a % 2,b FROM test UNION ... ORDER BY a % 2` Binder Error; `ORDER BY 'hello world'` returns a row in buckdb (unexpected_success); `SET order_by_non_integer_literal=true` → parser error at set | 2.0.1: setop ORDER BY resolves output column names/aliases and positions; `SELECT 1 AS a ORDER BY 'hello'` → `Binder Error: ORDER BY non-integer literal has no effect.` (accepted with `SET order_by_non_integer_literal=true`); negative offset/limit error messages (`Binder Error: ... cannot be negative`, `Out of Range Error`, `Invalid Input Error`) | binder `apply_order_rel` on setop uses output scope; settings flag; error messages; P2 binder S/M | Pl/bind, Pl/plan, E/exec | S/M; P2 (order shard 5-7 fails) |
| QG-34 | `EXPLAIN` as query / `DESCRIBE`/`SHOW` in from | `SELECT * FROM (EXPLAIN SELECT 1)` not supported; `SHOW` subquery form; not needed slt | grammar `ShowDeprecatedSelect` / `DescribeSelect` can be query atoms in 2.0.1? `SelectStatementType <- ... DescribeStatement / TableStatement / PivotStatement / UnpivotStatement`; `SHOW (SELECT ...)` deprecated; `DESCRIBE SELECT ...`; `SUMMARIZE SELECT ...` allowed as statement/subquery? Probe `SELECT * FROM (DESCRIBE SELECT 1)` not tested | `Describe`/`Summarize` ast as query atom or top-level only; P2 top-level; P7 nested if needed | P/ast, P/parse, Pl/bind | S; P2 optional |
| QG-35 | `USING` in DELETE/UPDATE, alias forms | DELETE using handled ST-29; UPDATE grammar has FROM only; parser alias without AS works (`UPDATE test t SET ...` fails at FROM later); `FROM t alias` exists | `UPDATE test t SET ...`; `DELETE FROM test t ...`; qualified table refs | covered ST-28/29; table alias Option<str> already; `JoinConstraint.Using` strings accepted (`USING ('x')` works) | — | cross-ref |

### 5.3 Expressions, lexer, literals

| ID | Feature | Current state (verified) | DuckDB 2.0.1 expected (probe) | AST / plan node | Files | Size / phase |
|---|---|---|---|---|---|---|
| EX-01 | Dollar-quoted strings | `SELECT $$abc$$` → `Parser Error at byte 7 (unexpected character)`; `$tag$...$tag$` same | `SELECT $$abc$$` → `'abc'`; `SELECT $tag$ab'c$tag$` → `"ab'c"`; no escapes inside; only after `$` not followed by ident? `$tag$` delimiters | lexer string token; `Literal.Text` | P/lex, P/parse | S; P2 |
| EX-02 | Escape string `E'...'` | `SELECT E'a\nb'` → parser at `a\nb` expected `;` (E lexed as identifier Word, then string is unexpected) | `SELECT E'a\nb'` → `'a\nb'` with newline; DuckDB escape table (`\n \t \r \\ \' \xHH \uHHHH \UHHHHHHHH \0`); byte/char semantics | lexer `E'` prefix; `Literal.Text` (decoded) | P/lex, P/parse | S/M; P2 |
| EX-03 | Bitstring `B'...'` and blob hex `X'...'` | `SELECT B'0101'` → parser at `0101` expected `;`; `SELECT X'4142'` same; B/X lexed as Word | `SELECT B'0101'` → `'0101'` (BIT/bitstring, type in P1); `SELECT X'4142'` → blob `AB`; grammar `BitType`/`BitString`; hex digits even count validation | lexer prefix token; `Literal.BitString(str)`/`Literal.BlobHex(str)`; bind to P1 BIT/BLOB (if BIT absent, `NotImplemented` cleanly) | P/lex, P/ast, P/parse, Pl/bindexpr | S/M; P2 parser; BIT type P1 |
| EX-04 | Numeric literal forms `1_000_000`, `.5`, `1.`, exponent | `1_000_000` → `1` with header `_000_000`; `.5` → parser at `.` expected expression; `1.` → parser at `.` expected `;`; `1_000` etc; huge int works; `0x10`/`0b101` match 2.0 (not gap); exponents work (`1e3`) | `1_000_000` → `1000000`; `.5` → `Decimal('0.5')`; `1.` → `Decimal('1')`; `1.5e3`; huge `170141183460469231731687303715884105727` → HugeInt works; `1_` invalid? grammar allows `[0-9]*([.][0-9]*)?` plus separators via tokenizer rules; probe exact underscore placement (between digits only) | lex_number changes; `Literal.Int/BigInt/Decimal/Float`; decimal literal width computation (`bind_expr` parse_decimal_literal) must see `_` stripped / `1.` width | P/lex, P/parse, P/tests, Pl/bindexpr | S; P2 |
| EX-05 | Operator tokens + precedence ladder | Lexer punct set (`P/parse:183,196`) lacks `~ & \| ^ ! ? $ @ #`; multi-char list lacks `**`, `->`, `->>`, `<->`, `<=>`, `&&`, `@>`, `<@`, `^@`, `~~`, `~~*`, `!~~`, `!~~*`, `~~~`, `~*`, `!~`, `!~*`, `<<`, `>>`; `//` lexed and parsed; `^`/`**`/bitwise/regex all parser errors (probes); precedence ladder lacks exponent/collate/AT TIME ZONE/bitwise/other-operators and postfix `!` | `2^3` → 8.0; `2**3` → 8.0; `6 & 3` → 2; `~6` → -7; `1<<3` → 8; `5!` → 120; `'abc' ~ 'b'` True; `'abc' !~~ 'z%'` True; `[1,2] @> [1]` True; `'abc' ^@ 'a'` True; `[1,2] && [2,3]` True; `[1,2] <-> [2,3]` distance 1.0; `'abc' ~~ 'a%'` True; `'abc' ~~~ 'a*'` True; `1 <=> 1` and `1 @ 3` bind to missing operator functions (probe: `No function matches ...`) | New `Punct` tokens + greedy 3/2/1 lexer; refactor `parse_expr` into 16-level ladder mirroring `expression.gram`; extend `BinaryOp` with `Pow`, `BitAnd/Or/Xor/Shl/Shr`, `Regex`, ... or generic `BinaryOp.Custom(str)` + `UnaryOp.BitNot`/`Factorial`; `Expr` postfix `!`; binder `make_binary` implements ops for current types and binds missing as function/NotImplemented; operator eval functions P4/W9a (`operators` 23 names) | P/lex, P/ast, P/parse, P/tests, Pl/bindexpr, Pl/render | Parser M/L; binder M; P2 parser+basic precedence; operator semantics W9a/P4 |
| EX-06 | `IS` tests: TRUE/FALSE/UNKNOWN, ISNULL/NOTNULL, IS [NOT] DISTINCT FROM | `SELECT 1 IS DISTINCT FROM NULL` → parser at distinct expected null (`P/parse:1322-1332` only NULL); `NULL IS NOT DISTINCT FROM NULL` same; `NULL ISNULL` → buckdb parses `isnull` as column (header `isnull`, value NULL?) probe output `ok:isnull`; `1 NOTNULL` ok:notnull header; `true IS TRUE/FALSE/UNKNOWN` → parser expected null; `1 ISNULL`? | `SELECT 1 IS DISTINCT FROM NULL` → True; `NULL IS NOT DISTINCT FROM NULL` → True; `SELECT NULL ISNULL` → True; `SELECT 1 NOTNULL` → True; `true IS TRUE` → True; `false IS NOT FALSE` → True; `NULL IS UNKNOWN` → True; grammar `IsTest`/`NotNull`/`IsNull`/`IsDistinctFrom` | `Expr.IsTest { kind: Null\|True\|False\|Unknown, negated }`, `Expr.IsDistinct { left, right, negated }`; parser; binder lowers ISNULL/NOTNULL/IS tests to null checks/equality; `IsDistinct` three-valued compare; P2 | P/ast, P/parse, Pl/plan, Pl/bind, P/tests, Pl/tests | S/M; P2 (IS DISTINCT in W9a too) |
| EX-07 | `BETWEEN [ASYMMETRIC\|SYMMETRIC]`, `LIKE ... ESCAPE`, `NOT LIKE/ILIKE`, `SIMILAR TO`, `GLOB`, regex ops | `SELECT 1 BETWEEN ASYMMETRIC 0 AND 2` → parser at 0 expected `and`; `LIKE 'a%' ESCAPE '\'` → parser at `\` expected `;`; `SIMILAR TO` → parser at to expected `;`; `GLOB` → parser at `'a*c'` expected `;`; `~`/`~*`/`!~`/`!~*`/`!~~`/`~~` lexer errors; `BETWEEN` normal works | `1 BETWEEN ASYMMETRIC 0 AND 2` → True; `BETWEEN` with ESCAPE; `'abc' LIKE 'a%' ESCAPE '\'`; `SIMILAR TO` → True; `GLOB` ('abc' GLOB 'a*c') → True; regex ops True; like ops; `NOT` variants; `BETWEEN` semantics with NULL | `Expr.Between { asymmetric: bool }`, `Expr.Like { negated, ilike, glob: bool, similar: bool, regex_kind, escape: Option<Expr> }` or separate `Expr.RegexOp`; parser; binder lowers to scalar functions (`like_escape`, `regexp_matches`, `similar_to_escape`, `glob`?) — some functions missing until P4/W9a; P2 parse+simple LIKE/ILIKE/GLOB/ESCAPE; regex functions P4 | P/lex, P/ast, P/parse, Pl/bindexpr, Pl/render | Parser S/M; bind M P2/P4 |
| EX-08 | `ANY`/`ALL`/`SOME` comparisons | `1 = ANY(SELECT 1)` → parser at select expected expression; `1 = ANY([1,2])` → parser `any` as function call → Catalog Error; `ALL(SELECT ...)` parser; no AST | probes: `1 = ANY(SELECT 1)` True; `1 < ALL(SELECT 2)` True; `1 = ANY([1,2])` True; `ANY`/`SOME` synonyms; `x <> ALL(...)`; grammar `AnyAllSubqueryTail` after comparison/other operator; `ANY/ALL` with list/array; NULL semantics | `Expr.AnyAll { left, op, quant, rhs: Subquery(Query) \| List(Expr) }`; plan `ExprKind.AnyAll`; binder lowers ANY to OR/EXISTS, ALL to NOT(ANY), list RHS to `unnest`/OR; P2 parser + bind for lists/subquery (using existing subquery machinery); error messages match | P/ast, P/parse, Pl/plan, Pl/bind, P/tests | Parser S/M; binder M; P2 |
| EX-09 | `AT TIME ZONE` | `SELECT TIMESTAMP '2020-01-01 00:00:00' AT TIME ZONE 'America/New_York'` → parser at `time` expected `;`; no AST | probe → TIMESTAMPTZ `2020-01-01 05:00 UTC`; grammar `AtTimeZoneOperator <- 'AT' 'TIME' 'ZONE'` between collate and unary; requires P1 TZ types/timezone data | `Expr.AtTimeZone { arg, zone }`; plan `ExprKind.AtTimeZone` or Func `timezone`; parser; binder returns `NotImplemented` until P1 TZ/ICU lands (or maps to `timezone` function when registered) | P/parse, P/ast, Pl/bind | Parser S; semantics M/L P1/P3 |
| EX-10 | `COLLATE` | `SELECT 'a' COLLATE NOCASE` → parser at nocase expected `;`; no AST; no collation functions | probe `'a' COLLATE NOCASE` → 'a'; grammar `CollateExpression` between exponentiation and AT TIME ZONE; ICU collations 282 names (W9c) | `Expr.Collate { arg, collation: str }`; parser; binder validates collation existence in catalog/registry; semantics P1/P8 (NOCASE/ASCII may be cheap); P2 parser + NotImplemented for unsupported collations | P/parse, P/ast, Pl/bind | Parser S; engine L P1/P8 |
| EX-11 | Special function syntax `SUBSTRING(... FROM ... FOR ...)`, `POSITION(a IN b)`, `TRIM([dir] [chars] FROM s)`, `OVERLAY(... PLACING ... FROM ... FOR ...)`, `TRY(...)`, `GROUPING/GROUPING_ID`, `COALESCE/NULLIF` | `SUBSTRING('abcdef' FROM 2 FOR 3)` → parser at from expected `)`; `POSITION('b' IN 'abc')` → parser at 'abc' expected `(`; `TRIM(BOTH 'x' FROM 'xabx')` → parser at x expected `)`; `OVERLAY('abcdef' PLACING 'X' FROM 2 FOR 3)` → parser at placing expected `)`; `TRY(1/0)` → Catalog Error `try` function missing (parsed as function); `GROUPING_ID(a)` → Catalog Error missing (parsed); `COALESCE`/`NULLIF` work as ordinary calls; `EXTRACT` works | `SUBSTRING('abcdef' FROM 2 FOR 3)` → 'bcd'; `POSITION('b' IN 'abc')` → 2; `TRIM(BOTH 'x' FROM 'xabx')` → 'ab'; `OVERLAY('abcdef' PLACING 'X' FROM 2 FOR 3)` → 'aXef'; `TRY(1/0)` → inf/NULL for error (`try(1/0)` = inf); `GROUPING_ID`; `COALESCE(NULL,1)` →1; `NULLIF(1,1)` → NULL; `EXTRACT(y FROM DATE ...)` → 2020; `EXTRACT('year' FROM ...)`; `EXTRACT(epoch FROM ...)` → 1577836800.0 | `Expr.Func` special parsing at parse time: desugar to `substring`/`position`/`trim`/`overlay` args with literal keywords (reuse existing function names); `Expr.Try(arg)` or Func("try"); `Expr.Grouping { id, args }`; parser changes in `parse_call_named` special cases (like extract at `:1808-1824`); binder function registry needs `try`, `position`, `substring`, `trim`, `overlay`, `grouping_id` (P4/W1/W7); P2 parser + parser desugar; functions P4 | P/parse, P/ast, Pl/bind, Pl/bindexpr | Parser S/M; functions P4 |
| EX-12 | `COALESCE`/`NULLIF` function-name keywords | already function calls; `SELECT coalesce FROM t`? Parser treats `coalesce` as normal column if no `(`? In buckdb yes (only cast/try_cast special-cased); 2.0.1 COALESCE is special function expression requiring `(`? Probe `SELECT coalesce FROM (SELECT 1 AS coalesce)`? Not probed; keyword categories will decide (`func_name_keyword`); must not break `try_cast` as column/table. Add regression probes for `try_cast`, `cast`, `coalesce`, `nullif`, `extract`, `row`, `position`, `substring`, `trim`, `overlay`, `grouping`, `lambda` as identifiers/aliases | `SELECT try_cast FROM try_cast` works (2.0.1); `create table try_cast(try_cast integer)` works; 2.0.1 keywords list categories | keyword categories + lookahead: special forms require `(` (or grammar continuation like `FROM`/`IN`); `cast`/`try_cast` only special when `(` follows | P/lex, P/keywords, P/parse, P/tests | S/M; P2 (cast shard +3) |
| EX-13 | `TRY(...)` | `SELECT try(1/0)` → Catalog Error `Scalar Function with name try does not exist`; parser fine (ordinary call) | `SELECT try(1/0)` → `inf` (for non-error values), errors become NULL; grammar `TryExpression <- 'TRY' Parens(Expression)` | parser already passes; binder special-case `try` to wrap expression in try/cast-style error suppression? P2 can bind as `Func("try")` and P4 register; for P2, add special binder lowering `Try(arg)` to existing `TRY_CAST`? try(expr) suppresses runtime errors; needs eval support (P3 exec) — parse only; P4 function | P/ast, Pl/bind, E/exec | Parser S; semantics P3/P4 |
| EX-14 | `#n` positional reference | `SELECT #1 FROM range(1)` → lexer `#` unexpected character; no AST | `SELECT #1 FROM range(1)` → 0; `SELECT #1+#2 FROM range(1) tbl, range(1) tbl2` → 0; `SELECT #1 FROM (SELECT * FROM range(1)) tbl` → 0; `#0` → `Parser Error: Positional reference node needs to be at least 1`; `#-1` → syntax error; `SELECT #2 FROM range(1)` → Binder Error out of range; aliases in subquery correlated (`#2 AS x ... (SELECT x)` → NULL) | `Expr.Positional(u64)`; parser; binder resolves to `Column(n-1)` of innermost FROM scope; alias AST substitution for correlated subquery; render `#n` | P/lex, P/ast, P/parse, Pl/bind, Pl/scope, P/tests, Pl/tests | S/M; P2 (select positional 11 fails) |
| EX-15 | `COLUMNS(*)` / `COLUMNS('regex')` as expression | parsed as `Func("columns", [star?])`; binder Catalog Error `Scalar Function with name columns does not exist`; in FILTER/HAVING/QUALIFY/ORDER BY same | `SELECT COLUMNS(*) FROM t` expands all columns; `COLUMNS('a\|c')` regex match; `FILTER (WHERE COLUMNS(*) IS NOT NULL)` expands predicate per column? DuckDB columns expression expands to multiple expressions where allowed (aggregate args/filter/order/qualify); probe slt filter/test_columns_filter.test; `count(*)` unaffected | `Expr.Columns { selector: Expr }` (raw args already parsed as star/arg in `parse_call_named`); binder expansion in projection/aggregate/filter/having/order/qualify; no plan node after expansion; render | P/ast, P/parse, Pl/bind, Pl/scope, P/tests | M binder; P2 (filter shard 7 fails) |
| EX-16 | `DEFAULT` expression in VALUES/UPDATE | `CREATE TABLE t(a INT DEFAULT 5); INSERT INTO t VALUES (DEFAULT)` → Binder Error `Referenced column "default" not found`; `DEFAULT VALUES` fails parser (ST-27); grammar `DefaultExpression <- 'DEFAULT'` | `INSERT INTO t VALUES (DEFAULT)` → 5; `DEFAULT` in insert column list/UPDATE?; `INSERT ... DEFAULT VALUES` | `Expr.Default`; parser in primary; binder resolves per target column default (requires ST-25 defaults); values/update binder pass target column meta; P2 | P/ast, P/parse, Pl/bind | S/M; P2 |
| EX-17 | Method-call syntax `expr.method(args)` | `SELECT 'abc'.upper()` → parser at `(` expected `;` (postfix `.ident` always emits `struct_extract(base, 'field')` at `P/parse:1552-1561`, then `(` unexpected); no method call | `SELECT 'abc'.upper()` → 'ABC'; `expr.method(args)` grammar `DotMethodOperator <- '.' ColLabel MethodExpressionArguments`; chains; method on struct/list etc; distinct from field access | `Expr.MethodCall { base, name, args }` or parser desugar to `Func(name, [base, ..args])` (DuckDB method call's first arg is receiver; probe argument order); postfix parser needs lookahead for `(` after `.ident`; binder normal function lookup; P2 S/M | P/ast, P/parse, Pl/bind | S/M; P2 |
| EX-18 | Nested/method struct chains `t.a.b.c` | `SELECT t.t.t FROM t.t` fails (Catalog/Binder) because parser only supports one dot (`Expr.Column{table,name}`) and table names folded; `SELECT s1.t1.t FROM s1.t1, s2.t1` etc (slt multi-column refs 36 fails) | `SELECT t.t.t FROM t.t` resolves column `t.t` (struct field) then field; resolution preference schema > table > column; qualified up to catalog.schema.table.column.field; `SELECT test.tbl.col FROM test.tbl` (no alias) works; `SELECT test.t.t FROM test.tbl t` → Binder Error table not found; `SELECT t.t FROM t.t` works | `Expr.Column { parts: Vec<str> }` or keep table+name and add `field_path`; `Pl/name` resolution algorithm §4.3; parser parse dotted chains up to any depth (currently only two-part at `:1651` / primary); binder resolves prefix + struct_extract chain; P2 (high slt value) | P/ast, P/parse, Pl/bind, Pl/scope, Pl/name | M/L; P2 |
| EX-19 | `BETWEEN`/comparison precedence, postfix `!`, `@` etc | precedence ladder current order: `or > and > not > comparison/IN/LIKE/BETWEEN/IS > \|\| > + - > * / // % > unary > :: > primary`; DuckDB has concat `\|\|` as its own level? In `expression.gram`, `\|\|` is not in the ladder except via "OtherOperator" custom identifier? Actually `\|\|` is not shown in 1.3; grep grammar for `\|\|`. Current buckdb parses `'a' \|\| 'b'`; DuckDB supports concat operator (probably via named operator `\|\|` in `OtherOperator` Identifier list / `OperatorLiteral`). Also `!` postfix, `==`, `!=`, `<>`; `NOT` applies to `IS` etc. | Re-check against grammar before implementing: current buckdb tests for precedence may differ for `1+2*3` (same), `NOT a = b` (`NOT` tighter than comparison in DuckDB? grammar `ISExpression` inside `LogicalNotExpression <- NotExpression? IsExpression`, so `NOT` binds **looser** than IS/comparison but tighter than AND; buckdb current parse_not is above comparison? `parse_not` calls parse_not then parse_comparison: `not` wraps `parse_not` (recursion) → `NOT a = b` = `NOT (a=b)`? In buckdb `parse_not` if not → parse_not (which falls to comparison) so yes NOT (a=b). Good; verify all levels after refactor with existing 79 parser tests + new precedence tests. `\|\|` in DuckDB grammar not found in expression.gram output? maybe `OtherOperator` Identifier accepts any operator keyword? Need to check; `SELECT 'a' \|\| 'b'` works in 2.0.1; keep as concat with precedence from DuckDB (probe `SELECT 'a'\|\|1+2` vs `(1+2)\|\|...`; check). Mark verify | `parse_expr` ladder refactor; precedence tests generated from 2.0.1 probes; keep `BinaryOp.Concat` | P/parse, P/tests, Pl/bindexpr | M; P2 |
| EX-20 | `EXTRACT` alias of `date_part`, date parts | `EXTRACT(YEAR FROM DATE '2020-01-01')` works; `extract(y FROM ...)` → `Invalid Input Error: extract specifier "y" not recognized`; `extract('year' ...)` works; `extract(epoch ...)` works | `EXTRACT(y FROM DATE '2020-01-01')` → 2020 (DuckDB accepts single-letter aliases y/m/d/h/s? probe); `EXTRACT(epoch FROM date)` → 1577836800.0; `extract` quoting; grammar `ExtractDatePart` list; existing extract works for full names | parser special-case expands accepted part aliases or passes raw part to date_part; binder/date_part mapping (functions P4/W3) | P/parse, Pl/bindexpr | S; P2 |
| EX-21 | `INTERVAL` type qualifiers/typed literals | covered QG-22; typed literals only DATE/TIME/TIMESTAMP/INTERVAL followed by Str (`P/parse:1588-1593`); `JSON '{"a":1}'` → parser at string expected `;`; `UUID '...'`; `SELECT 1::DOUBLE PRECISION` alias bug (TY-02) | `SELECT JSON '{"a":1}'` → `{"a":1}`; `SELECT UUID '...'`; `DATE '...'`, `TIME '...'`, `TIMESTAMP '...'`, `TIMESTAMPTZ '...'`, `INTERVAL '1' YEAR`; grammar `TypeLiteral <- Type StringLiteral` any type | Parser: after a type-like sequence followed by .Str, produce `Expr.Cast{Text, TypeName}`; need keyword-category aware type-start detection; `Literal`/Cast type resolution; P2 S/M | P/parse, P/ast, Pl/bindexpr | S/M; P2 |
| EX-22 | `CASE`, `CAST`, `TRY_CAST` | already implemented; `CASE` syntax good; `CAST(1 AS VARCHAR)` works; `TRY_CAST` works; `CAST(x AS DOUBLE PRECISION)` alias bug; `CAST(x AS INT[3])` list bug; `CAST(x AS DECIMAL(38,2))` works; `CAST` used as identifier? `parse_primary` cast handled only if word `cast`; `SELECT cast FROM t` would fail like try_cast (verify) | `CAST`/`TRY_CAST` forms; `CAST` as identifier? 2.0.1 `cast` likely reserved/func-name; check keyword categories; `TRY_CAST('x' AS INT)` → NULL (works); type names from TY | `Expr.Cast { type_name: TypeName }`; parser lookahead for `(`; binder resolve_type; P2 | P/parse, P/ast, Pl/bindexpr | S; P2 |
| EX-23 | `STAR`/`ALL` expression args | `COUNT(*)` works; `SELECT COLUMNS(*)` handled QG-08; `SELECT * EXCLUDE` star handled; `SELECT t.*` works; `t.* EXCLUDE`? `SELECT * RENAME` etc QG-08; `EXCLUDE` in star needs qualified names with dots (multi-column ref tests) | covered QG-08; add parser for `StarExpr.qualifier` dotted (schema.table.*), `EXCLUDE` dotted names (`s1.t1.t`), `REPLACE` expr AS col, `RENAME` entries single/list | `StarExpr` | P/parse, P/ast, Pl/bind | S/M; P2 (with QG-08) |
| EX-24 | `OPERATOR(...)` custom operator syntax, `OPERATOR(pg_catalog.+)`, `+` unary custom | not parsed; lexer missing operator words; `SELECT 1 OPERATOR(+) 2` not probed | grammar `QualifiedOperator <- 'OPERATOR' Parens(ColIdDot* AnyOperatorLiteral)`; PG compat uses `OPERATOR(pg_catalog.?+)` etc in W9b function SQL? Macros may use; parser should parse into `BinaryOp.Custom`/`Func` name; P2 parser S | `Expr.Binary`/`Func` with op name; parser | P/parse, P/ast, Pl/bind | S; P2 (low priority; W9b may need) |
| EX-25 | `UNPACK`/`POSITIONAL` etc special functions | `UNPACK(...)` parsed as function (unknown function); 2.0.1 grammar `UnpackExpression`; not probed; low priority | `SELECT UNPACK(...)`? P1 JSON/VARIANT? mark unverified | parser passthrough function call | P/parse | S; defer |
| EX-26 | `SEXPR`/`LIST`/`STRUCT` constructors | list/struct/map done; `STRUCT_PACK`, `MAP` call; `LIST_VALUE`; `ARRAY` added QG-21; `TUPLE` via `(a,b)`/`ROW`; `SEXPR`? not needed | `LIST_VALUE(1,2)` normal function (P4/W4); `STRUCT_PACK(a := 1)` works? probe buckdb: `SELECT struct_pack(a := 1)` likely works (named args special-case `Pl/bindexpr:1704-1720`) | no parser change; P4 functions | — | — |

### 5.4 Type-name parser

| ID | Feature | Current state (verified) | DuckDB 2.0.1 expected (probe) | AST / plan node | Files | Size / phase |
|---|---|---|---|---|---|---|
| TY-01 | Flattened `type_name: str` loses structure | `parse_type_name` (`P/parse:2015-2102`) returns lowercase/canonical string; `Expr.Cast.type_name: str`, `ColumnDef.type_name: str`; binder `resolve_type_go` string matching (`Pl/bindexpr:786-914`); cannot distinguish quoted/qualified/bounded/multiword; `render.blood` prints type text from string (loss) | Grammar `common.gram` `Type` tree; metadata `duckdb_types()` names/aliases; type name errors carry original case? (`Type with name NOTATYPE does not exist!` in oracle vs buckdb lowercases `notatype` — probe); need structured `TypeName` | `TypeName` struct (§3.2); parser `parse_type_name` returns `TypeName`; `resolve_type_catalog(TypeName)`; render_type_name; migration: keep string helper `type_name_text(TypeName)` for existing resolver until P1/P2 extension | P/ast, P/parse, P/tests, Pl/bind, Pl/bindexpr, Pl/render | M; P2 (do before or with P1b alias work; coordinate) |
| TY-02 | Multiword types | `SELECT 1::DOUBLE PRECISION` → header `precision`, value 1.0 (cast to DOUBLE then alias `precision`); `CREATE TABLE t(a DOUBLE PRECISION)` silently DOUBLE (skips `precision`); `TIMESTAMP WITH TIME ZONE` / `TIME WITH TIME ZONE` → parser at with expected `;`; `CHARACTER VARYING`, `NATIONAL CHAR`, `CHAR VARYING`, `NCHAR` not parsed; `INTERVAL DAY TO SECOND`; `FLOAT(10)` modifiers | `SELECT 1::DOUBLE PRECISION` → 1.0; `1::TIMESTAMP WITH TIME ZONE` → TIMESTAMPTZ; `'12:00:00+02'::TIME WITH TIME ZONE` ok; `CHAR(3)`, `VARCHAR(10)`, `DOUBLE PRECISION`; `BIT VARYING(5)`; `INTERVAL` range grammar; modifiers evaluated? `DECIMAL(10,2)` | `TypeName` with `modifiers`, `with_tz`; parser consumes multiword type keywords (`DOUBLE PRECISION`, `CHARACTER VARYING`, `WITH/WITHOUT TIME ZONE`, `BIT VARYING`); binder resolve; P2 parser + resolver alias; P1 types for TZ/BIT | P/parse, P/ast, Pl/bindexpr, Pl/render | S/M; P2 |
| TY-03 | Fixed-size `ARRAY[N]` vs `LIST` | `SELECT typeof([1,2,3]::INT[3])` → `INTEGER[]` vs oracle `INTEGER[3]`; resolver list suffix strips length (`Pl/bindexpr:790-799` returns `.List`); `CREATE TABLE t(a INT[3])` stores list; `INSERT INTO t VALUES ([1,2])` accepted (oracle rejects fixed-size cast? probe `SELECT [1,2]::INT[3]` → error? check); `INT[]` works as list | `INT[3]` distinct ARRAY type; `typeof` → `INTEGER[3]`; `[1,2]::INT[3]` length check; `CREATE TABLE t(a INT[3])`; `ARRAY[1,2]::INT[3]` | `TypeName.bounds: Vec<Option<Expr>>`; `LogicalType.Array { elem, len }` (P1); binder resolver maps bounds: trailing `[]` → List, `[N]` → Array; parser structured; P2 parser + resolver hook; P1 type semantics | P/parse, P/ast, Pl/bindexpr, T/types (P1) | Parser S; P1 L |
| TY-04 | Generic types `TUPLE(...)`, `ARRAY`, `SETOF`, `GEOMETRY(expr)`, `BIT VARYING(n)`, `ROW(...)` | `STRUCT(...)`, `MAP(...)`, `UNION(...)` parsed as text via paren collector; `TUPLE(INT, VARCHAR)` → Catalog Error `Type with name tuple(int,varchar) does not exist`; `UNION`/`STRUCT` inline casts work (`{'a':1}::STRUCT(a INT)` ok); `ARRAY` no type; `GEOMETRY` no type | `(1,'a')::TUPLE(INT, VARCHAR)` → `(1,'a')`; `STRUCT`, `UNION`, `MAP`, `TUPLE`, `ARRAY(T,N)`/`INT[N]`, `BIT VARYING(5)`, `GEOMETRY(...)`, `SETOF`; `duckdb_types()` parameters/parameter_types for user types | `TypeName.args: Vec<TypeName>`, `fields: Vec<(str, TypeName)>`, `modifiers: Vec<Expr>`; parser; binder resolve; P1 types for TUPLE/ARRAY/GEOMETRY | P/parse, P/ast, Pl/bindexpr, T/types | Parser S/M P2; types P1 |
| TY-05 | Qualified type names `s.mood`, `d2.s.mood`, `catalog.schema.type` | Not representable: `parse_type_name` reads one Word; `resolve_type_catalog` only calls `catalog.resolve_enum(name)` globally; `CREATE TYPE s.mood` fails today because schema itself is unsupported; after schema support, `'a'::s.mood` needs dotted type parse and schema-aware user-type lookup; `CREATE TABLE t(x s.mood)` unsupported | `CREATE SCHEMA s; CREATE TYPE s.mood AS ENUM ('a','b'); SELECT 'a'::s.mood` → 'a'; `ATTACH ':memory:' AS d2; CREATE SCHEMA d2.s; CREATE TYPE d2.s.mood ...`; qualified type names in casts/columns/function params | `TypeName.name: ObjectName`; parser consumes dotted names (with quoted parts); binder resolves user type by db/schema/name; `UserType` catalog; P2 | P/parse, P/ast, T/catalog, Pl/bindexpr, Pl/name | S/M; P2 |
| TY-06 | Aliases and base type names | `resolve_type_go` (`Pl/bindexpr:786-914`) supports bool/int/uint/float/double/varchar/text/string/date/time/timestamp/datetime/interval/uuid/blob/bytea/decimal/numeric + list/struct/map/union; P1a added `int128`, `uint128`, `uint8`, `long/short/signed`, `bpchar/char`, `binary/varbinary`, `dec`, `bignum/varint`, `double precision` and fixed the `DOUBLE PRECISION`/`CHAR(3)` failures; still missing: `oid`, `nvarchar`, `timestamp_ns/ms/s`, `time_ns`, `timestamptz/timetz`, `bit/bitstring`, `variant`, `json`, `geometry`, `array/tuple/type`. Probes `type_oid`, `type_ts_ns`, `type_time_ns`, `type_bit`, `type_variant`, `type_json`, `type_geometry` → Catalog Error type name does not exist; `type_dec38` works; `type_varchar_n` works ignored | 85 type names/41 logical types; aliases listed in audit §2.2; probes: `1::INT128` → 1; `1::OID` → 1; `'a'::BPCHAR` → 'a'; `'ab'::VARBINARY` → blob ab; `'2020-01-01'::TIMESTAMP_NS`; `'12:00:00'::TIME_NS`; `'0101'::BIT`; `'123...'::BIGNUM`; `1::VARIANT`; `'{}'::JSON`; `'POINT(0 0)'::GEOMETRY`; `'a'::CHAR(3)` → 'a'; `1::DOUBLE PRECISION` → 1.0 (`duckdb_types()` names) | aliases table in `Pl/bindexpr` driven by P1 types; parser accepts all names (word/quoted/dotted); P1 owns new `LogicalType`s; P2 parser + alias mapping; size S aliases / P1 L types | Pl/bindexpr (alias switch), T/types (P1) | S aliases; P1 |
| TY-07 | Column type optional for generated columns; no-type error | `CREATE TABLE t(a)` → Parser Error expected a type name (2.0.1: `Parser Error: Column a must have a type or be defined as a GENERATED column.`); `CREATE TABLE t(a INT DEFAULT 5)` works parser; `GENERATED ALWAYS AS (a*2) VIRTUAL` parsed but skipped (ST-25); `CREATE TABLE t(a AS (b*2))` accepted/silently skipped | `CREATE TABLE t(a)` → Parser Error "Column a must have a type or be defined as a GENERATED column."; `CREATE TABLE t(a, b GENERATED ALWAYS AS (a*2) VIRTUAL)` ok; `CREATE TABLE t(a, b AS (a*2))` ok (GENERATED optional); `CREATE TABLE t(a INT COMMENT 'x')` → Parser Error (2.0.1) | `ColumnDef.type_name: Option<TypeName>`, `generated`; parser type-or-generated rule; binder check; P2 | P/ast, P/parse, Pl/bind | S; P2 |
| TY-08 | Type modifiers semantics ignored | `CREATE TABLE t(a VARCHAR(3)); INSERT INTO t VALUES ('abcd'); SELECT * FROM t` → buckdb accepts 'abcd'; oracle probe `varchar_limit` returned ok (does DuckDB enforce VARCHAR(3)? probe showed ok `[(1,)]` meaning insert succeeded? `Oracle ok:[(1,)]` for `CREATE TABLE t(a VARCHAR(3)); INSERT INTO t VALUES ('abcd')` — so DuckDB ignores length too? It returned ok; check value? Don't claim enforcement; 2.0.1 accepts, so non-gap semantics; `CHAR(3)` pads? probe `'a'::CHAR(3)` returned `'a'` not padded → DuckDB doesn't pad. So modifiers mostly metadata only: `numeric_precision/scale` for DECIMAL and `character_maximum_length` for VARCHAR. Record metadata from TypeName modifiers in P2; cast behavior per P1/P4 | `duckdb_columns.character_maximum_length/numeric_precision/numeric_scale` columns; probe `VARCHAR(10)` typeof VARCHAR; DECIMAL(38,2) typeof DECIMAL(38,2) | `TypeName.modifiers`; binder stores metadata; P2/P1 | P/parse, Pl/bindexpr, T/catalog | S; P2 |

### 5.5 Catalog / DDL semantics, metadata, and introspection

| ID | Gap | Current state (verified) | 2.0.1 expected (probe) | Design / files | Size / phase |
|---|---|---|---|---|---|
| CT-01 | Flat `Catalog` model, no OIDs / schemas / databases | 3 flat vectors (`types/types.blood` `Catalog`); table names include dots as opaque strings; no OID, db, schema; `Catalog.find` exact-case then binder lower scan; no temp/system; `CREATE TABLE main.t` parser error at `.` expected `(`; `SELECT * FROM main.t` → Catalog Error `main.t does not exist`; `INSERT INTO main.t` parser at `.` expected select; `SELECT main.t.a FROM t` → Binder Error `table "main" not found` | `SELECT * FROM main.t` works; `CREATE TABLE main.t(a INT)` works; qualified insert works; `CREATE TABLE s.t` after `CREATE SCHEMA s` works; `SELECT * FROM t.t` with schema/table t; `main` schema exists by default; `duckdb_schemas()` rows include `memory.main`, `system.information_schema`, `system.pg_catalog`, `system.main`, `temp.main` | `T/catalog` new file with `DatabaseEntry`, `SchemaEntry`, `OID`, `Table.schema_name/database/oid`; `Catalog.new()` seeds; move Catalog pure-move first; `Pl/name` resolution; adapt exec `catalog.tables[idx]` sites | M/L; P2 (after P1a) |
| CT-02 | Name resolution (db/schema/table/column, search path, case, temp) | `catalog_lookup` exact + lower; `view_lookup` same; parser folds schema.table into one string; `Scope` alias only; multi-part column refs unsupported (`t.t.t`, `s1.t1.t` fail; select shard 36 fails); `FUNCTION`/type/table resolution are separate flat lookups; `USE`/`SET search_path` missing | `SELECT test.tbl.col FROM test.tbl` ok; `SELECT test.t.t FROM test.tbl t` → Binder Error table not found; `t.t.t` resolves column then struct field; `USE s` resolves unqualified; `SET search_path='s'`; `temp.main.t` works; `current_database/schema/schemas`; quoted identifiers preserve case (`CREATE TABLE "T"` → `duckdb_tables().table_name='T'`; unquoted query `SELECT * FROM t`? need probe) | `Pl/name` (`resolve_relation`, `resolve_column`, `resolve_type`, `resolve_function`); `ObjectName`/`Expr.Column.parts`; `Scope` extended; `Catalog.search_path`; error messages match slt regex; depends CT-01 | L; P2 (select shard 36 + projection 7) |
| CT-03 | Constraints/defaults/generated metadata + enforcement | `skip_column_constraints` drops all; `duckdb_constraints()`/`duckdb_columns()` don't exist; INSERT omitted column gets NULL not default (probe); duplicate PK insert succeeds; NOT NULL NULL inserted; CHECK/FK not enforced; generated skipped; `ALTER ADD COLUMN default` only backfills, not future inserts (`ALTER TABLE t ADD COLUMN b DEFAULT 7; INSERT INTO t VALUES (1)` → Binder Error table has 2 cols but 1 supplied; oracle also errors for 1 value? probe returned same binder error; need `INSERT INTO t(b)` to see default; `ALTER TABLE t ALTER COLUMN a SET DEFAULT 5; INSERT INTO t DEFAULT VALUES` → 5) | probes: defaults applied; constraints errors messages; `duckdb_columns` 21 cols; `duckdb_constraints` 15 cols; generated metadata `is_generated`, `generation_expression`, `column_default='CAST((a * 2) AS INTEGER)'`; `CREATE TABLE t(a INT PRIMARY KEY)` constraint rows ordering; `ALTER TABLE ADD PRIMARY KEY` validation; generated virtual evaluated on select/insert; `INSERT ... DEFAULT VALUES`; `duckdb_constraints` for NOT NULL/PK/UNIQUE/CHECK/FK | `ColumnDef` metadata; `Table.constraints/col_meta`; `Pl/bind` default/generated evaluation; `E/exec` enforcement helpers (§4.7) + DDL metadata; constraints in DDL txn undo; metadata bind (CT-10) | L (parser M, catalog+enforcement M); P2 |
| CT-04 | View metadata/dependencies | `View { name, sql }`; reparse every use; no column list, secure/recursive/temp, OID, comment; dropping base table leaves view and errors on use (matches DuckDB); view SQL stored via `render_query`; parenthesized view body fails | `CREATE VIEW v(x) AS ...` columns; `duckdb_views()` 13 cols incl. `column_count, sql, is_bound, internal, temporary, comment, tags`; `sql` normalized `CREATE VIEW v (x) AS SELECT a FROM t;`; `CREATE VIEW` with table/view name conflict messages; `CREATE SECURE/RECURSIVE` flags; no dependency edges for views | `View` fields; `Stmt/Statement.CreateView`; binder apply column aliases; `Pl/render` round-trip; metadata CT-10 | M; P2 |
| CT-05 | Macro catalog/expansion | no macro model; unknown function -> Catalog Error; `CREATE MACRO` parse fails | `duckdb_functions()` rows (21 cols) with `function_type='macro'`/`table_macro`, `macro_definition`, `parameters`, `parameter_types`, `return_type`, `function_oid`, `internal=false`, `extension_name=''` etc; user macro shadows built-in; lazy break of dependent views; `DROP MACRO`/`DROP MACRO TABLE`/`DROP FUNCTION`; OR REPLACE/IF NOT EXISTS; 140 macro rows (121 names) | `MacroDef` catalog; `Pl/bindexpr` lookup order: catalog macro before builtin; parse body at bind; table macro in `bind_table_ref`; metadata rows; DDL exec | M/L (table macros M); P2 |
| CT-06 | Sequence catalog + nextval | no sequence; `duckdb_sequences()` missing; `nextval` unknown | `duckdb_sequences()` 16 cols; sequence options; `nextval/currval/setval`; `DEFAULT nextval('seq')` stored; sequences in schema (`s.seq`); `DROP SEQUENCE`; `CREATE SEQUENCE` dup/ifne errors; `ALTER` NotImplemented | `SequenceDef`; ST-03 AST/binder/exec; eval option §4.8 | M metadata P2; eval S/M optional |
| CT-07 | Index catalog + metadata/enforcement | no index; `duckdb_indexes()` missing; `duckdb_tables().index_count` absent | `duckdb_indexes()` 14 cols (`index_name, index_oid, table_name, table_oid, comment, tags, is_unique, is_primary, expressions, sql`); `CREATE INDEX` adds; `DROP TABLE` removes index; `ALTER TABLE RENAME` blocked; `DROP COLUMN` blocked; `duckdb_dependencies()` edge table↔index | `IndexDef`; ST-04; deps CT-09; real index P5 | M P2; L P5 |
| CT-08 | Comments/tags metadata | no comment; `COMMENT ON` parser fails; metadata tables missing | `COMMENT ON` all kinds (except schema NotImplemented); `comment` fields surfaced in metadata; tags columns present but no SQL setter found → empty map | ST-09; fields on entries + `Pl/meta` emits; `tags` empty `Map` | M; P2 |
| CT-09 | Dependency tracking + DDL validation | none; `DROP TYPE`/`DROP SCHEMA` unsupported; `DROP TABLE` with FK succeeds in buckdb (probe drop_table_referenced_by_fk BD:ok) vs 2.0.1 `Catalog Error: Could not drop the table because this table is main key table...`; indexes absent; `ALTER TABLE RENAME` with dependent view succeeds (same lazy behavior) | verified matrix §4.5; `duckdb_dependencies()` rows (pg_depend-like); Dependency Error vs Catalog Error vs Constraint Error texts; OIDs in rows; CASCADE behavior (schema, type) | `Dependency` + catalog helpers `check_drop/check_alter`; `DbError.Dependency`/`TransactionContext` variants if missing; `Pl/meta` `duckdb_dependencies()`; P2 | M/L; P2 |
| CT-10 | Metadata table functions + SHOW/DESCRIBE/EXPLAIN | none; parser fails all; no metadata relations | 38 `duckdb_*` table functions with fixed column contracts; 9 `pragma_*`; `PRAGMA`/`CALL`; `SHOW`/`DESCRIBE`/`SUMMARIZE`/`EXPLAIN` result schemas §1.5; internal views depend on them | `Pl/meta` bind-time `Values` from catalog; static tables for keywords/optimizers/extensions; `Pl/bind` dispatch before generic table function error; `Pl/plan` Statement.Show/Describe/Explain; tests snapshot schemas via `DESCRIBE` probes | L (split: catalog ones M, static/stub S, SHOW/DESCRIBE S/M, EXPLAIN M); P2 (catalog introspection = exit gate) |
| CT-11 | Information schema / pg_catalog views | none | 47 internal views: 14 default main (`duckdb_tables` etc), 22 pg_catalog, 11 information_schema; names probed; SQL in `default_views.cpp`; `SELECT count(*) FROM pg_catalog.pg_class` → 47 | seed as `View` entries in `system` database at `Catalog.new` from SQL consts (new `types/system_views.blood` or `planner/system_views.blood`); no hand-built rows; verify all 47 bind; P2 | M; P2 (depends CT-10 + P1 types for casts in view SQL e.g. `::OID`, `::VARCHAR[]`? `VARCHAR[]` list exists; `OID` type P1; views using `::OID` need P1 alias/type or fallback; check bind errors) |
| CT-12 | Catalog transactions / versioning | no txn; DDL/DML rollback absent; nested begin/savepoint absent; errors leave earlier statements' changes | §4.6 probes; `BEGIN/COMMIT/ROLLBACK`; OIDs monotonic not reused; transaction state per session | `TxnState` in Catalog; undo logs in exec DDL/DML; `Stmt/Statement.Transaction`; `DbError.TransactionContext`; error-on-aborted-txn semantics to probe | M P2 (in-memory undo); XL P5 (WAL/MVCC) |
| CT-13 | Temp tables / temp schema / attached DB metadata | no temp; `CREATE TEMP TABLE` parser fails; `ATTACH` parser fails; `duckdb_databases()` missing | `CREATE TEMP TABLE t` → `duckdb_tables()` `database_name='temp', schema_name='main'` (`temp.main.t` query ok); `ATTACH ':memory:' AS d2`; `duckdb_databases()` 10 cols; `DETACH`; `CREATE TABLE d2.main.t`; `USE d2.main` | `DatabaseEntry` + `SchemaEntry` + Table db/schema fields; `Stmt.Attach/Detach`; in-memory attached db lives in same Catalog vectors keyed by db; temp objects `temporary=true`, temp db; P2 metadata; file storage P5 | M; P2 |
| CT-14 | Sessions/variables/settings/prepared/secret/trigger/extension metadata | no session state; settings absent; `SET` fails; prepared absent; secrets absent; triggers absent; extensions absent | `duckdb_variables()` (3 cols) probes; `duckdb_prepared_statements()` 4 cols; `duckdb_secrets()` 7 cols; `duckdb_triggers()` 15 cols; `duckdb_extensions()` 10 cols; `duckdb_settings()` 7 cols (`name,value,description,input_type,scope,aliases,typed_value VARIANT`) | P2: variables/settings stub in session/Catalog; `Pl/meta` providers where cheap; defer secrets/extensions/typed_value VARIANT to P8/P4; prepared rows P3 | M P2 (subset); L P8 |
| CT-15 | Default value / generated expression evaluation needs expressions in catalog | `types` cannot depend on `parser`/`planner` (package deps: parser→types, planner→types/parser/functions/storage); storing `Expr` in `Table`/`SequenceDef` from `types` package creates an upward dependency cycle if types imports planner/parser | DuckDB stores parsed expressions in catalog entries; `duckdb_columns().column_default` prints rendered expression (`5`, `nextval('seq')`, `CAST((a * 2) AS INTEGER)`); `duckdb_tables().sql` normalized DDL | **Design constraint:** keep `types` free of parser/planner types. Store `default_sql: str`, `generated_sql: str` in catalog (`ColumnMeta` in `types/catalog.blood`), plus optional bound `plan.Expr` fields only in `planner`-side cache or recompute by parsing SQL at bind time (same lazy pattern as views). At CREATE TABLE bind, validate/normalize expression to SQL text; exec INSERT/DEFAULT re-parses or uses a planner-built projection cache. Alternative: put catalog expression nodes in `planner/plan.blood` and keep `Table` metadata as SQL strings; do not make `types` import `parser` (would create a package cycle: parser depends on types). Verify package deps before coding | S/M design decision; P2 |
| CT-16 | Row/value batch storage for metadata `MAP`/`VARCHAR[]` columns | `Map(String,String)` and `List(Varchar)` value variants exist; `Value.Map`/`List`; planner/exec can build `Column` of those types? `Batch`/`Column.push_value(Value.Map(...))` likely works; `tags` map empty; `constraint_column_names` list; `parameter_types` lists with NULL elements (`['x'], [None]` probe macro) — Column nested nulls need validity handling | `duckdb_functions().parameter_types` can contain NULL (`[None]`); `duckdb_tables().column_names` list; `duckdb_constraints().constraint_column_indexes` BIGINT[]; metadata needs null elements in lists | Test `Column` list/map with NULL elements; may need `Value.List` of nullable values/Column nested validity fix (P1/P2); `Pl/meta` builder; if blocked, return NULLs per probe where tests don't require exact | S/M; P2/P1 |
| CT-17 | Error messages / error classes for catalog & DDL | existing messages differ: `Existing object v is of type View` (missing quotes) vs `Existing object "v" is of type View`; `Table with name t already exists!` vs `"t"`; `AlterTable` etc; no `Dependency Error`/`TransactionContext`/`Sequence Error` classes; parser messages `syntax error at byte ...` vs DuckDB `syntax error at or near ...` | slt error tests use `<REGEX>` for class/text; error_message_mismatch 35 fails + catalog regexes in `create/`, `select/`, `insert/`; classes: Parser, Binder, Catalog, Constraint, Conversion, Invalid Input, Not implemented, Dependency, TransactionContext, Sequence | `DbError` variants/add/format (`types/types.blood` ~1860); audit existing mismatch list by running slt after each slice; align key messages that slt checks (`tests/slt/**` regex search) | S/M per slice; P2 continuous |

---

## 6. Implementation slices, sequencing, and gates

### 6.1 Pre-slices

| Slice | Content | Files | Size | Exit gate |
|---|---|---|---|---|
| **S0 — P1a handoff + parser split** | Wait for active P1a edits to `types/types.blood`/`int128.blood` to land; then pure move `Catalog/Table/View/EnumType` into `types/catalog.blood` (no behavior change), and split `parser/parse.blood` into `lex/parse_stmt/parse_query/parse_expr/parse_type` files in namespace `bd.parser` (no behavior change). Add new keyword-table file skeleton from DuckDB `.list` files. | T/types, T/catalog (new), P/parse → P/lex/P/parse_stmt/P/parse_query/P/parse_expr/P/parse_type, P/keywords | S/M refactor | `blood check`; `blood test types`, `blood test parser`, `blood test planner`, `blood test exec`; `parity.py`, `parity_v02.py`; `sqllogictest` stays 356/573 (or record); bench unchanged (no hot-path change) |
| **S1 — Lexer/literals/operators foundation** | Tokens for `$tag$`, `E''`, `B''`, `X''`, numeric `_`/`.5`/`1.`, full punct/operator set, keyword category lookup, rewrite `is_reserved_alias/expr` + `cast/try_cast` lookahead. Parser tests for every literal/operator token; add 2.0.1 oracle probe fixture cases. | P/lex, P/keywords, P/tests | M | `blood test parser` ≥ old 79 + new; `blood check`; `parity`, `robustness`; slt: cast/try_cast shard +3 (try_cast identifiers), SET? (no, S2) |
| **S2 — Expression AST + ladder + special forms** | Add `Expr` additions (Param/Positional/Slice/Lambda/ListComprehension/IsTest/IsDistinct/AnyAll/AtTimeZone/Collate/Columns/Default/Array/MethodCall/Grouping, `Func` order_by/ignore_nulls/within_group, Window naming/frames), refactor `parse_expr` ladder, special functions (SUBSTRING/POSITION/TRIM/OVERLAY/TRY/EXTRACT aliases), struct chains `.a.b.c`, `COLUMNS(*)`, method calls, typed literals, interval qualifiers, string/number literal integration, ROW()/tuple parsing, `\|\|` verify. Parser tests + render tests. Binder: parse-plumb all new Expr; bind `#n`, `IS` tests/IS DISTINCT, `Columns` expansion, `Slice`/comprehension desugar, `AnyAll`, `MethodCall`; `NotImplemented` clean for lambda/AT TIME ZONE/collate/tuple values when types absent. | P/ast, P/parse_expr, P/parse_type, P/tests, Pl/plan, Pl/bind, Pl/bindexpr, Pl/render, Pl/tests | L | `blood test parser`/`planner` green; new tests: `SELECT #1`, `IS DISTINCT`, `ISNULL`, operators precedence, `SUBSTRING`, `COLUMNS(*)`; slt: select positional (11), filter columns_filter (7), cast try_cast (3), aggregate ordered-agg parse (2); target +~20 |
| **S3 — Query-clause grammar + binder expansions** | Parenthesized query (`SetExpr.Paren` full Query), subquery alias optional, FROM-first, CTE columns/materialized/recursive/DML parse, WINDOW clause/named windows/GROUPS/EXCLUDE, GROUP BY ALL/ORDER BY ALL, FETCH/LIMIT ALL/percent/OFFSET ROWS, DISTINCT ON, SetOp BY NAME, TABLE, star modifiers (EXCLUDE/EXCEPT/REPLACE/RENAME/qualified), `WITH ORDINALITY`, table function named args, parsing of joins kinds/LATERAL/sampling/PIVOT/AT/JOIN BY (binder NotImplemented). Binder: star expansion, CTE column aliases, named windows, GROUP/ORDER BY ALL, DISTINCT ON lowering, BY NAME, FETCH/limit percent, `#n` aliases/correlated; `NotImplemented` for recursive/LATERAL/etc. | P/ast, P/parse_query, P/parse_stmt, P/tests, Pl/plan, Pl/bind, Pl/scope, Pl/render, Pl/tests | L | parser/planner/exec tests; slt: cte (+~? column aliases/nested/aliased), window clause (+13), select multi-column (with CT-02), create view parens, order setop, limit +3; target +~60-90 across S3+S5a |
| **S4 — TypeName structure + resolver adapter** | Structured `TypeName` in parser AST; parse multiword/qualified/generic/bounded types; binder `resolve_type_catalog(TypeName)` adapter converting to existing logical types for now; `resolve_type_go` aliases extended where cheap (char/var? coordinate P1); render type names; `INT[N]`/`ARRAY` representation handed to P1 later; metadata modifiers for columns. | P/ast, P/parse_type, P/tests, Pl/bind, Pl/bindexpr, Pl/render | M | `blood test parser`/`types`/`planner`; parity cases for type names; `SELECT 1::DOUBLE PRECISION` no alias bug; `CREATE TABLE t(a DOUBLE PRECISION)`; `CHAR(3)`/`VARCHAR(10)` parse; no regression in existing types tests; coordinate with P1b (types) |
| **S5a — Catalog core + name resolution + schemas/DB/temp** | New `types/catalog.blood` structures (Database/Schema/OID/Table/View fields), `Pl/name` resolution, multi-part column refs/struct chains/positional (`#n` already S2), schema/db qualified names, `CREATE/DROP SCHEMA`, `USE`, `ATTACH`/`DETACH` in-memory metadata, temp tables (schema/db flags), error messages; exec DDL arms adapt; Catalog metadata fields. | T/catalog, T/types (move only after P1a), P/ast, P/parse_stmt, P/tests, Pl/plan, Pl/bind, Pl/scope, Pl/name, Pl/render, E/exec, E/tests, Pl/tests | L | `blood test ...`; parity; slt: select multi-column (36+), projection_names (7), create schema cases; target +40-50 |
| **S5b — DDL objects + DML grammar (catalog metadata)** | `CREATE TABLE` constraints/defaults/generated metadata + enforcement (§4.7); `CREATE/DROP/ALTER TABLE` actions (ALTER COLUMN/DEFAULT/NOT NULL/TYPE/USING, ADD/DROP CONSTRAINT with 2.0.1 NotImplemented for check/drop); `CREATE/DROP/ALTER VIEW` fields; `CREATE/DROP TYPE` (struct/union/enum select/if not exists/or replace); `CREATE/DROP SEQUENCE`; `CREATE/DROP INDEX` metadata; `CREATE/DROP MACRO/FUNCTION` + expansion; `CREATE TRIGGER` parse+metadata (execution NotImplemented); `COMMENT ON`; all `CREATE OR REPLACE`; `DROP` generalization/CASCADE rules; DML: INSERT extensions (DEFAULT, DEFAULT VALUES, BY NAME, OR, ON CONFLICT parse), UPDATE FROM parse+bind (exec maybe NotImplemented/P7), DELETE USING parse+bind, TRUNCATE options, MERGE parse+NotImplemented, COPY generic options parser/NotImplemented. | P/ast, P/parse_stmt, P/parse_expr, P/parse_type, P/tests, T/catalog, Pl/plan, Pl/bind, Pl/bindexpr, E/exec, E/tests, Pl/tests | XL (split into S5b1 DDL core table constraints/defaults; S5b2 DDL objects/type/seq/index/macro; S5b3 DML grammar) | gates per sub-slice; slt create_as (+15), create_or_replace (+4), insert/extensions, types/enum; target +30-50 |
| **S5c — Catalog introspection + SHOW/DESCRIBE/EXPLAIN** | `Pl/meta` 38 duckdb funcs (catalog subset + static), 9 pragma functions, `PRAGMA`/`CALL`, `SHOW`/`DESCRIBE`/`SUMMARIZE`, `EXPLAIN` text, seed 47 internal views (`types/system_views.blood`), session variables/settings stub, `duckdb_variables()`, `duckdb_functions()` hybrid (builtins + macros), `duckdb_types()` rows, `duckdb_dependencies()`. | Pl/meta (new), types/system_views (new), Pl/bind, Pl/plan, Pl/parse_stmt, P/ast, P/tests, E/exec stub | L | `DESCRIBE`/`SHOW` probes snapshot; `SELECT count(*) FROM pg_catalog.pg_class` etc; all 47 internal views bind; slt: limit/order SET/PRAGMA statements (+~10), filter columns? no; target +10-20 |
| **S5d — Transactions/undo + sequences eval** | `Catalog.txn` undo logs in every DDL/DML arm; `BEGIN/COMMIT/ROLLBACK/START/END/ABORT` (errors match); OID non-reuse; sequence nextval eval (or NotImplemented); settings stored per session; `CREATE SECRET`/`LOAD/INSTALL` stubs. | T/catalog, E/exec, Pl/bind, Pl/plan, P/ast, P/parse_stmt, tests | M | probes `ddl_tx_rollback`, `tx_insert_rollback`, `tx_ddl_commit`, nested begin; slt unchanged or +BEGIN lines; parity cases new; txn error semantics check |
| **S6 — Deferred-query grammar acceptance sweep** | Recursive CTE, LATERAL, ASOF/POSITIONAL/NEAREST, sampling, PIVOT/UNPIVOT, table macros/dml CTE, replacement scans, query(), table named args; parse tests + binder NotImplemented tests matching error class; COPY FROM AST; ATTACH file NotImplemented; CONNECT etc parse-ack; robustness/fuzz inputs. | P/parse_*, P/ast, Pl/bind, tests | L | every audit §1.1/§1.2 row has either implementation or deliberate NotImplemented test; `robustness` extended; slt no regressions |
| **S7 — Execution unlocks for slt hot spots** (can interleave with P3 but P2-adjacent) | Implement exec for: UPDATE FROM (19 fails), DELETE USING, star/COLUMNS/slt; CTE materialization?; ORDER BY ALL/GROUP BY ALL; DISTINCT ON; window clause (existing exec); `#n`; limit percent; CTAS columns/WITH NO DATA; name resolution; defaults/constraints; sequences if tests; error message parity iterations from `failmap.txt`. | E/exec, Pl/bind, P/parse, tests | L | slt target; run `tests/sqllogictest.py --json` after each change |
| **S8 — Final P2 gate** | Full statement matrix test file (every statement in §1.1 parses/binds/NotImplemented), catalog schema snapshot tests, parity 268 cases + new P2 cases, robustness, `blood check/lint/test`, reviewer APPROVE. | tests + docs | M | P2 exit gate: all audit rows dispositioned; slt improved + documented; no regressions |

### 6.2 Sequencing recommendation (concise)

1. **Do S0 first** (pure move/split) — after P1a uncommitted edits land. Parallel lanes can't safely edit `parser/parse.blood` or `types/types.blood` before the split.
2. **Serial parser lane**: S1 → S2 → S3 → S4 are parser-file-heavy; run them sequentially in one lane to avoid conflicts. While S1/S2 runs, a second lane can prepare `docs/p2-probe-fixtures`/tests and `Pl/meta` schema probes but must not touch parser files. `Pl/bind` edits from S2/S3 should be reviewed against the other lane's `bind_expr` edits (P1a/W1 may be active).
3. **Catalog lane starts after S0 and can overlap with S2/S3 parser work** only on new files (`T/catalog`, `Pl/name`, `Pl/meta`, `types/system_views`), not on `P/parse*`; the first catalog slice that edits `bind.blood`/`exec.blood` (S5a/S5b) should land while parser lane is between slices (or have a merge/review gate).
4. **S5c (introspection) after S5a/S5b** because metadata rows depend on catalog fields; can start `Pl/meta` headers/providers for static tables early.
5. **S5d transactions after S5b** DDL arms exist; independent of S5c.
6. **S6 deferred grammar sweep** after S2/S3 parser foundations; can be parallel to S5c/S5d on P/parse/Pl/bind? No—conflicts with parser/binder; sequence it.
7. **S7 execution unlocks** run as a dedicated lane after S5a/S5b; it will move slt numbers most (update/select/order/limit). P7-era work (recursive, pivot, lateral, merge exec, asof) stays out of P2 or explicitly scheduled later.
8. Every slice: fresh reviewer subagent; `blood check` + `blood lint`; `blood test <touched packages>` + full `blood test` for cross-package; `python3 tests/parity.py`, `python3 tests/parity_v02.py`; `python3 tests/robustness.py`; `python3 tests/sqllogictest.py --json`; `python3 tests/bench.py --skip-generate` only if `exec` hot path touched. Commit only on APPROVE.

### 6.3 sqllogictest 356/573 improvement plan (measured baseline → targets)

Baseline failure map (from `failmap.txt`, per file; classes):

| File | Fails | Main classes | P2 slice(s) that unlock |
|---|---:|---|---|
| select/test_multi_column_reference.test | 36 | Parser 16, Catalog 15, msg 5 | S5a name resolution (CT-02) + EX-18 struct chains + QG-08 EXCLUDE dotted; biggest single win |
| cte/test_cte.test | 20 | Parser 15, Catalog 3, unexpected 1, msg 1 | S3 CTE columns/materialized/parens (some need recursive exec P7) |
| update/test_update_from.test | 19 | Parser 10, result_mismatch 9 | S5b parser/binder + S7 exec UPDATE FROM (P7 if deferred) |
| create/create_as.test | 17 | Parser 7, Catalog 7, msg 3 | S5b CTAS columns/WITH DATA/OR REPLACE + S5c PRAGMA? (pragma_table_info not in this file; names) |
| types/nested/array/array_simple.test | 13 | Catalog 5, result 4, Parser 3, Binder 1 | P1 (ARRAY type/functions) mostly; S4 parser bounds is prerequisite |
| window/test_window_clause.test | 13 | Parser 7, msg 6 | S3 named windows + S7 binder error messages |
| select/test_positional_reference.test | 11 | Parser 6, msg 5 | S2 `#n` |
| filter/test_columns_filter.test | 7 | Catalog 4, Parser 3 | S2 EX-15 COLUMNS(*) expansion + S3 DISTINCT ON |
| select/test_projection_names.test | 7 | Catalog 5, Parser 2 | S5a/c `pragma_table_info` + qualified names |
| window/test_basic_window.test | 7 | msg 2, result 2, Binder 1, Parser 2 | S3/S7 error messages + window semantics P3 |
| cte/test_cte_in_cte.test | 5 | Parser 2, unexpected 1, NotImplemented 1, msg 1 | S3 CTE column aliases/nested/parse; recursive exec P7 |
| insert/test_insert_invalid.test | 5 | msg 5 | S5b error message parity (Binder/Catalog texts) |
| join/inner/test_join_duplicates.test | 5 | Catalog 3, Parser 2 | S5a name resolution (schema/table/cols) + S6 joins? |
| order/test_order_by.test | 5 | Binder 3, unexpected 1, Parser 1 | S3 QG-33 setop ORDER BY + S5c SET/stub |
| create/create_or_replace.test | 4 | Catalog 1, msg 1, Binder 1, unexpected 1 | S5b OR REPLACE table + error text |
| order/test_order_by_exceptions.test | 4 | unexpected 2, Parser 1, Binder 1 | S3 QG-33 + SET stub |
| cast/test_try_cast.test | 3 | Parser 3 | S1 keyword lookahead/EX-12 |
| order/negative_offset.test | 3 | msg 3 | S3 QG-33 error texts |
| delete/test_delete.test | 5 | msg 2, Parser 2, result 1 | S5b DELETE USING + S7 |
| limit/limit_exceeds_child_cardinality.test | 2 | Parser 2 | S3 subquery no alias + S5c PRAGMA |
| limit/test_preserve_insertion_order.test | 1 | Parser 1 | S5c SET stub |
| aggregate/aggregates/test_aggregate_types.test | 4 | Parser 2, unexpected 2 | S2 ordered aggregate parser (exec P3) |
| aggregate/aggregates/test_minmax.test | 4 | Parser 1, Binder 1, Catalog 2 | S5c SET stub + name resolution/functions |
| filter/between_nested_exponential.test | 2 | Parser 1, timeout 1 | S5c SET + exec per-row perf (P3) |
| join/inner/test_join.test | 1 | Parser 1 | S5c SET |
| insert/test_insert_type.test | 2 | Parser 1, result 1 | S5c SET + result typing |
| aggregate/group/test_group_null.test | 2 | Parser 1, result 1 | S5c SET default_null_order behavior P3/P8 |
| types/** (other) + setops result/order + window result | ~10 | P1/P3 result | P1/P3, not P2 |

Estimated P2-addressable wins (not a commitment; measure after each slice):
- S5a name resolution: ~44-50 passes (select multi-column 36 + projection 7 + create schema bits + join dup).
- S3 query grammar: window clause +13, CTE ~15-20 (excluding recursive exec), limit +3, order setop +6, select positional via S2 +11, create view parens/create_as partial.
- S2 expression: positional 11, columns_filter 7, try_cast 3, aggregate ordered-agg parse 2.
- S5b DDL/DML: create_as ~12-15, create_or_replace ~3, insert invalid messages 5, delete/update parse parts.
- S5c metadata/settings stubs: ~10-12 (`SET`/`PRAGMA` statement ok).
Realistic **P2-only target: 356 → ~450-480** (≈78-84%) after S2/S3/S5a/S5b/S5c, with S7 UPDATE FROM (+19) and P7/P3 exec items (recursive CTE, window result/msg, array P1) pushing toward ~500+. Set CI gate incrementally (e.g. `pass >= 400` after S5a, `>= 450` after S5b/S5c) rather than one big jump; record exact per-slice snapshots in the docs ledger. Do not chase result_mismatch/error_message_mismatch until binder behavior matches; error-message parity is often cheapest (many `error_message_mismatch` rows in create/insert/window).

Also parity harnesses: 268 v0.2 golden cases must stay green after each slice; add new P2 parity cases for: qualified names (`test.tbl.col`), positional `#1`, CTE column aliases, named windows, `#n`, `IS DISTINCT`, `DOUBLE PRECISION` cast, dollar/E/B/X literals, `COLUMNS(*)`, CTAS column list/WITH NO DATA, `CREATE OR REPLACE TABLE` replace, `CREATE SCHEMA`+qualified create/select, constraints/defaults probes (DEFAULT, PK duplicate error text), `COMMENT ON`, `CREATE SEQUENCE` + `duckdb_sequences()`, metadata table schemas, `SET`/`SHOW`/`PRAGMA`/`DESCRIBE` outputs, transactions rollback. Compare against 2.0.1 oracle with `tests/parity.py` style.

### 6.4 Cross-lane conflict map

| Lane | Files currently/expected hot | P2 interaction |
|---|---|---|
| P1a types (active uncommitted) | `types/types.blood`, `types/int128.blood` | S0 catalog move must wait for P1a to land; `T/catalog` new file safe; don't edit types.blood concurrently |
| P1b types (future) | `types/types.blood`, `Pl/bindexpr` `resolve_type_go` | S4 TypeName resolver adapter touches same function; coordinate owner or rebase S4 after P1b; keep alias switch in one place |
| W1 functions (just landed `aaaa716`) | `functions/*`, `Pl/bindexpr` function dispatch, `parser/parse.blood`? (W1 commit message says functions; check future) | S1/S2 parser edits vs W1 may share `parse.blood`; split first; bind_expr macros/table funcs vs W1 scalar dispatch order |
| P3/P5/P6/P7 later | `E/exec`, `T/types`, `Pl/bind` | P2 defines AST/plan/catalog interfaces; P5 replaces txn undo; P3 exec window/agg; P7 exec DML/MERGE; P6 COPY |
| P8 | settings/secrets/CLI | P2 stubs settings/secrets AST; P8 fills registries |

---

## 7. Unverified / open items

1. **Trigger semantics beyond probes**: only `AFTER INSERT/DELETE FOR EACH STATEMENT` confirmed firing; row-level `NEW`/`OLD` table/column references, `UPDATE OF cols`, `INSTEAD OF`, `MERGE` trigger body, and `INSERT` trigger effects on trigger lookup order were not fully probed. DuckDB 2.0.1 itself returns `Not implemented` for several forms; capture exact error classes before binding.
2. **`CREATE TABLE ... PARTITIONED BY` / `SORTED BY` placement**: grammar puts options before `AS` in CTAS; probe `CREATE TABLE t PARTITIONED BY (a) AS SELECT ...` not run (only the audit's post-SELECT form, which 2.0.1 rejected).
3. **`DROP ... CASCADE` full matrix**: verified schema/type CASCADE and FK/RESTRICT blockers, but not CASCADE on FK parent (does it drop child table or error?), trigger/macro/index cascade messages, `DROP INDEX IF EXISTS` behavior, multi-name DROP parse (2.0.1 parses then NotImplemented).
4. **Catalog transaction error semantics**: what DuckDB does after an error inside `BEGIN` (auto-aborts? `COMMIT` errors `cannot commit - no transaction is active`? rollback required?) and `BEGIN READ ONLY/WRITE` enforcement, `SET` inside transaction rollback, OID/catalog version behavior across commit — only basic DDL/DML rollback and nested BEGIN probed.
5. **`duckdb_dependencies()` edges**: only one row observed for a table+index scenario; exact classid/objid meaning (table↔index direction), FK edges, type edges, trigger edges not mapped; views confirmed absent. Query joining OIDs to names needs verifying.
6. **Secret types/storage**: `duckdb_secret_types()` lists only `http` in this environment; `S3` creation worked (built-in config provider?), `CREATE SECRET` default persistence created `s.duckdb_secret` (removed); production behavior of storage specs (`IN`, `TEMPORARY`, scope) needs P8 probes in an isolated `secret_directory`.
7. **Tags**: metadata `tags MAP(VARCHAR,VARCHAR)` columns exist, but no 2.0.1 SQL statement to set tags found in grammar; whether `COMMENT ON ... TAGS` or a function sets them is unverified → emit empty maps.
8. **`||` precedence and operator grammar**: `||` is not visible in the `expression.gram` excerpt (likely in `OtherOperator`/`OperatorLiteral` list not printed fully); DuckDB precedence of `||` vs `+`/comparison not probed. Verify before the S2 ladder rewrite; include `SELECT 'a'||1+2` probes against 2.0.1 and current buckdb tests.
9. **Keyword-category migration impact**: adopting 2.0.1's 508-keyword categories may change identifier/alias parsing of words currently allowed by buckdb (e.g. `all`, `precision`, `default`, `position`, `overlay`, `try_cast`, `partition`, `window`, `filter`). Need a regression sweep over existing 79 parser tests + parity cases before locking S1; exact placement of words in lists to be copied, not guessed.
10. **Type-name resolution for user STRUCT/UNION types and qualified types with P1 types**: `resolve_type_go` interacts with P1b's new `LogicalType` variants; whether user types are stored as `LogicalType.Enum/Struct/Union` or a nominal `UserTypeRef` affects catalog/type identity and `typeof` output (`ENUM('a','b')`, `UNION(a INTEGER, b VARCHAR)`); plan to probe `typeof` of named user types.
11. **`COLUMNS(*)` exact expansion semantics**: slt `test_columns_filter.test` has several contexts (FILTER, DISTINCT ON, HAVING, QUALIFY, aggregate args); exact DuckDB expansion rules (list of all columns vs regex/list, per-column aggregate filter) not fully probed; one probe `SELECT sum(x) FILTER (WHERE COLUMNS(*) IS NOT NULL) FROM ...` result needs checking.
12. **`ORDER BY ALL` semantics**: expansion order and whether it includes aliases/expressions; GROUP BY ALL with aliases/duplicates/aggregate-only select list; probe against 2.0.1 for edge cases before implementing.
13. **`DISTINCT ON` lowering**: DuckDB semantics with ties/order; probe ordering dependence; slt only one query.
14. **Metadata column value details**: `duckdb_tables().estimated_size`, `sql` normalization text format, `duckdb_indexes().expressions` formatting (`[a]` probe), `duckdb_views().sql` exact spacing (`CREATE VIEW v (x) AS SELECT a FROM t;`), `duckdb_columns().character_maximum_length/numeric_*` values for types, `duckdb_types().parameters/parameter_types` for struct/union types, `duckdb_functions()` fields for built-ins vs macros; tests may compare only selected columns, but snapshot all columns via `DESCRIBE`/probe.
15. **`information_schema`/`pg_catalog` views bindability**: SQL in `default_views.cpp` uses casts (`::OID`, `::VARCHAR[]`, `::BOOL`), lambdas (`[lower(x) for x in ...]` in `referential_constraints`), `UNNEST(generate_series(...))`, `query_table`? Some features may not be available in buckdb until later phases; decide which views are implemented in P2 vs stubbed. `pg_catalog.pg_class` count 47 depends on catalog rows.
16. **Sequence evaluation with mutable catalog**: whether Blood allows mutating `Catalog.sequences` through exec signatures cheaply was not tested; option in §4.8.2 deferred NotImplemented is safe for P2.
17. **Header lines up to 348/offset are from the audit at an earlier tree state**; audit claimed line refs for `types.blood` (`:2841-2845`, `Catalog`) have shifted under P1a edits (now around 2898 in working tree). Cite symbols.
18. **Blood file-split feasibility**: same-package multi-file namespace works for `types` (`types.blood` + `int128.blood`); no parser split tested yet. If `blood` tooling requires explicit exports or file-level visibility, S0 split may need `pub` review; test before committing.
19. **Prepared statements**: `PREPARE` grammar/type list, `EXECUTE` params values, `DEALLOCATE PREPARE`, parameter naming `$name` vs `$var` resolution (`SET VARIABLE x=5; SELECT $x`) not fully probed; 2.0.1's `$x` behavior may depend on whether a prepared statement is active.
20. **`CREATE SECRET` in P2 scope**: whether P2 should parse+bind+NotImplemented or implement metadata-only; P8 owns; document choice in slice review.
21. **`ALTER TABLE ALTER COLUMN TYPE` coercion/`USING` exec**: P2 binder/parser; exec type conversion can reuse `to_cast`/cast code (P1 decimal/etc), but existing data rewrite/validation (`Constraint Error` on incompatible values) not probed.
22. **`UPDATE FROM` / `DELETE USING` execution in P2 vs P7**: 19 slt fails hinge on it; task scope says P2 includes catalog/DDL/grammar; scheduler must decide whether S7 pulls it into P2 (recommended if slt target needs it).
23. **Test baseline cached**: `blood test parser` reported `cached=79`; counts of planner tests (61 per audit) not re-run in this lane. No code changed, so cached results should stand.

---

## 8. Evidence index

| Probe file | What it measures |
|---|---|
| `/tmp/p2probe/probe.py` + `out_stmts.txt` | 115 statement probes (`id<TAB>ORA<result><TAB>BD<result>`): statement dispatch, DDL families, txn, set/pragma/call, explain/describe/show, copy, merge, alter, drop, CTAS, constraints |
| `/tmp/p2probe/probe2.py` + `out_expr.txt` | 230 query/expression probes: FROM-first, CTE/recursive/materialized/DML, lateral, joins, sampling, star/COLUMNS, unnest, lambdas/slices/comprehensions, literals, IS forms, operators, ANY/ALL, collate/AT TZ, tuples, named args, ordered aggs, params, intervals, type-name casts/aliases, macros/types/views/schemas/constraints/triggers |
| `/tmp/p2probe/probe3.py` + `out3.txt` | 126 probes: metadata/introspection column contracts, view/table/txn/DDL edge cases, operator list, foreign keys, mapping/casts, MySQL-ish forms |
| `/tmp/p2probe/probe4.py` + `out4.txt` | Script (loops, no tuple list): full `DESCRIBE` column lists for 20+ `duckdb_*` table functions, catalog rows, dependency rows, internal view names, keyword/optimizer/settings/function counts, secrets, transaction OIDs, `duckdb_tables().sql`, `PRAGMA` outputs |
| `/tmp/p2probe/probe5.py` + `out5.txt` | 74 probes: subquery alias `FROM (SELECT ...)`, `CREATE OR REPLACE TABLE`, view body/paren queries, qualified names (`main.t`), double precision, char/varchar, CTE aliases, `WITH NO DATA`, `SHOW`/`DESCRIBE`, window named/none/groups, `#n` variant, `SET VARIABLE`/`$x` |
| `/tmp/p2probe/probe6.py` + `out6.txt` | Script (loops): colon aliases, dependency names, DROP TYPE CASCADE, information_schema/pg_catalog view list, `pg_class` count, trigger statement firing, PRAGMA columns, SET/SHOW unknown settings, search_path/USE, DETACH, `duckdb_functions` type counts, macros in catalog, secret types/storage, COPY options, FROM-first details, TABLE statement, internal view count |
| `/tmp/p2probe/slt_all.txt`, `fails.txt`, `failmap.txt`, `stats.py` | Verbose sqllogictest run (356/573) with per-file/per-class failure map and failing SQL text |
| `/tmp/duckdb-src-201/src/parser/peg/grammar/statements/*.gram` | Authoritative 2.0.1 grammar; `keywords/*.list`; `src/catalog/default/default_views.cpp` internal views SQL |

No repo file other than `docs/p2-parser-catalog-design.md` was created or modified;
scratch probes live under `/tmp/p2probe/` (not durable, reproducible from the scripts
listed above).

