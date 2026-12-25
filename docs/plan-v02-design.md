# Wave A plan-IR revision: subqueries, DML/DDL, views, USING/NATURAL joins

Status: design spec for implementers (Wave A). Ground truth: DuckDB 1.4.0 via
`/home/garrett/workspace/goose/.venv-gt/bin/python`. Every behaviour marked "verified"
below was run against that interpreter; the probe scripts are `/tmp/bd_v02_probe*.py`,
`/tmp/gen_expected.py`. Current repo source is read-only reference for this doc.

Scope of Wave A golden cases in `tests/cases_v02.py` (42 cases, not 32):

- subqueries: 14 (`subq_*`)
- DML: 10 (`dml_*`, including the 3 `RETURNING` cases)
- DDL: 8 (`ddl_alter_*`, `ddl_create_*`, `ddl_drop_view`)
- joins USING/NATURAL: 10 (`join_using_*`, `join_natural_*`)

No `Node` variants are required. All new relational shapes compose from existing
`Node` variants (`Scan`, `Filter`, `Project`, `Aggregate`, `Join`, `Order`, `Limit`,
`Distinct`, `SetOp`, `Values`, `Empty`). New IR lives in `ExprKind` (subqueries) and
`Statement` (statements); USING/NATURAL lowers to `Join + Project` plus a richer
planner-internal `Scope`.

---

## 1. Parser / AST (`parser/ast.blood`, `parser/parse.blood`)

### 1.1 Current gaps (verified by reading `parse.blood`)

`parse_stmt` only dispatches `create`, `drop`, `insert`, else `Query`. Therefore today:

- `UPDATE ...`, `DELETE ...`, `TRUNCATE ...`, `ALTER TABLE ...` fail to parse (`parse_query`
  sees a non-`SELECT`/`VALUES` word and errors).
- `CREATE VIEW ...` fails in `parse_create` (`expect_word("table")`).
- `DROP VIEW ...` fails in `parse_drop` (`expect_word("table")`).
- `USING (...)` / `NATURAL` join constraints fail in `parse_table_ref` (it always
  `expect_word("on")` after the join kind; `using` and `natural` are already in
  `RESERVED_ALIAS`, so they are not eaten as aliases).
- `RETURNING` fails: `parse_insert` never consumes it, and a trailing select item would
  swallow it as a bare alias because `returning` is not in `RESERVED_ALIAS`.
- Subqueries already parse: `parse_primary` produces `Expr.Subquery` for `(SELECT...)`,
  `parse_not`/`parse_primary` produce `Expr.Exists` (with/without `NOT`), and
  `parse_in_tail` produces `Expr.InSubquery` for `IN (SELECT|WITH|VALUES ...)`. Nothing
  new is needed in the AST for these; only binder/plan/exec support.
- Tuple `(a,b)` already parses to `Expr.Tuple`; it is the row constructor.

Out of parser scope for Wave A (do not silently accept):
- `CREATE VIEW v(a,b) AS ...` column list (DuckDB supports; AST has no field) -> Parser Error.
- table alias column lists `FROM (VALUES ...) t(a,b)` (used by some later-wave cases) ->
  not Wave A; note for parser lane.
- scalar subquery starting with `VALUES` in expression position (`SELECT (VALUES (1))`)
  is not parsed; `IN (VALUES ...)` is.

### 1.2 Exact `parser/ast.blood` additions

Add `AlterAction` and `JoinConstraint`; extend `Stmt` and `TableRef::Join`. The
`returning` fields are an addition beyond the parent's minimal list: three golden cases
(`dml_insert_returning`, `dml_update_returning`, `dml_delete_returning`) require them.
Use `Vec<SelectItem>` so `*`, `t.*` and `expr [AS alias]` reuse `parse_select_item`.

```blood
pub enum Stmt {
    Query(Query)
    CreateTable { name: str, columns: Vec<ColumnDef>, if_not_exists: bool }
    CreateTableAs { name: str, query: Query, if_not_exists: bool, or_replace: bool }
    DropTable { name: str, if_exists: bool }
    Insert { table: str, columns: Vec<str>, rows: Vec<Vec<Expr>>, returning: Vec<SelectItem> }
    InsertSelect { table: str, columns: Vec<str>, query: Query, returning: Vec<SelectItem> }
    Update { table: str, alias: Option<str>, assignments: Vec<(str, Expr)>, where_: Option<Expr>, returning: Vec<SelectItem> }
    Delete { table: str, alias: Option<str>, where_: Option<Expr>, returning: Vec<SelectItem> }
    Truncate { table: str }
    AlterTable { table: str, action: AlterAction }
    CreateView { name: str, query: Query, or_replace: bool, if_not_exists: bool }
    DropView { name: str, if_exists: bool }
}

pub enum AlterAction {
    AddColumn { name: str, type_name: str, default: Option<Expr>, if_not_exists: bool }
    DropColumn { name: str, if_exists: bool, cascade: bool }
    RenameColumn { old: str, new: str }
    RenameTable { new: str }
}

/// Exactly one join constraint is present. Cross/comma joins use `.None`.
pub enum JoinConstraint {
    None
    On(Expr)
    Using(Vec<str>)
    Natural
}

pub enum TableRef {
    Table { name: str, alias: Option<str> }
    Subquery { query: Box<Query>, alias: str }
    TableFunction { name: str, args: Vec<Expr>, alias: Option<str> }
    Join { left: Box<TableRef>, right: Box<TableRef>, kind: JoinKind, constraint: JoinConstraint }
}
```

`JoinConstraint` has no `@derive(Copy, Eq)` because it contains `Expr`. Keeping `on:
Option<Expr>` plus extra flags is an acceptable alternative, but `constraint` makes
"exactly one of ON/USING/NATURAL" and keeps the planner match exhaustive. Existing
matches to update: `parser/parser_tests.blood` `show_ref` (`.Join { left, right, kind, on }`)
and `planner/bind.blood` `.Join { left, right, kind, on }`. No test constructs a
`TableRef.Join` literal (grep verified).

### 1.3 Exact grammar productions to add (`parser/parse.blood`)

```text
stmt         := "UPDATE" update_rest
              | "DELETE" delete_rest
              | "TRUNCATE" truncate_rest
              | "ALTER" alter_rest
              | "CREATE" [...]
              | "DROP" [...]
              | "INSERT" [...]
              | query

update_rest  := ident [alias] "SET" assign { "," assign } [ "WHERE" expr ] [ returning ]
assign       := ident "=" expr                    // LHS is an unqualified column name only
delete_rest  := "FROM" ident [alias] [ "WHERE" expr ] [ returning ]
truncate_rest:= [ "TABLE" ] ident
alias        := "AS" ident | ident                // same rule as opt_alias; SET/WHERE/RETURNING reserved

alter_rest   := "TABLE" ident alter_action
alter_action := "ADD" [ "COLUMN" ] [ "IF" "NOT" "EXISTS" ] ident type_name [ "DEFAULT" expr ]
              | "DROP" [ "COLUMN" ] [ "IF" "EXISTS" ] ident [ "CASCADE" | "RESTRICT" ]
              | "RENAME" "COLUMN" ident "TO" ident
              | "RENAME" "TO" ident
              | "RENAME" ident "TO" ident         // optional COLUMN form, DuckDB-compatible
              // after ADD type, any other constraint word -> Parser Error
              //   "Adding columns with constraints not yet supported" (DuckDB's text)

create       := "CREATE" [ "OR" "REPLACE" ] "TABLE" ...      // existing
              | "CREATE" [ "OR" "REPLACE" ] "VIEW" [ "IF" "NOT" "EXISTS" ] ident "AS" query
drop         := "DROP" "TABLE" ...                            // existing
              | "DROP" "VIEW" [ "IF" "EXISTS" ] ident

returning    := "RETURNING" select_item { "," select_item }
              // empty Vec<SelectItem> when "RETURNING" absent

table_ref    := table_atom { join_tail }
join_tail    := [ "NATURAL" ] join_kind "JOIN" table_atom join_constraint
join_kind    := [ "INNER" ] | "LEFT" [ "OUTER" ] | "RIGHT" [ "OUTER" ]
              | "FULL" [ "OUTER" ] | "CROSS"
join_constraint := [ "ON" expr | "USING" "(" ident { "," ident } ")" ]
               // non-CROSS joins require ON or USING; CROSS and comma joins produce .None
               // NATURAL sets .Natural and consumes no constraint; a following ON/USING is a
               // parser error (DuckDB rejects it).
```

Parser implementation notes (all in existing style):

- `parse_stmt`: dispatch `update`, `delete`, `truncate`, `alter` before falling through to
  `parse_query`.
- `parse_create`: after `CREATE [OR REPLACE]`, branch on `at_word("table")` vs
  `at_word("view")`. Reject `OR REPLACE` + `IF NOT EXISTS` together (DuckDB parse error;
  verify optional, not golden). `parse_create` currently uses `or_replace` variable for
  tables too; keep that behaviour.
- `parse_drop`: branch on `table` vs `view`; `DROP VIEW` uses `DropView`.
- `parse_insert`: call `parse_returning()` after the VALUES rows or after the query; put
  `returning` into `Stmt.Insert` / `Stmt.InsertSelect`.
- `parse_update` / `parse_delete`: parse target ident, then `opt_alias()`, then clauses;
  call `parse_returning()` at the end.
- `parse_alter`: parse `ALTER TABLE ident`, then the action. `ADD` parses optional
  `COLUMN`, optional `IF NOT EXISTS`, ident, `parse_type_name()`, then optional
  `DEFAULT expr`. If the next token is a constraint word (`not`, `primary`, `unique`,
  `check`, `references`, `default` handled above), emit Parser Error `Adding columns with
  constraints not yet supported`. `DROP` parses optional `COLUMN`, optional `IF EXISTS`,
  ident, optional `CASCADE`/`RESTRICT` (`cascade = true` for CASCADE). `RENAME`: if next
  word is `to` -> `RenameTable { new }`; else optional `COLUMN`, old ident, expect `to`,
  new ident -> `RenameColumn`. Do not add `RETURNING` to ALTER (DuckDB parses it as a
  syntax error; verified).
- `RESERVED_ALIAS`: add `"set"` and `"returning"` (at minimum). Without `set`,
  `UPDATE t SET ...` would bind `set` as the table alias; without `returning`,
  `INSERT INTO t SELECT 1 RETURNING a` would bind `returning` as the select-item alias
  and never expose the clause to `parse_insert`. `where`/`on`/`using`/`natural`/`from`
  are already reserved. Do not reserve common words like `view`/`column` unnecessarily.
- `parse_table_ref`: replace the `on: Option<Expr>` local with `JoinConstraint`. Handle
  optional leading `NATURAL` before the join-kind keywords; if `NATURAL`, constraint is
  `.Natural` and no ON/USING is parsed. Otherwise for non-Cross joins expect `on` or
  `using`; `CROSS JOIN` sets `.None`. Keep comma joins as `.Cross` with `.None`.
- `parse_select_item` is reused for RETURNING items. Note `RETURNING *` and
  `RETURNING t.*` work because `parse_select_item` checks `*` and `ident . *` first.

### 1.4 What `Expr` subquery/tuple fields mean (parser already populates)

| AST | SQL form | Meaning |
|---|---|---|
| `Expr.Subquery(q)` | `(SELECT ...)` / `(WITH ... SELECT ...)` | Scalar subquery in expression position. Must yield one column at bind; 0 rows -> NULL, >1 rows -> runtime error. |
| `Expr.InSubquery { arg, query, negated }` | `arg [NOT] IN (SELECT ...)` | Membership with SQL three-valued logic; `negated` is true for `NOT IN`. Subquery must yield exactly 1 column. |
| `Expr.Exists { query, negated }` | `[NOT] EXISTS (SELECT ...)` | Existence test; subquery column count is unrestricted (verified `EXISTS (SELECT x, x FROM a)` is valid and returns true). `NOT EXISTS` sets `negated`. |
| `Expr.Tuple(items)` | `(a, b)` | Row value constructor. Outside IN it is a value AST node with no SQL type in our type system; binder rejects it (`NotImplemented`). Inside `IN`: `(a,b) IN (SELECT c,d ...)` is a row comparison (all components equal). Verified DuckDB: `(1,2) IN (SELECT 1,2)` -> true, `(1,3)` -> false, `(1,NULL) IN (SELECT 1,2)` -> NULL, `(1,2) NOT IN (SELECT 1,NULL)` -> NULL, width mismatch -> `Binder Error: Subquery returns 1 columns - expected 2`. Wave A minimal: reject `Tuples` as IN argument with a `NotImplemented` error (no golden case); if row-IN is wanted later, change `InSubquery` to `args: Vec<Expr>` and compare elementwise with AND/3VL. |
| `Expr.InList` | `arg [NOT] IN (e1, e2, ...)` | Existing list IN; unchanged. |

