# Engine / systems gap inventory: buckdb vs DuckDB 2.0.1

Read-only audit. Repo: `/home/garrett/workspace/buckdb` (no repo files modified; probe
artifacts under `/home/garrett/.hermes/cache/scratch/probe20/`).
Oracle: `/home/garrett/.venvs/duckdb-2.0/bin/python` (`duckdb.__version__ == '2.0.1'`);
1.4.0 baseline at `/home/garrett/workspace/goose/.venv-gt/bin/python`.

This is the engine/systems inventory only. Scalar/aggregate/window function *names* are
another lane; function families are mentioned only where an engine subsystem (VARIANT,
JSON, lambdas, bitwise, etc.) needs them.

Sizes: **S** small (≤ ~1 day / narrow), **M** medium (a few days / one subsystem slice),
**L** large (1–2 weeks / cross-package), **XL** architectural (multi-week, multiple
packages, new runtime model).

---

## 0. Baseline snapshot

### buckdb today (from code + PLAN.md)

- In-memory analytical engine in Blood: `types`, `parser`, `functions`, `planner`,
  `exec`, `storage`, `cli` (`bloodduck-bin`), `bux_backend`, `bux`. Workspace:
  `workspace.blood` members list.
- Catalog is a plain struct held in memory: `Catalog { tables, views, enums }`
  (`types/types.blood:2841-2845`), tables hold a fully materialized `Batch`
  (`types/types.blood:2799-2803`), views hold only SQL text (`types/types.blood:2832-2835`).
- Query path is single-statement, single-threaded: `cli/main.blood:38-57` and
  `bux_backend/backend.blood:388-418` call `bd.parser.parse_sql` →
  `bd.plan.plan_stmt` → `bd.exec.execute` per statement. `execute`
  (`exec/exec.blood:3283`) mutates `Catalog` in place.
- Parser AST (`parser/ast.blood:4-20`) has 15 statement variants; planner `Statement`
  (`planner/plan.blood:198-222`) mirrors them.
- Tests per PLAN.md: 411 package tests + 11 expected bux native-link refusals;
  parity 128/128 vs DuckDB 1.4.0, parity_v02 139/140 (known order-flaky), robustness
  248/248. Test counts: types 45, parser 79, planner 61, exec 80, functions 78,
  storage 29 + duckdb 12, cli 10, bux_backend 17, bux VM 11.

### DuckDB 2.0.1 probed surface

| Probe | Result |
|---|---|
| `duckdb_types()` | 317 rows, **85 distinct type names**, **41 distinct logical types** |
| `duckdb_keywords()` | **508** entries |
| `duckdb_settings()` | **167** settings (read-only + session/global) |
| `duckdb_functions()` | **3327** entries: 1781 scalar, 1177 aggregate, 174 table, 140 macro, 38 pragma, 13 window, 4 table_macro |
| `duckdb_optimizers()` | **46** optimizer passes |
| `duckdb_extensions()` | **32** extension entries; loaded by default: `core_functions`, `icu`, `json`, `parquet` |
| `duckdb_databases()` | `memory`, `system`, `temp`; attached DBs via `ATTACH` |
| internal views | 33: 22 `pg_catalog`, 11 `information_schema`; plus `duckdb_*` table functions |
| `.duckdb` file created by 2.0.1 | magic `DUCK` at offset 8, **header version 999 at offset 12** (new v2 storage format; docs: older versions cannot read it) |
| 2.0 new/changed syntax probed | `CONNECT/DISCONNECT`, `CREATE TRIGGER`, `MERGE`, `PIVOT/UNPIVOT`, `ASOF/POSITIONAL/SEMI/ANTI/NEAREST`, `QUALIFY`, `GROUPING SETS/ROLLUP/CUBE`, `USING SAMPLE`, `EXCLUDE/REPLACE/RENAME/COLUMNS(*)`, `USING SAMPLE`, `FETCH FIRST`, `GROUP BY ALL`, data-modifying CTEs, `SECURE VIEW`, `CREATE TYPE ... AS UNION/STRUCT`, `BIGNUM`, `VARIANT`, `TIME_NS`, `TIMESTAMP_NS/MS/S`, `TIMESTAMPTZ/TIMETZ`, `BIT`, `GEOMETRY`, `JSON`, `TUPLE`, `INT[N]` fixed arrays, `CREATE SCHEMA s.t` nested schema, `CREATE SEQUENCE`, `CREATE SECRET`, `CREATE MACRO`, `CREATE INDEX`, `ALTER VIEW`, `EXPORT/IMPORT DATABASE`, `SHOW ...` |
| 2.0 changes confirmed | single-arrow lambda `x -> ...` now rejected (use `lambda x: ...`); new PEG parser; v2 storage default; async I/O; Quack server (`-serve/-connect`, `quack_serve`); ICU is an extension replacing bundled ICU |

DuckDB 2.0.1 statement set per docs (`sql/statements/overview`): ANALYZE, ALTER DATABASE,
ALTER TABLE, ALTER VIEW, ATTACH/DETACH, CALL, CHECKPOINT, COMMENT ON, CONNECT/DISCONNECT,
COPY, CREATE INDEX, CREATE EXTENSION REPOSITORY, CREATE EXTERNAL RESOURCE, CREATE MACRO,
CREATE SCHEMA, CREATE SECRET, CREATE SEQUENCE, CREATE TABLE, CREATE VIEW, CREATE TRIGGER,
CREATE TYPE, DELETE, DESCRIBE, DESTROY EXTERNAL RESOURCE, DROP, EXPORT/IMPORT DATABASE,
INSERT, LOAD/INSTALL, MERGE INTO, PIVOT, PREPARE/EXECUTE/DEALLOCATE, REGISTER EXTERNAL
RESOURCE, SELECT, SET/RESET, SET VARIABLE, SHOW/SHOW DATABASES, SUMMARIZE, transactions,
UNPIVOT, UPDATE, UPDATE EXTENSIONS, USE, VACUUM.

Note: DuckDB 2.0.1 does **not** support `CREATE ROLE/USER/GRANT/REVOKE` (parser error);
roles/users are not a parity gap.

---

## 1. SQL statement and grammar surface

### 1.1 Statement matrix (DuckDB 2.0.1 → buckdb)

buckdb parse entry: `parser/parse.blood:394-404` dispatches only `create`, `drop`,
`insert`, `update`, `delete`, `truncate`, `alter`, `copy`; everything else falls into
`parse_query` (so `EXPLAIN`, `SET`, `SHOW`, `DESCRIBE`, `SUMMARIZE`, `CALL`, `BEGIN`,
`TRUNCATE`? handled, `PIVOT`, `MERGE`, etc. are syntax errors or misparsed as `SELECT`).
AST `Stmt` (`parser/ast.blood:4-20`) constrains the planner/exec contracts.

| Statement / form | DuckDB 2.0.1 (probed) | buckdb today | Code refs | Size |
|---|---|---|---|---|
| SELECT / VALUES / set ops / WITH | supported; non-recursive only in buckdb | partial (see 1.2) | `parse.blood:780-1074` | see 1.2 |
| INSERT | VALUES/SELECT, column list, RETURNING, `INSERT INTO ... BY NAME`, `ON CONFLICT ... DO NOTHING/UPDATE`, `OR REPLACE/IGNORE`, `DEFAULT VALUES` | VALUES/SELECT, column list, RETURNING only | `parse.blood:633-662`; `planner/bind.blood:83-142`; `exec/exec.blood` Insert | M |
| UPDATE | `SET a=..., (a,b)=(...)`, `FROM`, `USING`, `WHERE`, RETURNING | single `SET col = expr` list, `WHERE`, RETURNING; no FROM/USING/multi-col | `parse.blood:664-689` | M |
| DELETE | `USING`, WHERE, RETURNING | basic WHERE/RETURNING | `parse.blood:691-703` | S/M |
| TRUNCATE | `TRUNCATE [TABLE]`, multiple, CASCADE? | single table only | `parse.blood:705-710`; `ast.blood:13` | S |
| MERGE INTO | supported (`WHEN MATCHED ... UPDATE`, `WHEN NOT MATCHED ... INSERT`, probed OK; multiple source rows semantics) | missing | no AST/plan | L |
| CREATE TABLE | full column defs: types, DEFAULT, NOT NULL, CHECK, PK/UNIQUE/FK, GENERATED ALWAYS AS ... VIRTUAL, COMMENT; `CREATE [OR REPLACE] [TEMP] TABLE`, CTAS, `WITH NO DATA` | basic columns; **column constraints/defaults are silently skipped** by `skip_column_constraints`; no TEMP; no WITH NO DATA; generated/constraints absent | `parse.blood:544-579, 581-591` | M/L |
| CTAS | `CREATE [OR REPLACE] TABLE ... AS query [WITH NO DATA]` | AS query + OR REPLACE/IF NOT EXISTS | `parse.blood:552-557`; `bind.blood:76-79` | S |
| CREATE/DROP VIEW | `CREATE [OR REPLACE] VIEW [IF NOT EXISTS] name [(cols)] AS ...`, `SECURE VIEW`, `ALTER VIEW`, dependency tracking | AS query, or replace / if not exists, no column list, no SECURE, no ALTER | `parse.blood:529-543`; `bind.blood:276-283` | M |
| CREATE/DROP TYPE | `CREATE TYPE ... AS ENUM (...)`, `... AS UNION(...)`, `... AS STRUCT(...)`; `DROP TYPE` | ENUM only, global (no schema); no DROP TYPE; inline `UNION(...)` casts work via `resolve_type` only | `parse.blood:507-528`; `bind_expr.blood:717-880` | M/L |
| CREATE/DROP SCHEMA | `CREATE SCHEMA [IF NOT EXISTS] s`; nested `CREATE SCHEMA s.t` probed OK | missing | no AST | M |
| CREATE/ALTER/DROP SEQUENCE + `nextval/currval/setval` | supported; options START/INCREMENT/MINVALUE/MAXVALUE; `setval`; `duckdb_sequences()` | missing | no AST/plan | S/M |
| CREATE/DROP INDEX | `CREATE [UNIQUE] INDEX ... ON t(cols)`; ART index; dependency tracking; `REINDEX` not a statement (probe parse error); `DROP INDEX` | missing | no AST | M metadata / L real ART |
| CREATE MACRO | scalar and table macros (`CREATE MACRO m(x) AS ...`, `AS TABLE SELECT ...`); `OR REPLACE`; appear in `duckdb_functions`; 140 macro entries (121 names) | missing | no AST/plan | M |
| CREATE TRIGGER / DROP TRIGGER | 2.0 feature: `CREATE [OR REPLACE] TRIGGER name BEFORE/AFTER INSERT/DELETE/UPDATE OF cols ON table [REFERENCING OLD/NEW TABLE AS alias] FOR EACH ROW/STATEMENT <one statement>`; `duckdb_triggers()`; limitations documented | missing | no AST/plan | L/XL |
| CREATE SECRET / DROP SECRET | `CREATE SECRET (TYPE ..., KEY_ID ..., SECRET ...)`, named secrets, persistent local-file secrets, `duckdb_secrets()`; secret types list | missing | no AST | M (engine) / L (secret manager) |
| CREATE EXTENSION REPOSITORY / CREATE EXTERNAL RESOURCE / REGISTER / DESTROY / SHOW EXTERNAL RESOURCES / UPDATE EXTENSIONS | present in 2.0 (`duckdb_extension_repositories`, `duckdb_external_resource_types`, `EXTERNAL RESOURCE` docs) | missing | — | L/XL (tied to extension model) |
| ATTACH / DETACH | `ATTACH [OR REPLACE] [IF NOT EXISTS] path AS alias (options)`; `TYPE duckdb/sqlite/postgres/mysql/iceberg/...`; read_only, encryption, storage_version; `DETACH`; `duckdb_databases()` | missing | no AST | M metadata / L real multi-DB |
| CONNECT / DISCONNECT | 2.0 statement for remote DB (Quack + PG/MySQL supported list); `CONNECT` probe needs a connected remote | missing | no AST | XL (protocol) |
| USE | `USE database` / `USE schema`; `SHOW SCHEMAS` current column | missing | — | S/M |
| COPY TO | `COPY (query) TO path`, `COPY table TO path`; formats csv/parquet/json (and extension formats); options: FORMAT, HEADER, DELIMITER, QUOTE, ESCAPE, NULL, COMPRESSION, ROW_GROUP_SIZE, ROW_GROUP_SIZE_BYTES, PARTITION_BY, OVERWRITE_OR_IGNORE, WRITE_PARTITION_COLUMNS, PARTITION_PATH, ORDER_BY, KV_METADATA, FIELD_IDS, etc. All probed basic forms OK | `COPY (query|table) TO path` with only `FORMAT csv|parquet` and `HEADER [bool|0|1]`; any other option or format is a parser error | `parse.blood:406-497`; `ast.blood:18-19`; `plan.blood:221` | L |
| COPY FROM | full table/file load with options; probed OK for CSV/Parquet (incl. DECIMAL(20,2), nested list/struct) | parser explicitly fails `COPY ... FROM is not supported` | `parse.blood:443-445` | L/XL |
| EXPORT / IMPORT DATABASE | `EXPORT DATABASE dir [(FORMAT parquet)]`; `IMPORT DATABASE` | missing | — | M/L |
| SET / RESET | `SET key=value`, `SET GLOBAL/LOCAL`, `RESET`, `RESET ALL`? (probe `RESET ALL` parse error in 2.0.1; `RESET threads` OK) | missing | no AST | M |
| SET VARIABLE / `getvariable` / `$var` | `SET VARIABLE x = 5`, `getvariable`, `SHOW VARIABLES`; `SET VARIABLE` probe OK (doc mentions `$variable` shorthand; raw `SELECT $x` treated as parameter in probe) | missing | — | S/M |
| CALL | `CALL pragma_version()`, `CALL quack_serve(...)`, table functions/pragmas | missing | — | S/M |
| PRAGMA | 38 pragma functions (`PRAGMA version`, `table_info`, `enable_profiling`, `metadata_info`, `storage_info`, ...) | missing | — | S/M |
| EXPLAIN / EXPLAIN ANALYZE | `EXPLAIN`, `EXPLAIN (FORMAT JSON)`, `EXPLAIN ANALYZE`, `(ANALYZE, FORMAT JSON)` probed OK | no SQL statement; only `bux_backend.Session.explain` renders bound plan text | `bux_backend/backend.blood:567-640` | M (plan text) / L (analyze+json+profiling) |
| DESCRIBE | `DESCRIBE table` / `DESCRIBE SELECT ...` returns column_name, column_type, null, key, default, extra | missing | — | S/M |
| SHOW | `SHOW table/query`, `SHOW TABLES`, `SHOW ALL TABLES`, `SHOW DATABASES`, `SHOW SCHEMAS`, settings (`SHOW threads`) | missing | — | S/M |
| SUMMARIZE | `SUMMARIZE table` / query, returns column stats | missing | — | S/M |
| BEGIN / COMMIT / ROLLBACK / START TRANSACTION | supported; 2.0 has savepoints? probe `SAVEPOINT` parse error; transaction settings | missing entirely | no transaction layer | XL |
| PREPARE / EXECUTE / DEALLOCATE | `PREPARE p AS ...`, `EXECUTE p(args)`, positional `$1`/`?`; `duckdb_prepared_statements()` | missing; lexer has no `?`/`$` parameter tokens | `parse.blood:81-208` | L |
| CHECKPOINT / FORCE CHECKPOINT | supported; `checkpoint_threshold`, WAL settings | missing | — | L (with storage) |
| VACUUM / ANALYZE | both statements accepted; ANALYZE exists; VACUUM accepted in 2.0 | missing | — | L (stats/storage) |
| PIVOT / UNPIVOT | `PIVOT table ON col USING agg`, `UNPIVOT ... INTO NAME ... VALUE ...`, SQL-standard `FROM t PIVOT (...)` | missing | — | L |
| LOAD / INSTALL / FORCE INSTALL | `LOAD parquet`, `INSTALL httpfs`, `FORCE INSTALL httpfs`; autoinstall/autoload settings | missing | — | XL (with extension model) |
| ALTER DATABASE / ALTER VIEW | `ALTER VIEW v RENAME TO w` probed OK; `ALTER DATABASE` exists in docs (setting syntax) | missing | — | M |
| COMMENT ON | `COMMENT ON TABLE t IS '...'`, `COMMENT ON COLUMN t.a IS '...'`; metadata in `duckdb_tables`/`duckdb_columns` | missing | no AST | M |
| CREATE COLLATION | not a 2.0 statement (probe parse error); collations come from ICU/etc. and `COLLATE` expression | missing | — | see 6 |
| CREATE ROLE/USER/GRANT/REVOKE | **not in 2.0.1** (parse errors) | n/a | n/a | — |
| `CREATE OR REPLACE` table/view/type/trigger | table/view/trigger support it; type probe rejects OR REPLACE | table/view only | `parse.blood:501-506, 529-556` | S |

