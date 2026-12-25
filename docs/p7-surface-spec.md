# P7 — DML/DDL & SQL-surface specification (DuckDB 2.0.1 parity)

Status: **spec + probe ledger, 2026-12-25**. Read-only lane: only this file is written;
no commit/push. Extends `docs/p7-dml-sql-design.md` (P7-01..P7-36) and
`docs/audits/duckdb-2.0-missing-engine.md` §1 with probe evidence at current tree.

- Oracle: DuckDB **2.0.1** via `/home/garrett/.venvs/duckdb-2.0/bin/python`
  (`duckdb.__version__ == "2.0.1"`).
- Buckdb: repo-root `/home/garrett/workspace/buckdb/bloodduck-bin --csv -c SQL`
  (built binary; HEAD `4c669e1`).
- Probe scripts/outputs: `/home/garrett/.hermes/cache/scratch/p7probe/`
  (`cases.py`, `run.py`, `probe2.py`, `o3.py..o7.py`, `run3.py..run7.py`;
  `results.json`, `oracle2.txt..oracle7.txt`, `buck3.txt..buck7.txt`).
  Every "2.0.1" claim below is a direct oracle run; every "buckdb" claim is a
  direct CLI run unless marked code-read.
- Probe snapshot caveat: at probe time `git status` had in-flight uncommitted W7/P6
  edits (`exec/exec.blood`, `planner/bind.blood`, `storage/parquet_*.blood`,
  `tests/cases_w7.py`, untracked `functions/w7_tables.blood`). The binary predates
  that W7 work (e.g. `duckdb_tables()` is still absent from the binary). Re-probe
  the binary after W7 lands; W7 owns the SHOW/PRAGMA/`duckdb_*` metadata slice.

Status codes used in the tables (current buckdb):

- **OK** parse+bind+exec, output matches the oracle probe; **PART** subset works.
- **X** executes but result/error differs from oracle (divergence quoted).
- **P** parser error (parse-only stage; message quoted).
- **B** parse succeeds, binder rejects with explicit NotImplemented (message quoted);
  **B0** = generic `Not implemented Error: this statement is not implemented yet`.
- **M** missing function/table-function/catalog object (Catalog Error quoted).
- Sizes: **S** ≤1 day, **M** days, **L** 1–2 weeks, **XL** multi-week.

---

## 1. Current state (verified against the binary)

P2's parser/AST has landed most of the grammar: `parser/ast.blood::Stmt` already has
variants for CreateTable/CreateTableAs/Insert/InsertSelect/Update/Delete/Truncate/
AlterTable/CreateView/CreateType/Copy/Drop/CreateSchema/CreateSequence/AlterSequence/
CreateIndex/CreateMacro/CreateSecret/CreateTrigger/Set/Reset/Show/Pragma/Call/Explain/
Transaction/Checkpoint/Vacuum/Analyze/Load/Install/Attach/Detach/Use/ExportDatabase/
ImportDatabase/Comment/Prepare/Execute/Deallocate/Merge/Pivot/Stub. `parser/parse_stmt.blood:7`
dispatches them all; `parse_from_first`, `parse_query_tail`, star modifiers,
`COLUMNS(...)`, `lambda`, slices/comprehensions and named args are parsed.

`planner/bind.blood` is therefore the current wall: `plan_stmt_raw` has explicit
NotImplemented guards for every P7 form (lines 65–348), plus `bind_select` guards for
GROUP BY ALL / WINDOW / DISTINCT ON / star modifiers (2462–2465) and `bind_table_ref`
guards for LATERAL/ASOF/POSITIONAL (1852–1992). `planner/plan.blood` is still the old
contract: `Statement` has only Query/CreateTable/CreateTableAs/DropTable/Insert/Update/
Delete/Truncate/AlterTable/CreateView/DropView/CreateType/Copy; `Node` has Scan/ScanFile/
TableFunction/Values/Filter/Project/Unnest/Aggregate/Join/Order/Limit/Distinct/SetOp/
Window/Empty; `JoinKind` has Inner/Left/Right/Full/Cross/Semi/Anti; `Limit` has
`limit: Option<Expr>` only; `ExprKind` has no Param/Lambda/Slice/ListComprehension/
NamedArg/Default/AnyAll/Collate. It has no Merge/OnConflict/From/Using/Sample/Pivot/
Trigger/Macro/Sequence plan nodes.

`exec/exec.blood` executes Insert/Update/Delete/Truncate/AlterTable(Add/Drop/Rename)/
CreateTable/CTAS/Drop/CreateView/Copy; it has no constraints, sequences, triggers,
macros, MERGE, ON CONFLICT, UPDATE FROM/USING, recursive CTE, sampling or PIVOT.
`Truncate` returns `.Done` (oracle returns a `Count n` row). `AlterTable.AddColumn`
backfills the default into existing rows but does not persist it for future inserts
(probe: existing row gets 3, later insert gets NULL). `ORDER BY ALL` parses but is
silently ignored by the binder.

Already working and to be regression-tested (not P7 gaps): INSERT/UPDATE/DELETE
RETURNING; `SET (a,b)`? **no** (binder guard); SEMI/ANTI joins; FROM-first
(`FROM t`, `FROM t WHERE ...`, `FROM t SELECT ... GROUP BY ...`, `FROM t ... UNION ALL`);
FETCH FIRST `n ROWS ONLY`; `LIMIT ALL`; materialized/not-materialized CTE hints
(accepted, no materialization difference); `FROM range(3) WITH ORDINALITY`;
IS DISTINCT FROM, IS NULL/ISNULL, IS TRUE/FALSE/UNKNOWN (rewrites), SIMILAR TO, GLOB,
`~`, `!~`, bitwise ops, AT TIME ZONE (rewrite), tuple comparison, ordered aggregates
(`string_agg(a, ',' ORDER BY a)` returns `a,b`), aggregate DISTINCT/FILTER, GROUPING
SETS/ROLLUP/CUBE, QUALIFY with windows, `CREATE OR REPLACE VIEW`, `CREATE VIEW` plain,
`CREATE TABLE` plain, CTAS basic, `COPY (query) TO` basic, `DROP TABLE/VIEW`.

---

## 2. Statement / DDL inventory (audit §1.1 + P7 list)

