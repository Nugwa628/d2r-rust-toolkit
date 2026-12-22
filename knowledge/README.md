# Knowledge Base Index

> Scope: Shared | Status: Index & Provenance Rules | Baseline: 2026-12-22
> Applies to: `d2r-rust-toolkit` (`rustkit knowledge`) for the 5andr0 Diablo II: Resurrected Rust stack (`d2r-engine`, `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`, `d2r-mod-launcher`, `casc-reader-rs`).

All 20 knowledge pages sit flat in `knowledge/` (no unindexed `reference/` subdirectories) so `rustkit knowledge` indexes every section with exact 1-based line ranges, SHA-256 digests, and provenance headers. For workflow, setup, and tool manuals, see [`docs/README.md`](../docs/README.md).

## Track A — Develop, Test, and Operate (8 Pages)

| Page | Covers |
| --- | --- |
| [`architecture-and-repo-graph.md`](architecture-and-repo-graph.md) | Crate boundaries across all 7 repos, acyclic dependency DAG, sibling `.cargo/config.toml` overrides, and standalone clone traps. |
| [`mod-toml-reference.md`](mod-toml-reference.md) | Code-verified `ModManifest` schema, resolution semantics, `[hooks]`/`[config]`/`[[asset_overlays]]`, and documented drift in `d2r-client/docs/modding.md`. |
| [`wasm-sdk-and-fuel.md`](wasm-sdk-and-fuel.md) | All 15 hostcalls, 8 exports, `WasmLimits` (`10M`/`5M`/`16 MiB` `[UPSTREAM]` vs `100M`/`100M`/`64 MiB` `[FORK]`), SWAR `tsv`/`jsonscan`, `gen_mod_sdk.py` drift, and `wasm-gate`. |
| [`tier3-builtins-and-policy.md`](tier3-builtins-and-policy.md) | Double opt-in server builtins, all 8 builtin slugs, `ModWorldBridge`, `SessionPolicy`, and the `dev-menu` vs debug slash-command auth split. |
| [`hd-legacy-rendering-audio.md`](hd-legacy-rendering-audio.md) | HD data-only vs engine code, `SpA1` sprites, FLAC/lowercase audio rules, `d2r-legacy`, WGSL + `dxbc-shader-translator` caches, and open legacy weapon check. |
| [`display-input-and-perf.md`](display-input-and-perf.md) | Strict `PresentMode::Fifo` vs `AutoVsync`, `CachedWindowState`, Quick Cast + belt + `C2S 0x51`, 1-wide Xvfb benchmark protocol, and 6 non-regression rules. |
| [`realm-multinode-ops.md`](realm-multinode-ops.md) | QUIC/PG16 `d2-node/1`, ALPNs, `0xE4`–`0xE7`, 280-byte `d2-tickets`, `d2-ping/1`, `d2-reach`, regions/Auto, global chat, exit codes `0/75/76/78`, `D2SG`/`D2SR`/`D2JR`, and open no-expiry worktree. |
| [`launcher-build-release.md`](launcher-build-release.md) | `d2r-mod-launcher` 5 crates, `LAUNCHER_BRAND` offline trap, manifest v3, decoupled SemVer, `xwin` + LLVM-19 + `lib.exe` shim, Azure signing + `osslsigncode`, PE `.rsrc`, and immutable CDN. |

## Track B — Port a D2RLoader Mod (8 Pages)

| Page | Covers |
| --- | --- |
| [`porting-d2rloader-mods.md`](porting-d2rloader-mods.md) | End-to-end 6-step porting roadmap with rough LOC sizing from raw `5andr0` upstream vs a fork base (worked case study: Median XL 2012). |
| [`d2rloader-to-rust-mapping.md`](d2rloader-to-rust-mapping.md) | Complete mechanism-to-tier matrix: hooks, vtables, `srvdofunc` slots `172..190`, calc codes, PluginSDK, ImGui, cube ops, and dropped workarounds. |
| [`data-profiles-vfs-and-limits.md`](data-profiles-vfs-and-limits.md) | `DataProfile` vs `GameRules`, VFS precedence, no `.bin` cache, blank `*ID`/duplicate WP handling, namespaced strings + `No`/`On` rune-letter trap, and 10-bit stat / 512-state / lvl-127 ceilings. |
| [`saves-migration-and-refusals.md`](saves-migration-and-refusals.md) | Save codecs (`96`/`105`/`05 'RD'`/`0x5844_0069` + `XSK1` trailer + extra pages `6`/`7`), `d2r_extended_save_import`, and every hard refusal. |
| [`porting-feature-mods-and-community.md`](porting-feature-mods-and-community.md) | Concrete implementation blueprints and traps from 10 ported feature mods and 6 standalone community Wasm plugins. |
| [`drlg-goldens-and-rule-gates.md`](drlg-goldens-and-rule-gates.md) | Mechanical 3-`rg` `rule-gates/INDEX.tsv` audit, C++20 `*_logic.h` to TSV goldens, `drlg_parity.py`, vanilla reference sweeps, and BFS reachability. |
| [`upstream-pr-and-sync-playbook.md`](upstream-pr-and-sync-playbook.md) | `upstream-pr/*` hygiene, synthetic tests, `SharedBytes` cross-repo API-compat rule, DAG-ordered `sync/upstream-YYYYMMDD` waves, and non-destructive email rewrites. |
| [`licensing-and-clean-room.md`](licensing-and-clean-room.md) | AGPL-3.0 vs MIT vs All-Rights-Reserved isolation, clean-room boundaries, `[[credits]]`/`NOTICE`, and AGPL §13 compliance. |

