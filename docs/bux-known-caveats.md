# bux known caveats (Blood 0.0.25)

This page records behaviour that bux cannot implement or cannot fully match while
it is pinned to Blood 0.0.25 and its packaged `ui`, `ui.desktop` and `http`
libraries. It also lists the local tradeoffs that remain after the parity
build. The parity plan and landed notes live in
[`docs/bux-dux-parity.md`](bux-dux-parity.md).

## Blocked by the current Blood release / pinned packages

- **B1 — `ui.SharedDocument` has no text/selection access or edit callback.**
  App code can create/mount a document and render it, but cannot read what the
  user typed, read or set selection/caret, or receive edits without a live
  pane. bux therefore keeps the SQL editor as a single-line `View.field`.
  Multi-line editing, cursor/statement run (⌘↩ vs ⇧⌘↩), selection-aware run and
  cursor/selection restore are blocked until `ui` exposes this API. The
  engine-side statement-at-offset/split/formatter/completion helpers in
  `bux_backend/sql.blood` and `bux/editor_view.blood` are ready for that
  wiring; Format SQL works on the whole tab today.
- **B3 — no styled text runs in the editor API.** `View.editor_styled` exists
  but app code cannot supply styled runs, so SQL syntax highlighting in the
  real editor is not implementable on this toolkit release. Formatting and
  completion helpers are implemented and tested.
- **B2 — no file-drop event delivery in `ui.Window`.** `ui.HostCap.FileDrop`
  exists, but `Window.poll`/`poll_live` never emits a drop event. Drag-and-drop
  opening is unavailable; Open…, Attach…, CLI arguments and Open Recent are
  the supported paths.
- **B4 — `http` returns buffered responses.** `ClientResponse` has no
  streaming-to-file body API. GGUF downloads are therefore chunked Range
  requests (8 MiB per bounded response) written to `<dest>.part`, resumable
  from the partial file, then SHA-256/size/GGUF-header verified and renamed.
  There is no true streaming progress bar, a large model takes many requests,
  and a server that ignores `Range` and returns a 200 body larger than the
  chunk bound is rejected rather than buffered wholesale.
- **No async/task effect in `ui` (commands only: Send/After/Focus/Animate/Quit/
  Fullscreen/Authority).** CPU/IO work runs on the UI thread. Normal SQL Run
  is stepped in 50 ms slices via `Cmds.after` (Cancel works at slice/engine
  interrupt boundaries), and Ask queue/live preview use timed ticks, but the
  engine has no resumable query cursor: a budget-limited slice re-runs the
  pending statement from the start. Ask HTTP calls, local terminal execution,
  Run This proposals, file opening/attaching and model downloads still block
  the event loop while they run.
- **No bound parameters for utility statements such as `CREATE SECRET` in the
  current engine.** DuckDB/dux passes secret values as bound parameters so SQL
  text never contains them. Here a typed `CREATE SECRET ... 'literal'` can
  still appear in `current_query()` and the live tab while the session runs.
  Persisted `session.json` snapshots and `~/.config/bux/history.txt` scrub
  secret statements, and `duckdb_secrets()`/listings always return redacted
  metadata; raw values live only in the 0600 `secrets.json` file.
- **Terminal input is single-line (`View.field`).** Multi-line terminal input
  and line editing depend on B1. Unsafe CLI file/system dot commands
  (`.shell`, `.output`, `.read`, `.import`, `.excel`, `.log`, ...) are refused
  by design, `.open FILE` adds a file rather than replacing the catalog or
  accepting `:memory:`, and `.tables` uses simple output rather than CLI
  schema cards.
- **DuckDB FTS extension is not installed in the pinned engine.** Ask's
  DuckDB documentation pack is a compact curated embedded pack with BM25-ish
  keyword scoring (top 3 hits injected into the Ask system prompt and shown as
  clickable citations), not dux's full `docs.duckdb` FTS index.

## App-level limits and deliberate tradeoffs

- **Secrets are stored unencrypted in `~/.config/bux/secrets.json` (0600).**
  This matches the at-rest encryption posture of DuckDB/dux persistent secrets
  (`secret_directory`, also unencrypted), but the store is local JSON rather
  than DuckDB's storage. OS keychain (`ui.desktop.CredentialHost.Live`, Darwin
  only) is not wired; Windows/Linux need another backend. Secret values are
  redacted in metadata/listings/diagnostics, and secret SQL is scrubbed from
  persisted history/snapshots.
- **Ask stays Ollama-backed on `127.0.0.1:11434` by default.** A bundled
  `llama.cpp` runtime was excluded by the plan; the local GGUF library
  downloads/imports models for Ollama or other local runtimes, and Ask talks to
  the configured endpoint. Docs context is shown/injected but limited to the
  embedded pack.
- **Data readers are local and read-only.** XLSX reads the first/named sheet
  via zip+XML without styles, dates-from-serials, formulas or merged cells;
  zip/tar archives list/read/extract entries but the UI opens them as a listing
  (no extract-to-table dialog, no `.tar.gz`); SQLite is a minimal read-only
  b-tree reader (UTF-8, no WAL/WITHOUT ROWID); compressed `.duckdb` tables are
  skipped. Opened files are never modified.
- **Charts/map are compact custom views.** Charts use fixed sizes; date axes
  are passed as labels rather than converted to epochs; maps are fixed-size
  equirectangular world views with polygon outlines only, no zoom, and no
  vendored tile data. Geometry sketches re-parse WKT per draw.
- **Persistence caps and omissions.** Session snapshots keep active/kept result
  content up to 200 rows × 256 columns; non-kept history and cursor/selection
  state are not restored. `settings.json`/`session.json` use atomic
  temp+rename+backup and fall back to `.bak`.
- **Ops surfaces are check-only/listing-only.** Extensions are listed from a
  static registry (no install/load; dynamic extension loading was excluded);
  update check is an unauthenticated GitHub API call with check only, no
  install; PATH setup edits a marked block in `~/.zshrc` and installs a
  launcher (macOS/Linux; Windows excluded); diagnostics append a compact line
  to `~/.config/bux/quit.log` without timestamps.
- **Deliberately excluded by the parity plan.** Quick Look/Finder previews,
  Sparkle update install/signing/notarization/DMG, AppKit menus/sidebar/toolbar
  chrome, bundled `llama.cpp`, `ui.app`/`ui.terminal`, dynamic DuckDB extension
  loading, and Windows PATH/notifications/keychain parity.
- **Verification boundary.** Builds and VM/native unit suites are green, but
  this environment has not exercised an interactive desktop window, real
  network model download, or live GitHub update check; those remain manual/CI
  checks.
