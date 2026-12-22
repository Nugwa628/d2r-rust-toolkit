---
name: d2r-rust-debug
description: Diagnose D2R Rust crashes, protocol desyncs, render stalls, data/save errors, and Windows hangs using env flags and offline checkers. Use when debugging runtime failures.
---

# Debug Rust stack failures

1. **Baseline first:** reproduce the failure on the base branch and compare against the known failing-test baseline in [test-pyramid-and-linux-xvfb.md](../../../knowledge/test-pyramid-and-linux-xvfb.md) before attributing it to your patch.
2. **Read stack logs directly:** grep stderr for `906` prefixes and Mods `PatchLog` lines; this stack uses explicit env diagnostics rather than `tracing` or `RUST_LOG`.
3. **Offline data and save checks:** isolate corrupt tables or saves first with `d2-server check-data` and `d2-server check-save` before starting a client or realm.
4. **Targeted runtime traces:** enable `D2R_FRAME_TRACE` or `D2R_CLIENT_PRESENT_TRACE` for render/present stalls, `D2R_D2GS_CAPTURE_S2C` + `d2gs_capture_report` for S2C protocol desyncs, and `D2R_HANG_STACKS` on Windows for freezes ([debugging-and-diagnostics.md](../../../knowledge/debugging-and-diagnostics.md)).
5. **Bisect and lock in proof:** toggle one mod, overlay, or builtin per trial, distinguish confirmed causes from hypotheses, and add a minimal offline regression test for the root cause.
