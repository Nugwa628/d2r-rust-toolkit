# Architecture and Repository Graph

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Baseline: 2026-12-22
> Applies to: 5andr0 D2R Rust stack (`casc-reader-rs`, `d2-proto`, `d2-server`, `d2-gateway`, `d2r-engine`, `d2r-client`, `d2r-mod-launcher`) and standalone Wasm mod workspaces.

## 1. Repository and Crate Boundaries

Seven core repositories form the stack, plus an optional standalone Wasm plugin workspace pattern. License boundaries are strict: GPL-3.0 shader translation runs out-of-process, MIT crates (`casc-reader-rs`, `d2r-mod-sdk`) never link AGPL code, and all product binaries (`d2r-client`, `d2-server`, `d2-gateway`, `d2r-mod-launcher`) are AGPL-3.0-or-later.

| Repository | License | Scope | Key Workspace Crates & Responsibilities |
| --- | --- | --- | --- |
| `casc-reader-rs` | MIT | `[UPSTREAM]` | `casc-reader`: pure-Rust read-only local CASC storage reader (`.build.info`, TVFS root, `.idx`, ENCODING, BLTE raw + zlib via `flate2/zlib-rs`). |
| `d2-proto` | AGPL-3.0-or-later | `[UPSTREAM]` + `[FORK]` | Shared wire, save, table, and mod crates (`d2-bits`, `d2-bnet`, `d2-compat`, `d2-gs`, `d2-items`, `d2-mod`, `d2-mpq`, `d2-realm`, `d2-realm-tls`, `d2-save`, `d2-tables`, `d2hero`, `xtask` `[UPSTREAM]`; `d2-link`, `d2-tickets`, `d2-transport` `[FORK]`). |
| `d2-server` | AGPL-3.0-or-later | `[UPSTREAM]` + `[FORK]` | Headless D2GS server (`d2-server` bin+lib, `d2-server-data`, `d2-server-drlg`, `d2-server-game`). Subcommands: `serve-tcpip`, `serve-control`, `serve-realm`, `serve-counter`, `serve-probe`, `check-data`, `check-save` `[UPSTREAM]`; `node-identity`, `runtime_profile`, `dev_menu_accounts`, QUIC admission, 7 opt-in server builtins `[FORK]`. |
| `d2-gateway` | AGPL-3.0-or-later | `[UPSTREAM]` + `[FORK]` | Realm hub for BNCS (`6112`) and MCP (`6113`). `[UPSTREAM]`: TCP + loopback RESP store (`127.0.0.1:6380`) + `redb`/PostgreSQL KV. `[FORK]`: QUIC (`d2-gateway/1`), `d2-node/1` mTLS `LinkHub`, `d2link` PG16 schema, regions/Auto, global chat, dev-menu allowlist, `migrate-redb-to-pg`. |
| `d2r-engine` | AGPL-3.0-or-later (excl. GPL translator) | `[UPSTREAM]` + `[FORK]` | 29 workspace members + 2 excluded GPL-3.0 translator crates (`d2r-shader-iridia`, `iridia-terrain`). Core CPU (`d2r-assets`, `d2r-animation`, `d2r-motion`, `d2r-particles`, `d2r-shader`, `d2r-map`, `d2r-game`, `d2r-audio`), layered `wgpu` renderer (`d2r-render-core` -> `map` -> `display` -> `actor` -> `scene` -> `skills` -> `d2r-render`), `d2r-legacy`, `d2r-ui`, `d2r-options`, `d2r-bestiary`, `d2r-classes`, `d2r-quality`, `d2r-cinema`, `d2r-modules`, `d2r-ngx-{nr,sr}`, `d2r-xr`, `d2r-xr-rig`, `d2r-shader-client`, `dxbc-shader-translator`. |
| `d2r-client` | AGPL-3.0-or-later (SDK: MIT) | `[UPSTREAM]` + `[FORK]` | Live client (`d2r_client_core` lib + `d2r-client` bin), `d2r-bestiary-view`, `d2r-realm`, `d2r-test-saves`, `d2r-stage-scene`. Excludes standalone `tools/d2r-stage-server` workspace so Cargo feature unification never pulls `d2-gs/server` into the client binary. Embeds standalone MIT workspace `mods/sdk/rust` (`d2r-mod-sdk`). |
| `d2r-mod-launcher` | AGPL-3.0-or-later | `[FORK]` | 5 crates: `launcher-core`, `launcher-cli`, `launcher-gui` (`winit`+`wgpu`+`egui`), `node-supervisor`, `node-host` (standalone community game node GUI + `--headless`). |
| Community Wasm repo (e.g. `d2r-community-mods`) | MIT / custom (gate: AGPL) | `[FORK]` pattern | Standalone workspace of `cdylib` Wasm crates depending only on MIT `d2r-client/mods/sdk/rust` (avoiding AGPL copyleft on plugin code), plus an excluded standalone AGPL `wasm-gate` workspace linking `d2-proto/crates/d2-mod` for offline fuel/trap regression checks. |

