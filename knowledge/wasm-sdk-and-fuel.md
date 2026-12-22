# Tier 2 WebAssembly SDK, Hostcalls, and Fuel Engineering

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Baseline: 2026-12-22
> Runtime: `wasmi` interpreter inside `d2-proto/crates/d2-mod/src/{wasm_host.rs,binary.rs,ui_abi.rs,confined_fs.rs}`.

## 1. Binary ABI (`MOD_BIN_ABI_VERSION = 1`) `[UPSTREAM]`

All binary hook payloads, packet envelopes, and `query_monsters_and_corpses` snapshots use little-endian `BinWriter`/`BinReader` framing:
- `bool` = `u8` (`0` | `1`), `Option<T>` = `[present: u8] + T`, `String` / `Vec<u8>` = `[len: u16 LE] + bytes`, `Vec<T>` = `[count: u16 LE] + items`, `enum` = `[tag: u8] + fields`.
- **Packet envelope (`MAX_MOD_PACKET_BIN = 64 KiB`):** `[abi_ver=1: u8][dir: u8 (0=C2S, 1=S2C)][opcode: u8][payload...]`.
- **`WorldUnitSnapshot` list:** `[abi_ver=1: u8][count: u16 LE]` + `count` x 24-byte LE records:
  - `unit_id: u32`, `class_id: u16`, `rarity: u8`, `flags: u8` (`ALIVE = 1`, `CORPSE = 2`, `AIRBORNE = 4`), `x: i32`, `y: i32`, `hp: i32`, `reserved: u32 = 0`.

## 2. Guest Exports (8 Functions) `[UPSTREAM]`

| Export | Required? | Signature & Semantics |
| --- | --- | --- |
| `memory` | Yes | Linear Wasm memory. |
| `d2r_mod_alloc` | Yes | `(len: i32) -> i32` — allocates guest buffer for host writes. |
| `d2r_mod_init` | Yes | `()` — runs once on enable under `init_fuel`. |
| `d2r_mod_dealloc` | Optional | `(ptr: i32, len: i32)` — called after invoke under `cleanup_fuel`. |
| `d2r_mod_shutdown` | Optional | `()` — runs on disable under `cleanup_fuel` (skipped if instance already trapped/stopped). |
| `d2r_mod_invoke` | If hooks used | `(callback_id: u32, payload_ptr: i32, payload_len: i32) -> i64` — `0` = unchanged Continue, `-1` = unchanged Cancel, `< -1` = guest error, `> 0` = `((out_ptr as u64) << 32) \| ((cancel_bit << 31) \| (out_len & 0x7FFF_FFFF))`. |
| `d2r_mod_on_net_message` | Optional | `(sender_id: u32, channel_id: u32, payload_ptr: i32, payload_len: i32) -> i32` — handles `0xEC` messages (`>= 0` ok, `< 0` error). |
| `d2r_mod_on_packet` | Optional | `(dir: i32, opcode: u32, peer_id: u32, bin_ptr: i32, bin_len: i32) -> i32` — returns `0` Allow, `1` Block, `2` Modify (staged via `set_packet_output`). |

## 3. Host Imports (`module "d2r_host"`, 15 Functions)