---

## 2. Planner plan IR (`planner/plan.blood`)

### 2.1 Exact additions

`Rel`, `Node`, `AggCall`, `JoinKind`, `SetOpKind`, `OrderKey`, `FileFormat` are
unchanged. Add to `ExprKind`, and add the helper structs/enums plus `Statement` members.

```blood
pub enum ExprKind {
    Column(u64)
    Literal(bd.types.Value)
    Unary { op: bd.parser.UnaryOp, arg: Box<Expr> }
    Binary { op: bd.parser.BinaryOp, left: Box<Expr>, right: Box<Expr> }
    Func { name: str, args: Vec<Expr> }
    Cast { arg: Box<Expr>, ty: bd.types.LogicalType, try_: bool }
    Case { whens: Vec<(Expr, Expr)>, else_: Option<Box<Expr>> }
    IsNull { arg: Box<Expr>, negated: bool }
    InList { arg: Box<Expr>, list: Vec<Expr>, negated: bool }
    Like { arg: Box<Expr>, pattern: Box<Expr>, negated: bool, ilike: bool }
    // --- Wave A ---
    ScalarSubquery { rel: Box<Rel> }
    InSubquery { arg: Box<Expr>, rel: Box<Rel>, negated: bool }
    Exists { rel: Box<Rel>, negated: bool }
    /// Index into the enclosing query's current input row (see invariants).
    OuterRef(u64)
}

pub struct Assignment {
    col: u64
    expr: Expr
}

pub struct ReturnItem {
    name: str
    expr: Expr
}

pub enum AlterAction {
    AddColumn { name: str, ty: bd.types.LogicalType, default: Option<Expr>, if_not_exists: bool }
    DropColumn { name: str, if_exists: bool, cascade: bool }
    RenameColumn { old: str, new: str }
    RenameTable { new: str }
}

pub enum Statement {
    Query(Rel)
    CreateTable { name: str, schema: bd.types.Schema, if_not_exists: bool }
    CreateTableAs { name: str, query: Rel, if_not_exists: bool, or_replace: bool }
    DropTable { name: str, if_exists: bool }
    Insert { table: str, source: Rel, returning: Vec<ReturnItem> }
    Update { table: str, assignments: Vec<Assignment>, where_: Option<Expr>, returning: Vec<ReturnItem> }
    Delete { table: str, where_: Option<Expr>, returning: Vec<ReturnItem> }
    Truncate { table: str }
    AlterTable { table: str, action: AlterAction }
    CreateView { name: str, sql: str, or_replace: bool, if_not_exists: bool }
    DropView { name: str, if_exists: bool }
}
```

Notes:
- `Statement.Insert` carries both `INSERT ... VALUES` and `INSERT ... SELECT` (as today);
  `returning` is empty when absent.
- `Update`/`Delete` do not carry the table alias: all expressions are already bound to
  table-column indices `0..width`. `table` is the canonical catalog name.
- `AlterTable.action.OneOf` is a planner-side enum; if the parent prefers flattened
  `Statement` variants (`AlterTableAddColumn` etc.), fields are identical.

### 2.2 Binder rules for subqueries

Binding entry points gain an outer-scope context (planner-internal API; `plan_sql`,
`plan_stmt`, `bind_query` public signatures unchanged unless the planner lane wants to
extend `bind_query`; tests only call `plan_stmt`/`plan_sql`).

Recommended shape (parameters added to existing planner-internal functions; they are
mutually recursive and may instead be bundled in a planner-private context struct):

```text
bind_expr_in(e, scope, catalog, clause, agg_mode, groups, aggs, alias,
             outer: Option<Scope>, env: Vec<CteBinding>, active: Vec<str>) -> Expr
bind_query(q, catalog, env, active, outer: Option<Scope>) -> Rel   // internal helper
```

Concretely, add `outer: Option<Scope>` to `bind_select`/`bind_expr_in` (and pass
`env`, `active` down from `bind_query` so a subquery can see outer CTEs; today
`bind_expr_in` has no `env`/`active` parameters). When binding a subquery expression,
call `bind_query(q, catalog, env, active)` with the new `outer` context set to the
*current* scope (the scope at the expression's evaluation point). Inside that subquery,
column resolution tries the inner scope first; on failure it tries `outer`:

1. Qualified `t.c`: inner `resolve(Some(t), c)`:
   - `.Found` -> normal `Column(idx)`.
   - `.NoTable` -> try `outer.resolve(Some(t), c)`: if `.Found { index, ty }` emit
     `Expr { kind: .OuterRef(index), ty }`. If outer absent / `.NoTable` -> normal error
     `Referenced table "t" not found!`. If `.NoColumn` -> `Referenced column "c" not found in FROM clause!`.
   - `.NoColumn` -> error (an inner alias shadows the outer table).
   - `.Ambiguous` -> error.
2. Unqualified `c`: inner `resolve(None, c)`:
   - `.Found` -> inner column (inner shadows outer).
   - `.NoColumn` -> try outer; if outer `.Found` emit `OuterRef(index)`; if outer
     `.Ambiguous` -> `Ambiguous reference to column name "c"`; else
     `Referenced column "c" not found in FROM clause!`.
   - `.Ambiguous` -> `Ambiguous reference to column name "c"`.

Correlation depth: only the immediately enclosing query is visible. When binding a
subquery expression inside a query that itself has `outer = Some(...)`, pass
`outer = None` to the nested subquery (so deeper correlations fail cleanly with a binder
error rather than binding to the wrong row). Golden cases need depth 1 only.

Aggregate context: if the subquery expression is being bound with `agg_mode == true`
(aggregate SELECT/HAVING, or aggregate ORDER BY), correlated `OuterRef` resolution is
not supported (indices in that context refer to the Aggregate output, not the FROM
row); emit `DbError.new(.NotImplemented, "correlated subqueries in aggregate context are
not supported")`. Uncorrelated subqueries in HAVING (golden `subq_having`) bind fine.
Correlated subqueries in WHERE, non-aggregate SELECT projection, and non-aggregate
ORDER BY are supported. Exec evaluates `OuterRef` against the current input row of the
outer Rel where the expression runs.

Subquery expression binding:

- `.Subquery(q)`:
  - bind `r = bind_query(q, catalog, env, active, outer = Some(scope))`.
  - `r.schema.len() == 1` else `Binder Error: Subquery returns ${n} columns - expected 1`
    (verified DuckDB text for scalar and IN subqueries).
  - return `Expr { kind: .ScalarSubquery { rel: Box.new(r) }, ty: r.schema.fields[0].ty }`.
- `.Exists { query, negated }`:
  - bind `r` the same way (no column-count restriction).
  - return `Expr { kind: .Exists { rel: Box.new(r), negated: negated }, ty: .Boolean }`.
- `.InSubquery { arg, query, negated }`:
  - reject `arg` being `.Tuple(_)` with `NotImplemented` (Wave A; see §1.4).
  - bind `arg` (`a`), bind `r`; check `r.schema.len() == 1` else the same
    `Subquery returns N columns - expected 1` binder error.
  - unify types: `ut = coerce_unify(a.ty, r.schema.fields[0].ty)`; wrap
    `a = to_cast(a, ut)`; if `r.schema.fields[0].ty != ut` wrap `r` in
    `Project { input: r, exprs: [to_cast(Column(0), ut)] }` with schema field type `ut`
    (same name).
  - return `Expr { kind: .InSubquery { arg: Box.new(a), rel: Box.new(r), negated }, ty: .Boolean }`.
  - Divergence note: DuckDB rejects `1 IN (SELECT '1')` with `Binder Error: Cannot
    compare values of type INTEGER_LITERAL and VARCHAR in IN/ANY/ALL clause - an
    explicit cast is required` (verified), while `'1' IN (SELECT 1)` returns true. Our
    `coerce_unify` rule (matching existing `InList`) coerces both to the numeric side;
    this accepts more queries than DuckDB. Acceptable unless hidden error tests demand
    exact rejection.
- `.Tuple(_)` outside IN: `NotImplemented` (as today).

### 2.3 Recommended lowering for subqueries (and why not Semi/Anti)

**Recommendation: evaluate all three subquery forms as expressions with an outer-row
context; do not lower correlated EXISTS/IN in WHERE to Semi/Anti Join in Wave A.**
Reasons grounded in the golden cases:

1. `subq_correlated_scalar_alias` needs correlated scalar subqueries in the **SELECT
   list**: `(SELECT max(b.x) FROM b WHERE b.x < t.x)` and
   `(SELECT count(*) FROM b WHERE b.x = t.x)`. A WHERE-only Semi/Anti rewrite cannot
   express these; an `OuterRef` evaluation context is required anyway.
2. `subq_in_null_semantics` evaluates `IN (subquery)` in the projection and checks
   three-valued results (`True/None/None/False`). A Semi/Anti join only makes sense in
   WHERE and loses NULL outputs; expression evaluation gives exact 3VL.
3. `subq_not_in_null_trap`: WHERE `x NOT IN (SELECT x FROM bn)` over `{2,NULL}` must
   return zero rows because the result is NULL for non-matches. Expression evaluation
   returns NULL and `Filter` drops it; Anti join alone would wrongly emit rows.
4. `subq_exists_literal` uses `EXISTS`/`NOT EXISTS` in the SELECT list.
5. `subq_having` uses an uncorrelated scalar subquery in HAVING.

A future optimization (not needed now) can rewrite a WHERE-only correlated
`EXISTS (SELECT ... FROM inner WHERE <equi-corr>)` to `JoinKind.Semi` with the
correlation predicate as `on` over left++right; the exec already supports Semi/Anti.
That rewrite must preserve NULL equality (`=` never matches NULL) and is not required
for any Wave A case. Do not block Wave A on it.

Uncorrelated scalar subqueries are also **not** pre-evaluated at bind time: the planner
has schemas, not table data. Exec runs the subquery per evaluation; caching is a Wave F
performance item. Correctness first.

### 2.4 Exec-visible invariants for the new `ExprKind`s

Let `outer` be the vector of values of the current input row at the point the subquery
expression is evaluated (built from `cols[k].get(row)` for all input columns; empty at
statement top level / UPDATE / DELETE / RETURNING / ALTER default).

- `ScalarSubquery { rel }`:
  - `rel.schema.len() == 1`; `Expr.ty == rel.schema.fields[0].ty`.
  - Any `OuterRef(i)` inside `rel` has `i < outer.len()` and refers to `outer[i]`.
  - Exec: run `rel` with outer context `outer`; let `n` = rows.
    - `n == 0` -> `Value.Null`
    - `n == 1` -> `col0.get(0)`
    - `n > 1` -> `DbError.new(.InvalidInput, "More than one row returned by a subquery used as an expression - scalar subqueries can only return a single row.")`
      (verified DuckDB message; DuckDB raises `Invalid Input Error` at execution, including
      inside WHERE: `SELECT x FROM a WHERE x = (SELECT x FROM b)` with two rows in b).
- `Exists { rel, negated }`:
  - `Expr.ty == .Boolean`; `rel` column count arbitrary.
  - Exec: run `rel` with outer context; `exists = n > 0`; return
    `.Bool(if negated { !exists } else { exists })` (never NULL; verified
    `EXISTS (SELECT 1 WHERE 1 = 0)` -> false, and correlated `b.x = a.x` with NULL/NULL
    -> false because `=` is NULL and the filter drops the row).
- `InSubquery { arg, rel, negated }`:
  - `rel.schema.len() == 1`; `arg.ty == rel.schema.fields[0].ty` (binder casts both to
    the unified type); `Expr.ty == .Boolean`.
  - Exec algorithm (order matters; verified on DuckDB 1.4.0):
    ```text
    v = eval(arg)
    rows = run(rel, outer)
    if rows == 0: return Bool(negated)          // NULL IN (empty) -> false; NULL NOT IN (empty) -> true
    if v is Null: return Null
    matched = false; saw_null = false
    for each row r:
        item = rel_col0.get(r)
        match sql_eq_values(v, item):
            Some(true)  => { matched = true; break }
            None        => saw_null = true
            Some(false) => {}
    if matched: return Bool(!negated)            // match dominates NULLs
    if saw_null: return Null
    return Bool(negated)
    ```
    Verified edge cases:
    - `1 IN (SELECT 1 UNION ALL SELECT NULL)` -> true; `2 IN (...)` -> NULL;
      `1 NOT IN (SELECT NULL)` -> NULL; `2 NOT IN (SELECT 1 UNION ALL SELECT 2)` -> false.
    - `NULL IN (SELECT 1)` -> NULL; `NULL IN (SELECT 1 WHERE false)` -> false;
      `NULL NOT IN (SELECT 1 WHERE false)` -> true; `2 NOT IN (SELECT 1 UNION ALL SELECT
      NULL)` -> NULL; `2 NOT IN (SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT NULL)` ->
      false.
    - `SELECT x FROM a WHERE x NOT IN (SELECT x FROM bn)` with bn = `{2, NULL}` -> no rows.
    - Empty subquery check must happen **before** returning NULL for a NULL `arg`, or the
      empty-set boolean cases above are wrong (existing `InList` returns NULL early for a
      NULL arg, which is fine for non-empty lists but must not be copied blindly here).
- `OuterRef(i)`:
  - Produced only while binding inside a subquery; `Expr.ty` is the outer column's type.
  - Exec: if `i < outer.len()` return `outer[i].clone()`, else fail `Internal`
    (never trap; index guarded).

Relative row/column indices inside a subquery `Rel` always refer to that `Rel`'s own
input schema, exactly like all existing nodes. `OuterRef` indices refer to the enclosing
`Rel` output schema at the expression's evaluation point (FROM row in WHERE/non-agg
SELECT; table row in UPDATE/DELETE; join input row for ON inside a subquery).

