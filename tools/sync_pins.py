#!/usr/bin/env python3
"""Synchronize Cargo.toml git dependency pins across sibling Rust-stack repositories.

MIT License — genericized for d2r-rust-toolkit.

Two-pass pin sync workflow:
  1. Pass 1: After committing and pushing changes in ``d2-proto``, run ``sync_pins.py --apply``
     to update ``d2-proto`` pins across ``d2-server``, ``d2r-engine``, and ``d2r-client``.
     Commit and push ``d2r-engine`` so its HEAD commit includes the new ``d2-proto`` pin.
  2. Pass 2: Rerun ``sync_pins.py --apply`` so ``d2r-client`` (and any other consumers) pick up
     the new ``d2r-engine`` HEAD revision.
  3. Refresh standalone ``Cargo.lock`` files without sibling ``.cargo/config.toml`` patches.

This script never runs ``git commit`` or ``git push``.
Exit codes: 0 clean (or applied), 1 stale pins detected under ``--check``, 2 usage/IO/TOML error.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

DEFAULT_UPSTREAM_REPOS = ("d2-proto", "d2r-engine")
DEFAULT_CONSUMERS = ("d2-server", "d2r-engine", "d2r-client")
DEFAULT_SOURCE_BASES = ("https://github.com/5andr0",)


class SyncError(Exception):
    pass


def _require_tomllib() -> Any:
    if tomllib is None:
        raise SyncError("TOML parsing requires Python 3.11+ (stdlib tomllib) or tomli")
    return tomllib


def git(repo: Path, *args: str) -> str:
    try:
        res = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise SyncError(f"cannot run git in {repo}: {exc}") from exc
    if res.returncode != 0:
        raise SyncError(f"git {' '.join(args)} failed in {repo}: {res.stderr.strip()}")
    return res.stdout.strip()


def dependencies(table: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for key, value in table.items():
        if not isinstance(value, dict):
            continue
        if key in ("dependencies", "dev-dependencies", "build-dependencies"):
            yield from (spec for spec in value.values() if isinstance(spec, dict))
        elif key == "target":
            for target in value.values():
                if isinstance(target, dict):
                    yield from dependencies(target)
        elif key == "workspace":
            yield from dependencies(value)


def _norm_base(url: str) -> str:
    return url.rstrip("/")


def rewrite(
    text: str,
    pins: dict[str, str],
    remote_url_base: str | None,
    source_url_bases: Iterable[str] = DEFAULT_SOURCE_BASES,
    *,
    match_any_source: bool = False,
) -> str:
    """Rewrite matching git dependency ``rev`` (and ``git`` URL if ``remote_url_base`` is set)."""
    tl = _require_tomllib()
    expected = tl.loads(text)
    allowed_sources = {_norm_base(s) for s in source_url_bases if s}
    target_base = _norm_base(remote_url_base) if remote_url_base else None
    if target_base:
        allowed_sources.add(target_base)

    changes: dict[str, dict[str, Any]] = {}
    for spec in dependencies(expected):
        url = spec.get("git", "")
        if not isinstance(url, str) or not url:
            continue
        source, _, name = url.removesuffix(".git").rpartition("/")
        if name not in pins:
            continue
        if not match_any_source and _norm_base(source) not in allowed_sources:
            continue
        if not isinstance(spec.get("rev"), str):
            raise ValueError(f"missing revision for {url}")
        new_git = f"{target_base}/{name}.git" if target_base else url
        spec.update(git=new_git, rev=pins[name])
        changes[url] = dict(spec)

    if not changes:
        return text

    def replace(match: re.Match[str]) -> str:
        line = match[0]
        spec = next(iter(tl.loads(line).values()))
        target = changes.get(spec.get("git"))
        if not target:
            return line
        for field in ("git", "rev"):
            line = re.sub(
                rf"""(\b{field}\s*=\s*["'])[^"']+(["'])""",
                lambda m, fld=field, tgt=target: m[1] + tgt[fld] + m[2],
                line,
                count=1,
            )
        return line

    lines = text.splitlines(keepends=True)
    active = False
    for index, line in enumerate(lines):
        if line.lstrip().startswith("["):
            active = bool(re.search(r"(?:\[|\.)(?:dev-|build-)?dependencies\]", line))
        elif active:
            lines[index] = re.sub(r"^[ \t]*[\w-]+\s*=\s*\{[^\n]*\bgit\s*=[^\n]*", replace, line)
    result = "".join(lines)
    if tl.loads(result) != expected:
        raise ValueError("unsupported dependency formatting or unintended TOML edit")
    return result


def _parse_csv_flags(values: list[str] | None, defaults: tuple[str, ...]) -> list[str]:
    if not values:
        return list(defaults)
    out: list[str] = []
    for item in values:
        for part in item.split(","):
            s = part.strip()
            if s and s not in out:
                out.append(s)
    return out


def sync(
    workspace: Path,
    *,
    upstream_repos: Iterable[str] = DEFAULT_UPSTREAM_REPOS,
    consumers: Iterable[str] = DEFAULT_CONSUMERS,
    remote_url_base: str | None = None,
    source_url_bases: Iterable[str] = DEFAULT_SOURCE_BASES,
    match_any_source: bool = False,
    apply: bool = False,
) -> int:
    """Check or apply git pin updates across ``consumers`` from ``upstream_repos`` HEAD commits."""
    workspace = Path(workspace).resolve()
    pins: dict[str, str] = {}
    for name in upstream_repos:
        repo = workspace / name
        if not repo.is_dir():
            raise SyncError(f"upstream repo directory not found: {repo}")
        pins[name] = git(repo, "rev-parse", "--verify", "HEAD^{commit}")

    edits: dict[Path, str] = {}
    for name in consumers:
        repo = workspace / name
        if not repo.is_dir():
            raise SyncError(f"consumer repo directory not found: {repo}")
        listed = git(repo, "ls-files", "-z", "--", "Cargo.toml", "*/Cargo.toml")
        for relative in listed.split("\0"):
            if not relative:
                continue
            path = repo / relative
            try:
                old = path.read_bytes().decode("utf-8")
                new = rewrite(
                    old,
                    pins,
                    remote_url_base,
                    source_url_bases=source_url_bases,
                    match_any_source=match_any_source,
                )
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                raise SyncError(f"{path}: {exc}") from exc
            if old != new:
                edits[path] = new

    for path, text in edits.items():
        print(path.relative_to(workspace))
        if apply:
            path.write_bytes(text.encode("utf-8"))
    return int(bool(edits) and not apply)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="report out-of-date Cargo.toml files and exit 1 if any differ")
    mode.add_argument("--apply", action="store_true", help="rewrite out-of-date Cargo.toml files in place")
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="parent directory holding sibling repo checkouts (default: current working directory)",
    )
    parser.add_argument(
        "--upstream-repos",
        action="append",
        help="comma-separated or repeatable upstream repo names to read HEAD from (default: d2-proto,d2r-engine)",
    )
    parser.add_argument(
        "--consumers",
        action="append",
        help="comma-separated or repeatable consumer repo names to update (default: d2-server,d2r-engine,d2r-client)",
    )
    parser.add_argument(
        "--remote-url-base",
        default=None,
        help="target git URL base (e.g. https://github.com/<fork-org>); if omitted, keeps existing git URL and updates rev only",
    )
    parser.add_argument(
        "--source-url-base",
        action="append",
        dest="source_url_bases",
        default=None,
        help="repeatable existing git URL base allowed to be rewritten (default: https://github.com/5andr0 plus --remote-url-base)",
    )
    parser.add_argument(
        "--match-any-source",
        action="store_true",
        help="rewrite matching repo names regardless of their current git URL host/org",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    upstream = _parse_csv_flags(args.upstream_repos, DEFAULT_UPSTREAM_REPOS)
    consumers = _parse_csv_flags(args.consumers, DEFAULT_CONSUMERS)
    sources = list(DEFAULT_SOURCE_BASES)
    if args.source_url_bases:
        sources.extend(args.source_url_bases)
    try:
        return sync(
            args.workspace,
            upstream_repos=upstream,
            consumers=consumers,
            remote_url_base=args.remote_url_base,
            source_url_bases=sources,
            match_any_source=args.match_any_source,
            apply=args.apply,
        )
    except SyncError as exc:
        print(f"sync_pins: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
