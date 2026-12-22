# Context Rule Ledger

Maintainer ledger mapping every standing rule in `d2r-rust-toolkit` to its **one canonical owner**. Do not load this file during routine worker turns; consult it when editing skills, templates, or manuals so no standing rule is duplicated across files (enforced by `tools/context_budget.py`'s >=10-word duplicate-sentence check).

## 1. Canonical Rule Ownership

| Rule Cluster | Canonical Owner (Single Source of Truth) | Automated Check |
| --- | --- | --- |
| **Toolkit self-editing rules** (layout, PR checks, no game/AGPL files) | `AGENTS.md` | `tools/check_public.py`, CI |
| **Consumer discovery, Track A/B routing & 3-tier discipline** | `.agents/skills/d2r-rust-toolkit/SKILL.md` (constraints) + `docs/toolkit-finder.md` (pin rules) + `docs/README.md` (map) | `tools/toolkit_path.py`, `tools/context_budget.py` |
| **Privacy, PII, private-words list & git hooks** | `docs/ai-workflow.md` §6 (policy + `--root` hook install) + `tools/check_public.py` (enforcement) | `pre-commit`, `commit-msg`, `pre-push`, CI `--history` |
| **AGPL-3.0 / MIT / BSD-3-AI / ARR license & clean-room boundaries** | `knowledge/licensing-and-clean-room.md` + `third_party/README.md` | Manual/reviewer gate |
| **`[UPSTREAM]` / `[FORK]` / `[PR OPEN]` & unverified provenance tags** | `knowledge/README.md` (tagging rules) + `status/upstream-vs-fork.json` (machine-checked catalog) | `tools/check_upstream_status.py` |
| **Issue lanes, branches, literal scope, `preflight` & `verify-lane`** | `.agents/skills/d2r-rust-conventions/SKILL.md` (mandatory checks) + `docs/context-tooling.md` (CLI/JSON contract) | `rustkit/lane.py` |
| **Orchestration, Wave 0 seams, disjoint `ownedFiles`, 2-cycle review cap, squash merge, orphan handoff** | `.agents/skills/d2r-rust-orchestrator/SKILL.md` (triggers) + `docs/ai-workflow.md` §§1–7 (procedure) + `templates/{orchestrator,lane,reviewer}-prompt.md`, `templates/handoff.md` | `tools/context_budget.py`, reviewer gate |
| **Offline-first testing, 10-tier pyramid & mandatory muted Linux Vulkan Xvfb** | `knowledge/test-pyramid-and-linux-xvfb.md` (pyramid, Xvfb recipe, driving surfaces, baseline) + `docs/testing.md` (practical runbook) + `.agents/skills/d2r-rust-testing/SKILL.md` (mandatory guardrails) | `tools/run_xvfb_client.py` tests |
| **Release approval, `changelog.d/`, signing, `LAUNCHER_BRAND`, immutable CDN & AGPL §13** | `docs/release-and-hosting.md` (runbook) + `knowledge/launcher-build-release.md` (internals) + `.agents/skills/d2r-rust-realm-release/SKILL.md` (mandatory gates) | `release/changelog.py`, `release/verify_release_binaries.py`, `tools/audit_repo_identities.sh` |
| **Upstream PR separation, `SharedBytes` compat & DAG-ordered sync waves** | `knowledge/upstream-pr-and-sync-playbook.md` + `.agents/skills/d2r-rust-upstream-pr/SKILL.md` | `tools/check_public.py`, cross-repo compile check |
| **Environment & toolchain capability verification** | `docs/doctor.md` + `tools/doctor.py` | `tests/test_doctor.py` |
| **Downstream repo wiring & `--portability` hygiene** | `docs/downstream-setup.md` + `templates/d2r-project.example.toml` + `templates/agents/AGENTS.md` | `tools/check_public.py --portability`, `hosted-mod.yml` |
| **Skill/template token caps, retrieval budgets & Markdown layout caps** | `docs/context-tooling.md` §§3–5 + `docs/context-budget-exceptions.json` | `tools/context_budget.py`, `tools/context_benchmark.py`, `tools/layout_ratchet.py` |

## 2. Skill-to-Manual Delegation Map (14 Skills)

Skills under `.agents/skills/<name>/SKILL.md` hold only non-negotiable constraints, acceptance checks, and exact heading pointers (`<= 500` tokens for root router, `<= 550` tokens for domain skills, zero sibling `reference.md` files). Technical prose and command catalogs stay in their canonical destinations:

| Skill | Track | Canonical Technical / Workflow Destinations |
| --- | --- | --- |
| `d2r-rust-toolkit` | Shared | `docs/toolkit-finder.md`, `docs/README.md`, `docs/ai-workflow.md` §6, `knowledge/README.md` |
| `d2r-rust-orchestrator` | Shared | `docs/ai-workflow.md`, `knowledge/port-retrospective-and-lessons.md`, `templates/{orchestrator,lane,reviewer}-prompt.md`, `templates/handoff.md` |
| `d2r-rust-conventions` | Shared | `docs/context-tooling.md`, `docs/ai-workflow.md` §3, `templates/d2r-project.example.toml` |
| `d2r-rust-data` | Shared | `knowledge/mod-toml-reference.md`, `knowledge/data-profiles-vfs-and-limits.md`, `rustkit/{tsv,validate,check_manifest}.py` |
| `d2r-rust-setup` | Track A | `docs/doctor.md`, `docs/downstream-setup.md`, `knowledge/architecture-and-repo-graph.md` |
| `d2r-rust-mod-sdk` | Track A | `knowledge/wasm-sdk-and-fuel.md`, `knowledge/tier3-builtins-and-policy.md`, `knowledge/mod-toml-reference.md` |
| `d2r-rust-testing` | Track A | `docs/testing.md`, `knowledge/test-pyramid-and-linux-xvfb.md`, `knowledge/display-input-and-perf.md` |
| `d2r-rust-debug` | Track A | `knowledge/debugging-and-diagnostics.md`, `knowledge/test-pyramid-and-linux-xvfb.md` |
| `d2r-rust-realm-release` | Track A | `docs/release-and-hosting.md`, `knowledge/realm-multinode-ops.md`, `knowledge/launcher-build-release.md` |
| `d2r-rust-port-triage` | Track B | `knowledge/porting-d2rloader-mods.md`, `knowledge/d2rloader-to-rust-mapping.md`, `knowledge/licensing-and-clean-room.md` |
| `d2r-rust-port-data-saves` | Track B | `knowledge/data-profiles-vfs-and-limits.md`, `knowledge/saves-migration-and-refusals.md` |
| `d2r-rust-port-gameplay` | Track B | `knowledge/porting-feature-mods-and-community.md`, `knowledge/drlg-goldens-and-rule-gates.md` |
| `d2r-rust-port-assets-ui` | Track B | `knowledge/hd-legacy-rendering-audio.md`, `knowledge/display-input-and-perf.md` |
| `d2r-rust-upstream-pr` | Track B | `knowledge/upstream-pr-and-sync-playbook.md`, `status/upstream-vs-fork.json` |

## 3. Automated Context Contract Gates

| Gate | Rule Enforced | Implementation |
| --- | --- | --- |
| **Cited retrieval** | Verbatim source lines, 1-based line range, SHA-256, provenance header, byte-bounded pagination | `rustkit/knowledge.py` |
| **Lane preflight** | `.d2r-project.toml`, `toolkit.version`, clean toolkit, ticket branch, current base, literal `allowed_paths` | `rustkit preflight` (`rustkit/lane.py`) |
| **Lane delivery** | Clean tree, `changelog.d/` fragment, final-head evidence JSON, open PR linkage, working-tree privacy scan | `rustkit verify-lane` (`rustkit/lane.py`) |
| **Budget & dedup** | Token ceilings (`60`/`500`/`550`/templates), stale exception check, >=10-word duplicate sentence detector | `tools/context_budget.py` |
| **Retrieval benchmark** | Scripted Track A & B reads fit `<= 2,000` cumulative retrieval tokens with all evidence markers present | `tools/context_benchmark.py` |
| **Layout hygiene** | Markdown size (`<= 60 KB`), line length (`<= 2,000 B`), zero dangling paths, zero unindexed docs | `tools/layout_ratchet.py` |