| Import | Signature | Semantics & Error Codes | Scope |
| --- | --- | --- | --- |
| `register_hook` | `(name_ptr, name_len, phase, priority, callback_id) -> i64` | Registers `callback_id` on built-in or `"mod:<ns>.<ev>"` hook (`phase`: `0=Before`, `1=Replace`, `2=After`). Returns handle `> 0` or `-1` mem/UTF-8, `-2` bad phase, `-3` runtime unavailable. | `[UPSTREAM]` |
| `deregister_hook` | `(handle_id: i64) -> i32` | Removes owned handle (`1` removed, `0` absent/unowned). | `[UPSTREAM]` |
| `log` | `(level: i32, ptr: i32, len: i32)` | UTF-8 log (`0=Error..3=Debug`, max `8192` B). | `[UPSTREAM]` |
| `read_asset` | `(path_ptr, path_len, out_ptr, out_cap) -> i32` | Unhooked base VFS/overlay asset read (`out_cap=0` probes byte len; `-1` missing, `-2` cap too small, `-3` mem/UTF-8). | `[UPSTREAM]` |
| `host_info` | `(out_ptr: i32, out_cap: i32) -> i32` | Writes 14-byte descriptor `[abi=1: u8][side: u8 (0=client, 1=server)][caps: u32 LE][frame: u64 LE]`; returns `14` (`-2` bad cap, `-3` mem write). | `[FORK]` |
| `read_mod_file` | `(path_ptr, path_len, out_ptr, out_cap) -> i32` | Confined regular-file read under mod dir (`out_cap=0` probes len; max `16 MiB`, path max `1024` B; `-1` missing/non-regular, `-2` cap too small, `-3` mem/UTF-8, `-4` rejected path/escape, `-5` > 16 MiB). | `[FORK]` |
| `dispatch_hook` | `(name_ptr, name_len, payload_ptr, payload_len, out_ptr, out_cap) -> i32` | Emits custom `"mod:<ns>.<ev>"` hook/service (`-1` mem/UTF-8, `-2` cap, `-3` write, `-4` non-custom hook ID, `-5` recursion depth `> 8`). Propagates authenticated caller `PluginId` via `enter_dispatch_caller` (`[FORK]`). | `[UPSTREAM]` + `[FORK]` |
| `send_mod_message` | `(target_kind, target_id, channel_id, payload_ptr, payload_len) -> i32` | Sends `0xEC` (`target_kind`: `0=Player`, `1=Broadcast`, `2=Server`; `channel_id=0` uses assigned channel; max `16 KiB`). | `[UPSTREAM]` |
| `get_mod_channel_id` | `() -> i32` | Returns session-scoped `u16` channel ID (`1..=65535`) or `0`. | `[UPSTREAM]` |
| `subscribe_packet` | `(dir: i32, opcode: u32) -> i32` | Dynamic packet sub (`0=C2S`, `1=S2C`) during `d2r_mod_init`; updates `AtomicOpcodeMask` (`[FORK]`). | `[UPSTREAM]` + `[FORK]` |
| `set_packet_output` | `(ptr: i32, len: i32) -> i32` | Stages mutated canonical binary packet (`<= 64 KiB`) before returning `2` (`Modify`) from `d2r_mod_on_packet`. | `[UPSTREAM]` |
| `send_packet` | `(target_kind, target_id, opcode, bin_ptr, bin_len) -> i32` | Injects canonical binary D2GS packet. | `[UPSTREAM]` |
| `query_monsters_and_corpses` | `(out_ptr: i32, out_cap: i32) -> i32` | Length-probe (`out_cap=0`) or writes `WorldUnitSnapshot` list. | `[UPSTREAM]` |
| `set_corpse_airborne` | `(unit_id: u32, airborne: i32) -> i32` | Sets/clears authoritative corpse `airborne` flag. | `[UPSTREAM]` |
| `land_corpse` | `(unit_id: u32, target_x: i32, target_y: i32) -> i64` | Snaps corpse to walkable tile; returns `(x << 32) \| y` or `< 0`. | `[UPSTREAM]` |

## 4. Hook Catalog (17 Client/Engine + 5 Server)

- **Client/Engine `[UPSTREAM]` (12):** `asset.read_raw`, `asset.parse_json`, `table.parse_tsv`, `localization.resolve`, `lifecycle.startup`, `lifecycle.shutdown`, `lifecycle.world_enter`, `lifecycle.world_leave`, `lifecycle.frame_tick`, `item.tooltip_build`, `loot.evaluate`, `shader.resolve_wgsl`.
- **Client/Engine `[FORK]` (5):** `hud.tick` (throttled to 10 Hz / `TICK_INTERVAL = 100ms`), `ui.panel.event`, `input.action` (`{mod_id, action, pressed, consumed}`), `input.pad`, `ui.subtitle` (`{voice_key, suppress}`).
- **Server `[UPSTREAM]` (5):** `server.drop.roll`, `server.combat.hit` (`[FORK]` adds `attacker_owner_guid`), `server.unit.killed`, `server.skill.cast` (`[FORK]` adds `caster_x`/`caster_y`), `server.cube.transmute`.
- **Custom hooks `[UPSTREAM]`:** Any `"mod:<namespace>.<event>"` passing `is_custom_hook_id`; recursion capped at `MAX_CUSTOM_DISPATCH_DEPTH = 8`.

