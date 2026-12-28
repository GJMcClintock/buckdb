# CLI dot commands and output modes (DuckDB 2.0 shell surface)

Implemented in `cli/` against the DuckDB **2.0.1** native CLI (`duckdb -no-agent` probes).

## Commands

| Command | Behavior |
|---|---|
| `.mode ?MODE? ?TABLE?` | No arg prints `current output mode: MODE`. Supported modes: `ascii box column csv duckbox html insert json jsonlines latex line list markdown quote table tabs tcl trash` (`.mode tabs` is the TSV mode; mode names follow the 2.0.1 shell list and are case-sensitive: `CSV`/`DuckBox`/`INSERT` are rejected). A second argument is only accepted for `insert`; otherwise stderr is the exact `TABLE argument can only be used with .mode insert` bytes with no trailing newline (status 1). `.mode insert [TABLE]` sets/keeps the target table (default `"table"`). Invalid mode prints the oracle error list and returns status 1. |
| `.headers on\|off` | Exactly one boolean argument. Toggles headers for `csv`, `tabs`/`list`, `ascii`, `insert` (column list), `column`, `quote`, `tcl`, `html`. Accepted values are `on`/`off`/`yes`/`no` (case-insensitive) and `1`/`0`; literal `true`/`false` are rejected like any other bad value: stderr prints `ERROR: Not a boolean value: "...". Assuming "no".` and headers turn off. `.mode column` resets headers on, matching the oracle. Missing/extra args print the usage error (status 1). |
| `.separator COL ?ROW?` | One or two args. Sets column/row separators (backslash escapes `\t`, `\n`, `\r`, `\\` decoded; UTF-8 preserved). `.mode csv` sets `,` and `\r\n`; `.mode list` sets `\|` and `\n`; `.mode tabs` sets `\t`; `.mode ascii` sets `0x1F`/`0x1E` for `.show`. |
| `.nullvalue STRING` | Exactly one argument. NULL display string (default `NULL`; applies to table-ish modes, not JSON/insert where NULL stays `null`/`NULL`). |
| `.maxrows COUNT` | Duckbox row cap stored as `u64` (default 40). `COUNT` uses oracle prefix parsing: optional sign, decimal or `0x` hex, stops at the first non-digit (`1.5`→1, `4x`→4, `0x10`→16), wraps at 64 bits (`-1`→`18446744073709551615`). Truncation happens when `rows > COUNT + 3`; `COUNT 0` shows no rows once truncated, small result sets (≤3 rows) still show all rows. Truncated output shows first/last rows with three `·` rows and the `N rows` / `(M shown)` footer when `N >= 10`. No arg prints `current max rows: N` (`u64`). |
| `.maxwidth COUNT` | Stored setting; no arg prints `current max rows: N` (the oracle 2.0.1 label quirk). Extra args print the `.maxwidth COUNT` usage error. |
| `.width NUM1 ...` | Minimum column widths for `column`/`box`/`table` (ignored by `duckbox`, matching the oracle). Values use the same prefix parser truncated to signed 32-bit like the oracle (`2147483648`→`-2147483648`, `5x`→5); rendering caps hostile magnitudes at 4096 columns so huge values return immediately. A negative width right-aligns that column's data in `column`, `box` and `table` (headers stay centered in box/table). No args clears widths. |
| `.tables ?PATTERN?` | Table (and view) names sorted, filtered case-insensitively with the pattern wrapped as `%PATTERN%` (SQL LIKE substring, `_`/`%` wildcards), rendered in the current mode; empty result prints nothing. Extra args print `.tables ?TABLE?` usage. |
| `.schema ?--indent\|--no-indent? ?PATTERN?` | Lists tables and views sorted by name. Default `--indent`: single-column tables inline, multi-column tables DuckDB-style multi-line with `DECIMAL(10, 2)`; `--no-indent` prints one inline line with `DECIMAL(10,2)`. Views print `CREATE VIEW name AS` + stored query. Identifiers are quoted only when needed (`"..."` with doubled quotes), UTF-8 safe. PATTERN is a case-sensitive SQL LIKE applied to the ASCII-lowercased object name (oracle quirk: `.schema foo` matches `Foo`, `.schema Foo` does not); patterns are not auto-wrapped. Multiple patterns or unknown `--option` print the oracle usage/error (status 1). |
| `.databases` | Colored DuckDB 2.0.1-style box listing `memory (memory)` for memory databases, or the opened file's basename without extension plus full path after a successful `.open FILE`. A failed `.open` still leaves `.databases` showing `memory (memory)` (the opened-success database field, separate from `.show`'s attempted filename). Any extra argument prints `Invalid Command Error: Invalid usage of command '.databases'` + `Usage: '.databases '` and returns status 1. |
| `.show` | Exact oracle field block: echo, headers, mode, nullvalue, output, colseparator, rowseparator, width, filename, agent. `filename` records the attempted path even when `.open` fails. Any extra argument prints `Invalid Command Error: Invalid usage of command '.show'` + `Usage: '.show '` and returns status 1. |
| `.print STRING...` | Shell-quoted argument tokenization (quotes stripped, adjacent quoted tokens split like the oracle), joined by spaces, one newline. Unquoted and double-quoted tokens decode escapes (`\t`, `\n`, `\r`, `\\`, `\0`, `\a`, `\b`, `\f`, `\v`); single-quoted tokens keep escapes literal. |
| `.open ?FILE?` | Closes the catalog and reopens FILE. No arg or empty arg resets to memory with filename empty; `:memory:` resets to memory with filename `:memory:` and creates no file. Missing FILE creates an empty file; existing `.duckdb` files load their readable tables (v1/v2 reader); directory/non-database files print the oracle `IO Error` text, reset the catalog to memory, record the attempted filename in `.show`, and keep `.databases` showing `memory (memory)` until a later successful open. No persistence of later writes (in-memory engine). |
| `.read FILE` | Exactly one argument. Runs SQL and nested dot commands from FILE; continues on missing-file error (`Error: cannot open "..."`, exit status 1) and stops the file on the first SQL error. Detects recursive `.read` of an active path (and a depth guard of 32) with `Error: recursive .read of "..."` instead of recursing. |
| `.help ?PATTERN?` | Lists implemented dot commands; PATTERN filters lines (`Nothing matches '...'` when none). |
| `.timer on\|off [DIGITS]` | Requires a boolean argument: `on`/`yes`/`1` or `off`/`no`/`0` case-insensitively (literal `true`/`false` are rejected like any other bad value); bare `.timer` prints `Invalid usage ... Usage: '.timer on\|off [DIGITS]'`, status 1. Invalid boolean warns `ERROR: Not a boolean value: "...". Assuming "no".` and turns the timer off. Optional `DIGITS` (0..9, default 3) sets the fractional digits of real time; invalid digits print `.timer DIGITS must be between 0 and 9` (status 1). Each statement prints `Run Time (s): real X user Y sys Z` (real uses the requested digits, user/sys have 6 decimals; this engine reports user/sys as `0.000000`). |
| `.exit [CODE]?` | Exits; optional code uses the prefix parser and is reduced modulo 256 (`-1`→255, `1.5`→1, `0x10`→16, huge values wrap). Extra args print `.exit ?CODE?` usage. `.quit` ignores its argument. |

