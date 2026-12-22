# Test Pyramid and Muted Linux Vulkan Xvfb

> Scope: Shared | Status: `[UPSTREAM]` + `[FORK]` tagged per tier & surface | Baseline: 2026-12-22
> Verified against: `d2-proto`, `d2-server`, `d2-gateway`, `d2r-engine`, `d2r-client`, `d2r-mod-launcher`, `wasm-gate`, and Median XL 2012 live verification runs.

Always climb from the cheapest offline tier that can answer your question. Launch a live GPU client only when unit tests, headless server runs, goldens, asset censuses, DRLG sweeps, and `wasm-gate` cannot prove the rendering, input, or runtime behavior.

## 1. Ten-Tier Test Pyramid

| Tier | Scope & Provenance | Exact Command(s) | Required Inputs | Empirical Cost | Proves | Does Not Prove |
| --- | --- | --- | --- | --- | --- | --- |
| **1. Unit & data-free integration** | Pure Rust logic across all 6 repos (`[UPSTREAM]`, extended `[FORK]`) | `d2-proto`: `cargo +1.99.1 test --workspace --features quic`<br>`d2-gateway`: `cargo +1.99.1 test --locked --features quic`<br>`d2-server`: `cargo +1.99.1 test --locked --features quic --lib --bins`<br>`d2r-engine`: `cargo +1.99.1 test -p d2r-ui` / `-p d2r-map --lib` / `-p d2r-render-skills --features map-viewer`<br>`d2r-client`: `cargo +1.99.1 test --features world,quic --lib`<br>`d2r-mod-launcher`: `cargo +1.99.1 test --workspace` | Data-free by default; `NODE_SUPERVISOR_MODS_FIXTURE_DIR=<mods>` for launcher manifest-parity; `--features map-viewer` for `d2r-render-skills`; `--features world` for `d2r-client` | Seconds to ~2 min incremental; CPU-only, no PG | Codec bit-exactness, state machines, wire framing, UI layout logic, mod manifest/hook dispatch | Retail CASC/MPQ table compat, GPU rendering, live client-server sync |
| **2. Headless server & vertical slice** | Real `d2-server` over loopback TCP/QUIC (`[UPSTREAM]` `native-e2e.sh`; `[FORK]` `extended_vertical_slice.rs`, vertical-slice runner) | `D2_SERVER_TEST_DATA=<d2-mpq> d2-server/scripts/native-e2e.sh`<br>`D2_SERVER_TEST_DATA=<d2-mpq> cargo test --release --locked --all-targets -- --include-ignored --test-threads=1`<br>`D2_SERVER_BIN=<bin> D2_SERVER_TEST_DATA=<d2-mpq> cargo test --locked --test realm -- --ignored --test-threads=1` | Classic MPQ dir (`D2_SERVER_TEST_DATA`), D2R install (`D2_SERVER_TEST_DATA_D2R` / `D2R_GAME`), mod pkg (`D2_SERVER_EXTENDED_MOD_DIR`); `--test-threads=1` required for frame-timing assertions | ~1–5 min per suite; CPU-only | Real TCP/QUIC handshakes, wide stats, `10x6`/`10x8` grids, save round-trip & `v105` vs `0x5844_0069` cross-rejection, combat/loot/quests/rejoin | Visual rendering, shader translation, VRAM budget, X11/winit input |
| **3. Golden C++ oracle parity** | `[FORK]` (`tools/run_golden.py`) | Emit: `python3 -I tools/run_golden.py --oracle-root <cpp-repo> --scratch-dir <tmp> --out-dir <tsv-dir> --all`<br>Check drift: append `--check` | C++20 `g++`, read-only C++ oracle repo (`--include-dir` for pure `*_logic.h` headers), scratch & output dirs | <5 s for 10 emitters (`block_rate`, `charm_dup`, `charm_length`, `cube_dupe`, `lob_aim`, `merc_equip`, `pet_spread`, `spirit_warp`, `stun_len`, `whirlwind`) | Exact numerical parity between ported Rust rules and legacy C++ `*_logic.h` headers | Live table wiring, packet delivery, client presentation |
| **4. Asset, table, VFX & audio census** | `[UPSTREAM]` (`pvm-census`, `vfx-census`, `transparency-census`) + `[FORK]` mod censuses in `d2r-engine` | `D2R_MOD_DIR=<mod> D2R_GAME=<d2r> D2R_GAME_FILES=<cache> cargo test -p d2r-audio --test mod_sound_census -- --ignored --nocapture`<br>`... cargo test -p d2r-map --test mod_map_census -- --ignored --nocapture`<br>`... cargo test -p d2r-particles --test mod_particles_census -- --ignored --nocapture`<br>`cargo run -p d2r-render-skills --features map-viewer --bin particle-pack-census -- --mod-dir <mod> --cache-dir <cache>` | Read-only D2R CASC (`D2R_GAME`), writable cache (`D2R_GAME_FILES`), mod dir (`D2R_MOD_DIR`); CPU-only | ~10–60 s each; CPU-only | Every mod `sounds.txt` row & FLAC decodes, every DS1/DT1/preset/biome/GR2 parses, every `.particles` binds/ticks 600 frames and passes render-side packaging | Visual look, GPU shader compilation, runtime FPS |
| **5. DRLG server vs engine parity** | `[FORK]` (`d2-server-drlg` + `d2r-map` `drlg_snapshot` examples + `tools/drlg_parity.py`) | Build `cargo build --release --example drlg_snapshot` in both repos, then:<br>`python3 tools/drlg_parity.py --server-bin <srv> --engine-bin <eng> --game-dir <d2r> --mods-dir <mod> --levels all --seeds 1..64 --diffs 0..2 --out-tsv <report.tsv>` | Read-only D2R install, optional mod dir, optional `levels.tsv`; seeds MUST start at `1` (`0` triggers `ZeroSeed` in `d2r-map`). CPU-only | ~1–4 min for 59–138 levels x 64 seeds x 3 diffs (11,328–26,496 tuples) | Exact agreement of `status`, `rect`, `drlg_type`, room multisets, warp multisets, and `collision_fnv1a64` | Entity/monster spawning; doorway passability when benign static-gate collision diffs exist (requires BFS probe) |
| **6. Wasm guest gate** | `[FORK]` (`wasm-gate`, AGPL-3.0 external repo — invoke in place) | `cargo test --manifest-path /path/to/wasm-gate/Cargo.toml -- --nocapture` with `D2R_COMMUNITY_WASM_DIR`, `D2R_GATE_EXCEL_DIR`, `D2R_GATE_STRINGS_JSON`, `D2R_GATE_EXTRA_MODS` | `wasm32-unknown-unknown` target; real full-size mod `.txt`/`.json` tables recommended over synthetic fixtures. CPU-only | 0.24 s prebuilt `.wasm`; ~6 s with build | Every `.wasm` passes `lifecycle.world_enter` + 60 `hud.tick` calls under real `WasmLimits::default()` (`100M` fuel, `64 MiB` RAM) with zero traps, OOF, OOB, `unreachable`, or lost hooks | Rendered HUD layout, live packet/telemetry payloads beyond synthetic ticks |
| **7. GPU harness & Release Gate** | `[UPSTREAM]` (`d2r-client/scripts/gpu_harness/`, `release_gate.py`, `stage` + `d2r-stage-server`, `frame-bench`, `bestiary3d`, `lobby-shots`) | `python3 -I -m scripts.gpu_harness <subcommand>` (`blood_moor_walk`, `realm_char_create`, `tooltip_matrix`, `diablo_clone`, `gateway_restart`, `chronicle_portal`, `heavy_armor_drift`, `warlock_lifecycle`, `mosaic_assassin`, `colossal_summit`, `colossal_jewels`)<br>`python3 -I scripts/release_gate.py run --gateway-rev <sha> --gateway-sha256 <hex>`<br>`d2r-client stage SCENE.json --out DIR [--hud]` | Real GPU (DX12 Windows/Wine or Vulkan Linux), `D2R_GAME`, writable `D2R_GAME_FILES`, `dxbc-shader-translator`, `D2R_GPU_RUN_PY` host lock wrapper, `--test-drivers` | 15–120 s per subcommand (`release_gate.py` caps each leg at 480 s) | End-to-end GPU rendering, shader translation, contact sheets, `D2R_CLIENT_PRESENT_TRACE`, `D2R_HAND_LOG` drift, A-B-A flicker, `regression_registry.json` & `native_deps_guard`/`bevy_guard` | Unscripted human UX, Linux X11 desktop window-manager quirks |
| **8. Live client under Xvfb (Linux Vulkan)** | `[FORK]` operational workflow (`tools/run_xvfb_client.py`) | `Xvfb :96 -screen 0 1600x900x24 -nolisten tcp` + native Linux `d2r-client` (`--features world,quic`) + `MESA_VK_WSI_DEBUG=sw` + 3-layer mute + `xdotool`/`import` (full recipe in §2) | Real GPU + Vulkan ICD (`RADV`), `Xvfb`, `xdotool`, `import`, read-only `D2R_GAME`, writable `D2R_GAME_FILES`, `dxbc-shader-translator`, cookie/GUID/serial (or `--test-drivers`) | 30 s–10 min per sweep; ~1.84 GiB VRAM + ~2.28 GiB RSS at `800x450` | Full windowed Vulkan swapchain, HD 3D + `G` Legacy 2D rendering, real mouse/keyboard hit-testing, all mods + Wasm overlays, FPS/`D2R_FRAME_TRACE`, save/reload, silence audit | Windows DX12 swapchain/IME/UAC/antivirus, multi-user WAN latency |
| **9. Multi-node PG16 + QUIC E2E** | `[FORK]` (ephemeral rootless PG16 + `--release --features quic` binaries) | Custom Rust E2E runner booting ephemeral PG16 (`initdb`/`postgres`), `d2-gateway`, and 2x `d2-server` nodes (`--features quic`, staging mTLS certs) | PostgreSQL 16 (`initdb`/`pg_ctl`), compiled `d2-gateway` + `d2-server` (`--features quic`), `D2R_GAME`, mods dir, staging mTLS certs, real cookie for `0xE6` | ~30–90 s; CPU-only | Zero-TCP posture, `d2-node/1` mTLS enrollment, `0xE6` TLS-exporter identity, `0xE4` Ed25519 `QuicJoinTarget`, `D2SG` save groups + mirror/journal parity, hub restart survival, cross-node hops, supersession (exit `75`), `--restore-recovery`, `0xE5` regions, Global Chat, `SIGTERM` drain (exit `0`) | Client GPU/UI presentation, real internet NAT/packet-loss hole-punching |
| **10. Manual playtest** | `[UPSTREAM]` + `[FORK]` (`d2r-mod-launcher` or `Play*.cmd`) | Launch via `d2r-mod-launcher` (Linux/Windows) or `Play-3.4-TCPIP.cmd` / `Play-3.4-Gateway.cmd` | Full D2R install, valid Battle.net cookie (<30 days), audio output, monitor | Unbounded | Real-world feel, audio balance, long-session leaks, WM / Alt-Tab / VSync tearing | Repeatable CI regression verdicts |

