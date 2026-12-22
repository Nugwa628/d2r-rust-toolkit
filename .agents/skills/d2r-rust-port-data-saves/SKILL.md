---
name: d2r-rust-port-data-saves
description: Export D2RLoader data trees, select DataProfile/GameRules, resolve string namespace traps, and migrate extended saves onto the Rust stack. Use for Track B data and save work.
---

# Port mod data and saves

1. **Guarded data export:** run `python3 -m rustkit export` with symlink, ownership, and case-collision guards enabled; keep extracted vanilla files out of Git.
2. **Profile vs rules split (`[FORK]`):** pick the table profile (such as `DataProfile::D2r34Extended`) separately from `GameRules`, then run `python3 -m rustkit validate --profile <profile>` and `check-manifest` ([data-profiles-vfs-and-limits.md](../../../knowledge/data-profiles-vfs-and-limits.md)).
3. **Strings and table traps:** separate vanilla `d2r:` string keys from `<ns>:` mod keys, guard against the rune-letter `No`/`On` collision trap, and watch blank `*ID` and duplicate waypoint rows.
4. **Extended save migration (`[FORK]`):** convert legacy `05 'RD'` + `.d2rl` saves to `0x5844_0069` offline via `d2r_extended_save_import` and verify every hard refusal rule in [saves-migration-and-refusals.md](../../../knowledge/saves-migration-and-refusals.md).
5. **Verify before boot:** back up source saves before running migrations and validate every output file offline with `d2-server check-save`.