| Form | 2.0.1 probe evidence (probed) | buckdb @4c669e1 (probed) | ID | Size |
|---|---|---|---|---|
| SELECT/VALUES/set ops/WITH | recursive CTE `(1,2,3)`; `AS MATERIALIZED`/`NOT MATERIALIZED` accepted; DML CTE returns rows; `UNION [ALL] BY NAME` only (`EXCEPT BY NAME` → P `Invalid combination of EXCEPT and BY NAME`; `INTERSECT BY NAME` → P near `BY`) | base OK; recursive self-ref **B** `recursive CTE "r" is not implemented`; non-recursive body under RECURSIVE flag OK; MATERIALIZED hints accepted; DML CTE body **P** near `delete`/`insert`/`update` (expected `select`); UNION BY NAME **B**; EXCEPT/INTERSECT BY NAME parsed (B) though oracle parse-rejects | P7-09/10/11/24 | L |
| INSERT VALUES/SELECT/column list/RETURNING | all work; `INSERT OR REPLACE` delete+insert; `RETURNING` rows per inserted row | OK (probed INSERT/UPDATE/DELETE RETURNING incl. expressions and `*`) | P7-07 | S |
| INSERT BY NAME | only with SELECT source; error if explicit column list (`INSERT BY NAME cannot be combined with an explicit column list`); `INSERT INTO t VALUES (1)` with BY NAME → `INSERT BY NAME can only be used when inserting from a SELECT statement` | parse OK; **B** `INSERT BY NAME is not implemented yet` | P7-06 | S |
| INSERT ... DEFAULT VALUES / `VALUES (DEFAULT)` | `INSERT INTO t DEFAULT VALUES` → `(5,None)`; `VALUES (DEFAULT,1)` → `(7,1)`; DEFAULT expr resolved per column | **B** `INSERT ... DEFAULT VALUES is not implemented yet`; `(DEFAULT)` blocked earlier by CREATE TABLE default guard | P7-05 | S |
| INSERT ... ON CONFLICT / OR REPLACE / OR IGNORE | `ON CONFLICT (a) DO NOTHING/DO UPDATE`, `DO UPDATE ... WHERE`, `excluded`, qualified target; `OR REPLACE/IGNORE`; skipped rows omitted from RETURNING. No constraint → B `The specified columns as conflict target are not referenced by a UNIQUE/PRIMARY KEY CONSTRAINT or INDEX`; bare OR REPLACE no PK → B `There are no UNIQUE/PRIMARY KEY constraints that refer to this table, specify ON CONFLICT columns manually`; target WHERE after columns → B `ON CONFLICT WHERE clause is only supported in DO UPDATE SET ... WHERE ...`; OR REPLACE subset column list preserves omitted existing columns; DO UPDATE SET/WHERE reject subqueries (`DO UPDATE SET clause cannot contain a subquery`); table named `excluded` → B ambiguous reference | **OK (landed P7-B)** — targeted/bare DO NOTHING/DO UPDATE, WHERE, excluded, OR REPLACE/IGNORE, composite/multi-key, NULL unique keys, constraint metadata via sentinel enum; OR REPLACE omitted columns preserved; pre-statement snapshot conflict probes; duplicate-key errors are `Constraint Error`; RETURNING evaluated before commit; missing target/SET columns append `Did you mean:`; user quoted `"\x1fbd:constraints"` type does not collide | P7-04 | M |
| UPDATE single SET/WHERE/RETURNING | works; Count row = matched rows; constraints enforced on UPDATE (NOT NULL/CHECK/UNIQUE/FK texts §4) | OK; Count row probed | P7-13 | S |
| UPDATE ... FROM / tuple SET | `UPDATE t SET b=s.b FROM s WHERE t.a=s.a`; RETURNING emits every joined row (`(1,10),(1,11),(2,20)`), final table first match (`(1,10),(2,20)`); `SET (a,b)=(10,20)` works; `SET (a,b)=(SELECT 1,2)` → B `Subquery returns 2 columns - expected 1`; aliased target `UPDATE t x ... FROM s` works | parse OK; **B** `UPDATE ... FROM is not implemented yet`; tuple SET **B** `UPDATE SET (a, b) = (...) tuple assignment is not implemented yet` | P7-01 | M |
| DELETE ... USING | `DELETE FROM t x USING s WHERE x.a=s.a RETURNING *` works; Count row = deleted; FK child restrict applies | parse OK; **B** `DELETE ... USING is not implemented yet` | P7-02 | S/M |
| TRUNCATE [TABLE] | returns `Count` row = row count (probed 3); `TRUNCATE t, u` → P near `,`; `TRUNCATE ... CASCADE` → NotImplemented `TRUNCATE ... CASCADE is not implemented`; `TRUNCATE ... RESTRICT` similar | `TRUNCATE [TABLE] t` OK but returns `.Done`; multi-table **P** near `,` (matches oracle P); CASCADE **B** `TRUNCATE ... CASCADE/RESTRICT is not implemented yet` | P7-35 | S |
| MERGE INTO | `USING s ON ... WHEN MATCHED [AND cond] THEN UPDATE SET .../DELETE`, `WHEN NOT MATCHED THEN INSERT [VALUES (...) or SELECT ...]`, `WHEN NOT MATCHED BY SOURCE THEN DELETE/UPDATE`; `RETURNING merge_action` ∈ UPDATE/INSERT/DELETE; `RETURNING *` = target cols only; Count row = actions; duplicate source match **no error** (both actions in RETURNING, target first match: b=10); `USING (SELECT ...) s` works; missing target col? no-op | simple clauses parse → **B0**; `WHEN MATCHED AND` → **P** near `and` expected `then`; `INSERT VALUES (...)` in MERGE → **P** near `(` expected `values`; `MERGE ... RETURNING` parse OK then B0 | P7-03/07 | L |
| CREATE TABLE (plain + constraints/defaults/generated) | column DEFAULT/NOT NULL/CHECK/PK/UNIQUE/REFERENCES/GENERATED ALWAYS AS (...) VIRTUAL; `GENERATED ALWAYS AS (a*2)` without VIRTUAL defaults to virtual; STORED → Invalid Input `Can not create a STORED generated column!`; identity → P near IDENTITY; `CREATE OR REPLACE TABLE` works; TEMP works; `CREATE TABLE ... PRIMARY KEY(a)` table constraints; `FOREIGN KEY ... ON DELETE CASCADE/SET NULL/SET DEFAULT` → P `FOREIGN KEY constraints cannot use CASCADE, SET NULL or SET DEFAULT`; NO ACTION/RESTRICT accepted | plain OK; any column default/not-null/check/pk/unique/fk/generated → **B** `CREATE TABLE column constraints, defaults and generated columns are not implemented yet`; table constraints → **B** `CREATE TABLE constraints are not implemented yet`; OR REPLACE TABLE **B**; TEMP **B**; `ON DELETE CASCADE` parsed (constraint guard fires first), `ON DELETE NO ACTION` → **P** near `action` | P7-13 | M/L |
| CREATE TABLE AS (CTAS) | `AS query`; `WITH NO DATA` → schema-only 0 rows; `(x,y) AS` renames; `(x INT, y INT)` → P near `AS`; OR REPLACE works | basic OK; `WITH NO DATA` **B** `CREATE TABLE ... WITH NO DATA is not implemented yet`; column list **B** `CTAS column name lists are not implemented yet`; typed list **P** near `int` expected `)` | P7-34/46 | S |
| CREATE/DROP VIEW | `CREATE VIEW v(x) AS ...`; `CREATE [OR REPLACE] VIEW`; `SECURE`; `CREATE RECURSIVE VIEW v(n) AS ...` executes (`1,2,3`), requires column list (`CREATE RECURSIVE VIEW requires a column list`); `ALTER VIEW v RENAME TO w` works; DROP leaves dependent views usable? (drop view with dependent view succeeds) | plain + OR REPLACE OK; column list **B** `CREATE VIEW column lists are not implemented yet`; SECURE **P** near `secure`; RECURSIVE **P** near `recursive`; `ALTER VIEW` parsed to Stub → **B0**; DROP VIEW OK | P7-14/47 | M |
| CREATE/DROP TYPE | `CREATE TYPE mood AS ENUM ('a')`; `AS STRUCT(...)`, `AS UNION(...)`, `AS ENUM (SELECT ...)`; `DROP TYPE` blocked by Dependency Error if a column uses it (unless CASCADE); OR REPLACE type rejected (audit; unverified) | enum create path exists in binder (not probed end-to-end); `AS STRUCT/UNION/query` **B** `CREATE TYPE ... AS STRUCT/UNION/query is not implemented yet`; `DROP TYPE` **B** `this DROP kind is not implemented yet` | P1/P2 | M/L |
| ALTER TABLE | actions probed: ADD/DROP/RENAME COLUMN, ALTER COLUMN TYPE ... USING, SET/DROP DEFAULT, SET/DROP NOT NULL, ADD PRIMARY KEY (validates, duplicates → Constraint Error `Data contains duplicates on indexed column(s)`), ADD UNIQUE, ADD CHECK → NotImplemented `No support for adding CHECK constraints with ALTER TABLE`, ADD FOREIGN KEY → NotImplemented `No support for adding FOREIGN_KEY constraints with ALTER TABLE`, DROP CONSTRAINT → `No support for that ALTER TABLE option yet!`, ADD generated → P `Adding generated columns after table creation is not supported yet`, DROP COLUMN CASCADE works | ADD/DROP/RENAME COLUMN & RENAME TO **OK** (DROP COLUMN CASCADE accepted; ADD COLUMN DEFAULT backfills only, not persisted); ALTER COLUMN **B** `ALTER COLUMN is not implemented yet`; ADD/DROP CONSTRAINT **B** `ALTER TABLE ADD/DROP CONSTRAINT is not implemented yet`; ADD COLUMN NOT NULL **P** `Adding columns with constraints not yet supported`; ADD COLUMN generated **P** near `generated` | P7-14 | M |
| DROP TABLE/VIEW (+ CASCADE/RESTRICT/deps) | `DROP TABLE t` **succeeds with a dependent view** (leaves broken view; probe `DROP TABLE t; SELECT * FROM v` → Catalog Error table t not found); `DROP VIEW v` succeeds with dependent v2; `DROP TABLE t CASCADE` succeeds; `DROP SCHEMA s` with table → Dependency Error; `DROP TYPE mood` with column → Dependency Error; `DROP SEQUENCE s` referenced by DEFAULT → Dependency Error; `DROP INDEX i` works; `DROP CONSTRAINT` NotImplemented | DROP TABLE/VIEW OK (same permissive drop); path matches oracle for broken views; CASCADE/RESTRICT **B** `DROP ... CASCADE/RESTRICT is not implemented yet`; `DROP TYPE/SCHEMA/SEQ/MACRO/INDEX/TRIGGER` **B** `this DROP kind is not implemented yet` (SCHEMA via B0); multi-name **B** | P7-15 | S/M |
| CREATE/DROP SCHEMA | `CREATE SCHEMA [IF NOT EXISTS] s`; dependency errors on drop without CASCADE; CASCADE drops contents | parse OK; **B0** | P7-15 | M (P2 CT-01) |
| CREATE/ALTER/DROP SEQUENCE; nextval/currval/setval | `CREATE SEQUENCE s START 5 INCREMENT 2`; `nextval` 5,7; `currval` before nextval → Sequence Error `currval: sequence is not yet defined in this session`; `setval('s',100)` out of bounds → `setval: value 100 is out of bounds for sequence "s" (1..3)`; CYCLE wraps (`1,2,1`); no-cycle → `nextval: reached maximum value of sequence "s" (2)`; min → `... reached minimum value ... (1)`; `setval(..., false)` next nextval = val; unknown → Catalog Error `Sequence with name nope does not exist!`; `ALTER SEQUENCE ... RESTART` → **P** near `RESTART`; `duckdb_sequences()` 17 cols | `CREATE/ALTER SEQUENCE` parse OK → **B0**; `DROP SEQUENCE` B kind; `nextval/currval/setval` functions are registered and reach catalog, but no sequence metadata → **M** `Catalog Error: Sequence with name s does not exist!`; `DEFAULT nextval` blocked by CREATE TABLE default guard | P7-12/45 | M |
| CREATE/DROP INDEX | `CREATE [UNIQUE] INDEX ... ON t(cols)`; DROP INDEX; `REINDEX` not a statement; dependencies (`DROP TABLE` cascade handles) | CREATE INDEX parse OK → **B0**; DROP INDEX kind **B** | P7 defer (P2/P5) | M metadata / L ART |
| CREATE/DROP MACRO | scalar `CREATE MACRO add(a,b) AS a+b`; defaults `f(x, y := 2) AS x+y`; table macro `CREATE MACRO tm(x) AS TABLE SELECT x AS a`; `CREATE OR REPLACE MACRO`; `DROP MACRO f`; `DROP MACRO TABLE tm`; appears in `duckdb_functions()` | parse OK → **B0**; `DROP MACRO` kind **B** | P7-38 | M |
| CREATE/DROP TRIGGER | `CREATE [OR REPLACE] TRIGGER tr AFTER INSERT ON t FOR EACH ROW INSERT INTO log SELECT NEW.a` works/fires; `AFTER DELETE ... FOR EACH ROW` with OLD works; `BEFORE ... FOR EACH ROW` → NotImplemented `BEFORE FOR EACH ROW triggers are not yet supported`; UPDATE row → `UPDATE FOR EACH ROW triggers are not yet supported`; `FOR EACH STATEMENT` works, with `REFERENCING NEW TABLE AS n`; single event only (INSERT OR DELETE → P near `OR`); body single DML statement (SELECT body → P; BEGIN...END → P); duplicate name → Catalog Error `Trigger with name "tr" already exists!`; IF NOT EXISTS / OR REPLACE work; `DROP TRIGGER` **P** near name; `duckdb_triggers()` exists | CREATE TRIGGER parse OK → **B0**; `DROP TRIGGER` parse (DropKind.Trigger) → **B** kind; no `duckdb_triggers()` | P7-37 | L |
| CREATE/DROP SECRET | `CREATE SECRET s (TYPE S3, KEY_ID 'a', SECRET 'b')`; named/persistent; `duckdb_secrets()` | parse OK → **B0** | P8 | M/L |
| ATTACH/DETACH/CONNECT/USE | ATTACH/DETACH/USE statements; CONNECT (Quack/PG/MySQL); `SHOW DATABASES`/`SHOW SCHEMAS` | parse OK → **B0** (`CONNECT/DISCONNECT` Stub) | P5/P8 | XL/M |
| COPY TO | `COPY (query) TO path`; `COPY table TO path`; csv/parquet/json; many options; `FORMAT csv, HEADER true` probed | basic `COPY (query/table) TO` csv/parquet/header OK; other options P/B (P6) | P6 | L |
| COPY FROM | full table/file load csv/parquet | **P** `COPY ... FROM is not supported` | P6 | L/XL |
| EXPORT/IMPORT DATABASE | `EXPORT DATABASE dir`; `IMPORT DATABASE dir` | parse OK → **B0** | P6 | M/L |
| SET/RESET/SET VARIABLE/`$var` | `SET key=value`, `RESET key`, `SET VARIABLE x=5`, `getvariable('x')`, `SHOW VARIABLES`; `RESET ALL` parse error | parse OK → **B0** | P8 | M |
| EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON | `EXPLAIN` → 2 cols `explain_key, explain_value`, key `physical_plan`; `EXPLAIN ANALYZE` → `analyzed_plan` (Summary timings); `EXPLAIN (FORMAT JSON)` → `physical_plan`; `EXPLAIN (ANALYZE, FORMAT JSON)` → `analyzed_plan` with full JSON; `EXPLAIN INSERT` works; `EXPLAIN ... FORMAT JSON` (no parens) → P near JSON | parse OK → **B0** (bux renderer only) | P7-25 | M |
| DESCRIBE / SUMMARIZE | `DESCRIBE t / DESCRIBE SELECT` → 6 cols `column_name,column_type,null,key,default,extra`; `DESCRIBE` of view/expr works; `SUMMARIZE` → 12 cols `column_name,column_type,min,max,approx_unique,avg,std,q25,q50,q75,count,null_percentage`; empty table → NULL stats, count 0; `DESCRIBE (EXPLAIN ...)` P | **P** near `describe` / `summarize` (expected `select`); no AST variant | P7-25/26 | S/M |
| SHOW / CALL / PRAGMA | `SHOW TABLES` (`name` only, tables+views); `SHOW ALL TABLES` 6 cols `database,schema,name,column_names,column_types,temporary`; `SHOW SCHEMAS` 3 cols; `SHOW DATABASES`; `SHOW threads`; `CALL pragma_version()`; `PRAGMA table_info('t')` 6 cols | SHOW/CALL/PRAGMA parse OK → **B0** in binary; W7 uncommitted work adds SHOW TABLES/DATABASES/SCHEMAS + `pragma_version/table_info` (see §7 note) | P2 S5c / W7 | S/M |
| BEGIN/COMMIT/ROLLBACK/START TRANSACTION | txn works; error inside txn aborts all later statements with `TransactionContext Error: Current transaction is aborted (please ROLLBACK)`; DDL rollback; OIDs not reused; SAVEPOINT P | parse OK → **B0** | P7-08 (P2 S5d owns undo) | M |
| PREPARE/EXECUTE/DEALLOCATE | `PREPARE p AS SELECT $1+1`; `EXECUTE p(42)`; `?` and `$1` work; named `$x` + `EXECUTE p(x := 4)` works; same name redeclared overwrites; `DEALLOCATE p` then execute → B `Prepared statement "p" does not exist`; missing param → Invalid Input `Values were not provided for the following parameters: 1`; extra param → `Parameter argument/count mismatch, identifiers of the excess parameters: 2`; typed `PREPARE p(INT) AS` → NotImplemented `TypeList for prepared statement has not been implemented.` (CLI too); `DEALLOCATE ALL` → P near ALL; `duckdb_prepared_statements()` 4 cols | PREPARE/EXECUTE/DEALLOCATE parse OK → **B0**; `$1`/`?` → **B** `prepared statement parameters are not implemented yet`; `EXECUTE p(x := 4)` → **P** near `:=` | P7-28 | M |
| CHECKPOINT / VACUUM / ANALYZE | accepted; `FORCE CHECKPOINT`; ANALYZE | parse OK → **B0** | P3/P5 | L |
| LOAD / INSTALL / FORCE INSTALL | LOAD/INSTALL extensions; autoinstall/autoload settings | parse OK → **B0** | P8 | XL |
| PIVOT / UNPIVOT (statement + table ref) | `PIVOT sales ON yr USING sum(amt)`; `GROUP BY grp`/`ORDER BY grp` work; `FROM sales PIVOT (sum(amt) FOR yr IN (2020,2021))`; no-IN form scans distinct (`PIVOT ... USING` gives cols 2020,2021); multi-agg cols `2020_sum(amt), 2020_count_star()`; `PIVOT ... ORDER BY yr` → B (yr consumed by pivot); `FROM t UNPIVOT (v FOR k IN (a,b))`; `UNPIVOT t ON a,b [INTO NAME k VALUE v]` (defaults k/v); names only included non-null; `pivot()`/`pivot_wider()` table functions do not exist (P error) | statement parse OK → **B0**; table-ref forms **P** near `(`/`for`; default UNPIVOT names not executed | P7-21 | L |
| ALTER VIEW / ALTER DATABASE | `ALTER VIEW v RENAME TO w` works; ALTER DATABASE set alias; `ALTER TABLE` list in §4 | `ALTER VIEW` parse → Stub **B0**; `ALTER DATABASE` Stub **B0** | P7-47 / P8 | M |
| COMMENT ON | `COMMENT ON TABLE t IS '...'`, `COMMENT ON COLUMN t.a IS '...'`; metadata in `duckdb_tables`/`duckdb_columns` | parse OK → **B0** | P2 S5c | M |
| CREATE ROLE/USER/GRANT/REVOKE; CREATE COLLATION | **not in 2.0.1** (parse errors) | n/a | — | — |

