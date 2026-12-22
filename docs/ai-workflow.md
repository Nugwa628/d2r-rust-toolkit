# Running a Rust-Stack Mod or Port with AI Agents

This workflow manual describes a proven multi-agent method for building Track A features or running Track B D2RLoader-to-Rust ports on the 5andr0 D2R Rust stack. Small fixes need only one developer and one agent; multi-crate features, upstream syncs, and full overhaul ports rely on the separated roles and mechanical gates below.

Ready-made prompts and governance templates live in [`templates/`](../templates/). Three compact skills wrap the core operations: `d2r-rust-orchestrator`, `d2r-rust-conventions`, and `d2r-rust-realm-release`.

## 1. The Four Separated Roles

```mermaid
flowchart TD
    Owner([Owner / Human])
    Orch[Orchestrator<br/>plans, dispatches, merges, releases<br/>never implements]
    Wave0[Wave 0 Seam Commit<br/>shared traits, opcodes, stubs]

    subgraph Lanes [Parallel Implementer Lanes: disjoint ownedFiles]
        L1[Lane 1<br/>branch + worktree A]
        L2[Lane 2<br/>branch + worktree B]
        L3[Lane 3<br/>branch + worktree C]
    end

    PR[Pull Requests]
    Rev[Independent Reviewer<br/>cold session, max 2 fix cycles]
    Base[(default_branch)]
    Rel[Release / Upstream PRs]

    Owner -- goals, ADRs, approvals --> Orch
    Orch -- one-line vital updates --> Owner
    Orch --> Wave0
    Wave0 --> L1 & L2 & L3
    L1 & L2 & L3 -- targeted tests + PR --> PR
    PR --> Rev
    Rev -- no blocking findings --> Orch
    Orch -- squash-merge in clean worktree --> Base
    Base --> Rel
```

| Role | Owns | Never Does |
| --- | --- | --- |
| **Owner (human)** | Goals, architectural decisions (ADRs), final approval for anything public, paid, or destructive, and live playtesting. | Runs lane plumbing manually (orchestrator supplies copy-paste commands with expected output). |
| **Orchestrator** | Phase planning, issue deduplication, Wave 0 seam sequencing, lane briefs, dispatching parallel implementers (keep concurrency bounded; reviewers do not count against implementer cap) and reviewers, squash-merging approved PRs, worktree/target cleanup, releases, and orphan-branch handoffs. | **Implements code directly.** Coding inside the orchestrator bloats context and collapses oversight. |
| **Implementer lane** | Exactly one scoped issue/task on its own branch and isolated worktree, running targeted offline checks (and muted Xvfb only when needed), opening a PR, and reporting exact evidence. | Merges, edits files outside `ownedFiles`, waits on CI, messages sibling lanes, or pushes releases. |
| **Independent reviewer** | Reads one PR diff cold against the issue, rules, and tests; verifies proof is real and checks compile/edge-case traps; reports P0/P1/P2 findings. | Reviews its own code or merges the PR. |

Keep the orchestrator and every reviewer on your strongest reasoning tier. They catch subtle concurrency, wire-framing, and security bugs before merge.

## 2. Seams-First Wave 0 and Disjoint `ownedFiles`

Before dispatching parallel lanes on any multi-file feature or port phase:

1. **Run a read-only audit + pre-coding spec review** on large waves to expose crate cycles, wire contradictions, and upstream-vs-fork boundaries before writing code.
2. **Land a Wave 0 seam commit first.** Define shared traits, manifest/wire structs, module stubs, and `xtask` types so every parallel lane compiles independently against a fixed interface. Prefer default trait methods or constructors over adding new fields to widely constructed structs later.
3. **Assign mechanically disjoint `ownedFiles` per lane.** Give each lane its own git worktree branched cleanly from `origin/<default_branch>` (configured in `.d2r-project.toml`, default `main`):
   ```bash
   git fetch origin
   git worktree add ../lanes/ticket-42-fix-slug -b ticket/42-fix-slug origin/<default_branch>
   ```
   Enforcing disjoint `ownedFiles` achieved **zero merge conflicts across >100 parallel lanes** during the Median XL 2012 port.
4. **Reuse shared `CARGO_TARGET_DIR` paths.** Never give every worktree its own Cargo `target/` directory (per-worktree targets can exhaust hundreds of GB of disk). Pin 3–4 shared target directories (`target/server`, `target/client-linux`, `target/client-win`, `target/engine`) and prune temporary sync targets immediately after integration.

## 3. Lane Execution, Two-Cycle Review Cap, and Merge Rules