---

## 3. USING / NATURAL joins

### 3.1 Verified DuckDB semantics (all checked on 1.4.0)

Setup used:

```sql
CREATE TABLE ja(id INTEGER, x VARCHAR); INSERT INTO ja VALUES (1,'p'),(2,'q'),(NULL,'n');
CREATE TABLE jb(id INTEGER, y VARCHAR); INSERT INTO jb VALUES (2,'r'),(3,'s'),(NULL,'m');
```

- `SELECT * FROM ja JOIN jb USING (id)` -> columns `id, x, y`; rows `[(2,'q','r')]`.
- `SELECT * FROM ja LEFT JOIN jb USING (id)` -> `id,x,y` rows
  `[(1,'p',NULL),(2,'q','r'),(NULL,'n',NULL)]`.
- `SELECT * FROM ja RIGHT JOIN jb USING (id)` -> `id,x,y` rows
  `[(2,'q','r'),(3,NULL,'s'),(NULL,NULL,'m')]`.
- `SELECT * FROM ja FULL JOIN jb USING (id)` -> `id,x,y` rows
  `[(1,'p',NULL),(2,'q','r'),(3,NULL,'s'),(NULL,'n',NULL),(NULL,NULL,'m')]`.
  Note NULL keys do **not** match each other under USING (equality join); the two
  NULL-id rows remain separate.
- Unqualified `id` after USING resolves to the coalesced/key output (`a.id` and `b.id`
  remain accessible via qualification with their **raw** side values):
  `SELECT id, ja.id AS aid, jb.id AS bid, x, y FROM ja FULL JOIN jb USING (id)` rows
  `[(1,1,NULL,'p',NULL),(2,2,2,'q','r'),(3,NULL,3,NULL,'s'),(NULL,NULL,NULL,'n',NULL),(NULL,NULL,NULL,NULL,'m')]`.
- `SELECT ja.* FROM ja FULL JOIN jb USING (id)` returns `ja`'s raw columns in `ja`
  order: cols `id,x`; includes raw `ja.id` (NULL for right-only rows). `jb.*` similarly
  returns raw right columns. So raw duplicate key columns must remain reachable while
  being hidden from `SELECT *`.
- Output column order = **all left rel columns in left order** (using-key slots replaced
  by the join's output key value), then **right rel columns not in USING in right
  order**. Using-list order does not reorder columns:
  left `l(a,id,k)` and right `r(id,k,b)` with `USING (k, id)` -> `SELECT *` cols
  `a,id,k,b`; `USING (id,k)` -> same `a,id,k,b`; duplicates in USING (`USING (k,id,k)`)
  are accepted and deduped.
- Chained USING: `ja JOIN jb USING (id) JOIN jc USING (id)` -> cols `id,x,y,z`, row
  `(2,'q','r','r2')`. Mixed `ja JOIN jb USING(id) JOIN jc ON jb.id = jc.id` -> cols
  `id,x,y,id,z` (first join's output, then jc's id and z), row `(2,2,2?` qualified
  selects `ja.id, jb.id, jc.id, x, y, z` -> `(2,2,2,'q','r','r2')`).
- Key output value/type by join kind (verified with left VARCHAR vs right INTEGER):
  - INNER and LEFT: left key column (type left, e.g. VARCHAR `'1'`; join comparison still
    coerces/compares nulls via equality).
  - RIGHT: right key column (type right, e.g. INTEGER `1`).
  - FULL: `COALESCE(left, right)`; requires compatible types. Mixed VARCHAR/INTEGER
    errors: `Binder Error: Cannot mix values of type VARCHAR and INTEGER in COALESCE
    operator - an explicit cast is required`.
  (For matching types all three are equivalent to DuckDB's output; only the type/which
  side rule matters for unmatched outer rows.)
- NATURAL: common column names = names present in both sides' visible (non-hidden)
  columns; join keys in **left visible order**. `jak(id,k,x) NATURAL JOIN jbk(id,k,y)`
  -> `id,k,x,y`; `l(k,id,a) NATURAL JOIN r(id,k,b)` -> `k,id,a,b`; `l(a,id,k) NATURAL
  JOIN r(id,k,b)` -> `a,id,k,b`. `NATURAL LEFT/FULL JOIN` supported.
  No common columns -> `Binder Error: No columns found to join on in NATURAL JOIN.` (plus
  a suggestion line; substring match enough).
- Error messages: missing on left -> `Binder Error: Column "nope" does not exist on left
  side of join!`; present left/missing right -> `... on right side of join!`;
  `NATURAL JOIN ... USING` -> Parser Error near `(`.
- `SELECT * FROM t JOIN t USING (a)` (duplicate unaliased alias) errors in DuckDB with
  `Binder Error: Ambiguous reference to table "memory.main.t" ...`; not a golden case,
  our existing scope would treat duplicate alias ambiguously/allow; leave as-is.

### 3.2 Concrete lowering without new Node kinds

Lower every `USING`/`NATURAL` join into the existing `Node::Join` + a `Node::Project`,
with planner-internal `Scope` carrying visible/qualified mappings:

1. Parse/bind USING key names to flat indices in each side's Rel:
   - For each name (deduped case-insensitively, preserving first occurrence; using names
     resolved as unqualified columns against left scope and right scope respectively):
     - left lookup fails -> `Binder Error: Column "${name}" does not exist on left side of join!`
     - right lookup fails -> `Binder Error: Column "${name}" does not exist on right side of join!`
     - `.Ambiguous` -> existing ambiguous binder error.
   - Let `l_k` = resolved flat index in left Rel schema, `r_k` = resolved flat index in
     right Rel schema (add `Lw` when forming expressions over the join input).
2. Build the join condition: for each key k, `make_binary(.Eq, Column(l_k) (ty left ty),
   Column(Lw + r_k) (ty right ty))`; AND them left-to-right. Create
   `Node.Join { left, right, kind, on: Some(cond) }` with schema `left.schema ++ right.schema`
   (same as an ON join). This preserves the existing exec join algorithm, outer NULL
   padding, and equality (NULL != NULL) semantics.
3. Build a `Project` over that join that emits:
   - Visible columns in order:
     - for each left join-input column `j` in `0..Lw`:
       - if `j == l_k` for key k: the output key expression `key_expr(kind, l_k, Lw+r_k)`
         (INNER/LEFT -> `Column(l_k)`; RIGHT -> `Column(Lw+r_k)`; FULL -> coalesce of
         unified-cast left/right, built as `Func { name: "coalesce", args: [..] }` with
         `ty` = unified type; fail binder with the verified COALESCE message if one side
         is Varchar and the other numeric).
       - else `Column(j)`.
     - for each right join-input column `j` in `0..Rw` not equal to any `r_k`:
       `Column(Lw + j)`.
     The Project schema names/types come from left/right fields, with key slots named
     after the left key name and typed by `key_expr` type (left ty for inner/left, right
     ty for right, unified for full). `Project.ty` for key exprs is set accordingly.
   - Hidden raw key columns appended after all visible columns, for each key k in the
     same deduped key order: `Column(l_k)` (raw left key, left field type/name) then
     `Column(Lw + r_k)` (raw right key, right field type/name). These are never emitted
     by `SELECT *` or unqualified lookup; they exist only so qualified `ja.id` / `jb.id`
     keep raw side values.
     If `key_expr` is just `Column(l_k)` for inner/left, a hidden duplicate left key is
     still fine (uniform implementation; only one extra column per key per side).
     Optimizing duplicates away is optional and needs careful qualified-star handling —
     don't.
4. Rebuild the planner `Scope` for the output Rel (see 3.3). `FromRes.rel` is the
   `Project`; `FromRes.scope` has alias sources for both sides remapped to the Project
   indices.
5. `NATURAL`: after both sides are bound, collect the common unqualified names from
   left and right visible column order (using the Scope's star lists and the Rel schema
   names/types; skip hidden columns), ordered by left visible order; if empty fail
   `Binder Error: No columns found to join on in NATURAL JOIN.`; then run steps 1–4 with
   that name list (constraint .Natural ignores column list; `.Using(list)` uses list).
   For `NATURAL` with mismatched common types, same kind/type rule applies.

Exec requires **zero changes** for USING/NATURAL; it only sees Join + Project.

### 3.3 Planner `Scope` changes (`planner/scope.blood`)

Replace offset-contiguous `Source` with explicit index maps and using priority. Exact
recommended shapes (planner-internal, not frozen):

```blood
pub struct Source {
    alias: str
    schema: bd.types.Schema     // original side columns/types (qualified resolution)
    indices: Vec<u64>           // parallel to schema.fields: flat index in FROM rel
    star: Vec<u64>              // flat indices contributed to SELECT * (in order)
}

pub struct UsingCol {
    name: str
    ty: bd.types.LogicalType
    index: u64                  // flat index of coalesced/key output in FROM rel
}

pub struct Scope {
    sources: Vec<Source>
    using_cols: Vec<UsingCol>
}

pub struct LookupResult {
    Found { index: u64, ty: bd.types.LogicalType }
    NoTable
    NoColumn
    Ambiguous
}
```

Invariants / functions:
- `Scope.empty()`: both vectors empty.
- `Scope.add(mut s, alias, schema)` (for plain table, CTE, subquery, table function,
  file scan): append `Source { alias, schema, indices: offset..offset+w, star: indices }`
  where `offset` is total width of existing FROM rel schema as today; return offset
  (keeps existing call sites). `using_cols` unchanged.
- `combine_scopes(l, r, left_width)` for ordinary ON/comma joins: append right sources
  with every `indices`/`star` value shifted by `left_width`, right `using_cols` indices
  shifted by `left_width`; left mappings unchanged; concatenate using_cols
  (left first; duplicate names on right are still reachable only qualified; unqualified
  resolution counts non-using duplicates across sources for ambiguity).
- `Scope.resolve`:
  - Qualified `Some(t)`: search sources by alias (exact then ASCII-insensitive, same as
    today). Use `source.indices[i]` and `source.schema.fields[i].ty`. Ambiguous table
    aliases: existing behaviour (0/1 matches; >1 -> Ambiguous) unchanged. Do not consider
    `using_cols` for qualified lookup.
  - Unqualified `None`:
    1. Check `using_cols` by name (exact then ASCII-insensitive). `.Some(u)` ->
       `Found { index: u.index, ty: u.ty }`. Using names never report ambiguity between
       the original left/right columns.
    2. Otherwise scan each source's `schema.fields` whose name is not a using name
       (exclude `using_cols` names case-insensitively) for exact match, counting
       matches; if exactly one -> `Found { index: source.indices[i], ty: field.ty }`;
       if >1 -> `Ambiguous`. Repeat ASCII-insensitive fallback as today -> `NoColumn`
       if none. Hidden raw columns have names identical to using names and are skipped
       by the using filter, so only the coalesced slot resolves.
