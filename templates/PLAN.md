# Roadmap

Target: `5andr0` D2R Rust stack (`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `d2-gateway`,
`d2r-mod-launcher`, `casc-reader-rs`) on D2R `<GAME VERSION>` (build `<BUILD>`).
Mod: `<MOD NAME>` (`<mod-id>`). Profile / rules: `<d2r34-vanilla | d2r34-extended>` / `<d2r34 | classic-113c>`.
Goal: `<one sentence>`.

This roadmap orders the work; it does not track live status. **Status lives on GitHub Issues**, one per work item,
closed by the PR that delivers it. Link open items with a query
(`is:open parent-issue:<owner>/<repo>#<milestone-issue>`) instead of duplicating status here. Size every effort in
rough lines of code (LOC), never time.

## Work items

- **One topic per lane**: one bug or feature, one branch/worktree, one PR. Split larger work behind a Wave 0 seam.
- **Lettered prefixes**: give each workstream its own sequence (`S1`, `S2` for seams/data; `G1` for server rules;
  `W1` for Wasm/UI; `R1` for realm/release). Never reuse a number.
- **One issue per item**, titled `<prefix><n>: <what>`, linked as a sub-issue of the milestone issue.
- **Blocked by** lists prerequisite items. Start an item only once all blockers are closed.
- **Lane** names the owning stream so related edits serialize instead of colliding.

## Names used in the roadmap

| Prefix | Meaning | Listed in |
|---|---|---|
| M0, M1, ... | Milestones | this file |
| `<S>` | `<seams, manifest, tables, overlays>` | this file |
| `<G>` | `<server rules, DRLG, builtins>` | `<doc>` |
| `<W>` | `<Wasm plugins, UI, HD/Legacy assets>` | `<doc>` |

## M0: `<milestone name>`

`<One sentence: exit gate proving this milestone is done.>`

| # | Work item | Rough LOC | Blocked by | Lane | Issue |
|---|---|---:|---|---|---|
| `<S1>` | `<what it delivers>` | `~300` | none | `<A>` | `<#n>` |
| `<S2>` | `<what it delivers>` | `~500` | `<S1>` | `<A>` | `<#n>` |

## Typical phases (Track A & Track B)

Turn applicable lines into issues rather than ticking them here:

0. **Bootstrap & Seams.** Pin `d2r-rust-toolkit` (`toolkit.version`), copy `.d2r-project.toml` and `templates/agents/`,
   set repo-local noreply git identity, install privacy hooks (`tools/install_hooks.py`), verify `tools/doctor.py`,
   and configure shared `CARGO_TARGET_DIR` paths. For Track B, run the table-ceiling & plugin inventory
   (`templates/port-inventory.md`) and lock `DataProfile` / `GameRules` ADRs.
1. **Data & Vertical Slice.** Export or author Tier 1 `mod.toml` (`rustkit check-manifest`, `rustkit validate`),
   verify `d2-server` boot, all-8-classes character creation, `--shared-stash` save round-trip, and 1 muted `Xvfb`
   boot (`tools/run_xvfb_client.py`).
2. **Authoritative Rules & Parity (Track B / Tier 3).** Run `templates/rule-gates-audit.sh`, add C++20/Python TSV
   goldens, wire live `ModWorldBridge` integration tests, and run `drlg_parity` + vanilla reference sweeps.
3. **Wasm Plugins, Assets & UI.** Build Tier 2 Wasm modules (`d2r-mod-sdk`), pass offline `wasm-gate` real-table fuel
   checks (`templates/wasm-mod-fuel-checklist.md`), run offline asset/particle/audio censuses, and capture 1:1 visual
   references before implementing UI panels.
4. **Upstream PRs & Sync.** Isolate generic base-stack fixes onto `upstream-pr/*` off `5andr0` `upstream/main` with
   synthetic tests and unmodified `d2r-client` compile checks.
5. **Realm & Release.** Test local PG16 + QUIC realm (`templates/local-realm-up.sh`), stamp production
   `LAUNCHER_BRAND` (`templates/brand-realm.example.json`), verify binaries (`release/verify_release_binaries.py`),
   fold `changelog.d/` (`release/changelog.py`), and publish immutable CDN paths before updating `channels/*.json`.

## Decisions

Keep architectural choices in `docs/adr/NNNN-<slug>.md` (`templates/ADR.md`) and link key records here:

- `<ADR 0001: title>`