## Shared — Verification, Debugging, and Lessons (4 Pages)

| Page | Covers |
| --- | --- |
| [`README.md`](README.md) | This index, provenance tagging rules, `rustkit knowledge` retrieval commands, and `status/upstream-vs-fork.json` usage. |
| [`test-pyramid-and-linux-xvfb.md`](test-pyramid-and-linux-xvfb.md) | 10-tier test pyramid, mandatory muted Linux Vulkan `Xvfb` recipe, driving surfaces (`D2R_HAND`, `serve-control`, `dev-menu`, slash commands), and pre-existing test baseline. |
| [`debugging-and-diagnostics.md`](debugging-and-diagnostics.md) | Symptom-to-fix playbook across all 11 failure classes + high-signal port bug traps, env-var reference, `D2R_D2GS_CAPTURE_S2C`, `check-data`/`check-save`, `906` logs, and `PatchLog`. |
| [`port-retrospective-and-lessons.md`](port-retrospective-and-lessons.md) | Engineering retrospective from the Median XL 2012 port: seams-first Wave 0, adversarial review catches, false claims caught by real tests/visual checks, and what to do earlier next time. |

## Provenance Tagging Rules

Large-overhaul capabilities (`DataProfile`, `GameRules`, `[[asset_overlays]]`, 100M Wasm fuel, 7 double-opt-in server builtins, QUIC multi-node realms, `d2r-mod-launcher`) and 41 upstream PRs currently live on fork branches rather than `5andr0` `upstream/main`. Every stack fact, limit, flag, or runtime behavior in `knowledge/` and `status/` MUST carry one of these tags plus the verifying crate/file or run:

| Tag | Meaning |
| --- | --- |
| `[UPSTREAM]` | Present and verified on `5andr0` `upstream/main`. |
| `[FORK]` | Present only on a mod fork branch (or standalone fork repo such as `d2r-mod-launcher`). |
| `[PR OPEN]` | Submitted as an open standalone PR against `5andr0` `upstream/main`; not yet merged upstream. |

**Unverified / in-progress rule:** Mark any work whose verification or review is incomplete explicitly as **in-progress / unverified** rather than stating it as settled fact. At the 2026-12-22 baseline, two active items carry this marker across the toolkit:
1. Legacy 2D attack animation missing-weapon check (`d2r-engine` / `d2r-client` legacy animation prep; release push held pending 23,435-DCC comparison against OpenDiablo2).
2. Community-hosting no-expiry `admin.sock` worktree (`d2-gateway` / `d2r-mod-launcher` exit-code passthrough; fixes committed after security review, awaiting re-review and merge).

## Querying Knowledge with `rustkit knowledge`

Pull only the section your task needs instead of loading full manuals into context. Run from the toolkit root (or pass `--root /path/to/d2r-rust-toolkit`):

```bash
# Search across all knowledge/**/*.md and docs/*.md (default --limit 5, --max-bytes 8000)
python3 -m rustkit knowledge search "D2R_AUDIO_OFFLINE" --limit 3 --format text

# Fetch one specific section by heading title or anchor (docs/<stem> also supported)
python3 -m rustkit knowledge get test-pyramid-and-linux-xvfb --section "Mandatory Muting" --format text
python3 -m rustkit knowledge get docs/testing --section "Offline Tests First" --format text

# Paginate a large section when output ends with `Continue with --start-line <N>.`
python3 -m rustkit knowledge get debugging-and-diagnostics --section "Diagnostics and Environment" --start-line 65 --format text
```

- `--format text` omits JSON wrapper overhead while retaining `source#anchor:start-end`, document `sha256`, top-of-file provenance lines, verbatim source text, and `next_line` pagination.
- Exit codes: `0` found, `1` no match within budget, `2` invalid path, ambiguous section, or `--max-bytes` too small.

## Tracking Upstream PRs and Fork Capabilities

[`status/upstream-vs-fork.json`](../status/upstream-vs-fork.json) is the machine-checked ledger of all 46 upstream PRs (4 merged, 41 open, 1 closed) and major fork-only capabilities across `d2-proto`, `d2-server`, `d2-gateway`, `d2r-engine`, `d2r-client`, and `d2r-mod-launcher`. Validate or filter it with:

```bash
python3 tools/check_upstream_status.py                      # validate schema and print summary counts
python3 tools/check_upstream_status.py --repo d2r-engine    # filter by repository
python3 tools/check_upstream_status.py --status fork_only   # list fork-only capabilities
python3 tools/check_upstream_status.py --live               # optional live check against GitHub via `gh`
```
