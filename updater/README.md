# bux self-updater

`updater/bux_update.py` downloads the latest GitHub release asset for the
current OS/architecture, verifies it when possible, backs up the current
install, and swaps in the new build with a rename-based staged replacement that
rolls back on failure.

The `bux` desktop app's **Settings > General > Install Update…** button asks for
confirmation in the app and then runs this helper; the bundled
`bux_update.py` is included in release archives by `.github/workflows/build.yml`.

## Behaviour

1. Queries
   `https://api.github.com/repos/GJMcClintock/buckdb/releases/latest` (or a
   custom `--api-url`) and selects the archive matching the host:
   - macOS: `bux-macos-arm64.zip` / `bux-macos-x64.zip`
   - Linux: `bux-linux-x64.tar.gz`
   - Windows: `bux-windows-x64.zip`
2. Prints the release, asset, install target, backup path and verification
   source, then asks for confirmation unless `--yes` is passed.
3. Downloads into a temporary directory beside the install target (same
   filesystem). Refuses path traversal and links in archives.
4. Verifies:
   - **SHA-256**: uses a release checksum asset (`SHA256SUMS`,
     `checksums.txt`, `<asset>.sha256`, etc.), `--checksum-file`, or `--sha256`.
     A mismatch aborts before any install change. The release workflow now
     generates and publishes `SHA256SUMS`.
   - **macOS signature**: runs `codesign --verify --deep --strict` and
     `spctl --assess --type execute` on the extracted `bux.app`.
   - If no checksum and (on macOS) no valid signature are available, it warns
     and continues by default; `--require-verification` makes that fatal. This
     keeps currently unsigned/checksum-less releases installable while allowing
     strict verification once releases publish checksums/signatures.
5. Extracts to the staging directory, moves the current install to
   `<target>.backup` (keeping the previous `.backup.old` only during the
   swap), and renames the staged payload into place. Any failure restores the
   backup and leaves the running app intact.
6. Writes a JSON result when `--result PATH` is given, used by the Settings UI
   status line. Restart `bux` after a successful install.

## Usage

```sh
# Preview what would happen (no download, no changes)
python3 updater/bux_update.py --dry-run

# Interactive install (asks y/N)
python3 updater/bux_update.py

# Non-interactive install (used by the app after its confirmation dialog)
python3 updater/bux_update.py --yes

# Local archive and explicit checksum (useful for testing/offline)
python3 updater/bux_update.py --asset dist/bux-macos-arm64.zip \
    --sha256 <64-hex-sha256> --install-dir /Applications/bux.app --yes

# Strict verification
python3 updater/bux_update.py --require-verification --yes
```

Useful options:

- `--install-dir PATH` — install target. macOS expects the `.app` path;
  Linux/Windows expect the app directory. Without it, the helper infers the
  target from `--current-exe` (passed by the app), an existing
  `/Applications/bux.app` on macOS, or the platform default
  (`~/Applications/bux.app`, `~/.local/share/bux`,
  `%LOCALAPPDATA%\Programs\bux`).
- `--current-exe PATH` — locating the running app to derive the target.
- `--api-url URL` — override the GitHub API endpoint (also handy with a local
  mock server).
- `--token` / `GITHUB_TOKEN` / `GH_TOKEN` — for higher GitHub API rate limits
  or private forks.
- `--asset PATH`, `--sha256 HEX`, `--checksum-file PATH` — local asset mode.
- `--result PATH` — write `{ok, status, error, version, asset, target, backup,
  verification, dry_run}` JSON.

Environment variables read by the app integration:

- `BUX_UPDATE_SCRIPT` — override the helper script path.
- `BUX_PYTHON` — Python executable (default `python3`).
- `BUX_INSTALL_DIR` — forwarded as `--install-dir`.

## Tests

```sh
python3 -m unittest -v updater/test_bux_update.py
```

The tests use local zip/tar fixtures and a local HTTP server to cover dry-run,
staged replace with backup, checksum mismatch rollback, strict verification,
and release-asset/checksum download.

## Limitations / blockers

- The helper requires Python 3.8+ (standard library only; no third-party
  packages). It is invoked as `python3` from the app and is bundled in release
  archives by CI, but a machine without Python cannot run the installer.
- Releases built before the checksum step in `.github/workflows/build.yml` have
  no `SHA256SUMS`, and the current `bux.app` packaging is ad-hoc/unsigned.
  Those installs rely on the unverified warning path unless you pass a local
  `--sha256`; new releases get a published checksum and strict verification can
  be enabled.
- Replacement is a rename-based swap, not a live-patch of a running process.
  The user must restart `bux` afterwards. On macOS/Linux replacing a running
  app directory works via rename; on Windows a running `bux.exe` locks files, so
  the swap fails safely, restores the backup, and asks the user to close `bux`
  and rerun.
- No automatic relaunch is implemented.
- Full GUI restart/relaunch and notarized signature verification (notarization
  stapling) remain future work.
