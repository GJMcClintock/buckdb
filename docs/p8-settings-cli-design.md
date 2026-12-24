# P8 design: settings / CLI / protocol / extensions / bux

Status: **design document only** — no engine code was read-modified or committed; this is
the only repo file written. Current-state facts are probed against the repo binary at
commit `e11da887fc3274c729508f864e2b850761df1dbc` (a P1b lane was editing `types/tzdata.blood`,
untracked; ignored). DuckDB 2.0.1 behavior probed with:

| Oracle | Artifact | Notes |
|---|---|---|
| Python | `~/.venvs/duckdb-2.0/bin/python`, `duckdb.__version__ = 2.0.1` | settings, secrets, logs, extensions, SET/RESET/error text |
| Native CLI | `/tmp/duckdb` — official `duckdb-cli-linux-amd64` release asset for v2.0.1 (`duckdb agent mode ...` banner suppressed with `-no-agent`) | `.help`, `.help --all`, `.mode` outputs, flags, `.show`, agent mode |

Probe scripts: `/tmp/p8_probe*.py`, settings dump `/tmp/p8_settings_201.txt` (all 167 rows:
name, value, input_type, scope, aliases, description).

> Note (post-snapshot): the P1b-temporal lane landed after this document's
> snapshot, changing the state of `types/tzdata.blood` and replacing the
> hard-coded TimeZone default with the P1b timezone/calendar wiring. Statements
> below about tzdata being untracked or TimeZone being unwired describe the
> pre-P1b snapshot only.

Plan references: `docs/duckdb-2.0-parity-plan.md` §3 P8, audit
`docs/audits/duckdb-2.0-missing-engine.md` §1.2 (statements), §6 (client/CLI), §6.3
(settings/secrets/logging), §7.2 (bux).

---

## 1. Current buckdb state (verified by probe / code read)

### 1.1 No settings subsystem

Every statement below fails at parse (`bloodduck-bin -c "<SQL>"`, exit 1, all tested):

```
SET threads = 4              -> Error: Parser Error: syntax error at byte 0 near 'set' (expected 'select')
SET VARIABLE v = 1           -> Error: Parser Error: syntax error at byte 0 near 'set' (expected 'select')
RESET threads                -> (same class)   SHOW threads / SHOW VARIABLES -> (same class)
CALL pragma_version()        -> near 'call'    EXPLAIN SELECT 1 -> near 'explain'
INSTALL httpfs / LOAD json   -> near 'install' / near 'load'
CREATE SECRET s (TYPE http)  -> syntax error at byte 7 near 'secret' (expected 'table')
```

Every settings-related catalog surface is missing (exact buckdb errors):

```
SELECT current_setting('threads')  -> Catalog Error: Scalar Function with name current_setting does not exist
SELECT getvariable('v')            -> Catalog Error: Scalar Function with name getvariable does not exist
SELECT * FROM duckdb_settings()    -> Catalog Error: Table Function with name duckdb_settings does not exist
   (same for duckdb_extensions(), duckdb_secrets(), duckdb_variables(), duckdb_logs())
SELECT * FROM duckdb_config()      -> Catalog Error: Table Function with name duckdb_config does not exist
```

(`duckdb_config()` also does not exist as a table function in DuckDB 2.0.1 itself — see §2.1.5.
buckdb's message accidentally matches the oracle's for that one name.)

Defaults are hard-coded: sort defaults NULLS LAST / ASC in the planner's ORDER BY binding
(`planner/bind.blood` order handling), no optimizer toggle, fixed in-memory execution, no
timezone (UTC-less micros; `types.blood` has `days_from_civil`/`civil_from_days` only).

Table functions registered by the planner binder (`planner/bind.blood:1495-1560`): only
`generate_series`, `range`, `read_csv`, `read_parquet`; anything else →
`Catalog Error: Table Function with name ${name} does not exist`.

### 1.2 CLI (`cli/`, 538 lines total)

- `cli/main.blood:46-75` — args: `--csv`, `-c/--command SQL`, `--help/-h`, `--version`; one
  positional SQL; anything else → `Error: unknown option '$a'` / `unexpected argument`.
  `-c` with a dot command → `Error: dot commands are only supported in the REPL`. No
  positional database/file argument, no script file, no read-only, no output-mode flags,
  no init file, no exit-code classes (0/1 only).
- `cli/repl.blood` — line-oriented stdin REPL, prompt `D `, accumulate until line ends with
  `;`, dot commands only between statements. Also bare `quit` line.
- `cli/dot.blood` — dot-command surface (7 commands): `.help`, `.tables`, `.schema [TABLE]`,
  `.mode box|csv|table`, `.read FILE`, `.timer` (toggle), `.quit`/`.exit`. Unknown dot →
  `Error: unknown dot command '.NAME'`. `.mode` invalid → `Error: invalid mode 'X';
  expected box, csv, or table`.
- `cli/format.blood` — `parse_args`, RFC4180 `format_csv` (NULL = empty field), `format_box`
  (Unicode box; numeric columns right-aligned; type subheader row absent). Output modes: 2
  real (`box`, `csv`) + `table` alias.