## 5. Fuel, Memory Limits, Trap Retirement, and SWAR Patterns

### `WasmLimits::default()` Comparison

| Limit | `[UPSTREAM]` | `[FORK]` | Notes |
| --- | --- | --- | --- |
| `init_fuel` | `10_000_000` | `100_000_000` | Budget for `d2r_mod_init`. |
| `fuel_per_call` | `5_000_000` | `100_000_000` | Budget per hook/packet/net callback. |
| `cleanup_fuel` | `250_000` | `250_000` | Budget for `d2r_mod_dealloc` / `d2r_mod_shutdown`. |
| `max_memory_bytes` | `16 MiB` | `64 MiB` | Hard linear memory ceiling. |
| `max_table_elements` | `10_000` | `10_000` | Indirect function table cap. |

### Permanent `stop_after_trap()` Retirement `[FORK]` / `[PR OPEN]` (`d2-proto#1`)

When a `wasmi` guest traps (`OutOfFuel`, OOB memory access, `unreachable`), the Wasm shadow stack is left unwound and interior guest mutexes stay poisoned. Without host retirement, a single `OutOfFuel` on `world_enter` cascades into thousands of OOB and `unreachable` traps (8,193 traps observed in early live testing).
- On `[FORK]`, **any** guest trap calls `stop_after_trap()`, sets `rt.stopped = true`, and permanently deregisters all hooks for that Wasm instance until client/server restart.
- `d2r_mod_shutdown()` is skipped on already-stopped instances.

### SWAR Fuel Engineering (17 vs 190 Fuel/Byte) `[FORK]`

Inside `wasmi`:
- `String::from_utf8_lossy` + per-cell `String` allocation burns **~190 fuel/byte**. Parsing real mod tables (`skills.txt` ~708 KB / 322 columns, `monstats.txt` ~1.2 MB, `skills.json` ~1.3 MB) into `String`s consumes **320M–550M fuel**, blowing the 100M cap on `world_enter`.
- Plain byte-slice scanning burns **~17 fuel/byte**, and 8-byte SWAR delimiter scanning cuts this further.
- **Rules for fuel-safe Wasm plugins:**
  1. Use `d2r_mod_sdk::tsv` (`Table` + `Picker`) to scan only needed columns directly on `&[u8]` without allocating per-cell `String`s.
  2. Use `d2r_mod_sdk::jsonscan` (streaming SWAR scanner) instead of full DOM JSON parsing.
  3. Stagger large table/JSON parses across separate hook invocations (`d2r_mod_init` vs `lifecycle.world_enter` vs first `hud.tick`) so each stays well under `fuel_per_call`.
  4. Gate every plugin offline with `wasm-gate` against real-sized Excel/JSON tables before live runs.

## 6. Confinement and Cross-Thread Lock Rules `[FORK]`

### `read_mod_file` Confinement (`confined_fs.rs`) `[FORK]`

- Rejects empty paths, leading `/`, `.` or `..` components, `\`, `:`, NUL bytes, paths `> 1024 B`, and files `> 16 MiB`.
- **Unix:** Walks path components with `openat(dirfd, part, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC [| O_DIRECTORY])` — eliminating TOCTOU symlink races, blocking FIFOs/devices, and symlink escapes — then checks `metadata().is_file()`.
- **Windows:** Performs equivalent handle-relative validation without following reparse points.

### Re-Entry and Cross-Plugin Mutex Discipline `[FORK]` / `[PR OPEN]` (`d2-proto#2`)