### Crate-Level Notable Details

- **`d2-proto` codegen (`xtask`) `[UPSTREAM]`**: `cargo xtask gen|check|guard` generates and validates codecs from `spec/{d2gs,bncs,mcp,save,items}/*.toml`.
- **MPQ reading split `[UPSTREAM]`**: `d2-mpq` in `d2-proto` is pure-Rust and used in `d2-server` tests/tools; live `d2-server-data` `LegacyArchives` uses `stormlib-rs` (`Patch_D2.mpq` -> `d2exp.mpq` -> `d2data.mpq`).
- **`d2-server` feature discrepancy `[UPSTREAM]`**: Comments in `d2-server/Cargo.toml` state `d2-gs` builds `server` direction only, but `[workspace.dependencies]` actually enables `features = ["client", "server", "serde"]`.
- **`d2r-client` `world` feature `[UPSTREAM]` / `[FORK]`**: Gates `d2r-render`, `d2r-map`, `rusty_alloc`, and `gilrs`. On fork branches, omitting `--features world` fails compilation due to pre-existing `serde` gating in `char_bindings.rs`/`mods.rs`; always pass `--features world` (or `--features world,quic`).

## 2. Acyclic Dependency Graph

Dependencies strictly flow downward with zero cycles (`[UPSTREAM]` base; `d2r-mod-launcher` and community Wasm repos `[FORK]`):

```text
casc-reader-rs (MIT)                 d2-proto (AGPL)
       ^                               ^    ^    ^
       |                               |    |    |
       +---------------+---------------+    |    |
       |               |                    |    |
  d2r-engine      d2-server            d2-gateway  d2r-mod-launcher
  (d2-mod ONLY,   (d2-bnet server,     (d2-bnet,   (d2-bnet, d2-mod,
   no wasmi)       d2-gs client+srv)    d2-link,    d2-transport for
       ^                                d2-tickets) node-supervisor)
       |
  d2r-client (d2-bnet/d2-gs client-only in release; server+fixtures dev-only)
       |
       +-- mods/sdk/rust (d2r-mod-sdk, MIT, standalone [workspace], zero deps)
                ^
                |
        community Wasm plugins (cdylib, wasm32-unknown-unknown)
        wasm-gate (separate AGPL [workspace] -> d2-proto/crates/d2-mod)
```

Key dependency isolation rules:
- `d2r-engine` depends ONLY on `d2-mod` from `d2-proto` with `default-features = false` so engine CPU crates never pull in `wasmi`.
- `d2r-client` builds `d2-bnet` and `d2-gs` with `client` features in release builds; `server` and `fixtures` are restricted to `[dev-dependencies]` or opt-in `wire-raw-send`.
- `tools/d2r-stage-server` is excluded from `d2r-client`'s workspace so its `d2-gs/server` dependency cannot unify into the release client.
- `crates/d2r-shader-iridia` and `tools/iridia-terrain` are excluded from `d2r-engine`'s workspace to keep GPL-3.0 code out of `d2r-engine` and `d2r-client` binaries.

## 3. Sibling `.cargo/config.toml` Layout and Standalone Clone Trap

### Committed Sibling Path Overrides `[UPSTREAM]`

Consumer `Cargo.toml` files pin upstream repos by exact git `rev` (`https://github.com/5andr0/{d2-proto,d2r-engine,casc-reader-rs}`) plus `[patch.crates-io]` for forked graphics/allocator crates (`wgpu`, `naga`, `iridia`, `primase-naga`, `rusty_alloc`).

For multi-repo local development, `d2-server`, `d2-gateway`, `d2r-engine`, and `d2r-client` each commit a per-repo `.cargo/config.toml`:
- `[patch."https://github.com/5andr0/<repo>"]` redirects to sibling paths `../d2-proto`, `../d2r-engine`, and `../casc-reader-rs`.
- `[build]` sets `target-dir = "../target/<repo>"` and `target = "host-tuple"` (separating host proc-macro/build-script flags from target flags; binaries land under `../target/<repo>/<triple>/<profile>/`).
- **Never** place `[patch]` in a shared parent directory's `.cargo/config.toml`; Cargo inherits parent configs into every child workspace, breaking standalone workspaces and `xtask` builds.

