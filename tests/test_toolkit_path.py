"""Tests for tools/toolkit_path.py (run: python3 -m unittest tests/test_toolkit_path.py)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import toolkit_path as tp  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def make_toolkit(d: Path) -> None:
    (d / "rustkit").mkdir(parents=True, exist_ok=True)
    skill = d / ".agents" / "skills" / "d2r-rust-toolkit" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text("---\nname: d2r-rust-toolkit\ndescription: router\n---\nbody\n", encoding="utf-8")


def git_commit(d: Path) -> str:
    subprocess.run(GIT + ["init", "-q"], cwd=d, check=True)
    subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "x"], cwd=d, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=d, check=True, capture_output=True, text=True).stdout.strip()


def run_py(start, env: dict, strict: bool, cwd=None):
    args = [sys.executable, str(ROOT / "tools" / "toolkit_path.py"), "--from", str(start)] + (["--strict"] if strict else [])
    r = subprocess.run(args, capture_output=True, text=True, env=env, cwd=cwd)
    return r.returncode, r.stdout.strip(), r.stderr


class Layout(unittest.TestCase):
    """<root>/repos/{d2r-rust-toolkit, mod}, a mod worktree, and a toolkit worktree."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repos = self.root / "repos"
        self.toolkit = self.repos / "d2r-rust-toolkit"
        make_toolkit(self.toolkit)
        self.mod = self.repos / "mod"
        self.wt = self.mod / ".claude" / "worktrees" / "feat" / "src"
        self.wt.mkdir(parents=True)
        self.tk_wt = self.toolkit / ".claude" / "worktrees" / "lane"
        make_toolkit(self.tk_wt)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("D2R_RUST_TOOLKIT")}

    def run_cli(self, start, strict=False, env=None, cwd=None):
        return run_py(start, self.env if env is None else env, strict, cwd=cwd)

    def assertPath(self, expected: Path, start, **kw):
        rc, out, err = self.run_cli(start, **kw)
        self.assertEqual(rc, 0, err)
        self.assertEqual(Path(out).resolve(), expected.resolve())


class LookupOrder(Layout):
    def test_sibling_of_mod(self):
        self.assertPath(self.toolkit, self.mod)

    def test_mod_worktree_finds_sibling_at_any_level(self):
        self.assertPath(self.toolkit, self.wt)

    def test_inside_toolkit_returns_toolkit_root(self):
        self.assertPath(self.toolkit, self.toolkit / "rustkit")

    def test_inside_toolkit_worktree_returns_that_worktree(self):
        self.assertPath(self.tk_wt, self.tk_wt / "rustkit")

    def test_env_var_wins(self):
        other = self.root / "elsewhere"
        make_toolkit(other)
        self.assertPath(other, self.wt, env={**self.env, "D2R_RUST_TOOLKIT": str(other)})

    def test_env_var_invalid_is_error_not_fallback(self):
        env = {**self.env, "D2R_RUST_TOOLKIT": str(self.root / "nope")}
        rc, _, err = self.run_cli(self.wt, env=env)
        self.assertEqual(rc, 1)
        self.assertIn("not a toolkit folder", err)

    def test_not_found(self):
        lone = self.root / "lonely" / "mod"
        lone.mkdir(parents=True)
        rc, _, err = self.run_cli(lone)
        self.assertEqual(rc, 1)
        self.assertIn("not found", err)

    def test_folder_named_like_toolkit_but_missing_markers_is_skipped(self):
        fake = self.root / "other" / "d2r-rust-toolkit"
        (fake / "rustkit").mkdir(parents=True)  # missing .agents/skills/d2r-rust-toolkit/SKILL.md
        mod = self.root / "other" / "mod"
        mod.mkdir()
        rc, _, _ = self.run_cli(mod)
        self.assertEqual(rc, 1)


