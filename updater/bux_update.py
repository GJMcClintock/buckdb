#!/usr/bin/env python3
"""Safe self-updater for the bux desktop app.

Downloads the release asset matching the host OS/architecture from GitHub
Releases, verifies it when possible (SHA-256 checksum asset, plus codesign and
spctl on macOS), stages it next to the current install, backs up the old
install, and performs a rename-based swap that rolls back on failure.

Examples:
    python3 updater/bux_update.py --dry-run
    python3 updater/bux_update.py
    python3 updater/bux_update.py --yes --result /tmp/bux-update.json

Requires Python 3.8+ (standard library only).
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_REPO = "GJMcClintock/buckdb"
DEFAULT_API_URL = f"https://api.github.com/repos/{DEFAULT_REPO}/releases/latest"
CHECKSUM_ASSET_NAMES = (
    "sha256sums",
    "sha256sums.txt",
    "sha256sum.txt",
    "checksums.txt",
    "checksums.sha256",
)


class UpdateError(Exception):
    pass


def detect_platform():
    system = platform.system()
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64", "arm64e"):
        arch = "arm64"
    elif machine in ("x86_64", "amd64", "x64"):
        arch = "x64"
    else:
        raise UpdateError(f"Unsupported CPU architecture: {platform.machine()}")

    if system == "Darwin":
        if arch not in ("arm64", "x64"):
            raise UpdateError(f"No macOS build for architecture {arch}")
        return "macos", arch, f"bux-macos-{arch}.zip"
    if system == "Linux":
        if arch != "x64":
            raise UpdateError(f"No Linux build for architecture {arch}")
        return "linux", arch, f"bux-linux-{arch}.tar.gz"
    if system == "Windows":
        if arch != "x64":
            raise UpdateError(f"No Windows build for architecture {arch}")
        return "windows", arch, f"bux-windows-{arch}.zip"
    raise UpdateError(f"Unsupported operating system: {system}")


def auth_headers(token):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "bux-updater/0.1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_release(api_url, token):
    req = urllib.request.Request(api_url, headers=auth_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"GitHub Releases request failed: HTTP {exc.code} {exc.reason}")
    except urllib.error.URLError as exc:
        raise UpdateError(f"Could not reach release API: {exc.reason}")
    except (ValueError, OSError) as exc:
        raise UpdateError(f"Could not read release metadata: {exc}")
    if not isinstance(data, dict) or "assets" not in data:
        raise UpdateError("Release response did not contain assets")
    return data


def pick_asset(release, asset_name):
    assets = release.get("assets") or []
    for asset in assets:
        if asset.get("name") == asset_name:
            return asset
    available = ", ".join(sorted(a.get("name", "?") for a in assets)) or "(none)"
    raise UpdateError(f"Release has no asset named {asset_name}. Available: {available}")


def pick_checksum_asset(release, asset_name):
    assets = release.get("assets") or []
    lower_names = {}
    for asset in assets:
        name = asset.get("name") or ""
        lower_names[name.lower()] = asset
    candidates = [asset_name + ".sha256", asset_name + ".sha256.txt"]
    candidates.extend(CHECKSUM_ASSET_NAMES)
    for candidate in candidates:
        if candidate.lower() in lower_names:
            return lower_names[candidate.lower()]
    return None


def download_url(url, dest, token, token_for_host=None):
    headers = {"User-Agent": "bux-updater/0.1"}
    if token and (token_for_host is None or token_for_host in url):
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            seen = 0
            while True:
                chunk = resp.read(128 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                seen += len(chunk)
                if total:
                    pct = int(seen * 100 / total)
                    if sys.stderr.isatty():
                        sys.stderr.write(f"\rDownloading… {pct}%")
                        sys.stderr.flush()
            if total and sys.stderr.isatty():
                sys.stderr.write("\n")
                sys.stderr.flush()
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"Download failed: HTTP {exc.code} {exc.reason}")
    except urllib.error.URLError as exc:
        raise UpdateError(f"Download failed: {exc.reason}")
    except OSError as exc:
        raise UpdateError(f"Download failed: {exc}")


def fetch_text_url(url, token):
    req = urllib.request.Request(url, headers=auth_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"Checksum download failed: HTTP {exc.code} {exc.reason}")
    except urllib.error.URLError as exc:
        raise UpdateError(f"Checksum download failed: {exc.reason}")
    except OSError as exc:
        raise UpdateError(f"Checksum download failed: {exc}")


def parse_checksum_text(text, asset_name):
    basename = os.path.basename(asset_name)
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) == 1:
            if len(parts[0]) == 64 and all(c in "0123456789abcdefABCDEF" for c in parts[0]):
                return parts[0].lower()
            continue
        digest = parts[0].lower()
        if len(digest) != 64 or not all(c in "0123456789abcdef" for c in digest):
            continue
        name = parts[1].lstrip("*")
        if os.path.basename(name) == basename:
            return digest
    return None


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_extract_zip(archive, dest):
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename
            if name.startswith("/") or ".." in Path(name).parts:
                raise UpdateError(f"Unsafe path in archive: {name}")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise UpdateError(f"Refusing symlink in archive: {name}")
            target = (dest / name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise UpdateError(f"Unsafe path in archive: {name}")
        zf.extractall(dest)


def safe_extract_tar(archive, dest):
    dest_resolved = dest.resolve()
    with tarfile.open(archive, "r:*") as tf:
        for member in tf.getmembers():
            name = member.name
            if name.startswith("/") or ".." in Path(name).parts:
                raise UpdateError(f"Unsafe path in archive: {name}")
            if member.issym() or member.islnk():
                raise UpdateError(f"Refusing link in archive: {name}")
            target = (dest / name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise UpdateError(f"Unsafe path in archive: {name}")
        tf.extractall(dest)


def run_verify_command(argv, label):
    try:
        proc = subprocess.run(argv, capture_output=True, text=True)
    except OSError as exc:
        return {"tool": label, "ok": False, "detail": str(exc)}
    detail = (proc.stderr or proc.stdout or "").strip()
    return {"tool": label, "ok": proc.returncode == 0, "detail": detail}


def verify_macos_bundle(app_path):
    results = []
    if shutil.which("codesign"):
        results.append(run_verify_command(
            ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_path)],
            "codesign",
        ))
    if shutil.which("spctl"):
        results.append(run_verify_command(
            ["spctl", "--assess", "--type", "execute", "--verbose=2", str(app_path)],
            "spctl",
        ))
    return results


def find_macos_app(extract_dir):
    apps = [p for p in extract_dir.rglob("*.app") if p.is_dir()]
    if not apps:
        raise UpdateError("Downloaded archive does not contain a bux.app bundle")
    apps.sort(key=lambda p: (len(p.relative_to(extract_dir).parts), str(p)))
    app = apps[0]
    if not (app / "Contents").is_dir():
        raise UpdateError(f"Invalid app bundle: {app}")
    return app


def find_payload_dir(extract_dir, require_exe):
    entries = [p for p in extract_dir.iterdir() if not p.name.startswith(".")]
    dirs = [p for p in entries if p.is_dir()]
    files = [p for p in entries if p.is_file()]
    if len(dirs) == 1 and not files:
        payload = dirs[0]
    else:
        payload = extract_dir
    exe_names = ["bux.exe", "bux"] if platform.system() == "Windows" else ["bux"]
    if require_exe and not any((payload / name).exists() for name in exe_names):
        raise UpdateError(f"Downloaded archive does not contain a bux executable in {payload}")
    return payload


def default_install_target(platform_name, install_dir, current_exe):
    if install_dir:
        target = Path(install_dir).expanduser()
        if platform_name == "macos" and target.suffix != ".app":
            raise UpdateError("On macOS --install-dir must name the .app bundle (e.g. /Applications/bux.app)")
        return target

    current = None
    if current_exe:
        try:
            current = Path(current_exe).resolve()
        except OSError:
            current = None

    if platform_name == "macos":
        if current is not None:
            for parent in [current] + list(current.parents):
                if parent.suffix == ".app":
                    return parent
        existing = Path("/Applications/bux.app")
        if existing.exists():
            return existing
        return Path.home() / "Applications" / "bux.app"

    if platform_name == "linux":
        home = Path.home()
        if current is not None:
            parent = current.parent
            if parent.name in ("bux", "bux-linux-x64") or (parent / "lib").is_dir():
                return parent
        return home / ".local" / "share" / "bux"

    if platform_name == "windows":
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else Path.home() / "AppData" / "Local"
        if current is not None:
            parent = current.parent
            if parent.name.lower() in ("bux", "bux-windows-x64") or parent.name.lower() == "programs":
                if parent.name.lower() != "programs":
                    return parent
        return base / "Programs" / "bux"

    raise UpdateError(f"Unsupported platform: {platform_name}")


def replace_with_backup(payload, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.parent / f".{target.name}.new-{os.getpid()}"
    backup = target.parent / f"{target.name}.backup"
    old_backup = target.parent / f"{target.name}.backup.old"

    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    shutil.move(str(payload), str(staging))

    had_target = target.exists() or target.is_symlink()
    moved_target = False
    try:
        if old_backup.exists():
            if old_backup.is_dir():
                shutil.rmtree(old_backup)
            else:
                old_backup.unlink()
        if had_target and backup.exists():
            os.replace(str(backup), str(old_backup))
        if had_target:
            os.replace(str(target), str(backup))
            moved_target = True
        os.replace(str(staging), str(target))
    except Exception:
        if not target.exists() and moved_target and backup.exists():
            try:
                os.replace(str(backup), str(target))
            except OSError:
                pass
        if old_backup.exists() and not backup.exists():
            try:
                os.replace(str(old_backup), str(backup))
            except OSError:
                pass
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise

    if old_backup.exists():
        if old_backup.is_dir():
            shutil.rmtree(old_backup, ignore_errors=True)
        else:
            old_backup.unlink() if old_backup.exists() else None
    return backup if had_target and backup.exists() else None


def ensure_executable_bits(platform_name, target):
    if platform_name == "macos":
        exe = target / "Contents" / "MacOS" / "bux"
        if exe.exists():
            exe.chmod(exe.stat().st_mode | 0o111)
    elif platform_name in ("linux", "windows"):
        if platform_name == "linux":
            exe = target / "bux"
            if exe.exists():
                exe.chmod(exe.stat().st_mode | 0o111)


def write_result(result_path, payload):
    if not result_path:
        return
    path = Path(result_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(str(tmp), str(path))
    except OSError as exc:
        print(f"warning: could not write result file {path}: {exc}", file=sys.stderr)


def human_size(n):
    if not n:
        return "unknown size"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024.0
    return f"{n} B"


def build_parser():
    parser = argparse.ArgumentParser(
        description="Download, verify and install the latest bux release.",
    )
    parser.add_argument("--yes", action="store_true", help="Install without prompting")
    parser.add_argument("--dry-run", action="store_true", help="Show the update plan without downloading or installing")
    parser.add_argument("--check", action="store_true", help="Only resolve and print the latest release")
    parser.add_argument("--install-dir", help="Install target (bux.app on macOS, directory on Linux/Windows)")
    parser.add_argument("--current-exe", help="Path of the running bux binary, used to infer the install target")
    parser.add_argument("--asset", help="Use a local archive instead of downloading a release asset")
    parser.add_argument("--sha256", help="Expected SHA-256 hex digest (with --asset)")
    parser.add_argument("--checksum-file", help="Local checksum file (sha256sum format)")
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help="Release metadata URL")
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"),
                        help="GitHub token for private repos or rate limits (default: GITHUB_TOKEN/GH_TOKEN)")
    parser.add_argument("--require-verification", action="store_true",
                        help="Abort unless a checksum or macOS code signature verifies")
    parser.add_argument("--result", help="Write a JSON result file (used by the bux Settings action)")
    return parser


def run(args):
    result = {
        "ok": False,
        "status": "",
        "error": "",
        "version": "",
        "asset": "",
        "target": "",
        "backup": "",
        "verification": "",
        "dry_run": bool(args.dry_run),
    }

    platform_name, arch, expected_asset = detect_platform()
    token = args.token

    if args.asset:
        asset_path = Path(args.asset).expanduser().resolve()
        if not asset_path.is_file():
            raise UpdateError(f"Local asset not found: {asset_path}")
        release = {
            "tag_name": "local",
            "assets": [{
                "name": asset_path.name,
                "browser_download_url": asset_path.as_uri(),
                "size": asset_path.stat().st_size,
            }],
        }
        selected = release["assets"][0]
        asset_name = asset_path.name
        download_url_value = asset_path.as_uri()
        checksum_asset = None
    else:
        release = fetch_release(args.api_url, token)
        asset_name = expected_asset
        selected = pick_asset(release, asset_name)
        download_url_value = selected.get("browser_download_url")
        if not download_url_value:
            raise UpdateError(f"Release asset {asset_name} has no download URL")
        checksum_asset = pick_checksum_asset(release, asset_name)

    version = str(release.get("tag_name") or "unknown")
    result["version"] = version
    result["asset"] = asset_name

    target = default_install_target(platform_name, args.install_dir, args.current_exe)
    result["target"] = str(target)

    size = selected.get("size") or 0
    print(f"Platform:     {platform_name}-{arch}")
    print(f"Release:      {version}")
    print(f"Asset:        {asset_name} ({human_size(size)})")
    print(f"Install path: {target}")
    if checksum_asset:
        print(f"Checksum:     {checksum_asset.get('name')}")
    elif args.sha256:
        print("Checksum:     --sha256 argument")
    elif args.checksum_file:
        print(f"Checksum:     {args.checksum_file}")
    else:
        print("Checksum:     none published by release")
    print(f"Backup path:  {target.parent / (target.name + '.backup')}")

    if args.check:
        result["ok"] = True
        result["status"] = f"Latest release is {version} ({asset_name})."
        print(result["status"])
        write_result(args.result, result)
        return 0

    if args.dry_run:
        result["ok"] = True
        result["status"] = f"Dry run: would install {version} to {target}."
        print("\nDry run — no download or changes made.")
        print(f"Would download {download_url_value},")
        print(f"verify it, stage it next to {target}, back up the old install, and swap it in.")
        write_result(args.result, result)
        return 0

    if not args.yes:
        if not sys.stdin.isatty():
            raise UpdateError("Refusing to install without confirmation (pass --yes in scripts)")
        answer = input(f"\nInstall bux {version} to {target}? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            result["ok"] = False
            result["status"] = "Update cancelled."
            result["error"] = "cancelled"
            print("Update cancelled.")
            write_result(args.result, result)
            return 2

    # Stage alongside the target so the final rename stays on one filesystem.
    target.parent.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix=".bux-update-", dir=str(target.parent)))
    cleanup_archive = False
    try:
        if args.asset:
            archive = Path(args.asset).expanduser().resolve()
        else:
            archive = workdir / asset_name
            print(f"Downloading {asset_name}…", file=sys.stderr)
            download_url(download_url_value, archive, token, "github.com")
            cleanup_archive = True

        expected_digest = None
        checksum_source = ""
        if args.sha256:
            candidate = args.sha256.strip().lower()
            if len(candidate) != 64 or any(c not in "0123456789abcdef" for c in candidate):
                raise UpdateError("--sha256 must be a 64-character hex SHA-256 digest")
            expected_digest = candidate
            checksum_source = "--sha256"
        else:
            checksum_text = None
            if args.checksum_file:
                try:
                    checksum_text = Path(args.checksum_file).expanduser().read_text(encoding="utf-8")
                except OSError as exc:
                    raise UpdateError(f"Could not read checksum file: {exc}")
                checksum_source = args.checksum_file
            elif checksum_asset:
                checksum_text = fetch_text_url(checksum_asset.get("browser_download_url"), token)
                checksum_source = checksum_asset.get("name") or "release checksum"
            if checksum_text is not None:
                expected_digest = parse_checksum_text(checksum_text, asset_name)
                if expected_digest is None:
                    raise UpdateError(f"Checksum file ({checksum_source}) has no SHA-256 entry for {asset_name}")

        actual_digest = sha256_file(archive)
        checksum_ok = False
        if expected_digest:
            print(f"SHA-256:      {actual_digest}")
            if actual_digest != expected_digest:
                raise UpdateError(
                    f"SHA-256 mismatch for {asset_name}: expected {expected_digest}, got {actual_digest}"
                )
            checksum_ok = True
            print(f"Checksum OK ({checksum_source})")
        else:
            print(f"SHA-256:      {actual_digest} (no published digest to compare)")

        extract_dir = workdir / "extract"
        extract_dir.mkdir()
        if archive.name.lower().endswith(".zip"):
            safe_extract_zip(archive, extract_dir)
        elif archive.name.lower().endswith((".tar.gz", ".tgz")):
            safe_extract_tar(archive, extract_dir)
        else:
            raise UpdateError(f"Unsupported archive format: {archive.name}")

        signature_ok = False
        signature_notes = []
        if platform_name == "macos":
            payload = find_macos_app(extract_dir)
            sig_results = verify_macos_bundle(payload)
            for sig in sig_results:
                state = "OK" if sig["ok"] else "failed"
                note = f"{sig['tool']}: {state}"
                if not sig["ok"] and sig["detail"]:
                    note += f" ({(sig['detail'].splitlines() or [sig['detail']])[0][:160]})"
                signature_notes.append(note)
                print(f"Signature:    {note}")
            codesign_results = [r for r in sig_results if r["tool"] == "codesign"]
            signature_ok = bool(codesign_results) and all(r["ok"] for r in codesign_results)
        else:
            payload = find_payload_dir(extract_dir, require_exe=True)

        verified = checksum_ok or signature_ok
        if checksum_ok and signature_ok:
            verification = "sha256+codesign" if platform_name == "macos" else "sha256"
        elif checksum_ok:
            verification = "sha256"
        elif signature_ok:
            verification = "codesign"
        else:
            verification = "unverified"
        result["verification"] = verification

        if platform_name == "macos" and not signature_ok:
            print("Warning:      macOS code signature is missing or invalid (release may be unsigned).",
                  file=sys.stderr)
        if not verified:
            if args.require_verification:
                raise UpdateError("Refusing to install an unverified update (--require-verification)")
            print("Warning:      no published checksum or valid signature; installing unverified archive.",
                  file=sys.stderr)

        # Make sure the payload is still owned by workdir before moving it out.
        payload = payload.resolve()
        if extract_dir.resolve() not in payload.parents:
            raise UpdateError("Internal error: payload escaped extraction directory")
        backup = replace_with_backup(payload, target)
        ensure_executable_bits(platform_name, target)
        result["ok"] = True
        result["backup"] = str(backup) if backup else ""
        result["status"] = f"Installed bux {version} to {target}. Restart bux to use it."
        print(f"\nInstalled bux {version} to {target}")
        if backup:
            print(f"Backup saved at {backup}")
        print("Restart bux to use the new version.")
        write_result(args.result, result)
        return 0
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except UpdateError as exc:
        message = str(exc)
    except KeyboardInterrupt:
        message = "cancelled"
    except Exception as exc:  # Keep the running app safe and report the failure.
        message = f"{type(exc).__name__}: {exc}"

    print(f"error: {message}", file=sys.stderr)
    write_result(args.result, {
        "ok": False,
        "status": f"Update failed: {message}",
        "error": message,
        "version": "",
        "asset": "",
        "target": "",
        "backup": "",
        "verification": "",
        "dry_run": bool(getattr(args, "dry_run", False)),
    })
    return 1


if __name__ == "__main__":
    sys.exit(main())