---

## 3. Grammar / expression inventory (audit §1.2 + P7 list)

| Form | 2.0.1 (probed) | buckdb @4c669e1 | ID | Size |
|---|---|---|---|---|
| `WITH RECURSIVE` | works; anchor UNION [ALL] recursive; correlated graph walk works; `UNION` cycle dedups and terminates; multiple cols; `WITH RECURSIVE r(n) AS (SELECT 1)` (no self-ref) works; no depth guard found | flag parses; no self-ref OK; self-ref **B** `recursive CTE "r" is not implemented` | P7-10 | L |
| `AS MATERIALIZED / NOT MATERIALIZED` | accepted on CTE; `MATERIALIZED` should eval once (observable only via side effects/perf; no direct oracle probe) | accepted; **PART** treated as inline | P7-11 | S/M |
| data-modifying CTE | `WITH d AS (DELETE ... RETURNING a) SELECT * FROM d`; INSERT/UPDATE bodies; `WITH c AS (SELECT ...) INSERT INTO ...`; COPY-in-CTE not probed | body **P** near `delete`/`insert`/`update` expected `select` | P7-09 | L |
| `LATERAL` | `FROM range(3) r, LATERAL (SELECT r.range AS x) s`; `LATERAL range(r.range)`; `LEFT JOIN LATERAL range(r.range) t(x) ON true` null-pads; LATERAL in subquery; LATERAL with VALUES | parse OK; **B** `LATERAL subqueries are not implemented yet`; **B** `LATERAL table functions are not implemented yet` | P7-53 | L |
| `ASOF JOIN` (+ LEFT) | `ON b.t <= a.t`; LEFT null-pads; `ON a.t > b.t` works; missing inequality → B `Missing ASOF JOIN inequality`; `ASOF JOIN ... USING (t)` returns 0 rows; multiple conditions allowed; ASOF SEMI accepted | parse OK; **B** `ASOF joins are not implemented yet` (no inequality validation) | P7-18 | M/L |
| `POSITIONAL JOIN` | zips by row index, NULL-pads to longest; multi-col left; `POSITIONAL SEMI` P | parse OK; **B** `POSITIONAL joins are not implemented yet` | P7-17 | S/M |
| `SEMI` / `ANTI` JOIN | `a SEMI JOIN b USING (x)` → only `2`; ANTI → `1` | **OK** (probed same rows); add regression | P7-16 | S |
| `NEAREST` JOIN | **not a 2.0.1 feature**: `a NEAREST JOIN b ON ...` misparses, B `Referenced table "a" not found! Candidate tables: "b"` | same B error class; do not implement; drop audit claim | P7-19 | — |
| `TABLESAMPLE` / `USING SAMPLE` | `TABLESAMPLE 10 ROWS`; `TABLESAMPLE BERNOULLI(50 PERCENT)`; `TABLESAMPLE SYSTEM(10 PERCENT)`; `TABLESAMPLE reservoir(3 ROWS)`? (works via `TABLESAMPLE RESERVOIR(10 ROWS)`); `USING SAMPLE 10 ROWS`; `USING SAMPLE reservoir(10 ROWS) REPEATABLE (7)` works; `USING SAMPLE 3 ROWS REPEATABLE (42)` → P near REPEATABLE; `USING SAMPLE BERNOULLI(10)` → P/B `Sample method Bernoulli cannot be used with a discrete sample count...` (bare number = rows); `TABLESAMPLE 50%` on `range(10)` returns 10 (SYSTEM block granularity); `USING SAMPLE 10 PERCENT` on `range(100)` returned 0; `REPEATABLE` only after reservoir; sampling on CTE works | **P** near `tablesample` / `using` / `bernoulli` | P7-20 | M |
| star `EXCLUDE/REPLACE/RENAME` | `SELECT * EXCLUDE (b,c)`; `* REPLACE (a+1 AS a, b+1 AS b)`; `* RENAME (a AS x)`; `t.* EXCLUDE`; `* EXCLUDE (COLUMNS('^a'))` → P near `(` (not supported); `COLUMNS(*) + 1` works | parse OK; **B** `star EXCLUDE/REPLACE/RENAME modifiers are not implemented yet` | P7-33 | S |
| `COLUMNS(*)` / `COLUMNS('regex')` | expands columns; `COLUMNS(['a'])` works; `COLUMNS('^a')` matches a1,ab; `COLUMNS(*) + 1`; `sum(COLUMNS(*))`; `t.COLUMNS(*)` → M scalar `columns`; `COLUMNS(a)` → B `COLUMNS expression can only contain lambda parameters` | `COLUMNS('a.*')` parse OK → **B** `COLUMNS(*) is not implemented yet`; `COLUMNS(*) + 1` **P** near `+` | P7-33 | S |
| `GROUP BY ALL` | expands to non-aggregate projection exprs; aliases; `HAVING`; `GROUP BY ALL` with only aggregate → one group; alias dup | parse OK; **B** `GROUP BY ALL is not implemented yet` | P7-30 | S |
| `ORDER BY ALL` | orders by all output columns left-to-right; `ASC/DESC`; aliases work (`SELECT a AS x, b+1 AS y ORDER BY ALL` → (1,3),(2,2)) | parse OK; **X** silently ignored (no sort; DESC not applied) | P7-44 | S |
| `FETCH FIRST / LIMIT % / LIMIT ALL / OFFSET` | `FETCH FIRST 2 ROWS ONLY`; `FETCH NEXT 2 ROWS ONLY`; `LIMIT 50%` = **floor** of n*rows/100 (5 rows 50% → 2; 10% of 5 → 0; 15% of 10 → 1; 99% of 10 → 9; 25.5% of 10 → 2; 50% of 3 → 1; 100% → all); `LIMIT 50 PERCENT OFFSET 1`; `LIMIT ALL`; `OFFSET`; `LIMIT (10) PERCENT` → P near PERCENT; `FETCH FIRST 1 ROWS WITH TIES` → P near WITH | FETCH ONLY **OK**; LIMIT ALL **OK**; `LIMIT ... PERCENT` **B** `LIMIT ... PERCENT is not implemented yet`; `FETCH ... WITH TIES` **B** `FETCH FIRST ... WITH TIES is not implemented yet` (oracle rejects at parse); `LIMIT ALL OFFSET`/`FETCH WITH TIES` class differs | P7-23 | S |
| `FROM`-first | `FROM t`; `FROM t WHERE a>1`; `FROM t SELECT * WHERE ...`; `FROM t SELECT a,sum(a) GROUP BY a`; `FROM (VALUES ...) t(a,b)`; `FROM v`; `FROM t SELECT ... UNION ALL`; `FROM t WHERE a=1 SELECT a` → P near SELECT (WHERE must precede a SELECT-less projection or follow SELECT) | **OK** (probed FROM t / WHERE / SELECT / GROUP BY / ORDER BY / DISTINCT / UNION ALL) | P7-22 | S |
| replacement scans | `SELECT * FROM '/tmp/x.csv'` works (csv/parquet/json auto-installed in oracle); missing file → IO Error no files found | **M** `Catalog Error: Table with name /tmp/p7probe.csv does not exist` | P7-48 | M |
| `query('SQL')` / `query_table('t')` | `query('SELECT 1 AS x')` → 1; nested `query(...)`; `query_table('t')`, `query_table('main.t')`; missing table → Catalog Error `Table with name nope does not exist!`; bad SQL inside query → binder error at bind time | **M** `Catalog Error: Table Function with name query does not exist` / `query_table` | P7-29 | S/M |
| table-fn options/named args | `read_csv('f', header=true)` works; `read_csv(..., header=false)` cols column0/column1; `read_csv_auto('f')`; unknown named param → B `Invalid named parameter "start" for function range`; `range(start := 0, stop := 3)` → B `Invalid named parameter "start" for function range; Function does not accept any named parameters.`; positional-after-named → B `Positional argument ''a'' cannot follow named arguments in function call.`; `substr('abc', start := 1)` → `abc` | parse NamedArg OK; **B** `Table function read_csv requires a single string path argument` (options rejected); `substr('abc', start := 1)` → **X** returns `""` (named arg misbound/silently wrong); generic named args still B `named arguments are not implemented yet` | P7-41 | M |
| `UNION/INTERSECT/EXCEPT BY NAME` | UNION [ALL] BY NAME aligns by name, NULL-fills, ordered union of names; `INTERSECT BY NAME` P near BY; `EXCEPT BY NAME` P `Invalid combination of EXCEPT and BY NAME` | parse OK; **B** `UNION/INTERSECT/EXCEPT BY NAME is not implemented yet` (accepts EXCEPT/INTERSECT, oracle rejects) | P7-24 | S |
| named params / prepared | `?`, `$1`, `$name`; `EXECUTE p(42)`, `EXECUTE p(x := 4)`; missing/extra error texts in §2; typed `PREPARE p(INT)` NotImplemented text; `$var` in SELECT is a parameter (not session variable) | `$1`/`?` parse OK → **B** `prepared statement parameters are not implemented yet`; PREPARE/EXECUTE/DEALLOCATE **B0**; EXECUTE named **P** near `:=` | P7-28 | M |
| lambda | `lambda x: expr`, `lambda x, i: expr`; arrow `x -> x+1` → B `Deprecated lambda arrow (->) detected. Please transition to the new lambda syntax...`; subquery in lambda → B `subqueries in lambda expressions are not supported`; list_transform/list_apply work; `COLUMNS(*)` with lambda error | parser parses `lambda`; `list_transform` **M** `Scalar Function with name list_transform does not exist`; binder `lambda expressions are not implemented yet`; arrow token reaches function lookup | P7-39 | L (P4 W4) |
| list slices / comprehensions | 1-based, **inclusive end** (`[1,2,3][2:3]` → `[2,3]`; `[2:]` → `[2,3]`; `[1,5:2]` → `[1,3,5]`; `[-1]` → 3; `[:-1]` → all (end inclusive)); comprehension `[x*2 FOR x IN [1,2,3] IF x>1]`; struct field `[s.a FOR s IN [...]]`; multi-FOR → P near `,` | parse OK; **B** `list slicing is not implemented yet`; **B** `list comprehensions are not implemented yet` | P7-40 | M (P4 W4) |
| dollar / escape / bit / blob / `U&` literals | `$$hi$$`, `$tag$hi$tag$`; `E'\t'`, `E'\q'` → `q` (unknown escape drops backslash, **no error**); `B'101'` printed `101`; `B'012'` → P `Bit string literal contains a non-binary character '2'`; `X'41'` → `b'A'`; `U&'...'` → binder sees column `U` (not a useful literal form); `0x10`/`0b101` are **not numeric literals** in 2.0.1 (parsed as identifiers `x10`/`b101`, value 0) | dollar OK; `E'...'` OK for valid, **X** error text for bad `E'\q'` (`syntax error (unknown escape sequence)` vs oracle accepts); bitstring **X** bad char → Conversion Error `Invalid character encountered in string -> bit conversion: '2'` vs oracle P; `X'41'` → `from_hex('41')` works; `0x10` same identifier quirk | P7-43 | S/M |
| interval qualifiers | `INTERVAL '1' YEAR`, `INTERVAL '1 day 2 hours'`, `INTERVAL (1+1) DAY`, `INTERVAL 1 YEAR` all work (duckdb rewrites to to_years/to_days/CAST); `INTERVAL '1' YEAR` yields 360 days | **M** `Scalar Function with name interval does not exist` (parser treats as function call) | P7-51 | S/M |
| IS DISTINCT / ISNULL / IS TRUE/FALSE/UNKNOWN / SIMILAR TO / GLOB / regex ops | all probed true; `IS UNKNOWN` rewrites to IS NULL; `~`, `!~`, `~*`, `SIMILAR TO`, `GLOB` | **OK** via rewrites (`is_distinct`, `glob`, `similar_to_escape`, `regexp_matches`) | regression | S |
| `ANY` / `ALL` quantified comparison | `1 = ANY (SELECT 1)`, `1 < ALL (SELECT 2)`, tuple IN `(1,2) IN (SELECT 1,2)` | `= ANY`/ALL **B** `ANY/ALL quantified comparisons are not implemented yet`; tuple IN (subquery) **B** `row-valued IN (subquery) is not implemented` | P7-52 | M |
| `COLLATE` expression | `'a' COLLATE NOCASE = 'A'` true | **P** near `nocase` | P7-52 | M (ICU) |
| `AT TIME ZONE` | `TIMESTAMP '...' AT TIME ZONE 'UTC'` → TIMESTAMPTZ `2020-01-01 00:00:00+00:00` | **OK** (`timezone` rewrite, probed) | P1/P7 | M (TZ) |
| tuple / `ROW(...)` expressions | `(1,2)=(1,2)` true; `ROW(1,2)` returns `(1, 2)`; `ROW(1,2).v1` → B `Cannot extract field 'v1'... not a struct`; tuple IN works | tuple compare **OK**; `ROW` works as struct-ish; `(1,2) IN (SELECT 1,2)` **B** row-valued IN; `ROW(1,2).v1` **X** returns struct_extract | P7-52 | M |
| bitwise ops | `5 & 3`, `1 << 2`, `~1` → 1,4,-2 | **OK** (`bit_and`, `bitshiftleft`, `bit_not` rewrites) | P7-52 | S (regression) |
| ordered aggregates | `string_agg(a, ',' ORDER BY a)` / `WITHIN GROUP`; `ORDER BY` inside aggregate args | **OK** (probed `string_agg('b','a' ORDER BY a)` → `a,b`); `lttb` deferred in W6 | regression | S |
| `WINDOW w AS (...)` / `OVER w` | `WINDOW w AS (ORDER BY a)`; multiple windows; `OVER (w ORDER BY a)`; `OVER (w ROWS UNBOUNDED PRECEDING)`; `window_clause_order` works; `OVER` inline already supported | parse OK; **B** `the WINDOW clause is not implemented yet`; `OVER w` binder **B** `named window references ... not implemented` | P7-32 | S |
| `DISTINCT ON` | first row per key after ORDER BY; multi-key; no ORDER BY returns arbitrary first; `DISTINCT ON (a)` with multi cols | parse OK; **B** `DISTINCT ON is not implemented yet` | P7-31 | M |
| `UNNEST` variants | `unnest(list)` select-list; `FROM unnest([1,2]) [WITH ORDINALITY]` (single arg only); `unnest([1,2],[10,20])` → B `No function matches ... 'unnest(INTEGER[], INTEGER[])`; `unnest(l, recursive := true)` / `max_depth := 2` → B `Invalid named parameter "recursive" for function unnest`; struct arrays work; map input → B `UNNEST requires a single list or array`; `AS u(x,ord)`; `range(3) WITH ORDINALITY` | select-list unnest **OK**; `FROM unnest(...)` **M** `Table Function with name unnest does not exist`; `unnest ... WITH ORDINALITY` fails because table fn missing; `range WITH ORDINALITY` **OK** | P7-29/W7 | S/M |
| aggregate-state API | `to_aggregate_state(5::INTEGER,'sum','INTEGER')` → B `No function matches ...`; `combine(sum(1),sum(2))` → B `Can only "combine" HUGEINT, not AGGREGATE_STATE`; `finalize(list_sum([1,2]))` → B `Can only "finalize" HUGEINT, not AGGREGATE_STATE`; `CREATE AGGREGATE ...` → P near AGGREGATE | **M** `Scalar Function with name combine/finalize/to_aggregate_state does not exist` | P7-42 | M/L (P4 W6) |
| regex / LIKE / ILIKE / GLOB | supported; `SIMILAR TO` rewrites; GLOB; `~` etc. | **OK** pairwise (probed) | regression | S |
| correlated subqueries | scalar/IN/EXISTS correlated; decorrelation; aggregate context | depth-1 scalar/IN/EXISTS; correlated-in-aggregate `NotImplemented` per audit; LATERAL absent | P3/P7 | L |
| `GROUPING SETS/ROLLUP/CUBE`, `QUALIFY` | supported; QUALIFY without window → B `at least one window function must appear in the SELECT column or QUALIFY clause` | grouping sets **OK**; QUALIFY with window **OK**; QUALIFY without window **X** accepted (no binder check) | P7-36 | S |

