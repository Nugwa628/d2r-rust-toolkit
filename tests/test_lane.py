"""Unit tests for rustkit.lane (preflight & verify-lane without D2RLoader slot coupling)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rustkit import knowledge, lane
from rustkit.__main__ import main


class LaneTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "mod"
        self.toolkit = self.tmp / "d2r-rust-toolkit"
        empty_hooks = self.tmp / "empty-hooks"
        empty_hooks.mkdir()
        for repo in (self.root, self.toolkit):
            repo.mkdir()
            self.git(repo, "init", "-q", "-b", "main")
            self.git(repo, "config", "core.hooksPath", str(empty_hooks))
            self.git(repo, "config", "user.name", "Test Fixture")
            self.git(repo, "config", "user.email", "fixture@users.noreply.github.com")
            self.git(repo, "commit", "-q", "--allow-empty", "-m", "initial")

        # Minimal fake toolkit marker and stub check_public.py scanner
        (self.toolkit / "rustkit").mkdir()
        (self.toolkit / "rustkit" / "__init__.py").write_text("", encoding="utf-8")
        self.scanner = self.toolkit / "tools" / "check_public.py"
        self.scanner.parent.mkdir()
        self.scanner.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
        self.git(self.toolkit, "add", ".")
        self.git(self.toolkit, "commit", "-qm", "toolkit setup")

        (self.root / "toolkit.version").write_text(lane.git(self.toolkit, "rev-parse", "HEAD") + "\n", encoding="utf-8")
        (self.root / ".d2r-project.toml").write_text('[project]\nrepo = "example/mod"\n', encoding="utf-8")
        (self.root / "allowed.txt").write_text("old\n", encoding="utf-8")
        (self.root / "outside.txt").write_text("outside\n", encoding="utf-8")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-qm", "project")
        self.git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.git(self.root, "switch", "-qc", "ticket/42-example")

        self.manifest = self.tmp / "manifest.json"
        self.evidence = self.tmp / "evidence.json"
        self.pr = self.tmp / "pr.json"
        self.manifest.write_text(
            json.dumps(
                {
                    "issue": 42,
                    "allowed_paths": ["allowed.txt", "changelog.d/"],
                    "player_visible": True,
                    "required_checks": ["unit-tests"],
                }
            ),
            encoding="utf-8",
        )

    @staticmethod
    def git(root: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    def problems(self, command: str) -> list[str]:
        args = argparse.Namespace(
            cmd=command,
            issue=42,
            manifest=self.manifest,
            evidence=self.evidence,
            pr=self.pr,
        )
        with (
            patch.object(lane, "TOOLKIT", self.toolkit),
            patch.object(lane, "find_toolkit_dir", return_value=self.toolkit),
        ):
            return lane.inspect(self.root, args)

    def test_preflight_scope_pin_branch_and_wildcard_rejection(self) -> None:
        self.assertEqual(self.problems("preflight"), [])

        # Out-of-scope staged (even if unstaged matches base) and untracked
        (self.root / "outside.txt").write_text("staged\n", encoding="utf-8")
        self.git(self.root, "add", "outside.txt")
        (self.root / "outside.txt").write_text("outside\n", encoding="utf-8")
        (self.root / "untracked.txt").write_text("new\n", encoding="utf-8")
        self.assertEqual(
            self.problems("preflight"),
            ["outside scope: outside.txt", "outside scope: untracked.txt"],
        )

        # Pin mismatch
        (self.root / "toolkit.version").write_text("0000000\n", encoding="utf-8")
        self.assertTrue(any("pins" in issue for issue in self.problems("preflight")))

        # Wildcard allowed_paths rejected
        self.manifest.write_text(
            json.dumps(
                {
                    "issue": 42,
                    "allowed_paths": ["patches/*.json"],
                    "player_visible": False,
                    "required_checks": ["unit-tests"],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "invalid scope path"):
            self.problems("preflight")

    def test_verify_lane_enforces_clean_fragment_evidence_pr_and_privacy(self) -> None:
        (self.root / "allowed.txt").write_text("new\n", encoding="utf-8")
        self.git(self.root, "commit", "-qam", "lane change")
        self.evidence.write_text('{"head": "old", "checks": {"unit-tests": {"status": "skipped"}}}', encoding="utf-8")
        self.pr.write_text('{"headRefOid": "old", "body": "Closes #420"}', encoding="utf-8")

        problems = self.problems("verify-lane")
        for expected in ("changelog.d", "current commit", "passed acceptance evidence", "PR must be open", "PR body must open"):
            self.assertTrue(any(expected in p for p in problems), problems)

        # Add valid changelog fragment, final-head evidence, and matching PR
        fragment = self.root / "changelog.d" / "42.md"
        fragment.parent.mkdir()
        fragment.write_text("- Updated example.\n", encoding="utf-8")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-qm", "add changelog fragment")
        head = lane.git(self.root, "rev-parse", "HEAD")

        self.evidence.write_text(
            json.dumps({"head": head, "checks": {"unit-tests": {"status": "passed", "evidence": "ok"}}}),
            encoding="utf-8",
        )
        self.pr.write_text(
            json.dumps(
                {
                    "headRefOid": head,
                    "headRefName": "ticket/42-example",
                    "baseRefName": "main",
                    "state": "OPEN",
                    "repository": "example/mod",
                    "body": "Closes #42\n\nSummary.",
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(self.problems("verify-lane"), [])

        # Failing privacy scan reports error
        self.scanner.write_text("import sys\n# trigger failure\nsys.exit(1)\n", encoding="utf-8")
        self.git(self.toolkit, "add", "tools/check_public.py")
        self.git(self.toolkit, "commit", "-qm", "failing scanner")
        (self.root / "toolkit.version").write_text(lane.git(self.toolkit, "rev-parse", "HEAD") + "\n", encoding="utf-8")
        self.manifest.write_text(
            json.dumps(
                {
                    "issue": 42,
                    "allowed_paths": ["allowed.txt", "changelog.d/", "toolkit.version"],
                    "player_visible": True,
                    "required_checks": ["unit-tests"],
                }
            ),
            encoding="utf-8",
        )
        self.git(self.root, "add", "toolkit.version")
        self.git(self.root, "commit", "-qm", "bump pin")
        head2 = lane.git(self.root, "rev-parse", "HEAD")
        self.evidence.write_text(
            json.dumps({"head": head2, "checks": {"unit-tests": {"status": "passed", "evidence": "ok"}}}),
            encoding="utf-8",
        )
        self.pr.write_text(
            json.dumps(
                {
                    "headRefOid": head2,
                    "headRefName": "ticket/42-example",
                    "baseRefName": "main",
                    "state": "OPEN",
                    "repository": "example/mod",
                    "body": "Part of #42\n\nSummary.",
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(self.problems("verify-lane"), ["privacy scan failed"])

    def test_no_d2rloader_slot_flags_and_shadow_safe_import(self) -> None:
        # --slot is decoupled and must not be accepted
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            main(["preflight", "--issue", "42", "--manifest", str(self.manifest), "--slot", "2"])
        self.assertEqual(ctx.exception.code, 2)

        # Importing rustkit beside a mod's own tools/ package works cleanly
        with tempfile.TemporaryDirectory() as cwd:
            (Path(cwd) / "tools").mkdir()
            (Path(cwd) / "tools" / "__init__.py").write_text("", encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": str(knowledge.ROOT)}
            res = subprocess.run([sys.executable, "-m", "rustkit", "-h"], cwd=cwd, env=env, capture_output=True)
            self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
