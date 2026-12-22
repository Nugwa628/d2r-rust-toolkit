---
name: d2r-rust-testing
description: Run offline Rust tests, headless server checks, muted Linux Vulkan Xvfb client smoke tests, and 1-wide perf benchmarks. Use whenever verifying stack or mod changes.
---

# Test and benchmark on the Rust stack

1. **Offline-first pyramid:** climb the 10-tier pyramid in [test-pyramid-and-linux-xvfb.md](../../../knowledge/test-pyramid-and-linux-xvfb.md) and [testing.md](../../../docs/testing.md)—run Python `unittest`, `rustkit validate`, targeted `cargo test`, and headless `d2-server` before booting any client.
2. **Mandatory Cargo flags:** pass `--features world` or `--features map-viewer` when testing gated crates, and add `--test-threads=1` for tests sharing global state or temp paths.
3. **Muted Linux Vulkan Xvfb:** launch client smoke runs only via `python3 tools/run_xvfb_client.py` with `D2R_AUDIO=0` / `D2R_AUDIO_OFFLINE=44100`, `MESA_VK_WSI_DEBUG=sw` when software WSI is required, game-stream-only `pactl` verification, VRAM caps, and clean teardown (stop client before `Xvfb`).
4. **Driving surfaces and auth:** use the right test surface—`0xEC` `dev-menu` requires allowlist or offline mode, whereas debug slash commands obey the `SessionPolicy` authorization split.
5. **1-wide perf benchmarks:** measure frame times exclusively 1-wide on uncontended muted Xvfb and verify all 6 non-regression rules in [display-input-and-perf.md](../../../knowledge/display-input-and-perf.md).
