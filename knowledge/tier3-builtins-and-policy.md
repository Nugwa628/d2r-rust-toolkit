# Tier 3 Native Plugins, Built-Ins, and Session Policy

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Baseline: 2026-12-22
> Covers: Tier selection, `ModPlugin`, `BuiltinPluginRegistry`, all 8 builtins, `SessionPolicy`, and the `dev-menu` vs debug slash-command authorization split.

## 1. Tier Selection Decision Table

| Feature Kind | Recommended Tier | Scope | Rationale |
| --- | --- | --- | --- |
| Full data/asset overhaul (`.txt`, `.json`, sprites, models, strings, profiles, reference panels) | **Tier 1 (`[[asset_overlays]]` + `data_profile` + `game_rules`)** | `[FORK]` | Zero runtime code overhead; mounts directly into client `GameFiles` and server `DataSource`; supports namespaced strings and `d2r34-extended`. |
| Surgical multi-mod balance, JSON, localization, or WGSL slot tweaks | **Tier 1 (`[[data_patches.*]]` / `[[*_overrides]]`)** | `[UPSTREAM]` | Composes across mods via `PatchLog` (`add`/`mul`/`append` merge without clobbering whole files). |
| Client HUD overlays, automap reveal/pathing, input QoL, subtitle filtering, MIT/non-AGPL plugins | **Tier 2 (Client Wasm + MIT `d2r-mod-sdk`)** | `[UPSTREAM]` base; HUD/UI `[FORK]` | Sandboxed `.wasm` distribution; MIT SDK avoids AGPL copyleft on plugin code; accesses `mod:hud.*`, `mod:ui.panel.*`, `mod:automap.*`, `mod:combat-telemetry.*`. |
| Custom packet filtering/injection, custom `0xEC` channels, drop/hit/kill/cast/cube rules without rebuilding host | **Tier 2 (Server or Dual Wasm + `0xEC` `RelayEnvelope`)** | `[UPSTREAM]` packets/hooks; `RelayEnvelope` `[FORK]` | Dynamic `0xEC` channels and `MOD_BIN_ABI_VERSION = 1` binary packet verdicts without recompiling `d2-server` or `d2r-client`. |
| Authoritative inventory/stash/belt/vendor mutations, server-side combat telemetry, admin/dev menu with `SessionPolicy` | **Tier 3 (`ModPlugin` + `builtin_plugin` + `ModWorldBridge`)** | `[FORK]` | Requires typed `ModWorldBridge` methods (`move_item`, `vendor_reroll`, `unit_resists`, `session_policy`, `DevMenuHost`) not exposed to Wasm hostcalls, plus fail-closed online authorization. |
| Hot per-frame 3D physics/rendering or direct engine internals | **Tier 3 (Native Rust `ModPlugin`) or Hybrid Tier 2+3** | `[UPSTREAM]` | Native speed, zero serialization, direct access to `d2r-render` (e.g. GR2 bone solver), optional Wasm control plane via binary `mod:physics.cmd`. |

## 2. `ModPlugin` Trait and `BuiltinPluginRegistry` `[UPSTREAM]`

- **`ModPlugin: Send + Sync` (`d2-proto/crates/d2-mod/src/plugin.rs`):**
  - **Required:** `metadata(&self) -> PluginMetadata`, `on_enable(&mut self, ctx: &mut ModContext) -> ModResult<()>`.
  - **Optional:** `on_disable(&mut self, ctx)`, `on_net_message(&mut self, ctx, sender_id, channel_id, payload)`, `subscribed_c2s_opcodes() -> OpcodeMask`, `subscribed_s2c_opcodes() -> OpcodeMask`, `on_packet(&mut self, ctx, dir, peer_id, opcode, packet_bin) -> ModResult<PacketVerdict>`.
- **`BuiltinPluginRegistry`:**
  - Host registers factory closures via `manager.builtins_mut().register("<slug>", || Box::new(...))`.
  - **Zero overhead when unused:** Factories are instantiated **only** when an enabled `mod.toml` declares `builtin_plugin = "<slug>"`.

## 3. Critical Tier 3 Integration Traps `[FORK]`

### Server Double Opt-In Trap

All 7 `[FORK]` server builtins in `d2-server/crates/d2-server-data/src/builtins/mod.rs` enforce **double opt-in** via `BuiltinConfigStore::is_enabled`:
1. `mod.toml` MUST declare `builtin_plugin = "<slug>"`, **AND**
2. `mod.toml` MUST also set `[config.<slug>]` with `enabled = true`.

