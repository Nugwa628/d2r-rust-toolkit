<p align="center">
  <img src="docs/images/banner.svg" alt="d2r-rust-toolkit: build, operate, and port Diablo II: Resurrected mods on the 5andr0 Rust stack with AI agents" width="100%">
</p>

<p align="center">
  <b>Build, test, operate, and port Diablo II: Resurrected mods on the 5andr0 D2R Rust stack.</b><br>
  Equal weight on <b>Track A</b> (native Rust-stack modding, testing, QUIC realms &amp; releases) and
  <b>Track B</b> (porting existing D2RLoader mods, grounded in the <b>Median XL 2012</b> case study).
</p>

<p align="center">
  <a href="https://github.com/Nugwa628/d2r-rust-toolkit/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Nugwa628/d2r-rust-toolkit/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-c8913a"></a>
  <img alt="Python 3.9+ stdlib" src="https://img.shields.io/badge/python-3.9%2B%20stdlib-3776ab?logo=python&logoColor=white">
  <img alt="5andr0 Rust stack" src="https://img.shields.io/badge/stack-5andr0%20D2R%20Rust-de5825?logo=rust&logoColor=white">
  <img alt="Linux Vulkan + Windows" src="https://img.shields.io/badge/platform-Linux%20Vulkan%20%2B%20Windows-2f6f4e">
  <a href="status/upstream-vs-fork.json"><img alt="Upstream PRs tracked" src="https://img.shields.io/badge/upstream%20PRs-46%20tracked-8b4a1a"></a>
</p>

<p align="center">
  <a href="#two-equal-tracks">Two tracks</a> ·
  <a href="#what-you-can-do">What you can do</a> ·
  <a href="#quick-start-track-a-develop-test-and-operate">Track A quick start</a> ·
  <a href="#quick-start-track-b-port-a-d2rloader-mod">Track B quick start</a> ·
  <a href="#skills-14">Skills (14)</a> ·
  <a href="#knowledge-index-20-pages">Knowledge (20)</a> ·
  <a href="#how-the-ai-workflow-works">AI workflow</a> ·
  <a href="#faq">FAQ</a>
</p>

---

## What is this?

**`d2r-rust-toolkit`** is a public, MIT-licensed knowledge base, compact skill suite, and stdlib-only Python CLI
(`rustkit`) for working on the **5andr0 Diablo II: Resurrected Rust stack** (`d2r-engine`, `d2r-client`, `d2-server`,
`d2-gateway`, `d2-proto`, `d2r-mod-launcher`, and `casc-reader-rs`).