---

## 4. Probe-backed corrections to the design/audit (supersede earlier text)

1. **NEAREST JOIN is not in 2.0.1.** `a NEAREST JOIN b ON ...` is a misparse + Binder Error
   `Referenced table "a" not found! Candidate tables: "b"`. Do not build P7-19; add a
   regression that buckdb produces the same class of error (or parse error), not a feature.
2. **Dependency enforcement on DROP is table/view-asymmetric.** `DROP TABLE t` and
   `DROP VIEW v` succeed even with dependent views (broken view remains; next use errors);
   `DROP SCHEMA`, `DROP TYPE`, `DROP SEQUENCE` reachable from a table/view do raise
   `Dependency Error: Cannot drop entry "..." because there are entries that depend on it.`
   + `Use DROP...CASCADE to drop all dependents.`; `DROP TABLE t CASCADE` succeeds.
   P7-15 implements only the schema/type/sequence dependency checks + CASCADE; table/view
   drop stays permissive, matching 2.0.1.
3. **LIMIT % rounds down, not up.** Floor of `rows * pct / 100` (5 rows 50% → 2, 5 rows
   10% → 0, 10 rows 15% → 1, 10 rows 99% → 9, 10 rows 25.5% → 2, 3 rows 50% → 1). The
   design doc's "ceil rounding" is wrong.
