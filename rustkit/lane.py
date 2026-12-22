"""Read-only validation of an issue lane against its manifest and .d2r-project.toml."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

TOOLKIT = Path(__file__).resolve().parents[1]
TOOLKIT_DIRNAME = "d2r-rust-toolkit"
PIN_FILE = "toolkit.version"
_SHA = re.compile(r"[0-9a-fA-F]{7,40}")


class ToolkitNotFound(FileNotFoundError):
    """Raised when a d2r-rust-toolkit checkout cannot be located."""


def _is_toolkit_dir(path: Path) -> bool:
    return (path / "rustkit").is_dir() and (
        (path / "tools" / "toolkit_path.py").is_file() or (path / "rustkit" / "__init__.py").is_file()
    )


def _fallback_find_toolkit_dir(start: Path | None = None, env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    cur = Path(start or Path.cwd()).resolve()
    for var in ("D2R_RUST_TOOLKIT", "D2R_TOOLKIT"):
        given = env.get(var)
        if given:
            p = Path(given)
            if _is_toolkit_dir(p):
                return p.resolve()
            raise ToolkitNotFound(f"{var}={given} is not a d2r-rust-toolkit folder")
    for level in (cur, *cur.parents):
        for cand in (level, level / TOOLKIT_DIRNAME):
            if _is_toolkit_dir(cand):
                return cand.resolve()
    raise ToolkitNotFound(
        f"{TOOLKIT_DIRNAME} not found from {cur}: set D2R_RUST_TOOLKIT or place {TOOLKIT_DIRNAME} beside the project"
    )


def _fallback_check_pin(start: Path, toolkit: Path) -> str | None:
    cur = Path(start).resolve()
    tk = Path(toolkit).resolve()
    if tk in (cur, *cur.parents):
        return None
    pin_path: Path | None = None
    for level in (cur, *cur.parents):
        cand = level / PIN_FILE
        if cand.is_file():
            pin_path = cand
            break
        if (level / ".git").exists():
            return None
    if pin_path is None:
        return None
    try:
        raw = pin_path.read_bytes()[:8192]
    except OSError:
        raw = b""
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
    pin = next((s for s in (ln.strip() for ln in text.splitlines()) if s and not s.startswith("#")), "")
    if not _SHA.fullmatch(pin):
        return f"{pin_path}: the first non-comment line must be a commit SHA (7-40 hex characters)"
    try:
        r = subprocess.run(["git", "-C", str(tk), "rev-parse", "HEAD"], capture_output=True, text=True)
    except OSError:
        return f"{pin_path} pins {pin} but HEAD of {tk} could not be read"
    head = r.stdout.strip().lower()
    if r.returncode != 0 or not head:
        return f"{pin_path} pins {pin} but HEAD of {tk} could not be read"
    if not head.startswith(pin.lower()):
        return f"{pin_path} pins {pin} but toolkit {tk} is at {head}"
    return None


def _load_toolkit_finder():
    """Load tools/toolkit_path.py by path so a mod's own tools/ package cannot shadow it."""
    finder_path = TOOLKIT / "tools" / "toolkit_path.py"
    if finder_path.is_file():
        spec = importlib.util.spec_from_file_location("_d2r_rust_toolkit_path", finder_path)
        if spec is not None and spec.loader is not None:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.ToolkitNotFound, mod.check_pin, mod.find_toolkit_dir
    return ToolkitNotFound, _fallback_check_pin, _fallback_find_toolkit_dir


ToolkitNotFound, check_pin, find_toolkit_dir = _load_toolkit_finder()


