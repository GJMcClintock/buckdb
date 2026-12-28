# BuckDB Quick Look preview (macOS)

A macOS Quick Look preview extension that renders `.parquet` and `.duckdb`
files in Finder's Space preview by calling the `buckdb` CLI.

- **Parquet**: row count, columns and types (`DESCRIBE`), and the first 1000
  rows.
- **DuckDB** (`.duckdb`, `.ddb`, `.db`): every table with its row count,
  columns and types, and the first 100 rows of each table.

The preview is rendered as plain text in a scrollable window (`NSTextView`) by
`BuckDBQuickLook/PreviewProvider.swift`. There is no Xcode project: `build.sh`
compiles the Swift extension and a small host app with `swiftc`.

## Why a standalone scaffold?

The `bux` app is built by Blood (`blood build bux.main`) and packaged into
`bux.app` by CI. Blood has no macOS app-extension target, so this Quick Look
extension lives in its own `quicklook/` directory with its own host app. It
does not touch or slow down the existing Blood build. The exact steps for
embedding the built `.appex` into a future `bux.app` release are below.

## Requirements

- macOS 13+ with Xcode Command Line Tools (`swiftc`, `codesign`).
- A `buckdb` CLI binary (built from this repo):

  ```sh
  blood build cli --release -o buckdb
  ```

  The CLI is the engine used by the preview; the extension does not link the
  Blood runtime.

## Build and install

```sh
# Build host app + extension, embedding buckdb so it works without PATH setup
./quicklook/build.sh --buckdb ./buckdb

# Build, copy to ~/Applications/BuckDBQuickLook.app, and register it
./quicklook/build.sh --install --buckdb ./buckdb
```

Options:

| Flag | Purpose |
| --- | --- |
| `--buckdb PATH` | Copy the `buckdb` CLI into `BuckDBQuickLook.app/Contents/Resources/buckdb` |
| `--install` | Copy the app to `~/Applications/BuckDBQuickLook.app` and register the extension |
| `--install-dir DIR` | Install destination (default `~/Applications`) |
| `--build-dir DIR` | Build output directory (default `quicklook/build`) |

The script ad-hoc signs the app (`codesign --force --deep --sign -`). With
`--install` it also refreshes LaunchServices with `lsregister -f`, registers
the `.appex` with `pluginkit -a`, and reloads Quick Look with `qlmanage -r`.
A plain build does not modify the system registration.

If you do not use `--buckdb`, the extension searches for the CLI in this order:

1. `BUCKDB_BIN` environment variable
2. `BuckDBQuickLook.app/Contents/Resources/buckdb` (or the embedding app's
   `Contents/Resources/buckdb` / `Contents/MacOS/buckdb`)
3. `/opt/homebrew/bin/buckdb`, `/usr/local/bin/buckdb`, `/usr/bin/buckdb`
4. `~/.local/bin/buckdb`, `~/.local/bin/bloodduck-bin`, `~/.blood/bin/buckdb`
5. `buckdb`, `bloodduck-bin`, `bloodduck` on `PATH`

Select a `.parquet` or `.duckdb` file in Finder and press Space. If Finder has
cached the old association, run:

```sh
qlmanage -r cache
qlmanage -r
pluginkit -m -p com.apple.quicklook.preview | grep -i BuckDB
```

If `qlmanage` or Finder does not pick up the extension, open
`~/Applications/BuckDBQuickLook.app` once (the host window explains the
extension is installed) and try again, or log out/in. Local builds are ad-hoc
signed, not notarized; Gatekeeper may require right-click > Open on the host app.

## Files

- `BuckDBQuickLook/PreviewProvider.swift` — `QLPreviewingController` and the
  buckdb CLI runner / report renderer.
- `BuckDBQuickLook/Info.plist` — extension bundle metadata
  (`com.apple.quicklook.preview`, supported UTIs).
- `BuckDBQuickLook/HostApp/Info.plist` — host app UTI declarations for
  `.parquet` / `.duckdb` / `.ddb`.
- `BuckDBQuickLook/HostApp/main.swift` — minimal host window.
- `BuckDBQuickLook/BuckDBQuickLook.entitlements` — no app sandbox (needed so
  the extension can execute the `buckdb` CLI).
- `build.sh` — build/sign/install/register script.

## Embedding in a `bux.app` release (optional integration)

The current workflow ships `bux.app` without a Quick Look plugin. To fold this
extension into the Blood-built `bux.app` later:

1. On the macOS CI runner, build the extension (`swiftc` steps from `build.sh`)
   and copy the `.appex` to
   `dist/stage/bux.app/Contents/PlugIns/BuckDBQuickLook.appex`.
2. Copy `quicklook/BuckDBQuickLook/HostApp/Info.plist`'s
   `UTExportedTypeDeclarations` and `CFBundleDocumentTypes` entries into
   `bux.app/Contents/Info.plist` (so LaunchServices maps `.parquet`, `.duckdb`
   and `.ddb` to the extension). `PlistBuddy` or a small Swift/Python script can
   merge those arrays.
3. Build `buckdb` (`blood build cli --release -o buckdb`) and copy it to
   `bux.app/Contents/Resources/buckdb` so the extension finds it without a
   separate install.
4. Sign `bux.app` ad-hoc or with a Developer ID (including nested PlugIns),
   update `bux.app/Contents/Info.plist` `LSMinimumSystemVersion` if needed, and
   register with `lsregister -f bux.app` / `pluginkit -a ...appex`.
5. Add the same `PlugIns` directory to the zip/existing archive step.

## Known limitations

- The extension invokes the CLI once per Parquet/DuckDB preview query; very
  large files take longer because the CSV/Parquet reader still has to scan
  headers/rows.
- DuckDB databases with compressed table segments that the BuckDB reader skips
  will show an error from `buckdb` in the preview.
- Previews are plain text (no cell styling/charts).
- The local build is ad-hoc signed, not notarized. It is intended as a working
  developer/local-install scaffold, not a Mac App Store bundle.
- Quick Look extensions cannot be exercised by the Blood test runner; the
  Swift report renderer can be smoke-tested with a tiny Swift main file (see
  `PreviewProvider.swift`). `qlmanage -p` needs a logged-in macOS GUI session.
