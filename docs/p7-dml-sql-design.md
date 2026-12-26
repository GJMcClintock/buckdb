# P7 — DML/DDL execution and SQL surface completion: design + gap ledger

Status: **design + gap ledger only** (2026-12-24). This lane is READ-ONLY on code/tests;
the only artifact written is this document. No commit.

Scope boundary (from `docs/duckdb-2.0-parity-plan.md` §3 P7 and the just-landed
`docs/p2-parser-catalog-design.md`): **P2 owns parse/bind/catalog metadata** (its ledger
IDs ST-*/QG-*/EX-*/CT-* are cited below rather than re-derived). **P7 owns execution
semantics and the SQL surface that needs real plan/exec work**: UPDATE FROM/DELETE USING
exec, MERGE, ON CONFLICT execution, RETURNING completeness, transaction boundary +
DML-in-CTE atomicity, constraint enforcement beyond P2's metadata/basic checks, sequence
evaluation, recursive CTE / recursive views, DML CTEs, LATERAL, ASOF/POSITIONAL/SEMI/ANTI
join execution, sampling, PIVOT/UNPIVOT, FROM-first/LIMIT %, set-op BY NAME exec, ALTER
TABLE completion, DROP CASCADE, EXPLAIN/DESCRIBE/SUMMARIZE shapes, optimizer passes,
prepared-statement execution boundary, table-function boundary (W7).

Evidence:
- Oracle probes (this lane): `/tmp/p7probe/out_oracle.txt`, `out_oracle2.txt`
  (DuckDB 2.0.1, `~/.venvs/duckdb-2.0/bin/python`, `duckdb.__version__ == 2.0.1`).
- buckdb current-state probe: `/tmp/p7probe/out_buckdb.txt` (repo-root `bloodduck-bin`,
  git `e11da88` + uncommitted P1b edits in flight; parser/catalog code matches the P2 doc
  tree). Every "current" claim is a probe of that binary or a code read; every "2.0.1"
  claim is an oracle probe output quoted in `/tmp/p7probe/out_oracle*.txt`.
- P2 doc verified current-state for parse/bind; where a P2 row already proves current
  state, this doc cites it (e.g. `P2 §5.1 ST-28`) instead of re-probing.
- slt baseline: 356/573 (`docs/v20-p0-slt.md`), fail map cited from `P2 §6.3`.

Sizes: S ≤ ~1 day, M a few days, L 1–2 weeks (same scale as the parity plan).

---

## 1. Current state (verified)

Plan/execution core (code read, current tree):

- `planner/plan.blood`: `Node` has Scan/ScanFile/TableFunction/Values/Filter/Project/
  Unnest/Aggregate/Join/Order/Limit/Distinct/SetOp/Window/Empty — **no Merge, no
  conflict-action, no recursive-CTE, no sample, no lateral, no pivot node**. `JoinKind`
  has Inner/Left/Right/Full/Cross (+Semi/Anti used for subquery lowering only).
  `Statement` has CreateTable/CreateTableAs/DropTable/Insert/Update/Delete/Truncate/
  AlterTable/CreateView/DropView/CreateType/Copy — all single flat `name: str`, no
  schema/db, no constraints, no FROM/USING, no OnConflict, no Merge.
- `exec/exec.blood` `execute(mut catalog, stmt)` (:3434): DML arms are full-batch rebuilds
  — Insert pushes rows (:3504), Update rebuilds columns with per-row eval of assignments
  against the **old row** (:3539, atomic via `catalog.tables[idx].batch = make_batch(out)`
  only after all rows succeed), Delete splits kept/deleted (:3595), Truncate replaces the
  batch (:3633), AlterTable add/drop/rename (:3643). `returning_outcome` supports RETURNING
  on Insert/Update/Delete (probe: INSERT/DELETE/UPDATE ... RETURNING all work,
  `/tmp/p7probe/out_buckdb.txt [returning]`).
- Joins: `run_join` (:2125) materializes both sides; equi-keys → `run_hash_join` (:2043)
  with stringified-key map; else nested loop. Semi/Anti handled inside nested loops. No
  ASOF/range/positional machinery, no build/probe choice, no spill.
- Aggregation: string-serialized group keys, grouping sets as separate sets, no ordered
  aggregates. Windows: per-call partition/sort, ROWS/RANGE frames. Set ops/limit/distinct:
  in-memory hash/key ops (`run_setop` :2989, `run_limit` :2912, `run_distinct` :2972).
- Optimizer: binder `prune_stmt`/`prune_rel` (projection pushdown) is the only pass
  (`planner/bind.blood:480-860`). Oracle has 47 optimizers (`out_oracle.txt [optimizers]`,
  full list recorded).
- Transactions: none — `execute` mutates the catalog per statement, no undo, no abort
  state (P2 §4.6/S5d design owns the in-memory undo; P7 owns DML-CTE/atomicity semantics
  on top of it).
- Constraints: none at all — `parse.blood:581-591 skip_column_constraints` silently drops
  DEFAULT/NOT NULL/PK/UNIQUE/CHECK/REFERENCES/GENERATED (P2 CT-03). Probe
  `[fk_enforce]`: `INSERT INTO c VALUES (9)` against `REFERENCES p(k)` **succeeds
  silently** (rc=0). Probe `[constraints]`: duplicate PK insert also rc=0 (no error).
  P2 owns storing constraints + basic enforcement (§4.7); P7 owns the execution-depth
  items in §4 below.

Current-state probe summary (`/tmp/p7probe/out_buckdb.txt`, bloodduck-bin):

| Probe | Result |
|---|---|
| `UPDATE ... FROM s WHERE` | `Parser Error ... near 'from'` (parse P2 ST-28; exec P7) |
| `DELETE ... USING s WHERE` | `Parser Error near 'using'` (P2 ST-29) |
| `MERGE INTO ...` | `Parser Error near 'merge'` (P2 ST-21) |
| `INSERT ... ON CONFLICT` / `OR IGNORE` | `Parser Error near 'on'` (P2 ST-27) |
| `INSERT INTO t DEFAULT VALUES` | `Parser Error near 'default'` |
| `INSERT/DELETE/UPDATE ... RETURNING` | **works** (returning_outcome) |
| `TRUNCATE TABLE t` | works, batch replaced; returns a `Count` row with the number of truncated rows (0 when empty) |
| `BEGIN/ROLLBACK` | `Parser Error near 'begin'` (P2 ST-19) |
| `CREATE SEQUENCE` / `nextval` | parser error / unknown function (P2 ST-03) |
| `CREATE TABLE t1 AS SELECT 42 WITH NO DATA` | `Parser Error near 'with'` |
| `ALTER TABLE t ALTER COLUMN ...` | `Parser Error near 'alter' (expected ADD, DROP or RENAME)` |
| `WITH RECURSIVE` | `Parser Error` (parse) + binder `NotImplemented` (`bind.blood:1412`) |
| DML CTE `WITH d AS (DELETE...) SELECT` | `Parser Error near 'delete'` |
| `LATERAL (SELECT ...)` | `Parser Error` |
| `ASOF JOIN` / `POSITIONAL JOIN` | parser error / silent misparse (P2 §0: SEMI/ANTI/ASOF consumed as alias — **wrong results, not just errors**) |
| `unnest(...) WITH ORDINALITY` | `Parser Error near 'with'` |
| `PIVOT` | `Parser Error near 'pivot'` |
| `GROUP BY ALL` / `ORDER BY ALL` | `Binder Error: Referenced column "all" not found` |
| `DISTINCT ON (a)` | `Parser Error near 'on'` |
| `WINDOW w AS (...)` | `Parser Error near 'w' (expected '(')` |
| `* EXCLUDE (b)` / `COLUMNS(*)` | `Parser Error near 'exclude'` / function-missing |
| `FROM range(3) SELECT *` | `Parser Error near 'from'` |
| `LIMIT 50%` / `FETCH FIRST` | `Parser Error` |
| `UNION ALL BY NAME` | `Parser Error near 'by'` |
| `EXPLAIN` / `DESCRIBE` / `SUMMARIZE` | `Parser Error near 'explain'` etc. |
| `CREATE SCHEMA s; INSERT INTO s.t` | `Parser Error near 'schema'` (P2 CT-01) |
| GROUPING SETS/ROLLUP/CUBE, QUALIFY | **implemented** (non-gaps; regression set) |

---

## 2. DuckDB 2.0.1 ground truth (probed this lane)

### 2.1 Audit corrections (verified; supersede `docs/audits/duckdb-2.0-missing-engine.md`)

1. **FK referential actions**: `ON DELETE CASCADE / SET NULL / SET DEFAULT` are
   **parser-rejected** in 2.0.1: `Parser Error: FOREIGN KEY constraints cannot use
   CASCADE, SET NULL or SET DEFAULT` (both out_oracle.txt [constraints] and out_oracle2.txt
   [fk2]). Only `RESTRICT`/`NO ACTION` exist. The audit's "implement NO ACTION/RESTRICT/
   CASCADE/SET NULL/SET DEFAULT" (and P2 §4.7's CASCADE row) is wrong; P7 implements
   RESTRICT/NO ACTION only and parse-rejects the rest with the exact message.
2. **UNNEST**: single list argument only in 2.0.1. `unnest([1,2],[10,20])` →
   `Binder Error: No function matches ... 'unnest(INTEGER[], INTEGER[])'`;
   `unnest(l, recursive := true)` / `max_depth := 2` →
   `Binder Error: Invalid named parameter "recursive" for function unnest / Function does
   not accept any named parameters` (even though the extra-argument error text mentions
   those params — do not implement them). `WITH ORDINALITY` works and appends a BIGINT
   `ordinality` column (1-based), also on `range(3)`.
3. **Typed PREPARE**: `PREPARE p1(INT) AS ...` through the Python API →
   `Not implemented Error: TypeList for prepared statement has not been implemented.`
   (out_oracle2 [explain2]). Untyped `PREPARE p AS SELECT $1+1` is fine per P2 ST-34
   probes. Verify via the 2.0.1 CLI before matching this message; mark the exact typed-
   PREPARE surface **unverified**.
4. **`DROP CONSTRAINT`**: `ALTER TABLE t DROP CONSTRAINT pk_t_a` →
   `Not implemented Error: No support for that ALTER TABLE option yet!` (parse + binder
   NotImplemented only, matching P2 ST-24).
5. **ALTER ADD generated column**: `ALTER TABLE q ADD COLUMN c INT GENERATED ALWAYS AS
   (a*2) VIRTUAL` → `Parser Error: Adding generated columns after table creation is not
   supported yet`. Parse-reject, no exec work.
6. **MERGE RETURNING**: `RETURNING merge_action, *` works; `merge_action` ∈
   `UPDATE`/`INSERT`/`DELETE` (out_oracle.txt [merge]).
7. **TRUNCATE**: single table only (`TRUNCATE a, b` parser error — confirmed again in
   2.0.1 probe; P2 §0 already corrected this), returns a `Count` row equal to the number
   of truncated rows (0 when empty).
