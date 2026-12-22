"""Copy this single file into a mod project to locate d2r-rust-toolkit (matching tools/toolkit_path.py).

Adapted from Nugwa628/d2rAI-toolkit (MIT).

    from toolkit_boot import find_toolkit
    toolkit = find_toolkit()          # Path to the toolkit; warns or raises on a toolkit.version pin problem

Lookup order:
  1. $D2R_RUST_TOOLKIT, if set, must point at a valid d2r-rust-toolkit checkout.
  2. Otherwise walk up from `start` (default: current working directory); at each level, check that folder and its
     `d2r-rust-toolkit` child for `rustkit/`, `tools/toolkit_path.py`, and `.agents/skills/d2r-rust-toolkit/SKILL.md`.
  3. Import `tools/toolkit_path.py` from that checkout and delegate to its `find_toolkit(start, strict, env)` so pin
     verification never drifts from the toolkit itself.

Errors: FileNotFoundError when no toolkit is found; `toolkit_path.PinMismatch` on a pin problem when strict. After
the call `import toolkit_path` returns the toolkit's module (it stays in sys.modules), so catch
`toolkit_path.PinMismatch`.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

_TOOLKIT_DIRNAME = "d2r-rust-toolkit"
_ENV_TOOLKIT = "D2R_RUST_TOOLKIT"
_FINDER = "toolkit_path.py"


def _is_toolkit(d: Path) -> bool:
    return (
        (d / "rustkit").is_dir()
        and (d / "tools" / _FINDER).is_file()
        and (d / ".agents" / "skills" / "d2r-rust-toolkit" / "SKILL.md").is_file()
    )


def _finder_dir(start: Path, env) -> Path:
    given = env.get(_ENV_TOOLKIT)
    if given:
        if _is_toolkit(Path(given)):
            return Path(given).resolve() / "tools"
        raise FileNotFoundError(
            f"{_ENV_TOOLKIT}={given} is not a {_TOOLKIT_DIRNAME} folder "
            "(needs rustkit/, tools/toolkit_path.py, and .agents/skills/d2r-rust-toolkit/SKILL.md)"
        )
    for level in (start, *start.parents):
        for cand in (level, level / _TOOLKIT_DIRNAME):
            if _is_toolkit(cand):
                return cand.resolve() / "tools"
    raise FileNotFoundError(f"{_TOOLKIT_DIRNAME} not found from {start}: set {_ENV_TOOLKIT}")


def find_toolkit(start=None, strict=None, env=None) -> Path:
    env = os.environ if env is None else env
    start = Path(start or Path.cwd()).resolve()
    tools = _finder_dir(start, env)
    target = (tools / _FINDER).resolve()
    existing = sys.modules.get("toolkit_path")
    existing_file = getattr(existing, "__file__", None)
    if existing is not None and existing_file and Path(existing_file).resolve() == target:
        return existing.find_toolkit(start, strict, env)
    sys.path.insert(0, str(tools))
    try:
        sys.modules.pop("toolkit_path", None)
        tp = importlib.import_module("toolkit_path")
    finally:
        sys.path.remove(str(tools))
    return tp.find_toolkit(start, strict, env)
