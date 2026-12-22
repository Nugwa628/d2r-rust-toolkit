# Third-party code, libraries, and license boundaries

Every license `d2r-rust-toolkit` depends on or interacts with, in one place. The toolkit itself is licensed under the
[MIT License](../LICENSE). It bundles **no** compiled binaries, **no** AI model weights, **no** Blizzard game files,
and **no** AGPL-3.0 code. Add a row whenever third-party material is adapted, invoked, or explicitly excluded.

## MIT heritage and owner-granted scripts

| Source | License | Used for |
|---|---|---|
| [Nugwa628/d2rAI-toolkit](https://github.com/Nugwa628/d2rAI-toolkit) (including merged work from `synpoox/d2rAI-toolkit`) | MIT (`Copyright (c) 2026 Nugwa628 and contributors`) | Architecture and adapted Python/shell tooling: `hooks/stale_branch.sh`, `tools/check_public.py`, `tools/docs_only.py`, `tools/install_hooks.py`, `tools/context_budget.py`, `tools/context_benchmark.py`, `tools/layout_ratchet.py`, `tools/fork_approval.py`, `tools/check_deviations.py`, `tools/toolkit_path.py`, `release/changelog.py`, and `rustkit/{knowledge,lane,tsv,validate}.py`. |
| Owner-authored Median XL 2012 Rust port scripts (explicitly granted under MIT by the author and genericized for public release) | MIT | Genericized standalone helpers: `tools/drlg_parity.py`, `tools/run_golden.py`, `tools/spa1.py`, `tools/sync_pins.py`, `tools/run_xvfb_client.py`, `rustkit/export.py`, and `release/verify_release_binaries.py`. |

## Python runtime dependencies (never bundled)

- **Python standard library (Python 3.9+, CI tested on 3.12):** covers `rustkit/`, `tools/`, `release/`, and `tests/`.
- **`tiktoken==0.12.0` (MIT, optional / CI-only):** used by `tools/context_budget.py` and `tools/context_benchmark.py`
  for exact `o200k_base` token accounting; falls back deterministically when absent locally.

## External tools invoked as separate processes (never bundled or copied)

| Project | License | Role in workflows | Boundary |
|---|---|---|---|
| `5andr0` D2R Rust stack (`d2r-engine`, `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`, `d2r-mod-launcher`) | AGPL-3.0-or-later | Target runtime, server, gateway, launcher, and Cargo workspaces documented and invoked via CLI/Cargo | Zero source code copied into this repo; invoked only as external checkouts/binaries. |
| `casc-reader-rs` | MIT / Apache-2.0 | Reading local D2R CASC archives | External Rust crate; not vendored here. |
| `d2r-mod-sdk` (within `d2r-client/mods/sdk/rust`) | MIT | Guest Wasm SDK for Tier 2 plugins (`wasm32-unknown-unknown`) | Referenced by templates and docs; installed from the stack checkout. |
| `d2rAI-toolkit` (`assetkit/` offline HD asset pipeline) | MIT + BSD-3-Clause (AI-Derived Works Notice on hair/dressing modules) | Optional external reference for offline `.sprite`/`.particles`/`.model`/3D monster pipelines | Referenced by link only; zero files copied here. |
| `rustup`, `cargo`, `cargo-zigbuild`, `xwin`, `LLVM`, `osslsigncode`, `Xvfb`, `gh`, PostgreSQL 16 | Various open-source licenses | Local developer/CI/release/ops tools invoked via subprocess | User-installed; never bundled. |

## Left out on purpose

- **`5andr0` AGPL-3.0 crates and helper scripts** (`d2r-engine`, `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`,
  `d2r-mod-launcher`, including `gen_mod_sdk.py` and build/deploy scripts): AGPL-3.0-or-later. Never copied into this
  MIT repository; only documented, invoked, or paired with clean-room MIT wrappers.
- **`wasm-gate`** (`d2r-community-mods/wasm-gate`): AGPL-3.0-or-later (depends on `d2-mod`). Invoked externally for
  Wasm fuel/trap regression checks; zero code copied.
- **`d2rAI-toolkit/assetkit/`**: carries `LICENSE.whiteoutflakes` (BSD-3-Clause with an AI-Derived Works Notice) and
  heavy scientific Python dependencies (`numpy`, `scipy`, `wgpu-py`, `numba`). Referenced externally instead of copied.
- **All-Rights-Reserved community plugins** (for example `controller-qol` and other proprietary or source-available
  community plugins): never copied or ported without explicit creator license grant.
- **Blizzard game files, extracted tables/assets, saves, dumps, screenshots, and AI model weights**: never committed
  to git and never redistributed.
