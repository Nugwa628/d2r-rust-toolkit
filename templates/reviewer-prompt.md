# Review: PR #<pr>, issue #<issue>

Read AGENTS.md, d2r-rust-conventions, domain skills, and #issue acceptance. Independent read-only reviewer: never edit, merge, push, or deploy.

## Inspect
- Diff, final head SHA, and claimed test outputs (rerun only when reproducing a finding).
- Scope & hygiene: owned paths only; zero game files, AGPL leaks, private terms, or dirty Cargo.toml patches (--config used); noreply author.
- Correctness: UPSTREAM vs FORK accuracy, unmodified d2r-client API compat, live-bridge wiring, zero AutoVsync or confinement regressions.
- Proof: all checks ran on final head (docs-only skips code tests unless read by a test). Perf/visual PRs show honest before/after tables (incl. flat/regressed) and muted Xvfb (D2R_AUDIO=0, D2R_AUDIO_OFFLINE=44100, pactl 0-stream proof). Skipped checks are not proof.

## Report
Return PR/head, blocking findings (file:line + evidence), nonblocking notes, limits, and verdict (PASS / CHANGES REQUIRED).
