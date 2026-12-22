# Testing Workflow Manual

Practical runbook for testing changes on the 5andr0 D2R Rust stack and `d2r-rust-toolkit`. For the full 10-tier test pyramid, driving surfaces (`D2R_HAND`, `serve-control`, `dev-menu`, slash commands), and the 2026-12-22 pre-existing failure baseline, see [`knowledge/test-pyramid-and-linux-xvfb.md`](../knowledge/test-pyramid-and-linux-xvfb.md).

## 1. Offline Tests First

Always start with the fastest offline test that exercises your change. Never launch a live GPU client when `unittest`, `cargo test`, asset censuses, `wasm-gate`, `drlg_parity.py`, or `run_golden.py` can answer the question.

### Toolkit Python Tests

```bash
# Targeted test module (PR gate)
python3 -m unittest discover tests -p "test_<area>*.py"

# Full toolkit suite (milestones / pre-release)
python3 -m unittest discover tests

# Context and status gates (when skills, templates, docs, or status/ change)
python3 -m tools.context_budget --allow-approx
python3 -m tools.context_benchmark --allow-approx
python3 tools/check_upstream_status.py
```

### Rust Stack Targeted `cargo test` Commands and Mandatory Flags

Omit none of the required feature flags or threading flags below — missing them causes known compile or flakiness failures that are **not** regressions:

```bash
# d2-proto (codecs, d2-tables, d2-save, d2-mod, QUIC crates)
cargo +1.99.1 test --workspace --features quic

# d2-gateway
cargo +1.99.1 test --locked --features quic

# d2-server (MUST use --test-threads=1 for mod_system and timing-sensitive E2E)
cargo +1.99.1 test --locked --features quic --lib --bins -- --test-threads=1

# d2r-engine (d2r-render-skills MUST pass --features map-viewer; d2r-ui needs D2R_GAME + writable D2R_GAME_FILES)
D2R_GAME=/path/to/d2r-ro D2R_GAME_FILES=/path/to/rw-cache \
  cargo +1.99.1 test -p d2r-ui -p d2r-map --lib
cargo +1.99.1 test -p d2r-render-skills --features map-viewer

# d2r-client (MUST pass --features world; omitting it fails pre-existing serde gating)
D2R_GAME=/path/to/d2r-ro D2R_GAME_FILES=/path/to/rw-cache \
  cargo +1.99.1 test --features world,quic --lib

# d2r-mod-launcher (manifest-parity tests need NODE_SUPERVISOR_MODS_FIXTURE_DIR)
NODE_SUPERVISOR_MODS_FIXTURE_DIR=/path/to/mods cargo +1.99.1 test --workspace
```

**Windows cross-compile sanity check (for upstream PRs and release lanes):**
```bash
RUSTUP_TOOLCHAIN=stable cargo-zigbuild check --offline --target x86_64-pc-windows-gnu
# or MSVC target via cargo-xwin / pinned +1.99.1:
cargo +1.99.1 check --target x86_64-pc-windows-msvc
```

**Shared `CARGO_TARGET_DIR` rule:** Point builds at a small fixed set of persistent target directories (`CARGO_TARGET_DIR=/path/to/target/server`, `target/engine`, `target/client-linux`, `target/client-win`) rather than per-worktree target folders.

## 2. Offline Wasm Fuel Gate (`wasm-gate`)

Run `wasm-gate` (external AGPL-3.0 repo; invoke in place, never copy into an MIT repo) against **real full-size mod tables** before any live client test of a Tier 2 Wasm plugin:

```bash
D2R_COMMUNITY_WASM_DIR=/path/to/built-wasm \
D2R_GATE_EXCEL_DIR=/path/to/mod/data/global/excel \
D2R_GATE_STRINGS_JSON=/path/to/mod/data/local/lng/strings/skills.json \
D2R_GATE_EXTRA_MODS=/path/to/extra-mods \
  cargo test --manifest-path /path/to/wasm-gate/Cargo.toml -- --nocapture
```

Verifies every compiled `.wasm` completes `lifecycle.world_enter` plus 60 `hud.tick` calls under real `WasmLimits::default()` (`100M` fuel, `64 MiB` RAM `[FORK]`) with zero `OutOfFuel`, OOB, `unreachable`, or retired hooks.

## 3. C++ Oracle Goldens (`tools/run_golden.py`)

For Track B ports translating legacy C++ `*_logic.h` formulas into Rust rulesets, compile and compare deterministic TSV goldens without mutating the source C++ repo:

```bash
# Re-emit TSV vectors from read-only C++ oracle headers
python3 -I tools/run_golden.py \
  --oracle-root /path/to/source-cpp-mod \
  --scratch-dir /tmp/golden-build \
  --out-dir /path/to/rust-goldens \
  --all

# Verify committed TSVs have zero drift (exit 0 ok, 1 drift, 2 error)
python3 -I tools/run_golden.py \
  --oracle-root /path/to/source-cpp-mod \
  --scratch-dir /tmp/golden-build \
  --out-dir /path/to/rust-goldens \
  --all --check
```

## 4. DRLG Parity Sweeps (`tools/drlg_parity.py`)

