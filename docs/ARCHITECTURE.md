# bux architecture

bux is one native executable written in Blood. There is no Electron, no Node
and no browser: the window, drawing and event loop come from Blood's own
`pkg/ui` toolkit, and the SQL engine (`buckdb`) is compiled into the same
binary.

## Packages

This repository is one Blood workspace:

| Member | Role |
| --- | --- |
| `types`, `functions`, `parser`, `planner`, `exec`, `storage` | the buckdb engine: DuckDB-compatible SQL, CSV/Parquet/.duckdb I/O |
| `cli` | `bloodduck-bin`, the command-line front end used by the parity suite |
| `bux_backend` | `bux.backend`: a `Session` (catalog, open files, run SQL, summarize, explain) and Ask over `pkg/http` |
| `bux` | `bux.main`: the native app built on `pkg/ui` and `pkg/ui.desktop` |

## UI process

`bux.main` opens the window itself with `ui.Window.open(1280, 860, "bux", …)` and
runs it with `ui.Window.run_with(sh, scene, state, 16, draw, on)` instead of
`ui.run`, so it keeps the host handle: `ui.Window.host_handle(sh)` is passed to
`on_msg`, and Copy CSV / Copy text write the system clipboard through
`ui.engine.host_clipboard_write`. `draw` builds the whole interface from state
each frame; `on` handles messages and is the only place state changes. The
toolkit does provide effects and commands (`ui.Effect` and Cmds such as Send,
After, Focus, Animate and Quit), but bux does not use them: its `on_msg` handler
does backend work (opening files, running SQL, an Ask round trip) synchronously
and so blocks the window during slow calls (for example an Ask round trip).
Queries over local files return immediately.

Layout: a 52pt toolbar (buck mark, Ask/SQL/Terminal switch, Open, Sample), a
250pt catalog sidebar, the active mode's panel, and a 24pt status bar. The
theme is a light paper palette with the brand brown `#8A4B2A`.

## Engine

All statements go through `bux.backend.Session`, which holds a
`bd.types.Catalog`. Opening a file reads it with the engine's own readers
(CSV/TSV, Parquet, or `.duckdb` tables) and adds a table to the catalog. The
app never writes to a user file; `.duckdb` files are only read.

SQL mode runs `bd.parser.parse_sql` then `bd.plan.plan_stmt` then
`bd.exec.execute` against the session catalog. `Session.run` loops over all
statements in the input and returns a result for each; the SQL panel shows the
last one. Cells are formatted with the engine's own `Value.format` and drawn
as a fixed-width monospace text table (200 rows shown, up to 2000 retained).
Summarize computes per column count, nulls, distinct count, min, max and mean
from the result batch. Explain renders the bound plan tree without timings or
row counts.

## Ask flow

Ask talks to Ollama's `/api/chat` endpoint in JSON mode (default
`http://127.0.0.1:11434`; endpoint and model are saved under
`~/.config/bux/settings.txt`). The model receives the question, the catalog
schema and recent turns, and must reply with JSON containing `queries`,
`proposals` and `explanation`. Every `queries` entry is checked against the
read-only rule before it runs: only SELECT, WITH, FROM, VALUES, TABLE,
DESCRIBE, SUMMARIZE, SHOW, EXPLAIN and PIVOT are executed. Anything else goes
to `proposals`, which the UI shows as "bux proposes a change. Nothing has been
run." until the user presses Run This. If a query errors the model gets one
retry with the error text.

## Build and release

`.github/workflows/build.yml` has a test job (engine `blood check`/`blood test`
plus the parity suite) and a build matrix:

| Runner | Target | Archive |
| --- | --- | --- |
| `ubuntu-latest` | `linux-x64` (experimental) | `bux-linux-x64.tar.gz` |
| `macos-latest` | `macos-arm64` | `bux-macos-arm64.zip` (wrapped in `bux.app`) |
| `macos-latest` | `macos-x64` (cross-compile, experimental) | `bux-macos-x64.zip` (wrapped in `bux.app`) |
| `windows-latest` | `windows-x64` (experimental) | `bux-windows-x64.zip` |

The Linux job installs the Wayland/XCB/xkbcommon/FreeType/HarfBuzz/Fontconfig
dev packages and points `BLOOD_CC` at a clang wrapper around wgpu-native v29.
Pushing a `v*` tag adds a release job that attaches the archives to the GitHub
release.

Artifacts are unsigned. macOS uses right-click > Open; Windows SmartScreen
needs More info > Run anyway. No signing keys are part of the build.