## 2. Muted Linux Vulkan Xvfb Recipe

Every live automated client run on Linux MUST follow this recipe so it never steals focus, never emits audio, never touches the user's real game install or saves, and exits cleanly.

### 2.1 Private Display, Resolution, and Vulkan WSI `[UPSTREAM]`

1. **Private `Xvfb` on an unused display (`:96`–`:98`), never `:0`:**
   ```bash
   Xvfb :96 -screen 0 1600x900x24 -nolisten tcp > "$LOGS/xvfb.log" 2>&1 &
   XVFB_PID=$!
   # Wait for /tmp/.X11-unix/X96 before launching client
   ```
2. **Strip desktop session variables** so `winit` cannot attach to Wayland or steal focus:
   ```bash
   unset WAYLAND_DISPLAY XDG_SESSION_TYPE
   export DISPLAY=:96
   ```
3. **Strict 16:9 aspect ratio:** `d2r-engine/crates/d2r-map/src/renderer_prep.rs` rejects non-16:9 extents such as `800x600` (`extent aspect differs from the packet aspect`). Use `1600x900x24` on `Xvfb` (downscaling PNG captures to `800x450` with Lanczos if thumbnails are needed); pass `800x450` for headless `frame-bench`.
4. **Software WSI over Vulkan (mandatory on plain `Xvfb`):** `Xvfb` lacks DRI3, causing `No DRI3 support detected - required for presentation` without `MESA_VK_WSI_DEBUG=sw`:
   ```bash
   export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/radeon_icd.json  # match host GPU ICD
   export MESA_VK_WSI_DEBUG=sw
   export RUST_MIN_STACK=33554432   # 32 MiB stack prevents deep asset/shader/Wasm init overflow
   ```
   Under Wine + `vkd3d-proton`, plain `Xvfb` still freezes after frame 1 due to missing DRI3; use native Linux Vulkan `d2r-client` on `Xvfb`, or offscreen `frame-bench`/`stage` under Wine.