8. **`EXCEPT BY NAME`**: `Parser Error: Invalid combination of EXCEPT and BY NAME`
   (UNION/INTERSECT accept BY NAME).
9. **Recursive views**: `CREATE RECURSIVE VIEW rv(n) AS SELECT 1 UNION ALL SELECT n+1
   FROM rv WHERE n < 3` **executes in 2.0.1** and yields 1,2,3. This is real P7 exec work
   once recursive CTE lands (P2 ST-26 only parses the flag).
10. **Transaction abort**: after an error inside a transaction, every following statement
    fails `TransactionContext Error: Current transaction is aborted (please ROLLBACK)`
    (out_oracle2 [txn_abort]); DDL rollback leaves `duckdb_tables()` clean and OIDs are
    not reused (P2 §4.6). `SELECT 1/0` does **not** abort (DuckDB returns `inf`).
11. **UPDATE FROM multi-match**: with source rows (1,11),(1,12) matching target a=1, the
    final table holds **b=11** (first source match wins in this probe) while
    `RETURNING t.a, t.b` shows **all three joined rows** (1,11),(1,12),(2,22). A follow-up
    probe reversing the source insert order (1,101),(1,100) stored 101, confirming first
    source-row order for this input. Without RETURNING, `UPDATE ... FROM` returns a
    `Count` row equal to the number of **joined matches** (3 for 2 target rows, 2 for two
    single matches, 0 for empty/no match), not distinct target rows. `DELETE ... USING`
    with duplicate source matches deletes each matched target row once and returns Count
    equal to the distinct deleted target rows (1 for duplicate source (1,100),(1,101)),
    and RETURNING emits the deleted target row once.
12. **`INSERT BY NAME`**: only with a SELECT source (`... BY NAME can only be used when
    inserting from a SELECT statement`); `INSERT INTO t BY NAME (b) SELECT ...` →
    `Binder Error: INSERT BY NAME cannot be combined with an explicit column list`.
    `INSERT INTO t VALUES (DEFAULT)` and `INSERT INTO t DEFAULT VALUES` both work.
13. **`ON CONFLICT` mechanics** (out_oracle2 [onconflict]): `ON CONFLICT (a) DO NOTHING`
    (0 rows), bare `ON CONFLICT DO UPDATE SET b = excluded.b`, `DO UPDATE SET b = t.b +
    100` (109 — qualified target ref allowed), `INSERT OR REPLACE` (delete+insert),
    `INSERT OR IGNORE`, `DO NOTHING ... RETURNING *` returns **empty** for skipped rows.
    Without a PK/UNIQUE, ON CONFLICT/OR-* error
    `There are no UNIQUE/PRIMARY KEY constraints that refer to this table...` /
    `The specified columns as conflict target are not referenced by a UNIQUE/PRIMARY KEY
    CONSTRAINT or INDEX` — i.e. ON CONFLICT **requires constraint metadata** (P2 CT-03
    prerequisite).
14. **Sequences** (out_oracle.txt [sequences], out_oracle2 [seq2]): nextval advances by
    increment from START; `currval` before nextval → `Sequence Error: currval: sequence
    is not yet defined in this session`; unknown sequence → `Catalog Error: Sequence with
    name nope does not exist!`; `setval` past MAXVALUE → `Sequence Error: setval: value
    100 is out of bounds for sequence "s2" (1..3)`; CYCLE wraps; DEFAULT nextval works on
    INSERT.
15. **EXPLAIN shapes** (out_oracle.txt [explain_shapes]): `EXPLAIN` → 2 columns
    `explain_key, explain_value`, row `physical_plan` + boxed plan text;
    `EXPLAIN ANALYZE` → `analyzed_plan` with Summary timings; `EXPLAIN (FORMAT JSON)` →
    `physical_plan` with a JSON array; `EXPLAIN INSERT ...` works (Batch Insert plan);
    `EXPLAIN ... FORMAT JSON` (without parens) is a parser error — options go inside
    parens. `DESCRIBE t`/`DESCRIBE SELECT` → 6 cols (`column_name, column_type, null,
    key, default, extra`, null=`YES`); `SUMMARIZE` → 12 cols (min/max/approx_unique/avg/
    std/q25/q50/q75/count/null_percentage; empty table → NULLs, count 0).

### 2.2 Expected behavior table (probe-backed, exec semantics P7 must reproduce)

| Feature | 2.0.1 observed behavior |
|---|---|
| UPDATE FROM | joins target × FROM on WHERE; every joined row returns in RETURNING; one update per target row (first source match in probes); Count row = joined matched rows; `SET (a,b) = (10,20)` tuple form; alias `UPDATE test t SET ...` |
| DELETE USING | `DELETE FROM t USING s WHERE t.a = s.k` deletes matched target rows once; RETURNING returns deleted rows once; Count row = deleted target rows |
| MERGE INTO | WHEN MATCHED UPDATE/DELETE, WHEN NOT MATCHED INSERT, WHEN NOT MATCHED BY SOURCE DELETE; RETURNING incl. `merge_action` |
| ON CONFLICT | target-column or bare; DO NOTHING / DO UPDATE (excluded + qualified refs, WHERE); OR REPLACE/IGNORE; RETURNING empty for skipped |
| Transactions | BEGIN/COMMIT/ROLLBACK; DDL+DML atomic; nested BEGIN error; abort-on-error; OIDs never reused |
| Constraints | PK/UNIQUE (composite) `Constraint Error: Duplicate key "a: 1, b: 1" violates unique constraint.`; NOT NULL; CHECK with expression text; FK RESTRICT blocks parent DELETE **and UPDATE of referenced key** |
| Generated cols | VIRTUAL evaluated on read; insert into generated → `Binder Error: Cannot insert into a generated column` |
| Sequences | nextval/currval/setval + DEFAULT nextval; bounds/cycle errors above |
| Recursive CTE | `WITH RECURSIVE r(n) AS (...)`; correlated (graph walk) works: `FROM edges e, walk w WHERE e.a = w.x`; `CREATE RECURSIVE VIEW` executes |
| DML CTEs | `WITH d AS (DELETE FROM t WHERE ... RETURNING a) SELECT * FROM d`; also INSERT/UPDATE bodies; `WITH c AS (...) INSERT/UPDATE/DELETE` prefix form |
| LATERAL | `FROM range(3) r, LATERAL (SELECT r.range AS x) s` and `LATERAL range(r.range)` table-function form |
| ASOF | inequality `ON b.t <= a.t`; LEFT variant yields NULL-padded unmatched rows |
| POSITIONAL | zip by row index, NULL-padded to longest |
| PIVOT | `PIVOT sales ON yr USING sum(amt)` and `FROM sales PIVOT (sum(amt) FOR yr IN (2020,2021))`; UNPIVOT both directions |
| GROUP BY ALL | expands to non-aggregate projection exprs; ORDER BY ALL |
| DISTINCT ON | first row per key after ORDER BY |
| WINDOW clause | `WINDOW w AS (...)`, `OVER w`, `OVER (w ORDER BY b)` |
| Set ops BY NAME | UNION/UNION ALL BY NAME align by column name, NULL-fill, ordered union of names |
| FROM-first | `FROM t SELECT ... WHERE ...` (WHERE may precede a SELECT-less projection); `FROM t LIMIT 3` |
| LIMIT % | `LIMIT 50%` / `LIMIT 25 PERCENT` / `FETCH FIRST n ROWS ONLY` / `LIMIT ALL` |

---

## 3. Gap ledger (P7 execution scope)

