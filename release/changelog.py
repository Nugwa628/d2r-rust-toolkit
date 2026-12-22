#!/usr/bin/env python3
"""Changelog fragments: each PR adds a small file under changelog.d/ instead of editing CHANGELOG.md.

Adapted from Nugwa628/d2rAI-toolkit (MIT).

Standard library only (Python 3.9+; uses stdlib ``tomllib`` on 3.11+ when reading an optional ``release.toml``).
Importable as a library (``release.changelog``) or runnable as a CLI:

    python3 release/changelog.py fold --root . --version beta-1.0.2
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    tomllib = None  # type: ignore[assignment]

FRAGMENTS_DIR = "changelog.d"
CHANGELOG = "CHANGELOG.md"
DEFAULT_CONFIG_NAME = "release.toml"


class ChangelogError(Exception):
    """Raised when changelog folding or configuration validation fails."""


def fold(changelog: str, version: str, fragments: list[str]) -> str:
    """Return *changelog* with each fragment's bullet lines folded into `### <version> (<date>)` (else `### Unreleased`).

    A fragment may open with a `#### <Category>` line: its bullets join that heading's bullets in the section,
    or start a new heading at the end of the section. Fragments fold in the order given.
    """
    m = None
    for head in (rf"{re.escape(version)} \(.*?\)", "Unreleased"):  # the version's own section wins over Unreleased
        m = re.search(rf"^### {head}[ \t]*\n(.*?)(?=^### |\Z)", changelog, re.M | re.S)
        if m:
            break
    if not m:
        raise ChangelogError(f"{CHANGELOG} has no '### Unreleased' or '### {version} (<date>)' section")
    body = m.group(1)
    for text in fragments:
        lines = [ln for ln in text.strip().splitlines() if ln.strip()]
        head = lines.pop(0) if lines and lines[0].startswith("#### ") else None
        if not lines:
            continue
        add = "\n".join(lines)
        if head is None:
            body = body.rstrip("\n") + "\n" + add + "\n\n"
            continue
        h = re.search(rf"^{re.escape(head)}[ \t]*\n(.*?)(?=^#### |\Z)", body, re.M | re.S)
        if h:
            body = body[: h.start(1)] + h.group(1).rstrip("\n") + "\n" + add + "\n\n" + body[h.end(1) :]
        else:
            body = body.rstrip("\n") + f"\n\n{head}\n\n{add}\n\n"
    return changelog[: m.start(1)] + body.rstrip("\n") + "\n\n" + changelog[m.end(1) :]


def check_fragments_path(root: Path, fragments_dir: str, changelog: str) -> None:
    """Reject unsafe fragments directories (escaping *root*, pointing at *root*, or matching *changelog*)."""
    root_res = Path(root).resolve()
    frag_p = Path(fragments_dir)
    if frag_p.is_absolute():
        raise ChangelogError(f"fragments directory must be relative to project root: {fragments_dir!r}")
    frag_res = (root_res / frag_p).resolve()
    try:
        frag_res.relative_to(root_res)
    except ValueError as exc:
        raise ChangelogError(f"fragments directory escapes project root: {fragments_dir!r}") from exc
    if frag_res == root_res:
        raise ChangelogError("fragments directory must not be the project root itself")
    log_res = (root_res / changelog).resolve()
    if frag_res == log_res:
        raise ChangelogError("fragments directory must not equal the changelog file")


def fragment_files(root: Path, fragments_dir: str = FRAGMENTS_DIR, changelog: str = CHANGELOG) -> list[Path]:
    """Return pending fragment files in sorted filename order (ignoring README.md and the changelog itself)."""
    frag_path = Path(root) / fragments_dir
    if not frag_path.is_dir():
        return []
    log = (Path(root) / changelog).resolve()
    return sorted(
        p for p in frag_path.glob("*.md") if p.name.lower() != "readme.md" and p.resolve() != log
    )


def pending(
    root: Path,
    version: str,
    changelog: str = CHANGELOG,
    fragments_dir: str = FRAGMENTS_DIR,
) -> tuple[str, list[Path]]:
    """Return `(folded_changelog_text, fragment_files)` without modifying anything on disk."""
    check_fragments_path(root, fragments_dir, changelog)
    files = fragment_files(root, fragments_dir, changelog)
    try:
        text = (Path(root) / changelog).read_text("utf-8")
    except OSError as exc:
        raise ChangelogError(f"cannot read the changelog: {exc}") from exc
    return (fold(text, version, [f.read_text("utf-8") for f in files]) if files else text), files


def fold_fragments(
    root: Path,
    version: str,
    changelog: str = CHANGELOG,
    fragments_dir: str = FRAGMENTS_DIR,
) -> int:
    """Fold pending fragments into the changelog and delete them; return how many fragments were folded."""
    text, files = pending(root, version, changelog, fragments_dir)
    if files:
        (Path(root) / changelog).write_text(text, "utf-8", newline="\n")
        for f in files:
            f.unlink()
    return len(files)


def notes_section(changelog: str, version: str) -> str:
    """Return the body of the changelog's `### <version> (<date>)` section."""
    m = re.search(rf"^### {re.escape(version)} \(.*?\)[ \t]*\n(.*?)(?=^### |\Z)", changelog, re.M | re.S)
    if not m:
        raise ChangelogError(f"{CHANGELOG} has no '### {version} (<date>)' section")
    return m.group(1).strip()