### Standalone Clone Trap `[UPSTREAM]` + `[FORK]`

Cloning `d2-server`, `d2-gateway`, `d2r-engine`, or `d2r-client` standalone without its sibling checkouts fails Cargo immediately because tracked `.cargo/config.toml` points at missing `../d2-proto`, `../d2r-engine`, or `../casc-reader-rs` paths.
- **Fix for multi-repo dev:** Clone all sibling repos side-by-side under one parent directory.
- **Fix for CI / isolated PR cross-checks:** Pass `--config 'patch."https://github.com/5andr0/d2r-engine".d2r-render.path=...'` on the CLI without modifying tracked `Cargo.toml` or `.cargo/config.toml`.
- **Exception (`d2r-mod-launcher`) `[FORK]`:** `d2r-mod-launcher` is designed to build standalone; its `Cargo.toml` and `Cargo.lock` explicitly pin `<fork-org>/d2-proto` by git commit rev with zero local path patches.

## 4. Multi-Repo Pin Sync (`sync_pins.py`) `[FORK]`

When cutting releases or refreshing standalone locks on fork branches, `sync_pins.py` keeps git `rev` pins synchronized across consumers (`d2-server`, `d2r-engine`, `d2r-client`):

```bash
python3 <mod-tools>/sync_pins.py --check
python3 <mod-tools>/sync_pins.py --apply [--remote forgejo|github]
```

**Mandatory two-pass release workflow:**
1. Commit final changes in `d2-proto`.
2. Run `sync_pins.py --apply` to update `d2-proto` `rev` across `d2-server`, `d2r-engine`, and `d2r-client`.
3. Commit `d2r-engine` (so `d2r-engine` gets a new `HEAD` SHA containing the updated `d2-proto` pin).
4. Re-run `sync_pins.py --apply` to update `d2r-engine`'s new `rev` inside `d2r-client`.
5. Refresh standalone `Cargo.lock` files with sibling `.cargo/config.toml` `[patch]` entries disabled/excluded so Cargo resolves exact remote pins rather than local paths.

## 5. Processes, IPC, and Wire Flow

```text
                        +-------------------------------------+
                        |        d2-gateway (Realm Hub)       |
                        |  BNCS :6112 / MCP :6113 (TCP|QUIC)  |
                        |  Store: redb/PG [UP] | d2link [FK]  |
                        +---------+-----------------+---------+
              BNCS/MCP            |                 | RESP2 :6380 (--store) [UP]
              (0xE4-0xE7 [FK])    |                 | OR d2-node/1 :6114 mTLS
                                  v                 | (d2-link + d2-tickets) [FK]
                                                    v
+----------------------------------------+    +---------------------------------------+
|              d2r-client                |    |               d2-server               |
|  d2r-engine (wgpu/VFS/UI/audio/map)    |    |  serve-control (warm) / serve-tcpip / |
|  d2-mod (Tier 1/2/3 client hooks)      |    |  serve-realm; d2-mod (server hooks)   |
|  casc-reader -> CASC + Mod Overlays    |    |  MPQ (stormlib) / CASC (casc-reader)  |
+----+-------------------------------+---+    +----+------------------------------+---+
     |                               |             |
     | Local SP/LAN only:            +-------------+
     | serve-control Protocol 1      D2GS (TCP or QUIC, default :4000)
     | (JSON-lines stdin/stdout)     [D2RX Profile -> 0xED Proof -> 0xE9-0xEB
     |                                Mod Handshake -> 0xAF -> Huffman + 0xEC]
     v
+----------------------------------------+
|  dxbc-shader-translator (child proc)   |  <-- GPL-3.0 isolated DXBC->WGSL process
|  JSON RPC "pretrans-rpc-v3"            |      (persistent `serve` worker pool [FK])
+----------------------------------------+
```

### Embedded Local Server (`serve-control` Protocol 1) `[UPSTREAM]`