### 1.2 Query-clause and expression grammar gaps

All refs in `parser/parse.blood` unless noted.

| Grammar feature | DuckDB 2.0.1 | buckdb | Size |
|---|---|---|---|
| `WITH RECURSIVE` | supported (`WITH RECURSIVE c AS (SELECT ... UNION ALL ...)`) | parser accepts word `recursive` only as a CTE name and fails (`bind.blood:1412` explicitly `NotImplemented: recursive CTE`) | L |
| `WITH c AS MATERIALIZED / NOT MATERIALIZED` | supported | parser error (expects `(` after AS) | M (exec support) / S parser |
| Data-modifying CTEs (`WITH d AS (DELETE/INSERT/UPDATE ... RETURNING) SELECT`) and `COPY` inside CTE | probed OK | parser `parse_query` only parses queries; no DML CTE AST | L/XL |
| CTE materialization | optimizer chooses materialized CTE (46 passes include `materialized_cte`, `cte_inlining`, `cte_filter_pusher`) | CTE relations are bound once then inlined at every reference; no materialization option; `bind.blood:871-890` | M/L |
| `LATERAL` subquery in FROM | supported | parser has no LATERAL | L |
| `ASOF JOIN` | supported (probed valid syntax `ASOF JOIN ... ON a<=b`) | no AST/JOIN kind; `JoinKind` has Inner/Left/Right/Full/Cross only (`ast.blood:96-103`) | L |
| `POSITIONAL JOIN`, `SEMI JOIN`, `ANTI JOIN`, `NEAREST JOIN`, explicit `OUTER JOIN` | POSITIONAL/SEMI/ANTI/NEAREST parsed/planned in 2.0 (duplicate alias checks vary); `OUTER JOIN` alone is parse error | POSITIONAL/ASOF/NEAREST/SEMI/ANTI absent; plan `JoinKind` has Semi/Anti only for subquery lowering (`plan.blood:74-83`); parser only INNER/LEFT/RIGHT/FULL/CROSS (`parse.blood:1107-1138`) | NEAREST is DuckDB 2.0 new → L; POSITIONAL → M |
| Table sampling (`TABLESAMPLE n% / BERNOULLI / SYSTEM`, `USING SAMPLE reservoir(...) (seed)`) | supported | absent | M/L |
| Stars: `* EXCLUDE`, `* REPLACE (...)`, `* RENAME (a AS b)`, `COLUMNS(*)`, `COLUMNS('regex')` | supported | only bare `*` and `t.*`; `SelectItem` has Star/QualifiedStar only (`ast.blood:73-77`) | M |
| `GROUP BY ALL`, `ORDER BY ALL` | supported | absent | S/M |
| `GROUP BY GROUPING SETS/ROLLUP/CUBE`, `GROUPING(...)` | supported | implemented (parser `parse.blood:969-1050`; planner/exec grouping sets) | — |
| `QUALIFY` | supported | implemented (`bind.blood:2084-2536`, tests) | — |
| `WINDOW w AS (...)` named windows | supported | absent; `OVER` only inline (`parse.blood:1866-1937`) | M |
| `FETCH FIRST n ROWS ONLY`, `LIMIT n%`, `OFFSET` | supported | LIMIT/OFFSET expressions only; no FETCH/PERCENT | S/M |
| `FROM`-first syntax (`FROM tbl SELECT ...`) | supported | absent (probe `SELECT` requires select) | S |
| Replacement scans (`FROM 'file.parquet'`, `FROM 'x.csv'`) | supported (probe `SELECT * FROM '/path/v20.json'` auto-installed JSON reader) | absent; table functions require literal path (`bind.blood:1497-1565`) | M |
| `query('SQL')`, `query_table('t')` | supported table functions | absent | S/M |
| Table functions with options/named arguments (`read_csv(..., header=true, delim=',')`) | supported | `read_csv`/`read_parquet` only accept exactly one constant string path; no named args; generic named args rejected (`bind_expr.blood:1997`) | M |
| `UNION [ALL] BY NAME` | supported | absent (`SetExpr.SetOp` no BY NAME) | M |
| Named parameters `$1`, `?`, `$name` | prepared statements / `EXECUTE` / errors `Values were not provided for parameters` | lexer has no `?` or `$`; `$` is `unexpected character`; no `Expr.Param` | L |
| New lambda syntax `lambda x, i: expr`; old `x -> expr` disabled by default | supported (probe `list_transform([1,2], lambda x, i: x+1)` OK; `->` gives dedicated error) | `->` token not lexed as lambda; no lambda AST/plan; closures second-class in Blood (`docs/blood-references/language.md`) | L |
| List slices `[1,2,3][2:3]`, comprehensions | supported | `parse_postfix` index only parses a single expr and expects `]`; `:` fails | M |
| `EXTRACT(part FROM expr)` | supported | desugars to `date_part` (`parse.blood:1808-1823`) | — |
| Typed literals `DATE/TIME/TIMESTAMP/INTERVAL '...'` | supported | supported (`parse.blood:1585-1593`) | — |
| `INTERVAL` qualifiers: `INTERVAL '1' YEAR`, multi-unit strings, `INTERVAL (expr) DAY`, signs | supported (probe `INTERVAL '1' YEAR`, `INTERVAL (1+1) DAY` OK) | numeric form only single unit without qualifier (`parse.blood:1594-1609`); quoted form only `INTERVAL '...'` immediately followed by `Str`; `INTERVAL '1' YEAR` leaves `YEAR` unconsumed; no expression form; no `INTERVAL 1 DAY 2 HOUR` | S/M |
| Dollar-quoted strings `$$...$$`, `$tag$...$tag$` | supported | absent | S |
| Escape strings `E'...'`, bitstring `B'0101'`, blob hex `X'4142'` | supported (probed) | lexer treats `e`/`b`/`x` as identifiers; no forms | S/M |
| `U&'...'` Unicode escapes | accepted by 2.0 (probe gave binder error on `U`, meaning tokenized as word + string? uncertain) | absent | S (low priority) |
| Numeric literal forms: `1_000_000`, `.5`, `1.`, `0x10`, `0b101`, huge integers | supported (probe: `1_000_000`, `.5`, `1.`, `0x10` = 0, `0b101` = 0; BigInt parsed via HugeInt path) | lexer allows digits with optional `.` only when followed by digit; no underscores, no leading/trailing dot, no `0x/0b`; huge integers → `Literal.BigInt` (with HugeInt) but hex/octal absent | S/M |
| `IS DISTINCT FROM` / `IS NOT DISTINCT FROM` | supported | absent | S |
| `ISNULL` / `NOTNULL` postfix | supported | absent | S |
| `IS [NOT] TRUE/FALSE/UNKNOWN` | DuckDB supports (standard) | parser only `IS [NOT] NULL` (`parse.blood:1322-1332`) | S |
| `SIMILAR TO`, `GLOB`, regex ops `~`, `~*`, `!~`, `!~*` | supported (probed) | absent lexer/parser | M (functions too) |
| `ANY`/`ALL` quantified comparisons (`= ANY (subquery)`) | supported | absent | M |
| `COLLATE` expression | supported (`'a' COLLATE NOCASE`; ICU collations) | absent | M (with ICU) |
| `AT TIME ZONE` | supported (`timestamp AT TIME ZONE 'America/New_York'` returns TIMESTAMPTZ) | absent | M (with TZ types) |
| Row/tuple expressions `(1,2)`, `ROW(1,2)`, tuple comparison/IN | supported | parser builds `Expr.Tuple` for parenthesized comma list, but planner rejects: `NotImplemented: tuple expressions are not implemented` (`bind_expr.blood:1965`) and row-valued IN subquery rejected (`:1936`); `ROW(...)` function absent | M |
| Bitwise operators `& | ^ << >> ~` | supported for integer types | lexer only handles comparison/arithmetic/punctuation; not parsed | S/M |
| Named function arguments `func(name := val)` | supported broadly | parsed into `Expr.NamedArg` (`parse.blood:1839-1845`); planner expands only for `struct_pack`/`union_value` (`bind_expr.blood:1609-1621`), generic fallback raises `NotImplemented: named arguments are not implemented yet` (`:1997`) | M |
| `FILTER (WHERE ...)` and `DISTINCT` on aggregates | supported | implemented (parser names only inline after call) | — |
| Ordered aggregates `agg(x ORDER BY y)` | supported | parser does not parse `ORDER BY` inside call args | M |
| `DISTINCT ON` | not standard in DuckDB? (not documented/probed) | n/a | — |
| `SELECT` without `FROM`, `VALUES` without table | supported | supported | — |
| Subqueries: scalar, IN, EXISTS, correlated | supported, general decorrelation; correlated subqueries inside aggregate context supported | scalar/IN/EXISTS implemented; correlated depth 1; correlated in aggregate context `NotImplemented` (`bind_expr.blood:1448,1470`); no row-valued IN | L |
| Recursive view / view dependencies | dependency graph (`Dependency Error` on drop/alter) | views re-parsed against current catalog; no dependency tracking; drop table leaves broken view until use | M/L |
| `TABLESAMPLE` on CTE/table function | supported | absent | L (with sampling) |

Sizes for 1.2: statement/lexer additions S–M each; combined grammar breadth **L**;
planner/exec support for star expansion, lateral, sampling, recursive CTE, lambdas and
tuple rows pushes part of it to **XL** overall (roughly L for grammar alone, XL including
plan/exec semantics).

### 1.3 AST/plan contract observations

- `parser/ast.blood` is frozen for the planner; all new statements require AST variants
  and matching `planner/plan.blood::Statement` variants, binding in `bind.blood`, and
  execution in `exec.blood`.
- `parser/parse.blood:581-591` silently drops all column constraints and defaults in
  `CREATE TABLE` (PRIMARY KEY, NOT NULL, DEFAULT, CHECK, UNIQUE, REFERENCES, GENERATED).
  That is a correctness trap: `CREATE TABLE t(a INT DEFAULT 5)` succeeds in buckdb but the
  default is ignored; `CREATE TABLE t(a INT PRIMARY KEY)` succeeds with no uniqueness.
- Type names are flattened strings (`parse_type_name`, `parse.blood:2013-2097`), so
  multiword SQL types (`TIMESTAMP WITH TIME ZONE`, `TIME WITH TIME ZONE`) and qualified
  type names (`s.mood`) cannot be represented; schema-qualified user types fail.
- No parser/AST support for statement-level `DETACH`/`USE`/`ATTACH`, no transaction state.
- Expression AST lacks `Param`, `Lambda`, `StarExpr` expansion, `IsDistinct`, `AnyAll`,
  `Collate`, `AtTimeZone`, tuple fields/positions, `Slice`, `NamedArg` is generic but
  planner-limited.
- `parse_query` has no `recursive` flag, no CTE `materialized` flag, no `FETCH`/`PERCENT`
  limit representation (`Query.limit: Option<Expr>` only); `Select` has `grouping_sets`,
  `qualify`, `distinct` flags.

---

## 2. Types

### 2.1 Current type model

`types/types.blood:5-32` (`LogicalType`, 25 variants): `Boolean`, `TinyInt`, `SmallInt`,
`Integer`, `BigInt`, `HugeInt`, `UTinyInt`, `USmallInt`, `UInteger`, `UBigInt`, `Float`,
`Double`, `Decimal { width: u8, scale: u8 }`, `Varchar`, `Date`, `Time`, `Timestamp`,
`Interval`, `Uuid`, `Blob`, `Null`, `List(Box<LogicalType>)`,
`Map(Box<LogicalType>, Box<LogicalType>)`, `Struct(Vec<Field>)`,
`Enum { name, labels }`, `Union(Vec<Field>)`.