def _parse_toml(text: str) -> dict:
    if tomllib is None:
        raise ValueError("Python 3.11+ (tomllib) is required to parse .d2r-project.toml")
    return tomllib.loads(text)


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        raise ValueError(f"git {args[0]} failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout.decode("utf-8").rstrip("\n")


def objects(data: dict, key: str) -> dict:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return value


def strings(data: dict, key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"{key} must be an array of nonempty strings")
    if len(value) != len(set(value)):
        raise ValueError(f"{key} contains duplicates")
    return value


def scope(data: dict) -> list[str]:
    paths = strings(data, "allowed_paths")
    for path in paths:
        parts = PurePosixPath(path).parts
        if (
            not parts
            or any(p in (".", "..", ".git") for p in parts)
            or any(c in path for c in "*?[")
            or "/".join(parts) != path.rstrip("/")
            or "\\" in path
            or ":" in path
        ):
            raise ValueError(f"invalid scope path: {path}")
    if not paths:
        raise ValueError("allowed_paths must contain at least one explicit path")
    return paths


def changed_paths(root: Path, base: str) -> list[str]:
    # With renames disabled both origin and destination must be in scope.
    commands = [
        ("diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--"),
        ("diff", "--name-only", "--no-renames", "-z", base, "--"),
        ("diff", "--cached", "--name-only", "--no-renames", "-z", base, "--"),
        ("ls-files", "--others", "--exclude-standard", "-z"),
    ]
    return sorted({p for cmd in commands for p in git(root, *cmd).split("\0") if p})


def in_scope(path: str, allowed: str) -> bool:
    return path == allowed or (allowed.endswith("/") and path.startswith(allowed))


def inspect(root: Path, args: argparse.Namespace) -> list[str]:
    config = _parse_toml((root / ".d2r-project.toml").read_text(encoding="utf-8"))
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project = objects(config, "project")
    repo = project.get("repo", "")
    if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("[project].repo must be owner/name")
    if type(manifest.get("issue")) is not int or manifest["issue"] != args.issue:
        raise ValueError("manifest issue does not match --issue")
    if type(manifest.get("player_visible")) is not bool:
        raise ValueError("manifest requires a player_visible boolean")
    allowed = scope(manifest)
    checks = strings(manifest, "required_checks")
    if not checks:
        raise ValueError("manifest must name at least one acceptance check")

    problems: list[str] = []
    if not (root / PIN_FILE).is_file():
        problems.append(f"{PIN_FILE} is missing")
    toolkit = find_toolkit_dir(root)
    if toolkit.resolve() != TOOLKIT.resolve():
        problems.append("the configured toolkit differs from the checkout running rustkit")
    if problem := check_pin(root, toolkit):
        problems.append(problem)
    if git(toolkit, "status", "--porcelain"):
        problems.append("toolkit checkout has uncommitted changes")

    default = project.get("default_branch", "main")
    branches = objects(config, "branches")
    prefix = branches.get("ticket", "ticket/")
    kept = strings({"keep": branches.get("keep", ["research/*", "issue-assets", "handoff/*", "backup/*"])}, "keep")
    if not isinstance(default, str) or not default or not isinstance(prefix, str) or not prefix:
        raise ValueError("invalid default_branch or ticket prefix")
    branch = git(root, "branch", "--show-current")
    if branch == default or not re.fullmatch(re.escape(prefix) + rf"{args.issue}-[a-z0-9][a-z0-9-]*", branch):
        problems.append(f"expected a branch named {prefix}{args.issue}-<slug>")
    if any(fnmatchcase(branch, pattern) for pattern in kept):
        problems.append("lane uses a kept branch reserved for other work")

    base = git(root, "rev-parse", "--verify", "--end-of-options", f"refs/remotes/origin/{default}^{{commit}}")
    head = git(root, "rev-parse", "HEAD")
    fork = git(root, "merge-base", base, head)
    if base != fork and args.cmd == "preflight":
        problems.append(f"lane is behind local origin/{default}; check the current base")
    paths = changed_paths(root, fork)
    problems.extend(f"outside scope: {p}" for p in paths if not any(in_scope(p, a) for a in allowed))

    if args.cmd == "verify-lane":
        if git(root, "status", "--porcelain"):
            problems.append("delivery requires a clean checkout")
        if head == fork:
            problems.append("lane has no commits to deliver")
        if manifest["player_visible"]:
            fragments = [
                p
                for p in paths
                if re.fullmatch(r"changelog\.d/[^/]+\.md", p)
                and p.casefold() != "changelog.d/readme.md"
                and (root / p).is_file()
            ]
            if not fragments:
                problems.append("player-visible change needs a changelog.d Markdown fragment")
            if "CHANGELOG.md" in paths:
                problems.append("player-visible lanes use fragments instead of editing CHANGELOG.md")
        proof = json.loads(args.evidence.read_text(encoding="utf-8"))
        if proof.get("head") != head:
            problems.append("acceptance evidence must name the current commit")
        reported = objects(proof, "checks")
        for check in checks:
            entry = objects(reported, check)
            evidence = entry.get("evidence")
            if entry.get("status") != "passed" or not isinstance(evidence, str) or not evidence.strip():
                problems.append(f"missing passed acceptance evidence: {check}")
        pr = json.loads(args.pr.read_text(encoding="utf-8"))
        if (pr.get("headRefOid"), pr.get("headRefName"), pr.get("baseRefName"), pr.get("state")) != (
            head,
            branch,
            default,
            "OPEN",
        ):
            problems.append("PR must be open and match the lane head, branch and configured base")
        repository = pr.get("repository")
        if not isinstance(repository, str) or repository.casefold() != repo.casefold():
            problems.append("PR repository does not match [project].repo")
        body = pr.get("body")
        if not isinstance(body, str) or not re.match(rf"^(?:Closes|Part of) #{args.issue}(?=\s|$)", body.lstrip()):
            problems.append("PR body must open with the assigned issue linkage")
        scanner = toolkit / "tools" / "check_public.py"
        if not scanner.is_file():
            problems.append("privacy scanner missing: tools/check_public.py")
        else:
            result = subprocess.run(
                [sys.executable, str(scanner), "--root", str(root), "--no-history"],
                cwd=root,
            )
            if result.returncode:
                problems.append("privacy scan failed")

    return problems


def add_parsers(sub) -> None:
    for command in ("preflight", "verify-lane"):
        p = sub.add_parser(
            command,
            help="check lane prerequisites" if command == "preflight" else "validate delivery against the issue manifest",
        )
        p.add_argument("--project", type=Path, default=Path.cwd())
        p.add_argument("--issue", required=True, type=int)
        p.add_argument("--manifest", required=True, type=Path, help="issue acceptance and scope JSON")
        if command == "verify-lane":
            p.add_argument("--evidence", required=True, type=Path)
            p.add_argument("--pr", required=True, type=Path)


def run(args: argparse.Namespace) -> int:
    try:
        if args.issue <= 0:
            raise ValueError("--issue must be positive")
        root = Path(git(args.project, "rev-parse", "--show-toplevel")).resolve()
        problems = inspect(root, args)
    except (OSError, ValueError, AttributeError, TypeError, ToolkitNotFound) as exc:
        print(f"{args.cmd}: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"{args.cmd}: {problem}", file=sys.stderr)
    if not problems:
        print(f"{args.cmd}: OK for issue #{args.issue}")
    return int(bool(problems))