4. **FETCH FIRST WITH TIES is a parse error in 2.0.1**, not a binder NotImplemented:
   `FETCH FIRST 1 ROWS WITH TIES` → P near `WITH`. Buckdb currently returns B
   `FETCH FIRST ... WITH TIES is not implemented yet`; fix to parse-reject (or keep only if
   harnesses only compare SQLSTATE).
5. **TABLESAMPLE/REPEATABLE grammar**: `REPEATABLE (seed)` is only accepted after
   `USING SAMPLE reservoir(n ROWS)` (e.g. `USING SAMPLE reservoir(10 ROWS) REPEATABLE (7)`);
   `USING SAMPLE 3 ROWS REPEATABLE (42)` is a P error. `TABLESAMPLE 50%` on `range(10)`
   returned all 10 rows (SYSTEM block granularity), not 5; Bernoulli percent samples row-wise.
   `USING SAMPLE` bare integer means ROWS, so `USING SAMPLE BERNOULLI(10)` errors
   `Sample method Bernoulli cannot be used with a discrete sample count...`; use `(10 PERCENT)`.
6. **PIVOT ORDER BY is supported** on non-pivoted GROUP BY keys (`PIVOT sales ON yr USING
   sum(amt) GROUP BY grp ORDER BY grp` works and returns `grp, 2020, 2021`); the earlier
   failure was `ORDER BY yr` where `yr` is consumed. Output naming: one agg → `2020`;
   multiple aggs → `2020_sum(amt)`, `2020_count_star()`; `PIVOT ... ON` with no `IN` scans
   distinct values; table-ref forms `FROM t PIVOT (...)` and `FROM t UNPIVOT (...)` work;
   `pivot()`/`pivot_wider()` do not exist.