- `cli/cli_tests.blood` — 142 lines covering arg parsing, dot parsing, CSV/box rendering.

### 1.3 bux / bux_backend

- `bux_backend/backend.blood:250-284` `Session.open_path`: `.csv/.tsv/.txt` → `read_csv`
  (**`.tsv` uses the same comma-dialect CSV reader, so TSV parses as one column**),
  `.parquet` → `read_parquet`, `.duckdb/.db` → `open_duckdb_file` (loads every readable
  table into memory, silently skips unreadable ones), `.json/.ndjson/.jsonl` →
  "JSON files are not supported yet", else `"Unsupported file type: .${ext}"`.
- `Session` SQL path (audit §7.2, verified by code read): synchronous
  parse→plan→exec per statement against an in-memory `Catalog`; no settings, no attach, no
  transactions; `split_statements` duplicates the parser's splitter.
- `bux/main.blood` etc.: single-threaded UI event loop; backend work runs inside handlers
  (ARCHITECTURE.md:21-26). Ask read-only gate is first-keyword based.

### 1.4 What already helps

- `parser/ast.blood` `Stmt` enum carries a `FROZEN` note ("planner binds these types") —
  adding statements requires a coordinated P2 change (see §6).
- Table-function plumbing exists (bind at `bind.blood:1495`, exec at `exec.blood:3252`) so
  `duckdb_settings()`-style zero-arg table functions can reuse the `TableFunction` node.
- Blood has `Shared`/`Channel`/`Task`/`CancelToken` (blood-skill §), so background query
  execution in bux is feasible without new primitives.
- P1b lane is adding `types/tzdata.blood` (untracked at probe time) — the `TimeZone`/`Calendar`
  settings should bind to that, not introduce a second tz database.

---

## 2. DuckDB 2.0.1 verified behavior

### 2.1 Settings system

#### 2.1.1 Inventory

`SELECT * FROM duckdb_settings()` → **167 rows**, columns
`name, value, description, input_type, scope, aliases, typed_value`
(`typed_value` is the parsed value: `threads` → BIGINT `8`, `memory_limit` → VARCHAR `'15.1 GiB'`).
Rows sorted by name when no ORDER BY is given (observed on the probe; full dump in
`/tmp/p8_settings_201.txt`).

Scope split: **151 GLOBAL, 16 LOCAL**. LOCAL names (verified):
`active_grammar_extensions, current_dialect, enable_profiling, enable_progress_bar,
enable_progress_bar_print, max_streaming_buffer_size, operator_memory_limit, profile_output,
profiling_coverage, profiling_output, profiling_renderer_settings, progress_bar_time, schema,
search_path, streaming_buffer_size, tracked_metrics`.

Aliases (dual-named settings, `aliases` column): `max_memory`↔`memory_limit`,
`default_null_order`↔`null_order`, `threads`↔`worker_threads`, `wal_autocheckpoint`↔`checkpoint_threshold`,
`profiling_output`↔`profile_output`, `username`↔`user`, `max_streaming_buffer_size`↔`streaming_buffer_size`.
Note `worker_threads` is BOTH a listed setting AND an alias of `threads` (both rows exist,
same value).

Settings referenced by the parity plan but **hidden in 2.0.1** (SET accepts them, they are
absent from `duckdb_settings()`): `error_on_division_by_zero` (default true), plus a family
of internal ones not probed exhaustively.

#### 2.1.2 Contracts (exact probes)

| Statement | Result |
|---|---|
| `SET threads = 4` | OK; `current_setting('threads')` → `4` |
| `SET memory_limit = '1GB'` | OK; value displayed `1.8 GiB` style (binary units, rounded); bare `SET memory_limit=2GB` → `Parser Error: syntax error at or near "GB"` — the byte-size must be a quoted string |
| `SET threads = 'abc'` | `Invalid Input Error: Failed to cast value: Could not convert string 'abc' to INT64` |
| `SET enable_optimizer = 'yes'` | OK (BOOLEAN accepts `yes`/`1`/`true`) |
| `SET this_setting_does_not_exist = 1` | `Catalog Error: unrecognized configuration parameter "this_setting_does_not_exist"` + `\nDid you mean: "TimeZone"` (Levenshtein-style suggestion; `current_setting('nope')` suggests 4+ near names) |
| `RESET threads` / `RESET unknown` | OK / same "unrecognized configuration parameter" error as SET |
| `RESET ALL` | `Parser Error: syntax error at or near "ALL"` — not supported in 2.0.1 |
| `SET GLOBAL threads=4` / `RESET GLOBAL memory_limit` | OK |
| `SET LOCAL enable_progress_bar=true` | `Not implemented Error: SET LOCAL is not implemented.` (LOCAL scope exists as a column but the keyword is not supported) |
| `SET lock_configuration=true; SET threads=2` | `Invalid Input Error: Cannot change configuration option "threads" - the configuration has been locked` |
| `SHOW threads` | one row, one unnamed BIGINT column → `8` |
| `SHOW ALL` | columns `database, schema, name, column_names, column_types, temporary` (shows catalog objects, not settings) |
| `SHOW VARIABLES` / `SELECT * FROM duckdb_variables()` | columns `name, value, type`; empty until `SET VARIABLE` used |
| `SET VARIABLE foo = 42` | OK; `getvariable('foo')` → `42`; `duckdb_variables()` lists it |
| `SELECT current_setting('threads')` | works for any known (incl. hidden) setting; unknown → Catalog Error with suggestions |