- `SELECT *` expansion (in `bind_select`, currently iterating `scope0.sources` and
  `src.offset + j`): replace with iterating each source in `scope0.sources` in order and
  each flat index in `src.star`; name/type from `cur0.schema.fields[idx]` (the FROM rel
  schema), expr `Column(idx)`. This preserves existing order for non-USING joins
  (sources left-to-right, all columns in table order) and yields `left columns in left
  order` + `right non-using columns in right order` for USING/NATURAL. Do not build
  stars from source.schema/types for using joins because the key slot at left position
  has the join-kind output type, not the source's original type.
- `QualifiedStar(t)` expansion: iterate matching source's `schema.fields[j]` with
  `src.indices[j]` and field type; this yields raw side columns including raw using keys
  (`ja.*`), matching DuckDB; unknown alias error unchanged (`Referenced table "t" not found!`).

### 3.4 How the USING Project builds the new Scope

Given old left scope `Ls`, old right scope `Rs`, left schema width `Lw`, resolved key
indices `l_k` (flat in left Rel schema) and `r_k` (flat in right Rel schema), and the
new Project output schema:

- Compute `map_qualified` (old flat index -> new flat index) for all old columns:
  - left old index `j`: if `j == l_k` -> new hidden left-key position for k; else -> new
    visible position (equals `j` since all left columns stay in place in visible order).
  - right old index `Lw + j`: if `j == r_k` -> new hidden right-key position; else -> new
    visible position (left width + index among right non-key columns).
- Compute `map_visible` (old flat index -> Option<new flat index>):
  - left old index: always `Some(new visible position)` (for key, the visible key slot at
    index `j`).
  - right old index: `Some(visible position)` for non-keys; `None` for keys (right keys
    are not visible under `SELECT *`; qualified lookup uses hidden).
- Left sources: `indices[i] = map_qualified[old_idx]`; `star[i] = map_visible[old_idx]`
  (all Some for left).
- Right sources: `indices[i] = map_qualified[old_idx]`; `star` keeps only entries whose
  `map_visible` is Some (drops right using keys), all remapped.
- `using_cols`: start from `Ls.using_cols` remapped with `map_visible` (keep those that
  remain visible); append/override this join's key entries in left visible order
  (`name = key name`, `ty = key expression type`, `index = visible left key position
  j`), replacing any prior using entry with the same name so chained USING resolves to
  the latest coalesced key.
- This preserves chained joins: the second join's left key resolution uses the first
  join's coalesced visible slot (`Ls.resolve(None, name)` finds it through
  `using_cols`), and `ja.id` in the second join's scope still remaps to the first
  join's hidden raw left column through mapping composition.

Worked check (verified expectation): `ja JOIN jb USING(id) JOIN jc USING(id)`, all INNER.

- First join: left `ja(id,x)` (Lw=2), right `jb(id,y)` (Rw=2), key `l=0, r=0`.
  - Join ON `Column(0) = Column(2)`; join schema `[id,x,id,y]`.
  - Project visible: left cols 0,1 with key slot 0 -> `Column(0)`; right non-key
    `Column(2+1)=Column(3)` => visible schema `[id,x,y]`.
  - Project hidden: raw left key `Column(0)`, raw right key `Column(2)` => indices
    `3,4` (schema `[id,x,y,ja.id,jb.id]`).
  - Scope: `using_cols = [(id, Integer, 0)]`; ja `schema=[id,x]`,
    `indices=[3,1]`, `star=[0,1]`; jb `schema=[id,y]`, `indices=[4,2]`, `star=[2]`.
- Second join: left is that Project (`Lw=5`, visible `[0,1,2]`, hidden `[3,4]`), right
  `jc(id,z)` (`Rw=2`, flat `5=id, 6=z`), key resolves left via using_cols to `0`,
  right unqualified `id` to `0` (flat `5`).
  - Join ON `Column(0) = Column(5)`; join schema width 7.
  - New Project visible: left visible order `[0,1,2]` with key slot `0` ->
    `Column(0)`; right non-key `Column(5+1)=Column(6)` => visible schema
    `[id,x,y,z]` at indices `0,1,2,3`.
  - New Project hidden: preserve old left hidden `[3,4]` at new indices `4,5`, then
    new raw key pairs: left raw `Column(0)` at `6`, right raw `Column(5)` at `7` =>
    schema width 8: visible `0..3`, hidden `4..7`.
  - Old-index -> new-index maps:
    - `map_visible`: left 0 -> 0 (key slot), left 1 -> 1, left 2 -> 2, left hidden
      3/4 -> None; right 0 (key) -> None, right 1 (z) -> 3.
    - `map_qualified`: left 0 (key) -> 6 (new raw left key), left 1 -> 1, left 2 -> 2,
      left 3 -> 4, left 4 -> 5; right 0 (key) -> 7, right 1 -> 3.
  - Remapped sources:
    - ja `indices=[4,1]`, `star=[0,1]`
    - jb `indices=[5,2]`, `star=[2]`
    - jc `indices=[7,3]`, `star=[3]`
  - Scope `using_cols = [(id, Integer, 0)]`.
  - Checks: `SELECT *` = concat source.star `[0,1] + [2] + [3]` = `[id,x,y,z]`;
    `ja.id` -> 4 (raw ja.id), `jb.id` -> 5 (raw jb.id), `jc.id` -> 7 (raw jc.id);
    unqualified `id` -> using_cols index 0. All match DuckDB.
  - General rule: derive `left_visible_indices` from the left Scope (`source.star`
    concatenated in source order; hidden columns are never in `star`), and
    `left_hidden_indices` = left Rel schema indices not in `left_visible_indices`. Emit
    visible left slots from `left_visible_indices` (replacing key slots), then right
    non-key visible slots; append hidden: old left hidden remapped, old right hidden if
    any, then new raw key pairs. Compute `map_qualified`/`map_visible` accordingly.
    Do not emit `for j in 0..Lw` blindly on a join input that already carries hidden
    columns.
Note for implementers: test `join_using_chain` and `join_using_mixed_on` early; they
catch hidden-column order/mapping bugs. A simpler alternative that avoids recursive
hidden remapping is to emit using-key raw columns lazily only for sources that need
them, or to extend `Node::Join` with using metadata; the Project approach above needs
the hidden-awareness but leaves exec untouched. If the planner lane finds the hidden
bookkeeping too error-prone, an acceptable fallback is adding a `using_keys:
Vec<(u64,u64)>` field to `Node::Join` and letting exec compute output schema/columns;
that is a plan-IR change and must be agreed with exec lane first (recommended fallback
only if needed).

---

## 4. DML / DDL / Views

### 4.1 Catalog changes (`types/types.blood`; types lane)

`types` cannot depend on `planner` (`types/package.blood` has no deps; planner depends
on types), so `Catalog` cannot store a bound `bd.plan.Rel`. Store the view as SQL text
and re-parse/rebind on use (this matches DuckDB's late binding: verified base-table
rename/drop make a view fail on next use with "Table with name t does not exist!" /
"Referenced column \"a\" not found in FROM clause!"). Add exact fields/functions:

```blood
pub struct View {
    name: str
    sql: str
}

pub fn View.new(move name: str, move sql: str) -> View {
    View { name: name, sql: sql }
}

pub struct Catalog {
    tables: Vec<Table>
    views: Vec<View>
}

pub fn Catalog.new() -> Catalog {
    Catalog { tables: Vec.new(), views: Vec.new() }
}

pub fn Catalog.find_view(c: Catalog, name: str) -> Option<u64> {
    for i in 0..c.views.len() {
        if c.views[i].name == name { return .Some(i) }
    }
    .None
}

pub fn Catalog.contains_view(c: Catalog, name: str) -> bool {
    c.find_view(name) is .Some(_)
}

pub fn Catalog.view(c: Catalog, name: str) -> Option<View> {
    let idx = c.find_view(name)
    if idx is .Some(i) { return .Some(c.views[i].clone()) }
    .None
}

pub fn Catalog.view_names(c: Catalog) -> Vec<str> { /* names in order */ }

pub fn Catalog.add_view(mut c: Catalog, move v: View) {
    c.views.push(move v)
}

pub fn Catalog.replace_view(mut c: Catalog, move v: View) {
    // replace in place if same name exists, else push
}

pub fn Catalog.remove_view(mut c: Catalog, name: str) -> bool {
    // remove by exact name; same shape as remove_table
}
```

`Catalog.find`/`contains`/`schema_of`/`names`/`add_table`/`remove_table` stay
table-only and unchanged (for compatibility). All existing constructions use
`Catalog.new()` (grep verified), so adding the field breaks no literals.

Planner needs `view_lookup(catalog, name) -> Option<(str, str)>` (canonical name, sql)
with the same exact-then-ASCII-lowercase fallback as `catalog_lookup`. Exec uses
`find_view`/`contains_view`/`add_view`/`replace_view`/`remove_view`.

### 4.2 Views: planner and exec semantics

Parser AST: `CreateView { name, query, or_replace, if_not_exists }`,
`DropView { name, if_exists }`.

Planner:
- `plan_stmt(.CreateView { name, query, or_replace, if_not_exists })`:
  1. Bind `query` against `catalog` (empty CTE env/active) to validate at CREATE time.
     Unknown column -> normal binder error; unknown table -> catalog error (verified
     DuckDB errors at CREATE for unknown table/column). Do not store the bound Rel.
  2. `sql = render_query(query)` (see 4.4). Emit
     `Statement.CreateView { name, sql, or_replace, if_not_exists }`.
- `plan_stmt(.DropView { name, if_exists })`: emit `Statement.DropView { name, if_exists }`
  (no lookup; exec handles missing/type errors).
- `bind_table_ref(.Table { name, alias })` resolution order:
  1. CTE env (latest first) — existing.
  2. catalog table — existing `catalog_lookup`.
  3. catalog view — `view_lookup(catalog, name)`:
     - if canonical view name is already in `active`, fail Binder
       `infinite recursion detected in view ${vname}` (no golden case; prevents hang).
     - push canonical view name onto a copy of `active`.
     - parse the stored SQL: `bd.parser.parse_sql(sql)` -> expect one `.Query(q)` ast;
       renderer always emits a query (never a DDL statement).
     - `rel = bind_query(q, catalog, env, act)`; alias = provided alias or canonical
       view name; return `FromRes { rel, scope: single_scope(alias, rel.schema) }`
       (inlining like CTEs).
  4. else fail `Catalog Error: Table with name ${name} does not exist` (existing text).
  View references reflect current catalog because binding re-parses the stored SQL on
  every use; verified DuckDB views reflect later inserts/updates and break on dropped
  base tables/columns.

Exec `CreateView`:
- Determine `has_table = catalog.find(name) is .Some(_)`, `has_view = catalog.contains_view(name)`.
- If table exists:
  - `or_replace` -> fail Catalog `Existing object ${name} is of type Table, trying to replace with type View` (verified).
  - `if_not_exists` -> return `.Done`.
  - else -> fail Catalog `View with name "${name}" already exists!` (verified DuckDB uses this text even when the existing object is a table).
- If view exists:
  - `or_replace` -> `catalog.replace_view(View.new(name, sql))`; `.Done`.
  - `if_not_exists` -> `.Done` (verified `CREATE VIEW IF NOT EXISTS v` over existing view leaves it unchanged).
  - else -> fail Catalog `View with name "${name}" already exists!`.
- Else `catalog.add_view(View.new(name, sql))`; `.Done`.
- `CREATE VIEW IF NOT EXISTS v` over an existing **table** `v`: DuckDB succeeds as a
  no-op (verified); handle via has_table + if_not_exists -> Done.
- `CREATE OR REPLACE VIEW` over existing table: verified error above.
- Existing parser rejects OR REPLACE + IF NOT EXISTS together (DuckDB parser error). If
  parser accepts both, let or_replace win.

