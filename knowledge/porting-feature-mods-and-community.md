> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified feature-mod & community Wasm audits (`d2-proto`, `d2-server`, `d2r-client`, `d2r-community-mods`)

# Porting Feature Mods & Community Wasm Plugins

This reference provides blueprints, exact `[config]` schemas, client/server/wire splits, and production traps for all **10 Median XL 2012 feature mods** and all **6 standalone community Wasm plugins**, plus the mandatory offline **`wasm-gate`** fuel harness. All 10 feature mods and 6 community Wasm plugins rely on **`[FORK]`** capabilities (`ModManifest` v2, `ModWorldBridge` extensions, `builtin_wire`, `UiAbiV1`, `[[loot_filters]]`, namespaced strings, or Wasm HUD/subtitle/input hooks).

---

## 1. Median XL 2012 Feature Mods (10 Packages) `[FORK]`

### 1.1 `dev-menu` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `d2-server-data/src/builtins/dev_menu.rs` + `d2-server/src/dev_menu_accounts.rs` + `live_world_mod/dev_spawn.rs`; Client `d2r-client/src/mods/dev_menu.rs` (`UiAbiV1` `SetPanelTree`, 5 tabs); Wire `builtin_wire/dev_menu.rs` (`0xEC`: `OP_SPAWN`, `OP_TRAVEL`, `OP_TRAVEL_UBER`, `OP_SET_LEVEL`, `OP_SET_STAT`, `OP_UNLOCK_WAYPOINTS`, `OP_COMPLETE_QUESTS`, `OP_REPLY`; 10-frame cooldown).
- **Config & Keybinds:** `[config.dev-menu] enabled = true`, `[[config.dev-menu.uber_levels]]` (16 ubers); bundles `data/devmenu/catalog.tsv`; keybinds `Ctrl+F12` / `F12`.
- **Debug slash commands (`[PR OPEN]` `d2-server#3`, `d2r-client#11`):** Host-gated `/god`, `/gold`, `/level`, `/killall`, `/heal` route over `C2S 0x15 Say` (must include a dead-player guard on `/heal` and `/god`).
- **Traps:**
  1. **Authorization:** Allowed in `SessionPolicy::LocalHost` (`SinglePlayer` / `LanHost` host seat); fail-closed on `ServerManaged` realms unless the 280B Ed25519-signed `JoinTicket` carries `FLAG_DEV_MENU` (`0x08`) AND server `DevMenuAccounts` allowlist permits the account (`[dev-menu:audit]` logged) — never sniff TCP port 4000.
  2. **Dual License:** `catalog.tsv` embeds mod item/level names -> must carry `license = "MIT AND LicenseRef-Median-XL-2012-Content"`.
  3. **Catalog Bounds:** `MAX_CATALOG_BYTES = 8 MiB`, `CATALOG_FORMAT = 4` (`I`, `K`, `L`, `U`, `X` lines), `MAX_RUNES = 6`.
  4. **Realm Manifest Digest:** Because `side = "both"`, shipping `dev-menu` in client releases requires ensuring hub/realm `--manifest-sha256` matches (or auto-deriving manifest digests).

### 1.2 `lootfilter` (Tier 1 `[[loot_filters]]`, `side = "client"`, `client_only = true`, `required = false`)
- **Split:** Client-only (`d2r-client/src/mods.rs` feeds `d2r-client/src/loot/`). Note: standalone `advanced.json` / `item.filter` in the user settings directory is **`[UPSTREAM]`**, while bundling via `mod.toml` `[[loot_filters]]` is **`[FORK]`**.
- **Config:** Generated table-driven (`median_lootfilter.py`: `--gold-hide-below 500`, `--gold-big 25000`, `--max-bases 64`) into `data/loot-filters/median_advanced.json`.
- **Hard Client Caps & Traps:** `MAX_RULES = 256`, `MAX_SCRIPT_BYTES = 128 KiB`, `MAX_FILE_BYTES = 1 MiB`, `MAX_STATS = 32`, `MAX_TEXT = 512`, **UTF-8 with NO BOM**, zero duplicate JSON keys, and shadowed rules fail verification (`_shadow_errors`).