def _load_release_repos_config(config_path: Path) -> dict[str, str]:
    defaults = {"changelog": CHANGELOG, "fragments": FRAGMENTS_DIR}
    if not config_path.is_file():
        return defaults
    if tomllib is None:
        raise ChangelogError("Python 3.11+ (stdlib tomllib) is required to read release.toml")
    try:
        data = tomllib.loads(config_path.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise ChangelogError(f"cannot parse {config_path}: {exc}") from exc
    repos = data.get("repos", {})
    if not isinstance(repos, dict):
        raise ChangelogError(f"{config_path}: [repos] must be a table")
    out = dict(defaults)
    for key in ("changelog", "fragments"):
        if key in repos:
            if not isinstance(repos[key], str) or not repos[key].strip():
                raise ChangelogError(f"{config_path}: repos.{key} must be a non-empty string")
            out[key] = repos[key]
    return out


def main(argv: list[str] | None = None) -> int:
    """Fold changelog.d/ fragments into CHANGELOG.md and delete them."""
    ap = argparse.ArgumentParser(description="Fold changelog.d/ fragments into CHANGELOG.md.")
    ap.add_argument("command", choices=["fold"])
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="project folder (default: current folder)")
    ap.add_argument("--version", required=True, help="release version heading to fold into")
    ap.add_argument("--changelog", help=f"changelog path relative to --root (default: {CHANGELOG})")
    ap.add_argument("--fragments", help=f"fragments dir relative to --root (default: {FRAGMENTS_DIR})")
    ap.add_argument("--config", type=Path, help=f"optional {DEFAULT_CONFIG_NAME} path")
    args = ap.parse_args(argv)

    config_path = args.config or (args.root / DEFAULT_CONFIG_NAME)
    try:
        if args.config and not config_path.is_file():
            raise ChangelogError(f"config file not found: {config_path}")
        repos = _load_release_repos_config(config_path) if config_path.is_file() else {
            "changelog": CHANGELOG,
            "fragments": FRAGMENTS_DIR,
        }
        changelog = repos["changelog"] if args.changelog is None else args.changelog
        fragments = repos["fragments"] if args.fragments is None else args.fragments
        version = args.version[1:] if args.version.startswith("v") and args.version[1:2].isdigit() else args.version
        n = fold_fragments(args.root, version, changelog, fragments)
    except ChangelogError as exc:
        print(f"changelog: {exc}", file=sys.stderr)
        return 1
    print(f"changelog: folded {n} fragments from {fragments}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