For Single-Player and local TCP/IP hosting, `d2r-client` spawns one warm `d2-server serve-control --data-dir DIR --data d2r|legacy [--d2r [--shared-stash]] [--mods-dir PATH | --no-mods]` child process:
- **Control channel (`PROTOCOL = 1`):** Newline-delimited JSON over `stdin` and a dedicated `stdout` event fd.
  - **Commands (`stdin`):** `host`, `stop-host`, `create-character`, `status`, `shutdown`, plus `debug` (only when `--debug-commands` is enabled).
  - **Events (`stdout`):** `ready`, `prepared`, `listening`, `game`, `player`, `save`, `created`, `host-ended`, `status`, `error`, `bye`.
- **Graceful teardown:** Closing `stdin` or breaking `stdout` cleanly terminates the active game (`0xB0` -> save -> `0x06` -> `host-ended` -> `bye`).
- **Gameplay link:** Client connects to the `listening` TCP port (default `4000`, `d2_gs::open_game::GAME_PORT`) over standard D2GS.
- **Standalone LAN alternative:** `d2-server serve-tcpip -ip ADDR[:PORT]` hosts one game (default 8 seats) without a gateway or control pipe.

### GPL Shader Translator Isolation (`dxbc-shader-translator`) `[UPSTREAM]` + `[FORK]`

- `d2r-shader-client` invokes the separate sibling executable `dxbc-shader-translator` (`D2R_TRANSLATOR` or next to the client binary) over JSON RPC (`SCHEMA = "pretrans-rpc-v3"`). There is no in-process or `vkd3d` fallback.
- `[UPSTREAM]` spawns one process per translation request; `[FORK]` runs persistent `dxbc-shader-translator serve` workers (`D2R_TRANSLATOR_SERVE`, `D2R_TRANSLATOR_WORKERS`, `D2R_TRANSLATOR_IDLE_SECS`).

### D2GS Wire Handshake (`D2RX`, `0xED`, `0xE9`–`0xEC`) `[UPSTREAM]` + `[FORK]`

1. **Classic 1.14d `[UPSTREAM]`:** Raw TCP -> `0xAF` compression greeting -> Huffman-framed S2C (146 opcodes) and raw C2S (102–103 opcodes).
2. **Native D2R `D2RX` Profile (`--d2r`) `[UPSTREAM]` + `[FORK]`:** Before `0xAF`, peers exchange a 24-byte `D2rProfile` (`HELLO` / `SELECT` / `RESULT`, `save_version = 105`, `layout = 2`) negotiating capability bits:
   - `[UPSTREAM]`: `CAP_NATIVE_TABLES` (`1<<0`), `CAP_NATIVE_SAVE` (`1<<1`), `CAP_TERROR_ZONES` (`1<<2`), `CAP_WARLOCK` (`1<<3`), `CAP_MONSTER_STATUS` (`1<<4`), `CAP_SHARED_STASH` (`1<<6`), `CAP_HIRELING_SPEEDS` (`1<<7`), `CAP_DIFFICULTY_SCALING` (`1<<8`), `CAP_MOD_PROTOCOL` (`1<<9`), `CAP_REALM_PROOF` (`1<<10`).
   - `[FORK]`: `CAP_WIDE_STATS` (`1<<11`) enabling 10-bit stat IDs (`0x3FF` terminator, max ID `1022`), 2-byte attribute stat IDs, extended Huffman item codes, and `EXTENDED_VERSION` (`0x5844_0069`) saves.
3. **Realm Proof (`0xED`) `[UPSTREAM]`:** When `CAP_REALM_PROOF` is negotiated, peers establish opt-in TLS 1.3 ALPN `d2-realm-proof/1` with RFC 5705/8446 channel binding (`d2-realm-tls`). On `[FORK]` QUIC realms (`d2-gs/1`), transport identity and `0xE4` Ed25519 join tickets replace TCP realm proof.
4. **Mod Negotiation (`0xE9`–`0xEB`) `[UPSTREAM]`:** Before `0xAF` when `CAP_MOD_PROTOCOL` is active:
   - Server sends `0xE9` (`ModManifest`: `channel_id: u16`, `mod_id`, `min_version`, `required`; max `256` entries, `128` B strings).
   - Client replies `0xEA` (`ModHandshake`).
   - Server responds `0xEB` (`ModReject`: accepted or missing/outdated/invalid/refused list; max `512` B reject message).
5. **Live Mod Messages (`0xEC`) `[UPSTREAM]`:** Post-`0xAF` custom frames carrying up to `MAX_MOD_MESSAGE_PAYLOAD = 16 KiB` routed by session-scoped `u16` channel ID (`1..=65535`).
