---
name: d2r-rust-port-triage
description: Triage an existing D2RLoader mod before porting to the Rust stack: license audit, table ceilings, hook mapping, and fork blockers. Use at Track B start.
---

# Triage a D2RLoader mod for porting

1. **Permission and license audit:** confirm creator authorization, inspect DLL PE `RCDATA 1001` embeds, and classify every plugin under MIT, AGPL-3.0, clean-room, or All-Rights-Reserved exclusion ([licensing-and-clean-room.md](../../../knowledge/licensing-and-clean-room.md)).
2. **Read-only scan:** run `python3 -m rustkit triage <source-mod>` first to inventory tables, strings, assets, and plugin hooks without modifying files.
3. **Table-ceiling gates:** check hard blockers up front ([porting-d2rloader-mods.md](../../../knowledge/porting-d2rloader-mods.md))—stat IDs `<= 1022` (10-bit hard ceiling), states `> 255` (up to 512 `[FORK]`), and `MaxLvl > 99` (up to 127 `[FORK]`).
4. **Map mechanisms and drop hacks:** map hooks, `slot_contract` `172..190`, calc codes, and cube ops to Tier 1/2/3 or engine edits via [d2rloader-to-rust-mapping.md](../../../knowledge/d2rloader-to-rust-mapping.md); discard obsolete D2RLoader workarounds (`.bin` caches, loader shims, memory patches).
5. **Track blockers:** check required capabilities against [upstream-vs-fork.json](../../../status/upstream-vs-fork.json) (`[UPSTREAM]` vs `[FORK]`) and initialize `PORT_INVENTORY.md` and `DEVIATIONS.md`.