Session scoping (verified): `SET memory_limit='2GB'` in connection A leaves connection B at
the default — settings are **per-connection (session)**, initialized from DB-level defaults.

#### 2.1.3 Value-parsing errors worth replicating exactly

- `SET memory_limit='wrong'` → `Parser Error: Memory must have a number (e.g. 1GB)`
- `SET default_null_order='bogus'` → `Parser Error: Unrecognized parameter for option NULL_ORDER "bogus", expected either NULLS FIRST, NULLS LAST, SQLite, MySQL or Postgres`
- `SET default_order='bogus'` → `Invalid Input Error: Unrecognized parameter for option DEFAULT_ORDER "bogus". Expected ASC or DESC.`
- `SET TimeZone='Bogus/Zone'` → `Not implemented Error: Unknown TimeZone 'Bogus/Zone'!` + candidate time zones
- `SET Calendar='bogus'` → `Not implemented Error: Unknown Calendar 'bogus'!` + candidate calendars (`"buddhist", "roc"` probed)
- `SET default_collation='nocase'` then `'A'='a' COLLATE NOCASE` → true

#### 2.1.4 Honored vs accepted tiering (proposed)

| Tier | Settings | Behavior in buckdb |
|---|---|---|
| **T1 honored (semantics change)** | `default_null_order`/`null_order`, `default_order`, `enable_optimizer`, `preserve_insertion_order`, `threads`/`worker_threads` (P3 parallel lane), `memory_limit`/`max_memory` (P3 memory manager), `max_execution_time` (query watchdog), `TimeZone` (P1b tzdata), `Calendar`, `default_collation` (P1/W9c), `integer_division`, `error_on_division_by_zero` (hidden), `schema`, `search_path`, `default_block_size`/`storage_compatibility_version` (P5 writer), `checkpoint_threshold`/`wal_autocheckpoint` (P5 WAL), `temp_directory`/`max_temp_directory_size` (P3 spill) | read at the point where the hard-coded default lives today; planner/exec/CLI read through the settings store |
| **T2 accepted, affects surfaces only** | `enable_progress_bar`, `progress_bar_time`, `enable_profiling`, `profile_output`/`profiling_output`, `log_query_path`, `access_mode` (rejected if READ_ONLY and a write is attempted), `binary_as_string`, `preserve_identifier_case` (identifier folding in binder), `explain_output` (P7 EXPLAIN), `lock_configuration`, `allow_*`/`autoinstall_*`/`autoload_known_extensions` (extension registry gating), `secret_directory`, `enable_logging`+`logging_level`/`logging_mode`/`logging_sink`/`enabled_log_types`/`disabled_log_types` | stored, validated, consumed by the matching slice or recorded in `duckdb_settings()` output |
| **T3 accepted-and-ignored** | everything else (167 minus T1/T2): arrow_*, http_* proxy/retry, parquet_* tuning, allocator_*, join thresholds, pivot_*, `user`/`username`/`password`, debug_*, etc. | stored + validated (type-cast check) + visible in `duckdb_settings()`; no engine effect. Documented as deliberate; one-line comment per group. |

Unknown names → the exact 2.0.1 error string with a best-suggestion suffix. Validation
envelope: cast-check every T3 value so garbage still errors like the oracle.

#### 2.1.5 `duckdb_config()`

Not a SQL table function in 2.0.1 (verified on the Python oracle:
`Catalog Error: Table Function with name duckdb_config does not exist!`). It exists only as
a C-API/`duckdb_config` startup option name. buckdb should therefore **not** implement
`duckdb_config()`; do `duckdb_settings()` + `duckdb_variables()` and leave the buckdb error
message (already identical) in place.

### 2.2 CLI surface

#### 2.2.1 Dot commands (`.help` on the official v2.0.1 CLI — 55 commands)

`.about .auto_format .bail .binary .cd .changes .columns .connect_command .decimal_sep
.databases .dump .display_colors .echo .edit .excel .exit .headers .help .highlight*
(6) .history .import .indexes .last .large_number_rendering .log .manual .maxbytes
.maxcellwidth .maxrows .maxwidth .mode .multiline .nullvalue .open .once .output .pager
.print .progress_bar .prompt .quit .read .read_line_version .render_completion
.render_errors .rows .safe_mode .separator .serve_command .schema .shell .show .singleline
.startup_text .system .tables .thousand_sep .timer .ui_command .version .web .width`

