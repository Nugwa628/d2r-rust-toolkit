"""Tests for tools/check_deviations.py (run: python3 -m unittest tests/test_check_deviations.py)."""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_deviations as cd  # noqa: E402

GOOD = "## A\n### Cut (2)\n\n| h |\n|---|\n| a |\n| b |\n### Not yet (1)\n| h |\n|---|\n| c |\n"


def run(text: str | None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        path = Path(tmp) / "deviations.md"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        code = cd.main([str(path)])
    return code, out.getvalue(), err.getvalue()


class DeviationCountTests(unittest.TestCase):
    def test_parser(self):
        doc = "## A\n### Cut (2)\n\n| h |\n|---|\n| a |\n| b |\n### Not yet (1)\n| h |\n|---|\n"
        self.assertEqual(cd.heading_counts(doc), [("Cut", 2, 2), ("Not yet", 1, 0)])

    def test_headings_that_match_pass(self):
        code, out, _ = run(GOOD)
        self.assertEqual(code, 0)
        self.assertIn("OK, 2 heading(s)", out)

    def test_a_drifted_count_fails_naming_the_heading(self):
        code, out, _ = run(GOOD.replace("Cut (2)", "Cut (3)"))
        self.assertEqual(code, 1)
        self.assertIn("Cut (3) has 2 rows", out)

    def test_missing_file_or_no_counted_heading(self):
        self.assertEqual(run(None)[0], 2)
        self.assertEqual(run("## Nothing counted\n")[0], 2)


class DeviationFolderTests(unittest.TestCase):
    """A folder of section files checks identically to a single file; README.md (index) is skipped."""

    def main_call(self, path: Path) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cd.main([str(path)])
        return code, out.getvalue().replace(str(path), "<list>")

    def test_folder_and_file_give_the_same_result(self):
        sec1 = "## Gameplay\n### Kept (2)\n| item |\n|---|\n| x |\n| y |\n"
        sec2 = "## UI\n### Not yet (1)\n| item |\n|---|\n| z |\n"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder = base / "deviations"
            folder.mkdir()
            (folder / "README.md").write_text("### Ignored (99)\n| h |\n|---|\n", encoding="utf-8")
            (folder / "01-gameplay.md").write_text(sec1, encoding="utf-8")
            (folder / "02-ui.md").write_text(sec2, encoding="utf-8")
            single = base / "single.md"
            single.write_text(sec1 + "\n" + sec2, encoding="utf-8")

            self.assertEqual(self.main_call(folder), self.main_call(single))
            self.assertEqual(self.main_call(single), (0, "check_deviations: OK, 2 heading(s) in <list>\n"))
            self.assertEqual(cd.list_text(folder), cd.list_text(single))

    def test_a_drifted_section_fails_and_a_missing_folder_is_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "deviations"
            folder.mkdir()
            (folder / "01-a.md").write_text("### Not yet (2)\n| h |\n|---|\n| one |\n", encoding="utf-8")
            self.assertEqual(self.main_call(folder), (1, "<list>: Not yet (2) has 1 rows\n"))
            self.assertEqual(self.main_call(folder / "nowhere")[0], 2)


if __name__ == "__main__":
    unittest.main()