Legend — files: `Pl/plan`=`planner/plan.blood`, `Pl/bind`=`planner/bind.blood`,
`Pl/bindexpr`=`planner/bind_expr.blood`, `Pl/render`=`planner/render.blood`,
`E/exec`=`exec/exec.blood`, `E/tests`=`exec/exec_tests.blood`,
`T/catalog`=`types/catalog.blood` (P2's new file). All IDs continue P2's numbering.

| ID | Item | Current (verified) | 2.0.1 (probe) | Design / files | Depends | Size |
|---|---|---|---|---|---|---|
| P7-01 | UPDATE FROM exec | parse fails (P2 ST-28) | §2.2 row 1 | `Statement.Update` gains `from_: Option<Vec<Rel>>`; binder builds joined rel of target rows (implicit rowid column) × FROM; exec groups joined rows by rowid, applies assignments once per target row, RETURNING per joined row. Reuse `run_join`; no new Node. Multi-match: apply first (matches probe; document nondeterminism) | P2 ST-28 (parse/bind) | M |
| P7-02 | DELETE USING exec | parse fails (P2 ST-29) | §2.2 row 2 | `Statement.Delete` gains `using_: Vec<Rel>`; same join, delete matched rowids. Reuse P7-01 join helper | P2 ST-29 | S/M |
| P7-03 | MERGE INTO exec | no AST (P2 ST-21) | §2.2 row 3 | Plan: left-join target×source on ON with `merge_action` classification (matched+not-matched-by-source); exec processes clauses in order (WHEN MATCHED THEN UPDATE/DELETE; WHEN NOT MATCHED THEN INSERT; BY SOURCE variants), `merge_action` pseudo-column for RETURNING. New `Statement.Merge`; error when one target row matches multiple source rows? **unverified** — probe first, else last-write-wins | P2 ST-21 parse; P7-01 join infra | L |
| P7-04 | ON CONFLICT / OR REPLACE / OR IGNORE exec | parse fails (P2 ST-27) | §2.2 rows + §2.1.13 | P2 CT-03 stores constraints. Exec: for each incoming row, probe target columns against existing rows (linear scan now, `shortcut: linear conflict probe, P5 ART index makes it O(log n)`); DO NOTHING skips (RETURNING omits), DO UPDATE evaluates SET with `excluded` bound as pseudo-relation + target alias, OR REPLACE = delete+insert; OR IGNORE skips. Error texts per §2.1.13 when no constraint | P2 ST-27 parse, P2 CT-03 constraints metadata | M |
| P7-05 | DEFAULT VALUES / VALUES(DEFAULT) / DEFAULT expr | parse fails | probed (oracle: `(5,1)`, `(42,None)`) | Binder resolves `Expr.Default` per target column default from `col_meta` (P2 CT-03); exec none needed beyond binder | P2 CT-03 | S |
| P7-06 | INSERT BY NAME exec | parse fails | §2.1.12 | Binder aligns source columns to target by name (ordered union, NULL-fill) instead of position; exec unchanged | P2 ST-27 | S |
| P7-07 | RETURNING completeness | INSERT/DELETE/UPDATE RETURNING works | MERGE `merge_action`; `RETURNING *`; expressions; empty for ON CONFLICT-skipped | Extend `returning_outcome` for Merge; verify RETURNING on UPDATE FROM returns per-joined-row (probe nuance §2.1.11) | P7-01/03 | S |
| P7-08 | Transaction boundary | none (P2 S5d owns undo) | §2.1.10 abort semantics | P2 S5d lands BEGIN/COMMIT/ROLLBACK + undo. P7 adds: (a) `aborted` state — after any statement error inside txn, all statements fail `.TransactionContext` "Current transaction is aborted (please ROLLBACK)" until ROLLBACK; (b) DML CTE atomicity (P7-09) under the same undo log; (c) TRUNCATE records undo. Keep `TxnState` in Catalog; no exec signature change | P2 S5d | M (P2 owns the undo core) |
| P7-09 | DML CTEs (data-modifying) | parse fails (P2 QG-03) | §2.2 DML CTEs | Bind: `CteBody.Dml(stmt)` binds the DML to a `Statement.*` whose RETURNING rows become a materialized relation (temp `Values`-like rel cached per CTE name); exec: run DML arms in order (each mutation goes through the txn undo log), cache returning batch as the CTE relation. COPY-in-CTE: NotImplemented | P2 QG-03 parse, P7-08 | L |
| P7-10 | Recursive CTE exec | binder NotImplemented (`bind.blood:1412`) | §2.2 recursive CTE | Iterative exec: bind CTE body, split anchor/recursive sides (UNION/UNION ALL); loop: evaluate recursive side with working-table bound as the CTE rel, append rows, stop when empty; UNION dedups full rows (hash on serialized key — same pattern as `run_distinct`); depth guard + cycle safety via dedup; `CREATE RECURSIVE VIEW` works via lazy reparse once this exists (P2 ST-26). New `Node.RecursiveCte` or binder-lowered loop in exec | P2 QG-01 parse | L |
| P7-11 | CTE MATERIALIZED / inlining control | inline always (P2 QG-02 parse) | probed OK (P2 QG-02) | `materialized: Some(true)` → evaluate once, share batch (cheap win: CTEs referenced >1 time already clone); `Some(false)` → keep inline. P3 may refine | P2 QG-02 | S/M |
| P7-12 | Sequence evaluation | none | §2.1.14 | `SequenceDef` (P2 CT-06) + eval: `ExprKind.SequenceNext`/currval/setval evaluated in the DML/Project arms where `mut catalog` is reachable (`execute(mut catalog)` already owns it; thread `mut` through the few arms, P2 §4.8 option 1). Error texts: Sequence/Catalog classes per §2.1.14. DEFAULT nextval evaluated per inserted row | P2 CT-06 metadata | M |
| P7-13 | Constraint enforcement (exec depth) | none (silent drops) | §2.2 constraints | P2 §4.7 implements DEFAULT/NOT NULL/CHECK/PK/UNIQUE linear-scan + FK RESTRICT basic. P7 adds: composite PK/UNIQUE key formatting (`Duplicate key "a: 1, b: 1"`), FK blocks parent DELETE **and referenced-key UPDATE** (probe fk2), constraint errors inside txn trigger abort (P7-08), enforcement on UPDATE assignments too (not just INSERT). `shortcut: linear scans; P5 ART replaces` | P2 CT-03/§4.7 | M |
| P7-14 | ALTER TABLE completion | add/drop/rename only | §2.1.4/§2.2; oracle: ALTER COLUMN TYPE ... USING works, SET DEFAULT persists to future inserts, ADD PRIMARY KEY validates existing data (`Data contains duplicates...`), DROP CONSTRAINT NotImplemented | Extend `AlterAction`: `AlterColumnType { ty, using_ }` (rebuild column with cast expr per row), `SetDefault/DropDefault/SetNotNull/DropNotNull`, `AddConstraint` (PK/UNIQUE validate rows; CHECK → NotImplemented matching 2.0.1), `DropConstraint` → NotImplemented text. Undo via P2 `TableUpdated` | P2 ST-24 | M |
| P7-15 | DROP CASCADE / RESTRICT | absent | out_oracle [drop_cascade]: schema/type drop blocked with `Dependency Error: Cannot drop entry ... entries that depend on it.` + `Use DROP...CASCADE to drop all dependents.`; CASCADE drops contents | P2 CT-09 builds deps graph + `check_drop`. P7: exec passes `cascade` through; CASCADE = recursive drop of dependents (schema→tables, type→columns, table→indexes); RESTRICT = block. Error class `Dependency` (P2 adds `DbError.Dependency`) | P2 CT-09 | S/M |
| P7-16 | SEMI / ANTI join exec | plan nodes exist; **parser silently misparses as INNER with alias** (P2 §0/QG-06 — wrong results) | oracle: SEMI = left rows with ≥1 match; ANTI = no match | P2 QG-06 fixes parse. P7: verify `run_join` Semi/Anti semantics against oracle (probe `a ANTI JOIN b USING (x)` → `[1]`), add tests; no new machinery (plan.JoinKind.Semi/Anti already plumbed) | P2 QG-06 | S |
| P7-17 | POSITIONAL JOIN | absent | oracle: zip by row index, NULL-pad to longest (probe row: `(None,None,3,300)` tail) | `JoinKind.Positional`: exec zip both sides by index (reuse full-outer logic), no ON. Parser P2 QG-06 | P2 QG-06 | S/M |
| P7-18 | ASOF JOIN (+ LEFT) | absent; silent misparse | oracle: inequality `ON b.t <= a.t`; LEFT variant NULL-pads | `JoinKind.Asof`: binder validates inequality condition; exec: per left row, best right match by inequality (sort right by key + binary search, or nested loop first pass — `shortcut: nested loop per left row, upgrade to sorted IEJoin in P3 if bench demands`). LEFT variant pads | P2 QG-05 | M/L |
| P7-19 | NEAREST JOIN / JOIN BY (TYPE ...) | absent | grammar only; oracle probe inconclusive (P2 QG-06) | parse-only (P2), binder NotImplemented; P7 defers until grammar/semantics verified | P2 QG-06 | defer |
| P7-20 | TABLESAMPLE / USING SAMPLE | absent | P2 QG-07 parse | `Node.Sample`/binder-lowered: bernoulli (per-row p), system (per-block), reservoir (fixed rows w/ seed); deterministic seed (DuckDB `REPEATABLE`). Percent on scan side is an optimizer case (`sampling_pushdown`) later | P2 QG-07 | M |
| P7-21 | PIVOT / UNPIVOT | absent | §2.2 pivot | Binder lowers PIVOT to Aggregate: group keys = GROUP BY/passthrough cols; generated per-value projection `sum(amt) FILTER (WHERE yr = 2020)` per IN value or distinct-value scan (statement form scans values first via bound subquery). UNPIVOT: union-projection of (name,value) pairs. Both statement + table-ref forms | P2 ST-22 parse | L |
| P7-22 | FROM-first | parse fails | oracle rows §2.2 | P2 QG-13 parses; binder maps to existing select pipeline (no exec change) | P2 QG-13 | S |
| P7-23 | LIMIT %/PERCENT/FETCH/LIMIT ALL | parse fails | oracle: `LIMIT 50%` → 2 of 4 (ceil rounding), `FETCH FIRST/NEXT n ROWS [ONLY]`, `LIMIT ALL` | `LimitClause` (P2 QG-12); exec `run_limit` gains percent mode: `ceil(n * rows / 100)` (verify rounding against oracle with odd counts), ALL = no limit | P2 QG-12 | S |
| P7-24 | Set-op BY NAME exec | parse fails | oracle: name-aligned union, NULL-fill, ordered name union | P2 QG-17 binder aligns schemas; exec unchanged (`run_setop` on aligned rels) | P2 QG-17 | S |
| P7-25 | EXPLAIN / EXPLAIN ANALYZE / FORMAT JSON | none (bux-only renderer) | §2.1.15 shapes | `Statement.Explain` (P2 ST-17 parse); P7 renders the bound plan through a shared `planner/explain.blood` (extract from `bux_backend/backend.blood:567-640`), wraps as 2-col Values rel (`explain_key/explain_value`); ANALYZE requires P3 timing hooks — P7 returns plan text with `analyzed_plan` key and P3 fills timings; JSON format = flat-node rendering. EXPLAIN of DML wraps the statement | P2 ST-17, P3 for ANALYZE timings | M |
| P7-26 | DESCRIBE / SHOW / SUMMARIZE shapes | none | §2.1.15: 6-col DESCRIBE, 12-col SUMMARIZE (empty table → NULL stats, count 0) | P2 S5c owns lowering; P7 verifies exact column contracts + SUMMARIZE stats computation via existing aggregates (min/max/avg/std/quantiles; approx_unique → exact count distinct first, `shortcut: approx_unique returns exact distinct count until P4 W6 lands`) | P2 S5c | S/M |
| P7-27 | Optimizer passes v1 | projection pruning only | 47 names in oracle | Implement, in order of leverage for slt/bench, registered under matching names for `duckdb_optimizers()` parity: `expression_rewriter` (constant folding, comparison normalization), `filter_pushdown` (into joins/scans — currently only constant masks at exec), `unused_columns` (generalize prune_stmt beyond ScanFile), `limit_pushdown` (top-N into sort), `common_subexpressions` (dedupe eval exprs per Project), `reorder_filter`, `empty_result_pullup`. Gate each with bench (q6 no >10% regression) + EXPLAIN text showing the shape | P3 (framework overlap — coordinate: P3 owns vectorized runtime; P7 owns correctness-shaped passes) | L |
| P7-28 | Prepared statement execution | none | §2.1.3 + P2 ST-34 | P2 stores PREPARE AST/SQL; EXECUTE rebinds with `Expr.Param` values (no plan cache — `shortcut: rebind per EXECUTE, P3 adds plan cache`); DEALLOCATE drops; `duckdb_prepared_statements()` 4 cols (name, statement, parameter_types, result_types) via P2 S5c metadata; missing-param error text per P2 ST-34 | P2 ST-34, P3 cache | M |
| P7-29 | Table functions boundary (W7) | binder whitelist only (`bind.blood:1495-1569`) | `query('SELECT ...')` / `query_table('t')` work in oracle | `query` = parse+bind SQL string at bind time (view-like recursion guard); `query_table` = resolve relation by name; both are binder features, registered in W7's table-function wave. Named-arg option plumbing lands with W7/W6 | P2 QG-15/16, W7 | S/M |
| P7-30 | GROUP BY ALL / ORDER BY ALL | binder error | oracle works | P2 QG-09 binder expansion (no exec); P7 verifies group-key ordering/dedup parity | P2 QG-09 | S |
| P7-31 | DISTINCT ON | parse fails | oracle: first row per key after ORDER BY | P2 QG-26 parse; binder lowers to window row_number() partitioned by ON-keys ordered by query ORDER BY, filter rn=1 (reuses existing window exec) | P2 QG-26 | M |
| P7-32 | WINDOW clause / named windows | parse fails | oracle works incl. `OVER (w ORDER BY b)` | P2 QG-11 parse+bind; exec unchanged (existing `run_window` handles specs) | P2 QG-11 | S |
| P7-33 | Star modifiers / COLUMNS(*) | parse fails | oracle works | P2 QG-08/EX-15 binder expansion (no exec change) | P2 QG-08 | S |
| P7-34 | CREATE TABLE AS WITH NO DATA / column list | parse fails | oracle: `WITH NO DATA` → 0 rows schema-only; `(col1,col2) AS` renames; typed cols → parser error | P2 ST-25 parse; exec: skip `run_rel` when `with_data=false`, take schema only; CTAS column list = rename projection | P2 ST-25 | S |
| P7-35 | TRUNCATE shape | works, returns `Count` row of truncated rows | returns a `Count <number of truncated rows>` row; CASCADE parses → NotImplemented | Exec returns `.Rows` with the count of truncated rows via shared `count_outcome`; CASCADE/RESTRICT binder NotImplemented; TRUNCATE records undo (P7-08) | P2 ST-30 | S |
| P7-36 | Qualify/order parity nits | QUALIFY accepted without window fn (2.0.1 rejects) | P2 QG-10 | P2 owns binder check; P7 regression-test | P2 QG-10 | S |

---

## 4. Implementation design notes

### 4.1 Shared DML-join infrastructure (P7-01/02/03)

One helper in `exec/exec.blood`:

```blood
// Join target rows (with implicit rowid u64 col) against a source rel under
// `cond`; returns (joined rows, target rowid, source cols). Reuses run_join
// machinery; used by UPDATE FROM, DELETE USING, MERGE.
priv fn dml_join(cat, schema, target: Table, sources: Vec<Rel>, cond: Option<Expr>,
                 outer: [Value]) -> (Vec<Column>, Vec<u64>, u64)
```

- Binder gives target rows a hidden `rowid` column (u64) appended to the target schema;
  exec maps rowids back to batch indices. No catalog storage change (rowid = batch index;
  in-memory only, P5 MVCC will replace with real row identifiers).
- UPDATE: group joined rows by rowid preserving first source match (probe §2.1.11),
  evaluate assignments against the joined row (source refs visible, matching oracle
  `SET b = s.b`), keep atomic full-batch rebuild like the current Update arm; Count row
  = joined matched rows.
- RETURNING on UPDATE FROM evaluates per joined row (probe shows duplicated target rows
  for multi-match) — matches oracle; unchanged.
- DELETE USING: collect matched rowids once per target row, split kept/deleted (current
  Delete arm shape); Count row = distinct deleted target rows (duplicate source matches
  counted once).

### 4.2 MERGE (P7-03)

`Statement.Merge { target, using_: Rel, on: Expr, clauses: Vec<MergeClause>, returning }`.
Exec: build the P7-01 join with a `merge_action` pseudo-column:
`WHEN MATCHED THEN UPDATE/DELETE` → matched rows in clause order;
`WHEN NOT MATCHED THEN INSERT` → source-only rows; `WHEN NOT MATCHED BY SOURCE THEN
DELETE/UPDATE` → target-only rows. Clause evaluation order matches SQL semantics (first
satisfied clause wins per row). **Unverified**: multiple-match error text; probe
`MERGE` with duplicate ON matches against the oracle before locking behavior.

### 4.3 Recursive CTE (P7-10)

Implemented in `planner/bind.blood`, `planner/plan.blood`, `exec/exec.blood`.

Binder: for `WITH RECURSIVE`, a CTE body whose top node is UNION/UNION ALL (not BY
NAME) is split at the top-level union chain: the left subtree is the anchor (multi-
anchor chains stay a plain `SetOp` tree) and the rightmost term is the recursive
member. Column arity must match (`Set operations can only apply to expressions with
the same number of result columns`), declared names must be unique (DuckDB wording),
and the recursive term is cast to the anchor's column types (anchor types win:
`SELECT 1 UNION ALL SELECT n+0.9` yields INTEGER `1,2,3`). If the body never
references the CTE it is still bound under the recursive type-casting rule (matching
2.0.1), then lowered to a normal `SetOp`. References to `r` (including qualified
`r.n`, aliases, and two self-joins in one FROM) bind as `Node.WorkTable("r")`;
recursive references are legal only after the anchor, in the rightmost branch and only
for UNION/UNION ALL. Anything else (single SELECT, INTERSECT/EXCEPT, UNION BY NAME,
non-final arm) raises `Binder Error: Circular reference to CTE "r", use WITH
RECURSIVE to use recursive CTEs.`; a non-recursive `WITH` self-reference raises the
same error. Non-recursive CTEs may be mixed in `WITH RECURSIVE` and earlier CTEs are
visible to later bodies (forward references fail as `Table with name ... does not
exist` at bind time). SEARCH/CYCLE clauses remain parser errors (syntax error).
New nodes: `Node.RecursiveCte { name, anchor, recursive, union_all }` and
`Node.WorkTable { name }` (`plan.blood`).

