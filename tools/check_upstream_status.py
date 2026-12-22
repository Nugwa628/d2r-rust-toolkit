#!/usr/bin/env python3
"""Validate and summarize status/upstream-vs-fork.json.

Stdlib-only CLI (Python 3.9+) that validates the upstream PR and fork-only
capability catalog, prints summary counts by repository and status, filters by
--repo/--status, emits --json, and optionally queries live PR state via `gh`
only when --live is explicitly passed.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATUS_FILE = ROOT / "status" / "upstream-vs-fork.json"

PR_STATUSES = ("open", "merged", "closed")
FORK_STATUSES = ("fork_only", "in_progress")
ALL_STATUSES = PR_STATUSES + FORK_STATUSES
REQUIRED_ENTRY_KEYS = ("repo", "pr", "slug", "status", "category", "notes")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def validate_catalog(data: Any) -> list[str]:
    """Validate the parsed upstream-vs-fork catalog; return a list of error strings."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["root JSON value must be an object"]

    if data.get("schema_version") != 1:
        errors.append("schema_version must be integer 1")

    snapshot_date = data.get("snapshot_date")
    if not isinstance(snapshot_date, str) or not DATE_RE.match(snapshot_date):
        errors.append("snapshot_date must be a YYYY-MM-DD string")

    owner = data.get("upstream_owner")
    if not isinstance(owner, str) or not owner.strip():
        errors.append("upstream_owner must be a non-empty string")

    repos = data.get("repos")
    if not isinstance(repos, list) or not repos or not all(isinstance(r, str) and r.strip() for r in repos):
        errors.append("repos must be a non-empty list of repo names")
        repo_set: set[str] = set()
    else:
        if len(set(repos)) != len(repos):
            errors.append("repos contains duplicate entries")
        repo_set = set(repos)

    upstream_prs = data.get("upstream_prs")
    if not isinstance(upstream_prs, list):
        errors.append("upstream_prs must be a list")
    else:
        seen_prs: set[tuple[str, int]] = set()
        for idx, entry in enumerate(upstream_prs):
            prefix = f"upstream_prs[{idx}]"
            if not isinstance(entry, dict):
                errors.append(f"{prefix}: entry must be an object")
                continue
            for key in REQUIRED_ENTRY_KEYS:
                if key not in entry:
                    errors.append(f"{prefix}: missing required key {key!r}")
            repo = entry.get("repo")
            if not isinstance(repo, str) or (repo_set and repo not in repo_set):
                errors.append(f"{prefix}: unknown or invalid repo {repo!r}")
            pr = entry.get("pr")
            if isinstance(pr, bool) or not isinstance(pr, int) or pr <= 0:
                errors.append(f"{prefix}: pr must be a positive integer")
            elif isinstance(repo, str):
                pair = (repo, pr)
                if pair in seen_prs:
                    errors.append(f"{prefix}: duplicate PR {repo}#{pr}")
                seen_prs.add(pair)
            status = entry.get("status")
            if status not in PR_STATUSES:
                errors.append(f"{prefix}: status must be one of {PR_STATUSES}, got {status!r}")
            for field in ("slug", "category", "notes"):
                val = entry.get(field)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"{prefix}: {field} must be a non-empty string")

    fork_caps = data.get("fork_capabilities")
    if not isinstance(fork_caps, list):
        errors.append("fork_capabilities must be a list")
    else:
        seen_caps: set[tuple[str, str]] = set()
        for idx, entry in enumerate(fork_caps):
            prefix = f"fork_capabilities[{idx}]"
            if not isinstance(entry, dict):
                errors.append(f"{prefix}: entry must be an object")
                continue
            for key in REQUIRED_ENTRY_KEYS:
                if key not in entry:
                    errors.append(f"{prefix}: missing required key {key!r}")
            repo = entry.get("repo")
            if not isinstance(repo, str) or (repo_set and repo not in repo_set):
                errors.append(f"{prefix}: unknown or invalid repo {repo!r}")
            if entry.get("pr") is not None:
                errors.append(f"{prefix}: pr must be null for fork_capabilities")
            status = entry.get("status")
            if status not in FORK_STATUSES:
                errors.append(f"{prefix}: status must be one of {FORK_STATUSES}, got {status!r}")
            slug = entry.get("slug")
            for field in ("slug", "category", "notes"):
                val = entry.get(field)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"{prefix}: {field} must be a non-empty string")
            if isinstance(repo, str) and isinstance(slug, str) and slug.strip():
                key_pair = (repo, slug)
                if key_pair in seen_caps:
                    errors.append(f"{prefix}: duplicate capability {repo}/{slug}")
                seen_caps.add(key_pair)

    return errors


def load_catalog(path: Path) -> dict[str, Any]:
    """Load and validate a catalog JSON file, raising ValueError on schema errors."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_catalog(raw)
    if errors:
        raise ValueError("; ".join(errors))
    return raw


def filter_entries(
    entries: list[dict[str, Any]],
    repos: set[str] | None = None,
    statuses: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Filter catalog entries by optional repo and status sets."""
    out: list[dict[str, Any]] = []
    for entry in entries:
        if repos and entry["repo"] not in repos:
            continue
        if statuses and entry["status"] not in statuses:
            continue
        out.append(entry)
    return out


