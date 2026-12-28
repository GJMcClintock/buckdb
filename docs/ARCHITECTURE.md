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
toolkit provides effects and commands (`ui.Effect` and Cmds such as Send,
After, Focus, Animate and Quit); bux uses `Cmds.after` for the debounced Live
Preview and Ask follow-up queue ticks. Backend work (opening files, running SQL,
an Ask round trip, model download) is still synchronous and blocks the window
while it runs; only previews/pending ticks are cancellable mid-flight. GGUF
downloads use bounded 8 MiB HTTP Range chunks into `<dest>.part` and can resume
an existing partial, but Blood 0.0.25 `http` is buffered per response: this is
not true streaming and progress remains status text.

Layout: a 52pt toolbar (buck mark, Ask/SQL/Terminal/Settings switch, Open,
Attach…, Sample), a 250pt catalog sidebar, the active mode's panel, and a 24pt status
bar. The theme has a warm paper light palette (`#8A4B2A` brand brown) and a
dark palette, swappable at runtime from `bux/theme.blood`.

## Engine

All statements go through `bux.backend.Session`, which holds a
`bd.types.Catalog`. Opening supports CSV/TSV, JSON/JSONL, Parquet, XLSX, zip/tar
archive listing, SQLite (read-only), `.duckdb` tables, folders, and ATTACH via
the toolbar Attach… picker or `Session.attach` backend helpers; the app never
writes to a user file and `.duckdb`/SQLite are only read. Open tables are also
exposed as `files.<name>` catalog views.

SQL mode runs `bd.parser.parse_sql` then `bd.plan.plan_stmt` then
`bd.exec.execute` against the session catalog. `Session.run` loops over all
statements in the input and returns a result for each; the SQL panel shows the
last one. Cells are formatted with the engine's own `Value.format`; the
selectable grid shows 200 rows and retains up to 2000, with copy/export in
CSV/text/Markdown/SQL/TSV/JSON. Results can be filtered/searched and applied
to a new query tab, charted in the Charts tab, profiled in the Column Explorer
from stored rows, and GEOMETRY rows sketched/overlaid on an offline map.
Summarize computes per-column count, nulls, distinct count, min, max and mean
from the result batch. Explain renders the bound plan tree; Explain/Execution
analyzes under `EXPLAIN (ANALYZE, FORMAT JSON)` with rows and timings.
Session snapshots (`~/.config/bux/session.json`) and terminal history
(`~/.config/bux/history.txt`) scrub CREATE/DROP SECRET statements—including
multi-statement SQL containing one—to a redacted placeholder, and legacy secret
history lines are dropped on load; live in-memory `current_query()` still
returns raw SQL because the engine lacks bound `CREATE SECRET` parameters.

## Ask flow

Ask talks to Ollama's `/api/chat` endpoint in JSON mode (default
`http://127.0.0.1:11434`; endpoint and model are persisted in
`~/.config/bux/settings.json` and synced to `~/.config/bux/settings.txt`). The
model receives the question, the catalog schema, recent conversation turns and a
compact DuckDB docs context block (up to three matching pack sections with
title, URL and snippet), and must reply with JSON containing `queries`,
`proposals` and `explanation`. The system prompt tells the model to answer
documentation questions from the docs context with a short citation while SQL
queries still use the catalog. Conversations, the follow-up queue, the curated
GGUF library, and DuckDB docs citations live in the Ask UI
(`bux_backend/conversations.blood`, `ask_models.blood`, `docs_pack.blood`);
docs context is both injected into the prompt and shown as citations. GGUF
downloads fetch 8 MiB HTTP Range chunks into a `.part` file (resuming from an
existing partial, bounded per-request memory), validate size, GGUF header and
SHA-256, then move the file into place; a server that ignores Range and replies
200 safely restarts/truncates. Blood 0.0.25 `http` still buffers each response,
so there is no live progress bar and very large models make many requests. Every
`queries` entry is checked against the read-only rule before it runs: only
SELECT, WITH, FROM, VALUES, TABLE, DESCRIBE, SUMMARIZE, SHOW, EXPLAIN and PIVOT
are executed. Anything else goes to `proposals`, which the UI shows as "bux
proposes a change. Nothing has been run." until the user presses Run This. If a
query errors the model gets one retry with the error text.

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