Exec (`run_recursive_cte`): materialize the anchor into the output and working table,
then loop:

```
work = eval(anchor); emit anchor rows; seen = emitted row keys
while work not empty:
    rel = subst_work_rel(recursive, name, work)   # WorkTable -> Values(work rows)
    rows = eval(rel)
    if UNION ALL: emit all rows
    if UNION: emit only rows whose make_row_key is not in seen (all accumulated rows)
    work = emitted rows
```

This matches 2.0.1 probes: UNION ALL streams duplicates, UNION dedups against every
previously emitted row (cycles terminate), emitted order is breadth-first per
iteration (no order guarantee in the oracle's unordered output, but single-anchor
recursion is BFS). Aggregates, windows, GROUP BY, DISTINCT and self-joins inside the
recursive member work because the whole recursive Rel is rewritten before each run.
The oracle rejects ORDER BY/LIMIT/OFFSET inside a recursive member at parse time, so
only the outer query may order/limit. There is **no arbitrary recursion cap**:
non-terminating UNION ALL chains materialize lazily only as far as the outer query
consumes them in 2.0.1 (which streams), whereas bloodduck materializes each iteration
eagerly, so an outer LIMIT over an unbounded recursive CTE does not short-circuit
(shortcut: eager recursive working table, add demand-driven iteration if outer LIMIT
over non-terminating recursion becomes required).

`CREATE RECURSIVE VIEW` is accepted in oracle token order (`CREATE [OR REPLACE]
RECURSIVE VIEW rv(a) AS ...`); binder support stores an equivalent `WITH
RECURSIVE "<name>" (<cols>) AS (<body>) SELECT <cols> FROM "<name>"` view SQL for
lazy rebinding.

### 4.4 Transactions + DML CTE atomicity (P7-08/09)

P2 S5d owns `TxnState` undo. P7 adds on top:
- `aborted` flag in `TxnState`; every `execute` checks it first (error class
  `.TransactionContext`, text per §2.1.10); ROLLBACK clears.
- DML CTEs run each mutation arm inside the active undo log, so a mid-CTE error rolls
  back the whole statement — matches DuckDB statement-level atomicity. CTE relations
  from RETURNING are materialized before the outer query runs (they are already
  computed by the time the outer query binds them).

### 4.5 Constraint enforcement placement (P7-13)

All checks are pure functions over `(Table, Vec<Value>)` row + `Vec<TableConstraint>`
(P2 CT-03 metadata): `enforce_insert(t, row)`, `enforce_update(t, old, new)`. Called from
Insert/Update arms before the batch swap (atomicity preserved — a failing row aborts
before any mutation, matching the current Update design comment in plan.blood). FK: on
child insert/update verify parent key exists; on parent delete/update-of-key scan child
tables (catalog-wide; index later in P5). Error texts from §2.2 probes (verify each with
slt regexes — several `error_message_mismatch` rows in insert/ create/ shards are these).

### 4.6 Optimizer pass framework (P7-27)

BUT keep it small: a `Vec<fn(Rel) -> Rel>` pipeline in `planner/plan.blood`-adjacent new
file `planner/optimize.blood`, run post-bind pre-exec. Passes are pure Rel→Rel rewrites;
`EXPLAIN` renders post-optimization plan (matches oracle showing pushed plans). Do NOT
build a rule registry, cost model, or stats propagation — that's P3. Register implemented
names in the static `duckdb_optimizers()` table (P2 S5c).

---

## 5. Sequencing (slices with gates)

Prerequisites: P2 S0/S5a/S5b (catalog, constraints metadata, DML parse) and P2 S5d
(txn undo) land first. Coordination: `exec/exec.blood` is also touched by P2 S7 and P3 —
P7 slices must be sequenced with those lanes (disjoint functions, shared file: agree on
arm boundaries; P7 owns DML/join/MERGE/CTE arms, P2 S7 owns error-message parity sweeps,
P3 owns operator internals).

| Slice | Content | Size | Test gate (must pass to land) |
|---|---|---|---|
| **P7-A** | UPDATE FROM + DELETE USING exec (P7-01/02/07), qualified-name DML | M | parity cases (multi-match, RETURNING, tuple SET); slt `update/test_update_from` result_mismatch 9 → target +9 (parse 10 are P2); `delete/test_delete` +1; blood test exec; bench unchanged (no hot path) |
| **P7-B** | Transactions on top of P2 S5d: abort semantics, TRUNCATE undo, txn probes (P7-08) + ON CONFLICT/OR-*/DEFAULT VALUES/BY NAME exec (P7-04/05/06) | M | oracle probes as parity cases (§2.1.10/13/12); slt `insert` +3-5; `create` txn rows; robustness (error-in-txn inputs) |
| **P7-C** | Recursive CTE + MATERIALIZED + recursive views (P7-10/11) | L | slt `cte` shard: recursive rows in test_cte/test_cte_in_cte → target +8-12 of the 31; recursive-view parity case; cycle/depth robustness tests |
| **P7-D** | DML CTEs (P7-09) | M | parity cases `WITH d AS (DELETE...) SELECT`; txn rollback of failed DML CTE; slt cte residual |
| **P7-E** | Sequences eval (P7-12) + constraint exec depth (P7-13) + ALTER completion (P7-14) + DROP CASCADE (P7-15) | L | sequence probes (§2.1.14) as parity; FK restrict/delete+update-of-key parity; ALTER probes §2.1.4; slt `create` shard +8-10 (constraints/alter messages); **no slt sequences** (corpus has none) |
| **P7-F** | MERGE exec (P7-03) + SEMI/ANTI verify (P7-16) + POSITIONAL/ASOF (P7-17/18) | M/L | MERGE parity incl. merge_action RETURNING; join probes §2.2 as parity (incl. ANTI = `1` case from P2 §0); slt `join` +3-6 |
| **P7-G** | PIVOT/UNPIVOT (P7-21), sampling (P7-20) | M/L | parity vs oracle PIVOT shapes (both syntaxes); seed determinism test; slt 0 (not in corpus) |
| **P7-H** | EXPLAIN/DESCRIBE/SUMMARIZE shapes (P7-25/26) + optimizer v1 (P7-27) + prepared EXECUTE (P7-28) + W7 boundary (P7-29) | L | EXPLAIN shape snapshot tests (2-col, physical_plan); DESCRIBE/SUMMARIZE 6/12-col snapshot vs oracle; slt filter/order residuals + optimizer-gated EXPLAIN; bench q6 before/after each optimizer pass (no >10% regression) |

