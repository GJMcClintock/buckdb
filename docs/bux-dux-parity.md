# bux ↔ dux parity roadmap

Basis: grepped `bux/`, `bux_backend/`, engine crates, `cli/`, and pinned pkgs
(`ui` 96a58ec…, `ui.desktop` c74a918…, `ui.doc` 5b604f3…, `ui.tokens` f9594aa…, `http` f0c0185…);
dux behaviour from `dux/README.md` + `ARCHITECTURE.md`. Sizes: S <200 LOC, M 200–600,
L >600 or a new subsystem.

## Excluded (macOS-only / out of scope)
Quick Look + Finder previews; Sparkle auto-update/install, signing, notarization, DMG;
AppKit menus/sidebar/toolbar chrome; bundled `llama.cpp` runtime (Ask stays Ollama-backed);
`ui.app` / `ui.terminal` packages (not in lockfile); dynamic DuckDB extension loading;
Windows PATH/notifications/keychain parity.

## Verified toolkit surface (pinned)
- **Editor** (`editor.blood`): `ui.SharedDocument.new(id,text,ui.doc.HistoryLimit,cap)`,
  `.mount(key,window)`, `.session(owner)` (returns `ui.doc.EditorSession` with pub
  `selection/rev/scroll_y`), `.position(owner,base_rev,selection,scroll_y)`;
  `View.editor`, `View.editor_styled`, `View.editor_in`, `View.editor_in_styled`;
  `Scene.mark_document`, `Scene.reconcile_document`, `Scene.edit_document` with
  `ui.doc.Edit { Replace{selection,text}, Undo, Redo }`. **Not present:** any text accessor
  on `SharedDocument` (`doc` is priv; no edit/selection callback for app code), styled text
  runs for syntax highlighting, completion, or selection getters without a live pane.
- **Layout/content** (`view.blood`, `window/surface.blood`): `View.row/col/stack/scroll`,
  `View.grid(key,box,[ui.GridTrack])`, `View.list(key,box,ui.ListAt)` (+ `ui.VList.from` for
  very long lists), `View.text`, `View.field`, `View.text_field`, `View.button_box`,
  `View.toggle`, `View.rect`, `View.image`, `View.icon`, `View.canvas`,
  `View.tris([ui.engine.TriInst])`, `View.style(ui.Style{...})`, `View.key(ui.KeyIn,ui.Mods,Msg)`,
  `View.on_click`, `View.on_drag(|ui.DragEvent|->Option<Msg>)`.
- **Kit** (`kit/`): `tabs(view,key,labels,active,TabVariant.Underline|Pill,theme,pick)`,
  `select(view,key,placeholder,options,Option<u64>,open,theme,on_toggle,pick)`,
  `menu(view,key,labels,theme,pick)`, `switch`, `button`, `dialog`, `popover`, `tooltip`,
  `toast`, `progress`, `slider`, `checkbox`, `radio`, `segments_of`. All take
  `ui.tokens.Theme.Dark|Light` (`theme.blood`); `bux` now uses `bux.ThemePal`
  (`bux/theme.blood`) driven by the active theme.
- **Commands** (`app.blood`): `Cmds.after(std.time.Duration,Msg)`, `Cmds.send`, `Cmds.focus`,
  `Cmds.quit`, `Cmds.push(ui.Effect)`. `ui.Effect` has only Send/After/Focus/Animate/Quit/
  Fullscreen/Authority — **no async/task effect**.
- **Desktop** (`desktop.blood`): `open_files(OpenFileOptions)`, `save_file(SaveFileOptions)`,
  `open_url`, `reveal_file`, `notify`, `clipboard_read_files/write_files`,
  `clipboard_read_png/write_png`, `CredentialHost` service (Live = Darwin Keychain only).
  Text clipboard: `ui.engine.host_clipboard_write/read` (`slab/field.blood:691-710`) and
  `Window.clipboard_read/write` (`window/core.blood:566-572`); bux's Copy CSV / Copy text use
  the host handle passed to `on_msg`. **Not present:** file-drop event delivery
  (`ui.HostCap.FileDrop` bit exists; no event in `ui.Window.poll`/`poll_live`).
- **Canvas** (`canvas.blood`): `Ctx.tri_solid`, `Ctx.tri`, `Ctx.line`, `Ctx.arc`,
  `Ctx.quad_bezier`, `Ctx.set_clip`; hard caps 256 strokes / 128 triangles per `View.canvas`
  (use `View.tris` for denser meshes).

