---
name: d2r-rust-toolkit
description: Route 5andr0 D2R Rust stack work to toolkit skills, knowledge lookups, and rules. Use before Track A mod development or Track B D2RLoader porting.
---

# Using the D2R Rust toolkit

1. Locate the toolkit via [toolkit-finder.md](../../../docs/toolkit-finder.md) (`D2R_RUST_TOOLKIT` or sibling checkout). Gates honor `toolkit.version`; bump pins only with owner approval in a pin-only commit.
2. Load the matching skill under `.agents/skills/`:
   - Shared: `d2r-rust-orchestrator`, `d2r-rust-conventions`, `d2r-rust-data`
   - Track A: `d2r-rust-setup`, `d2r-rust-mod-sdk`, `d2r-rust-testing`, `d2r-rust-debug`, `d2r-rust-realm-release`
   - Track B: `d2r-rust-port-triage`, `d2r-rust-port-data-saves`, `d2r-rust-port-gameplay`, `d2r-rust-port-assets-ui`, `d2r-rust-upstream-pr`
3. Retrieve docs on demand: `python3 -m rustkit knowledge search|get --format text`.
4. Prefer data before code (Tier 1 -> Wasm -> Rust builtins). Check `[UPSTREAM]` vs `[FORK]` in [upstream-vs-fork.json](../../../status/upstream-vs-fork.json).
5. Enforce MIT/AGPL clean-room boundaries: never copy `5andr0` AGPL-3.0 code, `wasm-gate`, `assetkit`, or ARR plugins; keep game files, saves, dumps, and `target/` out of Git.
6. Run `tools/check_public.py --no-history` before commits with a noreply email. Never run unmuted live clients (`d2r-rust-testing` muted Xvfb only when offline tests cannot answer), and ask the human before public, paid, or destructive actions.
