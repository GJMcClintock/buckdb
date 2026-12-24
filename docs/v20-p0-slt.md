# P0: DuckDB 2.0.1 sqllogictest shard baseline

Baseline recorded 2026-12-24 against repo-root `bloodduck-bin` (`bloodduck 0.1.0`).
Oracle checked separately with DuckDB 2.0.1 (`/home/garrett/.venvs/duckdb-2.0/bin/python`,
`duckdb.__version__ == "2.0.1"`).

## Corpus provenance

- Source: <https://github.com/duckdb/duckdb>, tree `test/sql/**` at tag `v2.0.1`
- Commit: `8d78114e90a53823803660bf821f6073ac87da8c` (DuckDB 2.0.1)
- Fetch: `https://raw.githubusercontent.com/duckdb/duckdb/8d78114e90a53823803660bf821f6073ac87da8c/<path>`
- Vendored layout: `tests/slt/<path-relative-to-test/sql>` (e.g.
  `test/sql/aggregate/aggregates/test_count_star.test` ->
  `tests/slt/aggregate/aggregates/test_count_star.test`). Full file list in
  `tests/slt/README.md`.
- Selection: 49 files across 16 shards (aggregate, cast, create, cte, delete,
  filter, insert, join, limit, order, select, setops, subquery, types, update,
  window). Avoided extension-only `require`s, EXPLAIN plan-text assertions,
  TPC-H template includes, and multi-connection (`con1`/`con2`) files. The one
  `require no_alternative_verify` in the CTE files is a DuckDB verifier flag,
  treated as a no-op.

## Usage

```sh
# per-shard table + TOTAL row
python3 tests/sqllogictest.py

# machine-readable summary (shards, totals, error-class histogram)
python3 tests/sqllogictest.py --json

python3 tests/sqllogictest.py --list-shards        # shard name + file count
python3 tests/sqllogictest.py -k aggregate         # substring filter on shard/file path
python3 tests/sqllogictest.py --shard-dir tests/slt
BLOODDUCK_BIN=/path/to/bloodduck-bin python3 tests/sqllogictest.py
python3 tests/sqllogictest.py --self-test          # parser/comparator asserts
```

Exit codes: `0` ran (or listed), `2` missing/non-executable binary, missing
shard dir, or `-k` with no matches. `--json` prints only the JSON object.
Default per-statement timeout is 20 s; the default shard dir is `tests/slt`.

CI gate: `.github/workflows/build.yml` runs `python3 tests/sqllogictest.py --json`
and asserts `totals.pass >= 356` (the recorded baseline below), so a regression
fails the job while new passes are allowed. The harness needs only
`bloodduck-bin`; the DuckDB oracle is not used at runtime.

## Harness behavior

- **Execution:** each test statement runs via `bloodduck-bin --csv -c "<sql>"`,
  replayed with all previously successful statements of that file in the same
  `-c` invocation (fresh process, cumulative SQL) so DDL/DML state persists.
  Queries are wrapped as `SELECT _q.*, '<marker>' AS <marker_col> FROM (<sql>) _q`
  so the CSV block is delimited by a tagged column instead of blank lines
  (CSV cannot distinguish NULL from empty string, and multi-statement output is
  blank-line separated). `statement error` passes on non-zero exit plus
  expected-error match (`<REGEX>:` prefix or substring, plus inline regex).
- **Comparison:** supports `nosort` (default), `rowsort`, `valuesort`; expected
  blocks may be tab-per-row or one value per line (DuckDB accepts both).
  Numeric and boolean formatting differences are normalized to mirror DuckDB's
  sqllogictest runner where CSV lacks SQL column types (`48` vs `48.000000`,
  `true/false` vs `1/0`, `NULL`/`(empty)` vs empty CSV cell). Hash results:
  DuckDB's `<N> values hashing to <md5>` and standard sqllogictest
  `md5(value)[:3]` per value are implemented; the vendored subset uses neither.
- **Directives:** `skipif`/`onlyif`/`require` are parsed; unsupported `require`
  extensions and `include` skip the rest of the file with a reason;
  `foreach`/`loop` blocks and `mode`/`set`/`load`/unknown directive lines are
  recorded as skipped with reason. `mode skip` blocks (one in
  `update/test_update_from.test`) are not honored, so their statements still
  run; concurrency labels (`con1`/`con2`) are ignored (none vendored).
- **Buckets:** pass / fail / skip; failures carry one error class:
  `error:<Engine Error Class>` (Parser/Binder/Catalog/...), `result_mismatch`,
  `error_message_mismatch`, `unexpected_success`, `timeout`,
  `harness:no_result_block`, `crash`.

## Baseline (bloodduck-bin, 2026-12-24)

```
shard      files  pass  fail  skip  top error classes
aggregate  5      35    11    0     error:Parser Error=5, unexpected_success=2, error:Catalog Error=2
cast       2      15    3     0     error:Parser Error=3
create     3      29    21    0     error:Catalog Error=8, error:Parser Error=7, error_message_mismatch=4
cte        3      15    26    0     error:Parser Error=18, error:Catalog Error=3, unexpected_success=2
delete     1      9     5     0     error_message_mismatch=2, error:Parser Error=2, result_mismatch=1
filter     5      40    10    0     error:Parser Error=4, error:Catalog Error=4, timeout=1
insert     4      23    7     0     error_message_mismatch=5, error:Parser Error=1, result_mismatch=1
join       4      34    6     0     error:Parser Error=3, error:Catalog Error=3
limit      2      13    3     0     error:Parser Error=3
order      3      36    12    0     error:Binder Error=4, error_message_mismatch=3, unexpected_success=3
select     4      12    54    0     error:Parser Error=24, error:Catalog Error=20, error_message_mismatch=10
setops     4      40    3     0     result_mismatch=3
subquery   4      18    0     0
types      1      3     13    0     error:Catalog Error=5, result_mismatch=4, error:Parser Error=3
update     2      23    21    2     error:Parser Error=12, result_mismatch=9
window     2      11    20    0     error:Parser Error=9, error_message_mismatch=8, result_mismatch=2
TOTAL      49     356   215   2     error:Parser Error=96, error:Catalog Error=45, error_message_mismatch=35, result_mismatch=21, unexpected_success=8
```

`--json` totals (`python3 tests/sqllogictest.py --json`):

```json
{
  "tests": 573,
  "files": 49,
  "pass": 356,
  "fail": 215,
  "skip": 2,
  "error_classes": {
    "error:Parser Error": 96,
    "error:Catalog Error": 45,
    "error_message_mismatch": 35,
    "result_mismatch": 21,
    "unexpected_success": 8,
    "error:Binder Error": 8,
    "error:Not implemented Error": 1,
    "timeout": 1
  }
}
```

Pass rate: **356/573 = 62.1%**; fail 37.5%; skip 0.35% (two `mode` directive
lines in `update/test_update_from.test`). Wall time ~25 s.

Sanity check: pointing `BLOODDUCK_BIN` at a scratch DuckDB 2.0.1 wrapper (same
CLI shape, Python oracle) gave 561/573 pass (97.9%); the 10 misses were
wrapper formatting artifacts (8 array-value tuple strings, 1 error-text prefix,
1 UPDATE ordering), not harness parse/comparison failures.