### 1.3 `qol` (Tier 2 Wasm, `wasm_client_module = "median_qol.wasm"`, `side = "client"`, `client_only = true`)
- **Split:** Client Wasm only (`capabilities = ["hud", "world_read"]`). Hooks `hud.tick` (After), `ui.subtitle` (Before — returns `CANCEL_BIT = 0x8000_0000` to suppress voice subtitles), and `lifecycle.world_enter/leave`. Reads `data/global/excel/levels.txt` via `host_read_asset`.
- **Behavior:** Displays current area level (`area_level.rs`) and throttles repetitive NPC voice lines (`vo_chat.rs`: `baallaugh1` 30s, `sol_overhere`/`sol_helpus` 5s).
- **Traps:** Wasm has no wall clock — maintain a monotonic `Clock` driven by frame `dt_seconds` starting at `1 ms` (clamped at a 10s step). Throttled lines must **not** extend the cooldown window, and `teardown` must clear the HUD layer.

### 1.4 `stash-tabs` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `builtins/stash_tabs.rs`; Client `d2r-client/src/mods/stash_tabs.rs` + `d2r-ui::stash_tabs`; Wire `builtin_wire/{stash_tabs,pages}.rs` (`Hello/Welcome/TabList/Switch/SwitchDone/Move/MoveDone`, `<= 224 B`).
- **Config:** `[config.stash-tabs] enabled = false`, `tabs` definitions (e.g., `Median` `10x10` `allow = "thng,hpot,poti"`, `Orbs` `10x10` `allow = "asaa"`).
- **CRITICAL TRAP:** Shipped **`enabled = false`** when `bankexpansionlayouthd.json` already authors custom stackable tabs natively via `AdvancedStashSlotWidget` backed by `stash.materials`. Setting `enabled = true` duplicates those tabs as generic free-grid tabs! Only set `enabled = true` for mods that want extra non-stackable named grid tabs (type filter lists `<= 60 B`, tab names `<= 32 B`, grids `<= 16x16`; ensure destination tab filters run in native `Draft::transfer`/`apply_shared_stash`, not only bridge deposits).

### 1.5 `stash-send` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `builtins/stash_send.rs` + Client `d2r-client/src/mods/stash_send.rs` (both enforce burst `40` / `100 ms` refill token bucket, `TAB_MATERIALS = 255`); Wire `builtin_wire/stash_send.rs` (`OP_REQUEST = 1`, `OP_REPLY = 2`).
- **Config:** `[config.stash-send] enabled = true`, `stackable_pages = [3, 4]`, `stackable_codes = [...]` (204+ RotW stackable codes).
- **Traps:**
  1. **`_` -> `@` `AT_CODES` mapping:** `bankexpansionlayouthd.json` encodes `@` in item codes as `_`; the exporter must map `_` back to `@` and assert exact set equality against `misc.txt` `AdvancedStashStackable == 1`.
  2. **`PackageId` channel lookup:** Client builtins must bind their package ID via `ctx.plugin_id()` (`d2r-client/src/mods/package.rs`) because `0xEC` channels are keyed by full package ID (`median-xl-2012-stash-send`), NOT the bare builtin slug (`"stash-send"`).
  3. **Named-tab backing page:** Always transmit `wire_send_page(tab)` (`tab.page`), not 0-based `tab.tab` (which misrouted sends to shared pages `0`/`1` instead of `3`/`4`).

### 1.6 `player-pages` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `builtins/player_pages.rs` (`EXTRA_PAGE_IDS = 5..=6`, `1..=16 x 1..=16`, up to 16 non-overlapping `charm_rects`, 8/s token bucket, max 256 peers); Client `d2r-client/src/mods/player_pages.rs` + `d2r-ui::inventory_tabs`; Wire `builtin_wire/pages.rs` (`Hello/Welcome/Layout/Move/MoveDone`).
- **Config & Keybind:** `[config.player-pages] enabled = true`, `pages = [{ page_id = 6, cols = 16, rows = 16, name = "Charms", charm_rects = [[0, 0, 10, 6]] }]`; keybind `open-charm-tab` (`"I"`).
- **Traps:** Engine page `6` serializes on disk as **`StoredPos::page = 7`** (`EXTENDED_CUSTOM_STORED_PAGE`, requires `d2r34-extended` saves). UI projection must render only the active `10x6` charm lease rect, not the full `16x16` backing grid.

