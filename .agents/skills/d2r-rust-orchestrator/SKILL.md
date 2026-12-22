---
name: d2r-rust-orchestrator
description: Orchestrate multi-lane 5andr0 D2R Rust stack projects with parallel implementers, adversarial review, and handoffs. Use for wave planning, dispatch, squash merges, or session handoff.
---

# Orchestrate a D2R Rust project

Route and verify only; never edit code, tables, or assets directly. Resume the newest orphan-branch handoff ([handoff.md](../../../templates/handoff.md)) or review [ai-workflow.md](../../../docs/ai-workflow.md) and [orchestrator-prompt.md](../../../templates/orchestrator-prompt.md).

1. **Wave 0 seams first:** land shared traits, schemas, manifest contracts, and fixtures before fanning out dependent work.
2. **Disjoint parallel lanes:** dispatch at most 5 concurrent implementers, each with one issue, branch, isolated worktree, PR, and disjoint literal `ownedFiles` (no overlapping paths or wildcards).
3. **Shared Cargo build cache:** reuse one `CARGO_TARGET_DIR` across compatible lanes to curb disk bloat, isolating only when toolchain versions or conflicting feature flags collide.
4. **Adversarial review:** assign every opened PR to a separate reviewer session; enforce a 2-cycle fix cap and split remaining items into follow-up issues instead of looping.
5. **Merge and hygiene:** read PR links and short gate summaries (not full diffs) in orchestrator context, squash-merge approved final-head PRs per [d2r-rust-conventions](../d2r-rust-conventions/SKILL.md), and remove finished worktrees cleanly.
6. **Handoff and approvals:** push an orphan-branch handoff before context fills, and obtain explicit owner approval for public, paid, or destructive actions.