(Counting `.highlight{,_colors,_errors,_mode,_results}` as 5 gives ~60 entries; `.help --all`
adds sub-options for `.dump .import .edit .excel .help .history .indexes .open .once
.output .pager .progress_bar .schema .timer`.)

Current buckdb has 7 of them (`.help .tables .schema .mode .read .timer .quit/.exit`).
Proposed priority:

- **P-a (core matrix)**: `.mode` (all 17 modes below), `.headers`, `.separator`, `.nullvalue`,
  `.output`, `.once`, `.show`, `.databases`, `.indexes`, `.open`, `.bail`, `.echo`, `.changes`,
  `.columns/.rows`, `.width`, `.print`, `.cd`, `.shell/.system` (guarded by `enable_external_access`),
  `.log`, `.version`, `.about`, `.exit [CODE]`, `.maxrows`, `.timer on|off [DIGITS]`.
- **P-b (2.0 additions, cheap)**: `.history ?N?` (needs in-proc history buffer; pairs with
  `shell_history()`), `.manual FUNCTION` (needs function metadata from W7), `.last`,
  `.binary`, `.list`-adjacent modes, `.singleline/.multiline` (accept + no-op in non-TTY),
  `.startup_text`, `.safe_mode`, `.prompt`.
- **P-c (accept + deliberate no-op / error)**: `.excel`, `.edit`, `.web`, `.pager`,
  `.highlight*`, `.display_colors`, `.decimal_sep`, `.thousand_sep`, `.large_number_rendering`,
  `.progress_bar`, `.read_line_version`, `.render_*`, `.auto_format`, `.connect_command`,
  `.serve_command`, `.ui_command` (error string until Quack/UI slices land).
- `.unknown` → `Unknown Command Error: Unrecognized command 'X'\n\nDid you mean: ".once"\nRun '.help' for more information.` (exact oracle text incl. suggestion).

`.show` oracle output (replicate field-for-field):

```
echo: off
     headers: on
        mode: duckbox
   nullvalue: "NULL"
      output: stdout
colseparator: "|"
rowseparator: "\n"
       width:
    filename: :memory:
       agent: off
```

`.mode` with no arg prints `current output mode: duckbox`; bad mode →
`Error: mode should be one of: ascii box column csv duckbox html insert json jsonlines latex line list markdown quote table tabs tcl trash `.

#### 2.2.2 Output modes (17; oracle outputs on `SELECT 1 AS a, 'x' AS b, NULL AS c`)

| Mode | Shape (probe) |
|---|---|
| `duckbox` (default) | Unicode box + type subheader row (`int32`/`varchar`/`"null"`) — buckdb `format_box` is close but lacks the type row |
| `box` | Unicode box, no type row |
| `csv` | header + rows; NULL → `NULL` (not empty!) — **buckdb currently emits empty field; fix to match** |
| `json` | `[{"a":1,"b":"x","c":null}]` |
| `jsonlines` | one NDJSON object per row |
| `markdown` | `| a | b |  c   |` with `|--:` right-align for numeric |
| `insert` | `INSERT INTO "table"(a,b,c) VALUES(1,'x',NULL);` (table name from `.mode insert T`) |
| `line` | `    a = 1` one block per row |
| `list` | pipe-separated, `|` |
| `tabs` | tab-separated |
| `ascii` | 0x1F/0x1E delimited |
| `column` | padded columns with `---` underline row (see `.width`) |
| `table` | ASCII `+---+` grid |
| `quote` | `'a','b','c'` / SQL-quoted rows |
| `latex` | `\begin{tabular}{|rll|}` block |
| `html` | `<tr><th>a</th>...` (no `<table>` wrapper) |
| `tcl` | `"a" "b" "c"` |
| `trash` | no output |

CSV NULL detail (verified): CLI `-csv` renders NULL as the literal `NULL` string; the Python
client renders it as empty. buckdb `format_csv` emits empty — for CLI parity emit `NULL`
once modes are centralized.

#### 2.2.3 Flags (`--help` of the v2.0.1 CLI; 40 options)

Full list probed: `-agent -ascii -bail -batch -box -column -cmd -connect -csv -c -dark-mode
-echo -f FILENAME -format -format-file -header -h -help -html -interactive -json -jsonlines
-light-mode -line -list -manual -markdown -newline -no-agent -no-init -no-stdin -noheader
-nullvalue -quote -readonly -s -safe -separator -serve -storage-version -table -ui
-unredacted -unsigned -version` plus positional `FILENAME [SQL]`.

Priority: positional FILENAME (P5 `.duckdb` attach / read-only CSV open), `-c` (have),
`-csv/-json/-markdown/-line/-list/-quote/-table/-box/-column/-ascii/-jsonlines/-html`
(mode selects), `-header/-noheader`, `-separator/-newline/-nullvalue`, `-bail`,
`-echo`, `-cmd`, `-init`/`-no-init` (`~/.duckdbrc` default), `-f FILENAME`, `-batch`,
`-readonly`, `-safe`, `-version/-help` (have), `-agent/-no-agent`, `-unsigned/-unredacted`,
`-storage-version`, `-serve/-connect`, `-ui`, `-manual`. Unknown flag → error listing.