`Value` (`types/types.blood:280-296`): `Null`, `Bool`, `Int(i64)`, `UInt(u64)`,
`Double(f64)`, `Decimal { value: i64, scale: u8 }`, `Text(str)`, `Blob(Vec<u8>)`,
`HugeInt { hi: i64, lo: u64 }`, `Interval { months: i32, days: i32, micros: i64 }`,
`List(Vec<Value>)`, `Struct(Vec<Value>)`, `Map(Vec<(Value, Value)>)`,
`Union { tag: u32, value: Box<Value> }`.

Column storage is flat vectors (`types/types.blood:1902-1913`: validity bitset, bools,
ints, uints, doubles, texts, blobs, plus `vals: Vec<Value>` for nested). Temporal values
are i64 micros/days in `ints`; `Interval` and `HugeInt` use `vals`; `Enum` index in
`ints` (`types.blood:152-158`). Decimal is **i64-backed** (unscaled integer); `Value.format`
and arithmetic call `pow10_i64` which saturates at 10^18 (`types.blood:334-336`), and
conversion rejects scale > 18 (`types.blood:2617`). Parser/planner accept decimal width
up to 38, but values beyond ~9.22e18 unscaled fail conversion; arithmetic caps result
width to 18 when operands are ≤18 (`planner/bind_expr.blood:1046,1059`).
`HugeInt` has manual signed-128 helpers (`types.blood:513-799`: parse/format/add/sub/mul/
div/mod/cmp), no `UHUGEINT`.

### 2.2 DuckDB 2.0.1 logical types (41) vs buckdb (25)

85 distinct `type_name`s; 41 distinct `logical_type`s (probed). Aliases include many
legacy names (`int1..int128`, `uint8..uint128`, `float4/8`, `real`, `dec`, `numeric`,
`char/bpchar/nvarchar`, `binary/bytea/varbinary`, `oid`, `long`, `short`, `signed`,
`logical`, `string`, `text`, `timestamp_us`, `datetime`, `guid`, `bitstring`, `varint`).
Note `JSON` is extension-provided: `typeof('{}'::JSON)` = `JSON` even though `json` is not
among the 85 `duckdb_types()` names in 2.0.1.

| DuckDB logical type | buckdb | Gap detail / syntax & ops needed | Size |
|---|---|---|---|
| BOOLEAN, TINYINT, SMALLINT, INTEGER, BIGINT, UTINYINT, USMALLINT, UINTEGER, UBIGINT | yes | alias coverage incomplete: `int128`, `uint8/16/32/64`, `oid`, `long`, `short`, `signed`, `integral`, `logical`, `bpchar/char/nvarchar`, `binary/varbinary` missing from `resolve_type_go` (`bind_expr.blood:739-789`) | S |
| HUGEINT | yes (signed 128) | verify casts/ops coverage; mixed casts DECIMAL↔HUGEINT, bit ops; literal path works (`BigInt` → `HugeInt`) | S (audit) |
| UHUGEINT | missing | unsigned 128-bit: `uint128` alias, literal/cast range (0..2^128−1), arithmetic/compare/format; parser BigInt only signed; `hugeint_*` helpers signed only | M |
| FLOAT, DOUBLE | yes | f32 rounding/format handled per PLAN; verify arithmetic/rounding vs 2.0 | — |
| DECIMAL | partial (i64 storage, width≤18 exact) | real width 1..38 with 128-bit unscaled storage; scale up to 38; width/scale rules; multiplication/division/modulo exact; parquet FLBA/fixed/int32/int64 encode/decode >18 digits; Arrow decimal128/256; buckdb rejects values > i64, caps arithmetic widths at 18, writer rejects width>18, decoder rejects >64-bit decimal (`parquet_writer.blood:82-86`, `parquet_page.blood:1197`, `parquet_reader.blood:458`) | L |
| VARCHAR | yes | aliases; UTF-8 validation exists | S |
| BLOB | yes | encoding/decoding fine; `VARBINARY/BINARY` alias missing | S |
| BIT | missing | bitstring type: `'0101'::BIT`/`B'0101'`, cast/display, bitwise ops, `bit_length`, bit slicing, Arrow bit, storage | M |
| BIGNUM (`VARINT` alias) | missing | arbitrary-precision variable-length integer (new 2.0 type): literal/cast/arithmetic/compare/format, storage, parquet? (`BIGNUM`/`VARINT` parse to BIGNUM) | L |
| DATE, TIME, TIMESTAMP | yes (micros/days i64) | ranges validated; no sub-unit / TZ variants; parquet logicalType coverage mostly flat | — |
| TIME WITH TIME ZONE (`TIMETZ`) | missing | micros + offset i32; type name multiword + `timetz`; casts/display (`12:00:00+02`), parquet, Arrow time64 tz | M/L |
| TIMESTAMP WITH TIME ZONE (`TIMESTAMPTZ`) | missing | micros UTC; type name multiword + `timestamptz`; display in session TimeZone, casts, `AT TIME ZONE`, comparison rules, parquet `isAdjustedToUTC`, Arrow timestamp tz, ICU/tz data | L |
| TIME_NS | missing | i64 nanos since midnight; `time_ns`; casts/display; parquet TIME(NANOS) (currently `NotImplemented`, `parquet_reader.blood:167,179`); Arrow time64(ns) | S/M |
| TIMESTAMP_NS / TIMESTAMP_MS / TIMESTAMP_S | missing | separate logical types with unit-specific ranges/display/casts; parquet TIMESTAMP unit NANOS/MILLIS/seconds; buckdb only supports micros and `TIMESTAMP_S/MS` names absent | S/M |
| TIMESTAMPTZ_NS | missing | nanosecond UTC with TZ; 2.0-specific type; storage/casts/TZ; parquet? | M/L (with TZ infra) |
| INTERVAL | yes (months/days/micros) | SQL-standard qualifiers (`INTERVAL '1' YEAR`, `INTERVAL (expr) DAY`), multiple units; numeric-literal form only one unit; interval arithmetic present | S/M |
| UUID | yes | alias `guid`; cast/format/parquet UUID fixed-16; verify Arrow | S |
| NULL | yes | — | — |
| LIST | yes | value/plan/functions exist; nested parquet/.duckdb unsupported; list slices/lambdas missing | M (storage/ops) |
| STRUCT | yes | inline cast/literal; `CREATE TYPE ... AS STRUCT`/named struct types and schema-qualified types missing; nested parquet unsupported | M |
| MAP | yes | map values/ops basic; nested parquet unsupported | M |
| UNION | yes | inline `UNION(...)`; `CREATE TYPE ... AS UNION` missing; nested parquet | M |
| ENUM | yes (global, name+labels) | schema-qualified `s.mood`, `DROP TYPE`, enum storage width (DuckDB 1/2/4 bytes by label count), `CREATE TYPE ... AS ENUM` aliases, nested/parquet encoded enum?; current global catalog (`Catalog.enums`) | M |
| ARRAY (fixed-size) | missing | `INT[N]` syntax parsed as text but `resolve_type_go` treats any trailing `[]` as `List` and ignores the length (`bind_expr.blood:733-747`); need distinct `Array(elem, len)`, fixed-length cast validation, empty/display, parquet fixed-size list, Arrow fixed-size list | M type / L nested IO |
| TUPLE | missing | positional tuple type (`TUPLE(INTEGER, VARCHAR)`), tuple literals `(1,'a')`, `ROW(...)`, tuple comparison/IN, display `(1, a)`, parquet/Arrow struct mapping; currently `Expr.Tuple` rejected in planner | M |
| TYPE | missing | `typeof(1::TYPE)` returns `TYPE`; represents a type value; catalog type descriptor + casts; low priority | S |
| VARIANT | missing | first-class 2.0 type: self-describing values (NULL/BOOL/int variants/bignum/decimal/double/date/time/timestamp/blob/text/ARRAY/OBJECT), casts JSON→VARIANT, `variant_type/keys/extract/...`, parquet VARIANT + shredding, storage/execution; needs BIGNUM/DECIMAL38/JSON/composite foundation | XL |
| GEOMETRY | missing | extension type (spatial extension); base type name exists in 2.0 core catalog (`1::GEOMETRY` cast unimplemented without spatial); needs WKB/GeoJSON + spatial extension scope | S type shell / XL spatial |
| JSON | missing | extension logical type (`json` ext loaded by default in 2.0): `JSON '...'`, validate/cast/display, JSON functions, read_json; values stored as text; needs json extension implementation (another lane likely covers json_* names, engine needs type/cast/storage) | M |
| (aliases) | partial | missing aliases above + `timestamp_us`, `timestamptz`, `timetz`, `time_ns`, `timestamp_s/ms/ns`, `bignum`, `varint`, `bit`, `bitstring`, `varbinary`, `binary`, `array`, `tuple`, `type`, `variant`, `geometry`, `decimal` alias present (`decimal`/`numeric`), `dec` missing | S |

### 2.3 Type-system mechanics gaps

- `LogicalType.unify`/`unify_types`/`decimal_arith_type` (`types.blood:183`, `bind_expr.
  blood:1067+`) need rules for new types (TZ vs naive TIMESTAMP, NS/units, DECIMAL widths
  to 38, VARIANT supertype, BIGNUM, ARRAY vs LIST).
- `Value.compare`/`nested_eq`/`sql_eq`/`format` cover 25 types; each new type adds value
  formatting/comparison/null-safe equality/hashing/grouping-key serialization (exec uses
  `append_key` string keys and Map<str>; VARIANT/BIGNUM/TZ encodings must be canonical).
- Parquet/Arrow/DuckDB type mapping is scattered in `storage/parquet_reader.blood:119-206`,
  `parquet_writer.blood:55-97`, `duckdb_format.blood`, `duckdb_reader.blood`; every new type
  must be added in all three formats.
- `Column` design stores one vector per physical class; nested types use boxed `Value` per
  cell in `vals`, so VARIANT/large nested values will be memory-heavy until a real nested
  column layout (child vectors + offsets + nulls) is introduced.
- `LogicalType` no longer `Copy`; new variants containing `Vec`/strings force `.clone()` at
  call sites (already done for List/Struct etc.), acceptable.

---

## 3. Catalog & DDL

### 3.1 Current catalog

- `Catalog { tables: Vec<Table>, views: Vec<View>, enums: Vec<EnumType> }`
  (`types/types.blood:2841-2845`). Flat single namespace; table names stored as strings
  (including dotted names); lookup is byte-ASCII case-insensitive linear scan
  (`types/types.blood:2879-2954`; planner `catalog_lookup` `bind.blood:413-426`).
- `Table` is name + schema + fully materialized `Batch` (`types.blood:2799-2803`); no row
  group metadata, stats, defaults, constraints, comments, indexes, sequence state, owner.
- `View` is name + raw SQL text (`types.blood:2832-2835`); binding reparses SQL every use
  (`bind.blood:1431-1481`), detects direct self-reference via `active` list; no column
  list, schema cache, or dependency edges.
- `EnumType` is name + labels; global only (`Catalog.add_enum/resolve_enum`).
- DDL execution mutates this catalog in memory (`exec/exec.blood:3283+`, DDL/DML arms).
  No persistence, no catalog OIDs, no transaction log, no rollback.
- Views are dropped/created by name; no `CASCADE/RESTRICT`, no dependency errors.
- `CREATE TABLE` stores only column names/types; parser skips constraints/defaults
  (`parse.blood:581-591`). `ALTER TABLE ADD COLUMN` supports a default constant
  (`plan.blood:185-196`), backfilled by exec; `CREATE TABLE` defaults are not stored.

### 3.2 Missing catalog objects

