# BuckDB and bux

BuckDB is a DuckDB-compatible SQL engine written in
[Blood](https://github.com/anomalyco/blood). It reads CSV/TSV, Parquet and
`.duckdb` files and runs DuckDB SQL with a DuckDB 2.0 compatible CLI and
output surface.

Two programs come from this repository:

- `buckdb`: the command-line SQL shell, built from the root `buckdb` package (entry point over the `cli` package).
- `bux`: the native desktop app. The same engine is compiled into the app, so
  you can open local data files and run SQL, Ask or a terminal without a
  server.

![bux](docs/images/banner.png)

bux is a single native desktop program built on Blood's `pkg/ui` window
toolkit. No Electron, no Node, no browser. Run `bux` and a window opens.

## Performance & Size vs DuckDB 2.0.1

**Latest v0.2.0 measurement (2027-01-02, Linux x86-64, 8 threads, DuckDB CLI 2.0.1, medians of 3):** TPC-H SF=1.0 regular suite (22 queries) geomean **0.94×** (16/22 faster, 22/22 ok, lower peak RSS on 22/22); H2O db-benchmark 10M rows geomean **1.57×** (2/10 faster, 10/10 matching — slower than DuckDB); adversarial TPC-H SF=1.0 (132 named comparisons, 92 unique statements) **131/132 matching**, named-variant geomean **1.74×** (down from 8.68×), adversarial-headline dist geomean **1.90×** (down from 15.18×), variant slowdown geomean **6.85×** (down from 46.56×), original 22 controls **0.90×**. Full tables in [docs/benchmarks.md](docs/benchmarks.md#0-v020-snapshot-2027-01-02-linux-x86-64).

**2026-12-29 macOS snapshot (historical, Blood 0.0.26):** 4.7× smaller binary, 1.96× faster on TPC-H SF=0.1 (22/22 faster), 1.14× faster on TPC-H SF=1.0 (0.88× geomean, 16/22 faster, lower RSS on all 22/22 queries), 4.1× faster cold startup.

Measured CLI-vs-CLI against DuckDB `v2.0.1` on Apple Silicon (macOS arm64, 2026-12-29, Blood 0.0.26; medians of 3–5 runs; every query result verified cell-by-cell against DuckDB 2.0.1):

| Benchmark | BuckDB | DuckDB 2.0.1 | Speed / Size | BuckDB RSS | DuckDB RSS |
| --- | ---: | ---: | --- | ---: | ---: |
| Binary size (raw / `gzip -9`) | 12.62 MB / 5.75 MB | 59.71 MB / 15.67 MB | **4.7× / 2.7× smaller** | — | — |
| `SELECT 1` cold startup | 7.0 ms | 28.5 ms | **4.1× faster** | 5.2 MB | 26.8 MB |
| TPC-H SF=0.1 (22 queries, geomean) | 0.015–0.033 s | 0.038–0.051 s | **1.96× faster (22/22 faster)** | 12–47 MB | 38–76 MB |
| TPC-H SF=1.0 (22 queries, geomean) | 0.029–0.121 s | 0.043–0.092 s | **1.14× faster (`0.88×`, 16/22 faster, 22/22 ok)** | 39–228 MB | 79–279 MB |
| Parquet 10M — `q6_filter_agg` | 0.036 s | 0.051 s | **1.42× faster** | 57.0 MB | 136.7 MB |
| Parquet 10M — `q6_group_by` | 0.034 s | 0.055 s | **1.62× faster** | 58.1 MB | 154.4 MB |
| Parquet 10M — `top_n_order` | 0.033 s | 0.060 s | **1.82× faster** | 45.3 MB | 188.9 MB |
| Parquet 10M — `hash_join` | 0.040 s | 0.053 s | **1.33× faster** | 50.9 MB | 149.2 MB |
| CSV 100K — `csv_filter_agg` | 0.028 s | 0.088 s | **3.14× faster** | 24.3 MB | 41.2 MB |

Honest caveat: at TPC-H SF=1.0 (6M lineitem rows) BuckDB now beats DuckDB 2.0.1 on CLI-vs-CLI geomean (`0.88×`, 16/22 faster, 22/22 matching, lower peak RSS on every query — often 2–3× lower), though it still trails slightly on wide 7-key hash aggregation and 5-way materialized joins (Q09 `1.33×`, Q10 `1.31×`, Q07 `1.08×`, Q05 `1.07×`, Q13 `1.06×`). The SF=0.1 numbers above are partly startup-dominated (CLI-vs-CLI includes process start); at larger scales (SF3+), in-engine throughput still lags DuckDB until the 2,048-row chunk pipeline (`exec/chunk.blood`) is wired into `run_rel_m`. Full tables and methodology in [docs/benchmarks.md](docs/benchmarks.md).

Full volume scaling tables (100K–10M rows), thread-scaling breakdown, and reproduction steps are in [docs/benchmarks.md](docs/benchmarks.md).

## DuckDB 2.0 Parity & Caveats

- **Full SQL & function parity:** BuckDB targets DuckDB 2.0 SQL, types, scalar/aggregate/window/table functions, macros, CLI flags, output modes, and dot commands, verified against the DuckDB 2.0.1 oracle and 570/570 passing sqllogictest cases.
- **Extensions / plugins caveat:** Because BuckDB is written in Blood rather than DuckDB's C++ runtime, it **cannot dynamically load binary `.duckdb_extension` C++ shared libraries** (remote/third-party `INSTALL`/`LOAD` plugins are not binary-compatible). Built-in formats and functions (Parquet, CSV/TSV, JSON, `.duckdb` files) are compiled directly into the binary.
- **Binary size note:** DuckDB bundles ICU, static extensions, and remote IO that BuckDB omits, so part of the binary-size gap reflects scope differences as well as implementation.

## bux modes

**Ask.** Type a question in plain language. bux asks a model for SQL, runs
read-only queries against your data, and shows the answer with the statements
it ran. Write statements the model proposes are shown to you and are not
executed until you press Run This. Ask needs a model: [Ollama](https://ollama.com)
on `http://127.0.0.1:11434` by default. The endpoint is configurable; if you
set one that is not on your machine, bux sends your question, the catalog
schema and recent turns to that endpoint. Conversations are kept per tab and
persisted in `~/.config/bux/conversations.json` (new/rename/delete tabs), and
follow-up questions can be queued to run in order. The model picker also lists
a small curated GGUF library with Download (8 MiB HTTP Range chunks with
`.part` resume, SHA-256 + GGUF verified, 2 GiB cap; status text only, no live
progress bar) and Import buttons. DuckDB docs context (up to three matching sections with
title, URL and snippet) is searched for each question and injected into the Ask
system prompt so the model can answer documentation questions from it, and
citations appear under answers; open files are also queryable as
`files.<name>` views (for example `SELECT * FROM files.sample`).

**SQL.** Query tabs (up to 8; ⌘T opens a new one; each keeps its own SQL,
result and history), a selectable results grid (200 rows shown, up to 2000
retained): click a cell, row number or column header to select (Shift-click
extends cells, rows or columns; Clear drops the selection) and drag a column
header to resize it. Results | Execution | Charts tabs over the result area,
per-tab result history (up to 20 entries plus older Keep entries, which are
never evicted; Older/Newer browse, Keep protects an entry from eviction), Copy
CSV / Copy text / Copy MD / Copy SQL / Copy TSV / Copy JSON and Export CSV; the
Copy buttons act on the selected rectangle when a selection exists and on the
whole result otherwise (⇧⌘C/Ctrl+Shift+C copies text when unselected and CSV
when selected), while Export CSV always writes the whole retained result and
says so when a selection was ignored. A separate Summarize button computes
per-column count, nulls, distinct, min, max and mean, an Explain button (or the
Execution tab) runs the query under `EXPLAIN (ANALYZE, FORMAT JSON)` and shows
the operator tree with row counts and per-operator timings, and a Columns
button opens a Column Explorer with per-column null/distinct/min/max/mean
stats, top-5 frequent values, an 8-bucket histogram and spark bars for
numeric/date columns from the stored result (no SQL re-run). The Charts tab
draws scatter/bar/line/histogram charts of the shown result with column/kind
controls, hover/selection tooltips and arrow-key navigation. A filter bar above
the grid supports all-column search, per-column predicates and removable chips;
the grid, copy/export, Column Explorer, charts and map use the filtered rows,
and Apply to Query turns the filters into a new query tab. GEOMETRY cells draw
small WKT sketches; Show on Map overlays selected rows on the offline world
outline. Format SQL (⌥⌘L or the Format button) formats the editor text, and
⇧⌘L toggles a debounced read-only Live Preview (50 rows / 500 ms cap). Normal
Run is time-sliced (~50 ms slices) across event-loop ticks; Cancel (⌘./button)
stops an active Run and previews/pending ticks. The engine has no resumable
cursor, so a slice that hits its budget re-runs its pending statement from the
start, and cancellation is observed at slice boundaries or engine interrupt
points (not inside a synchronous slice). Copy SQL writes `INSERT INTO result VALUES
(...)` using displayed text literals; LIST/STRUCT/BLOB values and a VARCHAR
`'NULL'` may not round-trip. Copy JSON is an array of objects keyed by column
name using displayed text, so numbers become strings, `NULL` becomes `null`,
and duplicate column names collapse into one key per object.

**Terminal.** An in-app REPL over the same open files and catalog, backed by
the buckdb CLI's dot-command parser, output-mode renderers and persistent
history (`~/.config/bux/history.txt`), with interactive history completion
helpers. Unsafe file/system dot commands (`.shell`, `.output`, `.read`,
`.import`, `.excel`, etc.) are refused, and `.open FILE` adds the file rather
than replacing the catalog.

**Settings.** The Settings mode has General, Ask, SQL Editor, Data, Extensions,
Secrets, Updates, Diagnostics and PATH panes, with light/dark themes. App
settings and window/session state live in `~/.config/bux/settings.json` and
`~/.config/bux/session.json` (atomic writes plus backup); open paths, tabs,
results, kept history, mode, settings and window size are restored on launch.
Extensions are listed read-only; secrets raw values are stored only in a local
plaintext 0600 JSON file (matching DuckDB/dux persistent secrets being
unencrypted on disk; OS keychain optional/out of scope), while catalog metadata,
`duckdb_secrets()` and summaries are always redacted. SQL statement text in
live `current_query()` may still contain secret literals because the engine
lacks bound `CREATE SECRET` parameters; persisted session snapshots and
terminal history scrub CREATE/DROP SECRET statements (including multi-statement
SQL containing one) to a redacted placeholder, and legacy secret history lines
are dropped on load. Update check queries GitHub releases
(check only, no install); diagnostics copy/show a version report and append to
`~/.config/bux/quit.log`; PATH setup installs a launcher and marked block in
`~/.zshrc` (macOS/Linux; Windows excluded). Known limits that depend on the
pinned Blood 0.0.25 toolkit and the remaining local tradeoffs are collected in
[`docs/bux-known-caveats.md`](docs/bux-known-caveats.md).

## Supported files

- CSV and TSV
- JSON (arrays or newline-delimited `.jsonl`/`.ndjson`)
- Parquet
- Excel `.xlsx` (first sheet or named sheet; cell styles, formulas and merged cells are not interpreted)
- zip/tar archives (entry listing, read/extract; compressed `.tar.gz` not supported)
- SQLite databases, read only (common value types, multi-page b-trees; UTF-8, no WAL/WITHOUT ROWID)
- `.duckdb` databases, read only (tables stored with uncompressed or constant
  segments; compressed tables are skipped with a message)
- ATTACH SQLite or `.duckdb` databases from the toolbar's Attach… button (single-file picker; alias derived from the file stem)
- folders: every supported file directly inside the folder (non-recursive);
  top-level symlinks to folders are followed
- sample data (Try it with the sample data)

Opened files are added as tables in the session catalog and never modified.
The sidebar shows recently opened file or folder basenames (duplicate
basenames are possible) when the catalog is empty; the last 10 paths are kept
in `~/.config/bux/recents.txt`.

## Install

GitHub Releases ship prebuilt `bux` desktop archives. The `buckdb` CLI is
built from source.

### Prebuilt bux releases

Grab the archive for your platform from
[GitHub Releases](https://github.com/GJMcClintock/buckdb/releases) and
unpack it.

| Platform | Archive | Note |
| --- | --- | --- |
| macOS (Apple Silicon) | `bux-macos-arm64.zip` | Unzip and open `bux.app`. The build is unsigned, so the first time use right-click > Open (or System Settings > Privacy & Security > Open Anyway). |
| macOS (Intel) | `bux-macos-x64.zip` | Unzip and open `bux.app`. Same unsigned first-launch steps. Experimental (cross-compiled). |
| Linux (x64) | `bux-linux-x64.tar.gz` | `tar -xzf bux-linux-x64.tar.gz && ./bux-linux-x64/bux`. Needs Wayland or X11 with Vulkan and the usual xkbcommon/FreeType/HarfBuzz/Fontconfig libraries; `lib/libwgpu_native.so` ships next to the binary. |
| Windows (x64) | `bux-windows-x64.zip` | Unzip and run `bux.exe`. Experimental in Blood; unsigned, so SmartScreen may warn: More info > Run anyway. |

Releases also publish `SHA256SUMS`. In the app, **Settings > General > Install
Update…** downloads the matching asset for your OS/arch, verifies it (SHA-256,
plus `codesign`/`spctl` on macOS), backs up the current install, and swaps in
the new build. See [`updater/README.md`](updater/README.md) for the CLI,
`--dry-run`, and platform limitations (including unsigned/unverified legacy
releases and Windows running-executable locks).

### macOS Quick Look previews

A standalone Quick Look extension scaffold previews `.parquet` files (row
count, columns/types, first 1000 rows) and `.duckdb` databases (tables and row
counts, columns, first 100 rows) using the `buckdb` CLI. Build and install:

```sh
blood build cli --release -o buckdb
./quicklook/build.sh --install --buckdb ./buckdb
```

See [`quicklook/README.md`](quicklook/README.md) for requirements, embedding
into `bux.app`, and limitations.

### Build from source

#### Install the Blood toolchain

macOS 15+ on Apple Silicon (Xcode Command Line Tools) or Linux x86-64-v3:

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh
sh install.sh
export PATH="$HOME/.blood/bin:$PATH"
```

Windows 10/11 (PowerShell 7):

```powershell
Invoke-WebRequest -Uri https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.ps1 -OutFile install-blood.ps1
pwsh -File install-blood.ps1 -Version latest
$env:PATH = "$env:LOCALAPPDATA\Programs\Blood\bin;$env:PATH"
blood --version
```

Native builds need Clang 16+. Blood uses `$BLOOD_CC` as its C compiler. Set
it to Clang 16+ or to a wrapper that adds any required include and library
flags. Windows native builds also need `lld-link`, the MSVC C++ Build Tools
and the Windows SDK.

From the repository root, fetch package dependencies once:

```sh
blood pkg fetch
```

#### Build and run the buckdb CLI

```sh
blood pkg fetch
blood build buckdb --release -o buckdb-bin
./buckdb
```

Examples:

```sh
./buckdb                                      # interactive REPL
./buckdb -c "SELECT 42 AS answer"             # one-shot SQL
./buckdb -csv -c "SELECT 1 AS a, 'x' AS b"    # CSV with header
./buckdb -box -c "SELECT 1 AS a"              # box table
./buckdb -json -c "SELECT 1 AS a"             # JSON
./buckdb -markdown -c "SELECT 1 AS a"         # Markdown table
./buckdb mydata.duckdb                        # open a .duckdb database
./buckdb -readonly mydata.duckdb -c "SELECT * FROM t"
./buckdb -c "SET threads=4; SELECT sum(l_extendedprice) FROM read_parquet('lineitem.parquet')"
```

`-csv` and the other output mode flags disable agent mode; pass `-no-agent`
explicitly in scripts. The DuckDB 2.0.1 CLI accepts the same `-csv -no-agent
-c "..."` form and prints the same CSV header and values, so both shells can
be compared directly.

The buckdb CLI accepts the larger DuckDB dot-command set; for example:

```text
.help
.tables
.schema lineitem
.mode box
.mode csv
.timer on
```

Dot commands are not parsed inside `-c "..."`; put them on stdin or in an
`-f script.sql` file. `docs/cli-dot-commands.md` documents the full DuckDB
2.0 dot command and output mode surface. bux's built-in Terminal is backed by
the same CLI dot-command parser and output-mode renderers (with persistent
history), but refuses unsafe file/system dot commands (`.shell`, `.output`,
`.read`, `.import`, `.excel`, etc.) and its `.open FILE` adds the file rather
than replacing the catalog or accepting `:memory:`.

#### Build and run the bux desktop app

macOS:

```sh
blood build bux.main -o bux
./bux
```

Linux needs Wayland/XCB/xkbcommon/FreeType/HarfBuzz/Fontconfig development
packages and wgpu-native v29. This matches the CI build:

```sh
sudo apt-get update -qq
sudo apt-get install -y -qq \
  libwayland-dev wayland-protocols libxkbcommon-dev libxkbcommon-x11-dev \
  libxcb1-dev libxcb-xkb-dev libxcb-xfixes0-dev libxcb-randr0-dev libxcb-shm0-dev \
  libxcb-render0-dev libxcb-shape0-dev libxcb-keysyms1-dev \
  libfreetype-dev libharfbuzz-dev libfontconfig1-dev

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/wgpu-native"
curl -fsSL https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-linux-x86_64-release.zip \
  -o /tmp/wgpu.zip
unzip -q /tmp/wgpu.zip -d "$HOME/.local/share/wgpu-native"

WG="$HOME/.local/share/wgpu-native"
INC="$(dirname "$(dirname "$(find "$WG" -path '*/include/webgpu/webgpu.h' | head -1)")")"
LIB="$(dirname "$(find "$WG" -name 'libwgpu_native.so*' | head -1)")"

cat > "$HOME/.local/bin/wgpu-cc" <<EOF
#!/usr/bin/env bash
exec /usr/bin/clang "\$@" -I$INC -L$LIB -Wl,-rpath,$LIB
EOF
chmod +x "$HOME/.local/bin/wgpu-cc"

export BLOOD_CC="$HOME/.local/bin/wgpu-cc"
export LD_LIBRARY_PATH="$LIB${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

blood pkg fetch
blood build bux.main -o bux
./bux
```

Windows:

```powershell
blood pkg fetch
blood build bux.main --target windows-x64 -o bux.exe
.\bux.exe
```

#### Connect Ollama for Ask mode

```sh
ollama serve
ollama pull llama3.2
```

Ask defaults to `http://127.0.0.1:11434`. In the app, open the Settings mode
(or the Ask panel settings) to edit the Ask endpoint and model: Model shows a
row of Ollama model buttons when Ollama reports models (the active one is
highlighted, press one to pick it) and a Model text field only when none were
detected, alongside the curated local GGUF library with Download (chunked
Range-resumed, verified) / Import. The
button reads Save when Ask is available and Retry otherwise; both store the
endpoint and model in `~/.config/bux/settings.txt` and re-check the endpoint,
and sending a question stores them too. App settings (including these Ask
values) also persist in `~/.config/bux/settings.json`; an empty endpoint or
model keeps the saved value, so a blank model means auto-detect.

## Testing and benchmarks

Engine and app tests:

```sh
blood test types
blood test parser
blood test functions
blood test planner
blood test exec
blood test storage
blood test cli
blood test bux_backend
blood test bux --engine vm
```

Parity suite (needs `duckdb==2.0.1` in Python):

```sh
python3 -m pip install duckdb==2.0.1
python3 tests/parity.py
```

Parity and performance harnesses look for `buckdb-bin` by default; either
build the CLI to that name (`blood build buckdb --release -o buckdb-bin`) or
set `BUCKDB_BIN=./buckdb`.

Comprehensive benchmark against DuckDB 2.0.1:

```sh
python3 tests/bench_full.py --buckdb-bin ./buckdb
```

It reports binary size (raw, stripped, `gzip -9`), `SELECT 1` startup time and
RSS, Parquet scaling (100k to 10M rows), CSV scaling (100k and 1M rows),
thread scaling (`SET threads=1` vs `8`), and verifies every result against
DuckDB 2.0.1. Datasets are generated by the DuckDB 2.0.1 CLI itself and need
no Python packages. Use `--volumes`, `--csv-volumes`, `--thread-volume`,
`--reps`, `--data-dir`, `--skip-generate`, `--json PATH` and `--cleanup` to
tune it. The oracle defaults to `/home/garrett/.hermes/bin/duckdb-cli-2.0.1`;
override it with `--oracle-bin /path/to/duckdb` or `DUCKDB_ORACLE_CLI`. A
quick self-test:

```sh
python3 tests/bench_full.py --buckdb-bin ./buckdb \
  --volumes 10000 --csv-volumes 10000 --thread-volume 10000 --reps 1 --cleanup
```

`tests/perf_wave2.py` runs the wave-2 performance suite. Methodology and
recorded numbers live in `docs/benchmarks.md`; logo and brand rules live in
`brand/BRAND.md`.

## Privacy

bux sends no telemetry and needs no account. Your files never leave the
machine. Ask mode is the only feature that talks to another process. It uses
the endpoint you configure; the default is localhost
(`http://127.0.0.1:11434`). bux sends the question, the catalog schema and
recent turns to that endpoint, so a non-local endpoint sends your question
and schema off the machine.

## Project layout

```
types/ functions/ parser/ planner/ exec/ storage/ cli/   buckdb engine (Blood)
bux_backend/            session + Ask over the engine (Blood)
bux/                    the native app: window, modes, rendering (Blood, pkg/ui)
brand/                  brand kit, guidelines, logo assets and generator
build/                  deer logo geometry and generated icons
docs/                   architecture notes, benchmarks, CLI docs, images
tests/                  engine parity, robustness and benchmark harnesses
.github/workflows/      CI: tests and native builds for macOS, Linux, Windows
```

## Licence

MIT. See [LICENSE](LICENSE).

## Credits

The deer logo is original work for this project. DuckDB is a separate project
by its own authors; bux aims to be compatible with DuckDB's SQL and file
format and does not use the DuckDB name or logo as its own branding.