Agent mode (probed with the CLI's own `.help agent` text): on when an agent env var is set
and stdout is not a TTY; markdown tables with a **1000-row / 10000-byte** render cap (larger →
first+last rows + count), 500-char cell cap, footer with row count + order-independent hash,
JSON errors on stderr (`{"exception_type","exception_message","error_subtype","position",...}`),
progress/estimate lines on stderr for >1,000,000-row reads. Forced by `DUCKDB_AGENT_MODE=1/0`;
any output-mode flag turns it off. Banner on startup unless `.startup_text none` or `-no-agent`.

Init/history: `~/.duckdbrc` read at interactive startup unless `-init FILE`/`-no-init`;
history via linenoise, queryable with `shell_history()`.

### 2.3 Secrets

- `duckdb_secrets()` columns: `name, type, provider, persistent, storage, scope, secret_string`
  (`secret_string` is a redacted `key=value;` dump; SECRET values show as `redacted`).
- `duckdb_secret_types()` columns: `type, default_provider, extension`; with only base
  extensions loaded the probe shows exactly one row: `('http', 'config', '')`. More types
  (s3/gcs/azure/...) appear when httpfs/aws/azure load.
- Statements: `CREATE SECRET [OR REPLACE] name (TYPE t, provider params...)` → returns one
  boolean row `(True,)`; unknown type →
  `Invalid Input Error: Secret type "nosuchtype" not found`; unknown param →
  `Binder Error: Unknown parameter "extra" for secret type "http" with default provider "config"`;
  `DROP SECRET name`; persistent secrets land in `secret_directory`
  (`/home/garrett/.duckdb/stored_secrets` by default; setting `default_secret_storage`).
- 1P integration boundary: bux's Ask HTTP calls read credentials from **bux settings**
  (`~/.config/bux/settings.txt`), not the secret manager. Keep it that way: P8 secrets are an
  engine-side registry used by (future) httpfs/S3 reads; bux Ask keeps its own config. The
  only shared surface is `duckdb_secrets()` visibility if bux later renders it.

### 2.4 Logging

- `duckdb_logs()` columns: `context_id, timestamp, type, log_level, message`; empty until
  `SET enable_logging=true` (then emits at least one row). `logging_sink` default `memory`;
  `logging_mode` default `LEVEL_ONLY`; `logging_level` default `INFO`.
- `write_log(...)` is **not** reachable as a table function in 2.0.1 python
  (`Catalog Error: Table Function with name write_log does not exist`) — the audit's §6.3
  `write_log` reference is unverified for 2.0.1; treat log emission as internal-only for the
  parity slice. `duckdb_logs_parsed(log_type)` is a macro requiring an argument.
- Settings to accept: `enable_logging`, `logging_level`, `logging_mode`, `logging_sink`,
  `enabled_log_types`, `disabled_log_types`, `log_query_path`, `redact_http_logs`.

### 2.5 Static extension registry

`duckdb_extensions()` columns: `extension_name, loaded, installed, install_path, description,
aliases, extension_version, install_mode, installed_from, signature_key_fingerprint`.
**32 rows** (alphabetical): autocomplete, avro, aws, azure, core_functions, delta, ducklake,
encodings, excel, fts, glue, httpfs, iceberg, icu, inet, json, lance, legacy_parser,
motherduck, mysql_scanner, odbc_scanner, parquet, postgres_scanner, quack, spatial,
sqlite_scanner, tpcds, tpch, ui, unity_catalog, vortex, vss.

Fresh-database baseline (probe): exactly 4 loaded+installed,
`core_functions, icu, json, parquet`, all `install_mode=STATICALLY_LINKED`,
`extension_version=v2.0.1`, `install_path=(BUILT-IN)`; the other 28
`loaded=False installed=False install_mode=NOT_INSTALLED` empty path/version/from.
(`httpfs` and `quack` appeared as installed/REPOSITORY in the probe session only because
INSTALL was run; the fresh-connection baseline is the 4 static ones.)

Statements and errors (exact):

| Statement | Result |
|---|---|
| `LOAD json` / `LOAD parquet` | OK (already static) |
| `LOAD nosuchext` | `IO Error: Extension ".../nosuchext.duckdb_extension" not found.\n\nCandidate extensions: "lance", "vortex", "autocomplete", "parquet", "json"` |
| `INSTALL httpfs` | OK (downloads to `~/.duckdb/extensions/v2.0.1/linux_amd64/`) |
| `INSTALL nosuchext` | `HTTP Error: Failed to download extension "nosuchext" at URL "https://extensions.duckdb.org/v2.0.1/linux_amd64/nosuchext.duckdb_extension.gz" (HTTP 404)` + candidates |

buckdb model (per plan non-goal: no dynamic loading): a static registry table
`{name, loaded, installed, description, aliases, version}` with all 32 names; the 4 static
ones report loaded=true; `INSTALL` marks installed (in-memory, optionally a marker file under
`extension_directory` default `~/.duckdb/extensions/v2.0.1/`), `LOAD` on a registered name is
a no-op that flips loaded=true for names buckdb actually implements (parquet, json, icu,
core_functions + anything the W-lanes add), and errors with the oracle text for unknown
names. `install_mode` = `STATICALLY_LINKED` for implemented, `NOT_INSTALLED` otherwise.
Gating settings T2 (`allow_unsigned_extensions`, `allow_community_extensions`,
`autoinstall_known_extensions`, `autoload_known_extensions`, `custom_extension_repository`).

### 2.6 Quack wire server/client (optional)

`CALL quack_serve()` on the python oracle returns a server descriptor row
`('quack:localhost', 'http://localhost:9494', 'EC928C82FF62D331DBC49D58871823EA')`; CLI flags
`-serve [quack[:SECRET]]` / `-connect [TYPE[:SECRET]]`, dot commands `.serve_command` /
`.connect_command` (with `{parameter|default}` placeholder templates), plus `CONNECT` /
`DISCONNECT` statements (audit §1.2). This is a new networked subsystem (Blood has
`std.sys.Net`, `pkg/http`, `pkg/jsonrpc`); plan marks it optional — keep the *surface*
(dot commands + flags parse and error deliberately) and defer the wire implementation.

### 2.7 bux target behavior

- Open JSON/NDJSON/JSONL via a `read_json`-equivalent once the W5 JSON lane lands (blocked);
  until then keep the explicit "JSON files are not supported yet" message.
- TSV open must use a tab delimiter (today `read_csv` comma dialect — real bug).
- More file types to accept: `.json`, `.ndjson`, `.jsonl`, `.arrow` (P6 Arrow), `.gz/.zst`
  compressed CSV/Parquet (P6), plus DuckDB-style auto-detect by content not extension.
- Async query execution: run `parse→plan→exec` on a Blood `Task`/worker with a `CancelToken`,
  UI stays responsive; expose cancel + `duckdb_live_query_metrics`-ish progress later (P3).
- Background threads: a small worker pool (`Tasks`/`PoolTasks`) for open + query, results
  marshalled to the UI thread; no shared mutable catalog — owned messages over `Channel`.

### 2.8 Interactions with the P2 parser lane

P8 needs these statement forms added to `parser/parse.blood` + `ast.blood` (currently none
exist; `Stmt` enum marked FROZEN — the freeze note must be lifted in the same change):

| Statement | AST node | Notes |
|---|---|---|
| `SET [SESSION|GLOBAL] name = value` / `SET name TO value` | `Stmt.Set { global: bool, name, value: Expr }` | value is a literal or bare keyword (`SET schema=main`, `SET TimeZone=UTC` both seen) |
| `RESET [SESSION|GLOBAL] name` | `Stmt.Reset { global: bool, name }` | no `RESET ALL` (oracle doesn't have it) |
| `SET VARIABLE name = expr` | `Stmt.SetVariable { name, value }` | or fold into `Stmt.Set` with a `variable: bool` flag |
| `SHOW [VARIABLES|TABLES|ALL|setting]` | `Stmt.Show { what }` | audit already lists SHOW as missing (S/M) |
| `CALL tf(args)` | `Stmt.Call { name, args }` | needed for `pragma_version()` and `quack_serve()`; audit marks CALL missing |
| `INSTALL [FORCE] name` / `LOAD name` | `Stmt.Install { force: bool, name }` / `Stmt.Load { name }` | |
| `CREATE SECRET ...` / `DROP SECRET` | `Stmt.CreateSecret` / `Stmt.DropSecret` | shares CREATE/DROP dispatch |
| `EXPLAIN [ANALYZE] [(opts)] stmt` | `Stmt.Explain { analyze, opts, stmt: Box<Stmt> }` | audit §1.2; P7/P8 boundary — P8 needs at least the parse + pass-through |

Coordination rule: P8 owns the *semantics* (settings store, registry, secret manager) and the
`duckdb_*` table functions; the P2 lane owns grammar/AST/plumbing. Slice S0 must land as a
joint change or immediately after the P2 statement wave — do not re-parse SET by hand in the
CLI (DuckDB runs SET as a real statement; the CLI just executes SQL).

---

## 3. Design

### 3.1 Settings store (`types/settings.blood`, new, ~350–450 lines)

```
pub struct Settings {
    // T1 honored fields (typed, default = oracle default)
    threads: i64, memory_limit_bytes: u64, max_execution_time_ms: i64,
    null_order: NullOrder, default_order: SortOrder, enable_optimizer: bool,
    preserve_insertion_order: bool, timezone: str, calendar: str,
    default_collation: str, integer_division: bool, error_on_division_by_zero: bool,
    schema: str, search_path: str, ... (one field per T1/T2 name)
    // T3 catch-all
    extra: Map<str, str>
    variables: Map<str, Value>        // SET VARIABLE
    locked: bool
}
pub fn settings_schema() -> Vec<SettingDef>   // name, default, description, input_type, scope, aliases — the 167-row table, generated once
pub fn set(mut s, name, value, global) fails { DbError }   // alias resolution, cast, suggestions
pub fn reset(mut s, name, global)
pub fn current(s, name) -> str fails { DbError }           // suggestion text on unknown
```

Ownership: one `Settings` per session. The CLI (`exec_sql`) and `bux_backend.Session` already
own a `Catalog` through the whole pipeline — extend the same threading with a settings
parameter (`plan_stmt(..., settings)`, `execute(..., settings)`) rather than a global.
Planner reads `settings.default_null_order` where NULLS LAST/ASC is hard-coded today;
execution reads `max_execution_time` at the query loop tick (P3), `enable_optimizer` at the
plan-rewrite gate (P3). `duckdb_settings()` is a zero-arg table function returning the
167-row schema built from `settings_schema()` + current values.

Error messages live in one helper (`setting_error(name, suggestions)`) so SET / RESET /
`current_setting()` produce byte-identical oracle text.

Estimated: types/settings.blood ~400 lines + ~120 test lines. Risk: LOW-MED (touch points in
planner/exec signatures are mechanical; conflicts with the P1b/P3 lanes touching the same
files — land after their next sync point).

### 3.2 Parser statements (P2 interplay, ~120 lines parser + planner pass-through)

`Set / Reset / SetVariable / Show / Call / Install / Load / CreateSecret / DropSecret /
Explain` nodes; bind: Set→validate via settings store; Call→table-function dispatch
(`pragma_version()`, `quack_serve()`); Explain→plan child and render (P7 owns ANALYZE).
`SHOW` maps to the same result shapes as §2.1.2.

### 3.3 CLI (`cli/`, ~450–600 new/changed lines)

- `format.blood`: replace the `csv: bool` flag with `OutputMode` enum (17 modes); each mode
  a pure `fn render(schema, batch, opts) -> str`; `.maxrows`/`.nullvalue`/separators live in
  a `RenderOpts` struct. Fix CSV NULL → `NULL`, add `duckbox` type-subheader row.
- `dot.blood`: dispatch table (name → handler) instead of the if-chain in `repl.blood`;
  handlers take a `CliState { mode, headers, nullvalue, seps, bail, echo, output_file,
  timer, history }`. Suggestion-based unknown-command error.
- `main.blood`: full flag parser (positional FILENAME, mode flags, `-init`/`-cmd`/`-f`,
  `-bail`, `-echo`, `-header/-noheader`, `-separator/-nullvalue/-newline`, `-readonly`,
  `-agent/-no-agent`), `~/.duckdbrc` init run, agent-mode renderer (markdown caps + JSON
  errors + result hash), exit codes.
- Est. ~600 lines + ~200 test lines. Risk: MED (format_matrix golden tests vs the CLI oracle
  outputs captured in §2.2.2).

### 3.4 Secrets (`exec/secrets.blood`, ~150–200 lines)

Secret manager: `Vec<Secret>` on the session; types table starting with exactly
`http (config)` matching §2.3 (s3/gcs/azure rows only when their lanes land); `CREATE/DROP
SECRET` execution; `duckdb_secrets()` + `duckdb_secret_types()` table functions; redaction in
`secret_string`. Persistent secrets deferred (T2 note) — oracle round-trip unverified.

### 3.5 Logging (`exec/logging.blood`, ~120–150 lines)

In-memory ring buffer (default sink `memory`); `enable_logging` gate; `duckdb_logs()` table
function with the 5 oracle columns; `log_query_path` appends query text. Level filtering per
`logging_level`/`logging_mode`/`enabled_log_types`.

### 3.6 Extension registry (`exec/extensions.blood`, ~150–200 lines)

Static 32-row table (§2.5); `INSTALL/LOAD` execution; `duckdb_extensions()` table function;
gating settings consulted; oracle error strings incl. candidate lists. Optional marker-file
persistence under `extension_directory`.

### 3.7 bux (`bux_backend`, ~250–350 lines)

TSV delimiter fix (S, do with anything else); JSON/Arrow open paths behind P6 readers
(hand-off noted); async query: move `Session.run_sql` onto a worker task with CancelToken +
Channel back to the UI loop (needs `bux/main.blood` event-loop changes); no settings system
duplicated — Session gets the same `Settings` struct.

### 3.8 Quack (optional, defer)

Parse + deliberate `Not implemented` errors for `-serve/-connect/.serve_command/.connect_command/
CONNECT/DISCONNECT` now (M); wire protocol later (XL) only if client-completeness is scoped in.

---

## 4. Gap ledger (current → 2.0.1)

| # | Area | Gap | Size | Slice |
|---|---|---|---|---|
| G1 | settings | no store, no SET/RESET/SET VARIABLE, no current_setting/getvariable/duckdb_settings, defaults hard-coded | M | S0 |
| G2 | parser | Set/Reset/SetVariable/Show/Call/Install/Load/CreateSecret/DropSecret/Explain unparseable | S/M | S0 (with P2) |
| G3 | CLI dot | 7 of ~55 commands; no .output/.headers/.separator/.nullvalue/.show/.open/.databases | M | S2 |
| G4 | CLI modes | 2 modes (+1 alias) of 17; box lacks type row; CSV NULL mismatch | M | S2 |
| G5 | CLI flags | 4 flags of ~40; no positional FILENAME, -init, -bail, -readonly, mode flags | M | S2 |
| G6 | CLI agent | no agent mode / JSON errors / caps / hash | M | S2 |
| G7 | extensions | no registry, no INSTALL/LOAD, no duckdb_extensions | S/M | S3 |
| G8 | secrets | none | S/M | S3 |
| G9 | logging | none | S | S3 |
| G10 | settings→engine | honored T1 semantics (null order, optimizer gate, timezone via P1b tzdata, collation, execution limits via P3) not wired | M/L | S1 (staged on P1b/P3) |
| G11 | bux | TSV delimiter bug; JSON/NDJSON/Arrow unsupported; synchronous only; no cancel | S/M | S4 |
| G12 | quack | no surface at all | S (errors) / XL (wire) | S5 optional |

## 5. Sequencing

| Slice | Contents | Gate | Depends |
|---|---|---|---|
| **S0 settings core** | `types/settings.blood` store + 167-row schema table; P2 statements SET/RESET/SET VARIABLE/SHOW; `duckdb_settings()`, `duckdb_variables()`, `current_setting()`, `getvariable()`; exact oracle error strings; `duckdb_config()` deliberately absent | parity test: `SET threads=4; SELECT current_setting('threads')` → 4; unknown-setting error byte-equal to oracle; all T3 settings accepted+validated; `SHOW VARIABLES`/`duckdb_variables()` round-trip | P2 statement plumbing |
| **S1 honored semantics** | wire T1 defaults into planner/exec (null order/order, `integer_division`, `error_on_division_by_zero`, `preserve_insertion_order`, `schema`/`search_path`); TimeZone/Calendar on P1b tzdata; memory_limit/max_execution_time on P3; enable_optimizer gate | settings honored test set: `SET default_null_order='nulls_first'` changes ORDER BY output; TimeZone changes timestamptz display once P1b lands | S0 + P1b/P3 landing points |
| **S2 CLI surface** | 17 output modes + RenderOpts; dot dispatch table + P-a commands; full flag parser; `.duckdbrc` init; agent mode | CLI dot-command matrix (P-a list) + per-mode golden files diffed against §2.2.2 probes; `.show` byte-equal; unknown dot/mode errors byte-equal | S0 (settings for `.show`) |
| **S3 registry+secrets+logging** | static extension registry + INSTALL/LOAD + `duckdb_extensions()`; secret manager + `duckdb_secrets()`/`duckdb_secret_types()`; logging ring + `duckdb_logs()` | `duckdb_extensions()` fresh DB = 4 STATICALLY_LINKED rows + 28 NOT_INSTALLED, byte-comparable columns/values; CREATE SECRET type/param errors byte-equal; enable_logging produces a `duckdb_logs()` row | S0 |
| **S4 bux** | TSV fix; async query on worker task + cancel; Session adopts Settings | bux opens .csv/.tsv/.parquet/.duckdb/.json (post-P6) matrix; UI stays responsive during a long query (manual + timeout test) | S0, P6 for JSON/Arrow |
| **S5 quack surface (optional)** | `-serve/-connect` + dot commands parse and error deliberately; `quack_serve()` stub | flags/dot documented in help matrix; no crash | S2 |

S0 and S1 are the dependency spine; S2–S5 can parallelize once S0 lands.

## 6. Unverified / open

- `write_log` mechanism: not reachable as a table function on the 2.0.1 python oracle; audit
  cites it — mechanism in the native CLI not probed.
- Persistent-secret round-trip (`local_file` storage) and `default_secret_storage` switching
  — not exercised.
- `duckdb_settings()` default row ORDER (probe sorted explicitly); row-order parity unverified.
- Agent-mode caps (1000 rows / 10000 bytes / 500 chars) taken from `.help agent` text; not
  exercised with oversized results; hash algorithm unknown.
- Interactive-only behaviors: linenoise history persistence, pager, highlighting,
  `.excel`/`.edit`/`.web`, `.import` reader-parameter plumbing, `.dump` output details.
- `SET LOCAL` reported "not implemented" by 2.0.1 python; native CLI not probed for it.
- Fresh-CLI extension baseline: probe ran on the python client; native CLI `-unsigned` paths
  and `signature_key_fingerprint` values unverified.
- `shell_history()`, `duckdb_logs_parsed(log_type)` output shapes — macros listed but not
  rendered.
- `~/.duckdbrc` startup semantics probed only via `.help --all` text (`-init`/`-no-init`
  behavior not exercised).
- Buckdb-side estimates (line counts) are planning numbers, not measurements.