| Object / feature | DuckDB 2.0.1 | buckdb | Notes / dependency | Size |
|---|---|---|---|---|
| Databases / attached catalogs | `memory`, `system`, `temp`; `ATTACH` databases with aliases, options, types; search path; `duckdb_databases()` | one implicit flat catalog; no attach | Requires database+`Schema` name resolution, multi-catalog transaction rule (one writable DB per tx) | L |
| Schemas | `main`, `information_schema`, `pg_catalog`, user schemas, nested `CREATE SCHEMA s.t`; `SHOW SCHEMAS`; `USE`; `search_path` | none | Resolver must resolve `db.schema.table`; parser currently dot-joins table names as one string (`parse.blood:1246-1253`) | M/L |
| Sequences | `CREATE/ALTER/DROP SEQUENCE`, options, `nextval/currval/setval`, catalog listing, `DEFAULT nextval(...)` | none | Needs catalog sequence state + expression function binding | M |
| Indexes | `CREATE [UNIQUE] INDEX`, ART indexes, PK/UNIQUE backing indexes, `duckdb_indexes()`, dependency tracking | none | Metadata + enforcement is M; real ART index L/XL | M / L |
| Constraints | PK, UNIQUE, NOT NULL, CHECK, FOREIGN KEY; `duckdb_constraints()`; ALTER ADD PK supported (probe), ALTER ADD CHECK not implemented in 2.0 | none; CREATE TABLE constraints silently dropped | Enforcement + metadata; FK checks need index or scan | L |
| Column defaults | stored in catalog; `duckdb_columns.column_default`; ALTER COLUMN SET/DROP DEFAULT | only ALTER ADD COLUMN default at bind/backfill; CREATE defaults ignored | Need defaults in column metadata and INSERT DEFAULT handling (`DEFAULT` keyword not parsed) | M |
| Generated columns | `GENERATED ALWAYS AS (expr) VIRTUAL` supported (probe); STORED rejected in 2.0 | none | Needs expression storage + evaluation on read/insert | M |
| Comments / tags | `COMMENT ON TABLE/COLUMN`; `duckdb_tables.comment/tags`, `duckdb_columns.comment/tags`; schema comments | none | Catalog metadata + COMMENT statement + system views | M |
| Macros / table macros | scalar `CREATE MACRO` (121 names / 140 entries in `duckdb_functions`), table macros (`4`), OR REPLACE, function catalog | none | Needs catalog macro storage, macro expansion or plan AST inlining, function lookup integration | M/L |
| User types | ENUM/UNION/STRUCT named types, schema-qualified, `DROP TYPE` | global ENUM inline only | With types/schemas | M |
| Triggers | `CREATE/DROP TRIGGER`, `duckdb_triggers()`, dependency tracking | none | Needs DML execution hooks and trigger statement execution | L/XL |
| Temp tables / temp schema | `CREATE TEMP[ORARY] TABLE`, temp schema, per-connection temp catalog | none | Needs connection/session object + temp catalog lifecycle | M |
| Persistent catalog | native `.duckdb` catalog, WAL/checkpoint | none (all in memory; files only read) | Needs storage engine | XL |
| Roles/users/privileges | **not in 2.0.1** | n/a | Exclude | — |
| Secrets | `CREATE SECRET`/`DROP SECRET`, secret storage (`local_file` default dir), typed secret parameters, `duckdb_secrets()`, redaction | none | Needed for cloud/httpfs/extensions (S3/GCS/Azure/HTTP/etc.) | L |
| Extensions | 32 entries: core_functions, icu, json, parquet loaded; rest installed on demand (autocomplete, avro, aws, azure, delta, ducklake, encodings, excel, fts, glue, httpfs, iceberg, inet, lance, legacy_parser, motherduck, mysql_scanner, odbc_scanner, postgres_scanner, quack, spatial, sqlite_scanner, tpcds, tpch, ui, unity_catalog, vortex, vss); installed/loaded states, repositories, version/update, unsigned/community flags | none; fixed built-ins | Architecture decision (Blood has no runtime plugin loading in std) — see §7 | XL |
| Settings / session variables | 167 settings + `SET VARIABLE` + `SHOW VARIABLES` | none; behavior hard-coded | Settings subsystem with scopes (LOCAL/SESSION/GLOBAL) and validation | M/L |
| Prepared statements | `PREPARE/EXECUTE/DEALLOCATE`, parameter binding, `duckdb_prepared_statements()` | none | Plan cache + parameter placeholder AST + values at execute | L |
| Dependency tracking | catalog dependency graph; `Dependency Error: Cannot alter entry ...` (probed on indexed table rename), `duckdb_dependencies()` | none | Needed for views/indexes/constraints/macros/types/triggers; implement once name resolution is schema-aware | M/L |
| System catalogs/views | `duckdb_*` table functions (probed: approx 50+ names incl. `duckdb_tables`, `duckdb_columns`, `duckdb_constraints`, `duckdb_indexes`, `duckdb_views`, `duckdb_sequences`, `duckdb_types`, `duckdb_functions`, `duckdb_settings`, `duckdb_keywords`, `duckdb_optimizers`, `duckdb_memory`, `duckdb_temporary_files`, `duckdb_secrets`, `duckdb_extensions`, `duckdb_databases`, `duckdb_schemas`, `duckdb_triggers`, `duckdb_variables`, `duckdb_prepared_statements`, `duckdb_dependencies`, `duckdb_columns`, ...); 11 information_schema + 22 pg_catalog views | none | Needs catalog metadata exposure + table functions; M–L depending on how many objects exist | M/L |
| External resources / external resource types | `CREATE/REGISTER/DESTROY EXTERNAL RESOURCE`, `SHOW EXTERNAL RESOURCES [WITH TYPE]`, `duckdb_external_resources`, `duckdb_external_resource_types`; introduced 2.0 for extensions | none | Niche; defer until extension/IO layer | M/L (low priority) |
| Collations | `duckdb_collations`? / `pragma_collations()`, `COLLATE`, `default_collation`, ICU collations | none (ASCII lower only) | Needs ICU/collation implementation | L |
| Variables / namespaces (`CATCatalog` scopes) | temp/main/system databases; connection-specific state | single global `Catalog` shared by UI session; no per-connection state | Session abstraction needed | M |

### 3.3 DDL semantics gaps

- Schema-qualified and catalog-qualified names in CREATE/INSERT/UPDATE/DELETE/COPY/table
  refs; parser currently folds them into a single string with dots; `resolve_type_catalog`
  only checks enum names.
- `DROP ... CASCADE/RESTRICT`, `DROP TYPE`, `DROP SEQUENCE`, `DROP INDEX`, `DROP SCHEMA`,
  `DROP TRIGGER`, `ALTER VIEW`, `ALTER DATABASE` absent.
- `IF EXISTS/IF NOT EXISTS/OR REPLACE` coverage is partial (table/view only; no `CREATE OR
  REPLACE` for triggers/macros; `CREATE TYPE` rejects OR REPLACE).
- `ALTER TABLE`: add/drop/rename column and rename table only. Missing `ALTER COLUMN TYPE`,
  SET/DROP DEFAULT, SET/DROP NOT NULL, ADD/DROP CONSTRAINT, ADD PRIMARY KEY, validation
  of existing rows.
- No names acceptance of quoted identifiers with mixed case beyond lexer preserving case
  (case-folding is ASCII-only anyway).
- No temporary table lifetime or rollback semantics for DDL.

---

## 4. Storage & formats

### 4.1 Current implementation

**CSV** (`storage/csv_reader.blood`, `storage/csv_writer.blood`, `storage/storage.blood:4-29`)

- Reader: `csv.Options.rfc4180()` only (`csv_reader.blood:69`); header row required and
  assumed; comma delimiter, `"` quoting, BOM/CRLF/blank-line handling; UTF-8 validated
  (`field_text`); whitespace-trimmed header names; per-column inference only checks
  `parse_i64_text` → BIGINT, `parse_f64_text` → DOUBLE, trimmed `true/false` → BOOLEAN,
  else VARCHAR (`infer_col`, `csv_reader.blood:26-47`); no DATE/TIMESTAMP/DECIMAL/UUID
  inference; quoted empty `""` is empty text, bare empty is NULL.
- Reads whole file into `Vec<u8>` and materializes all rows as `Vec<Vec<str>>` before
  converting to a `Table` (`csv_reader.blood:57-140`): high peak memory, no streaming.
- Writer: RFC4180 fixed comma text, `Value.format` cells, header toggle; writes via
  `std.sys.write_text`; no delimiter/quote/null/escape options; no compression.
- Table function `read_csv('literal path')` only; no glob, no options, no headerless
  auto-detect; `read_csv` is treated as a file scan in planner (`bind.blood:1497-1565`).

**Parquet** (`storage/parquet_reader.blood`, `parquet_page.blood`, `parquet_writer.blood`)

- Reader: footer-only metadata read (`parquet_metadata` via `read_exact_at`), flat leaf
  columns only (`leaves`; nested/repeated rejected by `parquet.read_metadata_slice` with
  `UnsupportedSchema { nested schemas are not supported }`, observed against DuckDB 2.0
  nested/LIST/VARIANT files). Types: Boolean, Int32 (INT_8/16/32, UInt8/16/32, DATE,
  TIME_MILLIS/MICROS via converted type or logicalType TIME), Int64 (INT_64, UINT_64,
  TIME_MICROS/MILLIS, TIMESTAMP_MILLIS/MICROS, INT96 → TIMESTAMP), Float, Double,
  ByteArray (VARCHAR), FixedLenByteArray (non-decimal) only length 16 → UUID; DECIMAL type accepted but
  values wider than 64 bits unsupported (`parquet_page.blood:1197`, `parquet_reader.blood:
  458`); `TIME(NANOS)` explicitly `NotImplemented` (`parquet_reader.blood:167,179`);
  other logical types fall back/fail.
- Codecs (`parquet_page.blood:207-255`): Uncompressed, Snappy, Zstd (std.compress.zstd),
  Gzip (std.compress.gzip), Lz4Raw (hand-rolled block decoder); **Brotli unsupported**
  (probe: `parquet: compression codec CompressionCodec.Brotli not supported`), legacy
  `LZ4` handled by DuckDB writing as LZ4_RAW? (DuckDB `c_lz4.parquet` read OK).
- Encodings (`parquet_page.blood`): PLAIN, dictionary (plain/RLE), RLE/bit-packed hybrid,
  DELTA_BINARY_PACKED (INT32/64), DELTA_LENGTH_BYTE_ARRAY, DELTA_BYTE_ARRAY,
  BYTE_STREAM_SPLIT (FLOAT/DOUBLE/FLBA); no nested def/rep level >1; no encrypted parquet;
  no page index/bloom filters; no row-group stats pruning (footer row counts checked only,
  `parquet_reader.blood:240-280`); column projection pushdown exists (`ScanFile.cols`,
  planner `prune_stmt`; reader `read_parquet_columns`).
- Streaming: `ParquetSource` (`parquet_reader.blood:517-545`) reads one row group at a time;
  exec streams only `ScanFile -> Filter/Project -> Aggregate` (`exec/exec.blood:1661-1735`).
  Other plans read whole files column-wise into memory.
- Writer: flat Parquet v1, UNCOMPRESSED, PLAIN, one row group (`parquet_writer.blood:1`);
  types Boolean/int widths/unsigned/float/double/date/time/timestamp/varchar/UUID/blob/
  decimal width ≤18; rejects decimal width >18 (`:82-86`) and other types (`:89`); no
  options (compression, row group size, dictionary, statistics, nested, field ids, KV
  metadata, partitioning, schema).

**.duckdb native format** (`storage/duckdb_format.blood`, `storage/duckdb_reader.blood`)

- Read-only; whole file read (`dck_read_file`) then metadata/list/table decode into an
  in-memory `Table`. Supports file versions/layout of DuckDB 1.4/1.5 fixtures (header
  version 64..68); `dck_open` (`duckdb_format.blood:243-281`) checks magic `DUCK`, encryption
  flag, and reads two DatabaseHeader copies/block size/vector size, but **does not validate
  the version number** (a 2.0.1 file with version 999 would be parsed as the old layout and
  fail later).
- Segments: `Uncompressed` and `Constant` only (`duckdb_reader.blood:1-3, 572+`); any other
  compression (`RLE 3`, `FSST 7`, `DICT_FSST 15`, `ALP 10`, `ALPRD 11`, etc. named in error
  helper lines 92-104) → `NotImplemented`. Types limited by `dck_map_type` / `dck_phys_of`
  (`duckdb_reader.blood:40-80`, `duckdb_format.blood:350-450`): flat BOOLEAN/I8..I64/U8..
  U64/F32/F64/HUGEINT/text/date/time/timestamp/decimal widths ≤18 (Physical I128 branch
  exists but decode rejects wider); no nested LIST/ARRAY/STRUCT; no deletes/MVCC
  (`duckdb_reader.blood:556`), no generated/comment/tags/constraints/CTAS metadata
  (`duckdb_format.blood:402-503`), no indexes (`:582`), no catalog entries, views, sequences,
  macros, secrets, etc. No writer, no `CHECKPOINT`, no WAL, no encryption.
- No SQL-level access: `duckdb_list_tables/duckdb_table_schema/read_duckdb` are APIs only
  used by `bux_backend.open_duckdb_file` (`bux_backend/backend.blood:293-330`); DuckDB 2.0
  has `read_duckdb()` table function (and `ATTACH`).
- 2.0.1 default `.duckdb` files use new **v2.0.0 storage format** (`storage_compatibility_version
  = 'latest'`, header version 999 observed); docs: pre-2.0 cannot read these. No 2.0
  fixtures or v2 reader in repo.

**SQL-visible file I/O**
- Only `read_csv('literal')`, `read_parquet('literal')`, `generate_series(...)`, `range(...)`
  table functions (`bind.blood:1497-1565`); no JSON/Arrow/Excel/SQLite/scanners; no file
  glob expansion; local paths only (`std.sys.Fs` only, no HTTP/S3); no writer DDL beyond
  `COPY ... TO` flat CSV/Parquet; `COPY ... FROM` parser `NotImplemented`.
- `bux_backend.Session.open_path` (`bux_backend/backend.blood:250-283`) only recognizes
  `.csv/.tsv/.txt` (all via CSV RFC4180 reader — no tab delimiter for TSV), `.parquet`,
  `.duckdb/.db`; explicitly rejects JSON (`"JSON files are not supported yet"`) and unknown
  extensions (`"Unsupported file type: .ext"`). Opening a `.duckdb` file tries every table,
  silently skips unreadable ones, and mislabels skips as unsupported compression
  (`:321-327`). No writing to user files anywhere in bux.

### 4.2 Format parity matrix (DuckDB 2.0.1 → buckdb)