## Output modes (verified byte-equal with the 2.0.1 CLI for the probe matrix)

- `duckbox` (default): Unicode box with centered name row and lowercase type row (`int32`, `varchar`, `"null"`, ...), numeric columns right-aligned, maxrows truncation/footer. Column display widths count CJK/emoji as 2 columns and combining marks as 0.
- `box`: Unicode box, centered headers, left-aligned data (negative `.width` right-aligns that column), ignores `.headers`/maxrows.
- `table`: ASCII `+---+` grid, same alignment rules as `box`.
- `csv`: selected separator and row separator (default comma + CRLF), header toggle, NULL via `.nullvalue` (default literal `NULL`). Fields containing non-ASCII bytes are quoted (`"汉"`), matching the 2.0.1 shell CSV mode.
- `tabs` / `list`: separator-delimited output (`.mode tabs` reports `mode: list` with `\t`, like the oracle).
- `ascii`: sets `0x1F`/`0x1E` separators in `.show`, but the 2.0.1 shell prints every header/data cell on its own line (newline-delimited); replicated byte-for-byte, honoring `.headers off`.
- `latex`: `\begin{tabular}{|<col spec>|}` with `r` for numeric and `l` for other columns, `\hline` rules, centered headers, left-padded data cells, `\\` row endings; always emits the header row (like the oracle).
- `json` / `jsonlines`: array of objects (`[{...},\n{...}]`) / one object per row; ints/doubles bare, decimals/hugeints/dates strings, booleans bare, NULL `null`, JSON string escaping.
- `line`: right-aligned field names (min width 5) + ` = ` + value, blank line between records.
- `markdown`: centered headers, numeric right-colon separator row, left-aligned cells, CJK display width 2.
- `insert`: `INSERT INTO <table>(cols) VALUES(...);` with identifier quoting, single-quote escaping, NULL literal, booleans as quoted `'true'`/`'false'`; header toggle omits column list.
- `column`: minimum/negative widths, header + `-` rule, two-space gutters, CJK display width 2.
- `quote`, `tcl`, `html`, `trash`: `quote`/`tcl` best-effort; `html` emits `<th>` only when headers are on (otherwise `td` rows only); `trash` suppresses output.

