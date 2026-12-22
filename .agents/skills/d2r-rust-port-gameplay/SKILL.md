---
name: d2r-rust-port-gameplay
description: Port D2RLoader gameplay rules, DRLG generation, and feature mods with rule-gate audits, C++20 TSV goldens, and parity sweeps. Use for Track B mechanics porting.
---

# Port gameplay mechanics and feature mods

1. **Mechanical rule-gate audit (`[FORK]`):** run the 3-`rg` pass against `rule-gates/INDEX.tsv` ([drlg-goldens-and-rule-gates.md](../../../knowledge/drlg-goldens-and-rule-gates.md)) before editing server formulas so every gate stays accounted for.
2. **Oracle TSV goldens (`[FORK]`):** emit deterministic TSV fixtures from clean-room C++20 `*_logic.h` oracles and verify Rust parity with `python3 tools/run_golden.py`.
3. **138-level DRLG parity:** run `python3 tools/drlg_parity.py` covering seeds `1..64`, vanilla reference seeds `1..8`, and 8-neighbor BFS reachability before trusting level-generation changes.
4. **Live-bridge tests:** pair unit tests with live-bridge integration tests covering `ModWorldBridge` mutations and fail-closed `SessionPolicy` rules.
5. **Feature-mod builtin traps (`[FORK]`):** check [porting-feature-mods-and-community.md](../../../knowledge/porting-feature-mods-and-community.md)—leave `stash-tabs` `enabled = false` when `bankexpansionlayouthd.json` owns stackable grids, and look up plugin channels by `PackageId`.
