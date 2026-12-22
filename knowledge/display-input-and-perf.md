# Display, Input, and Performance Guardrails

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Baseline: 2026-12-22
> Covers: VSync/swapchain resilience, Linux X11/Vulkan display behavior, Controls/Quick Cast/Gamepad, benchmarking protocol, optimization waves, and non-regression rules.

## 1. Display, VSync, and Swapchain Resilience

### Strict `PresentMode::Fifo` vs `AutoVsync` `[FORK]` vs `[UPSTREAM]`

- **`[UPSTREAM]` bug:** `d2r-client` selected `wgpu::PresentMode::AutoVsync` in 7 places (`display.rs`, `ui/live.rs`, `ui/tests.rs`, `realm_ui.rs`, `cinema.rs`, `presentation/window.rs`, `presentation/window/world_host.rs`). On Linux X11/Vulkan (e.g. AMD RADV), `AutoVsync` resolves to `FifoRelaxed` (adaptive VSync), causing visible screen tearing on any missed vblank even with `video.vsync: true` and `framerate_cap: 60`.
- **`[FORK]` fix:** Replaced all 7 `AutoVsync` sites with strict `wgpu::PresentMode::Fifo` (guaranteed on Vulkan, DX12, and Metal; `0` remaining `AutoVsync` references repo-wide).
- **Overrides & pacing:** `D2R_CLIENT_PRESENT_MODE=fifo|vsync|immediate|mailbox|novsync` remains supported (minor known edge case: `src/ui/live.rs` treats `Some("")` as overridden while `world_host.rs` falls back to `Fifo`). When focused with VSync on, pacing returns `Duration::ZERO` so hardware FIFO paces at vblank without fighting a software `WaitUntil` timer; unfocused applies background FPS cap via `display::redraw_period`.
- **Xorg `TearFree` note:** Strict `PresentMode::Fifo` eliminates Vulkan `FifoRelaxed` tearing directly; host Xorg `Option "TearFree" "true"` is purely an OS-level fallback if an external desktop compositor interferes (not referenced in repo code).

### `CachedWindowState` (X11 3 ms `frame_gap` Fix) `[FORK]` / `[PR OPEN]` (`d2r-client#12`)

- Querying `winit::Window` geometry/visibility/minimized on the render hot path caused a `~3 ms/frame` synchronous X11 round-trip stall (`frame_gap` `3.91–4.26 ms`).
- `CachedWindowState` (`d2r-client/src/display.rs`) caches `inner_size`, `minimized`, and `visible` off the hot path (updated on `WindowEvent` and rechecked at `MINIMIZE_RECHECK_INTERVAL`), using monotonic `sync_visible_monotonic`, preserving `explicitly_hidden` across `Focused(true)`, and clamping `presentation_deadline()` across all branches. Cut `frame_gap` by **66–74%** (`-> 1.05–1.57 ms`).

### Swapchain Retry, Recovery, and Vulkan Hand-Off

- **Swapchain resilience (`d2r-client/src/surface.rs`, `[UPSTREAM]`):**
  - Rejects `0x0` extents (minimized windows) via `extent_valid` before `surface.configure`.
  - Retries `ConfigureSurfaceError::GpuWaitTimeout` (`"come idle before reconfiguring"`) and transient configure failures (`D2R_SURFACE_RETRY_ANY=0` off) for up to `2 s` inside scoped `ErrorFilter::Validation` so sticky uncaptured-error health flags are not tripped.
  - Recovers from display sleep/mode changes with backoff (`D2R_SURFACE_RECOVER=0` off).
  - Healthy steady-state acquires use `acquire_fast(..., scoped=false)` to avoid per-frame `push_error_scope` + `pollster::block_on(scope.pop())`.
- **`Gfx::new_leased` Linux Vulkan fix (`d2r-client/src/presentation/window.rs`, `[FORK]` / `[PR OPEN]` `d2r-client#4`):** Upstream `Gfx::new_leased` unconditionally rejected non-DX12 adapters, breaking Linux Vulkan frontend->world transitions. Fork guards the DX12 check with `#[cfg(windows)]`.
- **Validation & OOM log (`d2r-render-core/src/wgpu_log.rs`, `[UPSTREAM]`):** Captures up to 64 `wgpu*`/`naga*` warnings and all errors as `906WGPU ERROR` + `906 SYSMEM` commit-limit lines (`D2R_WGPU_LOG=0` off).
- **Headless Linux rendering:** Native Linux Vulkan `d2r-client` runs reliably on private `Xvfb :96 -screen 0 1600x900x24` with `MESA_VK_WSI_DEBUG=sw` + host `VK_ICD_FILENAMES` (strict 16:9 required: `1600x900` or `800x450`, never `800x600`). Wine/Proton `d2r-client.exe` fails on Xvfb (`MESA_VK_WSI_DEBUG=sw` divides by zero on RandR `0 Hz` refresh; dummy Xorg freezes after frame 1).