### 2.2 Mandatory Muting (Three-Layer Defense) `[UPSTREAM]`

Always combine all three layers so zero sound escapes to host speakers without ever muting unrelated user audio (music players, calls, default sink):

1. **Layer 1 — Device-less offline mixer (`d2r-client/src/item_sounds.rs`):**
   - Export `D2R_AUDIO_OFFLINE=44100` (any rate in `8000..=192000` Hz). `open_output()` skips `Output::probe()` / `Output::open(...)` and opens **zero** PulseAudio/PipeWire streams (`item sounds: installed item tables and sounds.txt samples on no device`).
2. **Layer 2 — Subsystem and intro-video disable flags (`d2r-bestiary-view/src/audio.rs`):**
   ```bash
   export D2R_AUDIO_OFFLINE=44100
   export D2R_AUDIO=0
   export D2R_MUSIC=0
   export D2R_AUDIO_3D=0
   export D2R_AUDIO_STEAM=0
   export D2R_LOGO_VIDEO=0
   ```
   As an extra fallback inside `$D2R_SETTINGS_DIR/settings1300.json`, set `audio.sound = 0`, `audio.music = 0`, and `viewer.audio = false`.
3. **Layer 3 — Game-stream-only `pactl` audit (before, during, and after the run):**
   ```bash
   pactl list short sink-inputs | grep -iE 'd2r|wine|diablo'
   ```
   Expect **0** matching lines. If a Wine or legacy build spawns a game stream, parse `pactl list sink-inputs` blocks and mute **only** sink-input indices whose `application.name` or `application.process.binary` matches `(?i)d2r-client|wine|diablo` (`pactl set-sink-input-mute <id> 1`). Never mute the default sink or unrelated applications.