class Pin(Layout):
    def setUp(self):
        super().setUp()
        self.head = git_commit(self.toolkit)

    def wrong_pin(self) -> str:
        return ("1" if self.head[0] != "1" else "2") + self.head[1:] + "\n"

    def pin(self, text: str, where: Path | None = None, encoding: str = "utf-8"):
        (where or self.mod).mkdir(parents=True, exist_ok=True)
        (where or self.mod).joinpath("toolkit.version").write_bytes(text.encode(encoding))

    def test_encodings_all_agree(self):
        for enc in ("utf-8-sig", "utf-16", "utf-16-be"):
            text = "# pinned é\r\n" + self.head + "\r\n"
            self.pin(text if enc != "utf-16-be" else "\ufeff" + text, encoding=enc)
            rc, _, err = self.run_cli(self.wt, strict=True)
            self.assertEqual(rc, 0, (enc, err))
            self.pin("# c\r\n" + self.wrong_pin(), encoding=enc)
            rc, _, _ = self.run_cli(self.wt, strict=True)
            self.assertEqual(rc, 2, enc)

    def test_garbage_bytes_are_a_problem_not_a_crash(self):
        (self.mod / "toolkit.version").write_bytes(b"\xff\xfe\x00\x80\xfe\xfe\x01")
        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 2)
        self.assertIn("commit SHA", err)

    def test_folder_named_toolkit_version_is_skipped(self):
        (self.mod / "toolkit.version").mkdir()
        self.pin(self.wrong_pin(), where=self.repos)
        (self.mod / ".git").mkdir()
        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 0, err)

    def test_walk_stops_at_project_root(self):
        self.pin(self.wrong_pin(), where=self.repos)
        self.assertEqual(self.run_cli(self.wt, strict=True)[0], 2)
        (self.mod / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
        self.assertEqual(self.run_cli(self.wt, strict=True)[0], 0)
        self.pin(self.wrong_pin())
        self.assertEqual(self.run_cli(self.wt, strict=True)[0], 2)

    def test_pin_ignored_inside_toolkit(self):
        self.pin(self.wrong_pin(), where=self.toolkit)
        self.assertEqual(self.run_cli(self.toolkit / "rustkit", strict=True)[0], 0)

    def test_flag_beats_env_zero(self):
        self.pin(self.wrong_pin())
        rc, _, _ = self.run_cli(self.wt, strict=True, env={**self.env, "D2R_RUST_TOOLKIT_STRICT": "0"})
        self.assertEqual(rc, 2)

    def test_relative_from_and_relative_env_var(self):
        self.pin(self.wrong_pin())
        rc, _, _ = self.run_cli("src", strict=True, cwd=str(self.mod / ".claude" / "worktrees" / "feat"))
        self.assertEqual(rc, 2)

        other = self.root / "elsewhere"
        make_toolkit(other)
        rel = os.path.relpath(other, self.mod)
        rc, out, err = self.run_cli(self.wt, env={**self.env, "D2R_RUST_TOOLKIT": rel}, cwd=str(self.mod))
        self.assertEqual(rc, 0, err)
        self.assertEqual(Path(out).resolve(), other.resolve())

    def test_no_pin_file_no_check(self):
        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 0, err)

    def test_match_full_and_prefix_with_comments(self):
        for text in (self.head + "\n", "# pinned\n\n" + self.head[:9].upper() + "\n"):
            self.pin(text)
            rc, _, err = self.run_cli(self.wt, strict=True)
            self.assertEqual(rc, 0, err)
            self.assertNotIn("pins", err)

    def test_mismatch_warns_by_default_and_fails_with_strict_or_env(self):
        self.pin(self.wrong_pin())
        rc, out, err = self.run_cli(self.wt)
        self.assertEqual(rc, 0, err)
        self.assertEqual(Path(out).resolve(), self.toolkit.resolve())
        self.assertIn("pins", err)

        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 2)
        self.assertIn("pins", err)

        rc, _, _ = self.run_cli(self.wt, env={**self.env, "D2R_RUST_TOOLKIT_STRICT": "1"})
        self.assertEqual(rc, 2)

    def test_malformed_pin_is_a_problem(self):
        self.pin("# only a comment\nnot-a-sha\n")
        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 2)
        self.assertIn("commit SHA", err)

    def test_nearest_pin_file_wins(self):
        self.pin(self.wrong_pin())
        self.pin(self.head + "\n", where=self.wt)
        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 0, err)

    def test_unreadable_head_is_a_problem(self):
        (self.toolkit / ".git").rename(self.toolkit / ".git-off")
        self.pin(self.head + "\n")
        if subprocess.run(["git", "-C", str(self.toolkit), "rev-parse", "HEAD"], capture_output=True).returncode == 0:
            self.skipTest("temp folder is inside a git repo")
        rc, _, err = self.run_cli(self.wt, strict=True)
        self.assertEqual(rc, 2)
        self.assertIn("could not be read", err)


class PythonApi(Layout):
    def test_api_raises(self):
        with self.assertRaises(tp.ToolkitNotFound):
            tp.find_toolkit_dir(self.root, env={})
        self.assertEqual(tp.find_toolkit_dir(self.wt, env={}), self.toolkit)

    def test_exit_codes(self):
        lone = self.root / "x"
        lone.mkdir()
        clean = {k: v for k, v in os.environ.items() if not k.startswith("D2R_RUST_TOOLKIT")}
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch("sys.stderr"):
            self.assertEqual(tp.main(["--from", str(lone)]), 1)


if __name__ == "__main__":
    unittest.main()