### 1.7 `belt-refill` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `builtins/belt_refill.rs` (tracks emptied belt slots per frame, moves matching potion from backpack via `ModWorldBridge::move_item`); Client `d2r-client/src/mods/belt_refill.rs` (persists per-character opt-in in `<config_root>/mods/belt-refill-state.json`, re-sends on world enter); Wire `builtin_wire/belt_refill.rs` (`OP_SET = 1`, `OP_QUERY = 2`, `OP_STATUS = 0x81`).
- **Config & Keybinds:** `[config.belt-refill] enabled = true`, `match_first_slot = true`, `never_refill = [...]` (23 elixir/special codes); keybinds `refill-belt`, `snapshot-belt-columns`.
- **Traps:** Belt row counts come directly from server `armor.txt` / `belts.txt` (eliminating D2RLoader's hardcoded vanilla belt-code bug). Players are **opted-out by default** until the client transmits `OP_SET 1`.

### 1.8 `vendor-refresh` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `builtins/vendor_refresh.rs` (calls `ModWorldBridge::vendor_reroll`, preserves player-sold items, emits `mod:vendor-refresh.rerolled`); Client `d2r-client/src/mods/vendor_refresh.rs`; Wire `builtin_wire/vendor_refresh.rs` (`0x01 RequestReroll`, `0x02 RerollReply`).
- **Config:** `[config.vendor-refresh] enabled = true`, `gold_cost = 0` (configurable up to `i32::MAX`).
- **Traps:** Server enforces a strict **50-frame (2s) cooldown** (`STATUS_RATE_LIMITED = 5`, mirrored at `2000 ms` on client) and silently drops malformed frames.

### 1.9 `runeletters` (Tier 1 `[[asset_overlays]]`, `side = "client"`, `required = false`)
- **Split:** Client-only overlay (`dependencies = ["median-xl-2012"]`, `data_profile = "d2r34-extended"`) shipping `data/local/lng/strings/median-xl-2012-runeletters/rune_letters.json` generated by `rune_letters_pack.py`.
- **Two Traps:** (1) `[[localization_overrides]]` is ignored by `d2r-assets/src/item_catalog.rs`; (2) namespaced JSON also feeds `d2r-ui`, so Great Rune letters **`"No"`** and **`"On"`** collide with retail `ui.json` `@No`/`@On` layout keys and must be omitted until `item_catalog.rs` implements raw `gems.txt` cell fallback.

### 1.10 `combat-telemetry` (Tier 3 Builtin, `side = "both"`)
- **Split:** Server `builtins/combat_telemetry.rs` (subscribes to `server.combat.hit`, queries `unit_states`, `unit_state_timers`, `unit_resists`); Client `d2r-client/src/mods/combat_telemetry.rs` (multiplexes subscriptions via `mod:combat-telemetry.{subscribe,hover}`, rate-limits hover to 8 per 25 frames / 1000 ms, re-dispatches JSON hooks `mod:combat-telemetry.{buff_diff,buff_timers,damage,monster_info}`); Wire `builtin_wire/combat_telemetry.rs` (`0x01`/`0x02` C2S; `0x10`–`0x13` S2C, `<= 224 B`).
- **Config:** `[config.combat-telemetry] enabled = true`.
- **Architectural Win:** Replaces D2RLoader plugins' direct native server-memory reads (which only worked in singleplayer / TCP host). With `combat-telemetry` enabled on the server, `buff-hud`, `floating-damage`, and `monster-display` work identically on **remote multiplayer realms**.

---

## 2. Standalone Community Wasm Plugins (`d2r-community-mods`) `[FORK]`

All 6 plugins live in a standalone repo (`d2r-community-mods`) to isolate MIT and All-Rights-Reserved-With-Permission licenses from AGPL-3.0 `d2r-client`. All target `wasm32-unknown-unknown` using `d2r-mod-sdk` (MIT).

| Crate | Capabilities & Server Dep | Key Config & Keybinds | D2RLoader Replacement & Production Traps |
|---|---|---|---|
| **`buff-hud`** | `hud`, `world_read`, `telemetry` (requires `combat-telemetry`) | `cols=7`, `rows=3`, `hide_on_panels=true`, `show_resources=true`, `margin_left=16`, `margin_bottom=180`; reads `buff-hud.txt` & `buff-hud-display.txt` | Replaces `d2rl-buff-hud` (MIT). **Fuel trap:** parsing full `skills.txt`/`skilldesc.txt`/`skills.json` into per-cell `String`s or a JSON DOM blows the `100M` fuel budget. Must stream via `d2r_mod_sdk::tsv` (`Table`+`Picker`) and `jsonscan`, and stagger large reads across ticks. |
| **`controller-qol`** | `hud`, `world_read`, `input` (client-only) | `belt_shortcuts=false` (defers to `belt-refill`), `direct_loot=true`, `lb_item_actions=true`, `stash_paging=true`, `right_stick_aim=true`; `skill-profiles.tsv`; keybinds `toggle_aim_hud`, `toggle_belt_shortcuts` | Replaces PyreFly's `controller-qol`. **Legal trap:** **All Rights Reserved with revocable permission** (`LicenseRef-AllRightsReserved-WithPermission`, NOT open source — cannot redistribute freely outside granted scope). **Input trap:** check command dispatch results so failed loot queries do not swallow button `A`. |
| **`enemy-health-bars`** | `hud`, `world_read`, `input` (client-only) | `mode="damaged_all"`, `profile="hd"`, `[config.hd]` (`64x6`, `up=118`), `[config.legacy]` (`48x5`, `up=74`), `[config.colours]`; `bar-presets.txt`; keybind `cycle_mode` (`F7`) | **Clean-room MIT** replacement for Graxy_TV's **GPL-3.0-only** `d2rl-enemy-health-bars`. Emits retained `UnitBarRule` (zero idle cost in HD & Legacy), eliminating both GPL source-zip obligations and D2RLoader's Win32 layered-window `85 -> 36 FPS` drop. |
| **`floating-damage`** | `hud`, `telemetry`, `input` (requires `combat-telemetry`) | `ttl_ms=1400`, `rise_px=160.0`, `text_pt=24.0`, `crit_pt=32.0`, `compact_from=100000`, `crit_flag_mask=0x2000`, `merge_window_ms=100`; keybind `toggle` (`F8`) | Replaces RuffnecKk's `floating-damage` (MIT). Calls `hud::SpawnFloats` using the **built-in host game font** — eliminates DXGI `Present` hooking, Dear ImGui, bundled OFL TTFs, and the Proton crash on missing `%WINDIR%\Fonts\segoeui.ttf`. |
| **`map-reveal`** | `hud`, `world_read`, `input` (client-only) | `threshold_percent=70`, `excluded_levels=[1, 40, 75, 103, 109]`; keybind `reveal` (`F9`); calls `SVC_AUTOMAP_SET_REVEAL_ALL` | **Config drift note:** Later D2RLoader Median XL 2012 configs removed the 70% exploration pity threshold and auto-revealed towns, whereas the Wasm port defaults to `threshold_percent = 70` and excludes town levels. Set `threshold_percent = 0` for instant reveal. |
| **`monster-display`** | `hud`, `world_read`, `telemetry` (requires `combat-telemetry`) | `anchor_dx=0.0`, `anchor_dy=12.0`, `hover_cooldown_ms=160`, `refresh_ms=500`, `show_max_resists=true`, `show_mlvl=true`; `layout.toml` | Replaces CelestialRayOne's `monster-display` (MIT). Queries hovered unit (`QueryUnitsRequest`) + `STREAM_MONSTER` + streaming `src/tsv.rs` over `levels.txt`/`monstats.txt`. **Filter trap:** `world_feed.rs` must filter non-killable / non-selectable dummy units so invisible anchor actors do not hijack the hover panel. |

---

## 3. Offline `wasm-gate` Fuel & Trap Harness `[FORK]`

Live QA run `v3` logged **8,193 cascading Wasm traps** (`14` `OutOfFuel`, `4,010` OOB memory access, `4,169` `unreachable`) when plugins parsed real mod tables (`708 KB` `skills.txt`, `1.2 MB` `monstats.txt`, `1.3 MB` `skills.json`).

### Why It Happened & How to Prevent It
- **Fuel math in `wasmi`:** `String::from_utf8_lossy` costs **`~190 fuel/byte`**, whereas plain byte/SWAR scanning costs **`~17 fuel/byte`** (>11x cheaper). Allocating per-cell `String`s across 322-column Excel tables needs `320M–550M` fuel, blowing even `[FORK]`'s `100M` cap (and catastrophically exceeding `[UPSTREAM]`'s `5M` cap).
- **Host retirement (`[PR OPEN]` `d2-proto#1`):** Any guest trap leaves the Wasm shadow stack unwound and mutexes poisoned. The host permanently retires and deregisters any trapped Wasm instance so 1 trap cannot cascade into thousands.
- **Mandatory offline gate (`d2r-community-mods/wasm-gate`, own AGPL workspace):** Runs all 6 community `.wasm` binaries plus any mod-specific `.wasm` via real `d2_mod::ModManager` (`WasmLimits::default()`) against **full-size mod tables** before launching the game:

```sh
D2R_COMMUNITY_WASM_DIR=/path/to/community-wasm \
D2R_GATE_EXCEL_DIR=/path/to/mod/data/global/excel \
D2R_GATE_STRINGS_JSON=/path/to/mod/data/local/lng/strings/skills.json \
D2R_GATE_EXTRA_MODS=/path/to/median-xl-2012-qol \
cargo test --manifest-path d2r-community-mods/wasm-gate/Cargo.toml --test world_enter_and_tick
```

**Rule:** Never ship or live-test a Tier 2 Wasm plugin without passing `wasm-gate` against the target mod's real `excel/` and `skills.json` files.
