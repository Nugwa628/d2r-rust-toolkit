"""Tests for templates/toolkit_boot.py (run: python3 -m unittest tests/test_toolkit_boot.py)."""
from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOT_SRC = ROOT / "templates" / "toolkit_boot.py"
FINDER_SRC = ROOT / "tools" / "toolkit_path.py"

GIT = ["git", "-c", "user.name=tester", "-c", "user.email=tester@users.noreply.github.com"]


def _load_boot(path: Path):
    spec = importlib.util.spec_from_file_location("_test_toolkit_boot_mod", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_fake_toolkit(dest: Path) -> str:
    (dest / "rustkit").mkdir(parents=True, exist_ok=True)
    (dest / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copy2(FINDER_SRC, dest / "tools" / "toolkit_path.py")
    skill = dest / ".agents" / "skills" / "d2r-rust-toolkit" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text("---\nname: d2r-rust-toolkit\ndescription: router\n---\nbody\n", encoding="utf-8")

    subprocess.run(GIT + ["init", "-q"], cwd=dest, check=True)
    subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=dest, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=dest, check=True, capture_output=True, text=True
    ).stdout.strip()


class ToolkitBootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.workspace = self.root / "workspace"
        self.toolkit = self.workspace / "d2r-rust-toolkit"
        self.head = _make_fake_toolkit(self.toolkit)

        self.mod_repo = self.workspace / "my-mod"
        self.mod_sub = self.mod_repo / "tools"
        self.mod_sub.mkdir(parents=True)
        shutil.copy2(BOOT_SRC, self.mod_sub / "toolkit_boot.py")
        self.boot = _load_boot(self.mod_sub / "toolkit_boot.py")
        self.clean_env = {k: v for k, v in os.environ.items() if not k.startswith("D2R_RUST_TOOLKIT")}

    def test_discovers_sibling_toolkit_from_nested_mod_dir(self):
        found = self.boot.find_toolkit(self.mod_sub, strict=True, env=self.clean_env)
        self.assertEqual(found.resolve(), self.toolkit.resolve())

    def test_env_var_override_wins_and_invalid_env_raises(self):
        alt = self.root / "custom-tk"
        _make_fake_toolkit(alt)
        found = self.boot.find_toolkit(self.mod_sub, strict=True, env={**self.clean_env, "D2R_RUST_TOOLKIT": str(alt)})
        self.assertEqual(found.resolve(), alt.resolve())

        with self.assertRaises(FileNotFoundError):
            self.boot.find_toolkit(
                self.mod_sub, strict=True, env={**self.clean_env, "D2R_RUST_TOOLKIT": str(self.root / "missing")}
            )

    def test_missing_toolkit_raises_file_not_found(self):
        isolated = self.root / "alone" / "mod"
        isolated.mkdir(parents=True)
        with self.assertRaises(FileNotFoundError):
            self.boot.find_toolkit(isolated, strict=True, env=self.clean_env)

    def test_pin_match_and_mismatch_warn_vs_strict(self):
        pin_file = self.mod_repo / "toolkit.version"
        pin_file.write_text(f"# pinned toolkit\n{self.head[:10]}\n", encoding="utf-8")
        found = self.boot.find_toolkit(self.mod_sub, strict=True, env=self.clean_env)
        self.assertEqual(found.resolve(), self.toolkit.resolve())

        wrong = ("a" if self.head[0] != "a" else "b") + self.head[1:]
        pin_file.write_text(wrong + "\n", encoding="utf-8")

        # Default (non-strict) warns on stderr and still returns toolkit
        err = io.StringIO()
        with redirect_stderr(err):
            found2 = self.boot.find_toolkit(self.mod_sub, strict=False, env=self.clean_env)
        self.assertEqual(found2.resolve(), self.toolkit.resolve())
        self.assertIn("pins", err.getvalue())

        # Strict raises toolkit_path.PinMismatch (imported into sys.modules by toolkit_boot)
        import toolkit_path  # noqa: E402

        with self.assertRaises(toolkit_path.PinMismatch):
            self.boot.find_toolkit(self.mod_sub, strict=True, env=self.clean_env)

        with self.assertRaises(toolkit_path.PinMismatch):
            self.boot.find_toolkit(
                self.mod_sub,
                strict=None,
                env={**self.clean_env, "D2R_RUST_TOOLKIT_STRICT": "1"},
            )

    def test_pin_file_handles_utf8_bom_and_utf16(self):
        pin_file = self.mod_repo / "toolkit.version"
        for enc in ("utf-8-sig", "utf-16"):
            pin_file.write_bytes(f"# pin\r\n{self.head}\r\n".encode(enc))
            found = self.boot.find_toolkit(self.mod_sub, strict=True, env=self.clean_env)
            self.assertEqual(found.resolve(), self.toolkit.resolve())


if __name__ == "__main__":
    unittest.main()