Expected slt trajectory: baseline 356 → P2 lands ~450-480 (P2 §6.3) → P7-A..E add
~+25-40 → P7-F..H +~10 → realistic P7-exit **~480-510 (84-89%)**. Every slice runs the
full gate set from the parity plan (blood check/test, parity.py, parity_v02.py,
robustness.py, sqllogictest.py --json, bench when exec touched), fresh reviewer APPROVE.

Sequencing rationale: A/B first — they unlock the biggest failmap items (update 19,
insert/create messages) and are independent of parser-lane work landing after P2 S5b.
C before D (DML CTEs reuse recursive-CTE materialization). E is broad but shallow per
item. F/G/H can interleave with P3 as long as `exec` arm boundaries are respected.

---

## 6. Unverified / open items

1. **MERGE multiple-match behavior** (same target row matching >1 source row):
   resolved by probes — 2.0.1 does not error; Count counts every target×source pair,
   UPDATE/INSERT RETURNING emit per pair, matched DELETE RETURNING collapses duplicate
   pairs to one row per (target row, fired DELETE clause), and multi-target
   duplicate-source UPDATE final rows are internal-order-dependent (declared residual in
   §8.5; bloodduck keeps the first source match).
2. **UPDATE FROM first-match** (§2.1.11): probes with both source insertion orders stored
   the first inserted matching source row; goldens cover both orders (still avoid relying
   on arbitrary join order beyond these deterministic inputs). Count row = joined matches.
3. **Typed `PREPARE p(INT) AS`**: oracle probe hit the Python API path
   (`TypeList ... has not been implemented`) — verify via the 2.0.1 CLI/`bloodduck`-style
   harness before matching.
4. **UNION ALL recursive CTE infinite loop behavior**: resolved — 2.0.1 has no depth
   guard; a non-terminating chain runs forever on a full materialize (`SELECT * FROM r`)
   except that an outer LIMIT can stop the stream because 2.0.1 iterates lazily.
   bloodduck intentionally adds no arbitrary cap (matching "runs forever"); it
   materializes each working iteration eagerly, so an outer LIMIT over an unbounded
   recursive CTE does not short-circuit (documented shortcut in §4.3).
5. **`TRUNCATE` result row**: resolved — 2.0.1 returns a `Count` row with the number of
   truncated rows (0 when empty); bloodduck shares `count_outcome` with DML Count rows
   (P7-35). Parity harness reads the last query block via start/end markers.
6. **`LIMIT %` rounding** (ceil vs round) with odd row counts: probe with 5 rows/10%.
7. **QUALIFY/GROUP BY ALL edge ordering** (duplicate aliases, aggregates mixed with
   plain exprs): P2 QG-09/QG-10 note rules; probe matrix before P7-30 tests.
8. **ASOF LEFT unmatched-row NULL padding type inference** (probe showed NULLs; exact
   column types not captured).
9. **EXPLAIN ANALYZE timing source** — requires P3 profiling hooks; P7 can only emit the
   key/shape, not timings.
10. **`duckdb_optimizers()` ordering** — static list must match oracle order? Probe only
    captured the 47-name set, not whether order matters to tests.
11. **`SUMMARIZE` of a view / `DESCRIBE` of a view**: probed tables only.
12. **Savepoint/SAVEPOINT**: parse error in 2.0.1 (P2 §4.6); no savepoint work anywhere.

## 7. Evidence index

- Oracle probes: `/tmp/p7probe/out_oracle.txt` (25 scenarios), `/tmp/p7probe/out_oracle2.txt`
  (8 scenarios); scripts `probe_oracle.py`, `probe_oracle2.py` in the same dir.
- buckdb probe: `/tmp/p7probe/out_buckdb.txt` (28 scenarios, `probe_buckdb.py`).
- P2 ledger cross-refs: ST-21/24/25/27/28/29/30/34, QG-01..17/26, EX-15, CT-01/03/06/09,
  P2 §0 (audit corrections), §4.5-4.9, §6.3 (failmap).
- slt baseline: `docs/v20-p0-slt.md` (356/573; CI gate `pass >= 356`).

---

## 8. Slice B implementation: ON CONFLICT / OR REPLACE / OR IGNORE (P7-04)

Status: **landed** (2026-12-25) in `planner/plan.blood`, `planner/bind.blood`
(INSERT/on-conflict sections only), `exec/exec.blood`, `planner/planner_tests.blood`,
`exec/exec_tests.blood`, `tests/cases_p7.py`.

### 8.1 Oracle probe matrix (DuckDB 2.0.1, Python API)

| Probe | 2.0.1 behavior |
|---|---|
| ON CONFLICT/OR-* on table without PK/UNIQUE | explicit target → Binder `The specified columns as conflict target are not referenced by a UNIQUE/PRIMARY KEY CONSTRAINT or INDEX`; bare target/OR REPLACE/OR IGNORE → Binder `There are no UNIQUE/PRIMARY KEY constraints that refer to this table, specify ON CONFLICT columns manually` |
| Unknown target column | Binder `Table "t" does not have a column with name "z"` (with suggestion line) |
| `ON CONFLICT ON CONSTRAINT name` | NotImplemented `ON CONSTRAINT conflict target is not supported yet` (both existing and missing names) |
| Target `WHERE` after columns | Binder `ON CONFLICT WHERE clause is only supported in DO UPDATE SET ... WHERE ...` + second line about partial indexes; validated after target-key resolution |
| Target matches key | Order-insensitive (`(b,a)` matches PK(a,b)); duplicate target columns collapse (`(a,a)` matches PK(a)); partial composite target is rejected |
| Bare DO UPDATE / OR REPLACE with multiple unique keys | Binder `Conflict target has to be provided for a DO UPDATE operation when the table has multiple UNIQUE/PRIMARY KEY constraints` (OR REPLACE reports the same) |
| Bare DO NOTHING / OR IGNORE with multiple keys | Allowed; conflicts on any key skip |
| Targeted conflict + conflict on another unique key | Non-target unique violation errors `Duplicate key "b: 10" violates unique constraint.` (DO NOTHING does **not** swallow it) |
| DO NOTHING / OR IGNORE skipped row | Count `0`; omitted from RETURNING |
| DO UPDATE | Count `1`; RETURNING shows updated row; SET expressions evaluate simultaneously against old target row; unqualified names prefer target row, `excluded.*` / `t.*` accepted case-insensitively; assignments may change the key and then re-validate uniqueness |
| DO UPDATE `... WHERE` | Evaluated per conflicting row against target + excluded; false skips (Count `0`, RETURNING empty, table unchanged) |
| Multi-row incoming, duplicate key | First incoming row per conflict key wins for DO UPDATE/DO NOTHING/OR REPLACE; Count counts affected rows (e.g. update + insert = `2`) |
| Multi-row DO UPDATE key change | Probes/validates against the pre-statement snapshot, not earlier mutated rows: existing `(1,10)`, incoming `(1,20),(11,30) ON CONFLICT (a) DO UPDATE SET a=11` → `Constraint Error: PRIMARY KEY or UNIQUE constraint violation: duplicate key "11"` (composite `"9, 9"`); collision with an untouched existing row stays detailed `Duplicate key "a: 2" violates primary key constraint.`; assigning any key column marks the row for the bulk message, while a non-key update leaves the old index entry detailed |
| OR REPLACE subset column list | Existing `(1,10,100)`, `INSERT OR REPLACE INTO t(a,b) VALUES (1,20)` → `(1,20,100)` (omitted columns copied from the replaced row); new rows get NULL for omitted columns; duplicate incoming keys keep the first row |
| Table named `excluded` | Any column ref in DO UPDATE SET/WHERE (qualified `excluded.col` or unqualified `col`) → `Binder Error: Ambiguous reference to table "excluded" (use: excluded or main.excluded)`; literal-only SET (no column refs) and `DO NOTHING` still work |
| RETURNING failure atomicity | A failing RETURNING expression (e.g. `RETURNING CAST('x' AS INT)`) leaves constrained INSERT / ON CONFLICT / OR REPLACE unchanged, matching non-key INSERT |
| DO UPDATE subquery | Scalar/IN/EXISTS subqueries in DO UPDATE SET or WHERE → `Binder Error: DO UPDATE SET clause cannot contain a subquery` |
| Sentinel type name | Quoted `CREATE TYPE "\x1fbd:constraints" AS ENUM ('x')` is a normal user type before/after `CREATE TABLE ... PRIMARY KEY` and cannot corrupt key labels; duplicate keys still report `Constraint Error` |
| Missing target/SET column | Binder errors append `Did you mean: "a", "b", ...`; duplicate-key errors use the `Constraint Error` kind |
| OR REPLACE | Deletes conflicting row(s), inserts new row; Count `1`; RETURNING returns inserted row; duplicate incoming keys keep first |
| OR IGNORE | Skips conflicting rows on any key, returns inserted rows/COUNT |
| NULL unique key | Does not conflict (`UNIQUE`, multiple NULL rows insert; ON CONFLICT treats NULL key as non-conflicting) |
| Plain INSERT into PK/UNIQUE table | Single-row existing conflict: `Duplicate key "a: 1" violates primary key constraint.` or `... violates unique constraint.`; same-batch duplicate: `PRIMARY KEY or UNIQUE constraint violation: duplicate key "2"` (composite `"1, 1"`); statement atomic |
| `CREATE TABLE` constraints | Column `PRIMARY KEY`/`UNIQUE` and table `PRIMARY KEY(...)`/`UNIQUE(...)` accepted (2.0.1 also accepts named constraints; ON CONSTRAINT still NotImplemented) |

### 8.2 Design taken

- `plan.blood`: `TableKey` (columns + primary flag), `ConflictPlan` (`target: Vec<u64>` +
  `ConflictAction::{DoNothing, DoUpdate{assignments, where_}, Replace, Ignore}`), and
  `keys`/`conflict` fields on `Statement.CreateTable`/`Statement.Insert` (defaulted so
  callers stay source-compatible). Target indices are table-column indices; conflict
  SET/WHERE expressions use flat slots `0..w-1` = old target row, `w..2w-1` = excluded row.
