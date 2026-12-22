# Documentation Map

Index of all workflow and tool manuals in `docs/`, plus the `rustkit/` CLI layout and how `docs/` relates to `knowledge/`. New to the toolkit? Read the [main README](../README.md) first, then pick your entry point below.

## `docs/` vs. `knowledge/`

- **`docs/` (this directory):** Operational manuals for *how to work* — AI agent orchestration, context budgets, environment diagnostics, toolkit pinning, downstream repo setup, testing workflows, and release/hosting pipelines.
- **`knowledge/` ([knowledge/README.md](../knowledge/README.md)):** Technical reference for *how the 5andr0 Rust stack works* — crate architecture, `mod.toml`, Wasm SDK/fuel, builtins, rendering/audio, display/perf, QUIC realms, launcher internals, Track B porting maps, bug traps, and port lessons, all tagged `[UPSTREAM]`, `[FORK]`, or `[PR OPEN]`.

## Start Here

| I want to... | Read |
| --- | --- |
| Wire a new Track A mod or Track B port repo to this toolkit | [downstream-setup.md](downstream-setup.md) |
| Check Python, Rust, cross-compile, Xvfb, and PG16 prerequisites | [doctor.md](doctor.md) |
| Run offline tests, muted Linux Vulkan Xvfb, `wasm-gate`, or DRLG parity | [testing.md](testing.md) |
| Understand what standing rules the consumer router enforces | [`.agents/skills/d2r-rust-toolkit/SKILL.md`](../.agents/skills/d2r-rust-toolkit/SKILL.md) |
| Inspect upstream PR vs fork-only capability status | [`status/upstream-vs-fork.json`](../status/upstream-vs-fork.json) |
| Browse technical reference pages for Track A & Track B | [`knowledge/README.md`](../knowledge/README.md) |

## Workflow and Tool Manuals (`docs/`)

| Manual | What it covers |
| --- | --- |
| [ai-workflow.md](ai-workflow.md) | Running a Rust-stack mod or port with AI agents: 4 separated roles, Wave 0 seams, disjoint `ownedFiles`, 2-cycle review cap, targeted testing, release discipline, safety, orphan-branch handoff, model tiers, and doc audits. |
| [context-tooling.md](context-tooling.md) | Using `rustkit knowledge`, `rustkit preflight`/`verify-lane`, `tools/context_budget.py`, `tools/context_benchmark.py`, and `tools/layout_ratchet.py` to keep agent context lean and verifiable. |
| [context-rule-ledger.md](context-rule-ledger.md) | Canonical single-owner ledger mapping every standing rule (privacy, license boundaries, provenance tags, lane gates, muted Xvfb, releases, token budgets) to its one owning file. |
| [doctor.md](doctor.md) | Running read-only `tools/doctor.py` across all 8 capabilities (`docs`, `data`, `rust`, `cross-win`, `game`, `xvfb`, `realm`, `port`) and reading `OK`/`MISSING`/`OPTIONAL` verdicts. |
| [toolkit-finder.md](toolkit-finder.md) | Discovering and pinning `d2r-rust-toolkit` from downstream repos and git worktrees via `D2R_RUST_TOOLKIT`, sibling walk-up, `toolkit.version`, and `templates/toolkit_boot.py`. |
| [downstream-setup.md](downstream-setup.md) | Step-by-step wiring for Track A mod and Track B port repositories: `.d2r-project.toml`, consumer `AGENTS.md`, `toolkit.version`, privacy hooks, `.claude-plugin` skills, and hosted CI. |
| [testing.md](testing.md) | Practical testing workflow: offline-first `unittest`/`cargo test`, required feature flags, `tools/run_xvfb_client.py`, `wasm-gate`, `drlg_parity.py`, `run_golden.py`, and PG16+QUIC E2E. |
| [release-and-hosting.md](release-and-hosting.md) | End-to-end release and hosting runbook: `changelog.d/` folding, `release/verify_release_binaries.py`, `tools/audit_repo_identities.sh`, `LAUNCHER_BRAND`, Azure signing + `osslsigncode` + PE `.rsrc`, immutable Cloudflare CDN, GitHub Latest assets, and AGPL §13. |

## `rustkit/` CLI Layout

`rustkit/` is a stdlib-only Python 3.9+ CLI (`python3 -m rustkit <command> ...`). Its package name is intentionally distinct from `d2rAI-toolkit`'s `modkit/` so both toolkits can coexist during Track B ports.

| Subcommand | Module | Purpose |
| --- | --- | --- |
| `knowledge search\|get` | `rustkit/knowledge.py` | Cited, byte-bounded section retrieval across `knowledge/**/*.md` and `docs/*.md` with line ranges, SHA-256, and provenance headers. |
| `preflight` / `verify-lane` | `rustkit/lane.py` | Read-only issue-lane gate checking `.d2r-project.toml`, `toolkit.version`, branch naming, literal `allowed_paths`, `changelog.d/`, final-head evidence JSON, PR linkage, and working-tree privacy scan. |
| `tsv show\|find` | `rustkit/tsv.py` | Inspect D2R Latin-1 CRLF Excel `.txt` tables, `Expansion` rows, and BBE formulas. |
| `validate` | `rustkit/validate.py` | Offline validation of `.txt` tables, cross-table refs, string keys, and limits under a Rust-stack `DataProfile`. |
| `check-manifest` | `rustkit/check_manifest.py` | Validate a `mod.toml` manifest and report `[UPSTREAM]` vs `[FORK]` feature usage. |
| `triage` *(Track B)* | `rustkit/triage.py` | Inventory a source D2RLoader mod's tables, plugins, hooks, and assets for tier classification. |
| `export` *(Track B)* | `rustkit/export.py` | Export a clean Rust-stack `d2-mod` package (`mod.toml` + overlays) with symlink/ownership safety guards. |

## Related Directories

- [`templates/`](../templates/) — Ready-made consumer `AGENTS.md`, `.d2r-project.toml`, lane/reviewer/orchestrator briefs, handoff, ADR, deviations ledger, Tier 1/2/3 mod skeletons, and realm/port templates.
- [`tools/publish_mirror.md`](../tools/publish_mirror.md) — Procedure for publishing a scrubbed, squashed public mirror of a private repo.
- [CONTRIBUTING.md](../CONTRIBUTING.md) · [SECURITY.md](../SECURITY.md) · [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md)