Each `WasmPlugin` holds an `Arc<Mutex<WasmRuntime>>`, tracked per thread in thread-local `ACTIVE_WASM_RUNTIMES`:
1. **Same-thread re-entry:** Immediately rejected with `Err("re-entrant wasm callback invocation rejected")` if plugin A dispatches a hook that re-enters plugin A on the same thread.
2. **Nested cross-plugin call:** If a thread already holds plugin A and calls into plugin B, the host uses `try_lock()` and fails fast with `Err("nested cross-plugin wasm callback lock contended")` if contended, preventing AB-BA deadlocks across threads.
3. **Top-level cross-thread call:** Uses blocking `rt_arc.lock()` (no spurious `WouldBlock` drops).
4. **Disable safety:** `on_disable` sets `rt.stopped = true` before removing hooks so concurrent callbacks short-circuit cleanly.

## 7. Client Services (`UI_ABI_VERSION = 1`)

All client services are invoked synchronously through `d2r_host.dispatch_hook` (`host_call_service`), authenticated by caller `PluginId` (`enter_dispatch_caller` `[FORK]`):

| Subsystem | Scope | Services / Hooks | Caps & Key Details |
| --- | --- | --- | --- |
| **Retained HUD** | `[FORK]` | `mod:hud.set_layer`, `mod:hud.clear_layer`, `mod:hud.spawn_float`, `mod:hud.query_units`, `mod:hud.query_hero` | 64 layers/plugin, 4,096 cmds/layer, 256 floats/batch, 256 B text, 128 B ID, 256 icon slots, 1,024 units, 256 active states; 15 `Anchor` variants (9 screen points + `AutomapInfo`/`Inventory`/`Stash`/`Vendor`/`Character`/`Belt`). Auto-cleared on `teardown_plugin`. |
| **Declarative Panels** | `[FORK]` | `mod:ui.panel.open`, `mod:ui.panel.close`, `mod:ui.panel.set_tree`, `mod:ui.panel.set_rows`; inbound `ui.panel.event` | 8 panels/plugin, 16 KiB chunk, 1,024 nodes/tree, depth 8, 256 children/container, 32 tabs, 1,024 rows/batch, 65,536 materialised rows/list. |
| **Input** | `[FORK]` | `input.action` (from `[[keybinds]]`), `input.pad` (gamepad) | Setting `consumed = true` swallows the action. |
| **Automap** | `[FORK]` | `mod:automap.set_reveal_all`, `find_path`, `query_world`, `query_monsters`, `query_objectives`, `query_explored` | Bridges to `d2r-client/src/ui/automap_wasm_bridge.rs`. |
| **Physics** | `[UPSTREAM]` | Inbound `physics.events`; outbound `mod:physics.cmd`; inter-mod `mod:physics.{impulse,vortex,config,corpse_landing}` | Controls native GR2 bone/ragdoll solver. |
| **Combat Telemetry** | `[FORK]` | `mod:combat-telemetry.subscribe` (`[0x01][streams: u8]`, bits `BUFFS=1`, `DAMAGE=2`, `MONSTER=4`), `mod:combat-telemetry.hover` (`[0x02][unit_id: u32 LE]`) | Decoded server events arrive as JSON on `mod:combat-telemetry.{buff_diff,buff_timers,damage,monster_info}`. Subject to `SessionPolicy`. |
| **Relay** | `[FORK]` | `RelayEnvelope` over `0xEC` | `[version=1: u8][kind: u16 LE][len: u16 LE][payload]`, max payload `16,384 - 5 = 16,379 B`. |

## 8. Rust & TypeScript/AssemblyScript SDKs, Codegen Drift, and `wasm-gate`

### Rust SDK (`d2r-client/mods/sdk/rust`, MIT) `[UPSTREAM]` + `[FORK]`

- Crate `d2r-mod-sdk`: `#![no_std]` + `alloc`, zero external dependencies, standalone `[workspace]`.
- Generated modules: `binary.rs`, `abi.rs`, `packets.rs`, `sdk.rs`.
- Hand-added `[FORK]` modules: `hud.rs`, `panel.rs`, `telemetry.rs`, `relay.rs`, `tsv.rs`, `jsonscan.rs`, `swar.rs`.
- Use `export_wasm_mod!(setup, teardown);` to export all `d2r_mod_*` symbols.
- Build target and recommended release profile (`cdylib`):
  ```bash
  rustup target add wasm32-unknown-unknown
  cargo build --release --target wasm32-unknown-unknown --workspace
  # Release profile: opt-level = "s", lto = true, codegen-units = 1, panic = "abort", strip = true
  ```

