# Hosted-tier example mod

A minimal stand-in for a downstream Track A/B Rust-stack mod repository, smoke-tested by
`.github/workflows/hosted-example.yml` through the reusable `.github/workflows/hosted-mod.yml` workflow.

- Contains a valid Tier 1 `[UPSTREAM]` `mod.toml` checked with `python3 -m rustkit check-manifest`.
- Runs synthetic `unittest` checks with zero Blizzard game files or secrets.
- Demonstrates `toolkit.version` pinning and `D2R_RUST_TOOLKIT` discovery.