### 2.3 Isolated Paths, Cookie Auth, and Low-Settings Profile `[UPSTREAM]` / `[FORK]`

- **Read-only retail install vs writable cache (critical trap):**
  - `D2R_GAME=/path/to/d2r-retail` — read-only install holding `.build.info` and CASC storage (`d2r-assets/src/casc.rs`). Never write here.
  - `D2R_GAME_FILES=$RUN/cache` — separate **writable** cache directory (`d2r-assets/src/gamefiles.rs`). Pointing `D2R_GAME_FILES` at read-only `D2R_GAME` causes CASC I/O errors.
- **Isolated settings, home, and saves:**
  - Export `D2R_SETTINGS_DIR=$RUN/settings`, `HOME=$RUN/home`, `XDG_CONFIG_HOME=$RUN/xdg-config`, `XDG_DATA_HOME=$RUN/xdg-data`, `XDG_CACHE_HOME=$RUN/xdg-cache`.
  - `d2r-client` checks `d2r-saves/` (3.4) or `1.14d-saves/` (1.14d) **beside the running binary first**, then in `cwd`. Stage/symlink `d2r-client` into `$RUN/play/` and copy test saves into `$RUN/play/d2r-saves/` so runs never mutate real saves.
  - Point `D2R_TRANSLATOR=/path/to/dxbc-shader-translator` at the out-of-process shader translator binary.