## SQL statement grammar (P2/P8 parser slice, DuckDB 2.0.1)

Parser + AST only (`parser/ast.blood`, `parser/parse_stmt.blood`) with statement rendering
(`planner/render.blood: render_stmt`); binder/exec dispatch for the new nodes is still a
handoff (`planner/bind.blood` `plan_stmt_raw` has no Set/Reset/Describe arm and only
Tables/Databases/Schemas Show targets; `Set LOCAL`/`Reset LOCAL`/`SET GLOBAL schema` are
oracle parse-OK/bind-error forms, not rejected by the parser).

Probed against 2.0.1 (`extract_statements` + execution):

- `SET [SESSION|GLOBAL|LOCAL] name =|TO value` — requires `=` or `TO` and exactly one value
  (`SET threads 4` is a syntax error near `4`; `SET threads = 4, 5` is Parser Error
  `SET can only contain a single value`); a single trailing comma is accepted (`SET threads = 4,`,
  `SET VARIABLE x = 1,`). Bare `SET variable = 1` / `SET VARIABLE = 1` / `SET variable TO 1` is the
  ordinary setting named `variable`, not `SET VARIABLE`. Names are words or quoted identifiers;
  reserved keywords are rejected unless quoted (`SET all = 1` errors near `all`, while
  `SET RESET = 1` and `SET tables = 1` are accepted). Scope is stored lowercased.
- `SET VARIABLE name =|TO expr` — no scope prefix (`SET SESSION VARIABLE x = 1` errors near
  `x`); name must be a word or quoted identifier (`'x'` is rejected, reserved words error unless
  quoted). `SET VARIABLE` and `SET VARIABLE x` are syntax errors.
- `SET schema 'name'` — string literal only (`main`/`"main"`/`1` rejected); with `=`/`TO`
  (`SET schema = main`) it is the ordinary `schema` setting. `SET [scope] TIME ZONE` takes no `=`
  (`SET time zone = 'UTC'` errors near `=`) and accepts only DuckDB literal forms: string literal
  (`'UTC'`), numeric literal (`1`, `1.5`), keyword `LOCAL`/`DEFAULT`, bare/quoted identifier
  (`UTC`, `"UTC"`), or `INTERVAL '...'` literal. Expressions (`-1`, `+1`, `TRUE`, `'a' || 'b'`,
  `(1+2)`, `DATE '...'`, `TIME '...'`, `CAST(...)`) are Parser Errors near the offending token.
  `SET schema 'x'`, `SET TIME ZONE`, `SET VARIABLE`, `SET GLOBAL` missing pieces all error.
- `RESET [SESSION|GLOBAL|LOCAL] name`; `RESET ALL` is Parser Error
  `syntax error at or near "ALL"`; `RESET VARIABLE name` clears a variable (no scope, and
  `RESET VARIABLE` alone is the unknown setting `variable`; reserved names error unless quoted,
  e.g. `RESET VARIABLE all` near `all`); `RESET TIME ZONE`/`RESET SCHEMA`
  parse as setting resets (`timezone`/`schema`).
