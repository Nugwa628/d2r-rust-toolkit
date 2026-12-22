---
name: d2r-rust-upstream-pr
description: Author clean 5andr0 upstream PRs from upstream/main, maintain cross-repo API compatibility, and execute DAG-ordered upstream sync waves. Use for Track B upstreaming.
---

# Author upstream PRs and sync waves

1. **Dual-track authoring:** branch `upstream-pr/*` directly off `upstream/main` first, open the standalone PR, and only then cherry-pick onto `<mod>` ([upstream-pr-and-sync-playbook.md](../../../knowledge/upstream-pr-and-sync-playbook.md)).
2. **Standing exclusions:** check [upstream-vs-fork.json](../../../status/upstream-vs-fork.json) and withhold excluded areas—never upstream the QUIC/multi-node realm stack, hold Legacy 2D PRs until verified in-game, and reject arbitrary timeout hacks.
3. **Clean tests and zero-break API:** write Median-free synthetic tests (no mod-specific fixtures) and preserve `d2r-client` public API compatibility (such as `SharedBytes` signatures) across crate boundaries.
4. **GitHub CLI and identity hygiene:** use `gh api -X PATCH` when `gh pr edit` hits GraphQL project-field errors, and verify commit emails across checkouts with `tools/audit_repo_identities.sh`.
5. **DAG-ordered syncs:** run upstream merges on isolated `sync/upstream-YYYYMMDD` branches following the crate dependency DAG; never run `git push --all`.
