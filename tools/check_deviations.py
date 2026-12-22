"""Check a deviation list: each "### Name (n)" heading's n matches the rows of the table under it.

Adapted from Nugwa628/d2rAI-toolkit (MIT).

A mod port keeps a markdown ledger of the ways the port differs from its source mod. Each section heading states
its count, and a count that drifts from its table is an edit that lost a row. Run it before a commit:

    python3 tools/check_deviations.py [docs/deviations.md | docs/deviations]

The list is a file or a folder of section files: a folder's `*.md` files read as one file, joined in sorted file-name
order, except `README.md`, the folder's index (`list_text(path)`). Exit 0 when every counted heading matches, 1 with
one line per mismatch, 2 when the path is missing or has no counted heading. `heading_counts(text)` is the parser
(rows exclude the header and the separator).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path


def list_text(path: Path) -> str:
    """The file's text, or a folder's sections joined (module docstring)."""
    if not path.is_dir():
        return path.read_text(encoding="utf-8")
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted(path.glob("*.md"), key=lambda f: f.name)
                     if f.name != "README.md")


def heading_counts(text: str) -> list[tuple[str, int, int]]:
    """(heading, stated count, table rows) for each counted heading."""
    out, current = [], None
    for line in text.splitlines():
        if line.startswith("#"):
            m = re.fullmatch(r"#+ (.*) \((\d+)\)", line.strip())
            current = [m.group(1), int(m.group(2)), -2] if m else None
            if current:
                out.append(current)
        elif current and line.startswith("|"):
            current[2] += 1
    return [(h, n, max(rows, 0)) for h, n, rows in out]


def mismatches(text: str) -> list[str]:
    """One line per heading whose stated count is not its row count."""
    return [f"{h} ({n}) has {rows} rows" for h, n, rows in heading_counts(text) if n != rows]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if any(a in ("-h", "--help") for a in args):
        print("usage: check_deviations.py [PATH]\n\nCheck '### Name (n)' table row counts in a Markdown file or folder (default: docs/deviations.md).")
        return 0
    path = Path(args[0] if args else "docs/deviations.md")
    if not path.exists():
        print(f"check_deviations: no such file or folder: {path}", file=sys.stderr)
        return 2
    text = list_text(path)
    if not heading_counts(text):
        print(f"check_deviations: {path} has no counted heading ('### Name (n)')", file=sys.stderr)
        return 2
    bad = mismatches(text)
    for line in bad:
        print(f"{path}: {line}")
    if not bad:
        print(f"check_deviations: OK, {len(heading_counts(text))} heading(s) in {path}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
