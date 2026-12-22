---
name: d2r-rust-mod-sdk
description: Build Tier 2 Wasm plugins with d2r-mod-sdk and Tier 3 Rust builtins with ModPlugin and SessionPolicy. Use when Tier 1 tables cannot express a feature.
---

# Build Tier 2 Wasm and Tier 3 builtins

1. **Pick the smallest tier:** stay in Tier 1 data/overlays unless runtime hooks are required; prefer Tier 2 sandboxed Wasm (`d2r-mod-sdk`, MIT) over Tier 3 Rust `ModPlugin` builtins whenever hostcalls suffice ([tier3-builtins-and-policy.md](../../../knowledge/tier3-builtins-and-policy.md)).
2. **Fuel and memory budgets:** target `wasm32-unknown-unknown` and use SWAR `tsv`/`jsonscan` helpers to fit within `100M` fuel / `64 MiB` `[FORK]` (`10M`/`5M` fuel / `16 MiB` `[UPSTREAM]`); inspect all 15 hostcalls and 8 exports in [wasm-sdk-and-fuel.md](../../../knowledge/wasm-sdk-and-fuel.md).
3. **Permanent trap retirement:** any guest panic or fuel exhaustion triggers `stop_after_trap`, disabling the plugin for the rest of the session; gate every Wasm build offline with `wasm-gate` against real mod tables.
4. **SDK codegen drift:** `gen_mod_sdk.py` can lag behind host ABI edits—cross-check hostcall imports in the engine crate before shipping new Rust or TypeScript/AssemblyScript bindings.
5. **Tier 3 double opt-in and policy (`[FORK]`):** server builtins require both `builtin_plugin` in `mod.toml` ([mod-toml-reference.md](../../../knowledge/mod-toml-reference.md)) and `[config.<name>] enabled = true`; enforce fail-closed `SessionPolicy` for online realms.