## Toolkit blockers (outside this repo; plan workarounds)
- B1 `SharedDocument` text/selection accessor and edit callback — blocks real SQL editor (P6).
  Without it a `SharedDocument` is write-once from the app's view; fallback is `View.field`.
- B2 file-drop event in `ui.Window` — fallback Open dialog / CLI arg / "Open Recent" (P3).
- B3 editor styled runs — syntax highlight is not implementable in pinned `ui` (P6).
- B4 `http` client returns buffered `ClientResponse` (no true streaming-to-file) — GGUF
  download works around this with bounded 8 MiB Range chunks into `.part` and resume (P5);
  remaining limit: no live streaming progress bar, and very large files make many requests.

## Phase 0 — foundation, sequential (owns integration edit)
**P0 Split state/dispatch + theme tokens (M–L).** Reserve every panel's State struct, nested
`Msg` variant and draw/on hook once, so lanes only touch their own files afterwards:
`bux/{results,live,open,terminal,ask,editor_view,columns,execution,filter,charts,geometry,settings,session,ops}.blood`
stubs created here; `state.blood`/`main.blood`/`draw.blood` delegate to them and never change
again. Extend `bux_backend/backend.blood` once (and re-freeze): result store handle, run
handle/cancel, opened-database map (db/schema in catalog listing), ask model+conversation
store, settings, secret store, extension state, session-snapshot hook. Add `cli` and `crypto`
deps in package files. Move `Pal` to `bux/theme.blood` driven by `ui.tokens.Theme` (dark/light).
Use `ui.FakeShell` + `ui.Scene` headless tests from the start.
Files: `bux/state.blood`, `main.blood`, `draw.blood`, `theme.blood`, `package.blood`,
`bux_tests.blood`, stub module files; `bux_backend/backend.blood`, `bux_backend/package.blood`.

## Phase 1 — parallel lanes (file-disjoint; each owns new files only)
**P1 Results grid + history (L).** Value: select cells/rows/cols, copy as text/CSV/TSV/JSON/
Markdown/SQL, older/newer result per tab, Keep Result. UI: `View.list`+`ui.ListAt` virtual rows,
`View.grid`, `View.on_click`, `View.key(shift/cmd)`, `View.on_drag` for column resize,
`ui.desktop.save_file` export; clipboard text uses `ui.engine.host_clipboard_write` (Copy CSV,
Copy text and Export CSV buttons already shipped). Now: `QueryResult` capped at 2000 rows,
`logic.blood` has csv/table/status helpers. Add: Session result store (`ResultHandle`: page,
format, keep), JSON/MD/SQL emitters in `logic.blood`, selection model + per-tab result stack.
Deps: P0. Files: `bux/results.blood`, `bux_tests.blood`, `bux/logic.blood`,
`bux_backend/query.blood` (+ tests).
Landed (pass 2): per-tab result history (20, Keep never evicted), Copy MD and Copy SQL in
`logic.blood`; cell/row selection and JSON/TSV copy still open.
Landed (pass 4): selectable results grid in `bux/results.blood` (cell/row/column selection,
Shift-click full-row/column extend, header click/drag resize via one gesture) replaces the
fixed text table; Copy CSV/text/MD/SQL/TSV/JSON and Shift+Cmd/Ctrl+C are selection-aware;
terminal/Ask keep `table_text`.
**P2 Run runtime: cancel + non-blocking + Live Preview (L).** Value: Cancel (⌘.) stops a run;
window stays live; ⇧⌘L preview while typing, read-only, debounced. UI: `View.key`,
`Cmds.after` tick; no async Effect ⇒ engine time-slice: `Session.run_step(budget_ms)` +
cancel flag checked at the existing interrupt point (`exec/exec.blood:4030`
max_execution_time), UI drives ticks via `Cmds.after`. Now: synchronous `Session.run`,
`run_read_only`, `split_statements`, `is_read_only_sql`; preview needs row/time cap and
read-only rewrite. Add: run handle, cancel, step API, auto-LIMIT preview. Deps: P0, P1 slot.
Files: `bux/live.blood` (+ tests), `bux_backend/run.blood` (+ tests), `exec/exec.blood`
interrupt hook.
**P3 Open JSON/Excel/archives/folders/SQLite/Attach + Open Recent + drag-drop (L).**
Value: one Open understands the formats dux does, folds folders, attaches DBs, remembers
recents. UI: `ui.desktop.open_files`, `View.list`; drag-drop = B2. Now: `open_path` handles
csv/tsv/parquet/duckdb only and rejects JSON; `storage/json_reader.blood` (`read_json`,
`read_json_objects`, `read_json_options`) exists; ATTACH is parsed/planned/executed
(`planner/bind.blood:1748`, `exec/exec.blood:11064`) but not exposed; catalog has db/schema
entries (`types/catalog.blood`). Add: wire JSON reader; `storage/xlsx_reader.blood` (zip+XML);
`storage/archive_reader.blood` (zip/tar); folder walk via `std.sys.Fs`; `storage/sqlite_reader.blood`
(b-tree, read-only); `Session.attach`; catalog db/schema grouping; recents in settings.
Deps: P0. Files: `bux/open.blood` (+ tests), `bux_backend/readers.blood`, storage new files.
Landed (pass 2): JSON/JSONL opening via `storage/json_reader`, non-recursive folder open,
`~/.config/bux/recents.txt` + sidebar Open recent; Excel/archives/SQLite/ATTACH still open.
**P4 Terminal as buckdb CLI REPL (M).** Value: full dot-command + output-mode parity, history.
UI: `View.scroll`, `View.field` input (multi-line via editor blocked by B1), `View.key`
(up/down, Tab). Now: `cli/dot.blood` (`parse_dot`, `CliState`, mode renderers),
`cli/repl.blood` (`run_script`, `history_path`), `cli/format.blood`; bux terminal is a toy
subset. Add: call `bd.cli` state/renderers from `bux_backend/term.blood`; history file.
Deps: P0. Files: `bux/terminal.blood` (+ tests), `bux_backend/term.blood`.
**P5 Ask engine: model picker data, GGUF download/import, conversations, docs pack,
`files.*` views (L).** Value: discover/select local models, download (SHA-256-verified,
resumable) or import GGUF, keep conversations per tab, answer DuckDB docs questions, SQL can
`FROM files.<name>`. UI part in P11. Now: Ollama `/api/chat` JSON contract, `ask_status`,
key=value settings; `http.Client.get/post` buffered; `crypto.sha256_hex` exists; no docs pack;
`Catalog` supports views. Add: model library (HF URL, size, sha256, Range resume via chunked
`ClientResponse` requests bounded per chunk; true streaming/live progress still B4), import via file pick; conversation store; docs pack resource + keyword/BM25 lookup (engine
`fts` is NOT_INSTALLED); expose open files as `files.<name>` views. Deps: P0.
Files: `bux_backend/ask_models.blood`, `conversations.blood`, `docs_pack.blood`,
`files_views.blood`, `resources/docs/` (new), tests.

