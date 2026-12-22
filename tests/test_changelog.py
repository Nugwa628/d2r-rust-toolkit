"""Tests for release/changelog.py (run: python3 -m unittest tests/test_changelog.py)."""
from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from release import changelog as cl

STARTER = """# Changelog

All player-facing changes, newest first.

### Unreleased
"""

RELEASED = """# Changelog

### beta-1.0.2 (2026-12-21)

#### Fixes

- Fixed X11 VSync tearing (#58).

### beta-1.0.1 (2026-12-21)

- Fixed extended save loading (#41).
"""


class ChangelogFoldTests(unittest.TestCase):
    def test_fold_into_version_merges_existing_category_and_adds_new_one(self):
        frags = [
            "#### Fixes\n\n- Fixed Quick Cast skill flyout binding (#60).\n",
            "#### New\n\n- Added Global Chat commands (#61).\n",
            "- Updated launcher version to 1.1.0 (#62).\n",
        ]
        out = cl.fold(RELEASED, "beta-1.0.2", frags)
        notes = cl.notes_section(out, "beta-1.0.2")
        self.assertIn("- Fixed X11 VSync tearing (#58).\n- Fixed Quick Cast skill flyout binding (#60).", notes)
        self.assertIn("#### New\n\n- Added Global Chat commands (#61).", notes)
        self.assertIn("- Updated launcher version to 1.1.0 (#62).", notes)
        # Earlier version untouched
        self.assertIn("### beta-1.0.1 (2026-12-21)\n\n- Fixed extended save loading (#41).", out)

    def test_fold_falls_back_to_unreleased(self):
        out = cl.fold(STARTER, "beta-1.0.3", ["#### Maps\n\n- Improved Toraja doorway passability (#70).\n"])
        self.assertIn("### Unreleased", out)
        self.assertIn("#### Maps\n\n- Improved Toraja doorway passability (#70).", out)

    def test_fold_raises_when_neither_section_exists(self):
        with self.assertRaises(cl.ChangelogError):
            cl.fold("# Changelog\n\n### 0.1.0 (2026-01-01)\n\n- Init.\n", "0.2.0", ["- New.\n"])

    def test_fragment_files_ignores_readme_and_orders_sorted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "CHANGELOG.md").write_text(STARTER, encoding="utf-8")
            frag_dir = root / "changelog.d"
            frag_dir.mkdir()
            (frag_dir / "README.md").write_text("# ignored\n", encoding="utf-8")
            (frag_dir / "20-second.md").write_text("- Second (#20).\n", encoding="utf-8")
            (frag_dir / "10-first.md").write_text("- First (#10).\n", encoding="utf-8")

            files = cl.fragment_files(root)
            self.assertEqual([f.name for f in files], ["10-first.md", "20-second.md"])

            preview, listed = cl.pending(root, "beta-1.0.0")
            self.assertEqual(len(listed), 2)
            self.assertLess(preview.index("First (#10)"), preview.index("Second (#20)"))
            # pending() does not modify disk
            self.assertTrue((frag_dir / "10-first.md").exists())

            count = cl.fold_fragments(root, "beta-1.0.0")
            self.assertEqual(count, 2)
            self.assertFalse((frag_dir / "10-first.md").exists())
            self.assertFalse((frag_dir / "20-second.md").exists())
            self.assertTrue((frag_dir / "README.md").exists())
            self.assertIn("First (#10)", (root / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_rejects_unsafe_fragments_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(cl.ChangelogError):
                cl.check_fragments_path(root, "../outside", "CHANGELOG.md")
            with self.assertRaises(cl.ChangelogError):
                cl.check_fragments_path(root, ".", "CHANGELOG.md")
            with self.assertRaises(cl.ChangelogError):
                cl.check_fragments_path(root, "CHANGELOG.md", "CHANGELOG.md")

    def test_cli_fold_with_release_toml_and_v_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "NOTES.md").write_text("# Changelog\n\n### 1.2.0 (2026-12-22)\n", encoding="utf-8")
            (root / "release.toml").write_text(
                '[repos]\nchangelog = "NOTES.md"\nfragments = "changes.d"\n',
                encoding="utf-8",
            )
            (root / "changes.d").mkdir()
            (root / "changes.d" / "01-item.md").write_text("- Added item check (#1).\n", encoding="utf-8")

            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                rc = cl.main(["fold", "--root", str(root), "--version", "v1.2.0"])
            self.assertEqual(rc, 0, stderr.getvalue())
            self.assertIn("folded 1 fragments", stdout.getvalue())
            self.assertIn("Added item check (#1)", (root / "NOTES.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