Exec `DropView`:
- If view exists -> `catalog.remove_view(name)`; `.Done`.
- Else if table exists -> fail Catalog `Existing object ${name} is of type Table, trying to drop type View` — even when `if_exists == true` (verified: `DROP VIEW IF EXISTS t` on a table still errors).
- Else if `if_exists` -> `.Done` (verified no-op).
- Else -> fail Catalog `View with name ${name} does not exist!` (verified; name not quoted in DuckDB's missing-view message).

Related table operations should also check views to match DuckDB (v0.1 currently only
looks at tables; no existing golden test asserts these messages):
- `DropTable` with a view of that name -> Catalog `Existing object ${name} is of type View, trying to drop type Table` (even with `if_exists`, verified `DROP TABLE IF EXISTS v` still errors). Only if neither exists: `if_exists` -> Done else existing missing-table error.
- `CreateTable` when a view has the name: `if_not_exists` -> Done (verified); else Catalog `Table with name "${name}" already exists!` (verified; existing v0.1 text is `Table with name $nm already exists!` without quotes — choose either; no test asserts it).
- `CreateTableAs` with `or_replace` over a view -> Catalog `Existing object ${name} is of type View, trying to replace with type Table` (verified); `if_not_exists` -> Done. Over a table, existing behaviour stays.
- `Insert` target that is a view: DuckDB `Catalog Error: ${name} is not an table`; optional.

### 4.3 UPDATE / DELETE / TRUNCATE / ALTER semantics

**UPDATE** (`Stmt.Update` -> `Statement.Update`):
- Parser: `UPDATE table [AS alias] SET col = expr {, col = expr} [WHERE expr] [RETURNING ...]`.
  LHS is a single unqualified identifier; DuckDB parser rejects qualified LHS
  (`Parser Error: Qualified column names in UPDATE .. SET not supported`). Table alias
  optional with or without `AS` (verified `UPDATE t AS q ...` and `UPDATE t q ...`).
- Planner:
  - Look up table (tables only). Missing but view exists -> Binder Error `Can only update base table!` (verified); otherwise missing -> Catalog `Table with name X does not exist`.
  - Scope = single source alias (`alias` or canonical table name) over table schema
    (flat indices `0..width`).
  - For each `(col_name, expr)`: resolve col via exact then ASCII-lower field index;
    missing -> Binder Error `Referenced update column ${col_name} not found in table!`
    (verified); duplicate target column -> Binder Error `Multiple assignments to same
    column "${col_name}"` (verified). Bind RHS in scope (clause `"UPDATE"`, agg_mode
    false, outer None) -> `to_cast(expr, field.ty)`.
  - WHERE bound in scope (clause `"WHERE"`, cast Boolean), optional.
  - RETURNING bound in scope (see below).
  - Statement carries canonical table, assignments (col index + cast expr), where,
    returning.
- Exec:
  - Find table; table schema `sch`, old columns.
  - Build `new_cols = new_cols(sch)` and `matched_rows: Vec<u64>`.
  - For each row `r`: evaluate WHERE on old columns; a row matches iff
    `value_truth(pred) == Some(true)` (NULL/false do not match).
    - If unmatched: push old row values into `new_cols`.
    - If matched: evaluate **all** assignment RHS against the old row first (verified:
      `UPDATE s SET a = b, b = a` swaps using old values), coercing each value via
      `new_cols[col].push_value(v)`; for columns without assignment push old value. A
      conversion failure aborts the statement before commit (verified: multi-row
      `UPDATE t SET a = CASE WHEN a = 2 THEN 'bad' ELSE a END` leaves the table exactly
      unchanged; cast `'abc'` to INT also errors with `Conversion Error: Could not
      convert string 'abc' to INT32`).
  - Commit `table.batch = make_batch(new_cols)` only after all rows succeed. Row order
    is preserved (verified `UPDATE s SET a = a * 10` keeps original row order).
  - RETURNING (if non-empty): evaluate over the **new** row values of matched rows in
    table order, build schema from `ReturnItem.name`/`expr.ty`, return `Outcome.Rows`;
    zero matches -> `.Rows` with 0 rows and the returning schema (verified `UPDATE t SET
    b='Q' WHERE a=99 RETURNING a,b` -> 0 rows). If RETURNING is absent, return one
    `Count` row (BIGINT column named `Count`) holding the number of matched rows,
    matching DuckDB 2.0.1. For UPDATE ... FROM the Count is the number of joined
    matches (e.g. 3 when two target rows yield three source matches), not distinct
    target rows; RETURNING still emits one row per joined match.
  - Type coercion follows existing `Column.push_value`/`cast_value`: e.g. INT column
    assigned double 3.2 -> 3, 3.7 -> 4 (verified rounding); assigning VARCHAR `'7'` to
    INT works -> 7 (verified); assigning text `'abc'` errors.

**DELETE** (`Stmt.Delete` -> `Statement.Delete`):
- Parser: `DELETE FROM table [AS alias] [WHERE expr] [RETURNING ...]`; alias optional
  with/without AS (verified `DELETE FROM t AS q ...`, `DELETE FROM t q ...`).
- Planner: table lookup; view -> Binder `Can only delete from base table!` (verified);
  missing table -> Catalog error. Scope alias = alias or canonical table name. WHERE
  Boolean; RETURNING bound in scope.
- Exec: iterate rows in order, evaluate WHERE on old columns; keep rows where predicate
  is not `Some(true)` (NULL/false both kept — verified `DELETE FROM t WHERE a < 2`
  leaves NULL-a rows). Build kept columns by copy; evaluate RETURNING over **deleted**
  rows (old values) in original order before/while discarding; commit kept columns; if
  RETURNING is non-empty return `Outcome.Rows` (0 rows schema if none deleted), else
  return a `Count` row holding the number of deleted rows (each target row counted
  once even when DELETE USING has duplicate source matches). Row order of remaining
  rows preserved (verified). DELETE without WHERE deletes all rows (returns 0 rows if
  returning; Count row otherwise).

**TRUNCATE** (`Stmt.Truncate` -> `Statement.Truncate`):
- Parser: `TRUNCATE [TABLE] ident` (DuckDB accepts both; verified); AST has no
  `IF EXISTS` (DuckDB `TRUNCATE TABLE IF EXISTS` is a syntax error, verified).
- Planner: table lookup; view -> Binder `Can only delete from base table!` (verified);
  missing -> Catalog `Table with name X does not exist!`. Statement.Truncate { table }.
- Exec: find table; replace its batch with fresh empty columns of the same schema (all
  column vectors cleared, same types/names/width); preserve row order trivially; return
  a `Count` row holding the number of truncated rows (0 for an empty table). Subsequent
  inserts/selects work against same schema (verified).

**ALTER TABLE** (`Stmt.AlterTable { table, action }` -> `Statement.AlterTable`):
- AST actions (4): AddColumn, DropColumn, RenameColumn, RenameTable.
- Planner:
  - Table lookup; if a view has the name -> Catalog `Can only modify view with ALTER
    VIEW statement` (verified); missing table -> Catalog `Table with name X does not
    exist!`.
  - AddColumn:
    - Resolve `type_name` via `resolve_type` (unknown type -> Catalog `Type with name X
      does not exist`).
    - If `default` AST Some:
      - If expression AST contains any Subquery/Exists/InSubquery -> Binder `DEFAULT
        value cannot contain subqueries` (verified).
      - Else if contains any `.Column` -> Binder `DEFAULT value cannot contain column
        names` (verified).
      - Else bind with `Scope.empty()` (clause `"DEFAULT"`, agg_mode false, outer None),
        then `to_cast(bound, ty)`.
    - Emit `AlterAction.AddColumn { name, ty, default, if_not_exists }` (do not fail on
      existing column at plan time; exec handles if_not_exists/no-op and error, matching
      DuckDB).
  - DropColumn:
    - Find col; missing and `if_exists` -> still emit action (exec no-op); missing and
      !if_exists -> Binder Error `Table "${table}" does not have a column with name
      "${name}"` (verified). If schema.len() == 1 and column exists -> Catalog Error
      `Cannot drop column: table only has one column remaining!` (verified; DuckDB
      forbids dropping the last remaining column). `CASCADE`/`RESTRICT` accepted; no
      dependency maintenance for flat tables (views just break on next use).
  - RenameColumn:
    - Find old; missing -> Binder Error `Table "${table}" does not have a column with
      name "${old}"` (verified). Find new: if new refers to an existing *different*
      column -> Catalog Error `Column with name ${new} already exists!` (verified);
      if same column (old == new, exact/case-insens) -> no-op success (verified
      `ALTER TABLE t RENAME COLUMN a TO a` returns OK with no change). Emit action.
  - RenameTable:
    - If any table or view already has `new` -> Catalog Error `Could not rename
      "${table}" to "${new}": another entry with this name already exists!` (verified).
    - Emit `RenameTable { new }`.
- Exec:
  - AddColumn: check existing column name (exact/ASCII-case-insensitive). If exists:
    if_not_exists -> `.Done`; else Catalog `Column with name ${name} already exists!`
    (verified). Evaluate default Expr once with empty row/cols (`outer` empty); None ->
    `Value.Null`; build new Column of type `ty` with `push_value(default)` for each
    existing row (backfills every row with the constant default or NULL; verified:
    `ADD COLUMN c VARCHAR DEFAULT 'd'` fills `'d'` on all 4 rows; no default fills NULL;
    default expression `1+2` -> 3; default `'5'` cast to INT -> 5; default `'abc'` to INT
    fails with Conversion Error and leaves table unchanged). Append field (nullable
    true, `Field.new(name, ty)`) to schema and the new column to batch; commit only on
    success.
  - DropColumn: if missing: if_exists -> `.Done`; else Binder error (same text; can be
    checked at exec too). If schema.len()==1 -> Catalog last-column error. Remove field
    at index and column at index from batch; commit.
  - RenameColumn: find old; missing -> Binder error; if new matches different existing
    column -> Catalog `Column with name ${new} already exists!`; same column -> `.Done`;
    else set `schema.fields[old_idx].name = new`; batch unchanged.
  - RenameTable: find table; if new occupied by any table/view (excluding itself?) ->
    Catalog rename error; else `table.name = new`. Views referencing old name remain
    text and fail on next use with missing-table binder error (verified DuckDB same).
- Error message note: planner-time vs exec-time checks can be split; whichever lane
  performs a check must use the same kind/message above. Recommended: checks needing
  schema (`drop last col`, missing col, duplicate new name, defaults) in planner so
  `plan_stmt` already rejects; existence of target column for AddColumn in exec (because
  IF NOT EXISTS interacts with catalog state at execution; planner/exec catalog is same
  per statement so either works; keep one owner to avoid duplicate error paths).

### 4.4 View SQL rendering (`planner/render.blood`, new file; planner lane)

`Statement.CreateView.sql` is produced by a dedicated `render_query(q) -> str` from the
parsed AST. Do **not** change `bd.plan.ast_render` (it is used for column naming;
changing it can break existing planner tests and names are not required to round-trip).

Rules (must round-trip through `parse_sql` to the same plan schema/types):
- Quote every identifier with double quotes, escaping `"` as `""`:
  `render_ident(name) = "\"" + name.replace("\"", "\"\"") + "\""`. This preserves
  quoted mixed-case identifiers and keyword-like names everywhere parser accepts
  identifiers (`take_ident` accepts `.QIdent`).
- Literals:
  - `Null` -> `NULL`; `Bool(b)` -> `true`/`false`.
  - `Int(v)` -> `std.text.show(v)` (non-negative; negative is `Unary.Neg`).
  - `Float(v)` -> `t = std.text.show(v)`; if `t` contains none of `.`, `e`, `E`, append
    `".0"`. Reason: planner types decimal literals via `parse_decimal_literal` using
    `std.text.show(v)`; re-parsing the same stored text gives the same type
    (`1.0` must not turn into `Int` `1`). Verified DuckDB view `SELECT 1.0` keeps
    `DECIMAL(2,1)` and `SELECT 1` keeps `INTEGER`.
  - `Text(s)` -> `'...'` with `'` doubled.
- Expressions: render all AST Expr variants with parentheses around binary/unary/case/
  cast as needed; function names: `quote_ident(name) + "(" + args + ")"` plus
  `DISTINCT` / `*` / `FILTER (WHERE ...)`; cast `CAST(expr AS type_name)` with
  `type_name` unchanged (parser accepts lowercase or `decimal(p,s)`); `::` not needed.
  Typed literals (`DATE '...'`) were parsed into `Cast(Text, type_name)` and render as
  `CAST('...' AS date)` (works; `resolve_type` accepts).
  `Subquery(q)` -> `(<query>)`; `Exists` -> `[NOT ]EXISTS (<query>)`; `InSubquery`,
  `InList`, `Between`, `Like` (IN/ILIKE), `IsNull`, `Tuple` `(e1, e2)` all enumerated.
- `Query`: optional `WITH name AS (query), ...`; `SetExpr`:
  - `Select`: `SELECT [DISTINCT] items [FROM refs] [WHERE ...] [GROUP BY ...] [HAVING ...]`
  - `Values`: `VALUES (row), (row)`
  - `SetOp`: `left UNION [ALL] right`, `INTERSECT`, `EXCEPT` (parenthesize child set ops
    if needed for associativity; parser precedence left-assoc).
- `OrderItem`: `expr [DESC|ASC] [NULLS FIRST|NULLS LAST]` (only emit flags present;
  default is nulls_last in planner; explicit flags preserved).
- `Limit`/`Offset` expressions.
- `TableRef`: Table `ident [AS alias]`; Subquery `(query) AS alias`; TableFunction
  `name(arg, ...) [AS alias]` (name unquoted? parser accepts word/QIdent; quote_ident
  works, table function lookup lowercases; use raw lowercased name for clarity);
  Join: optional `NATURAL` prefix or `ON expr` / `USING (ident, ...)`; kinds keywords
  `INNER JOIN`/`LEFT [OUTER] JOIN`/`RIGHT ...`/`FULL ...`/`CROSS JOIN`; always include
  `AS` before aliases so keywords cannot be misread.
- `SelectItem`: `*`, `ident.*`, `expr [AS alias]`.

Test: `planner/planner_tests.blood` round-trip cases: render→parse→plan for:
`SELECT 1.0, 1, 'a''b', "Q".x FROM ... JOIN ... USING (id) GROUP BY ... ORDER BY ...
NULLS FIRST LIMIT 5`, subquery, CTE, UNION ALL, quoted identifiers; compare schemas
names/types against original AST. Also parity view cases exercise it end-to-end.

### 4.5 RETURNING details

- Parser: `returning: Vec<SelectItem>` on Insert, InsertSelect, Update, Delete; empty if
  absent. `RETURNING *`, `RETURNING t.*`, `RETURNING expr [AS alias]`.
- Planner `bind_returning(items, scope, alias_name, catalog, clause="RETURNING", env, active)`:
  - For each item:
    - `.Star`: for every table schema field `i` -> `ReturnItem { name: field.name,
      expr: Expr { kind: .Column(i), ty: field.ty } }`. In UPDATE/DELETE/INSERT the table
      scope is flat table schema (`0..width`), so index = field index.
    - `.QualifiedStar(t)`: resolve `t` against the statement's single table alias
      (exact/case-insens); if unknown -> Binder `Referenced table "${t}" not found!`;
      else same expansion as Star.
    - `.Expr { expr, alias }`: bind expr in table scope (clause RETURNING, agg_mode
      false, outer None); `name = alias or (if expr is Column {name} then name else
      ast_render(expr))`; `ReturnItem { name, expr }`.
  - `returning` is bound **before** planning? In plan_stmt order irrelevant. For Insert
    VALUES, source rows are bound in empty scope as today; returning binds against the
    target table schema (indices in table column order, same as exec's `tmp` columns).
  - RETURNING may reference expressions, columns not assigned, subqueries (uncorrelated
    or correlated to table row through outer scope if binder passes table scope as outer?
    golden simple; can allow uncorrelated; correlated returning would evaluate with
    outer=[] at top, so reject OuterRef at RETURNING? Set outer=None on returning
    expressions unless exec passes table row as outer; simplest: bind returning with
    outer = Some(table_scope) and exec evaluates returning with `outer = tmp row values`,
    enabling `RETURNING (SELECT ... WHERE b.x = t.a)`. Document optional; Wave A golden
    uses simple columns.)
- Exec returns `Outcome.Rows(ResultSet { schema, batch })` where schema fields =
  ReturnItem names/types in order, batch columns built by evaluating ReturnItem.expr on
  each affected row (new values for UPDATE; inserted rows for INSERT; old/deleted rows
  for DELETE) in output order. No RETURNING -> one `Count` row (BIGINT) with affected
  row count. Zero affected rows with returning -> `.Rows` with 0 rows and schema
  (verified for UPDATE/DELETE).
- Verified outputs: INSERT `(9,'r') RETURNING a,b` -> `[(9,'r')]`; INSERT omitted
  column `(1) RETURNING a,b` -> `[(1,NULL)]`; INSERT SELECT returning -> inserted rows;
  UPDATE returning matched rows in table order, new values; DELETE returning deleted
  rows in table order, old values; `RETURNING a + 1 AS ap, b` aliases and names.

---

## 5. Verified execution edge cases and golden expected outputs

All rows/columns below were produced on DuckDB 1.4.0 by `/tmp/gen_expected.py` running
the exact `setup` + `query` strings from `tests/cases_v02.py`. Types shown are DuckDB
reported types; bloodduck's `types` mapping follows existing conventions.

### 5.1 Wave A case -> IR mapping and expected result

| case | IR constructs exercised | expected cols / rows |
|---|---|---|
| subq_scalar_select | `ScalarSubquery` (uncorrelated, aggregate inner) | `[one,mx,cb]` `[(1,3,2)]` |
| subq_scalar_empty_null | `ScalarSubquery` 0 rows -> NULL | `[none,one]` `[(NULL,1)]` |
| subq_scalar_where_eq_max | `ScalarSubquery` in Filter predicate | `[x]` `[(3,)]` |
| subq_scalar_from_subquery | `ScalarSubquery`, inner `FROM (SELECT...)` subquery | `[s]` `[(3,)]` |
| subq_in_subquery | `InSubquery` in WHERE | `[x]` `[(2,)]` |
| subq_not_in_subquery | `InSubquery negated` | `[x]` `[(1,),(3,)]` |
| subq_not_in_null_trap | NOT IN over `{2,NULL}` -> all NULL filtered | `[x]` `[]` |
| subq_in_null_semantics | `InSubquery` 3VL, empty/NULL/match | `[a,b,c,d]` `[(True,NULL,NULL,False)]` |
| subq_exists_literal | `Exists`/`Exists negated` uncorrelated in SELECT | `[e1,e2,e3]` `[(True,False,True)]` |
| subq_correlated_exists | `Exists` + `OuterRef` in WHERE | `[x]` `[(2,)]` |
| subq_correlated_not_exists | `Exists negated` + `OuterRef` | `[x]` `[(1,),(3,)]` |
| subq_correlated_in | `InSubquery` + `OuterRef` (inner WHERE refs outer alias) | `[x]` `[]` |
| subq_having | `ScalarSubquery` in HAVING (uncorrelated) | `[k,s]` `[('a',6),('b',10)]` |
| subq_correlated_scalar_alias | `ScalarSubquery` + `OuterRef` in SELECT, `max`/`count` | `[x,prev,cnt]` `[(1,NULL,0),(2,NULL,1),(3,2,0)]` |
| dml_update_where | `Update`, assignments cast, WHERE | `[a,b]` `[(1,'X'),(2,'y'),(2,NULL),(NULL,'z')]` |
| dml_update_expr | `Update` RHS arithmetic old row | `[a,b]` `[(11,'x'),(12,'y'),(12,NULL),(NULL,'z')]` |
| dml_update_set_null | `Update` set NULL | `[a,b]` `[(1,NULL),(2,'y'),(2,NULL),(NULL,'z')]` |
| dml_update_all_rows | `Update` all rows, then aggregates | `[n,nb,mn,mx]` `[(4,4,'z','z')]` |
| dml_delete_where | `Delete` WHERE (NULL preserved) | `[a,b]` `[(2,'y'),(2,NULL),(NULL,'z')]` |
| dml_delete_all | `Delete` no WHERE | `[n]` `[(0,)]` |
| dml_truncate_table | `Truncate` | `[n]` `[(0,)]` |
| ddl_alter_add_col_default | `AlterTable.AddColumn default` | `[a,b,c]` `[(1,'x','d'),(2,'y','d'),(2,NULL,'d'),(NULL,'z','d')]` |
| ddl_alter_add_col_null | `AlterTable.AddColumn` no default | `[a,b,c]` `[(1,'x',NULL),(2,'y',NULL),(2,NULL,NULL),(NULL,'z',NULL)]` |
| ddl_alter_drop_col | `AlterTable.DropColumn` | `[a]` `[(1,),(2,),(2,),(NULL,)]` |
| ddl_alter_rename_col | `AlterTable.RenameColumn` | `[z,b]` `[(1,'x'),(2,'y'),(2,NULL),(NULL,'z')]` |
| ddl_alter_rename_then_insert | RenameColumn then Insert (new name) | `[a,label]` `[(1,'x'),(2,'y'),(2,NULL),(9,'w'),(NULL,'z')]` |
| ddl_create_view | `CreateView`, `ScalarSubquery`? no; view bind+`Project` | `[d,b]` `[(2,'x'),(4,'y'),(4,NULL)]` |
| ddl_create_or_replace_view | `CreateView or_replace` | `[a]` `[(2,),(3,),(3,)]` |
| ddl_drop_view | `DropView`, then `CreateTable` same name | `[q]` `[(7,)]` |
| dml_insert_returning | `Insert returning` | `[a,b]` `[(9,'r')]` |
| dml_update_returning | `Update returning` | `[a,b]` `[(2,'x')]` |
| dml_delete_returning | `Delete returning` | `[a,b]` `[(2,'y'),(2,NULL)]` |
| join_using_full_coalesce | USING join + Project coalesce + hidden raw keys + qualified refs | `[id,aid,bid,x,y]` `[(1,1,NULL,'p',NULL),(2,2,2,'q','r'),(3,NULL,3,NULL,'s'),(NULL,NULL,NULL,'n',NULL),(NULL,NULL,NULL,NULL,'m')]` |
| join_using_left | LEFT USING | `[id,x,y]` `[(1,'p',NULL),(2,'q','r'),(NULL,'n',NULL)]` |
| join_using_right | RIGHT USING | `[id,x,y]` `[(2,'q','r'),(3,NULL,'s'),(NULL,NULL,'m')]` |
| join_using_full | FULL USING | `[id,x,y]` `[(1,'p',NULL),(2,'q','r'),(3,NULL,'s'),(NULL,'n',NULL),(NULL,NULL,'m')]` |
| join_using_multiple_cols | USING (id,k) 2 keys | `[id,k,x,y]` `[(1,2,'p','r')]` |
| join_using_chain | two USING joins, remapped scope/hidden | `[id,x,y,z]` `[(2,'q','r','r2')]` |
| join_using_mixed_on | USING then ON (no coalesce on 2nd) | `[id,id,id,x,y,z]` `[(2,2,2,'q','r','r2')]` |
| join_natural_single | NATURAL (common id) | `[id,x,y]` `[(2,'q','r')]` |
| join_natural_multiple | NATURAL (common id,k) | `[id,k,x,y]` `[(1,2,'p','r')]` |
| join_using_self | self-join aliased t1/t2 USING(id) | `[x1,x2]` `[('p','p'),('q','q')]` |

### 5.2 Additional verified semantics (beyond golden cases)

- Scalar subquery >1 row: `SELECT (SELECT x FROM a)` with a=(1),(2) ->
  `Invalid Input Error: More than one row returned by a subquery used as an expression -
  scalar subqueries can only return a single row.`; same error inside WHERE
  `x = (SELECT x FROM b)`.
- Subquery column count: scalar/IN with 2 columns -> `Binder Error: Subquery returns 2
  columns - expected 1`; EXISTS with 2 columns valid.
- IN empty and NULL: `NULL IN (SELECT 1 WHERE false)` = false; `NULL NOT IN (SELECT 1
  WHERE false)` = true; `NULL IN (SELECT 1)` = NULL; `NULL NOT IN (SELECT 1)` = NULL;
  `1 NOT IN (SELECT 1 UNION ALL SELECT NULL)` -> NULL when 1 not found, false when 1
  found (match dominates); `DELETE` NULL ordering etc. unaffected.
- Correlated EXISTS NULL: `b.x = a.x` with both NULL is not true -> EXISTS false.
- Correlated IN in SELECT: `a.x IN (SELECT b.x FROM b WHERE b.x = a.x)` returns
  `(1,False),(2,True),(3,False),(NULL,False)` (empty subquery result due to NULL
  equality -> false, not NULL).
- USING/NATURAL key type rules: INNER/LEFT -> left type; RIGHT -> right type; FULL ->
  COALESCE, mixed VARCHAR/INTEGER binder error (`Cannot mix values of type VARCHAR and
  INTEGER in COALESCE operator - an explicit cast is required`).
- `SELECT ja.*` after USING returns raw left columns including raw key; `SELECT *`
  returns coalesced key once at left position.
- ALTER: ADD existing duplicate error `Column with name a already exists!`; IF NOT
  EXISTS -> no-op; ADD DEFAULT column ref -> `Binder Error: DEFAULT value cannot contain
  column names`; ADD DEFAULT subquery -> `Binder Error: DEFAULT value cannot contain
  subqueries`; ADD NOT NULL constraint (parser) -> `Adding columns with constraints not
  yet supported`; drop last column -> `Catalog Error: Cannot drop column: table only has
  one column remaining!`; drop missing -> `Binder Error: Table "t" does not have a
  column with name "nope"`; drop IF EXISTS missing -> no-op; rename missing same binder
  text; rename to existing -> `Catalog Error: Column with name b already exists!`;
  rename table collision -> `Catalog Error: Could not rename "t" to "t2": another entry
  with this name already exists!`.
- View namespace/error texts: duplicate view -> `Catalog Error: View with name "v"
  already exists!`; missing view drop -> `Catalog Error: View with name nope does not
  exist!`; `DROP VIEW IF EXISTS` missing -> no-op; drop type mismatch -> `Catalog Error:
  Existing object v is of type View, trying to drop type Table` (and inverse);
  `CREATE TABLE v` over view -> `Catalog Error: Table with name "v" already exists!`;
  `CREATE VIEW v` over table -> `Catalog Error: View with name "v" already exists!`;
  `CREATE OR REPLACE VIEW` over table -> `Existing object v is of type Table, trying to
  replace with type View`; IF NOT EXISTS over any existing object -> no-op.
- Views re-bound on use: inserting/updating base tables is visible; renaming base table
  (`ALTER TABLE t RENAME TO t2`) or dropping referenced column makes view query fail
  with the normal missing table/column binder error.
- DML on views: UPDATE -> `Binder Error: Can only update base table!`; DELETE/TRUNCATE
  -> `Binder Error: Can only delete from base table!`; ALTER -> `Catalog Error: Can only
  modify view with ALTER VIEW statement`; INSERT -> `Catalog Error: v is not an table`.
- UPDATE conversion failure leaves table unchanged (verified); INSERT multi-row
  conversion failure leaves table unchanged (v0.1 atomic tmp-column strategy already).
- UPDATE RHS uses old row values for all assignments (swap works: `(1,2),(3,4)` ->
  `(2,1),(4,3)`); row order preserved; DELETE preserves remaining row order and keeps
  rows whose WHERE is NULL; TRUNCATE preserves schema for later INSERT/SELECT.
- DuckDB 2.0.1 returns one `Count` (BIGINT) row for INSERT/UPDATE/DELETE without
  RETURNING; bloodduck now matches this. Standalone INSERT/UPDATE/DELETE/UPDATE FROM/
  DELETE USING report the affected count (UPDATE FROM counts joined matches; DELETE
  USING counts each deleted target row once). RETURNING rows are unchanged. The parity
  harness locates the query result block via a start marker because setup DML now also
  emits Count blocks.
- Parser: `INSERT ... OVERRIDING {SYSTEM|USER} VALUE` consumes the required VALUE token
  and reaches the binder's honest `NotImplemented` ("OVERRIDING is not implemented yet");
  `SERIES` and missing `VALUE` are parser errors. Tuple SET rejects duplicate columns
  (`Multiple assignments to same column "a"`) and zero-arity RHS (`expected N values,
  got 0`). Qualified `* EXCLUDE` validates its qualifier and reports missing columns as
  `Column "z" in EXCLUDE list not found in <table/alias>`; unqualified `*` keeps the
  `FROM clause` wording. MERGE/PIVOT/CREATE OR REPLACE TABLE/INSERT OR REPLACE|IGNORE
  guards remain `NotImplemented`.

---

## 6. Lane split and contracts

All packages own disjoint directories; no lane edits another package, `tests/cases_v02.py`,
`tests/parity_v02.py`, `PLAN.md`, `INTERFACES.md`, or `workspace.blood`. Each lane's own
tests live in its package's `*_tests.blood`. Final binary rebuild/parity run is parent or
cli lane after all packages are green.

### 6.1 Ownership

| lane | owns | deliverables |
|---|---|---|
| types (0) | `types/types.blood`, `types/types_tests.blood` | `View`, `Catalog.views`, new Catalog functions in §4.1 |
| parser (1) | `parser/ast.blood`, `parser/parse.blood`, `parser/parser_tests.blood` | AST additions §1.2, grammar §1.3, parser tests (new stmt forms, RETURNING, USING/NATURAL, existing subqueries) |
| planner contract drop (2a) | `planner/plan.blood` only | exact enum/struct/Statement additions §2.1 (no bodies) |
| planner bodies (2b) | `planner/bind.blood`, `planner/bind_expr.blood`, `planner/scope.blood`, `planner/render.blood` (new), `planner/planner_tests.blood` | subquery binding/OuterRef, DML/DDL/View planning, USING/NATURAL lowering+Scope, renderer, tests |
| exec (3) | `exec/exec.blood`, `exec/exec_tests.blood` | ExprKind eval, outer context, statement executors, view/alter behavior, tests |

### 6.2 Frozen signatures and handshakes

Frozen/contract APIs after Wave A (write these exact shapes; no lane changes another
lane's file):

```blood
// types/types.blood (types lane)
pub struct View { name: str, sql: str }
pub fn View.new(move name: str, move sql: str) -> View
pub struct Catalog { tables: Vec<Table>, views: Vec<View> }
pub fn Catalog.new() -> Catalog
pub fn Catalog.find_view(c: Catalog, name: str) -> Option<u64>
pub fn Catalog.contains_view(c: Catalog, name: str) -> bool
pub fn Catalog.view(c: Catalog, name: str) -> Option<View>
pub fn Catalog.view_names(c: Catalog) -> Vec<str>
pub fn Catalog.add_view(mut c: Catalog, move v: View)
pub fn Catalog.replace_view(mut c: Catalog, move v: View)
pub fn Catalog.remove_view(mut c: Catalog, name: str) -> bool
// unchanged: find, contains, schema_of, names, add_table, remove_table, Table/Column/Batch APIs

// parser
pub fn parse_sql(sql: str) -> Vec<Stmt> fails { bd.types.DbError }   // unchanged signature
// ast.blood additions exactly §1.2 (Stmt variants + fields, AlterAction, JoinConstraint, TableRef::Join.constraint)

// planner/plan.blood
pub enum ExprKind { ... }               // exactly §2.1 additions
pub struct Assignment { col: u64, expr: Expr }
pub struct ReturnItem { name: str, expr: Expr }
pub enum AlterAction { ... }            // exactly §2.1
pub enum Statement { ... }              // exactly §2.1
// unchanged public entry points:
pub fn plan_sql(sql: str, catalog: bd.types.Catalog) -> Vec<Statement> needs { std.sys.Fs } fails { bd.types.DbError }
pub fn plan_stmt(stmt: bd.parser.Stmt, catalog: bd.types.Catalog) -> Statement needs { std.sys.Fs } fails { bd.types.DbError }

// exec
pub fn execute(mut catalog: bd.types.Catalog, stmt: bd.plan.Statement) -> bd.types.Outcome needs { std.sys.Fs } fails { bd.types.DbError } // unchanged signature
```

Execution handshake (exec lane may assume):
- `ExprKind.ScalarSubquery/InSubquery/Exists/OuterRef` invariant §2.4.
- `Statement.Update/Delete/AlterTable/CreateView/DropView/Truncate` fields §2.1;
  `Update.assignments` expressions already cast to target column type; `where_` already
  cast Boolean; `ReturnItem.expr` types are final; `AlterTable.AddColumn.default` is
  already cast to `ty` and contains no column/subquery refs; planner has validated
  existence/duplicate/last-column rules as noted in §4.3 where it is responsible;
  exec still re-checks existence/if-not-exists/duplicates for robustness and must not
  rely on planner having rejected catalog races (CLI is single-threaded per statement).
- Planner USING lowering assumes exec Join+Project semantics unchanged (Join output
  schema left ++ right; Project evaluates Column(i) over its input schema; outer join
  NULL padding as today). No new Node.
- Planner view binding assumes exec stores `Statement.CreateView.sql` verbatim in
  `Catalog.views` and `DropView` removes only views; planner re-parses on every FROM.

### 6.3 Sequence / compile gates

Blood enums are matched exhaustively in the existing code (verified `match stmt` in
planner/exec, `match e.kind` in exec). Adding variants/fields breaks compilation of
consumers until they add arms/fields. Therefore contract type edits must be landed in a
known order, not simultaneously by unrelated lanes:

1. **types lane first** (leaf package): add View/Catalog.views/functions + types tests.
   No other package breaks (`Catalog.new` used everywhere; grep confirmed no Catalog
   literal construction outside types). `blood test types` green.
2. **parser lane** lands `parser/ast.blood` + `parse.blood` + parser tests together.
   `blood test parser` green. Note: `planner` will not compile until planner lane adds
   arms for new Stmt variants; that is expected and confined to planner.
3. **planner contract drop**: planner lane (or a single "contracts" edit owned by
   planner lane) writes `planner/plan.blood` additions FIRST (enum/struct/Statement
   shapes §2.1) and immediately writes exhaustive handling stubs/arms in
   `bind.blood`/`bind_expr.blood` enough to compile? A cleaner split:
   - planner lane edits `plan.blood` additions and `bind*.blood` skeleton arms that
     return NotImplemented for new Stmt/Expr cases; commit this as the contract drop.
   - Once `plan.blood` is on disk at the agreed shapes, **reported to exec lane**, exec
     lane starts implementing its match arms and bodies in parallel with planner lane
     finishing bind/scope/render. Exec may need to add `OuterRef`/subquery branches and
     new Statement arms in the same file it owns; no planner file touched after the
     contract drop except planner's own.
   - planner lane verifies `blood test planner` green (against the new AST);
   - exec lane verifies `blood test exec` green (against the new plan.blood). While
     planner bodies are still incomplete, exec can still compile/test against
     `plan.blood` because plan.blood is stable; if planner adds new private helpers or
     changes bind signatures, exec doesn't care.
4. **Final integration**: build `bloodduck-bin` (cli lane/parent), run
   `tests/parity.py` (v0.1 regression) and `tests/parity_v02.py -k subq`, `-k dml`,
   `-k ddl`, `-k using`, `-k natural` (or full `--summary-only`), plus `blood check` on
   all packages.

Parallelism summary:
- parser lane and types lane can run in parallel (disjoint packages, parser only needs
  types' existing surface; neither waits for the other). Their contract drops must land
  before planner bodies.
- After parser AST is on disk, planner can write `plan.blood` contract; exec can work on
  `exec.blood` helper refactors that do not depend on plan additions until contract
  drop (e.g. outer-context plumbing can be staged, but compile gate waits for
  plan.blood). To minimize red build time: land types -> parser -> plan.blood contract
  drop -> planner bodies || exec bodies -> integration.
- Within exec, one owner is strongly preferred because adding an `outer` parameter to
  `eval`/`run_rel` touches ~all of `exec.blood`; splitting exec across agents would
  conflict.

### 6.4 Test additions per lane

- types: Catalog views add/find/replace/remove tests; existing tests green.
- parser: parse each new statement form (including aliases with/without AS, RETURNING
  star/qualified/expr, ALTER four actions + IF NOT EXISTS/IF EXISTS/CASCADE, CREATE VIEW
  OR REPLACE/IF NOT EXISTS, DROP VIEW IF EXISTS), USING list + NATURAL + joins with
  ON/USING/CROSS, subquery/tuple ASTs; error cases (qualified UPDATE LHS, ALTER ADD
  constraints, OR REPLACE + IF NOT EXISTS).
- planner: hand-built AST plan_stmt tests for Update/Delete/Truncate/Alter/CreateView/
  DropView; SQL plan tests for subqueries (scalar/IN/EXISTS/correlated OuterRef indices),
  USING/NATURAL schema/order/scope resolution (`SELECT *`, `t.*`, qualified raw keys,
  chained using, mixed ON), render_query round-trip; binder error messages from §4/§5.
- exec: hand-built plans for every new ExprKind/Statement; DuckDB-verified row outputs
  for the verified cases in §5; error-path/atomicity tests (failed UPDATE/ALTER/INSERT
  leaves catalog unchanged); view late-binding and namespace tests.

---

## 7. Open risks / what could break existing passing parity

1. **Exhaustive-match compile breaks**: adding `Stmt` variants breaks `planner/bind.blood`
   `plan_stmt`; adding `ExprKind` variants breaks `exec/exec.blood` `eval` (and planner's
   `expr_same` if new ExprKind can appear in expressions used by ORDER BY/group matching —
   `expr_same` currently matches all ExprKind and needs arms for the new variants; make
   subquery equality conservative: compare structurally or return false unless same
   kind/rel? For ORDER BY matching, scalar subqueries rarely compare; return false for
   new kinds except identical pointer-less deep compare is optional. Add arms regardless
   for exhaustiveness). Adding `Statement` variants/fields breaks `exec.execute` and any
   test pattern construction; `TableRef::Join` field rename breaks `parser_tests.show_ref`
   and planner join match. These are compile gates, not runtime regressions—do the
   contract drops in order §6.3.
2. **Subquery outer-context correctness**: `OuterRef` indices must match the row schema
   at the expression's evaluation point. Aggregate/HAVING/ORDER BY aggregate contexts
   evaluate over Aggregate output, not FROM scope; reject correlated refs there
   (`NotImplemented`) rather than binding with wrong indices. Nested correlation depth >
   1 is rejected (pass `outer=None` to nested subqueries) rather than silently binding to
   the inner row. Test `subq_correlated_scalar_alias` (SELECT list), `subq_having`
   (uncorrelated HAVING), `subq_correlated_exists`/`in` (WHERE).
3. **InSubquery NULL/empty order**: must check subquery empty before returning NULL for a
   NULL arg; otherwise `NULL IN (empty)` diverges (DuckDB false, not NULL). Match
   dominates NULL; test all verified cases in §2.4. `InList` code is separate and must not
   be changed accidentally.
4. **Scalar subquery runtime errors**: >1 row must fail the statement (InvalidInput)
   rather than returning a row; can't be caught at bind time because table data is
   runtime. Exec must not trap.
5. **USING/NATURAL scope/hidden mapping**: highest-risk planner change. `SELECT *`
   expansion, `t.*`, qualified raw keys, chained USING, and mixed USING+ON all depend on
   `Source.indices`/`star`/`using_cols` and hidden-column remapping; current
   `Source.offset` and `bind_select` star loops must be replaced consistently. Existing
   joins without USING must keep exact output order and error messages; run full v0.1
   parity + planner tests. Using key type rules differ by join kind (inner/left left
   type, right right type, full COALESCE with mixed-type error). If hidden bookkeeping
   proves buggy, fallback is adding using metadata to `Node::Join` (requires exec
   agreement and is a larger IR change).
6. **View storage as SQL text**: renderer fidelity is the main risk. Literal Float typing
   (`1.0` must stay DECIMAL(2,1), not Int), quoted mixed-case identifiers, strings with
   quotes, aggregate/function casing, ORDER BY NULLS flags, subqueries/CTEs/set ops must
   round-trip. Do not change `ast_render` (name generation); add separate renderer and
   round-trip tests. Late binding deliberately mirrors DuckDB (views break after base
   table rename/drop); `CREATE OR REPLACE VIEW v AS SELECT * FROM v` can become
   self-referential because binding occurs before replacement — active-view recursion
   guard returns a binder error instead of hanging. Views in `types.Catalog` cannot hold
   `Rel` because types cannot depend on planner.
7. **Table/view namespace updates**: existing `CreateTable`/`DropTable`/`CreateTableAs`
   paths currently ignore views. Golden `ddl_drop_view` creates table `v` after dropping
   view; no conflict. To match DuckDB on collisions, add view checks; verified messages
   in §4.2. `DROP VIEW IF EXISTS`/`DROP TABLE IF EXISTS` on the wrong object type still
   error in DuckDB (IF EXISTS only suppresses missing, not wrong type).
8. **RETURNING scope expansion**: returning fields on AST/plan `Insert`/`InsertSelect`/
   `Update`/`Delete` are additions beyond the parent's list; if declined, 3 golden cases
   (`dml_insert_returning`, `dml_update_returning`, `dml_delete_returning`) cannot pass.
   Recommend confirming acceptance. Returning schema names/types must be stable for CSV
   output (aliases honored; `*` expands table columns; qualified star alias validated).
9. **DML result shape**: DuckDB 2.0.1 returns one `Count` (BIGINT) row for DML without
   RETURNING; bloodduck now matches this for INSERT/UPDATE/DELETE/UPDATE FROM/DELETE
   USING/TRUNCATE. Standalone DML reports the affected count (UPDATE FROM = joined
   matched rows; DELETE USING = each deleted target row once); RETURNING results are
   unchanged. The parity harness reads the query block between a start marker and the
   trailing sentinel so setup DML Count blocks do not pollute comparisons.
10. **ALTER/DEFAULT binding**: default expressions must reject column refs and subqueries
    with DuckDB's messages (binder pre-scan); defaults are cast to target type and
    evaluated once then pushed per row; conversion failure must leave schema/table
    unchanged (build column before mutating). Drop last column is planner/exec error;
    ADD IF NOT EXISTS/duplicate column paths need both planner/exec consistency to avoid
    double-emit or wrong message.
11. **Atomicity**: UPDATE must evaluate all assignments per row against old values before
    any write and build new columns off to the side; DELETE keeps rows where WHERE is not
    true (NULL kept); conversion failure anywhere leaves batch unchanged. Exec's existing
    Insert already builds tmp columns then commits; extend returning without breaking
    that ordering.
12. **Error-message exactness**: verified DuckDB texts in §4/§5 use `Binder Error:
    ...`, `Catalog Error: ...`, `Invalid Input Error: ...` mapped to `DbError` kinds
    (`Binder`, `Catalog`, `InvalidInput`, `Conversion`). Existing v0.1 code sometimes
    omits quotes (`Table with name $nm already exists!`) and existing tests only check
    substrings; prefer verified texts for new paths, avoid changing old messages unless
    needed. `cases_v02.py` error cases only require substrings (`no_such_table_v02`,
    `zz`, `Error`, `frobnicate_v02`) — none of the new error cases are in `expect_error`
    (all 42 Wave A golden cases are value comparisons; DML/DDL returning/view cases
    compare rows).
13. **Performance**: correlated subqueries run per row with nested loops (no caching of
    uncorrelated subqueries, no semi-join rewrite). Golden cases are tiny; do not let
    this regress `tests/bench.py` (bench query has no subqueries). Future Wave F work.
14. **Parser reserved words**: adding `set`/`returning` to `RESERVED_ALIAS` could reject
    a previously valid column alias named `set`/`returning` in v0.1 SQL; no v0.1 golden
    case uses them (grep tests/cases.py), low risk. Do not reserve broad words.
15. **42 vs 32**: task said 32 Wave A cases; `cases_v02.py` has 42 matching categories
    (14 subq + 10 dml + 8 ddl + 10 join using/natural). Spec covers all 42.

---

## 8. Decisions for parent confirmation

1. Add `returning: Vec<SelectItem>` to `Stmt.Insert/InsertSelect/Update/Delete` and
   `Statement.Insert/Update/Delete` (needed for 3 golden cases; not in the task's listed
   AST fields).
2. Use one unified subquery evaluation mechanism (`ScalarSubquery`/`InSubquery`/`Exists`
   expressions + `OuterRef`, per-row outer context), not Semi/Anti join lowering in
   Wave A. Optional future optimization can rewrite correlated WHERE EXISTS/IN to
   Semi/Anti; NULL semantics and SELECT-list correlated subqueries are why Wave A uses
   expression eval.
3. `Catalog` gains `views: Vec<View>` with `View { name, sql }` and view SQL text is
   rendered from AST by `planner` (`render_query`), then re-parsed/re-bound on use.
   Alternatives (storing bound `Rel` in types) violate package dependency DAG; storing a
   materialized snapshot is semantically wrong (views must see later base-table writes).
4. `TableRef::Join` replaces `on: Option<Expr>` with `constraint: JoinConstraint`
   (`None/On/Using/Natural`); plan `Node::Join` unchanged.
5. USING/NATURAL lowering via `Join + Project` + Scope index maps/hidden raw key columns,
   no new `Node` kind; fallback `Node::Join` metadata field only if planner implementation
   finds hidden mapping too complex.
6. Tuple `IN (subquery)` row values are rejected in Wave A (documented DuckDB semantics
   in §1.4); not exercised by golden cases.
7. Update/DropTable/CreateTable namespace checks against views added for DuckDB
   compatibility; existing v0.1 table message text kept unless lane chooses to match
   DuckDB quotes (no test asserts it).

---

## 9. Summary (doc location, key decisions, verified behavior)

- Doc path: `/home/garrett/workspace/bloodduck/docs/plan-v02-design.md`.
- Key decisions: AST adds Update/Delete/Truncate/AlterTable(AlterAction)/CreateView/
  DropView + RETURNING fields + JoinConstraint; plan IR adds `ScalarSubquery`,
  `InSubquery`, `Exists`, `OuterRef` ExprKind variants plus DML/DDL/View Statement
  variants (no new Node); subqueries evaluate with an outer-row context (no Semi/Anti
  lowering in Wave A); USING/NATURAL lower to existing Join+Project with planner Scope
  maps and hidden raw key columns; views live in `types.Catalog.views` as SQL text
  rendered by planner and re-bound on use; DML/DDL execute atomically against in-memory
  columnar Batches with exact DuckDB NULL/type/error semantics.
- Verified behaviors: 42 golden Wave A expected outputs captured; DuckDB 1.4.0 probes
  confirmed scalar >1-row error, 3VL IN/NOT IN with NULL/empty, correlated EXISTS/IN
  NULL behavior, USING coalescing/order/type-per-kind/qualified raw column access,
  FULL USING type-mismatch error, NATURAL common-column ordering and empty-common
  error, UPDATE old-row RHS/atomicity/row order, DELETE NULL-preserving order,
  ALTER ADD default/backfill/cast/last-column errors, view late binding/namespace/error
  messages, and DDL/DML on views errors.
- P7 DML review fixes: INSERT/UPDATE/DELETE/UPDATE FROM/DELETE USING without RETURNING
  return a BIGINT `Count` row matching 2.0.1 (INSERT count = inserted; UPDATE = matched;
  UPDATE FROM = joined matches; DELETE/USING = deleted target rows counted once;
  TRUNCATE = truncated rows); RETURNING rows unchanged. Probe: UPDATE FROM (2 targets,
  3 joined matches) -> 3, empty -> 0, first source match wins; DELETE USING duplicate
  source -> deleted once. RETURNING/qualified-star `EXCLUDE` validates qualifiers and
  uses `not found in <table/alias>` whereas unqualified `*` keeps `not found in FROM
  clause`; `SELECT t.* EXCLUDE (z)` reports `in t`, `RETURNING u.* EXCLUDE (x.b)`
  reports `in u`. Parser consumes required `VALUE` after `OVERRIDING {SYSTEM|USER}` so
  binding reaches `NotImplemented` ("OVERRIDING is not implemented yet"); SERIES and
  missing VALUE are parser errors. Tuple SET duplicate-column and zero-arity errors
  match oracle; MERGE/PIVOT/CREATE OR REPLACE TABLE/INSERT OR REPLACE|IGNORE guards
  remain `NotImplemented` (all covered by tests/cases_p7.py + planner/exec tests).
- Parent decisions requested: RETURNING fields, unified subquery Eval vs Semi/Anti,
  Catalog views-as-SQL, JoinConstraint AST shape, Tuple-IN out of scope, view namespace
  checks.