## 2. Input: Controls, Belt Keys, Quick Cast, Mod Keys, and Gamepad

### Controls Defaults, Belt Slots 1–4, and Quick Cast Flyout Fix `[FORK]`

- **Defaults & migration (`d2r-client/src/ui/skill_keys.rs`, `d2r-engine/crates/d2r-ui/src/bindings.rs`):**
  - `skill1..skill8` default to **`F1..F8`** (`0x70..0x77`), `belt1..belt4` default to **`1..4`** (`0x31..0x34`), `belt_show` defaults to **`` ` ``** (`0xC0`) — zero overlap.
  - `belt_show` and `belt1..belt4` are exposed in `COMMANDS`/`HOST_ROWS`; `Bindings::from_json_over` yields migration conflicts cleanly on existing `keybindings-client.json` without clobbering user edits; `legacy_hud.rs` no longer hardcodes `"1".."4"` when unbound.
  - `belt_input.rs` replaced hardcoded `Digit1..Digit4` with live `belt_key_from_command` / `belt_key_for_input` (supporting custom keys, mouse buttons, and `Shift+<bound belt key>` merc feeding via `key_command_with_mods`).
- **Quick Cast `Action::BindHotkey` & `C2S 0x51` clear (`d2r-client/src/presentation/window.rs`, `src/play.rs`):**
  - Previously, `gameplay.quick_cast: true` set `modal_blocked` while the skill flyout was open and silently dropped every `Action::BindHotkey`.
  - Fixed by emitting `Action::BindHotkey` in `resolve_skill_hotkey_action` **before** Quick Cast `modal_blocked` gating.
  - `Network::bind_hotkey` sends **`C2S 0x51`** (`skill: 0x7FFF, left: true, item_id: u32::MAX`) to toggle-unbind on repeat press or clear prior slots before rebinding, then persists `character_bindings/<...>.json`.
  - Fixed `keys_seen` first-apply live reload, `follow_character_keys()` in Legacy mode, `KeyInput::Mouse(1|2)` capture in in-game Controls, and `CtrlKey` chord routing (`Ctrl+F12`).

### Mod Keybinds `[FORK]`

- Mods declare `[[keybinds]]` in `mod.toml`; `register_mod_keybinds` appends them under `Mods` in Controls (`KeyRow::Mod(idx)`), persisting only non-default overrides under `mod_bindings` in `keybindings-client.json` (preserving disabled mods' saved keys).
- `ModKeys::on_input` dispatches `input.action` press/release with Shift chord tracking, no auto-repeat spam, focus-loss `release_all`, and mouse-wheel press+release.

### Gamepad Layer (`d2r-client/src/ui/gamepad.rs`) `[FORK]`

- `PadBindings` maps 14 actions across `Menu` (4 directions, Confirm, Cancel, TabPrev, TabNext) and `Game` (Primary/Secondary Attack, Interact, Inventory, Automap, GameMenu) under `pad_bindings` with context-scoped conflict clearing.
- `GamepadLayer::poll` applies radial deadzone, normalizes triggers (`PAD_LT`/`PAD_RT`), inverts Y to screen-down, dispatches `input.pad` (rewritable/consumable by Wasm mods), and emits menu repeat (`0.4 s` delay / `0.12 s` repeat) or game edges.
- **Platform & verification caveat:** `GilrsBackend` (`gilrs = "=0.11.2"`, WGI, `--features world`) is **Windows-only** (`NullBackend` on Linux) and is **untested on physical controller hardware**.

## 3. Canonical 1-Wide Xvfb Benchmark Protocol

### Profiling Instrumentation

- **`D2R_FRAME_TRACE=<csv>` (`d2r-render-core/src/frame_trace.rs`, `[UPSTREAM]` + `p_gpu_draws` `[FORK]`):** Zero cost when unset (single relaxed atomic load). Logs per-frame CPU ns splits (`bank_ms`, `stage_*_ms`, `units_*_ms`, `cow_{pose,preskin,bank}_ms`, `p_{select,gpu_update,export,write,encode}_ms`, `sel_*_ms`, `cast_step_ms`, `fin_seg{0..4}_ms`, `collect_wait_ms`, `p_draws`, `p_gpu_draws`, `p_vb_writes`) + async GPU timestamps (`gpu_sum_ms`, `gpu_span_ms`).
- **`D2R_UI_FRAME_TRACE=1` (`d2r-client/src/presentation/window.rs`, `[FORK]`):** Logs 60-frame steady-state µs averages (`pre_acq`, `acq`, `world`, `picks`, `model`, `overlay`, `hud_pass`, `ui_gpu`, `present`, `draw`), directly exposing `frame_gap = frame_interval - draw`.
- **`frame-bench` (`d2r-client/src/frame_bench.rs`, `[UPSTREAM]`):** Deterministic headless frame benchmark joining `D2R_FRAME_TRACE`.

### Benchmark Procedure (Strict Rules)

1. Run **strictly 1-wide uncontended** on a private `Xvfb :96 -screen 0 1600x900x24 -nolisten tcp` (never 2-wide; never compete with other GPU jobs). Always build with `--release` (never `iter` for final numbers).
2. Unset `WAYLAND_DISPLAY` and `XDG_SESSION_TYPE`; export `DISPLAY=:96`, `MESA_VK_WSI_DEBUG=sw`, host `VK_ICD_FILENAMES`, `RUST_MIN_STACK=33554432`, `D2R_CLIENT_PRESENT_MODE=novsync`.
3. **Mandatory silence:** Export `D2R_AUDIO=0 D2R_MUSIC=0 D2R_AUDIO_3D=0 D2R_AUDIO_STEAM=0 D2R_LOGO_VIDEO=0 D2R_AUDIO_OFFLINE=44100` and verify `0` game streams in `pactl list short sink-inputs`.
4. Isolate `D2R_SETTINGS_DIR`, `HOME`, `XDG_*_HOME`, writable `D2R_GAME_FILES` cache (separate from read-only `D2R_GAME`), and copied `d2r-saves/` beside the staged binary.
5. Collect **`>= 200` steady-state frames** on idle scenes (`Rogue Encampment` L1, `River of Flame WP` L107, `Pandemonium Fortress` L103, `Fauztinville Entry` L59) **AND `>= 400` frames in active dense combat** (`>= 50` live mobs, e.g. Fauztinville pack with `/god` ON).
6. Record exact map seed and particle counts (procedural seeds vary ambient lava/particle density up to 2.1x). Report **p50 / p95**, HD CPU ms and FPS (including any flat or regressed scenes), and seed-normalized **`us/pdraw`** for combat.

## 4. Measured Optimization Waves (`[FORK]`, upstream-clean PRs)

All measurements below were captured 1-wide on Xvfb (`1600x900`, RADV / RX 9070 XT):

| Wave (`[PR OPEN]`) | Bottleneck | Fix | Measured Before -> After (p50) |
| --- | --- | --- | --- |
| **Load PR A** (`d2r-engine#4`) | Rebuilding CPU particle `Catalogue` (`0.8–1.1 s`) & `DirectSession` every zone hop | Cache `Arc<Catalogue>` across worlds; single-flight `DirectSession::uber` | CPU particle base: **`0.8–1.1 s -> 3.0–7.1 ms`** (100x); `Scene::new` wait: `2.5–5.3 s -> 0–112 ms` |
| **Load PR B** (`d2r-engine#5`) | Re-decompressing shader bundles & spawning 21–153 translator processes | 256 MiB shader RAM LRU + persistent `dxbc-shader-translator serve` pool | Disk bundle decode: **`1.67–4.62 s -> 151.8 ms`** (88–97% RAM hits); spawns: **`21–153 -> 2`** |
| **Load PR C** (`d2r-engine#10`) | `catlap1177` re-building 57–58 particle shader pairs every hop (`5.2–5.6 s`/hop) | 256 CPU + 256 `DeviceScopedLru` `pair_keep` cache, key-decoupled & per-entry stamp | 7-hop `catlap1177`: **`37.9 s -> 4.2 s` (9.0x)**; River of Flame loadscreen: **`11.9 s -> 2.5 s`** |
| **CPU Wave 1** (`d2r-engine#16–18`, `d2r-client#10`) | Legacy CPU per-pixel lighting (`14.8 ms`); broken light count (`32,788`); multi-pass UI text shaping; early swapchain acquire | `LEGACY_BLIT_WGSL` GPU lighting + DT1 opaque spans; conservative spot tile-binning; single-pass text shaping; defer swapchain acquire | Legacy 16:9 Lut Gholein bare: **`56.9 FPS (14.81 ms) -> 234.7 FPS (1.56 ms)`** (4.12x FPS, 9.49x CPU); Harrogath: **`58.0 -> 219.3 FPS`**; lights: `32,788 -> 19` |
| **HD Wave 2** (`d2r-engine#19–22`) | Offscreen particles ticking (2,498/f in RoF); unbatched billboards; 67–73 MB/100f `t5` upload churn; redundant model bank staging | Frustum cull particle ticks & idle ambient casts; billboard batching + pass dedup; `DecalGridCache` + light-grid diff; static model bank dedup | RoF WP (`iter`): **`38.66 -> 55.97 FPS`** (+44.8%), `particle_tick_ms 23.74 -> 10.52 ms`; Fortress: **`55.28 -> 64.22 FPS`**; `TILES` bytes: Rogue **`-99.0%`**, Fortress **`-96.3%`** |
| **HD Wave 3 + Window Cache** (`d2r-engine#19–24`, `d2r-client#12`) | `~4.2 ms` X11 `frame_gap`; 1,500+ ribbon draws & 1,381 VB writes in combat; allocs in anim/crossfade; combat heavy-cast serialization (`-22%`) | `CachedWindowState`; multi-segment ribbon strip batching; zero-alloc anim & parallel crossfade skinning; `SharedBytes` sidecars; `total_live < workers` heavy-cast guard | `frame_gap`: **`3.91–4.26 -> 1.05–1.57 ms`**; Rogue `rel`: **`67.57 FPS`**; RoF `rel`: **`90.40 FPS`**; Fortress `rel`: **`78.02 FPS`**; Fauztinville Entry `rel`: **`138.58 FPS`**; **68–74 mob Combat:** `p_draws 1,591 -> 65 p_gpu_draws` (24.5x), `p_vb_writes 1,381 -> 0`, `cow_pose -72%`, **`83.10 FPS`** (`rel`), `cast_step_us/pdraw` **3.48x faster** |