- **Battle.net cookie check on Linux:** Player entry modes (`realm`, `cinema`, `--ui-preview`) run `cookie_check::require` fail-closed. Pass `--cookie-path "$COOKIE_PATH" --machine-guid "$GUID" --volume-serial "$VOL_SERIAL"` (keep values in shell variables; never echo or log them). Passing `--test-drivers` as the **last** argument after `play`/`realm` bypasses the cookie check and arms `D2R_HAND`.
- **Canonical offline/local-server launch:**
  ```bash
  "$RUN/play/d2r-client" \
    --mods-dir "$RUN/mods" \
    --cookie-path "$COOKIE_PATH" --machine-guid "$GUID" --volume-serial "$VOL_SERIAL" \
    --d2r --shared-stash realm \
    --server-exe "$SERVER_BIN" --server-data-dir "$D2R_GAME" \
    > "$LOGS/client.log" 2>&1 &
  CLI_PID=$!
  ```
- **Low-settings env profile** (for fast smoke or multi-instance runs):
  `D2R_TEXTURE_QUALITY=low D2R_TEXTURE_ANISOTROPY=1x D2R_CHARACTER_DETAIL=low D2R_ENVIRONMENT_DETAIL=low D2R_TRANSPARENCY_QUALITY=low D2R_VFX_QUALITY=low D2R_VFX_LIGHTING_QUALITY=low D2R_SHADOW_QUALITY=1 D2R_ANTIALIASING=0 D2R_AMBIENT_OCCLUSION=0 D2R_FRAMECAP=15`.

### 2.4 Focus-Safe Input, Captures, Teardown Order, and VRAM Caps

- **Window focus under bare `Xvfb`:** Without a window manager, X11 drops keyboard events until focus is set explicitly. Poll `DISPLAY=:96 xdotool search --onlyvisible --name .`, wait for `realm stage source online` in `$LOGS/client.log`, and call `DISPLAY=:96 xdotool windowfocus --sync "$WID"` before every `mousemove`, `mousedown`/`mouseup`, `key`, or `type`.
- **Screenshots:** Capture with `import -display :96 -window root "$SHOTS/shot.png"`, or use built-in frame dumps (`D2R_CLIENT_FRAME_DUMP_DIR`, `D2R_CLIENT_MOVE_SCRIPT_DUMP`).
- **Clean shutdown order (CRITICAL):** Always stop `d2r-client` **before** stopping `Xvfb` — killing `Xvfb` first triggers a `winit`/X11 teardown panic (`XIO: fatal IO error 2`).
  1. Prefer graceful exit: Save & Exit -> Quit, touch `D2R_STOP_FILE`, or set `D2R_CLIENT_EXIT_AFTER_WORLD_S=N`.
  2. Otherwise send `SIGTERM` (wait 6 s, then `SIGKILL`) strictly in order: `d2r-client` -> `d2-server` -> `d2-gateway` -> `Xvfb`.
  3. Reap only PIDs you spawned (never broad `pkill -f`), verify zero orphan PIDs, and re-run the `pactl` silence audit.
- **VRAM concurrency caps and GPU watchdogs:**
  - Measured on a 16 GiB GPU (`800x450` low-settings `frame-bench`): ~1,835 MiB VRAM (`1,670–2,032` MiB) and ~2,280 MiB RSS (`~3,007` MiB peak) per instance; hits >83% VRAM at N=6.
  - **Hard operational caps:** max **4–5** concurrent low-res (`800x450`) runs; max **2** concurrent high-res (`1600x900`) screenshot runs (separate displays `:96`, `:97`); strictly **1** uncontended instance for FPS or `D2R_FRAME_TRACE` profiling.
  - **Built-in watchdogs (`d2r-render-core/src/world_limits.rs` `[UPSTREAM]`):** `UPLOAD_STALL_S = 30` s (exits if GPU upload queue stalls with zero bound windows), `FRAME_HANG_S = 120` s (watchdog aborts stalled frame loop), `FRAME_HOLD_S = 600` s (one-time shader/DLSS init), `VRAM_WINDOW_EST = 256 MiB` (override via `D2R_VRAM_WINDOW_MIB`).

