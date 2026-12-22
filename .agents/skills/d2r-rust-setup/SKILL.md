---
name: d2r-rust-setup
description: Configure 5andr0 D2R Rust workspaces, Cargo toolchains, build profiles, sccache, and Windows MSVC cross-builds. Use when bootstrapping a checkout or fixing build environment errors.
---

# Set up Rust stack builds

1. **Preflight environment:** run `python3 tools/doctor.py` ([doctor.md](../../../docs/doctor.md)) to verify Python, Rustup, Cargo, Vulkan/Xvfb, and optional cross-compile tooling before debugging compile errors.
2. **Sibling workspace wiring:** place `d2r-engine`, `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`, `d2r-mod-launcher`, and `casc-reader-rs` side-by-side and inspect `.cargo/config.toml` `[patch]` entries ([architecture-and-repo-graph.md](../../../knowledge/architecture-and-repo-graph.md)) to avoid standalone-clone path traps.
3. **Toolchains and profiles:** honor each repo's `rust-toolchain.toml` (`1.99.1` vs `stable`); use `iter` or `fast` for local edit loops, and `fastrelease` or `release` for benchmarks and distributables.
4. **`sccache` trap:** Cargo cannot combine `sccache` with incremental compilation—set `CARGO_INCREMENTAL=0` when `RUSTC_WRAPPER=sccache` is active, or unset `RUSTC_WRAPPER` for local incremental debug builds.
5. **Linux native and Windows cross-builds:** iterate natively on Linux first; for Linux->Windows MSVC artifacts use a lowercase `xwin` sysroot, LLVM-19 (`clang-cl`/`lld-link`), and the `lib.exe` shim documented in [launcher-build-release.md](../../../knowledge/launcher-build-release.md).