## 5. Six Non-Regression Rules

1. **Never query `winit::Window` geometry/visibility/minimized on the render hot path:** Always read `CachedWindowState` (`d2r-client/src/display.rs`, updated on `WindowEvent`); direct queries reintroduce `~3 ms/frame` synchronous X11 latency.
2. **Never serialize multi-cast worker fan-out when many casts are live:** Gate single-cast inner parallelism on `total_live < workers` (`d2r-render-skills/src/map_particles/cast.rs`); unconditional serialization regressed combat FPS by `-22%` (`cast_step_ms` +317%) and starved `pending_hammer_rx`.
3. **Never drop or mass-invalidate cross-world shader/particle caches on map transition:** Keep `pair_keep` decoupled from positional index/container path and key bundle-stamp validation per-entry (never whole-cache on shared bundle append).
4. **Always benchmark both idle AND dense combat (`>= 50` mobs):** Idle-only runs missed a `-22%` Wave 3 combat regression that only dense combat caught.
5. **Defer swapchain acquire until after CPU compositing in Legacy 2D** and avoid per-frame `push_error_scope` + `block_on(scope.pop())` on healthy steady-state acquires (`surface.rs`).
6. **Respect GPU/VRAM concurrency budgets in CI/testing:** On a 16 GiB GPU (~1.84 GiB VRAM / ~2.28 GiB RSS per `800x450` low-settings instance), cap concurrent runs to `<= 4–5` low-settings (`800x450`), `<= 2` high-res (`1600x900`) screenshot runs, and strictly **`1`-wide** for FPS/`D2R_FRAME_TRACE` profiling.