## 3. Automated Driving Surfaces and Test Saves

### 3.1 Built-in Drivers and Control Channels `[UPSTREAM]`

- **`D2R_HAND` (`d2r-client/src/presentation/window/hand.rs`):** Armed only with `--test-drivers`. Drives synthetic cursor/button/keyboard sequences through the real shipped window input path with zero focus steal. Comma-separated `kind:SECS[:args]` segments cover movement (`up`, `hold`, `goto`, `wall`, `mobs`, `tocorpse`, `togold`), combat (`rclick`, `rmob`, `lmob`, `hunt`, `skill`), world interaction (`wp`, `obj`, `lnpc`, `tostash`, `tomerchant`), UI/items (`esc`, `inv`, `stash`, `cube`, `vendor`, `uclickbag`, `bindhotkey`, `options`, `saveexit`), and hovers (`hoverskill`, `hovereq`, `hoverbag`, `hoverworld`). Pair with `D2R_HAND_LOG=<csv>` (per-frame `ms,segment,down,hero_x,hero_y,server_x,server_y`) and `D2R_HAND_DUMP_SEGS` / `D2R_HAND_DUMP_MS`.
- **`D2R_CLIENT_MOVE_SCRIPT` (`d2r-client/src/move_script.rs`):** Drives `run`, `run-out`, `stash`, `shrine`, etc., with optional time-strip PNGs (`D2R_CLIENT_MOVE_SCRIPT_DUMP`, default `250 ms` cadence via `D2R_CLIENT_MOVE_SCRIPT_DUMP_MS`).
- **`d2r-client attach ADDRESS HASH TOKEN CLASS CHAR`:** Headless D2GS client accepting stdin commands (`walk X Y`, `run X Y`, `skill ID`, `cast X Y`, `cast-on TYPE ID`, `read`, `hud`, `items`, `monsters`, `quit`) or env scripts (`D2R_MOVE_SCRIPT`, `D2R_PANELS_SCRIPT=1`, `D2R_CLIENT_UI_SCRIPT=menu`, `D2R_WIRE_CONSOLE=1`).
- **`d2r-client stage SCENE.json --out DIR [--hud]` + `d2r-stage-server`:** Deterministic offline 1.14d loopback stage server (`hello`, `ready`, `arm`, `hero`, `frame`, `disarm`, `done`/`fail`, `close`, `--lifeline`) for skill/monster VFX stills and videos without login or a full game server.
- **`d2-server serve-control --debug-commands` (`d2-server/src/debug_commands.rs`):** Line-delimited JSON on stdin/stdout (`{"cmd":"debug","op":...,"name":"<Char>"}`) supporting 7 ops: `spawn-monster` (`class`, `dx`, `dy`, `dead`), `spawn-corpse` (`class`, `dx`/`dy` or `x`/`y`, `count` 1–64), `spawn-item` (`code`, `quality` 1–8 or name, `level`, `row`, `sockets` 0–6), `spawn-kit` (`base`, `sockets`, `runes` up to 6), `warp` (`level`), `player`, and `monster` (`guid`).

### 3.2 `dev-menu` Builtin and Debug Slash Commands `[FORK]` / `[PR OPEN]`