def summarize(
    data: dict[str, Any],
    prs: list[dict[str, Any]],
    caps: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute overall and per-repo counts for the selected entries."""
    pr_counts = Counter(e["status"] for e in prs)
    cap_counts = Counter(e["status"] for e in caps)

    by_repo: dict[str, dict[str, int]] = {}
    repo_order = list(data["repos"])
    for repo in repo_order:
        r_prs = [e for e in prs if e["repo"] == repo]
        r_caps = [e for e in caps if e["repo"] == repo]
        if not r_prs and not r_caps:
            continue
        by_repo[repo] = {
            "upstream_prs": len(r_prs),
            "open": sum(1 for e in r_prs if e["status"] == "open"),
            "merged": sum(1 for e in r_prs if e["status"] == "merged"),
            "closed": sum(1 for e in r_prs if e["status"] == "closed"),
            "fork_capabilities": len(r_caps),
        }

    return {
        "valid": True,
        "snapshot_date": data["snapshot_date"],
        "upstream_owner": data["upstream_owner"],
        "counts": {
            "upstream_prs": len(prs),
            "open": pr_counts["open"],
            "merged": pr_counts["merged"],
            "closed": pr_counts["closed"],
            "fork_capabilities": len(caps),
            "fork_only": cap_counts["fork_only"],
            "in_progress": cap_counts["in_progress"],
        },
        "by_repo": by_repo,
    }


def query_live_prs(owner: str, prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Query live GitHub PR state via `gh api` for each selected upstream PR."""
    if not shutil.which("gh"):
        raise RuntimeError("`gh` CLI not found on PATH; cannot run --live check")
    results: list[dict[str, Any]] = []
    for entry in prs:
        repo = entry["repo"]
        pr_num = entry["pr"]
        endpoint = f"repos/{owner}/{repo}/pulls/{pr_num}"
        proc = subprocess.run(
            ["gh", "api", endpoint, "--jq", "{state: .state, merged: .merged}"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"gh api {endpoint} failed: {proc.stderr.strip() or proc.stdout.strip()}")
        payload = json.loads(proc.stdout)
        live_status = "merged" if payload.get("merged") else payload.get("state", "unknown")
        results.append(
            {
                "repo": repo,
                "pr": pr_num,
                "slug": entry["slug"],
                "recorded_status": entry["status"],
                "live_status": live_status,
                "drifted": live_status != entry["status"],
            }
        )
    return results


def format_text(
    summary: dict[str, Any],
    prs: list[dict[str, Any]],
    caps: list[dict[str, Any]],
    filtered: bool,
    live_results: list[dict[str, Any]] | None = None,
) -> str:
    """Format a concise human-readable report."""
    c = summary["counts"]
    lines = [
        f"Upstream vs Fork Status (owner: {summary['upstream_owner']}, snapshot: {summary['snapshot_date']})",
        (
            f"Upstream PRs: {c['upstream_prs']} "
            f"(merged: {c['merged']}, open: {c['open']}, closed: {c['closed']}) | "
            f"Fork capabilities: {c['fork_capabilities']}"
        ),
        "",
        f"{'Repo':<18} {'PRs':>4} {'Merged':>6} {'Open':>5} {'Closed':>6} {'ForkCap':>7}",
        "-" * 52,
    ]
    for repo, stats in summary["by_repo"].items():
        lines.append(
            f"{repo:<18} {stats['upstream_prs']:>4} {stats['merged']:>6} "
            f"{stats['open']:>5} {stats['closed']:>6} {stats['fork_capabilities']:>7}"
        )

    if filtered:
        lines.append("")
        if prs:
            lines.append("Matching upstream PRs:")
            for e in prs:
                lines.append(f"  - {e['repo']}#{e['pr']} [{e['status']}] ({e['category']}) {e['slug']}")
        if caps:
            lines.append("Matching fork capabilities:")
            for e in caps:
                lines.append(f"  - {e['repo']} [{e['status']}] ({e['category']}) {e['slug']}")

    if live_results is not None:
        drifted = [r for r in live_results if r["drifted"]]
        lines.append("")
        lines.append(f"Live check ({len(live_results)} PRs queried, {len(drifted)} drifted):")
        for r in drifted:
            lines.append(
                f"  - DRIFT {r['repo']}#{r['pr']}: recorded={r['recorded_status']} live={r['live_status']}"
            )

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate and inspect status/upstream-vs-fork.json."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_STATUS_FILE,
        help="Path to upstream-vs-fork.json (default: status/upstream-vs-fork.json)",
    )
    parser.add_argument(
        "--repo",
        action="append",
        help="Filter by repository name (repeatable)",
    )
    parser.add_argument(
        "--status",
        action="append",
        choices=ALL_STATUSES,
        help="Filter by entry status (repeatable)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Query live GitHub PR state via `gh` CLI for selected upstream PRs",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        raw = json.loads(args.file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: failed to read {args.file}: {exc}", file=sys.stderr)
        return 1

    errors = validate_catalog(raw)
    if errors:
        for err in errors:
            print(f"SCHEMA ERROR: {err}", file=sys.stderr)
        return 1

    repo_filter = set(args.repo) if args.repo else None
    if repo_filter:
        unknown = sorted(repo_filter - set(raw["repos"]))
        if unknown:
            print(f"ERROR: unknown repo filter(s): {', '.join(unknown)}", file=sys.stderr)
            return 2

    status_filter = set(args.status) if args.status else None
    prs = filter_entries(raw["upstream_prs"], repos=repo_filter, statuses=status_filter)
    caps = filter_entries(raw["fork_capabilities"], repos=repo_filter, statuses=status_filter)
    summary = summarize(raw, prs, caps)

    live_results: list[dict[str, Any]] | None = None
    if args.live:
        try:
            live_results = query_live_prs(raw["upstream_owner"], prs)
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.json:
        payload: dict[str, Any] = dict(summary)
        payload["upstream_prs"] = prs
        payload["fork_capabilities"] = caps
        if live_results is not None:
            payload["live"] = live_results
        print(json.dumps(payload, indent=2))
    else:
        filtered = bool(repo_filter or status_filter)
        print(format_text(summary, prs, caps, filtered=filtered, live_results=live_results))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