If either is missing, `on_enable()` silently returns `Ok(())` without registering any hooks or `0xEC` handlers.

```toml
# Required server double opt-in pattern for fork builtins:
id = "my-mod-vendor-refresh"
name = "Vendor Refresh"
version = "0.1.0"
side = "both"
builtin_plugin = "vendor-refresh"

[config.vendor-refresh]
enabled = true
```

### `PackageId` Channel Lookup Trap

Builtins register in `BuiltinPluginRegistry` under bare slugs (e.g. `"dev-menu"`, `"stash-send"`), while packaged mods use prefixed `mod.toml` `id`s (e.g. `"median-xl-2012-dev-menu"`, `"median-xl-2012-stash-send"`). Because D2GS `0xE9`/`0xEC` channel assignment and `package_enabled` checks are keyed by the **manifest `id`** (`ctx.plugin_id()`), looking up channels by bare slug silently fails (`0xEC` messages drop and client UI buttons/tabs vanish).
- **Fix:** Capture `PackageId` from `ctx.plugin_id()` during `on_enable` (`d2r-client/src/mods/package.rs`) and use it for all channel lookups and enabled checks. Always test builtins with prefixed IDs (`<mod>-<slug>`), never only bare slugs.

### Server Bridge Initialization Order Trap

`ModWorldBridge` proxies must be installed on the server mod host **before** `ModManager::enable_all()` runs; otherwise builtin hooks initialize with `bridge = None` and log `no world bridge` at runtime.

## 4. Complete Built-In Plugin Inventory (All 8 Built-Ins)

| Built-In Slug | Scope | Server (`d2-server`) | Client (`d2r-client`) | Purpose, Wire & Operational Notes |
| --- | --- | --- | --- | --- |
| `ragdoll-physics` | `[UPSTREAM]` | `d2-server-data/src/ragdoll_mod.rs` | `src/mods/ragdoll_physics.rs` + `src/mods/wasm_host.rs` + `mods/ragdoll-physics/client.wasm` | Server authoritative corpse airborne/landing transport; client Wasm + GR2 bone solver (`physics.events`, `mod:physics.cmd`). Note: `d2r-client/mods/ragdoll-physics/mod.toml` uses Tier 2 `client.wasm` (`side="client"`), while both client and server also register `"ragdoll-physics"` in `BuiltinPluginRegistry`. |
| `player-pages` | `[FORK]` | `builtins/player_pages.rs` | `src/mods/player_pages.rs` | Extra personal inventory pages (`ItemLocation::ExtraPage { page: 5 \| 6 }`, 16x16 extended page). |
| `stash-tabs` | `[FORK]` | `builtins/stash_tabs.rs` | `src/mods/stash_tabs.rs` | Custom shared-stash tab metadata, naming, and layout definitions over `0xEC`. |
| `stash-send` | `[FORK]` | `builtins/stash_send.rs` | `src/mods/stash_send.rs` | Quick-send items from inventory to configured shared-stash tabs via `ModWorldBridge::move_item`. Token bucket: burst `40` / `100 ms` refill on both sides; `TAB_MATERIALS = 255`. Config keys: `[config.stash-send]` `enabled = true`, `stackable_pages`, `stackable_codes` (note: `bankexpansionlayouthd.json` encodes `@` as `_` in item codes; map `_` -> `@` when generating `stackable_codes`). |
| `belt-refill` | `[FORK]` | `builtins/belt_refill.rs` | `src/mods/belt_refill.rs` | Auto/hotkey belt potion refill from inventory via `ModWorldBridge::{belt_slots, player_items, move_item}`. |
| `vendor-refresh` | `[FORK]` | `builtins/vendor_refresh.rs` | `src/mods/vendor_refresh.rs` | Rerolls vendor stock via `ModWorldBridge::vendor_reroll` with 50-frame per-player cooldown; emits `mod:vendor-refresh.rerolled`. |
| `combat-telemetry` | `[FORK]` | `builtins/combat_telemetry.rs` | `src/mods/combat_telemetry.rs` | Streams buff diffs/timers, hit damage batches, and hovered monster resists over `0xEC`; bridges to Wasm `mod:combat-telemetry.*`. Policy-filtered by `SessionPolicy`. |
| `dev-menu` | `[FORK]` | `builtins/dev_menu.rs` | `src/mods/dev_menu.rs` | 5-tab UI (`Items`, `Travel`, `Character`, `Unlocks`, `Quests`) over `0xEC` (`OP_SPAWN`, `OP_TRAVEL`, `OP_TRAVEL_UBER`, `OP_SET_LEVEL`, `OP_SET_STAT`, `OP_UNLOCK_WAYPOINTS`, `OP_COMPLETE_QUESTS`). Enforces 10-frame (`COOLDOWN_FRAMES = 10`) per-player cooldown and logs `[dev-menu:audit] account=... player=... op=... result=... status=... detail=...`. |