- **`dev-menu` UI panel (`0xEC` mod channel, `[FORK]`):** Off-by-default builtin excluded from required production manifests; default hotkey `Ctrl+F12` (secondary `F12`) plus HUD `Dev` button. Enforces a 10-frame per-player cooldown (`COOLDOWN_FRAMES = 10`) and logs `[dev-menu:audit] account=... player=... op=... result=... status=... detail=...`. Contains **5 tabs**:
  1. `Items` (`OP_SPAWN`: catalog items and runeword kits)
  2. `Travel` (`OP_TRAVEL` cross-act area warp, `OP_TRAVEL_UBER` Uber areas)
  3. `Character` (`OP_SET_LEVEL` up to `max_level`, `OP_SET_STAT`)
  4. `Unlocks` (`OP_UNLOCK_WAYPOINTS` across Normal/Nightmare/Hell)
  5. `Quests` (`OP_COMPLETE_QUESTS` with two-step armed confirmation)
- **9 server debug slash commands (`[FORK]`, `[PR OPEN]` `d2-server#3` + `d2r-client#11`):** Forwarded over `C2S 0x15 Say` (`d2r-client/src/wire/chat_input.rs` whitelists all 9 so client does not swallow them into `ChatLine::Realm`):
  - `/god`, `/godmode [on|off]` — toggles damage immunity (heals if alive; refuses dead revive).
  - `/gold [amount]` — fills gold to `level * 10_000` or adds clamped `amount`.
  - `/heal` — cures harmful states and restores HP/Mana/Stamina (refused while dead).
  - `/level <n>` — raises level strictly upward (`current < n <= max_level`).
  - `/respec` — resets stats and skills.
  - `/killall` — kills hostile monsters in current level; spares town NPCs, pets, tokens, and other levels.
  - `/devhelp`, `/debug` — prints available dev slash commands.
- **CRITICAL authorization split (do NOT conflate):**
  - **`0xEC` `dev-menu` panel (`d2-server-data/src/builtins/dev_menu.rs`):** Allowed in `SinglePlayer`/`LanHost` for `host_seat() == Some(sender)`; on Phase 1 `--store` realms, allowed for gateway-vouched accounts in `--dev-menu-accounts` / `D2_SERVER_DEV_MENU_ACCOUNTS`; on Phase 2 `--link-bundle` realms, refuses CLI/env lists and authorizes **only** from `FLAG_DEV_MENU` (`0x08`) inside the Ed25519-signed `JoinTicket`.
  - **Debug slash commands (`live_world.rs` / `live_world_social_cmds.rs`):** Require `session_policy.is_player_owned()` **AND** `dev-menu` builtin enabled **AND** `seated_host()`. They are **strictly SP/LAN host-only** — allowlisted realm accounts on server-managed games cannot invoke debug slash commands.
- **Other slash commands:** `/players <1-8|auto|0|reset>` (`[UPSTREAM]`, any player), local client `/fps`, `/framerate`, `/nopickup`, `soundchaosdebug`, `/ignore*`/`/filtermsg*` (`[UPSTREAM]`), and `/g <msg>` / `/global [on|off]` (`[FORK]`, authenticated realm sessions).

### 3.3 Test Save Generators `[UPSTREAM]`

- **`d2r-client/tools/d2r-test-saves`:** Zero game files required; emits deterministic (`FIXED_TIMESTAMP = 1_797_033_600`) level-99 `.d2s` rosters for 1.14d (`v96`) and D2R 3.4 (`v105`) including `TestWarlock` and `MosaicSin`:
  ```bash
  d2r-test-saves --out DIR --format all|classic|d2r
  ```
  *Caveat:* Vanilla `v105` saves are rejected under `DataProfile::D2r34Extended` (`0x5844_0069`); create fresh extended characters or run the offline importer.
- **`d2-proto/tools/d2hero`:** Requires classic MPQs (`--game DIR` / `D2HERO_GAME`) and optional `--d2r-tables DIR` (`D2HERO_D2R_TABLES`). Subcommands: `gen`, `edit`, `dump`, `roundtrip`, `convert --to classic|d2r [--drop]`, `selftest`, `totals`, `import`, `tables`, `cat`. Cross-check externally via `node d2-proto/tools/d2hero/xcheck/xcheck.cjs --d2hero <bin> --game <dir> --d2s node_modules/@dschu012/d2s SAVE.d2s`.