Modeled on [Nugwa628/d2rAI-toolkit](https://github.com/Nugwa628/d2rAI-toolkit) and distilled from a full-scale port of
**Median XL 2012** to the Rust stack, this repository replaces Windows-only binary patching and Ghidra RVAs with direct
Rust-source workflows, explicit **`[UPSTREAM]` vs `[FORK]` vs `[PR OPEN]`** provenance tagging, muted headless Vulkan
`Xvfb` verification, and strict MIT/AGPL clean-room boundaries:

- **Zero Blizzard game files, extracted tables, saves, dumps, or screenshots** are stored here.
- **Zero AGPL-3.0 code** is copied from `5andr0`'s repositories or `wasm-gate`; this toolkit stays MIT-licensed and
  documents, invokes, or wraps external checkouts cleanly.
- **Python 3.9+ standard library only** (`tiktoken==0.12.0` is optional / CI-only for token-budget accounting).

<p align="center">
  <img src="docs/images/architecture.svg" alt="d2r-rust-toolkit architecture: Track A and Track B through AI agents, 14 skills, 20 knowledge pages, rustkit CLI, and the external 5andr0 Rust stack" width="100%">
</p>

## Two equal tracks

<table>
<tr>
<td width="50%" valign="top">

### 🦀 Track A — Develop, test, and operate on the Rust stack
Author Tier 1 data/overlay mods (`mod.toml`, TSV tables, strings, `[[asset_overlays]]`), Tier 2 Wasm plugins
(`d2r-mod-sdk`, 15 hostcalls, `wasm-gate` fuel checks), or Tier 3 Rust builtins (`ModPlugin`, `ModWorldBridge`,
`SessionPolicy`). Debug rendering/audio/input, benchmark frame times under muted Linux Vulkan `Xvfb`, run multi-node
QUIC + PostgreSQL 16 realms, and build signed Windows releases for `d2r-mod-launcher`.

→ [Architecture](knowledge/architecture-and-repo-graph.md) · [mod.toml](knowledge/mod-toml-reference.md) ·
[Wasm SDK](knowledge/wasm-sdk-and-fuel.md) · [Realm ops](knowledge/realm-multinode-ops.md) ·
[Launcher &amp; release](knowledge/launcher-build-release.md)

</td>
<td width="50%" valign="top">

### 📜 Track B — Port an existing D2RLoader mod
Migrate a creator-authorized D2RLoader mod (tables, strings, extended saves, C++ PluginSDK hooks, `srvdofunc` slots
`172..190`, custom UI/art, and feature mods) onto the Rust stack using the **Median XL 2012** worked case study.
Inventory and classify every mechanism into Tier 1/2/3 or engine changes, verify DRLG and gameplay parity with goldens
and rule-gates, separate clean upstream PRs, and sync `5andr0` `upstream/main` cleanly.

→ [Porting roadmap](knowledge/porting-d2rloader-mods.md) · [Mapping matrix](knowledge/d2rloader-to-rust-mapping.md) ·
[Data profiles &amp; limits](knowledge/data-profiles-vfs-and-limits.md) · [Saves](knowledge/saves-migration-and-refusals.md) ·
[Upstream PRs](knowledge/upstream-pr-and-sync-playbook.md)

</td>
</tr>
</table>

## What you can do

<table>
<tr>
<td width="50%" valign="top">

### 🧱 3-tier mod authoring &amp; validation
Validate `mod.toml` manifests (catching undocumented fields, server double opt-in, and `mods-state.json` traps) and
profile-aware Excel `.txt` tables offline with `rustkit check-manifest` and `rustkit validate`.
→ [mod.toml reference](knowledge/mod-toml-reference.md) · [Wasm SDK &amp; fuel](knowledge/wasm-sdk-and-fuel.md)

</td>
<td width="50%" valign="top">

### 🧭 Triage &amp; export a D2RLoader mod
Run read-only `rustkit triage` to detect `>511` / `>1022` stat ceilings, custom skill slots, cube ops, DLLs, and save
headers, then package clean overlays atomically with `rustkit export`.
→ [D2RLoader mapping](knowledge/d2rloader-to-rust-mapping.md) · [Feature mods](knowledge/porting-feature-mods-and-community.md)

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🧪 Verify offline first, then muted Vulkan Xvfb
Climb a 10-tier test pyramid: unit tests, C++20 TSV goldens (`run_golden.py`), 138-level DRLG parity (`drlg_parity.py`),
`wasm-gate`, and strictly muted Linux Vulkan `Xvfb` (`run_xvfb_client.py` with `D2R_AUDIO_OFFLINE=44100`).
→ [Test pyramid &amp; Xvfb](knowledge/test-pyramid-and-linux-xvfb.md) · [Display &amp; perf](knowledge/display-input-and-perf.md)

</td>
<td width="50%" valign="top">

### 🌐 Run QUIC realms &amp; signed releases
Stand up rootless PostgreSQL 16 + `d2-gateway` + multi-node `d2-server` realms (`local-realm-up.sh`), verify signed
Windows launchers &amp; PE `.rsrc` icons (`verify_release_binaries.py`), and publish immutable CDN channels safely.
→ [Realm &amp; multi-node ops](knowledge/realm-multinode-ops.md) · [Launcher &amp; release](knowledge/launcher-build-release.md)

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🔀 Upstreaming &amp; fork provenance tracking
Author clean Median-free `upstream-pr/*` branches on `5andr0` `upstream/main` with `SharedBytes` API compatibility,
run DAG-ordered sync waves, and track all 46 upstream PRs via `check_upstream_status.py`.
→ [Upstream PR playbook](knowledge/upstream-pr-and-sync-playbook.md) · [Status catalog](status/upstream-vs-fork.json)

</td>
<td width="50%" valign="top">

### 🛡️ Parallel lanes &amp; zero-leak privacy
Dispatch seams-first parallel agent lanes with independent review, enforce strict token budgets (`context_budget.py`),
and block emails, IPs, paths, secrets, and private words with `check_public.py` across `pre-commit`, `commit-msg`, and
`pre-push`.
→ [AI workflow](docs/ai-workflow.md) · [Keeping your repo clean](#keeping-your-repo-clean)

</td>
</tr>
</table>

## Three-tier extension model

Always choose the smallest tier that solves the problem (data before Wasm, Wasm before Rust builtins/engine):

| Tier | Mechanism | Best for | Key limits &amp; provenance |
|---|---|---|---|
| **Tier 1 — Data &amp; Overlays** | `mod.toml`, `.txt` TSV tables, strings JSON, `*hd.json` layouts, `[[asset_overlays]]` | Items, skills, monsters, cube recipes, drops, UI grids, HD/Legacy art, audio | Zero compiled code; `[[asset_overlays]]`, `data_profile`, and `game_rules` are **`[FORK]`** (upstream uses legacy mod folders). |
| **Tier 2 — Sandboxed Wasm** | `d2r-mod-sdk` (MIT) compiled to `wasm32-unknown-unknown`, 15 hostcalls, 8 exports | HUD widgets, loot/tooltip helpers, combat telemetry readers, portable cross-mod logic | `wasmi` fuel limits: **`10M/5M/16 MiB` `[UPSTREAM]`** vs **`100M/100M/64 MiB` `[FORK]`**; any trap permanently retires the instance (`wasm-gate` offline checks). |
| **Tier 3 — Rust Builtins &amp; Engine** | `ModPlugin` + `builtin_plugin` + `ModWorldBridge`, or crate changes in `d2r-engine`/`d2-server`/`d2r-client` | Authoritative stash/belt/vendor mutations, custom DRLG/rules, extended saves, `SessionPolicy`-gated tools | Server builtins require **double opt-in** (`builtin_plugin` + `[config.<name>] enabled = true`) **`[FORK]`**; engine edits stay in AGPL-3.0 stack repos, never here. |

## Upstream vs. fork status at a glance

Many large-overhaul capabilities (`DataProfile`, `GameRules`, `[[asset_overlays]]`, 100M Wasm fuel, 7 double-opt-in
server builtins, QUIC multi-node realms, `d2r-mod-launcher`, strict `PresentMode::Fifo` VSync, Quick Cast fixes) and
**41 open upstream PRs** currently live on fork branches rather than `5andr0` `upstream/main`.

Every knowledge page tags facts **`[UPSTREAM]`**, **`[FORK]`**, or **`[PR OPEN]`**, and
[`status/upstream-vs-fork.json`](status/upstream-vs-fork.json) tracks all 46 upstream PRs (4 merged, 41 open, 1 closed)
plus major fork-only capabilities:

```bash
python3 tools/check_upstream_status.py                      # validate schema & print summary counts
python3 tools/check_upstream_status.py --repo d2r-engine    # inspect one repository
python3 tools/check_upstream_status.py --status fork_only   # list fork-only capabilities
python3 tools/check_upstream_status.py --live               # optional live diff against GitHub via `gh`
```

## Quick start — Track A (develop, test, and operate)

Prerequisites: Linux (recommended) or Windows, Python 3.9+ (CI uses 3.12), `git`, Rust (`rustup`, `cargo`), your own
legal copy of Diablo II: Resurrected, and local checkouts of the `5andr0` Rust stack repos you are targeting.

```bash
# 1. Clone the toolkit and install git privacy hooks
git clone https://github.com/Nugwa628/d2r-rust-toolkit.git
cd d2r-rust-toolkit
python3 tools/install_hooks.py

# 2. Check local toolchain, Python, git, and optional stack prerequisites
python3 tools/doctor.py

# 3. Query knowledge sections on demand (byte-bounded, cited)
python3 -m rustkit knowledge search "WasmLimits" --format text
python3 -m rustkit knowledge get mod-toml-reference --section "1-complete-code-verified-modmanifest-schema" --format text

# 4. Validate a mod's mod.toml and TSV tables offline
python3 -m rustkit check-manifest /path/to/my-mod/mod.toml
python3 -m rustkit validate --data /path/to/my-mod

# 5. Run targeted unit tests (or muted Xvfb smoke only when offline tests cannot answer)
python3 -m unittest discover tests -p "test_upstream_status.py"
```

Register the local Claude Code plugin directly from your checkout (`.claude-plugin/marketplace.json` points at `./`, so
`git pull` updates skills in place) or point any AI agent's instruction file at
[`.agents/skills/d2r-rust-toolkit/SKILL.md`](.agents/skills/d2r-rust-toolkit/SKILL.md).

## Quick start — Track B (port a D2RLoader mod)

Before porting, verify that you have creator permission and clear licensing for every asset and plugin in the source
mod ([licensing-and-clean-room.md](knowledge/licensing-and-clean-room.md)). Note that `rustkit/` avoids module-name
collisions with `d2rAI-toolkit`'s `modkit/` so both toolkits can sit side-by-side during a port.

```bash
# 1. Triage the source D2RLoader mod tree (tables, plugins, hooks, assets)
python3 -m rustkit triage /path/to/source-d2rloader-mod

# 2. Copy the port inventory and deviations ledger templates into your port repo
cp templates/port-inventory.md /path/to/my-port/docs/PORT_INVENTORY.md
cp templates/deviations.md /path/to/my-port/docs/DEVIATIONS.md

# 3. Export a clean Rust mod directory (mod.toml + overlays + validated tables)
python3 -m rustkit export --id my-mod --source /path/to/source-d2rloader-mod --out /path/to/my-port/mods/my-mod

# 4. Run DRLG parity and golden/rule-gate verification as you port each system
python3 tools/drlg_parity.py --help
python3 tools/run_golden.py --help
python3 tools/check_deviations.py /path/to/my-port/docs/DEVIATIONS.md

# 5. Check which engine fixes are already upstream vs open PR vs fork-only
python3 tools/check_upstream_status.py --status open
```

Worked Track B lessons throughout this repo come from porting **Median XL 2012** (classic 1.13c / D2RLoader overhaul) to
the Rust stack: `DataProfile::D2r34Extended`, `GameRules::Classic113cExtended`, extended saves (`0x5844_0069`),
`rule-gates/INDEX.tsv`, C++20 `*_logic.h` goldens, 10 ported feature mods, 6 community Wasm mods, and 46 standalone
upstream PRs.

## Repo map

| Path | What's inside |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Standing rules for editing `d2r-rust-toolkit` itself |
| [`.agents/skills/`](.agents/skills/) | 14 compact skills (`<= 550` tokens each) shared by Claude Code, Codex, and Antigravity |
| [`.claude-plugin/`](.claude-plugin/) | Local plugin marketplace (`d2r-rust-local`) and plugin manifest (`d2r-rust-toolkit`) |
| [`hooks/`](hooks/) | `SessionStart` stale-branch warning hook (`hooks.json`, `stale_branch.sh`) |
| [`knowledge/`](knowledge/README.md) | 20 flat, indexed knowledge pages (8 Track A, 8 Track B, 4 Shared) |
| [`docs/`](docs/README.md) | Workflow and tool manuals (`ai-workflow`, `context-tooling`, `doctor`, `testing`, `release`) |
| [`status/upstream-vs-fork.json`](status/upstream-vs-fork.json) | Machine-checked catalog of all 46 upstream PRs and fork-only capabilities |
| [`rustkit/`](rustkit/) | Stdlib Python CLI (`knowledge`, `lane`, `tsv`, `validate`, `check_manifest`, `triage`, `export`) |
| [`tools/`](tools/) | Privacy scan, git hooks, context budgets/benchmark, layout ratchet, `doctor`, Xvfb runner, DRLG/golden/SpA1/pin helpers |
| [`release/`](release/) | `changelog.py` (`changelog.d/` folding) and `verify_release_binaries.py` |
| [`templates/`](templates/) | Agent contracts, lane/reviewer/orchestrator briefs, Tier 1/2/3 mod skeletons, realm &amp; port templates |
| [`examples/hosted-mod/`](examples/hosted-mod/) | Minimal CI smoke fixture for downstream hosted workflows |
| [`third_party/README.md`](third_party/README.md) | License ledger, MIT heritage, and explicit AGPL / BSD-3-AI / ARR exclusions |
| [`tests/`](tests/) | Stdlib `unittest` suite (`python3 -m unittest discover tests`) |

## Skills (14)

All 14 skills live in [`.agents/skills/`](.agents/skills/) and follow strict token budgets (`<= 60` tokens per
single-line description, `<= 500` tokens for the root router, `<= 550` tokens for all other skills, and zero duplicated
manual prose).

| Skill | Track | Use it for |
|---|---|---|
| [`d2r-rust-toolkit`](.agents/skills/d2r-rust-toolkit/SKILL.md) | Shared | Consumer standing router: toolkit discovery/pinning, Track A/B routing, tier discipline, privacy &amp; license rules |
| [`d2r-rust-orchestrator`](.agents/skills/d2r-rust-orchestrator/SKILL.md) | Shared | Multi-lane planning, issue triage, parallel implementers, independent review (2-cycle cap), squash merge, handoff |
| [`d2r-rust-conventions`](.agents/skills/d2r-rust-conventions/SKILL.md) | Shared | `.d2r-project.toml`, ticket branches, PR gates, `preflight` / `verify-lane`, docs-only checks, worktree hygiene |
| [`d2r-rust-data`](.agents/skills/d2r-rust-data/SKILL.md) | Shared | Authoring and validating `.txt` TSV tables, strings, cube recipes, `mod.toml`, and `[[asset_overlays]]` |
| [`d2r-rust-setup`](.agents/skills/d2r-rust-setup/SKILL.md) | Track A | Toolchain setup, `tools/doctor.py`, Cargo workspace wiring, `casc-reader-rs` / game data paths, building client/server |
| [`d2r-rust-mod-sdk`](.agents/skills/d2r-rust-mod-sdk/SKILL.md) | Track A | Tier 2 Wasm plugins (`d2r-mod-sdk`, 15 hostcalls, SWAR `tsv`/`jsonscan`, `wasm-gate`) and Tier 3 Rust builtins |
| [`d2r-rust-testing`](.agents/skills/d2r-rust-testing/SKILL.md) | Track A | 10-tier test pyramid: targeted `cargo test`, headless `d2-server`, muted Linux Vulkan `Xvfb` smoke &amp; benchmarks |
| [`d2r-rust-debug`](.agents/skills/d2r-rust-debug/SKILL.md) | Track A | Diagnosing panics, desyncs, `D2R_D2GS_CAPTURE_S2C`, `check-data`/`check-save`, shader/render faults, and perf regressions |
| [`d2r-rust-realm-release`](.agents/skills/d2r-rust-realm-release/SKILL.md) | Track A | QUIC/PG16 multi-node realm ops, `d2r-mod-launcher` branding/manifest v3, `xwin` MSVC cross-builds, signing, immutable CDN |
| [`d2r-rust-port-triage`](.agents/skills/d2r-rust-port-triage/SKILL.md) | Track B | Source D2RLoader mod inventory, license/clean-room audit, mechanism-to-tier mapping, and deviations ledger setup |
| [`d2r-rust-port-data-saves`](.agents/skills/d2r-rust-port-data-saves/SKILL.md) | Track B | `DataProfile` / `GameRules`, VFS precedence, TSV quirks, namespaced strings, save migration (`96`/`105`/`0x5844_0069`) |
| [`d2r-rust-port-gameplay`](.agents/skills/d2r-rust-port-gameplay/SKILL.md) | Track B | Porting skills, stats, formulas, cube ops, feature mods, DRLG parity sweeps, `rule-gates/INDEX.tsv`, and TSV goldens |
| [`d2r-rust-port-assets-ui`](.agents/skills/d2r-rust-port-assets-ui/SKILL.md) | Track B | HD vs Legacy 2D assets, `SpA1` sprites, FLAC/lowercase audio rules, `*hd.json` layouts, `UiMode::Classic` vs `LegacyUiCoordinator` |
| [`d2r-rust-upstream-pr`](.agents/skills/d2r-rust-upstream-pr/SKILL.md) | Track B | Authoring clean `upstream-pr/*` branches on `5andr0` `upstream/main`, `SharedBytes` API compat, DAG-ordered sync waves |

## Knowledge index (20 pages)

All 20 pages sit flat under [`knowledge/`](knowledge/README.md) so `python3 -m rustkit knowledge search|get` indexes
every single file with exact line ranges and SHA-256 provenance.

| Page | Track | What it covers |
|---|---|---|
| [`knowledge/architecture-and-repo-graph.md`](knowledge/architecture-and-repo-graph.md) | Track A | Crate boundaries, workspace dependency DAG, and runtime ownership across all 7 stack repos |
| [`knowledge/mod-toml-reference.md`](knowledge/mod-toml-reference.md) | Track A | Code-verified `mod.toml` schema, side/capability flags, and documented drift in `d2r-client/docs/modding.md` |
| [`knowledge/wasm-sdk-and-fuel.md`](knowledge/wasm-sdk-and-fuel.md) | Track A | All 15 hostcalls, 8 exports, `WasmLimits` (10M vs 100M fuel), permanent trap retirement, SWAR `tsv`/`jsonscan`, `wasm-gate` |
| [`knowledge/tier3-builtins-and-policy.md`](knowledge/tier3-builtins-and-policy.md) | Track A | Double opt-in `[config.<name>]`, all 8 builtins, `ModWorldBridge`, `SessionPolicy`, and `dev-menu` vs slash-command auth |
| [`knowledge/hd-legacy-rendering-audio.md`](knowledge/hd-legacy-rendering-audio.md) | Track A | HD data vs engine code, `SpA1`, FLAC/lowercase audio, `d2r-legacy`, WGSL + `dxbc-shader-translator`, shader/particle caches |
| [`knowledge/display-input-and-perf.md`](knowledge/display-input-and-perf.md) | Track A | Strict `PresentMode::Fifo` vs `AutoVsync`, `CachedWindowState`, Quick Cast + belt + `C2S 0x51`, 1-wide Xvfb perf protocol |
| [`knowledge/realm-multinode-ops.md`](knowledge/realm-multinode-ops.md) | Track A | QUIC/PG16 `d2-node/1`, `0xE4`–`0xE7`, 280B `d2-tickets`, `d2-ping/1`, `d2-reach`, regions/Auto, global chat, exit codes `0/75/76/78` |
| [`knowledge/launcher-build-release.md`](knowledge/launcher-build-release.md) | Track A | `d2r-mod-launcher` 5 crates, `LAUNCHER_BRAND` trap, manifest v3, decoupled SemVer, `xwin`+LLVM-19, signing, immutable CDN |
| [`knowledge/porting-d2rloader-mods.md`](knowledge/porting-d2rloader-mods.md) | Track B | 6-step porting roadmap with rough LOC scope from raw `5andr0` upstream vs fork base |
| [`knowledge/d2rloader-to-rust-mapping.md`](knowledge/d2rloader-to-rust-mapping.md) | Track B | Complete mechanism-to-tier matrix: hooks, vtables, slots `172..190`, calc codes, PluginSDK, ImGui, cube ops, dropped hacks |
| [`knowledge/data-profiles-vfs-and-limits.md`](knowledge/data-profiles-vfs-and-limits.md) | Track B | `DataProfile` vs `GameRules`, VFS precedence, no `.bin` cache, blank `*ID`/duplicate WP, namespaced strings, stat/state/lvl caps |
| [`knowledge/saves-migration-and-refusals.md`](knowledge/saves-migration-and-refusals.md) | Track B | Save formats (`96`/`105`/`05 'RD'`/`0x5844_0069` + `XSK1` + page `6->7`), `d2r_extended_save_import`, and every hard refusal |
| [`knowledge/porting-feature-mods-and-community.md`](knowledge/porting-feature-mods-and-community.md) | Track B | Concrete blueprints and traps from 10 ported feature mods and 6 community Wasm mods |
| [`knowledge/drlg-goldens-and-rule-gates.md`](knowledge/drlg-goldens-and-rule-gates.md) | Track B | `rule-gates/INDEX.tsv`, C++20 `*_logic.h` to TSV goldens, `drlg_parity.py`, vanilla ref sweeps, and BFS reachability |
| [`knowledge/upstream-pr-and-sync-playbook.md`](knowledge/upstream-pr-and-sync-playbook.md) | Track B | `upstream-pr/*` hygiene, synthetic tests, `SharedBytes` API-compat rule, DAG-ordered `sync/upstream-YYYYMMDD` waves |
| [`knowledge/licensing-and-clean-room.md`](knowledge/licensing-and-clean-room.md) | Track B | AGPL-3.0 vs MIT vs All-Rights-Reserved isolation, clean-room discipline, `[[credits]]`/`NOTICE`, and AGPL §13 |
| [`knowledge/README.md`](knowledge/README.md) | Shared | Knowledge base index, provenance tagging rules, and `rustkit knowledge` retrieval commands |
| [`knowledge/test-pyramid-and-linux-xvfb.md`](knowledge/test-pyramid-and-linux-xvfb.md) | Shared | 10-tier test pyramid, mandatory muted Linux Vulkan `Xvfb` recipe (`D2R_AUDIO=0`), driving surfaces, and baseline expectations |
| [`knowledge/debugging-and-diagnostics.md`](knowledge/debugging-and-diagnostics.md) | Shared | 11 failure classes + 32 port bug traps, env vars, `D2R_D2GS_CAPTURE_S2C`, `check-data`/`check-save`, `906`, `PatchLog` |
| [`knowledge/port-retrospective-and-lessons.md`](knowledge/port-retrospective-and-lessons.md) | Shared | Seams-first Wave 0, adversarial reviews, early all-8-classes boot, real-table `wasm-gate`, 1:1 visual checks, disk hygiene |

## How the AI workflow works

Small edits take one developer and one agent. Large feature waves or full mod ports use separated roles so context stays
clean and regressions are caught before merge:

```mermaid
flowchart LR
    Owner([Owner]) -- goals &amp; approvals --> Orch[Orchestrator]
    Orch -- scoped lane brief --> Lanes[Parallel lanes<br/>own branch + worktree]
    Lanes -- offline tests / muted Xvfb --> PR[Pull request]
    PR --> Rev[Independent reviewer<br/>max 2 fix cycles]
    Rev -- approved --> Orch
    Orch -- squash-merge --> Base[(default branch)]
    Base --> Rel[Release / Sync]
```

- **Owner** sets goals, resolves architectural decisions (ADRs), and approves anything public, paid, or destructive.
- **Orchestrator** plans phases, tracks issues, dispatches parallel lanes, squash-merges reviewed PRs, and writes
  orphan-branch handoffs — never implements directly.
- **Lanes** take one scoped job in an isolated worktree (`rustkit preflight` / `rustkit verify-lane`), run targeted tests,
  and open a PR — never merge.
- **Independent reviewer** checks diffs and evidence on a separate session with at most 2 fix cycles before splitting
  follow-ups.

Full procedure and failure modes: [`docs/ai-workflow.md`](docs/ai-workflow.md). Ready-made prompts and templates:
[`templates/`](templates/).

## Keeping your repo clean

Private work and public toolkits often live side-by-side. Install the git privacy hooks (`pre-commit`, `commit-msg`, and
`pre-push`) so sensitive data never reaches a public commit:

```bash
python3 tools/install_hooks.py                # install pre-commit, commit-msg, and pre-push hooks
python3 tools/check_public.py                 # scan files, PNG metadata, and unpushed commits
python3 tools/check_public.py --history       # scan the entire git history (runs in CI)
python3 tools/check_public.py --no-history    # scan working-tree files only
```

- Detects **emails, IPv4 addresses, local user paths, private keys/tokens, PNG metadata, and large screenshots**.
- Supports your own external **private-words list** at `~/.d2r-modkit/private_terms.txt` (or `D2RAI_PRIVATE_TERMS`),
  printing masked hits so logs never echo sensitive strings.
- Generic documentation false positives (such as RFC 5737 `192.0.2.x` example IPs and scanner test fixtures) live in
  [`check_public.allow`](check_public.allow). Private-word hits can never be allow-listed.
- Commit with a GitHub noreply email (`git config user.email "<id>+<user>@users.noreply.github.com"`).

## Requirements and boundaries

| Component | Notes |
|---|---|
| Python 3.9+ (CI tested on 3.12) | Runs all of `rustkit/`, `tools/`, `release/`, and `tests/` using the standard library only (`tiktoken==0.12.0` optional/CI-only). |
| Rust (`rustup`, `cargo`) | Needed for Track A/B Rust builds, Wasm `wasm32-unknown-unknown` plugins, and Windows cross-checks (`cargo-zigbuild` / `xwin`). |
| Linux (Vulkan + `Xvfb`) or Windows | Linux-first headless testing (`D2R_AUDIO=0`); Windows builds supported natively or via cross-compile. |
| Legal copy of Diablo II: Resurrected | Game data is read locally from your install; never committed to git. |
| Optional offline HD asset suite | For `.sprite`/`.particles`/`.model`/3D monster authoring, reference [d2rAI-toolkit](https://github.com/Nugwa628/d2rAI-toolkit) (`assetkit/`) externally rather than duplicating it here. |

Known open items explicitly marked **in-progress / unverified** across this toolkit:
1. Legacy 2D attack animation missing-weapon check (`d2r-engine` legacy animation upstream prep).
2. Community-hosting no-expiry `admin.sock` worktree (`d2-gateway` / `d2r-mod-launcher` exit-code passthrough).

## FAQ

<details>
<summary><b>Does this repository contain Blizzard game files or AGPL-3.0 code?</b></summary>

No. Game files, extracted tables, saves, dumps, and screenshots stay outside git (enforced by `.gitignore` and
`tools/check_public.py`). Source code from `5andr0`'s AGPL-3.0 repositories and `wasm-gate` is never copied here;
`d2r-rust-toolkit` stays MIT-licensed and only documents, invokes, or wraps external checkouts.
</details>

<details>
<summary><b>Should I target 5andr0 upstream/main or a fork branch?</b></summary>

For small data mods, standard Wasm plugins within `10M`/`5M` fuel, or base-stack bug fixes, target `5andr0`
`upstream/main` and contribute clean `upstream-pr/*` PRs back. For large overhaul ports needing `DataProfile`,
`GameRules`, `[[asset_overlays]]`, extended saves (`0x5844_0069`), 100M Wasm fuel, the 7 opt-in server builtins,
QUIC multi-node realms, or `d2r-mod-launcher`, check [`status/upstream-vs-fork.json`](status/upstream-vs-fork.json) to
see which capabilities and open PRs are currently fork-only.
</details>

<details>
<summary><b>Can I use d2r-rust-toolkit side-by-side with d2rAI-toolkit?</b></summary>

Yes. The Python package is named `rustkit/` specifically to avoid module-name collisions with `d2rAI-toolkit`'s
`modkit/`. Track B ports commonly keep `d2rAI-toolkit` beside this repo when inspecting legacy D2RLoader behavior or
running `assetkit` offline HD asset pipelines.
</details>

<details>
<summary><b>Can I use an AI coding agent other than Claude Code?</b></summary>

Yes. All 14 skills in `.agents/skills/` and all 20 knowledge pages in `knowledge/` are plain Markdown, and `rustkit`
is a standard CLI. Point your agent's instruction file at `.agents/skills/d2r-rust-toolkit/SKILL.md` and use
`python3 -m rustkit knowledge search|get` to pull only the sections needed for each task.
</details>

<details>
<summary><b>Can I port someone else's D2RLoader mod with Track B?</b></summary>

Only with explicit permission and clear license terms from the mod's creators and plugin authors. Check every plugin's
license before porting — All-Rights-Reserved plugins must not be copied or redistributed without a grant. See
[`knowledge/licensing-and-clean-room.md`](knowledge/licensing-and-clean-room.md).
</details>

<details>
<summary><b>Why must headless Linux Vulkan Xvfb runs stay muted (D2R_AUDIO=0)?</b></summary>

Automated client smoke and benchmark runs execute under uncontended `Xvfb` with `D2R_AUDIO=0` (verified `0` active
PulseAudio/PipeWire streams and `0` leftover processes) so unattended agent runs never hijack host audio or skew
frame-time measurements. Prefer offline `unittest` and `cargo test` whenever they can answer the question first.
</details>

## Contributing

Bug reports, upstream PR status updates, verified knowledge fixes, compact skills, and stdlib tools are welcome. Read
[`CONTRIBUTING.md`](CONTRIBUTING.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md), and [`SECURITY.md`](SECURITY.md)
before opening an issue or pull request.

## License and credits

- **Toolkit license:** [MIT License](LICENSE) © 2026 Nugwa628 and contributors.
- **Model toolkit heritage:** Modeled on and adapted from [Nugwa628/d2rAI-toolkit](https://github.com/Nugwa628/d2rAI-toolkit)
  (MIT, including merged `synpoox/d2rAI-toolkit` improvements).
- **5andr0 D2R Rust stack (AGPL-3.0 boundary):** Built for the open-source `5andr0` Rust stack (`d2r-engine`,
  `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`, `d2r-mod-launcher`, AGPL-3.0-or-later) and its MIT
  `d2r-mod-sdk`. **Zero AGPL-3.0 source code is copied into this repository**; see
  [`third_party/README.md`](third_party/README.md) for the complete license ledger and explicit exclusions.
- **Track B case study:** Worked porting lessons and parity techniques are grounded in porting **Median XL 2012**
  (originally created by **Brother Laz** and the Median XL community), with owner-authored genericized port tooling
  contributed under MIT.

---

<sub>`d2r-rust-toolkit` is an unofficial fan project. It is not affiliated with, endorsed by, or sponsored by Blizzard
Entertainment. Diablo and Diablo II: Resurrected are trademarks of Blizzard Entertainment, Inc. You need your own legal
copy of the game.</sub>
