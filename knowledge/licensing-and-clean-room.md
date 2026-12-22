> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified license, NOTICE, `package_licences.py`, and release-offer audits

# Licensing Boundaries, Clean-Room Rules & AGPL-3.0 §13

Porting a D2RLoader mod onto the **5andr0 D2R Rust stack** crosses four distinct license boundaries: **AGPL-3.0-or-later** (engine/server/client/gateway/launcher), **GPL-3.0** (process-isolated shader translator), **MIT** (CASC reader, Wasm SDK, toolkits, clean-room community plugins), and **proprietary / content / All-Rights-Reserved** (mod game assets and selected third-party plugins). Violating any boundary blocks public release or creates legal liability.

---

## 1. Stack-Wide License Boundary Map

| Component / Repo | License | Isolation & Boundary Rule | Scope |
|---|---|---|---|
| **`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `d2-gateway`** | **AGPL-3.0-or-later** | Core 5andr0 stack. All fork modifications MUST remain AGPL-3.0-or-later; network operation triggers AGPL-3.0 §13 public source offer. | `[UPSTREAM]` + `[FORK]` |
| **`d2r-mod-launcher`** (and folded `launcher/` subtree) | **AGPL-3.0-or-later** | Depends on `d2-proto` (`d2-save`/manifest types); preserve `LICENSE`, `NOTICE.md`, and git history when folding into mod release repo. | `[FORK]` |
| **`d2r-community-mods/wasm-gate`** | **AGPL-3.0-or-later** | Own `[workspace]` because it links `d2-proto/crates/d2-mod` (`wasmi` host). Isolated from MIT Wasm crates in the same repo. | `[FORK]` |
| **`dxbc-shader-translator`** (`crates/d2r-shader-iridia`, `tools/iridia-terrain`) | **GPL-3.0** | Excluded from `d2r-engine`'s main binary and invoked **strictly as a separate child process** via `d2r-shader-client` RPC (`D2R_TRANSLATOR`). Fail-closed check in `scripts/package_licences.py` enforces GPL crates appear **ONLY** in `dxbc-shader-translator`, NEVER in `d2r-client` or `d2r-realm`. Synced with `5andr0/dxbc-shader-translator` via `tools/translator_source.py`. | `[UPSTREAM]` |
| **`casc-reader-rs`** | **MIT** | Standalone pure-Rust CASC reader crate. | `[UPSTREAM]` |
| **`d2r-mod-sdk`** (`d2r-client/mods/sdk/rust`) | **MIT** | Standalone `[workspace]` so Tier 2 Wasm plugin authors can publish MIT or custom-licensed `.wasm` crates without inheriting AGPL-3.0 from `d2r-client`. | `[FORK]` |
| **`d2r-rust-toolkit`** | **MIT** | Never copy code from AGPL-3.0 repos (`5andr0/*`, `wasm-gate`), ARR plugins (`controller-qol`), or incompatible third-party notices. Document/invoke them or write clean-room MIT wrappers only. | Toolkit |
| **`D2Gamma` port** (realm transport components) | **MIT** | Maintain explicit `PROVENANCE.md` attribution and release-notes credit. | `[FORK]` |
| **Server Builtins** (`d2-server-data/src/builtins/*.rs`) | **AGPL-3.0-or-later** (clean-room) | Clean-room Rust implementations sharing **zero code** with any D2RLoader C++ plugin (`belt_refill.rs`, `vendor_refresh.rs`, `combat_telemetry.rs`, `player_pages.rs`, etc.). | `[FORK]` |
| **`d2r-community-mods` (6 Wasm plugins)** | **MIT** (5 crates) / **ARR-with-permission** (1 crate) | Dedicated separate repository specifically isolating MIT and All-Rights-Reserved-With-Permission works from AGPL-3.0 `d2r-client`. Per-crate `LICENSE` + `NOTICE`. | `[FORK]` |
| **Median XL 2012 game content** (tables, strings, maps, art, `catalog.tsv` names) | **`LicenseRef-Median-XL-2012-Content`** (Brother Laz) | Excluded from MIT. Packages bundling both MIT scaffolding and mod content names (such as `median-xl-2012-dev-menu`) MUST declare dual SPDX **`MIT AND LicenseRef-Median-XL-2012-Content`**. | Mod content |

---

## 2. Clean-Room Reimplementation & Attribution Rules

Apply these three rules before porting any D2RLoader third-party plugin:

1. **Incompatible licenses (`GPL-3.0-only`) or closed-source plugins — Strict Clean-Room:**
   - **NEVER read, reference, or copy upstream source code.**
   - Reimplement purely from observed in-game behavior and public UI/UX specifications.
   - *Worked example:* `d2r-community-mods/enemy-health-bars` replaced Graxy_TV's `GPL-3.0-only` `d2rl-enemy-health-bars` with a clean-room **MIT** Wasm crate using `UnitBarRule` — eliminating GPL source-zip shipping obligations while fixing the Win32 layered-window 36 FPS bug.
2. **MIT plugins with ported table schemas or behavior — Preserve Notices:**
   - Keep the original author's copyright notice, `LICENSE`, `NOTICE` file inside the crate, and `[[credits]]` entries inside `mod.toml` (e.g., `buff-hud` preserves Lukaszpg's copyright and `buff-hud*.txt` schema; `monster-display` preserves CelestialRayOne's copyright; `floating-damage` credits RuffnecKk, locbones, and Fr4nsson).
   - Drop unnecessary third-party font files (e.g., SIL OFL Cinzel Bold TTF) when the Rust host font renders natively.
3. **No-license / All-Rights-Reserved (ARR) plugins — Written Permission or Clean-Room:**
   - Do **not** assume "published on GitHub without a LICENSE" means open source — legally it is **All Rights Reserved**.
   - Either obtain explicit recorded author permission capturing **date, channel, exact scope, and revocation clause** (`ALL-RIGHTS-RESERVED-PERMISSION.txt`) — marking the crate `LicenseRef-AllRightsReserved-WithPermission` (**NOT open source**, cannot be freely redistributed outside the granted scope) — **OR** write a clean-room engine builtin implementing only uncopyrightable gameplay mechanics while crediting the original inspiration (`belt-refill`, `player-pages`).

---

## 3. Third-Party Plugin Disposition Matrix (Median XL 2012 Case Study)

| D2RLoader Plugin | Original Author | Original License | Rust-Stack Disposition | Resulting License |
|---|---|---|---|---|
| `d2rl-enemy-health-bars` 0.2.6 | Graxy_TV (builds on D2RCabbyCodes) | **GPL-3.0-only** | **Clean-room rewrite** -> `d2r-community-mods/enemy-health-bars` (Wasm `UnitBarRule`) | **MIT (clean-room)** |
| `d2rl-buff-hud` 1.2.0 | Lukaszpg | **MIT** | **1:1 table/rule port** -> `d2r-community-mods/buff-hud` (Wasm) + `combat-telemetry` | **MIT** (copyright preserved) |
| `floating-damage` 1.5.6 | RuffnecKk (after locbones, Fr4nsson) | **MIT** (+ OFL font) | **Clean-room behavior port** -> `d2r-community-mods/floating-damage` (Wasm, uses host font, no TTF) | **MIT** (credits preserved) |
| `monster-display` 1.0.18 | CelestialRayOne | **MIT** | **Port** -> `d2r-community-mods/monster-display` (Wasm) + `combat-telemetry` | **MIT** (copyright preserved) |
| `vendor-stock-refresh` 2.1.7 | RuffnecKk | **MIT** | **Clean-room builtin** -> `d2-server`/`d2r-client` `vendor-refresh` + feature `mod.toml` | **AGPL-3.0** (engine) / **MIT** (`mod.toml`) |
| `auto-belt-refill` 0.35.9 | jaycachou-svg | **No license** (permission 2026-11-06) | **Clean-room builtin** -> `d2-server`/`d2r-client` `belt-refill` + feature `mod.toml` | **AGPL-3.0** (engine) / **MIT** (`mod.toml`) |
| `controller-qol` 1.3.1+rev.95 | PyreFly | **All Rights Reserved** (permission 2026-11-04 & 2026-12-11) | **Behavior port** -> `d2r-community-mods/controller-qol` (Wasm) | **`LicenseRef-AllRightsReserved-WithPermission`** (NOT open source; revocable) |
| `aaa-player-page-host` / `invtabs` | wild-healer | **No license** (permission 2026-11-11) | **Clean-room builtin** -> `player-pages` + `d2r-ui::inventory_tabs` | **AGPL-3.0** (engine) / **MIT** (`mod.toml`, credited) |
| `CharmInv` 1.0.1 | Dimentio | **Closed source / no license** | **Dropped / superseded** by `player-pages` | N/A |
| `D2R-Legacy169` 0.1.2 | Project's own repo | **MIT** | **Superseded** by native `LegacyAspectMode` in `d2r-render` | **AGPL-3.0** (engine) |
| `damage-overflow-fix` 2.4.0 | CelestialRayOne | **MIT** | **Not ported** as a separate plugin | N/A |

---

## 4. AGPL-3.0 §13 Public Source-Offer Checklist (Releases & Hosted Servers)

Under **AGPL-3.0 §13**, running a modified `d2-server` or `d2-gateway` that players interact with remotely over a network triggers the obligation to offer the **Corresponding Source** of the modified server software to every network user. **You cannot keep modified AGPL-3.0 server/gateway code closed-source while hosting a public realm.**

Run this checklist before every binary release or public realm deployment:

- [ ] **All 6 AGPL-3.0-or-later fork repos are public:** `d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `d2-gateway`, and `d2r-mod-launcher` (or folded `launcher/` subtree with `LICENSE` and `NOTICE.md`).
- [ ] **Operational secrets stay private (and separate):** Keep ONLY ops secrets, PKI private keys, firewall rules, database backups, and moderation/audit logs in private ops storage — zero private files inside public forks.
- [ ] **Exact commit SHAs linked in release notes:** Every GitHub Release and hosted-realm notice links the exact published commit SHAs for `launcher/` and all 5 core AGPL fork branches (`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`, `d2-gateway`).
- [ ] **GPL-3.0 translator isolation & source offer verified:** Run `scripts/package_licences.py collect` and `verify` (fail-closed check confirming GPL crates appear only in `dxbc-shader-translator`), bundle `licenses/`, `MPL-2.0-SOURCE.txt`, and `dxbc-shader-translator-source.zip`, and verify `tools/translator_source.py match`.
- [ ] **Full credits & brand hygiene verified:** Credit original mod content authors (e.g., Brother Laz), `5andr0`, `D2Gamma`, and every third-party plugin author in `NOTICE.md`, `mod.toml` `[[credits]]`, and release notes; verify zero leftover `"Battle.net"` wording on custom realm login/launcher screens; run `check_public.py` and verify repo-local noreply git identities before pushing.
