> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified D2R Rust stack port audits (`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `d2r-mod-launcher`, `d2r-community-mods`)

# Porting D2RLoader Mods to the 5andr0 D2R Rust Stack

This playbook distills the complete end-to-end porting sequence from the **Median XL 2012** port (D2R 3.3 / D2RLoader 1.3.1 -> 5andr0 D2R Rust stack) into a repeatable 6-step procedure for any D2RLoader mod. Skip subsystems your target mod does not customize (for example, skip Phase 3 custom 3D models if the mod ships no custom GR2s, or skip Phase 2 C++ oracle goldens if the mod ships no gameplay DLL).

---

## 1. Rough LOC Comparison: Raw Upstream vs. Fork Base

Never size porting work in time; size every phase in rough lines of code (LOC). Starting from a fork that already contains the `[FORK]` foundation (`DataProfile`, `GameRules`, `[[asset_overlays]]`, `d2-tables::calc`, `UiAbiV1`, the 7 Tier 3 builtins, and `d2r-mod-launcher`) eliminates the bulk of the infrastructure delta:

| Step / Phase | Scope | Raw `5andr0` `[UPSTREAM]` Base | Fork Base w/ `[FORK]` Seams & Builtins | Primary Repos Touched |
|---|---|---:|---:|---|
| **Step 0: Ceiling Census & Triage** | Read-only audit of tables, assets, DLLs, saves, owner rules | `0` LOC | `0` LOC | Read-only inspection |
| **Phase 0: Bootstrap, VFS, Rules Seam & Exporter** | Workspace setup, VFS new-file overlays, `DataProfile`/`GameRules`, `export_d2mod.py` | `~2k–4.5k` LOC | `~0.5k–1k` LOC | `d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `<mod>-tools` |
| **Phase 1: Playable Vertical Slice** | 10-bit wide stats (`CAP_WIDE_STATS`), `d2-tables::calc`, extended saves/importer, namespaced strings, dynamic grids | `~5k–13.5k` LOC | `~1k–3k` LOC | `d2-proto`, `d2-server`, `d2r-engine`, `d2r-client` |
| **Phase 3: Offline Censuses & HD / VFX / Audio** *(parallel w/ P1/P2)* | M3D/animation/particle/audio censuses, `skill_identity::retail`, multi-program `entity_vfx`, generic presenter | `~6k–12k` LOC | `~1k–3k` LOC | `d2r-engine` (disjoint crates from P1) |
| **Phase 2: Authoritative Server Gameplay & DRLG Parity** | 396-row rule-gate index, C++20 oracle goldens, ruleset module, `ModWorldBridge` builtins, 138-level DRLG sweep | `~8k–22k` LOC | `~4k–14k` LOC *(depends on custom DLL rules)* | `d2-server`, `<mod>-tools` |
| **Phase 4: 1:1 UI Parity, Community Wasm & Launcher** | `UiAbiV1`, retained HUD/panels, 7 client builtin halves, 6 Wasm plugins + `wasm-gate`, native Stat Book/Wiki, Rust launcher | `~10k–35k` LOC *(+`~38k` if building launcher from scratch)* | `~3k–10k` LOC | `d2r-engine`, `d2r-client`, `d2r-community-mods`, `d2r-mod-launcher` |
| **Phase 5: Legacy 2D Parity & Broad Live Sweep** | Classic DC6 UI, 16:9 widescreen, multi-act / all-8-classes live sweep, root-cause load-time fixes, upstream PRs | `~7k–22k` LOC | `~2k–6k` LOC | `d2r-engine`, `d2r-client`, `d2-server` |

*(In the Median XL 2012 case study, net fork insertions through initial Phase 5 completion across the 4 engine/server/client/proto repos plus `d2r-mod-launcher`, `<mod>-tools`, and `d2r-community-mods` totaled ~187k LOC, including ~38.3k for the clean-room Rust launcher and ~12.1k for the standalone community Wasm repo.)*

---

## 2. End-to-End 6-Step Porting Playbook

### Step 0: Read-Only Pre-Port Ceiling Census & Triage (`0` LOC)

Before modifying a single file, clone `5andr0/{d2-proto,d2-server,d2r-engine,d2r-client}` read-only and measure the target mod against stack ceilings:

1. **Table-ceiling census:**
   - `itemstatcost.txt` rows: `<= 511` fits `[UPSTREAM]` 9-bit vanilla (`0..=510`); `512..=1022` requires `[FORK]` `DataProfile::D2r34Extended` + `CAP_WIDE_STATS`; **`> 1022` is a hard BLOCKER** requiring widening `EXTENDED_STAT_ID_BITS` beyond 10 bits.
   - `states.txt` rows: `> 255` requires `[FORK]` widened `StateMask` (`WORDS = 16`, 512 states; wire states still cap at `0xFF` via `WIRE_STATE_LIMIT`).
   - `experience.txt` max level: `> 99` requires `[FORK]` `EXTENDED_MAX_CHARACTER_LEVEL = 127`.
   - `skills.txt` / `missiles.txt`: count repurposed retail IDs `< 360`, check `srvdofunc` `172..=190`, `srvstfunc` `71..=90`, `cltdofunc` `110..=129`, `pSrvHitFunc` `61..=70`, and unremapped 1.13c poison slots.
   - `inventory.txt` & `charstats.txt`: record custom backpack/cube/stash/extra-page grid dimensions and check for zero-durability starter weapons/armor (bows/crossbows — see `[PR OPEN]` `d2-server#1`).
   - `cubemain.txt` `op` values: `1..=14`, `27` (`0x1B`), `28` (`0x1C`) are supported; custom ops (e.g., `32..=42`) require a Server PR.
2. **Asset & plugin inventory:**
   - Count brand-new asset paths absent from retail CASC, custom GR2 `.model`/`.skeleton`/`.animations`, `.particles`, `.ds1`/`.dt1`, `.flac` sounds, and D2RLoader `.dll` plugins.
   - Classify every `.dll` into: **Retire immediately** (crash/loader guards), **Tier 1 overlay/panel**, **Tier 2 Wasm**, **Tier 3 builtin**, or **Server/Engine PR** (see [d2rloader-to-rust-mapping.md](d2rloader-to-rust-mapping.md)).
3. **Lock upfront owner decisions:**
   - Licensing & AGPL-3.0 §13 public source-offer commitment + upstream-first PR policy.
   - Branch topology: untouched `upstream-main`, isolated `<mod-branch>` for mod work, and standalone `upstream-pr/<slug>` branches rooted on `upstream/main`.
   - Repo-local git noreply identity (`user.name` + `user.email`) configured on every repo at bootstrap.
   - Target `DataProfile` / `GameRules` pairing and offline save-import policy.
   - 1:1 visual reference screenshots and layout JSONs for every custom UI surface before coding UI.

---

### Step 1 (Phase 0): Workspace, VFS Overlay, Rules Seam & Exporter

1. **Workspace & Cargo hygiene:**
   - Check out sibling repos (`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `casc-reader-rs`) with per-repo `.cargo/config.toml` `[patch]` redirects (never put `[patch]` in the parent directory's `.cargo/config.toml`).
   - Share 3–4 persistent `CARGO_TARGET_DIR` paths (e.g., `target/server`, `target/client-linux`, `target/client-win`, `target/engine`) across worktrees. Never create per-worktree target directories (unchecked target proliferation filled disk to 99% during the Median XL 2012 port, requiring an 831 GB cleanup).
2. **VFS new-file overlay `[FORK]`:**
   - Wire `[[asset_overlays]]` in `d2-mod`, `d2-server-data`, and `d2r-assets` (`GameFiles::mount_mod_overlays`).
   - **Critical wiring check:** Ensure `d2r-client` actually calls `GameFiles::mount_mod_overlays` during startup before asset prep (in Median XL 2012 Phase 0 review, only unit tests mounted overlays while live startup did not).
   - Unify symlink and case-collision walker policy between `d2r-assets` and `d2-server-data` (both must fail closed on escaping symlinks and ASCII case collisions).
   - Revalidate transitive dependency chains in `d2r-assets/src/prepared.rs` whenever live overlays are mounted.
3. **`DataProfile` vs. `GameRules` seam `[FORK]`:**
   - Keep data-format/wire/save profile (`DataProfile`) strictly decoupled from gameplay rules (`GameRules`) via `RuntimeProfile`. Audit every `is_native` / `uses_d2r_data()` call site so gameplay checks route through `uses_d2r34_rules()` (319 sites audited in Median XL 2012).
4. **Canonical package exporter (`python3 -m rustkit export`, genericized from `export_d2mod.py`):**
   - Wrap the mod's existing data build output rather than rewriting existing Python/Excel generators in Rust.
   - Enforce four hard safety invariants: (a) reject symlinked source components **before** calling `Path.resolve()`; (b) require an exporter ownership marker (`# generated-by: rustkit export\n` or `# generated-by: export_d2mod.py\n`) in `mod.toml` before replacing `--out`; (c) strip junk files (`.dll`, `.pdb`, `.bin`, `.bak`, `.ds_store`) and reject POSIX/case collisions; (d) stage into a hidden sibling temp dir, self-verify (`--verify-only` / `--verify`), and swap atomically with rollback.
   - **Exit Gate:** `python3 -m rustkit export --verify-only ...` passes; a client startup integration test proves an overlay-only asset resolves through `GameFiles::active()`; adversarial code review passes.

---

### Step 2 (Phase 1): Playable Vertical Slice

1. **Wide stats & calc VM `[FORK]`:**
   - If `itemstatcost.txt` exceeds 511 rows, widen stat IDs to 10-bit (`CAP_WIDE_STATS = 1 << 11` — always yield lower bits to `[UPSTREAM]` capabilities like `CAP_REALM_PROOF = 1 << 10`) across `xtask`, `d2-tables`, `d2-items`, `d2-gs`, `d2-server`, and `d2r-client`.
   - Audit **every** `0x1D`–`0x20`, `0xA8`, `0xAA`, `0xAC`, `0x9C`, `0x9D` writer — including `death_tail.rs`, `world/transition.rs`, and `native_load.rs` — to ensure zero hardcoded vanilla widths remain (writing 10-byte vanilla `0x20` under 11-byte extended framing shifts the next stat ID into the opcode byte and triggers `unsupported D2GS world opcode 0x44`).
   - Add a unit test in `d2-tables::calc` that compiles **every non-empty formula cell** in the mod's `skills.txt` and `missiles.txt` (catches missing selectors such as `.accr` immediately — F15).
   - Verify `states.txt` row count against `StateMask` (`WORDS = 16` for up to 512 states — F10).
2. **Extended saves, stashes & offline importer `[FORK]`:**
   - Implement `D2r34Extended` (`0x5844_0069`) save/stash codecs (`extended/` subdir, max level `127`, extra storage page `6 -> 7`, `XSK1..XSKE` exact skill-point spend ledger for formula-priced `skpoints` respecs).
   - Keep legacy D2RLoader `05 'RD'` + `.d2rl` migration strictly behind the standalone `d2r_extended_save_import` CLI; refuse unimported saves at runtime.
3. **Namespaced localization & dynamic grids `[FORK]`:**
   - Load `data/local/lng/strings/<ns>/*.json` from overlays across UI, `item_catalog`, and `SkillNames::load_from_files` (prevents raw `ITEM_NONCLASSSKILL[596]` oskill tooltips).
   - Drive backpack/cube/stash grids dynamically from `inventory.txt` and apply layout `rect.scale` once on grids and slots.
4. **Exit Gate — Upgraded Headless Vertical Slice (`verify_p1_vertical_slice.py`):**
   - Single automated command verifying: server boot with `--shared-stash`, handshake, **`create-character` + save/reload round-trip for ALL 8 classes** (catches zero-durability bow/crossbow P0-2 immediately), max-level (`120`/`127`) autosave (P0-1), `0x1D` (`0..255`) / `0x1E` (`256..65535`) / `0x1F` (`>65535`) gold & stat framing (P0-4), death/corpse `0x20` framing, formula `skpoints` spend + respec across reload, `10x6`/`10x8` cube transmute, extra-page autosave, and **one quick native Linux Vulkan muted boot screenshot** (`Xvfb`, `1600x900`, `D2R_AUDIO=0`).

---

### Step 3 (Phase 3 — Parallel with Phase 1/2): Offline Censuses & HD / VFX / Audio

Because Phase 3 owns `d2r-render*`, `d2r-particles`, `d2r-animation`, and `d2r-audio` while Phase 1 owns `d2-proto`, `d2-server`, `d2r-client`, and `d2r-assets/{item,monster}_catalog.rs`, both phases execute in parallel with **zero merge conflicts** when file ownership is locked upfront.

1. **Run offline asset censuses FIRST (no GPU window needed):**
   - **`mod_m3d_kinds` `[FORK]`:** Decode and sample every `.model`, `.skeleton`, and `.animation` clip at 3 timestamps (`0.0`, mid, end) + verify textures. Catches adjacent `.skeleton` path assumptions (F6), Granny `DaIdentity` `Dimension = 4` curves (F7), and non-quadratic B-spline degrees `0/1/3` (F8).
   - **`mod_particles_census` + `particle-pack-census` `[FORK]`:** Always run **both** VM bind/600-tick (`pvm-census` `[UPSTREAM]` / `mod_particles_census`) **and** render-side packaging (`particle-pack-census`). VM bind passing does NOT guarantee render packaging passes — `particle-pack-census` caught 38 real refusals (`new_host` `xform_w2l`/`dxformdt` and `view.axisSide_int_SceneCtx`, F13).
   - **`mod_sound_census` `[FORK]`:** Decode every shipped `.flac` via Symphonia and verify every added/changed `sounds.txt` row resolves to an asset (caught 19 placeholder/missing rows in Median XL 2012, F3).
2. **Skill-identity gating & generic presenter `[FORK]`:**
   - Gate every retail skill-ID check in `d2r-render*` behind `d2r_assets::skill_identity::retail(id)` and enforce a CI regex lint forbidding un-gated `skill ==` checks (prevents F1, where 76 entry points leaked vanilla visual logic onto reused mod skill IDs `< 360`).
   - Wire multi-program + uniform-scale `entity_vfx`, `VariantTransformTable` palettes, posed mesh particle emission (`frames_indexed` — F9), and the generic `cltdofunc`/`pCltDoFunc`/`pCltHitFunc` presenter (`cltdofunc`-first with `CLIENT_ONLY` no-op creator so server-only `srvdofunc` skills still present visually — raised resolvable Median XL 2012 missile skills from 222 to 590 of 715, F5). Guard recursive sub-missiles (`A -> B -> A`) with a shared `PlanGuard` depth cap of 8.
3. **Exit Gate:** 100% custom M3D CPU+GPU stills inspected, `particle-pack-census` zero host/axis refusals, generic presenter coverage gate green against real mod `skills.txt`, and 40-skill + variant contact sheets visually verified.

---

### Step 4 (Phase 2): Authoritative Server Gameplay, Rule-Gates, Goldens & DRLG Parity

Detailed mechanics live in [drlg-goldens-and-rule-gates.md](drlg-goldens-and-rule-gates.md). At the playbook level:

1. **Mechanical Rule-Gate Index:** Run the 3 reproducible `rg` queries across `d2-server-game/src` (`d2r34_rules`, `d2r34_skill`, `skill_id_compare`), generate `docs/rule-gates/INDEX.tsv`, and close 100% of rows with an explicit disposition (`keep-113c`, `gate-d2r34`, `strip-shorthand`) before Phase 2 sign-off.
2. **C++20 Oracle -> TSV Golden Emitters:** For every non-trivial combat/item/cube/pet formula in the D2RLoader C++ plugin, compile a standalone C++20 emitter against the read-only `*_logic.h` header, stamp `# oracle <8-char-sha> <relpath>`, and lock `run_golden.py --check` into `cargo test`.
3. **Authoritative ruleset & `ModWorldBridge` builtins `[FORK]`:**
   - Implement mod rules cleanly under `d2-server-game/src/ruleset/<mod>/` with generic config-driven hooks (`mod.toml` `[config]`) rather than hardcoded mod names.
   - Enforce server-side invariants on **both** `ModWorldBridge` paths **and** native paths (e.g., shared-stash destination tab filters must run in native `Draft::transfer`/`apply_shared_stash`, not only bridge deposits).
   - **No mock-only tests:** Pair every builtin with a `LiveAreaWorldBridge` integration test (Median XL 2012 P2 gate review caught `player-pages`, `vendor-refresh`, and `dev-menu` passing hundreds of unit tests while live stubs still returned `Unsupported`).
4. **138-Level DRLG Parity Sweep:** Run `drlg_parity.py` on `--seeds 1..64 --diffs 0..2` (never seed `0`, which fails with `ZeroSeed`) alongside a vanilla reference sweep (`--seeds 1..8 --diffs 0..2`) to separate mod DS1/DT1/warp bugs (F16–F19) from pre-existing upstream baseline diffs (F20–F21), followed by an 8-neighbor SMALL-footprint BFS warp/doorway reachability audit.
5. **Exit Gate:** 100% rule-gate coverage, 100% C++ goldens passing, 0 DRLG errors / 0 severed warps, live-bridge E2E tests passing, and adversarial gate review PASS.

---

### Step 5 (Phase 4): 1:1 UI Parity, Community Wasm Plugins & Launcher

1. **1:1 visual & layout audit BEFORE coding UI:**
   - Inspect the original mod's `*hd.json` layouts and reference screenshots for every panel (inventory, charm tab, every stash tab and sub-page, embedded cube, Stat Book, Wiki, Dev Menu, launcher) before writing UI code.
   - Check whether native layout widgets already handle custom tabs (e.g., `bankexpansionlayouthd.json` `AdvancedStashSlotWidget` natively drives Median/Orbs stackable tabs — enabling the `stash-tabs` builtin duplicates them as generic grids!).
2. **UI ABI, confined FS & host panels `[FORK]`:**
   - Use `UiAbiV1` (`SetPanelTree`) and retained HUD primitives (`hud.set_layer`, `hud.spawn_floats`, `UnitBarRule`) rather than raw DXGI/ImGui hooks or Win32 layered windows.
   - Keep giant data tables (Stat Book, Wiki `wiki.tsv`) as generic native off-thread host panels (`[[reference_panels]]`) with bounded worker slots and memory budgets instead of forcing them into Wasm linear memory.
   - Anchor all `read_mod_file` and launcher staging I/O to open directory file descriptors (`openat`/`unlinkat`/`renameat` on Unix, handle-relative ops on Windows) with `create_new(true)` (`O_CREAT | O_EXCL`) and hard-link regression tests — never check-then-use path strings.
3. **Community Wasm plugins & offline `wasm-gate`:**
   - Isolate MIT and All-Rights-Reserved-With-Permission Wasm plugins in a dedicated repo (`d2r-community-mods`) separate from AGPL-3.0 `d2r-client`.
   - Run **`wasm-gate` offline against real full-size mod `.txt`/`.json` files** under production `WasmLimits` (`100M` fuel / `64 MiB` `[FORK]`, vs `5M` / `16 MiB` `[UPSTREAM]`). Use zero-copy/SWAR byte scanning (`d2r_mod_sdk::tsv` + `jsonscan`), never per-cell `String` allocations (`String::from_utf8_lossy` costs ~190 fuel/byte in `wasmi` vs ~17/byte for plain scanning).
   - Ensure the Wasm host permanently retires/unhooks any trapped instance (`[PR OPEN]` `d2-proto#1`) so a single trap cannot cascade into thousands of poisoned-mutex traps.
4. **Native cross-platform launcher (`d2r-mod-launcher`) `[FORK]`:**
   - Brand `d2r-mod-launcher` (native Linux + native Windows; no Wine/Proton wrapper UI needed once native Linux Vulkan works) using `LAUNCHER_BRAND=<brand-prod.json>` (remember: omitting `"realm"` silently builds an offline-only binary!).
5. **Exit Gate:** `wasm-gate` 0 traps on real tables; live muted native Linux Vulkan `1600x900` (`MESA_VK_WSI_DEBUG=sw`) visual proof covering every panel, every stash tab, send-to-stash, embedded cube transmute, and clean log hygiene (`0` `mod hook error`, `0` `no world bridge`, `0` `player state message lost`, `0` `unsupported D2GS world opcode`).

---

### Step 6 (Phase 5): Legacy 2D Parity & Broad All-8-Classes Live Sweep

1. **Legacy 2D (`G`-key) parity:**
   - Verify Classic DC6 UI panels, 16:9 widescreen (`LegacyAspectMode` `[FORK]`), and `G`-key hot-swap against current `[UPSTREAM]` `d2r-legacy` (note: `[UPSTREAM]` added its own `LegacyUiCoordinator` and watchdog feed; gate it behind `D2R_LEGACY_UI_COORDINATOR=1` when using fork `UiMode::Classic`).
   - Soak-test Legacy 2D for `> 130s` (catches 120s `FRAME WATCHDOG` stalls) and test zone travel + death respawn while staying in Legacy 2D.
   - *(In-progress / unverified baseline item: Legacy 2D attack-animation missing-weapon DCC check across 23,435 DCCs vs OpenDiablo2 remained open at the 2026-12-22 baseline.)*
2. **Broad multi-session muted live gameplay sweep (`gameplay-sweep` template):**
   - Run under private `Xvfb :96` (`1600x900x24`, `D2R_AUDIO=0 D2R_MUSIC=0 D2R_AUDIO_3D=0 D2R_AUDIO_STEAM=0 D2R_LOGO_VIDEO=0`, `pactl list sink-inputs` verified `0` client streams; stop `d2r-client` *before* stopping `Xvfb` to avoid `XIO: fatal IO error 2`).
   - Exercise: Acts 1–5 towns + combat (HD & Legacy), every custom Uber level, **all 8 classes** (character creation, town spawn, `player_ready()`, skill casts), Act bosses, quests, merc hire/equip/combat, cube recipes, runeword socketing (`opcode 40` refresh), `pSpell=3` permanent consumables, Nightmare/Hell transitions, and mixed/foreign `.d2s` roster scans.
3. **Dual-track triage & root-cause fixes:**
   - Route every base-stack bug or load-time bottleneck onto clean `upstream-pr/<slug>` branches off `upstream/main` first, then cherry-pick to `<mod-branch>`.
   - Fix load-time stalls at the root cause (particle catalogue cache, shader RAM LRU + translator pool, shader-pair cache) rather than adding arbitrary server grace timeouts.

---

## 3. What Proved to Be the Right Order

1. **Phase 0 seams before any feature code:** Splitting `DataProfile` vs `GameRules` (319 `is_native` sites), landing VFS overlays, and building `export_d2mod.py` first allowed Phases 1–4 (~120k LOC) to land with zero architectural rewrites.
2. **Wave 0 seam commits + disjoint `ownedFiles` for parallel lanes:** Every multi-lane wave started with a tiny compilation seam (`S0`/`L0` traits, wire opcodes, module stubs) and mechanically verified zero overlapping `ownedFiles` across worktrees — achieving **zero merge conflicts across >100 parallel implementation lanes**.
3. **Parallel Phase 1 + Phase 3:** Keeping `d2r-render*`/`d2r-particles`/`d2r-audio` strictly disjoint from `d2-proto`/`d2-server`/`d2r-client` let gameplay plumbing and HD rendering finish in parallel without collisions.
4. **Headless vertical slice & offline asset censuses before live GPU boot:** `verify_p1_vertical_slice.py`, `mod_m3d_kinds`, `mod_particles_census`, `particle-pack-census`, and `mod_sound_census` caught F2, F3, F5–F8, F10, F11, F13, and F15 automatically in minutes without manual clicking.
5. **Mechanical 396-row rule-gate index + C++20 oracle goldens in Phase 2:** Exhaustively enumerating every `skill_id` branch and locking C++ formula outputs as TSV goldens eliminated silent 1.13c vs D2R 3.4 combat drift.
6. **Adversarial spec review before coding + adversarial code review at gates:** Catching crate cycles, file-ownership gaps, `xtask` boundaries, unwired live stubs, and TOCTOU confinement escapes before merging saved entire rework waves.

---

## 4. What to Do Earlier Next Time

1. **All-8-classes character creation & spawn smoke test in Phase 1 Gate A:** Running `v2` through `p5-v4` with only a single Sorceress hid the fact that **7 of 8 classes were broken** until the broad sweep (Amazon/Druid/Necromancer crashed creation on `durability == 0` starters [P0-2]; Assassin/Barbarian/Paladin/Warlock suffered permanent input lockout on spawn [P0-3]). Put all-8-classes `create-character` + `player_ready()` into Phase 1 Gate A.
2. **One early muted native Linux Vulkan boot right after Phase 1 + Phase 3:** Waiting until after 64 Phase 4 lanes delayed catching end-to-end breaks: missing startup overlay mount, `0x20`/`0xAA` extended wire desync (`opcode 0x44`), `10x6` `rect.scale` drift, `PackageId` vs bare builtin channel slugs, and `--shared-stash` extended-header rejections.
3. **Offline real-table `wasm-gate` during plugin authoring:** Building `wasm-gate` *after* live testing led to 8,193 live Wasm traps (`OutOfFuel` -> OOB -> `unreachable` cascade on 708 KB `skills.txt` / 1.2 MB `monstats.txt` / 1.3 MB `skills.json`). Run `wasm-gate` against real mod tables before any live client launch.
4. **1:1 layout JSON & screenshot check BEFORE writing UI code:** Inventing simplified "MVP" grids for `MEDIAN`/`ORBS` tabs, Dev Menu, Wiki, Charm Inventory, `10x8` embedded stash cube, and the launcher forced 5 extra QA cycles (`v4`–`v9` + launcher redesign). Inspect original layouts and screenshots first.
5. **`upstream-pr/*` branch discipline & repo-local noreply identity from Day 1:** Authoring general engine fixes (F6–F8 Granny curves/skeletons, F16 `DS1EDIT_*`, F18 single-room maze warps, `Gfx::new_leased` Linux guard) directly on `upstream-pr/*` off `upstream/main` and setting repo-local noreply `user.email` at bootstrap avoids late extraction work and 315-commit history rewrites.
6. **Cross-repo headless online E2E gate before first release:** Booting real `d2-gateway --profile 3.4 --mods-dir` + `d2-server --mods-dir --shared-stash --game-count unlimited` and cycling Game #1 expiry -> Game #2 join catches `--mods-dir` version mismatches (`v105` vs `0x5844_0069`) and `--game-count 1` process exits before players hit them.
