"""Repository context, skill budget, index coverage, and benchmark contract tests."""
from __future__ import annotations

import importlib.util
import json
import re
import unittest
from pathlib import Path

from rustkit import knowledge
from tools import context_benchmark, context_budget

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_SKILLS = (
    "d2r-rust-conventions",
    "d2r-rust-data",
    "d2r-rust-debug",
    "d2r-rust-mod-sdk",
    "d2r-rust-orchestrator",
    "d2r-rust-port-assets-ui",
    "d2r-rust-port-data-saves",
    "d2r-rust-port-gameplay",
    "d2r-rust-port-triage",
    "d2r-rust-realm-release",
    "d2r-rust-setup",
    "d2r-rust-testing",
    "d2r-rust-toolkit",
    "d2r-rust-upstream-pr",
)

EXPECTED_BENCHMARK_TASKS = (
    "mod-toml-double-opt-in",
    "wasm-fuel-and-confinement",
    "muted-linux-xvfb-run",
    "vsync-tearing-and-perf",
    "realm-multinode-and-release",
    "d2rloader-triage-ceilings",
    "save-migration-refusals",
    "feature-mod-traps",
    "drlg-and-golden-parity",
    "upstream-pr-compat-and-sync",
)


def _load_contract_tokenizer():
    """Use strict pinned tiktoken when installed; fall back to deterministic approx otherwise."""
    has_tiktoken = importlib.util.find_spec("tiktoken") is not None
    encode, _, _ = context_budget.load_tokenizer(allow_approx=not has_tiktoken)
    return encode


def _parse_skill(path: Path) -> tuple[str, str, str]:
    """Return (frontmatter_name, single_line_description, stripped_body) for a SKILL.md."""
    raw = path.read_text(encoding="utf-8")
    parts = raw.split("---", 2)
    if len(parts) < 3 or parts[0].strip():
        raise AssertionError(f"{path}: expected YAML frontmatter delimited by ---")
    metadata, body = parts[1], parts[2].strip()
    name_match = re.search(r"^name:\s*(.+?)\s*$", metadata, re.M)
    desc_match = re.search(r"^description:\s*(.+)$", metadata, re.M)
    if not name_match:
        raise AssertionError(f"{path}: missing frontmatter `name:` field")
    if not desc_match:
        raise AssertionError(f"{path}: missing single-line frontmatter `description:` field")
    desc_val = desc_match.group(1).strip()
    if desc_val in ("|", ">", "|-", ">-", "|+", ">+"):
        raise AssertionError(f"{path}: description must be a single line, not a YAML block scalar")
    return name_match.group(1), desc_val, body


