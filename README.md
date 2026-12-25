# bux

bux is the BuckDB user experience: look at and analyse your own data files
locally, with a DuckDB-compatible engine. No telemetry, no account.

![bux](docs/images/banner.png)

bux is a single native desktop program written in [Blood](https://github.com/anomalyco/blood),
using Blood's own `pkg/ui` window toolkit. No Electron, no Node, no browser.
The SQL engine (`buckdb`) is in the same program, also written in Blood. Run
`bux` and a window opens.

## Modes

**Ask.** Type a question in plain language. bux asks a local model for SQL,
runs read-only queries against your data, and shows the answer with the
statements it ran. Write statements the model proposes are shown to you and
are not executed until you press Run This. Ask needs a local model:
[Ollama](https://ollama.com) on `http://127.0.0.1:11434` by default.

**SQL.** A query line, a results table, per-column statistics (Summarize) and
the execution plan (Explain).

**Terminal.** An in-app REPL over the same open files and catalog, with
`.help`, `.tables`, `.schema [name]` and `.mode box|csv`.

## Supported files

- CSV and TSV
- Parquet
- `.duckdb` databases, read only (tables stored with uncompressed or constant
  segments; compressed tables are skipped with a message)
- sample data (Try it with the sample data)

JSON is not supported yet. Opened files are added as tables in the session
catalog and never modified.

## Install

Grab the archive for your platform from
[GitHub Releases](https://github.com/GJMcClintock/buckdb/releases) and
unpack it.

| Platform | Archive | Note |
| --- | --- | --- |
| macOS (Apple Silicon) | `bux-macos-arm64.zip` | Open `bux.app`. The build is unsigned, so the first time use right-click > Open (or System Settings > Privacy & Security > Open Anyway). |
| macOS (Intel) | `bux-macos-x64.zip` | Same, experimental (cross-compiled). |
| Linux (x64) | `bux-linux-x64.tar.gz` | `tar -xzf bux-linux-x64.tar.gz && ./bux-linux-x64/bux`. Needs Wayland or X11 with Vulkan and the usual xkbcommon/FreeType/HarfBuzz/Fontconfig libraries; `lib/libwgpu_native.so` ships next to the binary. |
| Windows (x64) | `bux-windows-x64.zip` | Run `bux.exe`. Experimental in Blood; unsigned, so SmartScreen may warn: More info > Run anyway. |

## Build from source

bux is built with the Blood toolchain. Install it once:

macOS (Xcode Command Line Tools, 15 or newer) or Linux:

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh
sh install.sh
export PATH="$HOME/.blood/bin:$PATH"
```

Windows: `install.ps1` from the same `tools/install` folder.

Then, from the repository root:

```sh
blood pkg fetch
blood build bux.main -o bux
./bux
```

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

The CLI build of the engine is `blood build cli -o bloodduck-bin`; the parity
suite is `python3 tests/parity.py` (needs `duckdb==1.4.0` in Python).
The shell's DuckDB 2.0 dot commands and output modes are documented in
`docs/p8-cli-dot-commands.md`.

## Privacy

Everything is local. bux sends no telemetry and needs no account. Your files
never leave the machine. Ask mode is the only feature that talks to another
process, and only to the local endpoint you configure (Ollama on localhost).

## Project layout

```
types/ functions/ parser/ planner/ exec/ storage/ cli/   buckdb engine (Blood)
bux_backend/            session + Ask over the engine (Blood)
bux/                    the native app: window, modes, rendering (Blood, pkg/ui)
build/                  deer logo source and generated PNG icons
docs/                   architecture notes, images
tests/                  engine parity, robustness and benchmark harnesses
.github/workflows/      CI: tests and native builds for macOS, Linux, Windows
```

## Licence

MIT. See [LICENSE](LICENSE).

## Credits

The deer logo is original work for this project. DuckDB is a separate project
by its own authors; bux aims to be compatible with DuckDB's SQL and file
format and does not use the DuckDB name or logo as its own branding.
