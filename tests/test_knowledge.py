"""Unit tests for rustkit.knowledge (recursive knowledge/**/*.md + docs/*.md indexing and CLI)."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rustkit import knowledge
from rustkit.__main__ import main


class KnowledgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "knowledge" / "reference").mkdir(parents=True)
        (self.root / "docs").mkdir(parents=True)

        self.tables_md = self.root / "knowledge" / "tables.md"
        self.tables_md.write_text(
            "# D2R Tables\n"
            "Applies to: 5andr0 Rust stack [UPSTREAM]\n\n"
            "## Expansion Rows\n"
            "Rows with Expansion in column 0 are separators skipped by the loader.\n"
            "Every other row increments the record ID sequentially.\n\n"
            "## Long Section\n"
            + "\n".join(f"Line {i:02d}: deterministic table evidence payload for pagination testing." for i in range(1, 35))
            + "\n",
            encoding="utf-8",
        )

        self.nested_md = self.root / "knowledge" / "reference" / "cube.md"
        self.nested_md.write_text(
            "# Cube Reference\n"
            "Scope: d2-server cube opcodes [FORK]\n\n"
            "## Supported Opcodes\n"
            "d2-server supports cube ops 1..14, 27, and 28 in cube.rs.\n"
            "Custom ops outside that range require a Rust server extension.\n",
            encoding="utf-8",
        )

        self.docs_md = self.root / "docs" / "ai-workflow.md"
        self.docs_md.write_text(
            "# AI Workflow\n\n"
            "## Lane Verification\n"
            "Run rustkit preflight before editing and rustkit verify-lane before merge.\n"
            "Every lane must declare explicit literal allowed_paths without wildcards.\n",
            encoding="utf-8",
        )

    def cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["knowledge", *args, "--root", str(self.root)])
        return code, out.getvalue(), err.getvalue()

    def test_indexes_nested_knowledge_and_docs_for_search_and_get(self) -> None:
        # Search finds nested knowledge/reference/cube.md (fixes Audit 01 glob bug)
        code, out, err = self.cli("search", "cube opcodes 27 28")
        self.assertEqual(code, 0, err)
        hits = json.loads(out)["results"]
        self.assertTrue(any(h["source"] == "knowledge/reference/cube.md" for h in hits), hits)

        # Search ALSO finds docs/ai-workflow.md
        code, out, err = self.cli("search", "literal allowed_paths preflight")
        self.assertEqual(code, 0, err)
        hits = json.loads(out)["results"]
        self.assertTrue(any(h["source"] == "docs/ai-workflow.md" for h in hits), hits)

        # Get nested knowledge document with and without knowledge/ prefix
        for doc_arg in ("reference/cube", "knowledge/reference/cube", "reference/cube.md"):
            code, out, err = self.cli("get", doc_arg, "--section", "Supported Opcodes")
            self.assertEqual(code, 0, err)
            hit, = json.loads(out)["results"]
            self.assertEqual(hit["source"], "knowledge/reference/cube.md")
            self.assertEqual(hit["source_sha256"], hashlib.sha256(self.nested_md.read_bytes()).hexdigest())
            self.assertIn("Scope: d2-server cube opcodes [FORK]", hit["provenance"])
            self.assertIn("ops 1..14, 27, and 28", hit["text"])

        # Get docs document
        code, out, err = self.cli("get", "docs/ai-workflow", "--section", "lane-verification")
        self.assertEqual(code, 0, err)
        hit, = json.loads(out)["results"]
        self.assertEqual(hit["source"], "docs/ai-workflow.md")
        self.assertEqual(hit["provenance"], "# AI Workflow")

    def test_verbatim_lines_sha256_and_pagination(self) -> None:
        code, out, err = self.cli("get", "tables", "--section", "Long Section", "--max-bytes", "900")
        self.assertEqual(code, 0, err)
        self.assertLessEqual(len(out.encode("utf-8")), 900)
        hit, = json.loads(out)["results"]

        source_lines = self.tables_md.read_text(encoding="utf-8").splitlines()
        self.assertEqual(hit["text"], "\n".join(source_lines[hit["start_line"] - 1 : hit["end_line"]]))
        self.assertEqual(hit["source_sha256"], hashlib.sha256(self.tables_md.read_bytes()).hexdigest())
        self.assertEqual(hit["next_line"], hit["end_line"] + 1)

        # Resume pagination in text format
        code2, out2, err2 = self.cli(
            "get", "tables", "--section", "Long Section", "--format", "text", "--max-bytes", "700",
            "--start-line", str(hit["next_line"]),
        )
        self.assertEqual(code2, 0, err2)
        self.assertLessEqual(len(out2.encode("utf-8")), 700)
        self.assertIn(f"knowledge/tables.md#long-section:{hit['next_line']}-", out2)
        self.assertIn(hit["source_sha256"], out2)
        self.assertIn("Continue with --start-line", out2)

    def test_exit_codes_and_path_traversal_rejection(self) -> None:
        # Exit 1: no match
        self.assertEqual(self.cli("search", "xyznonexistenttoken123")[0], 1)
        # Exit 2: invalid document / traversal / ambiguous / tiny budget / bad start-line
        self.assertEqual(self.cli("get", "../AGENTS", "--section", "Rules")[0], 2)
        self.assertEqual(self.cli("get", "docs/../AGENTS", "--section", "Rules")[0], 2)
        self.assertEqual(self.cli("get", "/etc/passwd", "--section", "root")[0], 2)
        self.assertEqual(self.cli("get", "nonexistent", "--section", "Intro")[0], 2)
        self.assertEqual(self.cli("get", "tables", "--section", "Long Section", "--max-bytes", "20")[0], 2)
        self.assertEqual(self.cli("get", "tables", "--section", "Expansion Rows", "--start-line", "999")[0], 2)

    def test_fenced_headings_ignored_and_duplicate_slugs_disambiguated(self) -> None:
        sample = self.root / "knowledge" / "sample.md"
        sample.write_text("# Guide\n\n## Same\n~~~md\n## Inside Fence\n~~~\n```md\n## Also Fenced\n```\n## Same\n", encoding="utf-8")
        slugs = [s.slug for s in knowledge.sections(sample)]
        self.assertEqual(slugs, ["guide", "same", "same-1"])

    def test_address_subcommand_dropped(self) -> None:
        # Build-93847 address subcommand must not exist in rustkit knowledge
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            main(["knowledge", "address", "--symbol", "ClientFindUnit"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