## 6. Key Display & Profiling Environment Variables

| Env Var | Default / Values | Scope | Effect |
| --- | --- | --- | --- |
| `D2R_FRAME_TRACE` | unset / `<csv>` | `[UPSTREAM]` (+`p_gpu_draws` `[FORK]`) | Per-frame CPU ns splits + GPU timestamps CSV. |
| `D2R_UI_FRAME_TRACE` | off / `1` | `[FORK]` | 60-frame average µs UI phase & `frame_gap` breakdown. |
| `D2R_CLIENT_PRESENT_MODE` | `Fifo` `[FORK]` / `fifo\|vsync\|immediate\|mailbox\|novsync` | `[UPSTREAM]` | Overrides swapchain present mode. |
| `D2R_CLIENT_PRESENT_TRACE` | off / `1` | `[UPSTREAM]` | Logs per-frame `acquire_us`, `world_us`, `ui_us`, `submit_us`, `present_us`. |
| `D2R_SURFACE_RECOVER` / `D2R_SURFACE_RETRY_ANY` | on / on (`0` off) | `[UPSTREAM]` | Toggle swapchain sleep recovery and transient configure retry. |
| `D2R_PARTICLE_PAIRS_KEEP` / `D2R_PARTICLE_TICK_CULL` | on / on (`0` off) | `[FORK]` | Toggle cross-world particle shader pair cache and frustum tick culling. |
| `D2R_SHADER_MEM_CACHE_MB` / `D2R_TRANSLATOR_SERVE` | `256` / on (`0` off) | `[FORK]` | Decoded shader RAM LRU size (MiB) and persistent translator worker pool. |
| `D2R_VRAM_WINDOW_MIB` / `D2R_GPU_IDLE_KEEP` | `256` / default | `[UPSTREAM]` | Tune GPU VRAM ledger window budget and eviction (watchdogs: `UPLOAD_STALL_S=30`, `FRAME_HANG_S=120`). |
