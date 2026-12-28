#!/usr/bin/env bash
# Build the macOS Quick Look preview extension and a small host app bundle.
# Does not touch the main buckdb/bux build. Requires Xcode Command Line Tools.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC="$ROOT/BuckDBQuickLook"
BUILD_DIR="${BUILD_DIR:-$ROOT/build}"
APP="$BUILD_DIR/BuckDBQuickLook.app"
APPEX="$APP/Contents/PlugIns/BuckDBQuickLook.appex"
INSTALL=0
INSTALL_DIR="${INSTALL_DIR:-$HOME/Applications}"
BUCKDB_BIN_PATH="${BUCKDB_BIN:-}"

usage() {
    cat <<'EOF'
Usage: quicklook/build.sh [options]

Options:
  --install              Copy the built host app to ~/Applications and register it.
  --install-dir DIR      Install destination directory (default: ~/Applications).
  --buckdb PATH          Copy this buckdb CLI binary into the host app Resources.
  --build-dir DIR        Build output directory (default: quicklook/build).
  -h, --help             Show this help.

Environment:
  BUCKDB_BIN             buckdb CLI path to embed when --buckdb is not given.
                                    (Not required; the extension also searches PATH.)
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --install) INSTALL=1; shift ;;
        --install-dir)
            [ $# -ge 2 ] || { echo "error: --install-dir needs a value" >&2; exit 2; }
            INSTALL_DIR="$2"; shift 2 ;;
        --buckdb)
            [ $# -ge 2 ] || { echo "error: --buckdb needs a value" >&2; exit 2; }
            BUCKDB_BIN_PATH="$2"; shift 2 ;;
        --build-dir)
            [ $# -ge 2 ] || { echo "error: --build-dir needs a value" >&2; exit 2; }
            BUILD_DIR="$2"; APP="$BUILD_DIR/BuckDBQuickLook.app"; APPEX="$APP/Contents/PlugIns/BuckDBQuickLook.appex"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "error: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if ! command -v swiftc >/dev/null 2>&1; then
    echo "error: swiftc not found. Install Xcode Command Line Tools: xcode-select --install" >&2
    exit 1
fi

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$APPEX/Contents/MacOS" "$APPEX/Contents/Resources"

# Extension executable. App extensions use Foundation's NSExtensionMain entry point.
swiftc -O \
    -module-name BuckDBQuickLook \
    -framework AppKit -framework QuickLookUI -framework Foundation \
    -Xlinker -e -Xlinker _NSExtensionMain \
    "$SRC/PreviewProvider.swift" \
    -o "$APPEX/Contents/MacOS/BuckDBQuickLook"

cp "$SRC/Info.plist" "$APPEX/Contents/Info.plist"
cp "$SRC/BuckDBQuickLook.entitlements" "$APPEX/Contents/Resources/BuckDBQuickLook.entitlements"

# Small host app whose job is to own/register the Quick Look extension.
swiftc -O \
    -framework AppKit -framework Foundation \
    "$SRC/HostApp/main.swift" \
    -o "$APP/Contents/MacOS/BuckDBQuickLookHost"
cp "$SRC/HostApp/Info.plist" "$APP/Contents/Info.plist"

if [ -n "$BUCKDB_BIN_PATH" ]; then
    if [ ! -x "$BUCKDB_BIN_PATH" ]; then
        echo "error: buckdb binary not executable: $BUCKDB_BIN_PATH" >&2
        exit 1
    fi
    cp "$BUCKDB_BIN_PATH" "$APP/Contents/Resources/buckdb"
    chmod +x "$APP/Contents/Resources/buckdb"
fi

# Ad-hoc sign so macOS accepts the extension bundle for local use.
if command -v codesign >/dev/null 2>&1; then
    codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || \
        echo "warning: ad-hoc codesign failed; Quick Look may refuse to load the extension" >&2
fi

echo "Built $APP"

register_app() {
    local app_path="$1"
    local appex_path="$app_path/Contents/PlugIns/BuckDBQuickLook.appex"
    if [ ! -d "$appex_path" ]; then
        echo "error: missing extension at $appex_path" >&2
        return 1
    fi
    if [ -x /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister ]; then
        /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$app_path" >/dev/null 2>&1 || true
    fi
    if command -v pluginkit >/dev/null 2>&1; then
        pluginkit -a "$appex_path" >/dev/null 2>&1 || true
    fi
    if command -v qlmanage >/dev/null 2>&1; then
        qlmanage -r cache >/dev/null 2>&1 || true
        qlmanage -r >/dev/null 2>&1 || true
    fi
}

if [ "$INSTALL" -eq 1 ]; then
    mkdir -p "$INSTALL_DIR"
    DEST="$INSTALL_DIR/BuckDBQuickLook.app"
    rm -rf "$DEST"
    cp -R "$APP" "$DEST"
    if command -v codesign >/dev/null 2>&1; then
        codesign --force --deep --sign - "$DEST" >/dev/null 2>&1 || true
    fi
    register_app "$DEST"
    echo "Installed $DEST"
    echo "Extension registered: $DEST/Contents/PlugIns/BuckDBQuickLook.appex"
    echo "Select a .parquet or .duckdb file in Finder and press Space."
else
    echo "To install and register: quicklook/build.sh --install --buckdb /path/to/buckdb"
fi