## 4. Known Pre-Existing Failures & Invocation Baseline

Most stack repos have no PR-triggered GitHub Actions CI (`d2-server` has manual `workflow_dispatch`; `d2r-client` has tag/Windows cross-build release CI). Distinguish invocation pitfalls and documented baseline failures from regressions before blaming your change:

### 4.1 Mandatory Flags and Env Vars (Not Regressions)

- **`d2r-client` requires `--features world`** (or `--features world,quic`): omitting `--features world` fails compilation due to pre-existing `serde` gating in `char_bindings.rs` and `mods.rs` (`[FORK]` baseline).
- **`d2r-render-skills` requires `--features map-viewer`:** default features omit `map-particles`/`map-shadow` and fail in `cast_shake.rs`, `map_cold.rs`, and `unit_overlay.rs`.
- **`d2-server` requires `--test-threads=1`:** both `mod_system` tests and timing-sensitive E2E suites flake under parallel execution (`cargo test --release --locked --all-targets -- --test-threads=1`).
- **`D2R_GAME` + writable `D2R_GAME_FILES`:** 11 `d2r-ui` tests and `d2r-client` `mods::tests::startup_mounts_enabled_mod_asset_overlays_onto_game_files` fail if `D2R_GAME_FILES` is unset or points at a read-only retail install (with both set properly, `d2r-ui` passes 1,040/1,040).
- **`NODE_SUPERVISOR_MODS_FIXTURE_DIR=<mods>`:** Required for `d2r-mod-launcher` manifest-parity unit tests.

### 4.2 Documented Pre-Existing Failure Baseline (2026-12-22)

- **46 pre-existing engine + client failures (`cargo test --no-fail-fast`):**
  - `d2r-engine`: **10 failed** (of 2,035 across `-p d2r-legacy`, `-p d2r-render-skills`, `-p d2r-render --features map-viewer`; separately, 67 installed-game tests in `d2r-render-skills` `lib map_particles` fail if `D2R_GAME_FILES` is unset).
  - `d2r-client`: **36 failed** (of 3,498 with `--features world`, including 4 `ui::automap` tests and 5 `realm_ui::{account,lobby_shots,login}` tests expecting `D2R_GAME_FILES` / Windows CASC paths).
- **`d2-server` pre-existing failures:**
  - `d2-server-game`: `session::tests::open_host_trickles_the_periodic_save_and_a_quest_save_file_goes_at_once` (debug-mode `frame - checkpoint` subtraction overflow) and `multi_peer::tests::d2r_tests::pipelined_native_upload_and_join_act_cross_the_queue_and_return_on_stop` (`ConnectionReset`).
  - `d2-server-data --lib`: `ragdoll_mod::tests::corpse_explosion_launches_with_skill_throw_dist_and_early_settlement_enables_chain_relaunch`.
  - `tests/extended_vertical_slice.rs` requires `D2_SERVER_TEST_DATA_D2R` or `D2R_GAME`.
- **`d2-gateway`:** `tests/realm.rs` (7 tests) requires an active realm/PostgreSQL 16 test harness.
- **22 benign DRLG collision-only diffs (`[FORK]` parity baseline):** Across the 59 remade+key levels (11,328 tuples), non-collision diffs (`status`, `rect`, `drlg_type`, `room_geom`, `preset_ds1`, `warp`) and errors MUST be **0** — any non-zero value is a regression. Residual `collision_fnv1a64`-only diffs on 22 of 55 remade levels (4 preset Ubers `13, 59, 84, 125` + 18 mazes) and 44 vanilla levels come from documented static-gate vs seeded-variant differences; verify passability via BFS (`0` severed warps/doorways, `<= 2%` main-component shrink).

**Baseline verification rule:** Never assume a failing test is pre-existing without reproducing the exact same command on the unmodified base commit (or a clean worktree). Check `d2r-client/scripts/regression_registry.json` (`[UPSTREAM]`) for accepted fix IDs, required `D2R_*` rollback switches, and `release_gate.py` assertions.