- `SHOW name` (dotted qualified names accepted: `SHOW main.t`, `SHOW memory.main.t`, quoted
  schema/table; setting or table column-describe fallback in the binder; reserved keywords error
  unless quoted, so `SHOW LIKE` is a Parser Error near `LIKE`),
  `SHOW ALL`/bare `SHOW` (catalog objects, same contract as `SHOW ALL TABLES`),
  `SHOW ALL TABLES`, `SHOW TABLES [FROM schema]` (dotted FROM name accepted),
  `SHOW TABLE name [ORDER BY ... LIMIT ... OFFSET ... FETCH FIRST ...]` (query tail is valid),
  `SHOW DATABASES`, `SHOW SCHEMAS`, `SHOW VARIABLES`. Oracle rejects `SHOW TABLES IN db`,
  `SHOW DATABASE LIST`, `SHOW ALL TABLES FROM db`, `SHOW CREATE TABLE t`, and trailing tokens.
- `DESCRIBE`/`DESC`: `DESCRIBE TABLE name [ORDER BY ... LIMIT ... OFFSET ...]`,
  `DESCRIBE name`, `DESCRIBE SELECT/WITH/VALUES/(query)/FROM ...`, and SHOW synonyms
  `DESCRIBE [ALL [TABLES]|TABLES [FROM x]|DATABASES|SCHEMAS|VARIABLES]` (parsed as `Stmt.Show`;
  bare `DESCRIBE` = `SHOW ALL`). Bare `DESCRIBE t` with a complete ORDER BY/LIMIT/OFFSET/FETCH
  clause (`ORDER BY a`, `LIMIT 1`, `OFFSET 1`, `FETCH FIRST 1 ROWS ONLY`) is Parser Error
  `DESCRIBE with ORDER BY not allowed - wrap the statement in a subquery instead`; incomplete
  tails (`ORDER`, `ORDER BY`, `LIMIT`, `FETCH`, `OFFSET`, `FETCH FIRST 1 ROWS`) are generic syntax
  errors at/near the token (also for `DESCRIBE TABLE t`). Reserved names error unless quoted.
  `DESCRIBE TABLE t ORDER BY a` is accepted and binds the key against table `t` in the oracle.
- `CREATE [OR REPLACE] [TEMP|TEMPORARY] [SECURE] [RECURSIVE] VIEW [IF NOT EXISTS] name [(cols)] AS query`
  — oracle token order is `CREATE RECURSIVE VIEW`; `CREATE VIEW RECURSIVE ...` is a syntax error
  near the view name; `CREATE RECURSIVE VIEW v AS ...` is Parser Error
  `CREATE RECURSIVE VIEW requires a column list`; `CREATE RECURSIVE SECURE VIEW` / `CREATE
  RECURSIVE TEMP VIEW` are rejected, `TEMP SECURE RECURSIVE` is accepted.
- Known parser gap outside this slice: `SUMMARIZE` / `DESCRIBE SUMMARIZE ...` is not parsed yet.

## Compatibility / deliberate limits

- Legacy `--csv` keeps the earlier RFC4180 output (LF, empty NULL, ASCII-only quoting) and is unaffected; legacy `-c SQL` and positional SQL keep the earlier `format_box` output byte-for-byte, which counts non-ASCII values by Unicode codepoint (width 1, e.g. `汉` renders a 3-dash cell `┌───┐`), not the CJK display width 2 used by the dot-state output modes; the TTY REPL prompt `D ` keeps working.
- Non-TTY stdin does not print `D ` prompts (TTY does), so piped dot-command sessions compare cleanly with the oracle shell.
- `-c` still rejects dot commands (`Error: dot commands are only supported in the REPL`) as before.
- `.tables` renders a simple name table rather than replicating DuckDB 2.0.1's ANSI-colored schema cards.
- `.schema` view SQL comes from the engine's query renderer, so simple aliases may be quoted where the oracle leaves them bare.
- Unknown dot-command errors use the oracle prefix (`Unknown Command Error: Unrecognized command '...'`) without the oracle's fuzzy "Did you mean" suggestions.
- Engine-level SQL error text still uses buckdb's own `Error: <Kind>: ...` formatting; `.read`/REPL SQL errors therefore differ from DuckDB's snippet/suggestion text.
- UTF-8 helpers walk scalar boundaries, so unicode dot args, quoted identifiers and insert/quote output never trap.
