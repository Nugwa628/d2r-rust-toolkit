"""Find the d2r-rust-toolkit checkout from a mod project, and check the mod's `toolkit.version` pin.

Adapted from Nugwa628/d2rAI-toolkit (MIT).

Rules:
  1. $D2R_RUST_TOOLKIT, if set, must be a toolkit folder.
  2. Else walk up from the start folder. At each level, that level is the answer if it is itself a toolkit
     (the caller is inside the toolkit or one of its worktrees); else its `d2r-rust-toolkit` child is.
  3. A toolkit folder has `rustkit/` and `.agents/skills/d2r-rust-toolkit/SKILL.md`.
  4. Pin: the nearest `toolkit.version` walking up from the start folder (not when the start folder is inside
     the toolkit; the walk stops at the first folder holding a `.git`); its first line that is not blank or
     a `#` comment is a commit SHA (7-40 hex characters, prefix allowed). It must match `git rev-parse HEAD` of
     the toolkit. A problem is a warning on stderr, or an error with --strict / D2R_RUST_TOOLKIT_STRICT=1.
     No toolkit.version, no check.

CLI: `python3 tools/toolkit_path.py [--from DIR] [--strict]` prints the path.
Exit 1: no toolkit; exit 2: pin problem under strict.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

TOOLKIT_DIRNAME = "d2r-rust-toolkit"
ENV_TOOLKIT = "D2R_RUST_TOOLKIT"
ENV_STRICT = "D2R_RUST_TOOLKIT_STRICT"
PIN_FILE = "toolkit.version"
_SHA = re.compile(r"[0-9a-fA-F]{7,40}")


class ToolkitNotFound(FileNotFoundError):
    pass


class PinMismatch(Exception):
    pass


def is_toolkit(d: Path) -> bool:
    return (
        (d / "rustkit").is_dir()
        and (d / ".agents" / "skills" / "d2r-rust-toolkit" / "SKILL.md").is_file()
    )


def _levels(start: Path):
    yield start
    yield from start.parents


def find_toolkit_dir(start: Path | None = None, env: dict | None = None) -> Path:
    """Rules 1-3: the toolkit folder, or ToolkitNotFound."""
    env = os.environ if env is None else env
    start = Path(start or Path.cwd()).resolve()
    given = env.get(ENV_TOOLKIT)
    if given:
        p = Path(given)
        if is_toolkit(p):
            return p.resolve()
        raise ToolkitNotFound(
            f"{ENV_TOOLKIT}={given} is not a toolkit folder "
            "(needs rustkit/ and .agents/skills/d2r-rust-toolkit/SKILL.md)"
        )
    for level in _levels(start):
        for cand in (level, level / TOOLKIT_DIRNAME):
            if is_toolkit(cand):
                return cand
    raise ToolkitNotFound(
        f"{TOOLKIT_DIRNAME} not found from {start}: set {ENV_TOOLKIT} or put {TOOLKIT_DIRNAME} "
        "beside the project (or a parent folder of it)"
    )


def _head(toolkit: Path) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(toolkit), "rev-parse", "HEAD"], capture_output=True, text=True)
    except OSError:
        return None
    out = r.stdout.strip()
    return out.lower() if r.returncode == 0 and out else None


def read_pin(start: Path, toolkit: Path) -> tuple[Path, str] | None:
    """Rule 4 lookup: (the nearest toolkit.version, its first non-comment line), or None when no pin applies."""
    start = Path(start).resolve()
    toolkit = Path(toolkit).resolve()
    if toolkit in (start, *start.parents):
        return None  # the caller is inside the toolkit: a pin belongs to a mod
    for level in _levels(start):
        f = level / PIN_FILE
        if f.is_file():
            break
        if (level / ".git").exists():
            return None  # the project root ends the walk
    else:
        return None
    try:
        raw = f.read_bytes()[:8192]
    except OSError:
        raw = b""
    # UTF-16 (PowerShell `>`) by BOM, else UTF-8 with or without BOM; bad bytes never raise.
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
    return f, next((s for s in (ln.strip() for ln in text.splitlines()) if s and not s.startswith("#")), "")


def check_pin(start: Path, toolkit: Path) -> str | None:
    """Rule 4: a problem message, or None when the pin matches or there is no pin."""
    toolkit = Path(toolkit).resolve()
    found = read_pin(start, toolkit)
    if found is None:
        return None
    f, pin = found
    if not _SHA.fullmatch(pin):
        return f"{f}: the first non-comment line must be a commit SHA (7-40 hex characters)"
    head = _head(toolkit)
    if head is None:
        return f"{f} pins {pin} but HEAD of {toolkit} could not be read"
    if not head.startswith(pin.lower()):
        return f"{f} pins {pin} but toolkit {toolkit} is at {head}"
    return None


def strict_from_env(env: dict | None = None) -> bool:
    return (os.environ if env is None else env).get(ENV_STRICT, "").lower() in ("1", "true", "yes", "on")


def find_toolkit(start: Path | None = None, strict: bool | None = None, env: dict | None = None) -> Path:
    """The toolkit folder. A pin problem warns on stderr, or raises PinMismatch when strict."""
    start = Path(start or Path.cwd())
    toolkit = find_toolkit_dir(start, env)
    problem = check_pin(start, toolkit)
    if problem:
        if strict or strict_from_env(env):
            raise PinMismatch(problem)
        print(f"warning: {problem}", file=sys.stderr)
    return toolkit


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Print the d2r-rust-toolkit folder for a mod project.")
    ap.add_argument("--from", dest="start", default=None, help="start folder (default: current folder)")
    ap.add_argument("--strict", action="store_true", help=f"a pin problem is an error (or set {ENV_STRICT}=1)")
    a = ap.parse_args(argv)
    try:
        print(find_toolkit(Path(a.start) if a.start else None, True if a.strict else None))
    except ToolkitNotFound as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except PinMismatch as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
