# Lane: #<issue> <short title>

Read AGENTS.md and resolve D2R_RUST_TOOLKIT. Lane: <name>; base: <branch@SHA>; worktree: <path>.

## Goal & Read
<Outcome and why; cite #issue, exact files, needed d2r-rust-* skills, and rustkit knowledge headings.>

## Scope
<Exact owned files or trailing-/ dirs (no wildcards). All other paths read-only.>

## Build & live checks
- Share CARGO_TARGET_DIR=<path> (never per-worktree targets).
- Cross-repo builds: use Cargo --config patch overrides instead of editing Cargo.toml.
- Live check needed: <no|yes>. If yes, run tools/run_xvfb_client.py (D2R_AUDIO=0, D2R_AUDIO_OFFLINE=44100, pactl 0-stream proof, teardown d2r-client -> d2-server -> Xvfb).

## Acceptance
- <Exact commands: cargo test, unittest, rustkit check-manifest, check_public.py --no-history.>
- Perf/visual: honest before/after tables (1-wide Xvfb, incl. flat/regressed scenes).
- Bounds: never merge, push to default/upstream branches, or deploy. Run rustkit preflight/verify-lane when a manifest is set.
