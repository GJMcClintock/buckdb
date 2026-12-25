# W7 file/IO scope notes (fix lane)

Oracle-probed DuckDB 2.0.1 contracts implemented in `functions/w7_files.blood` and
the W7-files option handling in `planner/bind.blood`:

- `read_text` validates UTF-8 and fails with
  `read_text: could not read content of file '<path>' as valid UTF-8 encoded text. You may want to use read_blob instead.`
- Empty CSV (`0` bytes): `sniff_csv` returns `HasHeader=false`,
  `Columns=[{'name':'column0','type':'VARCHAR'}]` and prompt
  `header=false, columns={'column0': 'VARCHAR'}`; `read_csv_auto` returns 0 rows
  with schema `column0 VARCHAR`.
- `sniff_csv` / `read_csv_auto` option semantics: `sample_size=0` (and any other
  value `< 1` except `-1`) is a Binder error
  `Unsupported parameter for SAMPLE_SIZE: cannot be smaller than 1`; `sample_size=-1`
  is accepted and preserved in `sniff_csv` `UserArguments`; `delim`/`delimiter`/`sep`
  are aliases (supplying two is
  `CSV Reader function option delim and sep are aliases, only one can be supplied`);
  multi-byte/empty `delim` is preserved in `sniff_csv` output and treated as a
  non-splitting delimiter (single column) by this lane's parser.
  `shortcut: multi-byte delimiters are preserved as text but not used to split
  records; upgrade to full multi-byte delimiter parsing when a fixture needs it.`
- `filename=<string>` on `read_csv_auto`, `read_parquet`, `parquet_scan` and
  `read_duckdb` places the path under that column name; boolean/0/1 still control
  the default `filename` column.
- `read_duckdb` without `table_name` defaults only when the DB has exactly one base
  table; more than one gives
  `Binder Error: Database "<path>" has multiple tables`.
- `read_parquet(..., union_by_name=true)` merges differing file schemas by column
  name (missing columns become NULL); `query_table(['t1','t2'])` resolves every
  listed catalog table and unions them (DuckDB 2.0.1 unions all listed tables;
  an empty list is `Input list is empty`).
- New fixtures: `tests/fixtures/v20/w7_empty.csv`, `w7_invalid_utf8.dat`,
  `w7_kv.parquet` (non-empty KV metadata), `w7_multirg.parquet` (3 row groups).