| Format / capability | DuckDB 2.0.1 | buckdb | Size |
|---|---|---|---|
| CSV read | `read_csv`, `read_csv_auto`, `sniff_csv`, auto-detect dialect/header/delimiter/quote/escape/columns/types, compressed files, globs, hive partitioning, `union_by_name`, `filename`, `file_row_number`, sample/size limits, `read_single_csv_file`, options (`delim`, `quote`, `escape`, `header`, `names`, `columns`, `nullstr`, `dateformat`, `timestampformat`, `decimal_separator`, `encoding`, `ignore_errors`, ...) | fixed RFC4180 comma/quote, header required, no auto-detect or options, no compression/globs, type inference only int/double/bool/string, whole-file materialization | L |
| CSV write | `COPY ... TO ... (FORMAT csv, ...)` options: delimiter/quote/escape/null/header/dateformat/timestampformat/force_quote, compression, partitioned writes, `ORDER_BY`, `FILE_SIZE_BYTES`, etc. | `COPY ... TO` csv with optional HEADER only; fixed comma/RFC4180 | M |
| Parquet read | full flat+nested types (LIST/STRUCT/MAP/ARRAY/TUPLE/VARIANT), DECIMAL up to 38, TIME(NANOS), fixed-len arrays, all codecs incl. brotli, bloom filter/page index pruning, row-group stats pruning, hive/partitioned datasets, schema evolution/union_by_name, `schema` parameter, `parquet_metadata/full_metadata/kv_metadata/page_index/bloom_probe/schema`, `hive_partitioning`, encrypted files key (PRAGMA add_parquet_key) | flat subset; codecs Uncompressed/Snappy/Zstd/Gzip/Lz4Raw (no Brotli); no nested, no DECIMAL>64-bit, no TIME(NANOS), FLBA only UUID; no stats/page-index/bloom pruning; no dataset/hive/glob; metadata functions only public `parquet_schema` (and internal Plan) | L |
| Parquet write | flat+nested, all codecs incl. zstd/gzip/lz4/lz4_raw/brotli, row group sizes, compression level, field IDs, KV metadata, dictionary/statistics/bloom filter options, partitioning (`PARTITION_BY`, `OVERWRITE_OR_IGNORE`, `WRITE_PARTITION_COLUMNS`, `PARTITION_PATH`), `ORDER_BY`, `FILE_SIZE_BYTES`, VARIANT shredding; `COPY` options documented | flat V1, UNCOMPRESSED PLAIN, one row group, limited types, decimal ≤18, no options | L/XL |
| JSON/NDJSON | JSON extension: `read_json`/`read_json_auto`/`read_ndjson(_auto)`, `read_json_objects`, `json_each/json_tree`, `COPY ... TO (FORMAT json, ARRAY ...)`, JSON type, `json_*` functions, GeoJSON; `sniff_json`? | none (no reader/writer/type; bux rejects .json) | L (JSON engine + functions lane) |
| Native `.duckdb` read | 2.0 default v2 format + older v1, MVCC/deletes, compression FSST/DICT/ALP/ALPRD/RLE, nested types, full catalog (views/sequences/indexes/triggers/macros/secrets/settings), encrypted DB, attached multi-DB | read-only subset (uncompressed/constant, flat types, limited catalog, no deletes, old v1 layout only; no version gate; no 2.0 format) | XL |
| Native `.duckdb` write | full persistence/checkpoint/WAL, v2 default or explicit storage version (`ATTACH ... (STORAGE_VERSION 'v1.5.0')`), encryption, temp files | none | XL |
| Arrow / DuckDB Arrow API | `arrow_scan`, `python_arrow_scan`, Arrow export (`arrow()` replacement scan), Arrow IPC; Python/R/etc. | none; Blood `pkg/arrow` exists but not wired | L |
| Delta / Iceberg / Avro / Vortex / Lance / DuckLake | extensions (`delta` incl. table creation/time travel/VARIANT columns, `iceberg`, `avro`, `vortex`, `lance`, `ducklake`, `unity_catalog`, `glue`) | none | XL |
| SQLite / Postgres / MySQL / ODBC | `sqlite_scanner`, `postgres_scanner`, `mysql_scanner`, `odbc_scanner`; `ATTACH` types + `CONNECT` pushdown | none (`pkg/bsqlite`/`pkg/sql` exist in Blood ecosystem) | XL |
| Excel / FTS / VSS / inet / spatial | extensions `excel`, `fts`, `vss`, `inet`, `spatial` (GEOMETRY + `ST_*`), `encodings` (Unicode encodings) | none | XL (each a plugin lane) |
| Remote files / HTTP / S3 / Azure / GCS | `httpfs`, `aws`, `azure`, async I/O (background reads, read-ahead depth, thread pools), secrets for credentials, encryption via OpenSSL/mbedtls | local `std.sys.Fs` only; no HTTP/S3/async; no secrets | XL |
| Compression/encodings | Snappy/LZ4/Zstd/Gzip/Brotli in Parquet; CSV/JSON compression; database encryption AES-GCM/CBC/CTR; `encodings` extension all Unicode encodings to UTF-8 | std.compress zstd/gzip; CSV/Parquet only; UTF-8 only; no encryption | L |
| `COPY` source/target | table, query, file; FROM/TO; JSON/CSV/Parquet + extension formats; partitioned writes | COPY (query/table) TO flat csv/parquet only; no FROM | L/XL |
| `EXPORT/IMPORT DATABASE` | supported (`FORMAT parquet` probed); writes schema/data + import | none | M/L |
| Parquet metadata/stats functions | `parquet_schema`, `parquet_metadata`, `parquet_full_metadata`, `parquet_kv_metadata`, `parquet_page_index`, `parquet_bloom_probe` | only `parquet_schema(path)` (`storage/storage.blood:16`) | S/M |
| File search/glob/Hive | `glob()`, `read_*` multi-file patterns, `filename`, `hive_partitioning`, partitioning options, `.cd` search path in CLI | single explicit literal path only | M/L |

### 4.3 Observed 2.0.1 file interactions (scratch probes)

- `v20.duckdb` created by 2.0.1: header version 999 at offset 12; library `v2.0.1`;
  source `8d78114e90`. buckdb's `duckdb_reader` has no version check and expects old
  layout → 2.0 native files are out of scope until a v2 reader is built (recommend tests
  using `ATTACH ... (STORAGE_VERSION 'v1.5.0')` as a bridge fixture or build fixtures for
  both).
- `v20.parquet` (with LIST/STRUCT/DECIMAL(20,2)): buckdb reports
  `Error.UnsupportedSchema { msg: nested schemas are not supported }`.
- Flat 2.0 Parquet (`flat20.parquet`: INT, VARCHAR, DOUBLE, DATE, TIMESTAMP,
  DECIMAL(10,2), BLOB, UUID): buckdb reads values correctly (`SELECT *` output matches).
- Flat 2.0 CSV (`flat20.csv`): buckdb reads values into inferred types, date/timestamp/
  decimal/uuid columns become text because inference is limited; values print identically
  for this fixture.
- Codec probes: 2.0 wrote uncompressed/snappy/gzip/lz4/lz4_raw/zstd/brotli files; buckdb
  reads all except `brotli` (`NotImplemented: parquet: compression codec CompressionCodec.
  Brotli not supported`).
- 2.0 Parquet `TIME_NS`: buckdb `NotImplemented: parquet: TIME(NANOS) columns are not
  supported`; VARIANT: `nested schemas are not supported`; GEOMETRY/BIGNUM flat-file reads
  come back as VARCHAR (type information lost); BIT comes back as bit-string text.
- `flat20.json` / `*.jsonl`: buckdb cannot read JSON at all (no read_json/read_json_auto).
- SQL files with `COPY TO ... FORMAT json` work in 2.0; buckdb parser rejects FORMAT json
  (`unsupported COPY format 'json'`, `parse.blood:459-462`).

---

## 5. Execution engine architecture

### 5.1 Current engine

- **Execution model**: recursive tree walk `run_rel_m` (`exec/exec.blood:3068`) returning
  `(Vec<Column>, rows)` — every operator materializes all input columns for all rows.
  `Batch` is a set of full-length `Column`s (`types/types.blood:2767`). No chunking, no
  vector size, no streaming except the single scan-file chain path (below).
- **Expressions**: `eval()` (`exec/exec.blood:829-1086`) evaluates one row at a time and
  returns a `Value`; projection/filter/window/join expressions call it per row. Some
  predicate fast paths exist (`fast_cmp_mask`/`pred_mask`, `exec.blood:1251-1512`: typed
  `column op constant` mask and vectorized filter copy), and Parquet decoding pushes
  pre-sized typed columns (`storage/parquet_page.blood`, `parquet_reader.blood`), but
  there is no general vectorized expression/selection-vector kernel layer.
- **Joins**: `run_join` (`exec.blood:2042-2135`): materializes both sides; if equi-keys
  exist (`extract_equi`) calls `run_hash_join` (`:1960`), which builds a
  `Map<str, u64>`/hash buckets from right-side keys serialized via `append_key`; otherwise
  nested loop with `eval_join_cond`; Semi/Anti handled by nested loops; no build/probe side
  choice, no bloom/join filter pushdown, no parallel build/probe, no spill, no ASOF/range
  join machinery.
- **Aggregation**: `run_aggregate` (`exec.blood:1699-1735`) / `agg_feed` (`:1571`): hash map
  of serialized group key strings → group index; per-group `AggState`s; grouping sets
  implemented as separate sets; `DISTINCT`/`FILTER` per aggregate state; no parallel
  aggregation/combining, no spilling, no ordered aggregates, no statistics/rewrite (e.g.
  common aggregate reuse).
- **Streaming path**: `chain_scan` (`exec.blood:1661`) recognizes only direct
  `ScanFile -> Filter/Project -> Aggregate` chains; `run_aggregate` calls
  `ParquetSource.read_group(rg, want)` for each row group and feeds `agg_feed` directly.
  Everything else (`ORDER BY`, `LIMIT`, joins, windows, set ops, CTE/view wrapping,
  unnest, etc.) materializes full columns; CSV is never streamed; `.duckdb` reads the
  whole file.
- **Windows**: `run_window` (`exec.blood:2720`) materializes input columns, then
  `compute_window_col` per window call partitions/sorts index vectors per call; frames
  support ROWS/RANGE bounds; no shared partition/sort across window functions, no
  parallel window execution, no spill, no window-function optimizer rules.
- **ORDER BY/DISTINCT/LIMIT/SET OPS/UNNEST**: all in-memory row index sorting
  (precomputed keys, `exec.blood:2734`); `DISTINCT` hashes serialized keys (`run_distinct`
  `:2821`); set ops materialize both sides into hash/key sets (`run_setop` `:2838`);
  `LIMIT` slices columns (`run_limit` `:2761`). No top-N, no external sort, no
  limit pushdown into scans.
- **Planner/optimizer**: binder builds a left-deep plan in FROM order, resolves
  names/types/casts; `prune_stmt`/`prune_rel`/`prune_expr` (`bind.blood:480-860`) is the
  only post-bind pass (projection pushdown to `ScanFile.cols`, plus subquery pruning);
  no statistics, cardinality/cost model, join reorder, filter pushdown (except constant
  predicate masks at exec), expression simplification/CSE, limit/top-n pushdown, join
  elimination, distinct/aggregate rewrites, materialized CTE, recursive CTE, or subquery
  decorrelation beyond basic scalar/IN/EXISTS lowering. DuckDB 2.0 exposes 46 optimizers
  (`duckdb_optimizers()`); none exist here.
- **Subqueries**: scalar subquery evaluates `rel` with current outer row; `IN`/`EXISTS`
  handled with semantics and correlated lowering; `OuterRef` depth is 1; correlated
  subqueries in aggregate context are `NotImplemented` (`bind_expr.blood:1448,1470`);
  no general decorrelation/params.
- **CTEs/views**: CTE relations bound once and cloned/inlined into every reference; no
  materialization, no recursive CTE (`bind.blood:1412`; parser doesn't set recursive);
  views reparse SQL every use (no plan/schema cache).
- **Transactions/MVCC/WAL/durability**: none. `execute` mutates `Catalog` in memory; DML
  arms build new columns and overwrite the table batch (`exec.blood:3390-3560`); a
  statement error may leave earlier statements' changes in place (CLI stops on error but
  has no transaction rollback). No savepoints/isolation/visibility/concurrency control.
- **Indexes**: none; no ART, no PK/unique enforcement, no min-max/zonemaps, no bloom
  filters, no full-text or vector indexes. Parquet scanning skips row groups only based
  on column projection, not statistics.
- **Spill/temp/memory manager**: none. No temp directory/temp files, no buffer manager,
  no memory accounting/limits, no external sort/hash/join, no allocator reuse policy;
  peak RSS dominated by materialized strings/columns (PLAN notes 15–171MB examples).
- **Prepared statements / plan cache**: none; every execution reparses SQL and rebinds.
- **UDFs/extensions**: scalar/aggregate/window functions are statically dispatched in
  `functions/scalar.blood`, `functions/eval.blood`, `functions/aggregate.blood`; no
  `CREATE MACRO`, no table macros, no Python/C/Arrow UDFs, no extension callbacks;
  `bux_backend` only exposes SQL text + catalog.
- **Profiling/EXPLAIN ANALYZE**: no SQL `EXPLAIN`; bux `Session.explain` renders the bound
  plan text (`bux_backend/backend.blood:567-640`) and stops at statement kind for non-
  queries (`stmt_kind`); no timings/row counts/JSON/Web/query logs/progress bar; settings
  for profiling do not exist.
- **Cancellation/timeouts**: none; synchronous CLI/UI calls cannot be interrupted.

### 5.2 Execution architecture gap list

| Capability | DuckDB 2.0.1 | buckdb | Size |
|---|---|---|---|
| Transactions / MVCC / snapshot isolation / WAL / checkpoint / recovery | full ACID, MVCC, WAL autocheckpoint, checkpoint settings, crash recovery | none | XL |
| Persistence | native `.duckdb` v2 write/read, ATTACH, checkpoint | in-memory only | XL |
| Indexes | ART indexes, PK/unique backing, min-max zonemaps, bloom filters, FTS, VSS | none | XL |
| Parallel execution | morsel-driven parallelism, `threads`/`worker_threads` (default 8), parallel scan/filter/agg/join/sort/index build, per-thread state, partitioned execution | strictly single-threaded | L/XL |
| Vectorized execution | standard vector size 2048, typed vector kernels, selection vectors, late materialization, compressed materialization, projection pushdown | row-at-a-time `eval` + whole-column materialization; limited typed filter masks | XL |
| Memory manager / spilling | memory limit, temp directory, max temp size, operator memory limit, spilling hash tables/sorts, buffer manager | none | XL |
| Streaming pipelines | streaming result buffer, parallel pipeline operators, CSV/Parquet reading with async I/O | one row-group streaming chain for Parquet aggregate; no generic pipeline | L/XL |
| Optimizer framework | 46 passes: expression_rewriter, filter_pushdown/pullup, join_order, statistics_propagation, distinct/aggregate rewrites, limit/top_n pushdown, materialized_cte/cte_inlining, late_materialization, row_group_pruner, join_filter_pushdown, sampling_pushdown, window_rewriter, etc. | binding + projection pruning only | L framework / XL parity |
| Statistics/cost model | table/column stats, catalogs, cost-based join order, cardinality estimates | none stored or used | L/XL |
| CTE materialization / recursive CTE | both, plus data-modifying CTEs | inline only; no recursive | L |
| Subquery decorrelation | general (correlated, aggregate context, row-valued, ANY/ALL) | depth-1 correlated; several NotImplemented | L |
| Joins | hash join (build/probe selection, right/left/outer/semi/anti, ASOF, positional, nearest, range, IEJoin, mark join), join filter pushdown, parallel, spill | equi hash join with stringified keys, nested loop fallback, basic Semi/Anti | L/XL |
| Aggregation | hash aggregate with grouping sets, ordered aggregates, distinct/rewrite optimizations, parallel combine/spill, perfect hash threshold | per-group states, serialized string keys, in-memory, single thread | L |
| Window | partition/order reuse, frames, window rewrite/elimination, parallel/spill | per-call sort/partition, materialized, no optimizer | L |
| Sorting | external merge sort, top-N, parallel sort, spill, null order settings | in-memory key-value sort, no spill/parallel/top-N | L |
| Set ops | hash/sorted set ops, parallel/spill, UNION BY NAME | materialized hash/key ops, in-memory | M |
| Prepared statements/params | plan cache, parameter binding | none | L |
| UDFs/macros/extensions | `CREATE MACRO`, table macros, Python/C/Arrow UDFs, extension ABI, scalar UDFs, aggregations | fixed built-ins only | L/XL |
| Profiling/EXPLAIN ANALYZE | operator timings/rows, JSON/Web/renderers, metrics, query logging, progress bar | plan text in bux only | L |
| Cancellation/timeouts | `max_execution_time`, interrupt, cancellation | none | M |
| Concurrency/sessions | multiple connections, transactions, attached DBs, temp per connection, one writable DB/tx | one in-memory `Catalog` per process/UI; no sessions or isolation | XL |