## Phase 2 — editor and analysis (after P1/P2 as noted)
**P6 Multi-line SQL editor, query tabs, completion, Format SQL, run selection/statement (L).**
Value: the SQL surface matches dux (tabs ⌘T, ⌘↩ selection/statement, ⇧⌘↩ all, ⌥⌘L format).
UI: `SharedDocument`+`View.editor_styled`, `ui.kit.tabs`, `ui.kit.menu`/`popover` completion,
`View.key`; blocked by B1 (text/selection) and B3 (highlight) — full multi-line feature cannot
land in pinned `ui`, so split: engine-side split-at-offset, formatter and completions are
testable now; editor wiring lands when B1 lands. Now: `parser.parse_sql`, `split_statements`,
`first_keyword`; no SQL formatter, no completion, no statement-at-offset. Add:
`bux_backend/sql.blood` (statement-at-offset, formatter, catalog/function completions).
Deps: P0, P2, P1. Files: `bux/editor_view.blood`, `editor_tests.blood`,
`bux_backend/sql.blood` (+ tests).
Landed (pass 2): query tabs (up to 8, Cmd/Ctrl+T, per-tab SQL/result/history) with
`ui.kit.tabs`; the multi-line SQL editor, syntax highlight, completion, formatter and
statement-at-offset are still pending.
**P7 Column Explorer + Execution view (M).** Value: per-column stats panel; operator tree with
timings/row counts. UI: `View.list`, `ui.kit.tabs` (Results|Execution), `View.canvas` spark
bars, `View.grid`. Now: `Session.summarize` gives count/nulls/distinct/min/max/avg (re-runs
query, 100k cap); `Session.explain` returns static text tree only; engine
`exec/explain.blood` already renders `EXPLAIN (ANALYZE, FORMAT JSON)` with timings/rows.
Add: stats over stored result + histogram/top-k; `Session.explain_analyze` wrapping the
existing JSON renderer; expose profiles. Deps: P1 (result handle), P0.
Files: `bux/columns.blood`, `bux/execution.blood`, `bux_backend/inspect.blood` (+ tests).
Landed (pass 3): `Session.explain_analyze` runs the query under `EXPLAIN (ANALYZE,
FORMAT JSON)` and flattens operators (name/depth/rows/ms); `Session.column_profile`
returns per-column nulls/distinct/min/max/mean, top-5 values and an 8-bucket histogram
(100k cap); SQL result area has Results | Execution tabs, Explain runs the analyzed
plan, and Columns opens the Column Explorer card. Spark-bar canvas charts and
per-result stored profiling still open.
**P8 Result filtering: search, filter chips, Apply to Query (L).** Value: narrow a result
without rewriting SQL; turn filters into a query tab. UI: `View.field`, `ui.kit.select`,
`View.on_click` chips, `ui.kit.popover` per-column menu, `View.key`. Now: results are a fixed
2000-row text copy. Add: engine-side predicate eval over stored ResultSet (operator per type),
filter state per result slot, `Apply to Query` SQL emitter (needs P6 tabs). Deps: P1, P2, P6.
Files: `bux/filter.blood` (+ tests), `bux_backend/filter.blood` (+ tests).
**P9 2D canvas charts (M).** Value: scatter/bar/line/histogram of a result, as in dux.
UI: `View.canvas` for ≤128 tris, `View.tris` for scatter clouds, `Ctx.line/tri_solid/arc`,
`ui.kit.tooltip`, `View.key`; no chart library present — pure Blood layout/axes. Deps: P1.
Files: `bux/charts.blood` (+ tests).
**P10 Geometry/WKT cells + map (M–L).** Value: GEOMETRY cell sketches, click row to map,
select rows "Show on Map", offline. UI: `View.canvas`/`View.tris` sketch per cell,
`View.list`/`View.grid`, `View.on_click` expand; no map/tiles/data vendored. Now:
`types/geometry_wkt.blood` (WKT↔WKB) and `Value.format` already prints GEOMETRY as WKT
(`types/types.blood:2105`). Add: backend WKT→paths, embedded world outline asset, projection
(equirectangular/mercator), multi-row overlay. Deps: P1, P9. Files: `bux/geometry.blood`,
`bux_backend/geo.blood`, `assets/world.*` (new), tests.

