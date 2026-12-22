"""Hosted-tier smoke tests: validates mod.toml via rustkit and verifies D2R_RUST_TOOLKIT discovery."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD_ROOT = HERE.parent


def _resolve_toolkit() -> Path:
    env_dir = os.environ.get("D2R_RUST_TOOLKIT")
    if env_dir:
        return Path(env_dir).resolve()
    # Local run inside d2r-rust-toolkit/examples/hosted-mod
    return MOD_ROOT.parent.parent.resolve()


class HostedModExampleTests(unittest.TestCase):
    def test_manifest_is_valid_upstream_mod(self):
        toolkit = _resolve_toolkit()
        if str(toolkit) not in sys.path:
            sys.path.insert(0, str(toolkit))
        from rustkit.check_manifest import check_manifest_file

        report = check_manifest_file(MOD_ROOT / "mod.toml")
        self.assertTrue(report.ok, report.to_text())
        self.assertEqual(report.mod_id, "hosted-example-mod")
        self.assertEqual(report.target_stack, "UPSTREAM")

    # Never skip under CI: a skipped check reads as green.
    @unittest.skipIf(
        not os.environ.get("D2R_RUST_TOOLKIT") and not os.environ.get("CI"),
        "D2R_RUST_TOOLKIT not set (local run)",
    )
    def test_pinned_toolkit_is_found(self):
        import subprocess
        import tempfile

        toolkit_root = Path(os.environ["D2R_RUST_TOOLKIT"]).resolve()
        toolkit_tools = toolkit_root / "tools"
        if str(toolkit_tools) not in sys.path:
            sys.path.insert(0, str(toolkit_tools))
        from toolkit_path import find_toolkit, find_toolkit_dir

        self.assertEqual(find_toolkit_dir(HERE).resolve(), toolkit_root)
        head = subprocess.run(
            ["git", "-C", str(toolkit_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        with tempfile.TemporaryDirectory() as td:
            pinned_dir = Path(td)
            (pinned_dir / "toolkit.version").write_text(head + "\n", encoding="utf-8")
            self.assertEqual(find_toolkit(pinned_dir).resolve(), toolkit_root)


if __name__ == "__main__":
    unittest.main()
