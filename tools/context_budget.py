"""Check the context loaded by default, with an explicit tokenizer and exception list.

Adapted from Nugwa628/d2rAI-toolkit (MIT).

Uses `tiktoken` (`o200k_base`, pinned to 0.12.0 in CI) by default. When running locally without
`tiktoken` installed, pass `--allow-approx` to use a deterministic stdlib BPE-like estimator.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
ENCODING = "o200k_base"
TOKENIZER_VERSION = "0.12.0"
ROOT_SKILL = "d2r-rust-toolkit"
MANUAL_DIRS = ("knowledge", "docs")
TEMPLATE_BUDGETS = {
    "templates/agents/AGENTS.md": 500,
    "templates/lane-prompt.md": 350,
    "templates/orchestrator-prompt.md": 600,
    "templates/handoff.md": 600,
    "templates/reviewer-prompt.md": 300,
}

_APPROX_TOKEN_RE = re.compile(
    r"[A-Za-z]+(?:['’][A-Za-z]+)?"
    r"|[0-9]{1,3}"
    r"|[^\sA-Za-z0-9]"
    r"|\n+"
)


def approx_encode(text: str) -> list[str]:
    """Deterministic stdlib BPE-like word/punct token estimator for local runs without tiktoken."""
    tokens: list[str] = []
    for piece in _APPROX_TOKEN_RE.findall(text):
        if piece.isalpha() and len(piece) > 8:
            for i in range(0, len(piece), 4):
                tokens.append(piece[i : i + 4])
        else:
            tokens.append(piece)
    return tokens


def load_tokenizer(allow_approx: bool = False) -> tuple[Callable[[str], list], str, bool]:
    """Return (encode_fn, label, is_approx)."""
    try:
        import tiktoken
    except ImportError:
        if allow_approx:
            return approx_encode, "approx-stdlib (install tiktoken==0.12.0 for CI parity)", True
        raise ImportError(
            f"tiktoken=={TOKENIZER_VERSION} is required (install it for CI parity, or pass --allow-approx locally)"
        )
    if tiktoken.__version__ != TOKENIZER_VERSION:
        if allow_approx:
            return (
                tiktoken.get_encoding(ENCODING).encode_ordinary,
                f"tiktoken {tiktoken.__version__} / {ENCODING} (non-pinned; CI uses {TOKENIZER_VERSION})",
                True,
            )
        raise ValueError(f"install tiktoken=={TOKENIZER_VERSION} for comparable counts")
    return tiktoken.get_encoding(ENCODING).encode_ordinary, f"{ENCODING} (tiktoken {TOKENIZER_VERSION})", False


def tokenizer(allow_approx: bool = False) -> Callable[[str], list]:
    encode, _, _ = load_tokenizer(allow_approx=allow_approx)
    return encode


def surfaces(root: Path):
    for path in sorted(root.glob(".agents/skills/*/SKILL.md")):
        name = path.relative_to(root).as_posix()
        parts = path.read_text(encoding="utf-8").split("---", 2)
        if len(parts) < 3:
            raise ValueError(f"{name}: expected YAML frontmatter delimited by ---")
        empty, metadata, body = parts
        if empty.strip() or not (match := re.search(r"^description: (.+)$", metadata, re.M)):
            raise ValueError(f"{name}: expected a single-line description in frontmatter")
        yield name + ":description", match[1], 60
        yield name, body.strip(), 500 if path.parent.name == ROOT_SKILL else 550
    for name, limit in TEMPLATE_BUDGETS.items():
        yield name, (root / name).read_text(encoding="utf-8").strip(), limit


def duplicates(documents):
    """Find substantial verbatim sentences (>=10 words) after case, spacing and Markdown normalization."""
    by_sentence = defaultdict(set)
    for path, text in documents:
        if path.endswith(":description"):
            continue
        unwrapped = re.sub(r"\n[ \t]+", " ", text)
        for line in unwrapped.splitlines():
            if line.lstrip().startswith(("#", "|", ">", "<")):
                continue
            line = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line)
            for sentence in re.split(r"(?<=[.!?])\s+", line):
                normalized = " ".join(re.findall(r"[\w]+", sentence.casefold()))
                if len(normalized.split()) >= 10:
                    by_sentence[normalized].add(path)
    return {sentence: sorted(paths) for sentence, paths in sorted(by_sentence.items()) if len(paths) > 1}


def audit(root: Path, encode, exceptions: dict):
    rows, problems = [], []
    docs = list(surfaces(root))
    active = set()
    for name, text, budget in docs:
        tokens = len(encode(text))
        override = exceptions.get(name, {})
        limit = override.get("limit", budget)
        if override:
            active.add(name)
            if not str(override.get("reason", "")).strip() or limit <= budget or tokens <= budget:
                problems.append(f"{name}: invalid or stale budget exception")
        if tokens > limit:
            problems.append(f"{name}: {tokens} exceeds {limit} tokens")
        rows.append({"path": name, "tokens": tokens, "limit": limit})
    problems.extend(f"unknown budget exception: {name}" for name in sorted(exceptions.keys() - active))
    front_door = {name for name, _, _ in docs}
    manuals = [
        (path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"))
        for directory in MANUAL_DIRS
        if (root / directory).is_dir()
        for path in sorted((root / directory).rglob("*.md"))
    ]
    inputs = [(name, content) for name, content, _ in docs] + manuals
    for sentence, paths in duplicates(inputs).items():
        if front_door.intersection(paths):
            problems.append(f"duplicate instruction ({', '.join(paths)}): {sentence}")
    return rows, problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT, help="repository root (default: toolkit root)")
    ap.add_argument(
        "--allow-approx",
        action="store_true",
        help="use a deterministic stdlib estimator when tiktoken==0.12.0 is not installed",
    )
    args = ap.parse_args(argv)
    root = args.root.resolve()
    try:
        encode, label, is_approx = load_tokenizer(allow_approx=args.allow_approx)
        exceptions = json.loads((root / "docs/context-budget-exceptions.json").read_text(encoding="utf-8"))
        rows, problems = audit(root, encode, exceptions)
    except (OSError, ValueError, ImportError) as exc:
        print(f"context budget: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"encoding": label, "approximate": is_approx, "surfaces": rows, "problems": problems}, indent=2))
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
