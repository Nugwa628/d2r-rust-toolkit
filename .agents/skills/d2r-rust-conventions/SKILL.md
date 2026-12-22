---
name: d2r-rust-conventions
description: Apply D2R Rust repository conventions for branches, git identity, lane preflight, changelog fragments, and merge gates. Use before creating branches, commits, PRs, or worktrees.
---

# Project and lane conventions

Load `.d2r-project.toml` for repo-specific settings and consult [ai-workflow.md](../../../docs/ai-workflow.md) plus [context-tooling.md](../../../docs/context-tooling.md) when a gate blocks.

- **Branch model:** keep `upstream-main` as a verbatim upstream mirror, `<mod>` as the fork integration branch, `upstream-pr/*` for clean upstreamable fixes, and `ticket/<n>-<slug>` for isolated implementer lanes.
- **Git identity and hygiene:** configure a repo-local GitHub noreply email (`<id>+<user>@users.noreply.github.com`), run `python3 tools/check_public.py --no-history`, and keep secrets, saves, and local paths out of Git.
- **Lane contract:** run `python3 -m rustkit preflight` before editing and `python3 -m rustkit verify-lane` on the final head before opening or approving a PR.
- **Changelog fragments:** add a fragment under `changelog.d/` for every player-visible or operator-visible change; avoid touching version numbers unless assigned.
- **Docs-only bypass and hooks:** use `python3 tools/docs_only.py` to skip heavy build gates on pure documentation diffs; never pass `--no-verify` except during owner-approved verbatim upstream syncs.
- **Merge and cleanup:** implementers never merge PRs; after squash-merge, clean up worktrees and merged ticket branches while preserving protected branches.