Because `d2-server` sends only seed (`0x03`) and room metadata (`0x07`/`0x08`), `d2r-client` runs `d2r-map` locally; any divergence produces live invisible walls or desync.

1. Build both snapshot examples in release mode:
   ```bash
   cargo build --release --manifest-path /path/to/d2-server/Cargo.toml -p d2-server-drlg --example drlg_snapshot
   cargo build --release --manifest-path /path/to/d2r-engine/Cargo.toml -p d2r-map --example drlg_snapshot
   ```
2. Run the mod sweep (**always start seeds at `1`, never `0`**, because `d2r-map` rejects `ZeroSeed`) paired with a small vanilla reference sweep (`1..8`) to separate upstream baseline diffs from mod regressions:
   ```bash
   python3 tools/drlg_parity.py \
     --server-bin /path/to/target/server/release/examples/drlg_snapshot \
     --engine-bin /path/to/target/engine/release/examples/drlg_snapshot \
     --game-dir "$D2R_GAME" \
     --mods-dir /path/to/mod-pkg \
     --levels all --seeds 1..64 --diffs 0..2 \
     --out-tsv /tmp/mod-drlg.tsv

   python3 tools/drlg_parity.py \
     --server-bin /path/to/target/server/release/examples/drlg_snapshot \
     --engine-bin /path/to/target/engine/release/examples/drlg_snapshot \
     --game-dir "$D2R_GAME" \
     --levels all --seeds 1..8 --diffs 0..2 \
     --out-tsv /tmp/vanilla-drlg.tsv
   ```
3. Non-collision diffs (`status`, `rect`, `drlg_type`, `room_geom`, `preset_ds1`, `warp`) and errors must be **0**. For residual `collision_fnv1a64`-only diffs on remade levels, confirm `0` severed warps/doorways via 8-neighbor BFS reachability.

## 5. Muted Linux Vulkan Xvfb Runs (`tools/run_xvfb_client.py`)

When offline checks cannot verify rendering, input, UI layout, or frame pacing, launch native Linux Vulkan `d2r-client` via `tools/run_xvfb_client.py` (which enforces the mandatory 3-layer mute, private `Xvfb` `1600x900x24`, `MESA_VK_WSI_DEBUG=sw`, `RUST_MIN_STACK=33554432`, isolated `D2R_SETTINGS_DIR`/`HOME`/saves, `xdotool windowfocus --sync`, and ordered teardown):

```bash
python3 tools/run_xvfb_client.py \
  --client-bin /path/to/d2r-client \
  --server-bin /path/to/d2-server \
  --game-dir "$D2R_GAME" \
  --cache-dir "$D2R_GAME_FILES" \
  --mods-dir /path/to/mods \
  --run-dir /tmp/xvfb-smoke \
  --display :96 \
  -- --d2r --shared-stash realm --test-drivers
```

Operational rules for every live Xvfb run:
- **Zero audio leak:** Confirm `pactl list short sink-inputs | grep -iE 'd2r|wine|diablo'` returns `0` matches before, during, and after the run. Never mute the host default sink or unrelated user apps.
- **Ordered teardown:** Stop `d2r-client` (`D2R_STOP_FILE` or `SIGTERM`) **before** killing `Xvfb`; reap only PIDs you spawned.
- **Concurrency limits:** Max 4–5 concurrent low-res (`800x450`), max 2 concurrent high-res (`1600x900`) on distinct displays (`:96`, `:97`), and strictly **1 uncontended instance** for `D2R_FRAME_TRACE` or FPS benchmarking (report honest HD before/after CPU ms and FPS, including flat or regressed scenes).
- **Visual inspection:** Open and visually inspect captured PNGs/contact sheets before reporting PASS.

## 6. Multi-Node PG16 + QUIC Realm E2E

Before shipping any realm, gateway, save-codec, or online-create change:
1. Verify prerequisites with `python3 tools/doctor.py --capability realm`.
2. Spin up an ephemeral rootless PostgreSQL 16 instance (`initdb` + `pg_ctl` on a scratch directory) and run compiled `--release --features quic` binaries for `d2-gateway` and two `d2-server` nodes with identical `--mods-dir` and `--shared-stash` flags.
3. Prove the full end-to-end matrix: zero exposed TCP listeners, `d2-node/1` mTLS enrollment, `0xE6` identity binding, `0xE4` Ed25519 `QuicJoinTarget`, RotW + Expansion extended (`0x5844_0069`) character creation, **Game #1 empty expiry -> same server PID stays alive -> Game #2 join**, `D2SG` save persistence across cross-node hops and hub restart, `0xE5` regions, Global Chat, duplicate-node supersession (exit `75`), `--restore-recovery`, and `SIGTERM` clean drain (exit `0`).

## 7. Verifying Pre-Existing Failures vs. Regressions

If a test fails inside an existing Rust crate, **never assume it is pre-existing** without running the exact same failing command against the unmodified base commit in a clean worktree. Cross-check known baseline counts (46 pre-existing engine/client failures, 2 `d2-server-game` + 1 `d2-server-data` failures) in [`knowledge/test-pyramid-and-linux-xvfb.md`](../knowledge/test-pyramid-and-linux-xvfb.md#4-known-pre-existing-failures--invocation-baseline).