Note: Blood provides `scope`/`fork`/`PoolTasks`/`Tasks.Deterministic`/`Shared`/`Mutex`/
`Channel` (`docs/blood-references/language.md:502-505`, `docs/blood-skill.md:118`), so
parallelism is a design/implementation gap, not a hard language impossibility (with
closure constraints noted in §7).

---

## 6. Client, protocol, CLI

### 6.1 buckdb CLI & backend today

- `bloodduck-bin` options (`cli/main.blood:61-75`): `--csv`, `-c/--command SQL`,
  `--help`, `--version`; otherwise stdin REPL (`cli/repl.blood:1+`). No positional
  database/file argument, no script file, no init script, no output format selection
  beyond box/csv, no read-only flag, no settings. Non-interactive stdin runs REPL prompts
  and `exec_sql` per statement.
- REPL dot commands (`cli/dot.blood:92-110`, `repl.blood`): only `.help`, `.tables`,
  `.schema [TABLE]`, `.mode box|csv|table`, `.read FILE`, `.timer`, `.quit`/`.exit`.
  No `.open`, `.databases`, `.dump`, `.import`, `.excel`, `.output`, `.once`, `.headers`,
  `.separator`, `.nullvalue`, `.maxrows`, `.maxwidth`, `.width`, `.prompt`, `.print`,
  `.log`, `.show`, `.version`, `.history`, `.manual`, `.shell/.system`, `.cd`, `.bail`,
  `.echo`, `.changes`, `.columns`, `.rows`, `.safe_mode`, `.maxbytes`, `.maxcellwidth`,
  `.singleline`, `.multiline`, `.highlight*`, `.pager`, `.binary`, `.auto_format`,
  `.connect_command`, `.serve_command`, `.ui_command`, etc.
- Output modes: only `box` (Unicode box), `csv`, and `table` alias (`cli/dot.blood:43-47`);
  DuckDB has ascii, box, csv, column, duckbox, html, insert, json, jsonlines, latex, line,
  list, markdown, quote, table, tabs, tcl, trash, plus `-agent` markdown mode.
- CLI `-c` supports multiple statements; errors label `Error: <kind>`; no exit codes for
  SQL error classes beyond 1/0; no query output buffering to files.
- `bux_backend` (see §7.2) is the interactive app's engine session; it calls same
  parse/plan/exec synchronously and has its own box/csv formatting and plan render.
- No client libraries/server in repo: no Python/Arrow/Swift/Java/R/C bindings, no
  HTTP/SQL server, no `duckdb` shell features like autocomplete/highlighting/history,
  no `-f FILE`, `-init`, `-bail`, `-header`, `-nullvalue`, `-separator`, `-f`, `-json`,
  `-markdown`, `-agent`, `-readonly`, `-storage-version`, `-unsigned`, etc.
- DuckDB 2.0 CLI additions: agent mode (`-agent` auto-detect CLI agents; compact markdown,
  truncation/error JSON), `.history` / `shell_history()`, `.manual` docs, pretty/highlighted
  `.schema` (with `--no-indent`), `.maxbytes/.maxcellwidth`, `-serve`/`-connect`/`.connect_command`/
  `.serve_command` for Quack, `-ui`/`.ui_command` for DuckDB UI extension.

### 6.2 Protocol / server / extension loading

- DuckDB 2.0: Quack protocol (extension `quack`), `quack_serve(...)`, `-serve`/`-connect`,
  `CONNECT`/`DISCONNECT`, `ATTACH 'quack:host' AS alias (TOKEN ...)`, remote pushdown for
  PostgreSQL/MySQL via `CONNECT`. No HTTP REST server in core; clients connect via
  language bindings (C API v2, Python, Arrow, Swift, etc.) and Quack. DuckDB UI extension
  (`start_ui()` / `-ui`) is a separate extension.
- buckdb: none of the above. `bux` is a native desktop app, not a server; `bloodduck-bin`
  is CLI only. Blood has `pkg/http`, `pkg/tls`, sockets via `std.sys.Net`/`pkg/net` in
  std but `buckdb` currently uses only `std.sys.Fs`/`Clock`/`Stdio`; adding a server is a
  new subsystem (XL, optional parity target if SQL-server completeness is in scope).
- Extension loading: `INSTALL/LOAD/FORCE INSTALL`, autoinstall/autoload known extensions,
  extension repositories, community/unsigned extension settings, `UPDATE EXTENSIONS`,
  `CREATE EXTENSION REPOSITORY`, static linking. buckdb has no plugin/dynamic loading
  (see §7 hard blockers) → propose built-in extension registry + optional static
  packages; DuckDB binary ABI compatibility is not achievable.

### 6.3 Settings, encodings, collations, time zones, secrets, logging

| Area | DuckDB 2.0.1 | buckdb | Size |
|---|---|---|---|
| Settings | 167 settings: `access_mode`, `allowed_directories/paths`, `threads`, `worker_threads`, `async_threads`, `memory_limit`/`max_memory`, `operator_memory_limit`, `temp_directory`, `max_temp_directory_size`, `default_block_size`, `storage_compatibility_version`, `search_path`, `schema`, `Calendar`, `TimeZone`, `default_collation`, `default_order`, `null_order`/`default_null_order`, `preserve_insertion_order`, `enable_external_access`, `autoinstall/autoload_known_extensions`, `allow_community_extensions`, `allow_unsigned_extensions`, `lock_configuration`, logging/profiling settings, parquet/csv/partition settings, `max_execution_time`, encryption, `show_behavior`, `dialect_compatibility_mode`, etc. | none; defaults hard-coded in code (NULLS LAST ASC default, etc.); no `SET`/`RESET`/`SHOW` | L |
| Session variables | `SET VARIABLE`, `getvariable()`, `SHOW VARIABLES`, `duckdb_variables()`, `$var` shorthand (docs; raw `$x` probe behaved as parameter, so verify in 2.0.1 CLI) | none | S/M |
| Encodings | `encodings` extension converts all Unicode encodings to UTF-8; `encoding` option for CSV; `SET binary_as_string`; `preserve_identifier_case` | UTF-8 only (validated; invalid UTF-8 error); ASCII lowercase folding | M |
| Collations | ICU extension: `COLLATE` syntax, `default_collation`, `pragma_collations()`, Unicode collations/locale-aware comparisons/order | ASCII byte order; `lower_ascii` only; no `COLLATE` | L |
| Time zones / calendars | ICU extension (2.0 replaces ICU lib with own tz data ~45kB in `icu` ext): `TimeZone`, `Calendar`, `AT TIME ZONE`, TIMESTAMPTZ/TIMETZ types, `pg_timezone_names`, `icu_calendar_names`, `strftime` TZ behavior, `timestamp` display in session TZ | no TZ types/awareness; UTC-less micros; no settings; no calendar beyond Gregorian conversion helpers (`days_from_civil`, `civil_from_days` in types.blood:1400-1422) | L/XL |
| Secrets | `CREATE/DROP SECRET`, secret manager, persistent local-file secrets (`secret_directory`, default `~/.duckdb/stored_secrets`), secret types (S3/GCS/R2/HTTP/Azure/HuggingFace/Quack/etc.), `duckdb_secrets()`, redaction settings (`redact_http_logs`, `allow_unredacted_secrets`) | none | L |
| Logging | logging level/sink/file/memory, `enable_logging`, `duckdb_logs`/`duckdb_logs_parsed`, query log path, log contexts, `disable_logging/truncate_duckdb_logs`, HTTP redaction | stderr errors only; no logging subsystem | M |
| Profiling | `enable_profiling`, `profiling_output`, `profile_output`, JSON/query-tree output, `EXPLAIN ANALYZE`, `duckdb_live_query_metrics`, `operator_memory_limit`; progress bar settings | none | L |
| File search/working directory | CLI `.cd`, init `~/.duckdbrc`, `search_path`, `allowed_paths/directories`, `temp_directory`, `file_search_path`, home directory for secrets; `std.sys.Fs` current cwd | cwd only; no config files/paths; `bux` stores Ask settings at `~/.config/bux/settings.txt` only | S/M |

---

## 7. buckdb-specific constraints

### 7.1 Blood language / toolchain / packaging

Verified from `docs/blood-skill.md`, `docs/blood-references/{language,traps,errors}.md`,
`workspace.blood`, `package.lock`, `.github/workflows/build.yml`:

- **No native 128-bit or arbitrary-precision integers.** Toolchain types are i8..i64/u8..u64
  (`types.blood` implements signed 128-bit manually as `HugeInt { hi: i64, lo: u64 }`,
  helpers at `types.blood:513-799`). DECIMAL(19..38), BIGNUM/VARINT and VARIANT numeric
  payloads need manual multi-word arithmetic (or Blood `pkg/uint`/`pkg/decimal` from the
  package ecosystem if allowed). This is the biggest *type-system* manual-work risk, not
  an impossibility.
- **Threads exist in Blood.** `scope`, `all`, `race`, `race_ok`, `fork`, `PoolTasks`,
  `Tasks.Deterministic` (`par_map`, `par_for`, `par_for_chunks_mut`, `par_map_dynamic`),
  linear `Task<T,E>`, `CancelToken`, `std.sync.{Shared, Mutex, WaitFlag}`, `Channel`,
  `Sink` (`language.md:502-505`, `blood-skill.md:118`). Parallel execution is not blocked
  by the language; buckdb simply never uses it. Constraints: closures are second-class
  (cannot live in locals/struct fields; cannot capture `mut` borrows in a `layer`;
  `fork` closures inline issue `unsupported:closure` in some positions per traps.md:47),
  `Shared` is linear (needs explicit release/`defer`), worker state should be owned
  structs/named fns. WASM32 target is single-threaded (`Tasks.width()==1`).
- **No runtime dynamic library loading in std signatures.** C FFI exists via `@repr(C)`,
  `@ptr`, `std.os.Libc` (not in Host caps), `--emit cdylib/staticlib` and headers. There
  is no `std` dlopen/extension-loader API. DuckDB's `INSTALL/LOAD` binary extension ABI
  and community extensions cannot be replicated directly; choose a built-in Blood
  extension registry (statically linked) or a custom C-ABI plugin layer via FFI (adds
  platform risk/packaging). This is a **hard architectural blocker** for literal
  extension parity.
