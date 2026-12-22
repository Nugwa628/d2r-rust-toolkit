> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified D2RLoader -> Rust stack mapping (`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `d2r-community-mods`)

# D2RLoader to Rust-Stack Mechanism Mapping & Triage

This reference maps every **D2RLoader / PluginSDK** mechanism (D2R 3.3 build `93847`, D2RLoader 1.3.1 / PluginSDK ABI 4–5) to its **5andr0 D2R Rust stack** counterpart, enumerates D2RLoader workarounds that disappear completely, and defines the automated + manual triage workflow for an existing `<game>/mods/<Mod>/` folder.

---

## 1. Rust-Stack Mod Tiers & Profile Seams

| Layer | Mechanism | Availability | What It Covers |
|---|---|---|---|
| **Tier 1 (Declarative)** | `mod.toml` patches & overlays | `[UPSTREAM]`: `data_patches`, `raw_overrides`, `shader_overrides`, `localization_overrides` <br> `[FORK]`: `asset_overlays`, `loot_filters`, `reference_panels`, `keybinds`, `config` | Whole-folder VFS overlays, keyed TSV/JSON patches, WGSL shader swaps, loot filters, static Wiki/reference panels |
| **Tier 2 (Sandboxed Wasm)** | Core `wasmi` (`wasm32-unknown-unknown`) | `[UPSTREAM]`: `wasm_module` (`10M` init / `5M` per-call fuel, `16 MiB` RAM) <br> `[FORK]`: `wasm_client_module`, `wasm_server_module`, `capabilities`, HUD/input/subtitle hooks (`100M` fuel, `64 MiB` RAM) | Client HUD overlays, floating combat text, buff/monster displays, automap reveal, subtitle throttling, gamepad chords |
| **Tier 3 (Compiled-In Builtins)** | Rust `ModPlugin` via `builtin_plugin = "<slug>"` | `[UPSTREAM]`: `BuiltinPluginRegistry`, `HookRegistry`, `0xE9`–`0xEC` mod net <br> `[FORK]`: 7 economy/QoL/telemetry/dev builtins + extended `ModWorldBridge` | Authoritative client+server features over `0xEC` (`player-pages`, `stash-tabs`, `stash-send`, `belt-refill`, `vendor-refresh`, `combat-telemetry`, `dev-menu`) |
| **Profile / Ruleset Seam** | `data_profile` + `game_rules` in `mod.toml` | `[FORK]` (`d2-tables/src/profile.rs`, `d2-server-game/src/rules.rs`) | Extended stat/level/save/Huffman codecs (`d2r34-extended`) decoupled from authoritative combat/item rules (`classic-113c`) |

---

## 2. Complete D2RLoader -> Rust-Stack Mechanism Matrix

| D2RLoader Mechanism | Rust-Stack Target | Upstream vs. Fork | Median XL 2012 Before -> After |
|---|---|---|---|
| **Inline server hooks** (`InstallInlineHook` + 14-byte check + build RVA) | **Server PR** gated by `game_rules = "classic-113c"` (or Tier 2/3 server hook if hook exists) | `[FORK]` (`ruleset/classic_113c/*`) | 17 C++ gameplay files (`whirlwind.cpp`, `stun_len.cpp`, `charm_length.cpp`, `lob_aim.cpp`, `apple_use.cpp`, `charm_dup.cpp`, `cube_dupe.cpp`, `merc_equip.cpp`, `dodge_list.cpp`, `melt_trail.cpp`, `state_lists.cpp`, `item_level.cpp`, `dur_sync.cpp`, `item_effect.cpp`, `skill_remove.cpp`, `pet_spread.cpp`, `spirit_warp.cpp`) -> 18 Rust modules in `d2-server-game/src/ruleset/classic_113c/` + 10 TSV goldens |
| **Inline client HUD / QoL / chat hooks** | **Tier 2 Wasm** (`hud.tick`, `ui.subtitle`, `input.action`, `input.pad`) | `[FORK]` (HUD/input/subtitle hooks & `100M` fuel) | `area_level.cpp`, `vo_chat.cpp`, `map_reveal.cpp`, `overlay_keys.cpp` -> `median-xl-2012-qol` (`median_qol.wasm`) + `d2r-community-mods/map-reveal` |
| **Vtable / function-table patches** (`srvdofunc` `172..190`, `srvstfunc` `71..90`, `cltdofunc` `110..129`, `pSrvHitFunc` `61..70`) | **Server / Engine PR** — validated at boot by `slot_contract.rs`; no runtime pointer patching | `[FORK]` (`slot_contract.rs`, `skill_gates.rs`) | `srvstfunc 71` (`move_only.cpp`) -> `skill_gates.rs` (`REFUSING_START = 71`); `slot_contract.rs` hard-fails unported `172..=190` at load |
| **Custom skill / missile / AI function slots** (D2Sigma slots `172..190`) | **Not possible via Tier 1/2 Wasm yet — requires Server PR** | `[FORK]` (`slot_contract.rs` rejects `172..=190`) | Median XL 2012 uses `srvdofunc <= 152` and vanilla `monai` (`0..143`), so 0 rows triggered `172..190` |
| **Custom calc codes** (hooking `skillcalc` / `misscalc` dispatch) | **Engine / Server PR** in `d2-tables::calc` (`CalcSymbolResolver`) | `[FORK]` (`d2-proto/crates/d2-tables/src/calc.rs`) | Standard calc expressions + `.accr`/`.base`/`.mod` supported; new custom calc opcodes require Rust PR (Median XL 2012 needed none) |
| **PluginSDK services** (`ItemService`, `InventoryService`, `LifecycleService`, `InputService`, `LocalizationService`, `DataTablesService`, `ThreadService`) | **Tier 3 `ModWorldBridge` + `HookRegistry` + Tier 2 `d2r_host` imports** (`read_asset`, `read_mod_file`, `dispatch_hook`, `host_info`) | Mixed: `HookRegistry`, `read_asset`, 3 corpse bridge ops `[UPSTREAM]`; item/stash/vendor/state bridge ops + `input`/`hud`/`panel` `[FORK]` | `<mod>_core.cpp`, `devmenu.cpp`, `invtabs/`, `statbook/` -> `d2-mod/src/net.rs` (`ModWorldBridge`), `ui_abi.rs`, `d2r-mod-sdk` |
| **Config-defined plugins** (embedded default TOML `<= 1 MiB` + `d2rloader/config/*.toml`) | **`mod.toml` `[config]` table** (`ModConfig`) + per-user client JSON state for toggles | `[FORK]` (`ModManifest.config`, `BuiltinConfigStore`; `mods-state.json` is `[UPSTREAM]` for enable/order) | `*-core.toml`, `invtabs.toml`, `statbook.toml`, third-party `.toml` -> `mod.toml` `[config.<slug>]` + `belt-refill-state.json` |
| **`itemtypes.txt` alignment** (D2R fixed IDs `warl=67`, `h2h=68`, `rune=75`, ...) | **Tier 1 `[[asset_overlays]]`** — pre-aligned table carried over unchanged | `[FORK]` (`[[asset_overlays]]`, `d2r34-extended`) | D2R rows `0..108` + mod rows `109..232` mounted directly via `export_d2mod.py`; `d2-tables` resolves by `Code` + `Equiv1`/`Equiv2` |
| **Extra / plugin-owned TXT/TSV tables** (`excel/d2rloader/<plug>/`, `data/<mod>-*/*.tsv`) | **Tier 1 `[[asset_overlays]]` / `[[reference_panels]]` / Wasm `read_mod_file`** | `[FORK]` (`reference_panels`, `confined_fs`) | `catalog.tsv`, `wiki.tsv`, `statbook.txt`, `buff-hud.txt` -> `[[reference_panels]]` (`wiki.tsv`), `median-xl-2012-dev-menu/data/devmenu/catalog.tsv`, `buff-hud/buff-hud*.txt` |
| **UI layouts JSON (`*hd.json`, classic layouts)** | **Tier 1 `[[asset_overlays]]` / `[[data_patches.json]]`** + Engine support for native widgets | `[UPSTREAM]` (`data_patches.json`, `raw_overrides`); `[FORK]` (`asset_overlays`, Stat Book, Advanced Stash) | `data/global/ui/layouts/*.json` carried over verbatim; `bankexpansionlayouthd.json` `AdvancedStashSlotWidget` natively drives 1:1 stackable Median/Orbs tabs |
| **ImGui / DXGI `Present` hooks / Win32 layered windows** | **Tier 2 Wasm retained HUD** (`hud.set_layer`, `hud.spawn_floats`, `UnitBarRule`) or **Tier 3 `UiAbiV1`** (`SetPanelTree`) | `[FORK]` (`UiAbiV1`, `d2r-mod-sdk::hud`) | Layered-window `enemy-health-bars` (36 FPS bug) -> `UnitBarRule`; ImGui `floating-damage` -> `SpawnFloats`; native `devmenu.cpp` -> `SetPanelTree` |
| **Extended save format** (`05 'RD'` + `.d2rl` v2 sidecar, 16-bit stat IDs) | **`data_profile = "d2r34-extended"`** (`0x5844_0069`, 10-bit stat IDs `0..=1022`, `extended/` subdir, no sidecar) + `d2r_extended_save_import` | `[FORK]` (`d2-save/src/{d2r,offline_import,stash/extended}.rs`) | Live runtime refuses `05 'RD'`; offline CLI migrates characters + stashes atomically to `0x5844_0069` |
| **Private plugin packets (`<= 224 B`) & raw packet hooks** | **Dynamic `0xEC` mod channels** (`0xE9`–`0xEB` handshake, up to `16 KiB` wire cap; builtins stay `<= 224 B`) + `[hooks] c2s_opcodes/s2c_opcodes` | `[UPSTREAM]` (`0xE9`–`0xEC`, `OpcodeMask`); `[FORK]` (`builtin_wire/*`) | Vendor `0x38` `VSRF`, fake S2C `0x26` chat injection -> `d2-mod/src/net/builtin_wire/{belt_refill,combat_telemetry,dev_menu,pages,stash_send,stash_tabs,vendor_refresh}.rs` |
| **Cube ops** (`cubemain.txt` `op`, `useitem` dupe, ilvl > 99) | **Server PR** (`cube.rs` ops `1..=14`, `0x1B`, `0x1C`, `ITEM_LEVEL_FIELD_MAX = 127`, `ruleset/classic_113c/cube.rs`); **D2Sigma custom ops `32..42` not supported yet** | `[FORK]` (`cube.rs`, `ruleset/classic_113c/cube.rs`) | `cube_dupe.cpp`, `item_level.cpp` -> `ruleset/classic_113c/cube.rs` + `cube.rs` ilvl 127 |
| **Map / DRLG changes** (custom `.ds1`/`.dt1`, `void_floor.cpp`, HD walls) | **Tier 1 `[[asset_overlays]]`** + Engine/Server PRs (`DS1EDIT_*` strip, `Dt1Mask`, floorless height `0.0`, DRLG parity) | `[FORK]` + `[PR OPEN]` (`d2r-engine#2`, `#12`, F16/F17) | `void_floor.cpp`, `walls_hd.py`, `ds1_remap.py`, `map_tint.py` -> overlay assets + `d2r-map` F16–F18 + floorless `0.0` height |
| **Vendor stock refresh & greeting guard** | **Tier 3 builtin `vendor-refresh`** (`0xEC`, configurable `gold_cost`, 50-frame cooldown) | `[FORK]` (`builtins/vendor_refresh.rs`) | `vendor-stock-refresh` (4 hooks + companion MPQ) + `npc_greet.cpp` -> `median-xl-2012-vendor-refresh` |
| **Stash tabs & Send to Stash** (`add_shared_tabs`, `median_tabs`, `send_stash`) | **Native `AdvancedStashSlotWidget`** (`stash.materials`) + **Tier 3 builtins `stash-tabs` & `stash-send`** | `[FORK]` (`ExtendedStash`, `builtins/{stash_tabs,stash_send}.rs`) | `median-xl-2012-stash-tabs` shipped **`enabled = false`** (native `bankexpansionlayouthd.json` handles Median/Orbs 1:1); `stash-send` handles 204+ stackable codes |
| **Custom player pages / Charm Inventory** (`invtabs` / `CharmInv`, page 6 `16x16`) | **Tier 3 builtin `player-pages`** (`page_id = 6`, `16x16`, `charm_rects`) + `d2r-ui::inventory_tabs` | `[FORK]` (`builtins/player_pages.rs`, `d2-save/src/d2r.rs`) | `invtabs/` -> `median-xl-2012-player-pages` (`page_id = 6` -> disk `StoredPos::page = 7`, `charm_rects = [[0, 0, 10, 6]]`, key `I`) |
| **Auto belt refill** (`auto-belt-refill.dll`) | **Tier 3 builtin `belt-refill`** (`0xEC`, server `armor.txt`/`belts.txt` rows, opt-in `OP_SET 1`) | `[FORK]` (`builtins/belt_refill.rs`) | `auto-belt-refill` + 7 patches -> `median-xl-2012-belt-refill` (`match_first_slot = true`, 23 `never_refill` codes) |
| **Stat Book & Wiki panel** (`statbook.dll`, `wiki.cpp`) | **Native Engine UI** (`d2r-ui/src/stat_book.rs`) + **Tier 1 `[[reference_panels]]`** (`ref_panel_host.rs`) | `[FORK]` (`stat_book.rs`, `ref_panel_host.rs`) | `statbook.dll` -> native Stat Book (`settings1300.json`); `wiki.cpp` -> `[[reference_panels]]` (`key = "J"`, reads `wiki.tsv`) |
| **Legacy 16:9 widescreen** (`legacy169.dll`) | **Native Engine feature** (`LegacyAspectMode` in `d2r-render`) — **no plugin needed** | `[FORK]` (`d2r-render/src/world_host/legacy.rs`) | `D2R-Legacy169` (`legacy169.dll`) retired; built directly into Legacy 2D host |
| **HD sprite-card 8-way facing** (`sprite_dir.cpp`) | **Not needed** when mod ships 3D HD stand-in models | N/A | Median XL 2012 ships 3D HD enemy stand-ins (zero `flip/` cards) |
| **Damage overflow fix** (`damage-overflow-fix.dll`) | **Not ported as a separate plugin** (evaluate server native math if mod exceeds 8.39M single-hit fixed-point cap) | N/A | No separate plugin shipped; realistic Median XL 2012 hits stay below 1/256th `i32` cap |
| **Clear legacy fonts** (`clear_fonts.cpp`) | **Not ported yet** | N/A | No Rust counterpart at 2026-12-22 baseline |

---

## 3. D2RLoader Workarounds NO LONGER NEEDED on the Rust Stack

Retire these plugins immediately during triage — do not port them:

| Retired D2RLoader Plugin / Workaround | Why It Existed on Retail `D2R.exe` + D2RLoader | Why It Is Unnecessary on the Rust Stack |
|---|---|---|
| **`sound_guard`** (`sound_guard.cpp`) | D2RLoader's first-start `.txt -> .bin` compiler snapshot dropped mod `sounds.txt` rows (`sound_id = -1`). | `d2r-audio` reads `data/global/excel/sounds.txt` directly from the merged VFS overlay every boot; no compiler cache (`[UPSTREAM]` `d2r-audio/src/tables.rs`). |
| **`image_guard`** (`image_guard.cpp`) | Guarded retail `D2R.exe` against missing/corrupt HD image pointers crashing native loaders. | Rust asset loaders validate headers/bounds and fall back cleanly (plus `[PR OPEN]` `d2r-engine#13` / `d2r-client#9` base-icon fallback). |
| **`orig_asserts`** (`orig_asserts.cpp`) | Suppressed hardcoded Blizzard `D2R.exe` retail assertions triggered by modded table/UI counts. | Clean-room Rust engine has no retail `D2R.exe` asserts; table limits are profile-driven (`DataProfile`). |
| **`save_mode`** (`save_mode.cpp`) | Patched `D2R.exe` save reader/writer to force D2RLoader's `05 'RD'` extended mode. | Replaced by declarative `data_profile = "d2r34-extended"` (`0x5844_0069`) + standalone offline importer (`[FORK]`). |
| **`rotw_warn`** (`rotw_warn.cpp`) | Warned players about Reign of the Warlock patch/loader compatibility mismatches. | Target build & edition flags (`rotw_enabled`, `DataProfile`) are handled natively by `d2r-client`/`d2-server`. |
| **`model_cache`** (`model_cache.cpp`) | Worked around retail `D2R.exe` model-cache exhaustion/corruption under large custom HD rosters. | `d2r-engine` manages its own wgpu/CPU asset caches and prepared cache with overlay-aware live keys. |
| **`reassign_guard`** (`reassign_guard.cpp`) | Worked around retail `D2R.exe` memory/unit reassignment crashes during modded state transitions. | Not applicable to clean-room Rust `d2-server` / `d2r-client` memory management. |
| **`translation_guard`** (`translation_guard.cpp`) | Guarded retail string/localization table crashes on missing or oversized keys. | Rust `item_catalog` and `d2r-ui` parse UTF-8 JSON safely from mounted overlays with explicit key fallback. |
| **`drawcap`** (`drawcap.dll`) | Patched hardcoded retail `D2R.exe` render draw-call / sprite buffer ceilings. | `d2r-engine` uses dynamic wgpu buffers and batching (`[PR OPEN]` `d2r-engine#20`, `#24`) with no retail draw-call cap. |
| **`legacy169`** (`legacy169.dll`) | Binary-patched retail Classic 2D viewport to render 16:9 widescreen without stretching. | Built natively into `d2r-render` via `LegacyAspectMode` (`[FORK]`). |

---

## 4. D2RLoader Mod Folder Layout

A standard D2RLoader mod lives at `<game>/mods/<Mod>/`:

```text
<game>/mods/<Mod>/
├── modinfo.json                          # Copy of {"name": "<Mod>", "savepath": "<Mod>/"}
├── <Mod>.mpq/                            # Folder-style MPQ (or packed .mpq archive)
│   ├── modinfo.json                      # Authoritative modinfo read by D2R
│   └── data/
│       ├── global/
│       │   ├── dataversionbuild.txt      # Target D2R build (e.g. 93847)
│       │   ├── excel/*.txt               # RotW bank (top level) + excel/base/*.txt (LoD bank)
│       │   ├── excel/*.bin               # WARNING: discard on Rust (forces D2RLoader custom BIN set)
│       │   ├── excel/d2rloader/<plug>/   # Plugin-owned tables (e.g. invtabs/, charm-inv/)
│       │   ├── ui/layouts/*.json         # HD (*hd.json) & classic layouts
│       │   ├── tiles/, monsters/, ...    # Classic DS1/DT1/DC6/DCC/COF/animdata.d2
│       │   └── sfx/                      # Classic WAV/FLAC audio
│       ├── hd/                           # HD .model, .texture, .sprite/.lowend.sprite, .particles, .json
│       ├── local/lng/strings/
│       │   ├── *.json                    # Direct retail string overrides (collision risk)
│       │   └── <namespace>/*.json        # D2RLoader namespaced strings (`d2r:Key` + `<ns>:Key`)
│       └── <mod>-*/                      # Extra plugin data (catalog.tsv, wiki.tsv, statbook.txt)
└── d2rloader/
    ├── metadata.json                     # schemaVersion 1 + "namespace": "<ns>"
    ├── config/
    │   ├── d2rloader.toml                # [d2rcore.save_format], [d2rcore.stash], [d2rcore.items], [d2rloader.plugins]
    │   └── <plugin>.toml                 # Per-plugin user/default configs
    ├── plugins/
    │   ├── <plugin>.dll                  # Mod-scoped C++ plugins (PE RCDATA #1001 = ABI DWORD)
    │   └── <plugin>.mpq                  # Companion MPQs (art/layouts/tables for plugins)
    └── logs/<plugin>.log                 # Runtime logs (version, part on/off, hook clashes)
```

---

## 5. Automated Triage vs. Manual Classification

### 5.1 What a Read-Only Triage Script Detects Automatically

Without launching D2R or disassembling DLLs, a Python triage script scanning `<game>/mods/<Mod>/` deterministically extracts:

1. **Mod Identity & Loader Config** (`modinfo.json`, `d2rloader/metadata.json`, `d2rloader/config/d2rloader.toml`):
   - `savepath`, string `namespace`, `load_order`, and target D2R build from `data/global/dataversionbuild.txt`.
   - `[d2rcore.save_format] mode = "extended"` -> requires `[FORK]` `data_profile = "d2r34-extended"`.
   - `[d2rcore.stash] add_shared_tabs = N` -> maps to `ExtendedStash` / `stash-tabs`.
   - `[d2rcore.items]` (`item_stat_ranges`, `maximum_sockets`) and `[d2rcore.player]` legacy toggles -> check built-in `d2r-client` options.
2. **Excel Table Inventory & Extended-Profile Triggers** (`data/global/excel/*.txt` & `excel/base/*.txt`):
   - Any shipped `*.bin` files (flag for removal; Rust parses `.txt` directly).
   - **Row-count triggers:** `itemstatcost.txt` `> 511` (`d2r34-extended` required) or **`> 1022` (BLOCKER)**; `states.txt > 255`; `experience.txt` `MaxLvl > 99`; `uniqueitems.txt > 4095`; `setitems.txt > 4095`; `magicprefix`/`magicsuffix > 2047`; non-vanilla Huffman item-code characters (`!`, `$`, `&`, `+`, `-`, `@`, `^`, `A`–`T`).
   - **Function-slot & ruleset scan:** scan `skills.txt` (`srvdofunc`, `srvstfunc`, `cltdofunc`, `cltstfunc`) and `missiles.txt` (`pSrvDoFunc`, `pSrvHitFunc`, `pSrvDmgFunc`, `pCltDoFunc`, `pCltHitFunc`). Flag `172..=190` (`srvdofunc`), `71..=90` (`srvstfunc`, except `71` Move Only handled by `classic-113c`), `110..=129` (`cltdofunc`), `61..=70` (`pSrvHitFunc`) as **Server/Engine PR required**, plus unremapped 1.13c poison slots (`srvdofunc = 109` non-townportal, `srvstfunc = 64`, `cltstfunc = 82`).
   - **Cube `op` scan:** flag any non-zero `cubemain.txt` `op` outside `1..=14`, `27`, `28` (e.g., D2Sigma `32..=42` -> **Server PR required**).
   - **Calc codes & `itemtypes.txt` alignment:** flag extra `skillcalc.txt`/`misscalc.txt` rows past stock counts; verify D2R fixed `itemtypes.txt` codes (`warl=67`, `h2h=68`, `pelt=73`, `rune=75`, `hpot=77`, `scha=83`, `mcha=84`, `gem4=96`, `csch=108`).
   - **Extra tables & advanced stash parity:** list non-stock tables (`excel/d2rloader/<plug>/`, `statbook.txt`, `wiki.tsv`, `catalog.tsv`); cross-check `misc.txt` `AdvancedStashStackable == 1` against `AdvancedStashSlotWidget` nodes in `bankexpansionlayouthd.json`; diff `excel/*.txt` vs `excel/base/*.txt`.
3. **Strings & Virtual Path Hygiene:**
   - Detect `strings/<ns>/*.json` vs top-level retail overrides; count `d2r:` keys; check `gems.txt` `letter` values for missing keys and UI-key collisions (`No`, `On`).
   - Walk `data/` checking for case-insensitive path collisions, backslashes, symlinks, and junk files (`.dll`, `.pdb`, `.bak`, `.ds_store`, `thumbs.db`).
4. **Plugin DLL & Companion MPQ Scan** (`d2rloader/plugins/*.dll`, `*.mpq`, `logs/*.log`):
   - Parse PE resource `RCDATA #1001` (`D2RL_PLUGIN_MANIFEST_RESOURCE_ID`: DWORD `4` = ABI 4 / loader 1.3.1, `5` = ABI 5 / loader 1.4.0-beta).
   - Match PE imports/strings (`d3d12.dll`/`dxgi.dll` + `ImGui` or `UpdateLayeredWindow` -> Tier 2 Wasm HUD; `D2RLoaderGetPluginInfo`, embedded TOML headers) and known third-party DLL filenames (`d2rl-buff-panel.dll`, `d2rl-auto-belt-refill.dll`, `Controller QOL Updates.dll`, `d2rl-enemy-health-bars.dll`, `d2rl-ruffneckk-floating-damage.dll`, `d2rl-celestialrayone-monster-display.dll`, `d2rl-ruffneckk-vendor-stock-refresh.dll`, `d2rl-charm-inv.dll`, `legacy169.dll`, `invtabs.dll`, `statbook.dll`, `drawcap.dll`).
   - Parse `d2rloader/logs/*.log` for `[PLUGIN]`, `bytes differ`, and `part: on/off` inventories.
5. **Assets, DRLG & Saves:**
   - Validate `.sprite`/`.lowend.sprite` `SpA1` v31 headers; count `.model`, `.particles`, `.texture`, `.flac`/`.wav`, `.ds1`/`.dt1`, `.dc6`/`.dcc`/`.cof`.
   - Scan `.ds1` headers for `DS1EDIT_*` editor markers and verify `lvltypes.txt`/`lvlprest.txt` references.
   - Read bytes `0..8` of any supplied `.d2s`/`.d2i` saves (`05 00 'R' 'D'` vs `69 00 00 00` vs `69 00 'D' 'X'`) and pair `.d2rl` sidecars.

### 5.2 Manual Classification (Unknown / Custom C++ Plugins Only)

For every custom mod `.dll` not matched to an existing Rust builtin or `d2r-community-mods` crate:

1. Enumerate every hook/patch/service from source (or `d2rloader.log` part list) and assign each to exactly one bucket:
   - **Drop (Not Needed):** retail `D2R.exe` crash/memory/assert/drawcap workarounds (Section 3).
   - **Tier 1 Data / Overlay:** Excel/JSON patches, layouts, strings, loot filters, `[[reference_panels]]`, login `client.json`.
   - **Tier 2 Wasm (Client):** HUD drawing, automap labels/reveal, chat/subtitle filters, gamepad chords, hover/buff/damage displays (must fit `100M` fuel / `64 MiB` RAM in `wasm-gate`).
   - **Tier 3 Builtin (Configure Existing):** `player-pages`, `stash-tabs`, `stash-send`, `belt-refill`, `vendor-refresh`, `combat-telemetry`, `dev-menu`.
   - **Engine / Server PR:** authoritative gameplay rules, custom skill/missile/AI slots, custom calc opcodes, custom cube ops, save-format extensions.
2. Perform a **License & Clean-Room Check** on every third-party plugin before reading or porting any code (see [licensing-and-clean-room.md](licensing-and-clean-room.md)).