## 5. `SessionPolicy` (Fail-Closed Online Enforcement) `[FORK]`

`SessionPolicy` (`d2-proto/crates/d2-mod/src/net.rs`) classifies every hosted game session:
- **`SinglePlayer`**: Offline SP on the player's machine (`is_player_owned() == true`).
- **`LanHost`**: Direct TCP/IP LAN game hosted by a player (`is_player_owned() == true`).
- **`ServerManaged` (`#[default]`, fail-closed)**: Dedicated/realm server where the operator owns rules (`is_player_owned() == false`).

### `combat-telemetry` Policy Matrix `[FORK]`

| SessionPolicy | Buff Watch Scope | Hit Damage Scope | Monster Hover Resists |
| --- | --- | --- | --- |
| `SinglePlayer` | Self + party | All damage hits | Allowed |
| `LanHost` | Self + party | Hits involving `watch_set` | Allowed |
| `ServerManaged` | **Self only** (no party snooping) | **Self only** | **Denied** (`stats.denied += hovers.len()`) |

## 6. Exact Authorization Split: `0xEC` `dev-menu` vs Debug Slash Commands `[FORK]`

Do **not** conflate the `0xEC` `dev-menu` panel with server debug slash commands (`/god`, `/killall`, etc.) — they enforce **different** authorization boundaries in `d2-server`:

| Surface | Transport & Entry Point | `SinglePlayer` / `LanHost` | `ServerManaged` Phase 1 (`--store`) | `ServerManaged` Phase 2 (`--link-bundle`) |
| --- | --- | --- | --- | --- |
| **`dev-menu` UI panel** (`Ctrl+F12` / `F12`, `Dev` button) | `0xEC` mod channel -> `d2-server-data/src/builtins/dev_menu.rs` (`DevMenuHost`) | Allowed **only** when `host.host_seat() == Some(sender)`. LAN guests get `STATUS_NOT_HOST`. | Fail-closed (`STATUS_REFUSED`) **unless** gateway-vouched account is listed in `--dev-menu-accounts` or `D2_SERVER_DEV_MENU_ACCOUNTS` (`DevMenuAccounts`, unioned, trimmed/lowercased `[a-z0-9_-]{1,31}`, empty by default). | Server **refuses** `--dev-menu-accounts` and `D2_SERVER_DEV_MENU_ACCOUNTS`. Authorizes **only** via `FLAG_DEV_MENU` (`0x08`) inside the Ed25519-signed `JoinTicket` minted by `d2-gateway` (`d2link.dev_menu_accounts` via `d2-gateway dev-menu grant\|revoke\|list`, `--dev-menu-accounts`, or `D2_GATEWAY_DEV_MENU_ACCOUNTS`). |
| **Debug slash commands** (`/god`, `/godmode [on\|off]`, `/gold [amt]`, `/heal`, `/level <n>`, `/respec`, `/killall`, `/devhelp`, `/debug`) | C2S `0x15` Say -> `d2-server-game/src/character/live_world_social_cmds.rs` (`[PR OPEN]` `d2-server#3` + `d2r-client#11`) | Allowed **only** when `session_policy.is_player_owned()` **AND** `dev-menu` builtin enabled **AND** sender is `seated_host()`. LAN guests refused. | **ALWAYS DENIED** — allowlisted realm accounts CANNOT use debug slash commands. | **ALWAYS DENIED** — `FLAG_DEV_MENU` tickets CANNOT use debug slash commands. |

### Additional Safety & Client Routing Notes

- **Dead-player guard (`d2-server#3`) `[FORK]` / `[PR OPEN]`:** `/heal` is refused while dead; `/god` toggles `god_mode` and only heals to full while alive (never resurrects a dead character).
- **Client slash routing (`d2r-client#11`) `[FORK]` / `[PR OPEN]`:** `d2r-client/src/wire/chat_input.rs` explicitly whitelists the 9 `SERVER_DEV_COMMANDS` so they transmit over D2GS C2S `0x15` instead of being swallowed locally into `ChatLine::Realm`.
- **Release manifest alignment:** Shipping a `side = "both"` `dev-menu` package so Single-Player works out of the box is safe on managed realms (fail-closed by default), **provided** the gateway and all game nodes carry the exact same enabled `server`/`both` mod set so canonical `mod_manifest_sha256` matches.