- **Time zones/calendars.** `std.time` provides RFC3339 parsing and probably time types
  (`std.time.parse_rfc3339` in skill signature list); no IANA timezone/calendar database
  is in std. DuckDB 2.0's `icu` extension ships compact native tz/calendar/collation
  support; reproducing it requires bundling IANA tzdata (DuckDB's is ~45 kB) and
  calendar/locale logic, or a Blood package (`pkg/time` exists per package list). Blocks
  TIMESTAMPTZ/TIMETZ/AT TIME ZONE/COLLATE parity.
- **No GC / explicit ownership.** `Vec`/`Box`/`str` are unique-owned, zero-RC buffers;
  `str` is inline up to 23 bytes; `Shared`/`Channel` atomic RC. Memory-manager/spill and
  streaming designs must manage ownership manually (`mut`/`move`, `defer`/`errdefer`),
  and `LogicalType`/`Value` cloning is shallow-but-manual. Large columns and nested
  `Vec<Value>` per cell will be expensive; a proper child-vector nested layout is needed
  for VARIANT/DECIMAL(38)/large lists.
- **No native exceptions/traps policy.** Errors use `fails { E }`; robustness harness
  asserts exit 1 + `Error:` and treats traps (`blood trap`/signal) as failures. All new
  numeric/binary/parser code must use checked arithmetic (`std.i64.checked_*`) and bounds
  checks; existing code already has many explicit bounds/overflow traps to extend to new
  types/formats.
- **SIMD exists** (`std.simd`, `std.SoA`, `@repr(C)`, `size_of`, SIMD128 on wasm; see
  language.md:502-503); not a blocker for vectorized kernels. CPU requirement for native
  Linux builds is x86-64-v3 (AVX2) / armv8.2 per skill docs; Blood toolchain pinned at
  0.0.19/0.0.21 deps (package.lock) and requires Clang 16+; macOS arm64 macOS 15+;
  Windows native requires clang/lld-link/MSVC/Windows SDK; macOS x64 cross-compile only.
- **Ecosystem packages already available** (skill "Already Exists"): `pkg/arrow`,
  `pkg/parquet`, `pkg/csv`, `pkg/sql`, `pkg/bsqlite`, `pkg/http`, `pkg/tls`, `pkg/snappy`,
  `pkg/lz4`, `pkg/brotli`, `pkg/xz`, `pkg/zip`, `pkg/tar`, `pkg/time`, `pkg/decimal`,
  `pkg/rational`, `pkg/uint`, `pkg/math`, `pkg/blas`, `pkg/regex`, `pkg/jsonrpc`, etc.
  Some are already locked (`csv`, `parquet`, `http`, `tls`, `schedule`, `abi` in
  `package.lock`); `buckdb` may use or vendor these instead of hand-rolling Arrow/JSON
  (evaluate dependency/ABI/licensing/compat across targets before Phase 1).
- **Build/packaging**: `bux` is a single native executable with `pkg/ui` + wgpu-native
  (Linux links `libwgpu_native.so` packaged next to binary; macOS `.app`; Windows zip;
  Linux build requires Wayland/XCB/FreeType/HarfBuzz dev packages). `bloodduck-bin` is
  the separate CLI built by CI. Adding Rust/C dependencies (ICU, arrow, zstd, openssl)
  conflicts with the one-static-binary goal; prefer Blood std/packages. Release artifacts
  unsigned; CI matrix marks Linux x64/Windows experimental, macOS arm64 non-experimental
  (macOS CI has no test run; only build).
- **Static built-ins vs modular engine**: buckdb engine is one workspace compile; adding
  optional extensions would either balloon the binary (UI + full engine already a single
  1.8 MB-ish binary per `bloodduck-bin` listing) or require the plugin ABI decision above.

### 7.2 bux / bux_backend gaps

- `bux_backend.Session.open_path` (`backend.blood:250-283`): only `.csv/.tsv/.txt`,
  `.parquet`, `.duckdb/.db`; JSON explicitly `"JSON files are not supported yet"`; other
  types `"Unsupported file type: .ext"`. `.tsv` is passed to the CSV reader with
  `csv.Options.rfc4180()` (comma delimiter), so TSV files parse as single-column rows.
  `.duckdb` opening loads every readable table into memory (whole file read per table)
  and silently skips unreadable tables, with a misleading "unsupported compression"
  message (`:321-327`). No `read_json`/Arrow/Delta/Iceberg/etc. open path, no writer.
- Session SQL execution is synchronous parse→plan→exec per statement against an in-memory
  `Catalog` (`backend.blood:388-418`); errors stop the batch; `split_statements` (manual
  quote/comment scanner, `:433-505`) duplicates the parser's splitting. No persistence, no
  transactions, no settings, no attach; closing the app loses the catalog.
- Read-only rule for Ask (`is_read_only_sql`, `keyword_allowed`) permits `PIVOT`,
  `SUMMARIZE`, `DESCRIBE`, `SHOW`, `EXPLAIN` (ARCHITECTURE.md:51-54) that the parser does
  **not** implement; model-proposed queries using those fail at parse. It also rejects
  writes by first keyword only, so e.g. CTE/`SELECT` forms that write are impossible in
  parser anyway, but statement-level read-only enforcement is keyword-based.
- `Session.explain` only renders relation trees for `Stmt.Query` and a bare kind name for
  DDL/DML (`backend.blood:567-640`); no EXPLAIN ANALYZE or time/cost.
- UI (`bux`): single-threaded frame-driven `pkg/ui` event loop; backend work (open, SQL,
  Ask HTTP round-trip) runs synchronously in the event handler per ARCHITECTURE.md:21-26
  (no async task effect), so long queries/Ask block the window; no cancellation/progress.
- Ask HTTP flow uses Ollama `/api/chat` synchronously with `pkg/http`; no streaming; no
  query concurrency or background work; `~/.config/bux/settings.txt` only persistent
  config.
- `bux` bundles full engine in one binary; no way to run it headless; no server mode.

### 7.3 Repo / testing / CI gaps

- **No sqllogictest harness.** No DuckDB `.test` sqllogictest runner, no corpus import,
  no randomized differential tester in CI. Correctness is golden case lists
  (`tests/cases.py` ~128 cases, `tests/cases_v02.py` ~140 cases) + hand-written package
  tests + local `tests/robustness.py` (248 checks: malformed inputs/mutated fixtures/SQL).
  This cannot cover 2.0's statement/type/format matrix.
- **Oracle version drift.** `tests/parity.py:34` hard-codes
  `DUCKDB_PY = /home/garrett/workspace/goose/.venv-gt/bin/python` (1.4.0) and
  `_duckdb_importable()` (lines 42-47) prefers **any importable `duckdb` in the current
  environment**, silently changing the oracle (e.g. a local 2.0.1 install makes
  `parity.py` run against 2.0 while CI pins 1.4.0). Same pattern in `parity_v02.py:56-90`
  and `bench.py:60-65`; `bench.py:25` hard-codes stale binary path
  `/home/garrett/workspace/bloodduck/bloodduck-bin` (different from repo root used by
  PLAN.md). `robustness.py:34` hard-codes goose venv path for `typeof` ground truth.
  All hard-coded home paths break on other machines/CI.
- **Parity only against 1.4.0.** CI test job installs `duckdb==1.4.0` (`build.yml:49`)
  and runs only `tests/parity.py` (`:50`). `parity_v02.py` (v0.2 feature cases),
  `robustness.py`, `bench.py` are **not run in CI**. No 2.0.1 parity/regression job
  exists; known 2.0 differences (single-arrow lambda disabled, new parser errors,
  v2 storage) are untested.
- **Fixtures are 1.4/1.5 only.** `storage/duckdb_fixtures/*_140.duckdb`;
  `tests/duckdb_proto/fixtures/*_140/155.duckdb`; Parquet fixtures generated with PyArrow
  27.0.0 from the goose venv; no 2.0.1 native DB, nested Parquet, VARIANT, TIME_NS,
  DECIMAL(20+), JSON, or 2.0-written v1/v2 fixtures. `gen_fixtures.py` likely hard-codes
  python paths too.
- **CI coverage**: test job only `ubuntu-latest`; runs `blood check` for types/parser/
  functions/planner/exec/storage/cli, `blood test` per package + `bux_backend` + `bux
  --engine vm`, builds `bloodduck-bin`, runs `parity.py`. Does not run `blood lint`,
  `parity_v02.py`, `robustness.py`, `bench.py`, no coverage/perf/regression gates, no
  `blood check bux_backend`/`bux` (only `check bux`); build matrix does not run tests on
  macOS/Windows (build-only); macOS arm64 is the only non-experimental build, ubuntu and
  windows entries are experimental; release job (tags) only assembles artifacts.
- **No sqllogictest/feature matrix for 2.0**; no tests for statements like SET/SHOW/
  DESCRIBE/EXPLAIN since parser lacks them; no negative tests for 2.0 changes (new
  keyword set, `VARIANT`/`JSON`/`BIGNUM` types, v2 storage header).
- **Blood compiler/toolchain pinning**: repo `package.lock` pins Blood 0.0.21 deps and
  skill docs say v0.0.19 syntax snapshot; CI installs Blood "HEAD" install script
  (`build.yml:22-25`), so CI toolchain is not reproducibly pinned; cross-compilation jobs
  require an ad-hoc `BLOOD_CC` clang wrapper + wgpu v29 zip download; no cache of Blood
  store across jobs.

---

## 8. Sizes, dependencies, and recommended phase order

### 8.1 Top-level gap areas and rough size

| Area | Size | Primary dependencies |
|---|---|---|
| 0. Upgrade test/CI baseline to DuckDB 2.0.1 | M | none |
| 1. Core type system v3 (128-bit decimal, hugeint/uhugeint/bignum, temporal TZ/NS, bit/array/tuple, enum/schema types, VARIANT/JSON/GEOMETRY) | XL (split 1a scalar/numeric S–M each, 1b composite/variant L–XL) | Phase 0; Blood multi-word math decisions; timezone data |
| 2. Parser/AST/planner statement & grammar surface + catalog model (schemas/databases/sequences/macros/comments/constraints metadata/temp) | L (grammar) → XL with planner/exec semantics | Phase 1 types for typed DDL; catalog/schemas |
| 3. Transactions/storage core (native `.duckdb` v2 read/write, WAL/MVCC/checkpoint, persistent catalog, indexes/ART, temp files/spill) | XL | Phases 1–2; engine batch/plan contracts |
| 4. Execution engine architecture (vectorized batches/selection vectors, parallel morsel execution, memory manager/spill, streaming all operators, optimizer framework/statistics/join order, recursive CTE, lateral/asof, prepared statements, profiling) | XL | Phases 1–2; Blood task design |
| 5. Formats & IO (CSV full/options, JSON/NDJSON, full Parquet read/write incl. nested/dec38/TIME_NS/VARIANT, Arrow, glob/remote IO/httpfs, extension scanner interfaces, EXPORT/IMPORT) | XL (CSV+Parquet L; JSON M/L; Arrow L; scanners/extensions XL) | Phases 1, 3, 4 (pruning/hooks); can start read-only slices after Phase 1 |
| 6. DML/DDL language completeness (MERGE, upsert/ON CONFLICT, UPDATE FROM/DELETE USING, PIVOT/UNPIVOT, triggers, defaults/generated/constraints enforcement, ALTER complete, sequences, comments, views, macros) | L/XL (split: DML/DDL M/L; triggers/constraints XL) | Phases 2–4, 6 depends on catalog & engine |
| 7. Client/protocol/CLI/bux (settings 167 honored subset, SET/RESET/variables, timezone/collation/encodings, logging, secrets, CLI args/dot commands/output modes/agent mode, extension registry/model, optional Quack server, bux backend/UI async) | L/XL (CLI L; settings/secrets L; server/Quack XL optional; bux M/L) | Phases 2, 4, 5, 6; extension ABI decision |

### 8.2 Dependency-aware suggested phases

0. **Phase 0 — 2.0 baseline (first, no engine changes)** *(M)*
   - Pin oracle to **duckdb==2.0.1** for all harnesses (remove opportunistic
     `_duckdb_importable()` version drift; support explicit `DUCKDB_PY` env/version
     matrix). Record 2.0.1 goldens alongside existing 1.4.0 goldens.
   - Add CI job running `parity.py`, `parity_v02.py`, `robustness.py` against 2.0.1 (and
     keep a 1.4.0 compatibility job), run `blood lint`, add macOS/Windows test runs
     (vm/engine tests first; UI build smoke if feasible), replace hard-coded `/home/garrett`
     paths with repo-relative/temp paths.
   - Add 2.0.1 fixtures: default v2 `.duckdb` (and `STORAGE_VERSION 'v1.5.0'` compat
     fixture), nested Parquet, TIME_NS, DECIMAL(20,2), VARIANT, BIGNUM, JSON, Arrow IPC
     (if needed), generated from a checked-in script; add a sqllogictest-format runner
     and a starter corpus (can seed from DuckDB's own test style without copying
     huge suites).
   - Freeze expected 2.0 behavior deltas (parser error locations/keywords, type names,
     NULL/order defaults, statement coverage list). Exit gate: all three harnesses plus
     the new runner green on current buckdb scope, red/expected-skip list explicit for
     every 2.0 gap.

1. **Phase 1 — Type system v3** *(XL, parallelizable slices)*
   Order within phase (each slice adds parser type names/literals, Value, Column, format,
   compare/group/cast, parquet/duckdb mappings where applicable, tests against 2.0.1):
   1a. 128-bit/decimal: DECIMAL(1..38) proper i128/256 storage + arithmetic/casts/rounding +
       parquet decimal >18; HUGEINT audit; UHUGEINT; BIGNUM/VARINT; bitwise operators and
       bit literals for integer types. (L)
   1b. Temporal: TIMESTAMPTZ, TIMETZ, TIMESTAMP_NS/MS/S, TIME_NS, TIMESTAMPTZ_NS; timezone
       and calendar data/ICU-equivalent; `AT TIME ZONE`; parquet timestamp units;
       SQL-standard INTERVAL qualifiers. (L; needs tz blob/package)
   1c. Composite/enum fixes: ARRAY fixed-size, TUPLE/ROW literals + positional access,
       schema-qualified ENUM/DROP TYPE/CREATE TYPE AS STRUCT/UNION, nested I/O hooks,
       list slices/lambdas (lambda expression representation) *(lambda may split to Phase 2
       grammar)*. (L)
   1d. VARIANT + JSON + GEOMETRY type shells: JSON type/casts/validation; VARIANT value
       model + variant_* ops + parquet variant; GEOMETRY type registration (spatial funcs
       in extension phase). (VARIANT L/XL; JSON M; GEOMETRY S shell)
   Exit gate: type parity matrix tests against 2.0.1; no regression in parity suites.

2. **Phase 2 — SQL grammar & catalog model** *(L, parallel with late Phase 1 slices after
   1a/1b type foundations)*
   - Extend lexer/AST/parser: full literal forms; statement variants (all §1.1 rows);
     clauses in §1.2 (RECURSIVE flag, MATERIALIZED, star expansions, LATERAL/ASOF/POSITIONAL/
     NEAREST/SEMI/ANTI, sampling, FETCH/PERCENT, WINDOW clause, FROM-first, replacement
     scans, named args, params placeholders, `IS DISTINCT FROM`, `IS TRUE/FALSE`,
     SIMILAR/GLOB/regex ops, ANY/ALL, COLLATE, AT TIME ZONE, slices, lambdas, GROUP/ORDER
     BY ALL, UNION BY NAME, data-modifying CTEs).
   - Extend catalog model: databases/schemas/search_path, OIDs/dependency edges, temp
     schema/tables, column metadata (defaults/constraints/generated/comments/tags),
     sequences, macros, triggers storage, prepared statements, settings/session state,
     secrets registry, extension registry, type registry (schema-qualified enums/composites).
   - Add system catalog table functions (`duckdb_types`, `duckdb_tables`, `duckdb_columns`,
     `duckdb_views`, `duckdb_schemas`, `duckdb_databases`, `duckdb_settings`,
     `duckdb_keywords`, `duckdb_functions`, `duckdb_constraints`, `duckdb_indexes`,
     `duckdb_sequences`, `duckdb_dependencies`, etc.) and `information_schema`/`pg_catalog`
     views backed by catalog metadata.
   - Bind new statements minimally (metadata/catalog actions where engine not ready:
     CREATE SCHEMA/SEQUENCE/MACRO/INDEX metadata/COMMENT ON/TYPE/etc.; reject remaining
     runtime parts cleanly with `NotImplemented` until later phases).
   Exit gate: parser/binder golden syntax coverage matrix; `CREATE TABLE` constraints no
   longer silently dropped; all statements have explicit behavior (supported or documented
   clean error, never silent wrong result).

3. **Phase 3 — Execution engine architecture** *(XL; can start after Phase 2 plan/AST
   interfaces are stabilised; parallel with Phase 4 storage work after batch format is
   agreed)*
   - Columnar batch/chunk model (paged vectors, selection vectors, standard vector size),
     vectorized expression kernels (including new types from Phase 1), late
     materialization, projection pushdown through optimizer.
   - Pipeline/streaming operator model (source→sink, row-group/file streaming, backpressure,
     cancellation/timeout); parallel morsel scheduler on Blood tasks; per-thread state and
     combine; deterministic output where DuckDB guarantees.
   - Memory manager, temp directory, spillable sort/hash join/hash aggregate/window,
     memory accounting; remove whole-file CSV/.duckdb reads.
   - Optimizer framework + statistics collection: expression simplification, filter
     pushdown/pullup, join order (cost-based), limit/top-N pushdown, CTE materialization
     and inlining, subquery decorrelation (incl. aggregate context/row-valued/ANY/ALL),
     common subplan/aggregate reuse, distinct/grouping rewrites (can land incrementally
     against the 46-pass inventory).
   - Runtime execution of: recursive CTE, lateral, ASOF/positional/nearest/range joins,
     sampling, grouping sets refinements, ordered aggregates, MERGE/upsert/pivot/triggers
     hooks (with Phase 6), prepared statement plan cache.
   - `EXPLAIN`/`EXPLAIN ANALYZE`/profiling infrastructure + query metrics/output formats;
     `CALL` pragma table functions; `ANALYZE`/stats.
   Exit gate: performance/parity benchmarks vs 2.0.1 on TPC-H-like workloads (not just 1.4
   plan-speed number); streaming/spill/memory tests; concurrency tests.

4. **Phase 4 — Persistent storage, transactions & indexes** *(XL; can start in parallel
   with Phase 3 once catalog object model (Phase 2) and types (Phase 1) are fixed; needs
   agreed row/column serialization with Phase 3)*
   - Native `.duckdb` v2 format reader + writer (lazy/cached metadata, v2 compression
     codecs, checksums/validation), v1 compat option (`STORAGE_VERSION`), encrypted DB
     support decision (likely out-of-scope/optional), fixture matrix.
   - Catalog persistence/checkpoint, WAL, recovery, MVCC snapshots, transactions
     BEGIN/COMMIT/ROLLBACK, isolation, atomic DDL/DML; savepoints if in 2.0 (probe says
     parse error in 2.0.1 — omit).
   - Index subsystem: ART index implementation, PK/UNIQUE constraint backing, min-max
     zonemaps, bloom filters, `CREATE/DROP INDEX`, dependency tracking; predicate pushdown
     into scan/index. Optional FTS/VSS later with extensions.
   - Temp files/temp directory lifecycle; `CHECKPOINT`/`FORCE CHECKPOINT`/`VACUUM`/`ANALYZE`.
   - `ATTACH`/`DETACH`/`USE` multi-database routing, transactions one-writable-DB rule,
     `read_duckdb()`/`ATTACH` type layer; database-side scanners (SQLite/Postgres/MySQL/
     ODBC) behind extension interfaces.
   Exit gate: crash/durability tests, ACID/rollback tests, `.duckdb` round-trip vs 2.0.1,
   index correctness/performance benchmarks, concurrency tests.

5. **Phase 5 — Formats & I/O** *(XL, slices; read-side CSV/JSON/Arrow can start after
   Phase 1 and parser/planner Phase 2; writer/pruning depends on Phase 3/4)*
   - CSV: full option surface, auto-detect/sniffer/dialect, compression, globs/hive,
     streaming reader, `read_csv_auto`/`sniff_csv`/`COPY FROM`, `EXPORT/IMPORT DATABASE`,
     encoding/date/timestamp/decimal options.
   - JSON/NDJSON: `read_json(_auto)`, `read_ndjson(_auto)`, `read_json_objects`, JSON
     type/casts/functions, `COPY TO FORMAT json`, `read_json_auto` inference (schema
     nesting).
   - Parquet: nested/repeated reading/writing (LIST/STRUCT/MAP/ARRAY/TUPLE/VARIANT),
     DECIMAL >18/FLBA, TIME_NANOS, full codec matrix incl. Brotli, stats/page-index/bloom
     pruning, writer options (compression levels, row group sizes, dictionary/stats, field
     IDs, KV metadata, partitioning/ORDER_BY/FILE_SIZE_BYTES), metadata table functions,
     encrypted parquet key support if in scope, schema parameter/hive/union_by_name.
   - Arrow: Arrow IPC/Feather read/write, `arrow_scan`/Arrow export/replacement scan
     (using `pkg/arrow` or owned implementation), Arrow type mapping for all Phase 1 types.
   - Extension/IO interfaces: scanner abstraction for SQLite/Postgres/MySQL/ODBC/Delta/
     Iceberg/Avro/Vortex/Lance/Excel/spatial, httpfs/s3/azure/GCS with secrets and async
     I/O/read-ahead, encodings extension, `fs` abstraction (local/remote), globbing and
     hive partitioning.
   - `COPY` full statement options, partitioned writes, `PARTITION_PATH`/`ORDER_BY`,
     `COPY FROM` all formats; filesystem access controls (`enable_external_access`,
     allowed paths/dirs) and temp directory setting.
   Exit gate: format matrix parity tests against 2.0.1 generated fixtures; reader fuzz/
   robustness; round-trip tests; compression/pruning performance checks.

6. **Phase 6 — DML/DDL language completeness & constraints** *(L/XL; depends on Phase 2
   catalog/grammar, Phase 3 exec hooks, Phase 4 storage/txns)*
   - INSERT `ON CONFLICT` (DO NOTHING / DO UPDATE, conflict targets, `excluded`,
     RETURNING), `BY NAME`, `DEFAULT VALUES`, `INSERT OR REPLACE/IGNORE`.
   - `UPDATE ... FROM/USING`, multi-column SET, `DELETE USING`, `MERGE INTO` semantics
     (including multiple source rows), `TRUNCATE` variants.
   - Constraint enforcement (NOT NULL/CHECK/PK/UNIQUE/FK), defaults & generated virtual
     columns, `ALTER TABLE` full (type, default, constraints, PK, alter column), `ALTER
     VIEW`, `DROP ... CASCADE/RESTRICT` + dependency errors.
   - Triggers: runtime support for BEFORE/AFTER INSERT/DELETE/UPDATE OF, row/statement
     granularity, transition tables REFERENCING OLD/NEW TABLE, trigger catalog/`duckdb_triggers`,
     restrictions (no UPDATE FOR EACH ROW, no BEFORE FOR EACH ROW per 2.0 limitations).
   - `PIVOT`/`UNPIVOT` (incl. `USING`, multiple aggregates, FILTER, aliases), SQL-standard
     `PIVOT` table syntax.
   - `CREATE MACRO` scalar/table macros execution (expansion/substitution, binding,
     overload/catalog visibility), `DROP`/`OR REPLACE`; sequence defaults (`nextval` in
     column defaults/DML).
   - `COMMENT ON` metadata wiring, `CREATE TYPE` composite/enum variants + `DROP TYPE`.
   Exit gate: DML/DDL parity against 2.0.1 cases (incl. errors/messages where harness
   compares), trigger/constraint/upsert/merge/pivot tests.

7. **Phase 7 — Client/protocol, settings, CLI, bux** *(L/XL; depends on Phases 2–6;
   CLI/settings slices can begin once statement/plan support exists)*
   - Settings subsystem: scoped SET/GLOBAL/SESSION/LOCAL, RESET, SHOW settings, `key=value`
     validation, `lock_configuration`, honored subset of the 167 settings (threads/memory/
     temp/search_path/order/null order/TimeZone/Calendar/collation/external access/parquet+
     CSV options/logging/profiling/external extension flags), `SET VARIABLE`/`getvariable`/
     `SHOW VARIABLES`, `$var` if CLI semantics require.
   - Encoding/collation/timezone implementation (ICU-equivalent package): `TimeZone`,
     `Calendar`, `COLLATE`, `default_collation`, `pg_timezone_names`, `icu_calendar_names`,
     `current_setting()`, `AT TIME ZONE`.
   - CLI parity: full dot-command set (`.open`, `.databases`, `.dump`, `.import`, `.output`,
     `.once`, `.headers`, `.nullvalue`, `.separator`, `.maxrows/.maxwidth/.width`, `.mode`
     output formats, `.history`, `.manual`, `.show`, `.version`, `.bail`, `.cd`, `.log`,
     `.print`, history/pager/highlighting etc.), CLI argument parity (`-f`, `-init`,
     `-readonly`, `-header`/`-noheader`, `-json`/`-markdown`/`-csv`/... modes, `-agent`
     auto detection + compact markdown/error JSON, `-storage-version`, `-unsigned`, etc.),
     SQL file runner, init rc, exit/error codes, safe mode.
   - Secrets & logging: secret manager + persistent local-file secrets, secret types,
     redaction, logging levels/sinks/tables (`duckdb_logs`, `duckdb_logs_parsed`),
     query logging, progress/metrics.
   - Extension model: built-in extension registry (core_functions/icu/json/parquet and
     available extensions as statically linked Blood packages), `INSTALL/LOAD/FORCE
     INSTALL` semantics mapped to registry (or explicit unsupported-binary-extension
     errors), autoinstall/autoload settings, repositories metadata; decide whether
     Quack/`CONNECT`/server or client bindings are out-of-scope; if in scope, design
     protocol server/client over `pkg/http`/sockets (XL, separate lane).
   - `EXPLAIN` formats (text/JSON/web renderers if applicable), profiling output settings.
   - bux: extend `open_path` to all supported formats/schemas (JSON, nested parquet,
     duckdb v2, remote via FS), error messages/partial skips, settings exposure, async/
     cancellation in UI (if `pkg/ui` supports background tasks; otherwise accepted
     block), update Ask allowlist to only parser-supported read-only statements, expose
     new statements/EXPLAIN ANALYZE, improve summarize; keep one-binary packaging and
     cross-target CI.
   Exit gate: CLI/dot-command snapshot tests, settings matrix tests, secrets/logging tests,
   bux backend/UI tests, cross-platform CI matrix including tests on macOS.

### 8.3 Suggested dependency ordering (compact)

```
Phase 0  Test/CI baseline on DuckDB 2.0.1 (M)                     [first, no deps]
   │
   ├─ Phase 1  Types v3: 128-bit/decimal/bignum, temporal TZ/NS, bit/array/tuple,
   │           enum/schema types, JSON/VARIANT shell (XL, slices 1a–1d)
   │              │
   ├─ Phase 2  Lexer/AST/parser + planner statement & catalog model (schemas/dbs/
   │           sequences/macros/constraints/comments/temp/triggers metadata) (L)
   │              │
   │              ├─ Phase 3  Execution engine v2: vectorized/parallel/streaming/spill/
   │              │            optimizer/recursive/lateral/prepare/profiling (XL)
   │              ├─ Phase 4  Persistent storage v2 + WAL/MVCC/txns/indexes/attach (XL)
   │              │            (starts once catalog model + row format agreed; parallel
   │              │             with Phase 3)
   │              ├─ Phase 5  Formats & IO: CSV/JSON/Parquet full/Arrow/scanners/remote (XL)
   │              │            (read-side slices after Phase 1+2; write/pruning after 3/4)
   │              └─ Phase 6  DML/DDL completeness, triggers, merge, pivot, constraints (L/XL)
   │                           (after 2+3+4; can interleave)
   └─ Phase 7  Settings/CLI/dot-cmds/secrets/logging/timezone-collation/extension registry/
                bux (L/XL; after 2 + relevant 3–6 slices; optional Quack server XL)
```

Hard Blockers / decision gates:

1. **Blood has no native 128-bit/arbitrary-precision integer** → DECIMAL(19–38), BIGNUM,
   UHUGEINT, VARIANT numeric payloads all need manual multi-word arithmetic (or approved
   `pkg/uint`/`pkg/decimal` dependency). This gates Phase 1 and VARIANT/Parquet decimal
   work.
2. **No IANA timezone/calendar/collation implementation in `std`** → TIMESTAMPTZ/TIMETZ,
   AT TIME ZONE, TIMESTAMP_NS variants display/casts, `COLLATE`, ICU extension parity need
   bundled tzdata + calendar/collation implementation (or a vetted Blood package). Gates
   Phase 1b and Phase 7.
3. **No runtime plugin/dlopen in Blood std** → literal DuckDB extension loading/ABI is
   not feasible; must choose statically linked built-in extensions (recommended) or a
   custom C FFI plugin ABI (requires `std.os.Libc`/unsafe FFI, platform work, packaging).
   Gates Phase 5 extension scanners and Phase 7 `INSTALL/LOAD`.
4. **Closures are second-class, ownership is explicit** → streaming/pipeline callbacks,
   parallel worker closures and async continuations need named functions/enums/owned
   structs; `Shared` is linear (release discipline). Design Phase 3's pipeline/task model
   around this from day one.
5. **No native GC and whole-file/whole-column materialization in current code** → any
   spilling/memory-manager/large-format work needs an owned buffer/arena design and a
   nested-column layout; Phase 3/4/5 must not assume the current `Vec<Value>` per cell
   scales to VARIANT/large datasets.
6. **Toolchain/packaging constraints**: pre-alpha Blood compiler pinned to 0.0.19/0.0.21
   deps, Linux x86-64-v3 requirement, macOS 15+ arm64, Windows experimental, WASM
   single-threaded; `bux` single binary with wgpu-native UI and unsigned artifacts.
   Adding Rust/C libraries (ICU, Arrow, compression) conflicts with the one-static-binary
   goal and cross-target CI; prefer Blood std/packages and track binary size/cross-build
   early.
7. **DuckDB 2.0 storage format break**: default `.duckdb` v2 (header version 999) is not
   readable by the current old-format reader; old-version compatibility is only available
   by explicitly attaching with `STORAGE_VERSION 'v1.5.0'`. Phase 0 must add fixtures for
   both; Phase 4 must build the v2 reader/writer from the 2.0 format spec (independent of
   the old `docs/duckdb-interop.md` v64–68 spec).

### 8.4 Recommended scope cuts / notes for the parent

- Explicitly out-of-2.0.1-parity: roles/users/GRANT/REVOKE (2.0.1 rejects them);
  motherduck/cloud/Ui-extension/Swift/Java/R/Python bindings unless required by product;
  community extension ABI; full spatial/FTS/VSS first pass.
- `JSON` is extension-provided in 2.0 (`json` loaded by default); implement as either core
  or built-in extension, but type/casts/read_json must be visible by default for parity.
- Treat `CREATE MACRO` and table macros as part of the macro/function catalog lane; the
  engine needs catalog entries + expansion/execution, not just parser.
- Keep `EXPLAIN` plan output deterministic for golden tests; 2.0's `EXPLAIN ANALYZE`
  output includes timings and differs run-to-run—compare structure/operator names, not
  raw times.
- For Phase 0 goldens, remember DuckDB 2.0 changed parser error text/locations (PEG
  parser) and lambda handling; update harness comparisons accordingly instead of chasing
  old 1.4 error strings.
