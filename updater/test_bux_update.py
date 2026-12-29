#!/usr/bin/env python3
"""Tests for updater/bux_update.py using local archives and a local HTTP API."""

import hashlib
import http.server
import json
import os
import platform
import shutil
import socketserver
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "bux_update.py"


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def make_tar_gz(path, files):
    with tarfile.open(path, "w:gz") as tf:
        for name, data in files.items():
            raw = data.encode()
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mode = 0o755
            import io
            tf.addfile(info, io.BytesIO(raw))


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bux-update-test-"))
        system = platform.system()
        machine = platform.machine().lower()
        arch = "arm64" if machine in ("arm64", "aarch64", "arm64e") else "x64"
        if system == "Darwin":
            self.platform_name = "macos"
            self.asset_name = f"bux-macos-{arch}.zip"
            self.payload_files = {
                "bux.app/Contents/Info.plist": "<plist/>",
                "bux.app/Contents/MacOS/bux": "#!/bin/sh\necho new\n",
            }
            self.target = self.tmp / "bux.app"
            self.old_files = {
                "Contents/Info.plist": "<plist/>",
                "Contents/MacOS/bux": "#!/bin/sh\necho old\n",
            }
        elif system == "Linux":
            self.platform_name = "linux"
            self.asset_name = f"bux-linux-{arch}.tar.gz"
            self.payload_files = {f"bux-linux-{arch}/bux": "#!/bin/sh\necho new\n", f"bux-linux-{arch}/lib/x": "lib"}
            self.target = self.tmp / "install" / "bux"
            self.old_files = {"bux": "#!/bin/sh\necho old\n"}
        else:
            self.platform_name = "windows"
            self.asset_name = f"bux-windows-{arch}.zip"
            self.payload_files = {"bux.exe": "new-exe"}
            self.target = self.tmp / "install" / "bux"
            self.old_files = {"bux.exe": "old-exe"}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_asset(self, name=None, files=None, flavor="zip"):
        name = name or self.asset_name
        path = self.tmp / name
        files = files if files is not None else self.payload_files
        if flavor == "zip":
            make_zip(path, files)
        else:
            make_tar_gz(path, files)
        return path

    def make_old_target(self):
        self.target.mkdir(parents=True)
        for rel, data in self.old_files.items():
            path = self.target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data)
            if path.name == "bux":
                path.chmod(0o755)

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def test_dry_run_does_not_change_target(self):
        self.make_old_target()
        asset = self.make_asset()
        proc = self.run_script("--asset", str(asset), "--install-dir", str(self.target), "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Dry run", proc.stdout)
        self.assertEqual((self.target / self.old_files_key("bux")).read_text(), self.old_files[self.old_files_key("bux")])

    def old_files_key(self, name):
        if self.platform_name == "macos":
            return "Contents/MacOS/bux"
        return "bux.exe" if self.platform_name == "windows" else "bux"

    def test_install_replaces_and_backs_up(self):
        self.make_old_target()
        asset = self.make_asset(flavor="zip" if self.platform_name != "linux" else "tar")
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        result_path = self.tmp / "result.json"
        proc = self.run_script(
            "--asset", str(asset), "--install-dir", str(self.target),
            "--sha256", digest, "--yes", "--result", str(result_path),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        backup = Path(str(self.target) + ".backup")
        self.assertTrue(backup.exists(), "old install must be backed up")
        result = json.loads(result_path.read_text())
        self.assertTrue(result["ok"])
        self.assertIn("sha256", result["verification"])
        if self.platform_name == "macos":
            new_exe = self.target / "Contents/MacOS/bux"
            self.assertIn("new", new_exe.read_text())
            self.assertIn("old", (backup / "Contents/MacOS/bux").read_text())
            self.assertTrue(os.access(new_exe, os.X_OK))
        elif self.platform_name == "linux":
            self.assertIn("new", (self.target / "bux").read_text())
            self.assertTrue(os.access(self.target / "bux", os.X_OK))
            self.assertIn("old", (backup / "bux").read_text())
        else:
            self.assertEqual((self.target / "bux.exe").read_text(), "new-exe")
            self.assertEqual((backup / "bux.exe").read_text(), "old-exe")

    def test_checksum_mismatch_aborts_untouched(self):
        self.make_old_target()
        asset = self.make_asset()
        proc = self.run_script(
            "--asset", str(asset), "--install-dir", str(self.target),
            "--sha256", "0" * 64, "--yes",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("mismatch", proc.stderr.lower())
        self.assertEqual((self.target / self.old_files_key("bux")).read_text(), self.old_files[self.old_files_key("bux")])
        self.assertFalse(Path(str(self.target) + ".backup").exists())

    def test_require_verification_rejects_unverified(self):
        self.make_old_target()
        asset = self.make_asset()
        args = ["--asset", str(asset), "--install-dir", str(self.target), "--yes", "--require-verification"]
        proc = self.run_script(*args)
        if self.platform_name == "macos":
            # Ad-hoc/unsigned fake app must fail codesign, and no checksum is supplied.
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual((self.target / self.old_files_key("bux")).read_text(), self.old_files[self.old_files_key("bux")])
        else:
            self.assertNotEqual(proc.returncode, 0)

    def test_local_http_release_and_checksum_asset(self):
        asset_bytes = None
        asset_name = self.asset_name
        flavor = "zip" if self.platform_name != "linux" else "tar"
        asset_path = self.make_asset(flavor=flavor)
        digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()
        checksum_text = f"{digest}  {asset_name}\n"
        web = self.tmp / "web"
        web.mkdir()
        shutil.copy(asset_path, web / asset_name)
        (web / "SHA256SUMS").write_text(checksum_text)

        class Handler2(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                port = self.server.server_address[1]
                if self.path == "/release":
                    body = json.dumps({
                        "tag_name": "v9.9.9",
                        "assets": [
                            {"name": asset_name, "browser_download_url": f"http://127.0.0.1:{port}/{asset_name}", "size": asset_path.stat().st_size},
                            {"name": "SHA256SUMS", "browser_download_url": f"http://127.0.0.1:{port}/SHA256SUMS"},
                        ],
                    }).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == f"/{asset_name}":
                    data = asset_path.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if self.path == "/SHA256SUMS":
                    data = checksum_text.encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

        server = socketserver.TCPServer(("127.0.0.1", 0), Handler2)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.make_old_target()
            port = server.server_address[1]
            result_path = self.tmp / "http-result.json"
            proc = self.run_script(
                "--api-url", f"http://127.0.0.1:{port}/release",
                "--install-dir", str(self.target), "--yes", "--result", str(result_path),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("Checksum OK", proc.stdout)
            result = json.loads(result_path.read_text())
            self.assertTrue(result["ok"])
            self.assertEqual(result["version"], "v9.9.9")
            self.assertIn("sha256", result["verification"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
