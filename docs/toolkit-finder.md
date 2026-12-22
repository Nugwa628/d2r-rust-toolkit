# Finding and Pinning the Toolkit

A downstream mod or port repo typically sits beside the toolkit (`<repos>/d2r-rust-toolkit` and `<repos>/<mod>`), but agents frequently execute inside git worktrees (`<repos>/<mod>/.worktrees/<lane>/`) or inside a worktree of the toolkit itself. Hardcoding `../d2r-rust-toolkit` breaks in worktrees. Use `tools/toolkit_path.py` and `templates/toolkit_boot.py` so every script lands on the exact same checkout and enforces `toolkit.version`.

## Discovery Rules

`tools/toolkit_path.py` applies four deterministic rules in order:

1. **Environment variable (`D2R_RUST_TOOLKIT`).** If `D2R_RUST_TOOLKIT` is set, it MUST point to a valid toolkit folder; otherwise `ToolkitNotFound` is raised immediately (zero silent fallback).
2. **Walk up from start folder.** Starting at `--from` (default: current working directory), walk upward toward filesystem root. At each level, pick that level if it is itself a toolkit (caller is inside the toolkit or a toolkit worktree), else pick its `d2r-rust-toolkit` child if that child is a toolkit. First match wins, so a mod worktree finds the sibling `d2r-rust-toolkit` beside the parent mod checkout.
3. **Toolkit validity marker.** A directory counts as `d2r-rust-toolkit` if and only if it contains both `rustkit/` (directory) and `.agents/skills/d2r-rust-toolkit/SKILL.md` (file).
4. **Version pin (`toolkit.version`).** Checked automatically after locating the toolkit folder (see below).

If nothing matches, `ToolkitNotFound` (subclass of `FileNotFoundError`) names the start directory and tells the caller to set `D2R_RUST_TOOLKIT`.

## Pinning with `toolkit.version`

Commit a `toolkit.version` file in the root of your mod or port repository naming the exact `d2r-rust-toolkit` commit SHA your repo expects:

```text
# d2r-rust-toolkit commit this repository targets
3f9c2ab41d8e7b10
```

- **Format:** Blank lines and `#` comments are ignored; the first non-comment line must be a 7-to-40-character hex commit SHA (prefix matching is supported, case-insensitive). UTF-8 (with or without BOM) and UTF-16 BOM files are all accepted; plain ASCII is preferred:
  ```bash
  git -C /path/to/d2r-rust-toolkit rev-parse HEAD > toolkit.version
  ```
- **Bounded lookup:** The finder walks upward from the start folder for `toolkit.version`, stopping at the first directory containing `.git` (file or directory, so a mod worktree reads its own committed pin and a stray file outside the repo never leaks in). Pin checks are skipped when the caller starts inside the toolkit itself.
- **Warn vs. strict mode:** By default, a pin mismatch, malformed SHA, or unreadable `HEAD` prints a warning to stderr and still returns the path. Pass `--strict` (or set `D2R_RUST_TOOLKIT_STRICT=1` / `true` / `yes` / `on`) to fail closed with `PinMismatch` (CLI exit code `2`). Always enable strict mode in CI and releases.
- **Updating the pin:** Bump `toolkit.version` intentionally in its own commit (`chore: pin d2r-rust-toolkit to <sha>`), noting which toolkit changes affect the downstream repo.

## Using the Finder from CLI and Python

### CLI

```bash
python3 /path/to/d2r-rust-toolkit/tools/toolkit_path.py [--from DIR] [--strict]
```

Prints the resolved toolkit path to stdout. Exit codes: `0` found (and pin valid under `--strict`), `1` toolkit not found, `2` pin error under `--strict`.

### Python Bootstrap (`templates/toolkit_boot.py`)

Copy `templates/toolkit_boot.py` into your mod repo's helper directory so your scripts can locate the toolkit without hardcoding its path:

```python
from toolkit_boot import find_toolkit

toolkit = find_toolkit()  # returns Path; raises FileNotFoundError or toolkit_path.PinMismatch (when strict)
```

`toolkit_boot.py` checks `D2R_RUST_TOOLKIT` first, otherwise walks upward for `d2r-rust-toolkit/tools/toolkit_path.py`, then delegates directly to the toolkit's own `find_toolkit(start, strict)` so the copied bootstrap file cannot drift from pin/validation rules.

## Related CI Helpers

- **Docs-only gate bypass (`tools/docs_only.py`):** Pipe `git diff --no-renames --name-only <base> <head>` into `python3 -I tools/docs_only.py --docs "changelog.d/*" --gate-input "docs/DEVIATIONS.md"` to print `true` when every changed path is documentation and none is a gate input.
- **Fork PR approval gate (`tools/fork_approval.py`):** Fail-closed check verifying `--owner` applied an approval label after the PR's current head arrived before running trusted checks:
  ```bash
  python3 -I /path/to/d2r-rust-toolkit/tools/fork_approval.py <pr> --sha <head-sha> --repo <owner/name> --owner <login>
  ```
- **Environment check (`tools/doctor.py`):** Uses these exact discovery and pin rules and prints pinned-worktree commands when `HEAD` differs from `toolkit.version` (see [doctor.md](doctor.md)).

Unit tests live in `tests/test_toolkit_path.py` and `tests/test_toolkit_boot.py`.