## Phase 3 — surfaces, persistence, ops
**P11 Ask UI: model picker, conversation tabs, queue, docs UI (M).** Value: pick/import a
model, keep several conversations, queued follow-ups run in order. UI: `ui.kit.tabs`,
`ui.kit.select`/`menu`, `View.scroll`, `View.text`, model download progress `ui.kit.progress`.
Now: single `ask_question` + 3-turn history; queue exists as serial handler once P2 ticks are
in. Add: tabs over `conversations.blood`, queue state, model list UI, doc citations. Deps: P5,
P6 (tabs pattern), P2. Files: `bux/ask.blood` (+ tests).
**P12 Settings pane + dark theme + session restore (L).** Value: General/Ask/SQL Editor/Data
panes, light/dark, everything reopens where it was. UI: `ui.kit.tabs`, `switch`, `select`,
`slider`, `field`, `dialog`; `ui.tokens.Theme.Dark|Light`; theme switch re-colours `Pal`.
Now: `~/.config/bux/settings.txt` key=value (Ask only); no session snapshot; dark theme absent.
Add: settings model + panes; JSON snapshot (tabs/docs if B1, open DBs, kept results, mode,
window size) with atomic temp+rename+backup via `std.sys.Fs`; restore in `initial_state`.
Deps: P0, P6, P11, P1. Files: `bux/settings.blood`, `bux/session.blood`,
`bux_backend/session_store.blood`, tests.
**P13 Extensions/secrets + update check/diagnostics/PATH (M–L).** Value: list/see extension
state, store secrets for remote data, check for updates, report versions, add CLI to PATH.
UI: `View.list`, `ui.kit.button`, `ui.desktop.open_url`/`reveal_file`, settings sections.
Now: `duckdb_extensions` metadata table function (`functions/w7_tables.blood`, all
NOT_INSTALLED except json builtin); parser/planner/exec store `CREATE SECRET` in
`Catalog.secrets` (runtime only); no updater/diagnostics/PATH. Add: extension registry view
(listing only; loading out of scope), secret persistence (file store; Darwin Keychain via
`CredentialHost.Live` optional), GitHub release feed check via `http.Client.get` (check only,
install excluded), version/quit-log diagnostics, marked-lines PATH edit + launcher script.
Deps: P0, P12. Files: `bux/ops.blood`, `bux_backend/ext.blood`, `secrets.blood`, `update.blood`,
tests.

