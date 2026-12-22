"""Verify scripted knowledge retrieval budgets and required evidence markers for benchmark tasks.

Adapted from Nugwa628/d2rAI-toolkit (MIT), stripping foreign git-history baselines.

Reads `docs/context-benchmark-tasks.json`, executes each task's scripted `rustkit.knowledge`
reads, asserts every required evidence marker is present without truncation (`next_line is None`),
and enforces the cumulative retrieval budget (`<= 2,000` tokens per task).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

if __package__:
    from .context_budget import ROOT, load_tokenizer
else:
    _ROOT = Path(__file__).resolve().parents[1]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from tools.context_budget import ROOT, load_tokenizer

SHARED = (
    "templates/agents/AGENTS.md",
    "templates/lane-prompt.md",
    ".agents/skills/d2r-rust-toolkit/SKILL.md",
)
TASKS_PATH = "docs/context-benchmark-tasks.json"
RETRIEVAL_TOKENS = 2000


def git_info(root: Path) -> tuple[str | None, bool | None]:
    try:
        head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], stderr=subprocess.DEVNULL).decode().strip()
        dirty = bool(subprocess.check_output(["git", "-C", str(root), "status", "--porcelain"], stderr=subprocess.DEVNULL))
        return head, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def count(encode, chunks) -> int:
    """Count tokens across separate simulated reads, excluding message framing."""
    return sum(len(encode(text.strip())) for text in chunks)


def skill_path(root: Path, skill: str) -> str:
    """Resolve a benchmark task's skill field to `.agents/skills/<name>/SKILL.md`."""
    candidates = [skill]
    if not skill.startswith("d2r-"):
        candidates.append(f"d2r-rust-{skill}")
        candidates.append(f"d2r-{skill}")
    for name in candidates:
        rel = f".agents/skills/{name}/SKILL.md"
        if (root / rel).is_file():
            return rel
    return f".agents/skills/{candidates[0]}/SKILL.md"


def current_reads(case: dict, index) -> list[str]:
    """Run scripted `rustkit.knowledge` reads and verify every required evidence marker."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from rustkit.knowledge import OUTPUT_BYTES, lookup, render

    output = []
    for read in case["reads"]:
        options = SimpleNamespace(
            lookup="get",
            document=read["document"],
            section=read["section"],
            start_line=read.get("start_line"),
            max_bytes=read.get("max_bytes", OUTPUT_BYTES),
            format="text",
        )
        hits = lookup(options, index)
        (hit,) = hits
        if hit["next_line"] is not None or not all(marker in hit["text"] for marker in read["evidence"]):
            raise ValueError(f"{case['id']}: incomplete evidence from {read['document']} / {read['section']}")
        output.append(render(hits, options.format))
    return output


def measure(
    encode,
    *,
    root: Path = ROOT,
    tasks_file: Path | None = None,
    max_retrieval_tokens: int = RETRIEVAL_TOKENS,
) -> list[dict]:
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from rustkit.knowledge import Index

    cases_path = tasks_file or (root / TASKS_PATH)
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    index = Index(root)
    rows = []
    for case in cases:
        skill = skill_path(root, case["skill"])
        files = (*SHARED, skill) if skill not in SHARED else SHARED
        retrieved = current_reads(case, index)
        retrieval_tokens = count(encode, retrieved)
        if retrieval_tokens > max_retrieval_tokens:
            raise ValueError(
                f"{case['id']}: {retrieval_tokens} retrieval tokens exceed the cumulative budget ({max_retrieval_tokens})"
            )
        current = [(root / path).read_text(encoding="utf-8") for path in files]
        front_door_tokens = count(encode, [case["prompt"], *current])
        consolidated_tokens = front_door_tokens + retrieval_tokens
        max_total = case.get("max_consolidated_tokens")
        if max_total is not None and consolidated_tokens > max_total:
            raise ValueError(
                f"{case['id']}: {consolidated_tokens} consolidated tokens exceed task cap ({max_total})"
            )
        rows.append(
            {
                "task": case["id"],
                "skill": skill,
                "reads": len(case["reads"]),
                "front_door_tokens": front_door_tokens,
                "cumulative_retrieval_tokens": retrieval_tokens,
                "consolidated_tokens": consolidated_tokens,
                "retrieval_budget": max_retrieval_tokens,
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: toolkit root)")
    parser.add_argument("--tasks", type=Path, default=None, help=f"task benchmark JSON (default: {TASKS_PATH})")
    parser.add_argument(
        "--max-retrieval-tokens",
        type=int,
        default=RETRIEVAL_TOKENS,
        help=f"cumulative retrieval token cap per task (default: {RETRIEVAL_TOKENS})",
    )
    parser.add_argument(
        "--allow-approx",
        action="store_true",
        help="use a deterministic stdlib estimator when tiktoken==0.12.0 is not installed",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        encode, label, is_approx = load_tokenizer(allow_approx=args.allow_approx)
        rows = measure(encode, root=root, tasks_file=args.tasks, max_retrieval_tokens=args.max_retrieval_tokens)
    except (ImportError, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f"context benchmark: {exc}", file=sys.stderr)
        return 2
    head, dirty = git_info(root)
    print(
        json.dumps(
            {
                "method": "scripted rustkit.knowledge reads; no agent execution",
                "tokenizer": label,
                "approximate": is_approx,
                "head": head,
                "working_tree_dirty": dirty,
                "retrieval_budget": args.max_retrieval_tokens,
                "tasks": rows,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