- **One job, one branch, one PR.** If a lane discovers an unrelated defect, it records it in its report instead of expanding scope; the orchestrator opens a separate issue.
- **Machine-checkable lane gates:** Validate scope and branch hygiene before work with `python3 -m rustkit preflight` and at delivery with `python3 -m rustkit verify-lane` (see [context-tooling.md](context-tooling.md#2-validate-a-lane-rustkit-preflight-and-rustkit-verify-lane)).
- **Two-cycle review cap:** One cycle is reviewer findings -> implementer fix -> re-review. After **2 fix cycles**, merge whatever stands cleanly on its own and file a follow-up issue for remaining items. Third cycles rarely converge.
- **No silent turn endings while jobs run:** A lane must never end its turn while a build, test suite, or Xvfb client it started is still executing.
- **Targeted tests per PR; full sweeps at milestones:** Map touched files to their targeted `python3 -m unittest` and `cargo test` commands (see [testing.md](testing.md)). Docs-only PRs bypass heavy build/test gates via `tools/docs_only.py` unless a test reads the changed file. Run full multi-act sweeps, DRLG parity, and PG16+QUIC E2E at phase milestones and before releases.
- **Squash-merge in a dedicated merge worktree:** Never merge inside a worktree that a release job or active lane is using. Before deleting a merged branch, retarget any dependent PRs (`gh pr list --base <branch>`). Never delete protected archival branches (`research/*`, `issue-assets`, `handoff/*`, `backup/*`, `upstream-main`).
- **Effort sizing:** Size plans and issues in rough lines of code (LOC), never in wall-clock time.

## 4. Model Tiering Without Hardcoded IDs

Match model strength to failure cost and look up live provider/model identifiers from your orchestration tool each session (never hard-code dated model IDs into standing docs):

| Job | Model Tier | Rationale |
| --- | --- | --- |
| Orchestrator, Independent Reviewer, Spec "Super Review" | **Strongest tier** | Judges other agents' work; catches subtle P0 wire, concurrency, DB rollback, and security bugs. |
| Complex engine/renderer/animation work, QUIC/crypto/confinement, multi-repo conflict resolution, release-critical fixes | **Strongest tier** | Subtle errors corrupt saves, open security holes, or break unmodified upstream consumers. |
| Scoped Rust/Python implementation lanes with clear Wave 0 seams, data tables, tools, unit tests, structured docs | **Mid tier** | Fast and cost-effective once interfaces and acceptance tests are locked. |
| Inventories, `rg` censuses, log summarization, mechanical renames, boilerplate test scaffolding | **Small / fast tier** | Mechanical tasks with deterministic verification. |

Spread parallel lanes across providers or accounts when available to avoid shared rate limits and gain a cold second pair of eyes during reviews. Promote a lane to a stronger tier if it stalls twice on the same defect.

## 5. Release Discipline

Release small, coherent batches rather than hoarding months of changes (full mechanics in [release-and-hosting.md](release-and-hosting.md)):

1. **Changelog fragments (`changelog.d/`):** Every player-visible PR adds one small Markdown file to `changelog.d/` instead of editing `CHANGELOG.md` directly (eliminating merge conflicts). `release/changelog.py` folds fragments into `CHANGELOG.md` at release time.
2. **Fail-fast single-script publish:** Run release staging and upload with `set -euo pipefail`, verifying version, changelog, binaries, and signatures agree before publishing.
3. **Never pipe publish output through `tail`, `head`, or `grep`:** A downstream pipe masks the non-zero exit status of a failed upload or signing step. Redirect full output to a log file and inspect the file afterward.
4. **Freeze the release checkout:** Capture the release commit SHA first and never switch branches, rebase, or merge inside the checkout running a release.
5. **Visual sign-off on player-facing changes:** Coordinators must directly inspect proof screenshots/contact sheets before approving a release push.

## 6. Safety, Privacy, and Clean-Room Boundaries

- **Owner approval required before** anything public, paid, or destructive: publishing releases, changing repo visibility, force-pushing shared branches, deleting branches/saves, deploying servers, spending money, or touching a player's real D2R install.
- **Secrets stay outside git and chat:** Store tokens, signing credentials, and PKI keys in user-owned files outside the repo. Never print, echo, or commit them.
- **GitHub noreply commit identity:** Configure repo-local `user.name` and `user.email` (`<id>+<user>@users.noreply.github.com`) at bootstrap in every repo and verify with `tools/audit_repo_identities.sh`.
- **External private-words list and privacy hooks:** Keep banned terms in `~/.d2r-modkit/private_terms.txt` (or `D2R_RUST_PRIVATE_TERMS` / `D2RAI_PRIVATE_TERMS`). Install hooks into downstream repos from a real toolkit clone (not a plugin cache) with:
  ```bash
  python3 /path/to/d2r-rust-toolkit/tools/install_hooks.py --root /path/to/mod-repo
  python3 /path/to/d2r-rust-toolkit/tools/check_public.py --root /path/to/mod-repo --no-history
  ```
- **No game files or AGPL-3.0 code in MIT repos:** Never commit Blizzard assets, saves, dumps, screenshots, or Cargo `target/`. Never copy source code from `5andr0`'s AGPL-3.0 repos, `wasm-gate` (AGPL-3.0), `d2rAI-toolkit/assetkit` (BSD-3-AI), or All-Rights-Reserved plugins into an MIT toolkit or MIT mod repo.
- **Untrusted archives:** Unpack external downloads into an empty scratch folder, never execute untrusted binaries, and run inspecting Python scripts with `python3 -I`.

## 7. Owner Communication, ADRs, and Orphan-Branch Handoff

- **One-line owner updates:** Keep updates concise using `DONE:` (merged/released with issue numbers), `BLOCKED:` (what stopped and what unblocks it), and `NEED:` (one decision with recommendation, or a copy-paste block with expected output). See [`templates/owner-update.md`](../templates/owner-update.md).
- **ADRs (`docs/adr/NNNN-<slug>.md`):** Record lasting architectural decisions (profile choice, save policy, upstream-vs-fork boundaries, licensing) using [`templates/ADR.md`](../templates/ADR.md). Add later reversals as dated Amendments rather than rewriting history.
- **Orphan-branch orchestrator handoff:** Keep only issue numbers, PR links, and one-line statuses in orchestrator context. Before context fills, fill [`templates/handoff.md`](../templates/handoff.md) and commit it as the sole file on an **orphan branch** `handoff/orchestrator-YYYY-MM-DD`. Orphan branches share no history with `default_branch`, never appear in diffs, and are never merged or deleted; the next orchestrator starts by reading the latest handoff branch.

## 8. Using Toolkit Skills from Another Repo (Local Plugin)

All 14 skills live in `.agents/skills/` and work across Claude Code, Codex, and Antigravity. To load them in Claude Code from any downstream mod or port repo, register the toolkit checkout in `~/.claude/settings.json` (merging into existing settings):

```json
{
  "extraKnownMarketplaces": {
    "d2r-rust-local": {
      "source": { "source": "directory", "path": "/path/to/d2r-rust-toolkit" }
    }
  },
  "enabledPlugins": {
    "d2r-rust-toolkit@d2r-rust-local": true
  }
}
```

Or via CLI: `claude plugin marketplace add /path/to/d2r-rust-toolkit` followed by `claude plugin install d2r-rust-toolkit@d2r-rust-local`. Because the local marketplace references the checkout in place, `git pull` updates skills on the next session start. The plugin also enables the `SessionStart` hook (`hooks/stale_branch.sh`), which fetches `origin/<default_branch>` (5 s timeout, non-interactive; disable offline via `D2R_STALE_NO_FETCH=1`) and warns if HEAD is behind or on `main` when `default_branch != main`.

## 9. Common Failure Modes and Periodic Doc Audits

| Failure Mode | Cause | Fix |
| --- | --- | --- |
| Parallel merge conflicts across lanes | Overlapping `ownedFiles` or missing Wave 0 seam | Land Wave 0 traits/stubs first; verify disjoint `ownedFiles` mechanically. |
| Green unit tests hide broken live feature | Mocked bridge/host while live path returns `Unsupported` | Require at least one live-bridge or headless E2E test per builtin/subsystem. |
| Release claims success after failed upload | Publish command piped through `tail`/`head`/`grep` | Use `set -euo pipefail`, log to file, never pipe publish commands. |
| Disk fills to 99% during multi-lane wave | Separate `CARGO_TARGET_DIR` per worktree | Share 3–4 fixed target directories and prune sync worktrees immediately. |
| Personal email leaks across dozens of commits | Repo-local `user.email` left unset | Configure repo-local noreply identity at bootstrap; run `audit_repo_identities.sh`. |
| PR bounces past 2 review cycles | Vague findings or two jobs stuffed into one PR | Enforce 2-cycle cap; merge standalone core and split follow-up issue. |

**Periodic documentation audit:** At every phase milestone and before major releases, dispatch one lane to verify that every file path, CLI flag, skill name, relative link, and status count in `docs/`, `knowledge/`, and `status/upstream-vs-fork.json` still matches code reality, then run `tools.context_budget`, `tools.context_benchmark`, `tools.layout_ratchet`, and `tools/check_upstream_status.py`.