class SkillContractTests(unittest.TestCase):
    def test_all_14_skills_frontmatter_budgets_and_links(self) -> None:
        skills_dir = ROOT / ".agents" / "skills"
        skill_paths = sorted(skills_dir.glob("*/SKILL.md"))
        found_names = tuple(p.parent.name for p in skill_paths)
        self.assertEqual(found_names, EXPECTED_SKILLS)
        self.assertEqual(len(skill_paths), 14)
        self.assertFalse(list(skills_dir.glob("*/reference.md")))

        encode = _load_contract_tokenizer()
        for path in skill_paths:
            dir_name = path.parent.name
            with self.subTest(skill=dir_name):
                fm_name, description, body = _parse_skill(path)
                self.assertEqual(fm_name, dir_name, f"{path}: frontmatter name must match directory name")
                self.assertNotIn("\n", description)

                desc_tokens = len(encode(description))
                self.assertLessEqual(
                    desc_tokens,
                    60,
                    f"{dir_name}: description is {desc_tokens} tokens (limit 60)",
                )

                body_limit = 500 if dir_name == context_budget.ROOT_SKILL else 550
                body_tokens = len(encode(body))
                self.assertLessEqual(
                    body_tokens,
                    body_limit,
                    f"{dir_name}: body is {body_tokens} tokens (limit {body_limit})",
                )

                raw = path.read_text(encoding="utf-8")
                self.assertNotRegex(raw, r"(?<![A-Za-z0-9_-])reference\.md\b")
                for link in re.findall(r"\]\(([^ )]+)\)", raw):
                    if link.startswith(("http://", "https://")):
                        continue
                    dest, _, slug = link.partition("#")
                    target = (path.parent / dest).resolve()
                    self.assertTrue(target.exists(), f"{dir_name}: broken link {link}")
                    if slug and target.suffix == ".md":
                        anchors = {s.slug for s in knowledge.sections(target)}
                        self.assertIn(slug, anchors, f"{dir_name}: missing anchor {link}")

    def test_zero_duplicate_sentences_between_skills_and_manuals(self) -> None:
        skill_docs = []
        skill_paths = set()
        for path in sorted((ROOT / ".agents" / "skills").glob("*/SKILL.md")):
            rel = path.relative_to(ROOT).as_posix()
            _, _, body = _parse_skill(path)
            skill_docs.append((rel, body))
            skill_paths.add(rel)

        manuals = [
            (path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8"))
            for directory in context_budget.MANUAL_DIRS
            if (ROOT / directory).is_dir()
            for path in sorted((ROOT / directory).rglob("*.md"))
        ]

        dups = context_budget.duplicates(skill_docs + manuals)
        skill_dups = {
            sentence: paths
            for sentence, paths in dups.items()
            if skill_paths.intersection(paths)
        }
        self.assertEqual(skill_dups, {}, f"Found duplicated >=10-word sentences involving skills: {skill_dups}")

    def test_duplicate_checker_normalizes_bullets_and_markdown(self) -> None:
        sentence = "Check the current branch and verify the lane manifest before editing any files."
        dups = context_budget.duplicates([
            ("a.md", f"- **{sentence}**"),
            ("b.md", f"1. {sentence.lower()}"),
        ])
        self.assertEqual(len(dups), 1)


class IndexCoverageContractTests(unittest.TestCase):
    def test_all_20_knowledge_files_indexed_in_knowledge_readme(self) -> None:
        knowledge_dir = ROOT / "knowledge"
        md_files = sorted(p.name for p in knowledge_dir.glob("*.md"))
        self.assertEqual(len(md_files), 20, f"Expected 20 flat knowledge/*.md files, found {len(md_files)}")
        self.assertFalse(
            [p for p in knowledge_dir.rglob("*.md") if p.parent != knowledge_dir],
            "All knowledge/*.md pages must sit flat in knowledge/",
        )

        index_text = (knowledge_dir / "README.md").read_text(encoding="utf-8")
        missing = [name for name in md_files if f"({name})" not in index_text and name not in index_text]
        self.assertEqual(missing, [], f"knowledge/README.md missing entries: {missing}")

    def test_all_docs_files_indexed_in_docs_readme(self) -> None:
        docs_dir = ROOT / "docs"
        md_files = sorted(p.name for p in docs_dir.glob("*.md") if p.name != "README.md")
        self.assertGreaterEqual(len(md_files), 8)

        index_text = (docs_dir / "README.md").read_text(encoding="utf-8")
        missing = [name for name in md_files if f"({name})" not in index_text]
        self.assertEqual(missing, [], f"docs/README.md missing links: {missing}")

    def test_root_readme_lists_all_skills_and_knowledge_files(self) -> None:
        readme_text = (ROOT / "README.md").read_text(encoding="utf-8")

        missing_skills = [name for name in EXPECTED_SKILLS if name not in readme_text]
        self.assertEqual(missing_skills, [], f"README.md missing skill names: {missing_skills}")

        knowledge_files = sorted(p.name for p in (ROOT / "knowledge").glob("*.md"))
        self.assertEqual(len(knowledge_files), 20)
        missing_knowledge = [
            name for name in knowledge_files if f"knowledge/{name}" not in readme_text
        ]
        self.assertEqual(missing_knowledge, [], f"README.md missing knowledge pages: {missing_knowledge}")


class BenchmarkAndPluginContractTests(unittest.TestCase):
    def test_context_benchmark_suite_passes_within_budget(self) -> None:
        tasks_path = ROOT / context_benchmark.TASKS_PATH
        self.assertTrue(tasks_path.is_file(), f"Missing {tasks_path}")
        cases = json.loads(tasks_path.read_text(encoding="utf-8"))
        self.assertEqual(tuple(case["id"] for case in cases), EXPECTED_BENCHMARK_TASKS)
        self.assertEqual(sum(1 for case in cases if case.get("track") == "A"), 5)
        self.assertEqual(sum(1 for case in cases if case.get("track") == "B"), 5)

        encode = _load_contract_tokenizer()
        rows = context_benchmark.measure(encode, root=ROOT, tasks_file=tasks_path)
        self.assertEqual(len(rows), 10)
        for row in rows:
            with self.subTest(task=row["task"]):
                self.assertLessEqual(row["cumulative_retrieval_tokens"], context_benchmark.RETRIEVAL_TOKENS)
                self.assertTrue((ROOT / row["skill"]).is_file())

    def test_claude_plugin_manifests_valid_and_point_to_agents_skills(self) -> None:
        plugin_path = ROOT / ".claude-plugin" / "plugin.json"
        marketplace_path = ROOT / ".claude-plugin" / "marketplace.json"

        plugin = json.loads(plugin_path.read_text(encoding="utf-8"))
        self.assertEqual(plugin.get("name"), "d2r-rust-toolkit")
        skills_entries = plugin.get("skills")
        self.assertIsInstance(skills_entries, list)
        self.assertIn("./.agents/skills/", skills_entries)
        for rel in skills_entries:
            self.assertTrue((ROOT / rel).is_dir(), f"plugin.json skills path does not exist: {rel}")

        marketplace = json.loads(marketplace_path.read_text(encoding="utf-8"))
        plugins = marketplace.get("plugins")
        self.assertIsInstance(plugins, list)
        matching = [entry for entry in plugins if entry.get("name") == "d2r-rust-toolkit"]
        self.assertEqual(len(matching), 1, "marketplace.json must register d2r-rust-toolkit")
        source_dir = (ROOT / matching[0]["source"]).resolve()
        self.assertEqual(source_dir, ROOT.resolve())
        self.assertTrue((source_dir / ".agents" / "skills").is_dir())


if __name__ == "__main__":
    unittest.main()