- Constraints storage: old `types.Table` has no constraint slot (and `types` is outside
  this slice's ownership), so the binder emits `TableKey`s on `CreateTable` and exec
  persists them as labels in a sentinel `Catalog.enums` entry (`\u{0}bd:constraints`,
  NUL-prefixed so quoted SQL type names such as `"\x1fbd:constraints"` are ordinary
  user types and cannot collide/leak). Drop table removes labels; rename table rewrites
  them; drop column clears that table's labels (indices would shift). `shortcut: sentinel
  enum metadata, replace with types.Table constraints when P2 CT-03 lands on the in-memory
  catalog`.
- Binder (`bind_conflict`): validates target columns/key match, bare/multi-key rules,
  target-WHERE, ON CONSTRAINT NotImplemented; builds conflict scope as target source +
  `excluded` source with target columns registered as `using_cols` so unqualified names
  resolve to the target row while `excluded.x` resolves to the incoming row. Supports
  single and tuple assignments and WHERE expressions, casts to target column types.
  DO UPDATE SET/WHERE reject subqueries (`DO UPDATE SET clause cannot contain a subquery`);
  a table named `excluded` rejects any column reference (qualified or unqualified) as ambiguous; unknown target/SET
  columns append `Did you mean:` suggestions; `Statement.Insert.omitted` carries target
  indices left out by an explicit column list for OR REPLACE.
- Exec (`run_insert_with_keys`): row-major working copy, commits atomically at end;
  linear conflict scan (`shortcut: linear conflict probe, P5 ART index makes it O(log n)`);
  incoming conflict-key dedupe (first wins); DO NOTHING/IGNORE/REPLACE/DO UPDATE with
  WHERE + excluded evaluation. DO UPDATE probes a pre-statement snapshot plus earlier
  inserted rows, so earlier key-changing updates are not seen as conflicts; OR REPLACE
  copies omitted columns from the replaced row; constraint validation after mutations
  emits `Constraint Error` with the detailed message when either colliding row is an
  untouched existing row and the bulk `PRIMARY KEY or UNIQUE constraint violation`
  message when both are inserted/new or one had its key columns assigned in this
  statement; RETURNING evaluates over affected post-write rows
  BEFORE the catalog batch is committed (a failing RETURNING expression leaves the table
  unchanged); Count = affected rows. Plain inserts into constrained tables go through the
  same atomic validation path.
- Deferred (not slice B): UPDATE/DELETE uniqueness enforcement, NOT NULL/PK-null checks,
  CHECK/FK/default/generated column constraints, `ON CONSTRAINT` (2.0.1 itself returns
  NotImplemented), separate conflict-target `WHERE`/partial indexes (2.0.1 rejects).
- Goldens: 52 `p7_oc_*`/`p7_pk_*`/`p7_unique_*` cases plus 2 updated OR-Replace/Ignore
  guards, and 17 P7-B review-fix cases in `tests/cases_p7.py` (OR REPLACE subsets,
  snapshot key collisions and bulk/detailed message rules, excluded ambiguity, DO UPDATE
  subquery rejection, RETURNING atomicity, sentinel quoted type), all validated with
  `tests/parity_v02.py --check-duckdb` on 2.0.1.

### 8.3 Slice B gates

Isolated snapshot (`HEAD 08bd588` + owned files `planner/bind.blood`,
`planner/plan.blood`, `exec/exec.blood`, `planner/planner_tests.blood`,
`exec/exec_tests.blood`, `tests/cases_p7.py`, `types/types.blood` (ErrorKind only),
docs + `tests/fixtures/out.csv`; sibling in-flight cli/storage worktree edits,
`gen/MANIFEST`, `.git`/`.blood` excluded):

- `blood check` → ok
- `blood test types` → 85/85 passed
- `blood test parser` → 137/137 passed
- `blood test planner` → 77/77 passed
- `blood test exec` → 87/87 passed
- `blood build cli -o bloodduck-bin` → ok
- `python3 tests/parity.py` → 139 cases, exit 0 (138 passed + 1 known 2.0.1 XFAIL)
- `python3 tests/parity_v02.py --check-duckdb` → 1613/1613 cases valid on 2.0.1
- `python3 tests/parity_v02.py` → 1613/1613 passed, exit 0
- `python3 tests/robustness.py` → 270/270 checks passed (37 finding checks, 181
  mutated-file smoke, 51 malformed-SQL smoke)
- Hostile DML sweep (59 ON CONFLICT/OR-* malformed/edge queries against snapshot binary)
  → 59/59 clean, 0 traps/crashes

### 8.4 Slice C (P7-C recursive CTE) evidence and gates

Oracle probes (DuckDB 2.0.1, subprocess per query with timeout) established:
- **Dedup/streaming**: `UNION ALL` emits duplicates and iteration batches in breadth-first
  order; `UNION` dedups each candidate against all accumulated rows (including anchor),
  so cycles terminate; a duplicate emitted inside one recursive batch is dropped.
- **Anchors and arm position**: only the rightmost union term is recursive; the left
  subtree may be a multi-anchor UNION/UNION ALL tree (`1 UNION ALL 10 UNION ALL n+1`).
  A self-reference in any non-final arm, under INTERSECT/EXCEPT/single SELECT, or under
  `UNION ALL BY NAME` raises `Binder Error: Circular reference to CTE "r", use WITH
  RECURSIVE to use recursive CTEs.`. Non-recursive `WITH` self-reference raises the same.
- **Types/names**: anchor column types win and the recursive term is cast to them
  (`1 UNION ALL n+0.5` → INTEGER truncation; DECIMAL/BIGINT/DOUBLE anchors preserved);
  aliases are positional, extra alias names are ignored, missing aliases take column
  names from the value; duplicate declared names error `table "r" has duplicate column
  name "a"`; arity mismatch errors `Set operations can only apply to expressions with
  the same number of result columns`.
- **Non-recursive part**: a `WITH RECURSIVE` body without a self-reference still applies
  anchor-type casting (`SELECT 1 UNION ALL SELECT 2.5` → `1,3`); plain CTEs may be mixed
  in `WITH RECURSIVE` and nested `WITH` inside recursive bodies works; forward references
  to later CTEs fail with `Table with name ... does not exist`.
- **Member contents**: GROUP BY/aggregates, DISTINCT, window functions, and two references
  to the working CTE in one FROM all bind and execute; correlated recursive CTEs see outer
  columns. ORDER BY/LIMIT/OFFSET inside a recursive member are rejected by the parser
  (`ORDER BY in a recursive query is not allowed`, `LIMIT or OFFSET in a recursive query
  is not allowed`). SEARCH/CYCLE clauses are parser syntax errors in 2.0.1; kept as parser
  errors (honest unsupported, no planner node).
- **Termination**: no depth guard in 2.0.1; a non-terminating UNION ALL chain runs
  forever when fully materialized. bloodduck adds no cap. Known gap: outer LIMIT over an
  unbounded recursive CTE does not short-circuit because bloodduck materializes each
  working iteration eagerly (oracle streams); finite outer LIMIT/OFFSET/ORDER BY match.

Implemented: `Node.RecursiveCte`/`Node.WorkTable` in `planner/plan.blood`; recursive CTE
binding (split anchor/rightmost recursive arm, column/type rules, errors, recursive view
wrapper) in `planner/bind.blood`; iterative working-table executor with AST substitution
(`run_recursive_cte`, `subst_work_*`) and dispatch in `exec/exec.blood`; renderer
exhaustiveness arms for the two new nodes in `bux_backend/backend.blood` (mechanical,
outside the slice-owned list but required for full `blood check`). Unit tests added to
`planner/planner_tests.blood` and `exec/exec_tests.blood`; 53 oracle-valid `p7_rec_*`
goldens added to `tests/cases_p7.py` (39 result cases + 14 error cases).

Known gap / deferred: SEARCH/CYCLE and outer-LIMIT lazy streaming deferred as above.
Forward references in an unused earlier CTE fail eagerly at bind time (oracle is lazy
and only errors when the forward-referencing CTE is actually used). `CREATE RECURSIVE
VIEW` uses oracle token order (`CREATE [OR REPLACE] RECURSIVE VIEW rv(a) AS ...`);
recursive-view unit tests and binder/exec support cover that syntax.

Isolated snapshot validation (`HEAD a155457` + owned files + `tests/fixtures/out.csv` +
the mechanical `bux_backend/backend.blood` renderer arms; sibling cli/storage/gen/Git
worktree edits excluded):

- `blood check` → ok
- `blood test parser` → 137/137 passed
- `blood test planner` → 78/78 passed
- `blood test exec` → 88/88 passed
- `blood build cli -o bloodduck-bin` → ok
- `python3 tests/parity.py` → 139 cases, exit 0 (138 passed + 1 known 2.0.1 XFAIL)
- `python3 tests/parity_v02.py --check-duckdb` → 1666/1666 cases valid on 2.0.1
- `python3 tests/parity_v02.py` → 1666/1666 passed, exit 0 (53 new recursive cases)
- `python3 tests/robustness.py` → 270/270 checks passed (37 finding checks, 181
  mutated-file smoke, 51 malformed-SQL smoke)
- Hostile recursive SQL sweep (60 terminating/error malformed-edge queries against
  snapshot binary) → 60/60 clean, 0 traps/timeouts. Four deliberately non-terminating
  probe queries (`n+1` with no predicate; self-join `a.n<3`; EXISTS self-subquery;
  outer-LIMIT over IN self-subquery) are not count-terminating in bloodduck: the first
  three also run forever in 2.0.1, the last exposes the documented eager outer-LIMIT gap.

### 8.5 Slice F: MERGE execution (P7-03)

Status: **landed** in `planner/plan.blood` (`MergeKind`, `MergeClause`,
`Statement.Merge`), `planner/bind.blood` (`bind_merge`), `exec/exec.blood`
(`run_merge`, `merge_insert_vals*`), planner/exec unit tests and `tests/cases_p7.py`.
Parser `Stmt.Merge`/`MergeClause` and `parse_merge` were already present at HEAD.

Oracle probe matrix (DuckDB 2.0.1, scripts `/home/garrett/.hermes/cache/scratch/
probe_merge{,2,3,4}.py` plus `probe_merge_extra{,2,3}.py`, outputs
`probe_merge*_out.txt`):

| Probe | 2.0.1 behavior |
|---|---|
| Matched / unmatched clauses | `WHEN MATCHED [AND cond] THEN UPDATE SET .../DELETE/INSERT`; `WHEN NOT MATCHED [BY TARGET] [AND cond] THEN ...` (INSERT only; UPDATE/DELETE parser error `WHEN NOT MATCHED (BY TARGET) cannot be combined with UPDATE or DELETE actions - as there is no corresponding row in the target to update or delete.`); `WHEN NOT MATCHED BY SOURCE [AND cond] THEN UPDATE/DELETE/INSERT` |
| Clause priority | Per joined row, clauses evaluated in written order, first true condition fires; conditions may be FALSE/NULL (skip) or non-boolean casts (`AND 1` true, `AND 0` false, `ON 1` true, `ON NULL` false) |
| Duplicate unconditional clauses | Parser Error `Unconditional WHEN MATCHED clause was already defined - any following WHEN MATCHED clause would be unreachable` (same wording for `WHEN NOT MATCHED` and `WHEN NOT MATCHED BY SOURCE`); conditional clauses before are fine; any clause after an unconditional one errors |
| Scopes | ON and matched clauses see target + source (`t.a`, `s.b`, unqualified unique cols; ambiguous unqualified is Binder Error `Ambiguous reference to column name "a"`); NOT MATCHED (BY TARGET) condition/INSERT VALUES see source only (`Referenced table "t" not found!`); NOT MATCHED BY SOURCE condition/UPDATE/INSERT see target only (`Referenced table "s" not found!`); RETURNING sees target alias/name only plus `merge_action` |
| Aliasing | `MERGE INTO t AS tt USING s AS ss` / without AS; alias replaces original name in every scope and diagnostics; qualified `SET` LHS is Parser Error `Qualified column names in UPDATE .. SET not supported` |
| USING shapes | table, view, derived table (alias required for unqualified refs), `(VALUES ...) s(x,y)`, JOIN, same table with alias; `WITH ... MERGE` and `USING` table CTE work in 2.0.1 but `WITH` prefix is a parser AST gap here |
| INSERT forms | `INSERT [(cols)] VALUES (...)` (one row only; multiple rows parser error), column subset leaves omitted cols NULL, `DEFAULT` cell → NULL; bare `INSERT` inserts the source row positionally, including on `WHEN MATCHED`; bare `INSERT` on `WHEN NOT MATCHED BY SOURCE` is rejected by 2.0.1 because it expands the USING source columns outside the clause scope (source width == target width: Binder Error `Referenced table "memory.main.s" not found!`, or the source alias e.g. `"ss"`; source width != target width: width error first) — explicit `INSERT VALUES (...)` by source remains valid; width errors `Column name/value mismatch for insert on "t": expected N columns but M values were supplied` (with cols) / `table "t" has W columns but M values were supplied` (without) |
| UPDATE forms | SET expressions evaluate against old target row + source; tuple SET incl. single-value broadcast; `SET DEFAULT` → NULL; duplicate SET column Binder Error; unknown SET column uses UPDATE wording (`Referenced update column z not found in table!`) |
| ON NULL | `t.a = s.a` does not match NULL keys; `IS NOT DISTINCT FROM` matches NULL keys; NULL source row can be inserted as NULL target row |
| Empty inputs | empty source runs BY SOURCE clauses over every target row; empty target inserts every source row; both empty → Count 0; no RETURNING → `Count` BIGINT = number of fired clause actions |
| Duplicate source matches | **No error** in 2.0.1 (no "Merge error"); Count counts every fired target×source pair; matched UPDATE and INSERT RETURNING emit one row per pair; matched DELETE RETURNING collapses to one row per (target row, fired DELETE clause), e.g. 1 target × 2 source DELETE RETURNING = 1 row while Count = 2, 2 targets = 2 rows while Count = 4; two distinct DELETE clauses each fire = 2 rows; any DELETE removes the row; repeated inserts append per pair. Final row for duplicate-source single-clause UPDATE: a single target row keeps the first source match (stable: 1t×2s/3s → 10); with multiple target rows 2.0.1's final row is internal-order-dependent (2t×2s and 3t×2s → last source 20; 2t×3s and 2t×4s → first source 10; 3t×3s → last 30; reversing source insert order flips 2t×2s to 10) — bloodduck deterministically keeps the first source match, a declared residual (see Design) |
| Key columns | PK/UNIQUE updates validate against final rows (key swaps succeed); conflicts use `Constraint Error: Duplicate key "a: 2" violates primary key constraint.` / `... unique constraint.`; multiple new/same-key rows use `PRIMARY KEY or UNIQUE constraint violation: duplicate key "5"`; composite formatting `"a: 1, b: 2"` |
| RETURNING | `RETURNING *`, `RETURNING merge_action, *`, `merge_action` is VARCHAR (`UPDATE`/`INSERT`/`DELETE`), usable in expressions/aliases; DELETE returns old target row, UPDATE/INSERT new row; zero actions returns schema with 0 rows; failed expression rolls back (atomic); source columns rejected. Multiplicity: UPDATE/INSERT one row per fired action pair; matched DELETE one row per (target row, fired DELETE clause); BY SOURCE actions one row per target row |
| Errors | target view `Can only merge into base tables!`; missing target/source `Table with name ... does not exist!`; unknown INSERT col `Table "t" does not have a column with name "z"`; RETURNING unknown col reference error; `WHEN NOT MATCHED` target ref, `BY SOURCE` source ref errors as above |

Design taken:
- `Statement.Merge { table, source, on, clauses, returning }`; `MergeClause` carries
  matched/by_source/kind, condition, assignments (target column + bound expr) and
  `insert_exprs` (one expression per target column, target order, defaults filled).
  Expressions are bound in the local scope of their clause class: matched =
  target++source (source offset = target width), by-source = target only, by-target =
  source only. RETURNING is bound against target scope plus a synthetic `merge_action`
  VARCHAR column at index target_width (so star expansion still yields target columns
  only, and `merge_action` works in arbitrary expressions).
- `run_merge`: nested target×source join using `eval_join_cond` (same pattern as
  UPDATE FROM/DELETE USING; `shortcut: nested loop MERGE join, use hash join if large
  source tables demand it`), evaluates clauses in order per pair, increments the
  per-pair action count for every fired clause, and collects RETURNING rows: one per
  fired UPDATE/INSERT action pair, one per (target row, fired DELETE clause) because
  2.0.1 collapses duplicate matched DELETE pairs, and one per target row for BY SOURCE
  actions. Applies matched updates/deletes/inserts and by-source actions, then by-target
  inserts for source-only rows. Final state: any delete removes the target row; among
  multiple matched updates the highest clause index wins, ties keep the first source
  match. Declared residual: 2.0.1's final row for duplicate-source matched UPDATE with
  multiple target rows is internal-order-dependent (2t×2s/3t×2s → last source,
  2t×3s/2t×4s → first source, 3t×3s → last; reversing source insert order changes the
  result), while bloodduck deterministically keeps the first source match. Goldens
  cover only the stable single-target-row first-match case and avoid asserting that
  ambiguous multi-target final state. Key validation reuses `check_table_keys` on final
  rows with `is_new`/`modified` flags; RETURNING evaluates before commit so a failing
  expression leaves the table unchanged.
- Parser gaps left as-is (parser not owned by slice F, honest deferral):
  `MERGE ... INSERT DEFAULT VALUES` is parsed as leftover tokens (2.0.1 accepts it;
  `INSERT VALUES (DEFAULT, ...)` works); `WITH ... MERGE` has no CTE slot in
  `Stmt.Merge` (2.0.1 accepts); `WHEN MATCHED THEN INSERT` and bare `INSERT` are
  accepted and implemented for matched/not-matched clauses, while bare `INSERT` on
  `WHEN NOT MATCHED BY SOURCE` is rejected at bind time with 2.0.1's `Referenced table
  "memory.main.s" not found!` (source alias or width-error wording as probed); explicit
  `INSERT VALUES (...)` by source remains supported. Unknown source column wording
  differs slightly (`Referenced column "z" not found in FROM clause!` vs 2.0.1
  `Table "s" does not have a column named "z"`). `INSERT DEFAULT VALUES` / CTE MERGE
  remain parser-lane follow-ups.

Gates (isolated snapshot `HEAD fb38a25` + owned files `planner/{plan,bind,
planner_tests}.blood`, `exec/{exec,exec_tests}.blood`, `tests/cases_p7.py`,
`docs/p7-dml-sql-design.md`, `tests/fixtures/out.csv`, plus the parser-lane
`parser/*` oracle `CREATE RECURSIVE VIEW` token-order edit required by the updated
recursive-view tests; other sibling cli/render/storage/types/gen/.git/.blood edits
excluded):
- `blood check` → ok
- `blood test parser` → 140/140 passed (with parser-lane worktree edit; HEAD parser 137/137)
- `blood test planner` → 79/79 passed
- `blood test exec` → 89/89 passed
- `blood build cli -o bloodduck-bin` → ok
- `python3 tests/parity.py` → 139 cases, exit 0 (138 passed + 1 known 2.0.1 XFAIL)
- `python3 tests/parity_v02.py --check-duckdb` → 1775/1775 cases valid on 2.0.1
- `python3 tests/parity_v02.py` → 1775/1775 passed, exit 0 (109 `p7_merge_*` cases;
  6 new goldens for DELETE RETURNING multiplicity and BY SOURCE bare INSERT rejection)
- `python3 tests/robustness.py` → 270/270 checks passed
- Hostile MERGE sweep (97 malformed/edge queries against snapshot binary) → 97/97
  clean, 0 traps/timeouts/crashes

### 8.6 Parser-only slice #2: MERGE DEFAULT VALUES, WITH ... MERGE, DML CTE bodies

Status: parser slice #2 in `parser/{ast,parse_query,parse_stmt,parser_tests}.blood`,
`planner/{render,render_tests}.blood`, plus the review fixes below in
`parser/parse_stmt.blood`, `parser/parser_tests.blood`, `planner/bind.blood`,
`planner/planner_tests.blood`, `tests/cases_p7.py` and this doc (no plan/exec edits).

AST additions:
- `Stmt.With { ctes: Vec<Cte>, recursive: bool, stmt: Box<Stmt> }` — wrapper for
  `WITH ... INSERT/UPDATE/DELETE/MERGE` and for top-level `WITH ... SELECT`
  statements containing a DML CTE body. `plan_stmt` falls into its generic
  `_ => NotImplemented` arm (handoff below). Plain `WITH ... SELECT` without DML
  bodies still parses to `Stmt.Query(q)` with `q.ctes` unchanged.
- `Cte.dml: Option<Box<Stmt>> = .None` — DML CTE body (`INSERT`/`UPDATE`/`DELETE`/
  `COPY TO`). Existing `Cte.query` is kept as an empty placeholder when `dml` is
  `Some` so HEAD's binder still compiles; new binders must check `ct.dml` first.
- `MergeClause.default_values: bool = false` — `WHEN ... THEN INSERT DEFAULT VALUES`.

Oracle probes (DuckDB 2.0.1, `/home/garrett/.hermes/cache/scratch/probe_p7_parser2.py`
and `probe_p7_parser2b.py`):

| Probe | 2.0.1 behavior |
|---|---|
| `MERGE ... WHEN [NOT MATCHED [BY TARGET|BY SOURCE] / MATCHED] THEN INSERT DEFAULT VALUES` | Accepted in every clause class and with `AND cond`; inserts target column defaults (no defaults → NULL), **not** the USING source row; `INSERT (a) DEFAULT VALUES` is Parser Error near `DEFAULT`; trailing `VALUES`/`SELECT` after `DEFAULT VALUES` is Parser Error near that keyword |
| `WITH ... MERGE` | Accepted incl. unused CTE, `WITH RECURSIVE`, DML CTE bodies, and `USING` a CTE / CTE-derived subquery; `WITH ... MERGE` missing `USING` is Parser Error near `ON` |
| `WITH ... INSERT/UPDATE/DELETE` | Accepted: `INSERT ... SELECT`, `INSERT ... VALUES`, `INSERT ... DEFAULT VALUES`, `BY NAME`, `RETURNING`; `UPDATE` with CTE in `FROM` or subquery; `DELETE` with CTE in `USING` or subquery; unused CTEs allowed; `WITH RECURSIVE` prefix works for all three |
| DML CTE bodies | `WITH d AS (DELETE/INSERT/UPDATE ... [RETURNING ...]) SELECT ...` (RETURNING optional, column lists/materialization hints accepted); CTE body `COPY ... TO` accepted; two DML CTEs in one WITH accepted; DML CTE inside a subquery → Binder Error `WITH clause containing a data-modifying statement must be at the top level`; nested `WITH ... DELETE` as a CTE body accepted; DML CTE in `CREATE VIEW` → Binder Error `DML statements (INSERT/UPDATE/DELETE) are not allowed as CTE bodies inside a VIEW` (nesting it one level deeper inside a view query gives the top-level wording on both) |
| `WITH ... COPY` | Every form (`COPY t TO`, `COPY t FROM`, `COPY (query) TO/FROM`, `WITH RECURSIVE ... COPY`, DML-CTE prefix ... COPY) → Parser Error `syntax error at or near "COPY"`; `WITH c AS (COPY t TO ...) SELECT` (COPY as a CTE body) remains accepted |
| CTE body SHOW/DESCRIBE/SUMMARIZE | 2.0.1 accepts `WITH c AS (SHOW TABLES) SELECT ...`, `WITH c AS (DESCRIBE t) SELECT ...` / `DESC` / `DESCRIBE TABLE`, and `WITH c AS (SUMMARIZE t) SELECT ...` (usable via `SELECT * FROM c`, also inside a subquery); `WITH c AS (PRAGMA ...) SELECT` → Parser Error `A CTE body must be a SELECT, INSERT, UPDATE, DELETE, or COPY TO statement` |
| CTE/prefix invalid wording | `WITH c AS (MERGE/CREATE/SET ...) SELECT` → Parser Error `A CTE body must be a SELECT, INSERT, UPDATE, DELETE, or COPY TO statement`; `WITH RECURSIVE d AS (DELETE ...)` → Parser Error `Recursive CTEs with DML statements are not supported`; `WITH c AS (COPY t FROM ...)` → Parser Error `COPY FROM cannot be used as a CTE body`; `WITH c AS (...) CREATE/SET/EXPLAIN/TRUNCATE` → Parser Error near the keyword (`near 'create'`, etc.) |

Parser implementation notes:
- `parse_cte_prefix` is shared by `parse_query` (`allow_dml = false`; a DML body
  raises the top-level Binder error after parsing the body) and `parse_with_stmt`
  (`allow_dml = true`). `parse_with_stmt` dispatches INSERT/UPDATE/DELETE/MERGE
  to the existing statement parsers and wraps them in `Stmt.With`; SELECT/VALUES/
  parenthesized queries remain `Stmt.Query` unless a CTE body is DML (then wrapped,
  with the inner query's `ctes` cleared so rendering emits the prefix once). `COPY`
  after the prefix is not dispatched: it falls through to the generic syntax error
  near `copy` (matching 2.0.1, which rejects all `WITH ... COPY` forms).
- `parse_merge` accepts `INSERT DEFAULT VALUES` after `INSERT` (no column list) and
  records `default_values`; bare `INSERT`, `INSERT VALUES`, and `INSERT (cols) VALUES`
  remain distinct. Render canonicalizes `BY TARGET` to `NOT MATCHED`.
- Renderer: `render_stmt` now supports INSERT/INSERT-SELECT/UPDATE/DELETE/MERGE/COPY/
  WITH and reuses `render_ctes` (which renders `ct.dml` when present);
  `render_tests.blood` covers all new round-trips.
- Residual: 2.0.1 accepts `TRUNCATE t` / `PIVOT t ...` as CTE bodies (probed), and
  `WITH c AS (FROM t SELECT ...)` / `TABLE t` query bodies; our CTE body parser
  rejects TRUNCATE/PIVOT with the CTE-body Parser error and does not add FROM-first/
  TABLE CTE-body support (honest deferral, not P7-09 forms). Backlog: 2.0.1 also
  accepts `SHOW TABLES` / `DESCRIBE t` / `DESC` / `DESCRIBE TABLE` / `SUMMARIZE t`
  as CTE bodies; our parser still rejects them (`is_cte_body_unsupported` for
  SHOW/DESCRIBE/DESC, syntax error for SUMMARIZE) — allow them when the binder/exec
  can evaluate those statements as CTE relations.

Binder handoff list (slice #2 originally left bind untouched; items 1–2 remain open, 3–4 handled by the review fixes below):
1. `plan_stmt` must handle `Stmt.With { ctes, recursive, stmt }`: bind the CTE prefix
   (including `Cte.dml` as materialized RETURNING relations per P7-09) and bind the
   inner DML statement with CTE visibility (`INSERT ... SELECT FROM c`, `UPDATE ... FROM c`,
   `DELETE ... USING c`, `MERGE ... USING c`). Currently hits the generic
   `this statement is not implemented yet` NotImplemented.
2. `bind_ctes`/`bind_one_cte` must check `ct.dml` before `ct.query`; `ct.query` is a
   placeholder when `dml` is `Some`. Execute DML CTE bodies (COPY body may raise
   NotImplemented) and cache RETURNING rows as the CTE relation.
3. **Done in review fixes:** `bind_merge` honors `MergeClause.default_values` by
   keeping `default_plan_expr` per target column for matched, not-matched (by target),
   and not-matched-by-source `INSERT` clauses without evaluating the USING source row.
   `INSERT (a) DEFAULT VALUES` is already a parser error.
4. **Corrected:** the DML-CTE-outside-top-level error is parse-time `.Binder` (matches
   2.0.1 text). `CREATE VIEW ... AS WITH d AS (DELETE/INSERT/UPDATE ...) SELECT ...`
   is ALSO rejected at parse time (via `parse_query`, `allow_dml = false`) and raises
   the same top-level wording `WITH clause containing a data-modifying statement must
   be at the top level`; 2.0.1 instead reports `DML statements (INSERT/UPDATE/DELETE)
   are not allowed as CTE bodies inside a VIEW` (and `COPY statements are not allowed
   as CTE bodies inside a VIEW` for a COPY body). A DML CTE nested one level deeper in
   a view query gets the top-level wording on both engines. This same-wording gap is
   declared, not binder-owned; the binder never sees the statement.

Gates (isolated snapshot `HEAD b1eb306` + owned parser files, `planner/render.blood`,
`planner/render_tests.blood`, this doc, `tests/fixtures/out.csv`; sibling
`planner/{bind,plan,planner_tests}.blood`, `exec/*`, `tests/cases_p7.py`, `storage/*`,
`types/secrets*`, `gen/MANIFEST`, `.git`, `.blood` excluded):
- `blood check` → ok
- `blood test parser` → 143/143 passed (3 new parser tests)
- `blood test planner` → 81/82 passed (1 stale HEAD test `p7 recursive cte bind`
  still calls the pre-slice-1 `create view recursive` syntax; the worktree
  `planner/planner_tests.blood` has the paired oracle-syntax update and passes 83/83)
- `blood build cli -o bloodduck-bin` → ok
- `python3 tests/parity.py` → 138/139 passed + 1 known XFAIL, exit 0
- `python3 tests/parity_v02.py --check-duckdb` → 1666/1666 cases valid on 2.0.1
- `python3 tests/parity_v02.py` → 1666/1666 passed, exit 0
- `python3 tests/robustness.py` → 270/270 checks passed

#### Slice #2 review fixes (combined-commit gate)

Oracle probes (`/home/garrett/.hermes/cache/scratch/probe_merge_defaults.py`,
`probe_slice2_misc.py`, DuckDB 2.0.1):
- `MERGE ... INSERT DEFAULT VALUES` is accepted in every clause class (`WHEN MATCHED`,
  `WHEN NOT MATCHED [BY TARGET]`, `WHEN NOT MATCHED BY SOURCE`, `AND cond`, aliases)
  and inserts target defaults (no defaults → NULL), not the USING source row:
  matched appends a NULL row beside the matched row; not-matched/by-target inserts
  NULL per unmatched source row; by-source inserts NULL per target row unmatched by
  the source (including empty source), returns `merge_action = 'INSERT'`, and does
  not resolve the out-of-scope source (`INSERT VALUES (s.x)` still raises
  `Referenced table "s" not found!`; bare `INSERT` still raises
  `Referenced table "memory.main.s" not found!`). Declared residual: declared
  `CREATE TABLE ... DEFAULT` values are not stored by this catalog yet, so
  `default_plan_expr` still emits NULL.
- Every `WITH ... COPY` form (table/query, TO/FROM, `WITH RECURSIVE`, DML-CTE prefix)
  is Parser Error `syntax error at or near "COPY"`.
- `WITH c AS (SHOW TABLES) SELECT ...`, `DESCRIBE t` / `DESC` / `DESCRIBE TABLE`,
  and `SUMMARIZE t` are accepted CTE bodies by 2.0.1 (usable via `SELECT * FROM c`);
  ours still rejects SHOW/DESCRIBE/DESC with the CTE-body Parser error and SUMMARIZE
  with `syntax error near 'summarize'` — declared backlog (see Residual above).
- `CREATE VIEW ... AS WITH d AS (DELETE ...) SELECT ...` is rejected at parse time by
  buckdb with the top-level wording; 2.0.1's distinct view wording is the declared
  gap in handoff #4.

Changes:
- `planner/bind.blood` `bind_merge`: when `cl.default_values`, the pre-filled
  `default_plan_expr` per target column is kept and the source-row/parse-error
  branches are skipped uniformly for matched/by-target/by-source inserts.
- `parser/parse_stmt.blood`: removed the `WITH ... COPY` dispatch arm; COPY falls
  through to the generic syntax error near `copy`.
- `parser/parser_tests.blood`: 5 `WITH ... COPY` rejection assertions added to the
  existing slice-2 test.
- `planner/planner_tests.blood`: default-values bind assertions for matched,
  not-matched-by-target, and not-matched-by-source clause classes.
- `tests/cases_p7.py`: 6 goldens (`p7_merge_default_values_{not_matched,
  not_matched_by_target,matched,by_source,by_source_returning,all_clause_classes}`).

Gates (isolated snapshot `HEAD b1eb306` + `parser/*`, `planner/render.blood`,
`planner/render_tests.blood`, `planner/bind.blood`, `planner/plan.blood`,
`planner/planner_tests.blood`, `exec/exec.blood`, `exec/exec_tests.blood`,
`tests/cases_p7.py`, this doc, `tests/fixtures/out.csv`; `storage/*`, `types/secrets*`,
`types/logging*`, `gen/MANIFEST`, `.git`, `.blood` excluded):
- `blood check` → ok
- `blood test parser` → 143/143 passed
- `blood test planner` → 83/83 passed
- `blood test exec` → 89/89 passed
- `blood build cli -o bloodduck-bin` → ok
- `python3 tests/parity.py` → 138/139 passed + 1 known XFAIL, exit 0
- `python3 tests/parity_v02.py --check-duckdb` → 1781/1781 cases valid on 2.0.1
- `python3 tests/parity_v02.py` → 1781/1781 passed, exit 0
- `python3 tests/robustness.py` → 270/270 checks passed