## Lanes and order
- After P0, run lanes in parallel: **A** P1→P7/P8; **B** P2→(P6 needs A's result slot) ;
  **C** P3; **D** P4; **E** P5→P11. P9/P10 follow P1 (P10 also P9).
- Bottleneck file `state.blood`+`main.blood`+`draw.blood`+`backend.blood`: edited once in P0;
  every later pass adds only its own module files (P0-predeclared structs/Msg arms/hooks).
- Suggested order: P0 → P1 ∥ P2 ∥ P3 ∥ P4 ∥ P5 → P6 ∥ P7 ∥ P8 ∥ P9 → P10 → P11 ∥ P12 → P13.
- B1–B4 are upstream pkg/ui/http changes; without B1/B3 the SQL editor is capped at
  `View.field`, and without B2 drag-drop is dialog-only. Screen tests use `ui.FakeShell`/`Scene`.

## Pass 5 — completed lanes and remaining gaps

Status: every roadmap phase has landed code, tests, and app wiring within the pinned
toolkit. The planned P0 structural split (`state/main/draw` delegating to per-panel
files) was not performed as a separate refactor; features live in new modules but are
still dispatched through `state.blood`/`main.blood`/`draw.blood`.

- **P0 / foundation**: theme tokens live in `bux/theme.blood` (`light_pal`/`dark_pal`/
  `pal_for`/`ThemePal`, light palette unchanged); `cli` + `crypto` deps added to
  `bux_backend`; `zip`/`tar`/`xml` added to `storage`; backend extended via separate
  lane modules in the same namespace.
- **P1**: results grid, selection, JSON/TSV/CSV/MD/SQL copy, history/Keep already landed
  in passes 2–4; filtering now uses the same displayed result.
- **P2**: `bux_backend/run.blood` (`RunHandle`, `start_run`, `run_step`, cancel,
  `preview_sql`, `run_preview`), `bux/live.blood` debounce/state helpers, cancel sentinel
  at the existing `exec/exec.blood` interrupt check. UI runs normal Run, PickTable
  previews and Apply to Query through time-sliced `RunHandle` ticks (50 ms slices with
  generation-checked `Cmds.after` ticks; pinned run tab; a new Run cancels/replaces the
  active handle), shows Running…/disabled Run while active, and Cancel ⌘./button calls
  `RunHandle.cancel` plus cancels live previews/pending ticks. ⇧⌘L keeps a debounced
  read-only Live Preview (50 rows / 500 ms cap). **Limits/shortcuts:** the engine has no
  resumable cursor, so a slice that hits its budget re-runs the pending statement from
  the start; cancellation is observed at slice boundaries/engine interrupt points
  (responds within one slice, not while a synchronous slice is executing). Ask
  RunProposal and the terminal remain synchronous.
- **P3**: `storage/xlsx_reader.blood` (zip+XML first sheet), `archive_reader.blood`
  (zip/tar list/read/extract), read-only `sqlite_reader.blood` (common types, multi-page
  b-trees), `bux_backend/readers.blood` (`open_xlsx`, `open_archive`, `open_sqlite`,
  `Session.attach`), `open_path` dispatch + `.db` SQLite detection, folders/recents,
  toolbar Attach… single-file picker (sanitized file-stem alias, catalog/recents/session
  refresh on success). **Limits:** archives list entries in the UI rather than extracting
  to tables; drag-drop remains blocked by B2; SQLite is UTF-8 only, no WAL or WITHOUT
  ROWID.
- **P4**: `bux_backend/term.blood` adapts `bd.cli` dot commands/output modes/renderers
  with persistent history; `bux/terminal.blood` pure scrollback/history/completion
  helpers; UI uses `handle_line`, loads/saves history, shows mode label. **Limits:** unsafe
  file/shell dot commands are refused; `.open` lacks `:memory:`/catalog replacement;
  `.tables` uses simple output; multi-line input blocked by B1.
- **P5**: `ask_models.blood` curated GGUF library + SHA-256/GGUF-verified import/download
  (chunked HTTP Range into `.part` with resume from existing partials, 2 GiB cap, bounded
  per-chunk memory; 200/ignored-Range restart, oversized/invalid responses rejected,
  mismatch cleanup); `conversations.blood` persisted store;
  `docs_pack.blood` embedded DuckDB docs with BM25-ish lookup; `files_views.blood`
  exposes `FROM files.<name>` views, refreshed automatically. Up to three docs hits
  are injected into the Ask system prompt as context and also shown as citations.
- **P6**: `bux_backend/sql.blood` statement spans/at-offset/selection, `sql_to_run`,
  lexical formatter, completion context/items; `bux/editor_view.blood` pure edit/popup/
  shortcut helpers. UI wires Format SQL button + ⌥⌘L. **Blocked by B1/B3:** multi-line
  editor, syntax highlighting, completion popup, and cursor-based run selection remain
  on single-line `View.field`.
- **P7**: `inspect.blood` adds stored-result profiling (`profile_query_result`,
  `profile_rows`, no SQL re-run) and spark helpers; Column Explorer renders canvas
  spark bars and follows the shown/filtered result. Execution view unchanged.
- **P8**: `bux_backend/filter.blood` predicate evaluator, all-column search, and
  `filtered_sql` Apply-to-Query emitter; `bux/filter.blood` chips/editor/state; UI filter
  bar, chips, counts, Apply to Query, and all grid/copy/export/profile/charts/map paths
  use the filtered result. **Limits:** text-only `QueryResult` cannot distinguish a
  VARCHAR literal `"NULL"`; emitter wraps the original query as a subquery and accepts
  only single-statement SELECT/WITH.
- **P9**: `bux/charts.blood` scatter/bar/line/histogram builders, nice ticks, domains,
  layout, hit-testing, tooltips, keyboard nav, canvas + `View.tris` drawing under caps;
  Charts tab with kind/column controls and palette styling.
- **P10**: `bux_backend/geo.blood` WKT parsing, bbox/simplify, equirectangular/Mercator
  projection, overlay collection; `bux/geometry.blood` cell sketches and offline world
  outline map (`assets/world.txt` mirrored in code), Show on Map + map-row click
  selection. **Limits:** map fixed-size/equirectangular, polygon outlines only, no zoom;
  Z/M/SRID ignored.
- **P11**: `bux/ask.blood` helpers; Ask UI has conversation tabs (new/rename/delete),
  active-conversation history, FIFO follow-up queue with remove/clear, curated model
  library chips with Download/Import and SHA/size status, and clickable docs citations.
  **Shortcut (B4):** downloads are chunked resumable Range requests into `.part` with
  bounded per-chunk memory, but Blood 0.0.25 `http` is still buffered per response: no
  true streaming/live progress bar (status text only), and very large files make many
  requests.
- **P12**: `bux_backend/session_store.blood` settings + JSON snapshot with atomic
  temp/rename/backup and corrupt fallback; `bux/settings.blood` 9 panes; `bux/theme.blood`
  light/dark palettes. UI has Settings mode (General/Ask/SQL Editor/Data + ops panes),
  live theme switch, restore of open paths/tabs/results/kept history/mode/settings/window
  size, saved on key actions and exit. **Limits:** snapshot caps result content at 200
  rows × 256 columns and omits non-kept history/cursor state (B1).
- **P13**: `ext.blood` registry listing; `secrets.blood` atomic 0600 JSON store with
  redacted summaries and catalog sync; `update.blood` semver/GitHub release check
  (check-only), diagnostics report + quit log, marked-line PATH edit + launcher script;
  UI Settings panes for Extensions/Secrets/Updates/Diagnostics/PATH. **Limits:** raw
  secret values live only in the plaintext 0600 file (DuckDB/dux persistent secrets are
  also unencrypted on disk; keychain optional/out of scope); catalog/`duckdb_secrets()`
  metadata and summaries are redacted. DuckDB parity remains metadata-only: persistent
  secrets stay `persistent=false`/`storage=memory` with redacted strings for temporary
  `CREATE SECRET`. Live `current_query()` may contain secret literals (engine lacks
  bound `CREATE SECRET` parameters); persisted snapshots and terminal history scrub
  secret statements to a redacted placeholder. Update check needs network;
  PATH targets macOS/Linux zsh profile only.

Remaining work outside the repo is B1–B4 in pinned `ui`/`http` plus the other
Blood 0.0.25 toolkit limits and app-level tradeoffs collected in
[`docs/bux-known-caveats.md`](bux-known-caveats.md). All other exclusions are
the intentional scope cuts listed at the top of this roadmap.
