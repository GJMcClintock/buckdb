# bloodduck — DuckDB-compatible analytical engine in Blood

Goal: a 1:1 reimplementation of DuckDB's SQL engine in the Blood language, built to be
faster and leaner in memory than DuckDB. This file is the parity ledger; INTERFACES.md is
the subagent contract.

Layout (workspace members, see workspace.blood):

| package | namespace | owns |
|---|---|---|
| types | bd.types | LogicalType, Value, Schema, columnar Column/Batch/Table, Catalog, DbError + DuckDB display/parse helpers |
| parser | bd.parser | lexer + recursive-descent parser -> AST (ast.blood frozen) |
| functions | bd.functions | scalar function registry/eval, like_match, aggregate states |
| planner | bd.plan | binder: SQL AST -> bound Rel/Expr plan (plan.blood frozen) |
| exec | bd.exec | executor: Rel -> columnar Batch, DDL/DML on Catalog |
| storage | bd.storage | CSV + Parquet readers -> Table |
| cli | bd.cli | bloodduck binary: -c SQL, REPL, box/CSV output |

## Parity ledger (v0.1)

In scope (must):
- Types: flat DuckDB types, DECIMAL(p,s), DATE/TIME/TIMESTAMP, BLOB.
- SQL: SELECT (projection, WHERE, GROUP BY/HAVING, ORDER BY, LIMIT/OFFSET, DISTINCT),
  INNER/LEFT/RIGHT/FULL/CROSS joins, CTEs, UNION [ALL]/INTERSECT/EXCEPT, VALUES, CASE,
  CAST/TRY_CAST, BETWEEN, LIKE/ILIKE, IN (list), IS [NOT] NULL.
- Scalar functions (see INTERFACES.md list) and aggregates COUNT/SUM/AVG/MIN/MAX/FIRST
  with DISTINCT and FILTER (WHERE ...).
- DDL/DML: CREATE TABLE [IF NOT EXISTS], CREATE TABLE AS, DROP TABLE, INSERT (VALUES/SELECT).
- Persistence: read_csv, read_parquet table functions (PLAIN + dictionary, uncompressed/snappy/zstd/gzip, flat columns).
- DuckDB semantics: three-valued logic, `/` = DOUBLE, `//` integer division, `%`, div-by-zero = NULL,
  NULL sorts last ASC / first DESC, booleans print true/false, `||` concat.

Out of scope for v0.1 (documented, not hidden):
- Compression codecs in a native file format, WAL, MVCC, indexes (ART), ALTER/UPDATE/DELETE,
  window functions, PIVOT, ATTACH, extensions, prepared statements, `.duckdb` file-format
  read/write interop (goose in Rust covers the native format; bloodduck starts as an
  in-memory engine over CSV/Parquet), scalar/IN subqueries, recursive CTEs.

## Testing contract

- Every package: `blood test <pkg>` green, `blood check <pkg>` green.
- Golden SQL parity suite: `tests/parity.py` runs cases against duckdb-python 1.4.0
  (`/home/garrett/workspace/goose/.venv-gt/bin/python`) and `bloodduck --csv`, compares values.
- Benchmark: `tests/bench.py` (lineitem-like Parquet, filter+aggregate), reports wall time and
  peak RSS for duckdb vs bloodduck.

## Status log

- 2026-12-23: skeleton + types package (11 tests green) + frozen AST/plan/API contracts.