### TypeScript / AssemblyScript SDK (`d2r-client/mods/sdk/ts`) `[UPSTREAM]` + `[FORK]`

- Generated: `abi.ts`, `packets.ts`, `sdk.ts`, `assemblyscript/d2r_host.ts`. Hand-added `[FORK]`: `hud.ts`, `panel.ts`, `telemetry.ts`, `relay.ts`, `index.ts`.
- Build command: `asc mod.ts -o mod.wasm --optimize --runtime minimal --exportRuntime`.

### `gen_mod_sdk.py` Drift Warning `[UPSTREAM]` vs `[FORK]`

> **WARNING:** `d2r-client/tools/gen_mod_sdk.py` (`EXPECTED_HOST_IMPORTS`) only knows the **13 `[UPSTREAM]` imports** and omits `host_info`, `read_mod_file`, and all `[FORK]` SDK modules (`hud`, `panel`, `telemetry`, `relay`, `tsv`, `jsonscan`, `swar`). Running `python3 tools/gen_mod_sdk.py` without updating it first will **overwrite** `abi.rs`/`abi.ts` and drop `host_info` and `read_mod_file`.

### Offline `wasm-gate` Regression Workflow `[FORK]`

`d2r-community-mods/wasm-gate` (standalone AGPL-3.0-or-later workspace linking `d2-mod`) executes compiled `.wasm` modules under real `WasmLimits::default()` across `lifecycle.world_enter` + 60 `hud.tick` calls (~0.24 s prebuilt, ~6 s including `wasm32` compile):

```bash
D2R_GATE_EXTRA_MODS=/path/to/my-mods \
D2R_GATE_EXCEL_DIR=/path/to/data/global/excel \
D2R_GATE_STRINGS_JSON=/path/to/data/local/lng/strings/skills.json \
cargo test --release --manifest-path /path/to/d2r-community-mods/wasm-gate/Cargo.toml -- --nocapture
```

Env overrides: `D2R_COMMUNITY_WASM_DIR`, `D2R_GATE_EXTRA_MODS`, `D2R_GATE_EXCEL_DIR`, `D2R_GATE_STRINGS_JSON`. Fails on any trap, fuel exhaustion, hook loss, or `"trapped"` / `"fuel"` / `"out of bounds"` / `"unreachable"` log line.

## 9. Common Tier 2 Pitfalls

| Symptom | Root Cause | Fix |
| --- | --- | --- |
| Plugin stops working silently after first area entry | `OutOfFuel`/OOB/panic called `stop_after_trap()`, retiring instance and dropping all hooks (`~190` fuel/byte on `String` TSV/JSON parsing). | Switch to `d2r_mod_sdk::tsv` + `jsonscan` (SWAR), stagger large loads across hooks, verify with `wasm-gate`. |
| OOB / `unreachable` after hostcall | Ignored negative error code from `read_asset`/`read_mod_file` and cast to `usize`, or exceeded `max_memory_bytes` (64 MiB fork / 16 MiB upstream). | Check `< 0` before allocating/indexing; use `host_read_asset` / `host_read_mod_file` SDK helpers. |
| `"re-entrant wasm callback invocation rejected"` or `"nested cross-plugin wasm callback lock contended"` | Plugin re-entered its own hook on the same thread, or called into another plugin whose mutex was contended on another thread. | Avoid synchronous self-re-entry; emit inter-mod events from outer tick/event handlers and handle negative `dispatch_hook` returns. |
| `read_mod_file` returns `-4` | Path contains `\`, leading `/`, `.` or `..`, `:`, NUL, or traverses a symlink. | Use strictly relative `/`-separated paths to regular files inside the mod dir. |
| Works on fork, fails on `[UPSTREAM]` | Upstream defaults to `5M` `fuel_per_call` / `16 MiB` RAM and lacks `host_info`, `read_mod_file`, `hud.tick`, `mod:hud.*`, `mod:ui.panel.*`, `mod:combat-telemetry.*`. | Probe `host_info()` and test against upstream limits when targeting cross-stack compatibility. |
