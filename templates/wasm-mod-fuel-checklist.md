# Tier 2 Wasm Mod Fuel & Safety Checklist

Use this checklist before shipping or live-testing any Tier 2 WebAssembly plugin (`wasm32-unknown-unknown`) on the
`5andr0` Rust stack.

## 1. Know Your Target Host Limits (`WasmLimits::default()`)

| Limit | `[UPSTREAM]` (`5andr0` `upstream/main`) | `[FORK]` (extended fork) |
|---|---|---|
| `init_fuel` | `10,000,000` | `100,000,000` |
| `fuel_per_call` | `5,000,000` | `100,000,000` |
| `cleanup_fuel` | `250,000` | `250,000` |
| `max_memory_bytes` | `16 MiB` | `64 MiB` |
| `max_table_elements` | `10,000` | `10,000` |
| `MAX_CUSTOM_DISPATCH_DEPTH` | `8` | `8` |

> **Critical `[FORK]` trap:** Any guest trap (`OutOfFuel`, OOB memory access, `unreachable`, panic) calls
> `stop_after_trap()`, permanently stopping the Wasm instance and deregistering all its hooks until restart.

## 2. Pre-Flight Code Checklist

- [ ] **Zero-copy / SWAR parsing for large game files:** Never parse full `skills.txt` (~700 KB+), `monstats.txt`
  (~1.2 MB), or `skills.json` (~1.3 MB) into per-cell `String`s (`String::from_utf8_lossy` burns ~190 fuel/byte in
  `wasmi`; plain loops burn ~17 fuel/byte -> 320M–550M fuel!). Use `d2r_mod_sdk::tsv` (`Table` + `Picker`) and
  `d2r_mod_sdk::jsonscan` to scan only the columns/keys you need.
- [ ] **Stagger heavy loads across callbacks:** Do not parse multiple multi-megabyte tables inside a single
  `d2r_mod_init` or `lifecycle.world_enter` call; defer or spread non-urgent loads across subsequent `hud.tick` calls.
- [ ] **Release Wasm build profile:** Build with `opt-level = "s"`, `lto = true`, `codegen-units = 1`,
  `panic = "abort"`, `strip = true` (`cargo build --release --target wasm32-unknown-unknown`).
- [ ] **Check every negative hostcall return:** Never cast a negative `i32`/`i64` error code from `read_asset`,
  `read_mod_file`, or `dispatch_hook` to `usize` (causes immediate OOB trap).
- [ ] **Strict `read_mod_file` confinement (`[FORK]`):** Pass only relative `/`-separated paths to regular files
  under your mod directory (no leading `/`, `..`, `\`, `:`, symlinks, or files `> 16 MiB`).
- [ ] **No same-thread hook re-entry:** Never `dispatch_hook` into a hook that re-invokes your own plugin on the
  same thread (`re-entrant wasm callback invocation rejected`), and handle contended cross-plugin errors cleanly.
- [ ] **Clean teardown & monotonic clock:** Clear HUD layers/panels in `teardown` / `lifecycle.world_leave`. Use
  frame `dt_seconds` (clamped) rather than assuming a wall clock exists in Wasm.
- [ ] **Manifest & capabilities:** Validate `mod.toml` with `python3 -m rustkit check-manifest` (`capabilities` subset
  of `hud`, `panel`, `world_read`, `input`, `debug`, `telemetry`; `side = "client"` + `client_only = true` for
  client-only HUD plugins).

## 3. Offline Real-Table `wasm-gate` Verification (`[FORK]`)

Run your compiled `.wasm` against **real full-size mod tables** (not tiny 3-row mocks) inside the external AGPL
`wasm-gate` harness before launching `d2r-client`:

```bash
# 1. Build the Wasm plugin
cargo build --release --target wasm32-unknown-unknown

# 2. Run pure-Rust host unit tests
cargo test

# 3. Run offline fuel & trap gate against real mod Excel/string files
D2R_GATE_EXTRA_MODS=/path/to/your-staged-mods \
D2R_GATE_EXCEL_DIR=/path/to/mod/data/global/excel \
D2R_GATE_STRINGS_JSON=/path/to/mod/data/local/lng/strings/skills.json \
cargo test --release --manifest-path /path/to/d2r-community-mods/wasm-gate/Cargo.toml -- --nocapture
```

Acceptance:
- [ ] `lifecycle.world_enter` + 60 `hud.tick` frames complete with **0** traps.
- [ ] **0** log lines matching `Wasm fuel exhausted`, `trapped:`, `out of bounds`, `unreachable`, or lost hooks.
- [ ] If targeting `[UPSTREAM]` (`5andr0` `upstream/main`), also confirm behavior under `5M` `fuel_per_call` / `16 MiB`
  RAM and check `host_info()` availability before calling fork-only HUD/panel services.