7. **MERGE duplicate source matches do not error.** 2.0.1 silently emits one action per
   matched pair in `RETURNING merge_action, *` (`UPDATE,1,10` and `UPDATE,1,11`) and the
   target retains the first match (`b=10`). `RETURNING *` returns target columns only, not
   `merge_action`; `merge_action` must be named. MERGE returns a Count row (#actions);
   `WHEN MATCHED AND cond` is supported; `USING (SELECT ...) s` works.
8. **UPDATE FROM duplicate matches**: final target takes first match in source order
   (`(1,10)` then `(2,20)` from sources `(1,10),(1,11),(2,20)`); RETURNING emits all joined
   rows `(1,10),(1,11),(2,20)`. `SET (a,b)=(SELECT 1,2)` is rejected in 2.0.1 with
   `Subquery returns 2 columns - expected 1` (tuple RHS only from a VALUES/row pair).
9. **Constraint error texts differ from the design doc's guesses**:
   - PK/UNIQUE single key: `Constraint Error: PRIMARY KEY or UNIQUE constraint violation: duplicate key "1"`; composite: `duplicate key "1, 1"`.
   - NOT NULL: `Constraint Error: NOT NULL constraint failed: t.a`.
   - CHECK: `Constraint Error: CHECK constraint failed on table "t" with expression CHECK((a > 0))`.
   - FK child insert: `Violates foreign key constraint because key "k: 9" does not exist in the referenced table`.
   - FK parent delete/update: `Violates foreign key constraint because key "x: 1" is still referenced by a foreign key in a different table. If this is an unexpected constraint violation, please refer to our foreign key limitations ...` (full text needed from oracle; tests should use a regex/prefix).
   - FK actions: `ON DELETE CASCADE / SET NULL / SET DEFAULT` and `ON UPDATE CASCADE` → P `FOREIGN KEY constraints cannot use CASCADE, SET NULL or SET DEFAULT`; `RESTRICT`/`NO ACTION` accepted.
10. **ALTER TABLE specifics**: `ADD COLUMN ... DEFAULT expr` backfills existing rows and
    persists the default (later inserts get 3); `ADD COLUMN ... NOT NULL` works (not a parse
    error); `ADD PRIMARY KEY` validates existing rows, duplicates → Constraint Error
    `Data contains duplicates on indexed column(s)`; `ADD UNIQUE` works; `ADD CHECK` →
    NotImplemented `No support for adding CHECK constraints with ALTER TABLE`; `ADD FOREIGN
    KEY` → NotImplemented `No support for adding FOREIGN_KEY constraints with ALTER TABLE`;
    `DROP CONSTRAINT` → `No support for that ALTER TABLE option yet!`; `ALTER COLUMN TYPE
    ... USING` and `SET/DROP DEFAULT`, `SET/DROP NOT NULL` work; `DROP COLUMN ... CASCADE`
    works; `ALTER COLUMN ADD COLUMN GENERATED` → P `Adding generated columns after table
    creation is not supported yet`.
11. **Generated columns**: `GENERATED ALWAYS AS (expr)` (no VIRTUAL keyword) defaults to
    virtual; `GENERATED ALWAYS AS (expr) STORED` → Invalid Input `Can not create a STORED
    generated column!`; identity columns are parse errors; inserting a generated column
    (explicit list/by-name) → B `Cannot insert into a generated column`; updating it → B
    `Cant update column "b" because it is a generated column!`; selecting returns computed
    values; `INSERT INTO g(a) VALUES (3) RETURNING *` returns `(3,6)`.
12. **Sequences**: `ALTER SEQUENCE ... RESTART [WITH n]` is a P error near `RESTART` in
    2.0.1, despite sources mentioning RESTART; `setval(seq, val, is_called=false)` sets next
    nextval to val; error texts incl. bounds/cycle/currval-before-nextval as §2.
13. **Triggers**: only `CREATE TRIGGER` (no DROP TRIGGER statement in 2.0.1: P near name);
    `AFTER INSERT/DELETE FOR EACH ROW` and `FOR EACH STATEMENT` (with `REFERENCING NEW
    TABLE AS n`) work; `BEFORE`/`UPDATE` row triggers → NotImplemented; single event only;
    trigger body is one DML statement (no BEGIN...END, no SELECT); duplicate name Catalog
    Error; IF NOT EXISTS / OR REPLACE accepted; `duckdb_triggers()` has 15 cols.
14. **Transactions**: after a statement error inside a txn, every following statement fails
    `TransactionContext Error: Current transaction is aborted (please ROLLBACK)` until
    ROLLBACK (probe `BEGIN; SELECT * FROM nosuch; SELECT 1`); `SELECT 1/0` returns `inf`
    (no abort); nested BEGIN error.
15. **Prepared statements**: 2.0.1 CLI also gives `Not implemented Error: TypeList for
    prepared statement has not been implemented.` for `PREPARE p(INT)`; same-name PREPARE
    overwrites; `DEALLOCATE ALL` is a P error; EXECUTE named args use `:=`; missing/extra
    parameter errors as §2; `duckdb_prepared_statements()` has `name, statement,
    parameter_types, result_types`.
16. **Literals**: `0x10`/`0b101` are not numeric literals in 2.0.1 (parsed as identifiers
    `x10`/`b101`, value 0); `E'\q'` is accepted as `q` (no error); `B'012'` is a Parser Error
    `Bit string literal contains a non-binary character '2'`; `B'101'` prints `101`;
    `X'41'` prints `b'A'`; `U&'...'` is not usable (binder sees column `U`); `WITH` list
    slices are 1-based with **inclusive** end, step supported, `[:-1]` returns all;
    comprehension has one `FOR` clause only (multi-FOR is a P error near `,`).
17. **Set-op BY NAME**: only UNION/UNION ALL support BY NAME; `INTERSECT BY NAME` → P near
    `BY`; `EXCEPT BY NAME` → P `Invalid combination of EXCEPT and BY NAME`. Odd row order
    in UNION BY NAME is oracle-defined; use set comparison in tests.
18. **Named arguments**: 2.0.1 supports named args for scalar functions (`substr(..., start
    := 1)` → `abc`, `concat(sep := ',', 'a', 'b')` → B because positional after named is
    invalid) and TVFs (`read_csv(..., header=true)`); table functions with unknown named
    params error `Invalid named parameter "..." for function ...`. Buckdb currently misbinds
    `substr('abc', start := 1)` to `""` — a silent wrong result to fix before generic named
    args land.
19. **Unnest**: 2.0.1 single-list argument only — do not implement multi-arg or
    `recursive`/`max_depth` named params despite the error text mentioning them;
    `WITH ORDINALITY` appends BIGINT `ordinality` (1-based) on `unnest` and on `range`.
20. **EXPLAIN JSON**: `EXPLAIN (FORMAT JSON)` → `explain_key=physical_plan`;
    `EXPLAIN (ANALYZE, FORMAT JSON)` → `explain_key=analyzed_plan` with a multi-key JSON
    document (io/operator/optimizer/physical_planner/planner/query/system), not just a flat
    node array. `EXPLAIN` on a missing table fails Catalog Error at bind time.
21. **SHOW contracts**: `SHOW TABLES` = 1 col `name` (tables + views); `SHOW ALL TABLES` =
    6 cols `database,schema,name,column_names,column_types,temporary` (arrays);
    `SHOW SCHEMAS` = 3 cols `database_name,schema_name,current`; `PRAGMA table_info` = 6
    cols `cid,name,type,notnull,dflt_value,pk`. (W7 uncommitted work owns these; do not
    duplicate in P7.)

New IDs introduced by this spec (continue P7-01..P7-36): **P7-37** triggers; **P7-38**
macros; **P7-39** lambdas; **P7-40** list slices/comprehensions; **P7-41** named arguments;
**P7-42** aggregate-state API; **P7-43** dollar/escape/bit/numeric literal forms; **P7-44**
ORDER BY ALL; **P7-45** ALTER SEQUENCE/options; **P7-46** CREATE OR REPLACE TABLE/CTAS
column lists; **P7-47** view options (column list/SECURE/recursive/ALTER VIEW); **P7-48**
replacement scans; **P7-49** DDL metadata persistence; **P7-51** interval qualifiers;
**P7-52** ANY/ALL/COLLATE/tuple/bitwise expression parity; **P7-53** LATERAL.
(P7-19 NEAREST is dropped: not a 2.0.1 feature; P7-50 unused.)

---

## 5. Lanes: disjoint file ownership, ordered tasks, dependencies

Preconditions outside P7 lanes: P2 catalog metadata for constraints/defaults/generated
(CT-03), sequences (CT-06), dependencies (CT-09), macros/triggers, schemas (CT-01),
metadata catalogs (S5c); P2 S5d transaction undo; P3 optimizer/timing; P4 W4/W6 for
lambdas/aggregate-state; P5 storage; W7 metadata table functions. W7 currently has
in-flight edits in `planner/bind.blood`, `exec/exec.blood`, `functions/w7_tables.blood`,
`storage/parquet_*.blood`; land/rebase W7 first or those lanes wait.

| Lane | Owns (disjoint) | Ordered tasks | Depends |
|---|---|---|---|
| **L0 contract** | `parser/ast.blood`, `planner/plan.blood`, `planner/render.blood`, `planner/package.blood`, `exec/package.blood` | 0.1 add plan Statement variants (Insert conflict fields, Update from/tuple, Delete using, Merge, Explain, Describe/Summarize, Prepare/Execute/Deallocate; AlterAction extensions; View options); 0.2 add ExprKind Default/Param/Lambda/Slice/ListComprehension/NamedArg/AnyAll/Collate; 0.3 add JoinKind Asof/Positional; Node Sample/RecursiveCte; Limit percent/fetch-with-ties flag; 0.4 add AST Describe/Summarize/MergeClause condition+body, TableRef Pivot/Sample, trigger options; 0.5 register new lane files in package.blood; 0.6 render new AST forms (views/EXPLAIN stable) | P2 catalog contract; no code dependents until merged |
| **L1 parser stmts** | `parser/parse_stmt.blood`, `parser/parse.blood`, `parser/parse_type.blood`, `parser/parser_tests.blood` | 1.1 MERGE `WHEN MATCHED AND`, `INSERT VALUES (...)`, RETURNING; 1.2 DESCRIBE/SUMMARIZE parse; 1.3 `CREATE RECURSIVE VIEW`; 1.4 ALTER ADD COLUMN generated exact P text + allow NOT NULL/DEFAULT constraints; 1.5 FK actions: reject CASCADE/SET NULL/SET DEFAULT with exact text, accept NO ACTION/RESTRICT; 1.6 ALTER SEQUENCE reject RESTART; 1.7 `DEALLOCATE ALL` P; 1.8 `FETCH ... WITH TIES` P; 1.9 DROP TRIGGER parity (P); 1.10 trigger grammar (events/timing, single event, REFERENCING table form); 1.11 parser tests | L0 |
| **L2 parser query/expr** | `parser/parse_query.blood`, `parser/parse_expr.blood`, `parser/lex.blood`, `parser/parse_p7_tests.blood` (new) | 2.1 table-ref `PIVOT/UNPIVOT`, `TABLESAMPLE`, `USING SAMPLE` (reservoir/REPEATABLE grammar); 2.2 star/`COLUMNS` postfix (`COLUMNS(*) + 1`, `t.* REPLACE`, EXCLUDE list); 2.3 lambdas (`lambda x, i:`; arrow error text); 2.4 list slices/comprehensions; 2.5 named args/params (`?`,`$1`,`$name`,`:=` in EXECUTE); 2.6 literals: dollar/escape/bit exact errors, interval qualifiers, no 0x/0b; 2.7 set-op BY NAME reject EXCEPT/INTERSECT; 2.8 WINDOW clause/FROM-first/LIMIT grammar regression; 2.9 parser tests | L0 (AST) |
| **L3 bind query/DML** | `planner/bind.blood`, `planner/scope.blood`, `planner/bind_p7_tests.blood` (new) | 3.1 UPDATE FROM/DELETE USING/tuple SET (P7-01/02); 3.2 MERGE bind (P7-03); 3.3 INSERT ON CONFLICT/OR/DEFAULT/BY NAME (P7-04/05/06); 3.4 recursive CTE/materialized/DML CTE (P7-09/10/11); 3.5 LATERAL + ASOF/POSITIONAL + SEMI/ANTI verify (P7-53/17/18/16); 3.6 GROUP BY ALL, ORDER BY ALL, DISTINCT ON, WINDOW, star/COLUMNS, set-op BY NAME, LIMIT %, PIVOT lowering, DISTINCT ON (P7-30/44/31/32/33/24/23/21); 3.7 EXPLAIN/DESCRIBE/SUMMARIZE binder (P7-25/26); 3.8 DROP CASCADE/dep checks + view columns/recursive view (P7-15/47); 3.9 FROM-first + replacement scan + query()/query_table() table-ref bind (P7-22/48/29); 3.10 prepared statement bind/EXECUTE (P7-28); 3.11 constraints/defaults/generated metadata binding (P7-13) | L0, L2 for grammar, P2 CT-03/CT-06/CT-09/S5d |
| **L3b bind DDL extras** | `planner/bind_ddl.blood` (new), `planner/bind_ddl_tests.blood` (new) | 3b.1 sequence DDL + nextval defaults (P7-12/45); 3b.2 ALTER TABLE/VIEW completion actions (P7-14/47); 3b.3 triggers bind/trigger metadata (P7-37); 3b.4 macros bind (P7-38); 3b.5 prepared statement objects state (P7-28) if split; 3b.6 comments/types/views deps. L3 calls these hooks; no bind.blood edits | L0, L3 hook; P2 catalog |
| **L4 bind expressions** | `planner/bind_expr.blood`, `planner/bind_expr_p7_tests.blood` (new) | 4.1 generic named args + validation (`substr(start := 1)` fix; TVF params); 4.2 Params `$1`/`?`/`$name` + EXECUTE substitution; 4.3 lambdas (AST → Lambda plan; arrow error text); 4.4 slices/comprehensions; 4.5 COLUMNS/star expr expansion; 4.6 ANY/ALL, COLLATE, tuple/ROW; 4.7 DEFAULT/nextval expr resolution; 4.8 aggregate-state API registration (P7-42) once W4/W6 types exist; 4.9 ordered-agg regression | L0, L2, L4.3 depends P4 W4 |
| **L5 exec DML/DDL** | `exec/exec.blood`, `exec/exec_tests.blood` | 5.1 dispatch hooks for new statements/exprs; 5.2 UPDATE FROM/DELETE USING/MERGE arms (P7-01/02/03/07); 5.3 INSERT DEFAULT/BY NAME/ON CONFLICT/OR REPLACE/IGNORE (P7-04/05/06); 5.4 constraint enforcement on INSERT/UPDATE + composite/FK parent-update/delete (P7-13); 5.5 sequence eval (P7-12/45); 5.6 ALTER TABLE actions + TRUNCATE count + DROP CASCADE (P7-14/35/15); 5.7 recursive CTE/DML CTE orchestration (P7-09/10/11); 5.8 views/recursive views + DROP; 5.9 LIMIT percent floor (P7-23); 5.10 Explain/Describe/Summarize result shapes (P7-25/26); 5.11 triggers exec (P7-37) | L0, L3, L3b, L4; P2 undo for atomicity |
| **L6 exec operators** | `exec/p7_ops.blood` (new), `exec/p7_ops_tests.blood` (new) | 6.1 ASOF/LEFT ASOF join op (P7-18); 6.2 POSITIONAL zip op (P7-17); 6.3 Sample node/op (Bernoulli/System/Reservoir + seed) (P7-20); 6.4 PIVOT/UNPIVOT execution helpers (binder-lowered Aggregate/Union) (P7-21); 6.5 recursive CTE loop/dedup (P7-10); 6.6 SEMI/ANTI verification (P7-16); 6.7 tests; L5 adds `p7_ops` hooks in `run_rel`/`run_join` before L6 starts | L0, L5 hooks |
| **L7 functions** | `functions/w7_tables.blood`, `functions/scalar.blood`, `functions/eval.blood`, `functions/p7_agg_state.blood` (new), `functions/p7_surface_tests.blood` (new) | 7.1 `unnest` table function + `WITH ORDINALITY` (P7-29); 7.2 `query()`/`query_table()` (P7-29); 7.3 nextval/currval/setval sequence lookup + error texts (P7-12); 7.4 aggregate-state `combine/finalize/to_aggregate_state` (P7-42); 7.5 `read_csv/read_parquet` named options/TVF registry (P7-41/P6); 7.6 W4 lambda higher-order functions handoff (`invoke`, list_transform already missing); 7.7 tests | L0, L5 for table-function dispatch; W7 owns w7_tables.blood currently |
| **L8 storage/metadata** | `storage/storage.blood`, `storage/p7_metadata.blood` (new), `storage/p7_metadata_tests.blood` (new) | 8.1 serialize/deserialize constraints, defaults, generated, sequences, triggers, macros, view dependencies in v2 catalog (P7-49); 8.2 dependency edges for schema/type/sequence/table; 8.3 replacement-scan file type resolution helpers (P7-48); 8.4 tests; blocked on P5 v2 catalog contract and P6 readers | P5/P6 (defer until interface lands) |
| **L9 parity/tests** | `tests/parity.py`, `tests/cases_p7_surface.py` (new), `tests/p7_oracle_probe.py` (new) | 9.1 add every fixed case from §6 against 2.0.1 oracle; 9.2 slt targets: cte/update/delete/insert/create/join; 9.3 error-class+text snapshots for §4; 9.4 robustness parse-error cases; 9.5 CI gate wiring | L0..L7, oracle 2.0.1 |

Notes on ownership: `planner/plan.blood` and `parser/ast.blood` are **only** L0's; every
other lane consumes them read-only. `exec/exec.blood` is **only** L5's; L6 lives in its
own file and L5 inserts narrow call hooks before L6 begins. `functions/w7_tables.blood` is
currently modified by W7; L7 must not start until W7 lands (or L7 owns only new files and
W7 adds the registry entry). `storage/*` parquet files are P6-owned; L8 owns only the new
metadata helpers and `storage/storage.blood` after P5 sign-off.

---

## 6. Fixed oracle test cases per lane (suggested; expected from probes above)

- **L1 parser**: `CREATE TABLE t(a INT GENERATED ALWAYS AS (a*2));` parses; `ALTER TABLE t
  ADD COLUMN b INT GENERATED ALWAYS AS (a*2) VIRTUAL` → P `Adding generated columns after
  table creation is not supported yet`; `CREATE TABLE p(k INT PRIMARY KEY); CREATE TABLE
  c(x INT REFERENCES p(k) ON DELETE CASCADE)` → P `FOREIGN KEY constraints cannot use
  CASCADE, SET NULL or SET DEFAULT`; `CREATE RECURSIVE VIEW rv AS SELECT 1` → P `CREATE
  RECURSIVE VIEW requires a column list`; `MERGE ... WHEN MATCHED AND s.b>t.b THEN UPDATE
  SET b=s.b` parses; `DEALLOCATE ALL` → P; `ALTER SEQUENCE s RESTART 10` → P.
- **L2 parser**: `SELECT * FROM range(3) t TABLESAMPLE BERNOULLI(50 PERCENT)` parses;
  `FROM sales PIVOT (sum(amt) FOR yr IN (2020,2021))` parses; `FROM t UNPIVOT (v FOR k IN
  (a,b))` parses; `SELECT * EXCLUDE (b,c) FROM t` parses; `SELECT COLUMNS('^a') FROM t`
  parses; `SELECT [1,2,3][2:3], [1:5:2], [x*2 FOR x IN [1,2,3] IF x>1]` parses;
  `SELECT list_transform([1,2], lambda x, i: x+i)` parses; `SELECT $tag$hi$tag$` → `hi`;
  `B'012'` → P `Bit string literal contains a non-binary character '2'`; `EXCEPT BY NAME`
  → P `Invalid combination of EXCEPT and BY NAME`.
- **L3 bind/exec**: `UPDATE t SET b=s.b FROM s WHERE t.a=s.a RETURNING t.a,t.b` → rows
  `(1,10),(1,11),(2,20)`, then `SELECT * FROM t` → `(1,10),(2,20)`; `DELETE FROM t USING s
  WHERE t.a=s.a` → Count `1`; `INSERT INTO t VALUES (1,2) ON CONFLICT (a) DO UPDATE SET
  b=excluded.b RETURNING *` → `(1,2)`; `INSERT OR REPLACE`/`OR IGNORE`; `INSERT INTO t
  DEFAULT VALUES` → `(5,None)`; `INSERT INTO t BY NAME SELECT 2 AS b, 3 AS a` fills
  a=3,b=2 (schema `t(a INT,b INT)`); `SELECT * FROM unnest([1,2]) WITH ORDINALITY` →
  `(1,1),(2,2)`; `SELECT * FROM query('SELECT 1 AS x')` → `1`; `SELECT * FROM
  query_table('t')` → table rows.
- **L5 exec**: `CREATE TABLE t(a INT PRIMARY KEY); INSERT INTO t VALUES (1); INSERT INTO t
  VALUES (1);` → Constraint Error `PRIMARY KEY or UNIQUE constraint violation: duplicate
  key "1"`; composite `(a,b)` duplicate → `duplicate key "1, 1"`; `INSERT INTO t VALUES
  (NULL)` NOT NULL → `NOT NULL constraint failed: t.a`; CHECK → `CHECK constraint failed on
  table "t" with expression CHECK((a > 0))`; FK child → `Violates foreign key constraint
  because key "k: 9" does not exist in the referenced table`; parent delete/update → FK
  still-referenced prefix; `CREATE SEQUENCE s START 5 INCREMENT 2; SELECT nextval('s'),
  nextval('s')` → `5,7`; `SELECT setval('s',100)` on `MAXVALUE 3` → `setval: value 100 is
  out of bounds for sequence "s" (1..3)`; `ALTER TABLE t ALTER COLUMN a TYPE INT USING
  a::INT` → `1`; `ALTER TABLE t ADD PRIMARY KEY (a)` on duplicate rows → `Data contains
  duplicates on indexed column(s)`; `TRUNCATE t` → Count `3`; `ALTER TABLE t ADD COLUMN c
  INT DEFAULT 3; INSERT INTO t(a) VALUES (2) RETURNING *` → `(2,3)`.
- **L6 exec ops**: `SELECT a.t,b.t FROM a ASOF LEFT JOIN b ON b.t<=a.t` → `(5,1),(0,None)`
  (with a=(0),(5), b=(1)); `SELECT * FROM a POSITIONAL JOIN b` → `(1,10),(2,None)`;
  `SELECT count(*) FROM (SELECT * FROM range(10) t USING SAMPLE reservoir(3 ROWS))` →
  `3`; `PIVOT sales ON yr USING sum(amt)` → columns `2020,2021` rows `1,2`;
  `UNPIVOT t ON a,b` → `(a,1),(b,2)`; `WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT
  n+1 FROM r WHERE n<3) SELECT * FROM r` → `1,2,3`; `SELECT * FROM a ANTI JOIN b USING (x)`
  → `1`.
- **L7 functions**: `SELECT nextval('s')` unknown sequence → `Catalog Error: Sequence with
  name s does not exist!`; `SELECT combine(1,2)` → B `Can only "combine" INTEGER, not
  AGGREGATE_STATE`; `SELECT finalize(list_sum([1,2]))` → B `Can only "finalize" HUGEINT,
  not AGGREGATE_STATE`; `SELECT to_aggregate_state(5::INTEGER,'sum','INTEGER')` → B no
  function matches; `SELECT * FROM read_csv('/tmp/p7probe.csv', header=false)` → cols
  `column0,column1`; `SELECT * FROM unnest([1,2]) WITH ORDINALITY` → `(1,1),(2,2)`.
- **L8 storage**: reopen a `.duckdb` file after creating table with PK/UNIQUE/FK, sequence,
  trigger, macro, and view deps; `DESCRIBE`/`duckdb_constraints()`/`duckdb_sequences()`
  round-trip equal before/after; `DROP TABLE` of referenced type/sequence still raises
  Dependency Error.
- **L9 parity**: every SQL in this section must be run through `tests/parity.py` against
  both engines; assertions compare result rows/sets, error class + exact message prefixes,
  and `DESCRIBE`/`SUMMARIZE` column names. Add slt cases for update/delete/insert/create/
  join/cte shards; keep existing 356/573 baseline as the floor (do not regress).

---

## 7. Open / unverified / risks

1. **W7/P6 in-flight edits** touch `planner/bind.blood`, `exec/exec.blood`,
   `functions/w7_tables.blood`, `storage/parquet_*`; the binary predates them. Rebuild and
   re-probe before lane kickoff; L3/L5/L7/L8 file ownership assumes those land first.
2. **MERGE duplicate-match semantics** in 2.0.1 are order-sensitive (observed first-match
   target update, two RETURNING actions). Tests must not assert which duplicate wins beyond
   the observed single-row probe; check whether a deterministic order is documented.
3. **ASOF LEFT unmatched NULL types** were observed as NULL/DEFAULT? Probe showed
   `(0,None)`; column types of padded right side not captured. Probe `typeof` before
   writing type-sensitive tests.
4. **TABLESAMPLE randomness**: Bernoulli/SYSTEM percentages are nondeterministic; only
   RESERVOIR + REPEATABLE counts are stable. Tests should assert count constraints/regex,
   not exact row sets, unless using reservoir + seed.
5. **Recursive CTE infinite `UNION ALL`** (no self-terminating predicate) can loop; 2.0.1
   has no documented depth guard; P7 needs an internal guard (e.g. max iterations) and a
   robustness test, but do not promise oracle parity for infinite input.
6. **Aggregate-state API** is SQL-unproducible without a state producer (`to_aggregate_state`
   binder rejects); exact binder error text is recorded, but real semantics belong to the
   P4/W6 contract lane. P7 registers names + exact errors, defers state values.
7. **`CREATE TYPE ... AS STRUCT/UNION/query`**, `CREATE SECRET`, ATTACH/DETACH, extension
   repository statements are P2/P5/P8 scope; only parse status is recorded here. Do not let
   P7 lanes absorb them.
8. **`ORDER BY ALL`** is currently parsed in `parse_query` but never consumed by
   `planner/bind.blood`; this is a silent wrong-result bug, not just a gap. Confirm harness
   golden cases don't depend on the unsorted output before fixing.
9. **QUALIFY without a window** is accepted by buckdb (2.0.1 rejects with a Binder Error);
   owned by P2 QG-10 but add a P7 regression test.
10. **Typed `PREPARE p(INT)`** is NotImplemented in 2.0.1 both Python and CLI; do not
    implement types, match the exact text only if a test covers it.
11. **`regex`/`SIMILAR TO`/`GLOB`/`IS DISTINCT`/bitwise rewrites** match value behavior but
    differ in displayed expression text; parity harnesses compare rows, not plan strings.
    `EXPLAIN` text snapshots will differ until P7-25 renders plans; mark snapshots oracle-
    generated, not canonical.
12. **No slt run in this lane**; the 356/573 figure is the P0 baseline from
    `docs/v20-p0-slt.md`. P7 lane exits must run `tests/sqllogictest.py --json` and report
    the delta.
