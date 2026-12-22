"""Tests for release/verify_release_binaries.py (run: python3 -m unittest tests/test_verify_release_binaries.py)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from release import verify_release_binaries as vrb


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class VerifyReleaseBinariesTests(unittest.TestCase):
    def test_linux_elf_0755_passes_and_0644_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            good = root / "d2r-client"
            bad = root / "d2-server"
            good.write_bytes(b"\x7fELF\x02\x01\x01\x00dummy")
            bad.write_bytes(b"\x7fELF\x02\x01\x01\x00dummy")
            os.chmod(good, 0o755)
            os.chmod(bad, 0o644)

            rep_ok = vrb.VerificationReport()
            vrb.check_linux_elf_permissions([good], rep_ok)
            self.assertTrue(rep_ok.ok, rep_ok.errors)

            rep_fail = vrb.VerificationReport()
            vrb.check_linux_elf_permissions([bad], rep_fail)
            self.assertFalse(rep_fail.ok)
            self.assertTrue(any("0o644" in e and "0o755" in e for e in rep_fail.errors))

    def test_auto_vsync_regression_detection(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td)
            (src / "clean.rs").write_text(
                "// Never use AutoVsync on Linux X11; use PresentMode::Fifo.\n"
                "let mode = wgpu::PresentMode::Fifo;\n",
                encoding="utf-8",
            )
            rep_ok = vrb.VerificationReport()
            vrb.check_no_auto_vsync(src, rep_ok)
            self.assertTrue(rep_ok.ok, rep_ok.errors)

            (src / "regressed.rs").write_text(
                "let mode = wgpu::PresentMode::AutoVsync;\n",
                encoding="utf-8",
            )
            rep_bad = vrb.VerificationReport()
            vrb.check_no_auto_vsync(src, rep_bad)
            self.assertFalse(rep_bad.ok)
            self.assertTrue(any("regressed.rs:1" in e for e in rep_bad.errors))

    def test_sha256sums_and_channel_manifest_sha256(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manifest_bytes = b'{"schemaVersion": 3, "version": "beta-1.0.2"}\n'
            manifest_path = root / "release-manifest.json"
            manifest_path.write_bytes(manifest_bytes)
            manifest_sha = _sha256_bytes(manifest_bytes)

            pkg_bytes = b"synthetic-launcher-bytes"
            pkg_path = root / "example-launcher-win.7z"
            pkg_path.write_bytes(pkg_bytes)
            pkg_sha = _sha256_bytes(pkg_bytes)

            sums = root / "SHA256SUMS"
            sums.write_text(
                f"{manifest_sha}  release-manifest.json\n{pkg_sha}  example-launcher-win.7z\n",
                encoding="utf-8",
            )
            channel = root / "stable.json"
            channel.write_text(
                json.dumps({"schemaVersion": 3, "version": "beta-1.0.2", "manifestSha256": manifest_sha}),
                encoding="utf-8",
            )

            rep = vrb.VerificationReport()
            vrb.check_sha256sums(sums, rep)
            vrb.check_channel_manifest_hashes(channel, manifest_path, rep)
            self.assertTrue(rep.ok, rep.errors)

            # Corrupt manifest bytes -> both checks fail
            manifest_path.write_bytes(manifest_bytes + b"tampered")
            rep2 = vrb.VerificationReport()
            vrb.check_sha256sums(sums, rep2)
            vrb.check_channel_manifest_hashes(channel, manifest_path, rep2)
            self.assertFalse(rep2.ok)
            self.assertTrue(any("digest mismatch" in e for e in rep2.errors))
            self.assertTrue(any("manifestSha256" in e for e in rep2.errors))

    def test_embedded_brand_strings_and_offline_brand_guard(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            brand_prod = root / "brand-prod.json"
            brand_prod.write_text(
                json.dumps(
                    {
                        "product": "example-mod",
                        "displayName": "Example Mod",
                        "siteBaseUrl": "https://cdn.example.com/example-mod",
                        "realm": {"name": "Example Mod Online", "host": "realm.example.com", "port": 6112},
                    }
                ),
                encoding="utf-8",
            )
            brand_offline = root / "brand-offline.json"
            brand_offline.write_text(json.dumps({"product": "example-mod"}), encoding="utf-8")

            good_bin = root / "Launcher.exe"
            good_bin.write_bytes(
                b"\x00example-mod\x00Example Mod\x00https://cdn.example.com/example-mod\x00"
                b"Example Mod Online\x00realm.example.com\x00"
            )
            bad_bin = root / "OfflineLauncher.exe"
            bad_bin.write_bytes(b"\x00example-mod\x00Example Mod\x00")

            rep_ok = vrb.VerificationReport()
            req = vrb.extract_brand_required_strings(brand_prod, rep_ok)
            vrb.check_embedded_brand([good_bin], req, rep_ok)
            self.assertTrue(rep_ok.ok, rep_ok.errors)

            rep_bad = vrb.VerificationReport()
            vrb.check_embedded_brand([bad_bin], req, rep_bad)
            self.assertFalse(rep_bad.ok)
            self.assertTrue(any("realm.example.com" in e for e in rep_bad.errors))

            rep_offline = vrb.VerificationReport()
            vrb.extract_brand_required_strings(brand_offline, rep_offline)
            self.assertFalse(rep_offline.ok)
            self.assertTrue(any("offline-only" in e for e in rep_offline.errors))

    def test_archive_hygiene_warns_on_staging_duplicate_and_oversized_game_archive(self):
        with tempfile.TemporaryDirectory() as td:
            assets = Path(td)
            launcher = assets / "Example-Launcher-1-1-0-win.7z"
            staging = assets / "Example-Launcher-win-staging.7z"
            game_archive = assets / "example-mod-beta-1-0-2.7z"

            payload = b"launcher-archive-bytes"
            launcher.write_bytes(payload)
            staging.write_bytes(payload)
            game_archive.write_bytes(b"X" * 4096)

            rep = vrb.VerificationReport()
            vrb.check_release_archive_hygiene(assets, rep, max_github_asset_bytes=2048)
            self.assertTrue(rep.ok)  # hygiene findings are warnings unless --strict-warnings
            self.assertTrue(any("staging archive" in w for w in rep.warnings), rep.warnings)
            self.assertTrue(any("duplicate archive" in w for w in rep.warnings), rep.warnings)
            self.assertTrue(any("oversized game archive" in w for w in rep.warnings), rep.warnings)

    def test_authenticode_and_pe_icon_resources_with_mock_runner(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "Example-Launcher.exe"
            exe.write_bytes(b"MZdummy")

            def fake_runner(cmd, capture_output=True, text=True):
                if cmd[0] == "osslsigncode":
                    return subprocess.CompletedProcess(cmd, 0, stdout="Succeeded\n", stderr="")
                if cmd[0] == "llvm-readobj":
                    return subprocess.CompletedProcess(cmd, 0, stdout="Total Number of Resources: 7\n", stderr="")
                raise AssertionError(cmd)

            rep = vrb.VerificationReport()
            vrb.verify_authenticode([exe], rep, runner=fake_runner)
            vrb.check_pe_icon_resources([exe], rep, expected_count=7, runner=fake_runner)
            self.assertTrue(rep.ok, rep.errors)

            def fake_missing_icons(cmd, capture_output=True, text=True):
                return subprocess.CompletedProcess(cmd, 0, stdout="Total Number of Resources: 0\n", stderr="")

            rep_bad = vrb.VerificationReport()
            vrb.check_pe_icon_resources([exe], rep_bad, expected_count=7, runner=fake_missing_icons)
            self.assertFalse(rep_bad.ok)
            self.assertTrue(any("expected 7" in e for e in rep_bad.errors))

    def test_cli_json_output_and_strict_warnings(self):
        with tempfile.TemporaryDirectory() as td:
            assets = Path(td)
            (assets / "Example-Launcher-win-staging.7z").write_bytes(b"abc")

            out_s, err_s = io.StringIO(), io.StringIO()
            with redirect_stdout(out_s), redirect_stderr(err_s):
                rc = vrb.main(["--github-assets-dir", str(assets), "--format", "json", "--strict-warnings"])
            self.assertEqual(rc, 1)
            payload = json.loads(out_s.getvalue())
            self.assertTrue(payload["warnings"])


if __name__ == "__main__":
    unittest.main()
