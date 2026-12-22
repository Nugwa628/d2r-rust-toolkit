# D2RLoader-to-Rust Port Inventory

Save as `docs/PORT_INVENTORY.md` before writing port code (Track B Step 0). Fill in measured counts from
`python3 -m rustkit triage <source-d2rloader-mod>` and static inspection so every mechanism maps to the smallest
valid Rust-stack tier.

## 1. Source Mod Identity & Licensing

| Field | Value |
|---|---|
| Source mod & version | `<Mod Name> <version>` |
| Source repo / archive pin | `<commit SHA or archive SHA-256>` |
| Target D2R retail build | `<e.g. 95032 (D2R 3.4)>` |
| Creator permission & asset license | `<explicit grant / license reference>` |
| Third-party plugin license audit | `<MIT / GPL / AGPL / ARR — never copy AGPL or ARR code into MIT repos>` |
| Target `DataProfile` | `<d2r34-vanilla \| d2r34-extended>` (`[FORK]`) |
| Target `GameRules` | `<d2r34 \| classic-113c>` (`[FORK]`) |

## 2. Table Ceilings & Profile Triggers

Check every `.txt` table in `data/global/excel/` (discard all `.bin` files — the Rust stack compiles `.txt` live):

| Table / Check | Measured Value | Vanilla Limit | Rust Extended Limit (`[FORK]`) | Triggered Action |
|---|---|---|---|---|
| `itemstatcost.txt` max ID / rows | `<N>` | `510` (9-bit, `0x1FF` term) | `1022` (10-bit, `0x3FF` term) | `>511` -> `d2r34-extended`; `>1022` -> **BLOCKER** |
| `states.txt` rows | `<N>` | `255` (`0xFF` wire `u8`) | `512` (`StateMask` 16 words; wire guard `<255`) | Check `StateMask` + wire guard |
| `experience.txt` MaxLvl | `<N>` | `99` | `127` (7-bit stat 12 ceiling) | `>99` -> `d2r34-extended` |
| `uniqueitems.txt` / `setitems.txt` rows | `<N> / <N>` | `4095` | Extended | Check blank `*ID` rows |
| `magicprefix` / `magicsuffix` rows | `<N> / <N>` | `2047` | Extended | Check extended profile |
| Non-vanilla Huffman item codes (`! $ & + - @ ^ A-T`) | `<count>` | Forbidden | Supported (`d2r34-extended`) | `>0` -> `d2r34-extended` |
| `skills.txt` custom slots (`srvdofunc 172..190`, `srvstfunc 71..90`, `cltdofunc 110..129`) | `<count>` | None | `slot_contract.rs` rejects unported `172..190` | Server/Engine PR if `>0` |
| `cubemain.txt` custom `op` (outside `1..14`, `27`, `28`) | `<count>` | None | Not built-in | Server PR if `>0` |
| `levels.txt` duplicate `Waypoint` indices | `<count>` | Rejected upstream | Tolerated (`[PR OPEN]` `d2-proto#3`, `d2r-engine#8`) | Verify fork/PR presence |
| `charstats.txt` zero-durability starter items | `<count>` | Bug upstream | Fixed (`[PR OPEN]` `d2-server#1`) | Verify all-8-classes create test |
| `inventory.txt` custom grids / extra pages | `<dims>` | Vanilla | Dynamic grids + `player-pages` (`page_id 5\|6`) | Configure `player-pages` |
| `misc.txt` `AdvancedStashStackable == 1` | `<count>` | RotW base | Native `bankexpansionlayouthd.json` + `stash-send` | Keep `stash-tabs` `enabled = false` if layout handles them |

## 3. D2RLoader Plugins & Companion MPQs

Classify every `.dll`, `.mpq`, and `.toml` under `d2rloader/plugins/` and `d2rloader/config/`:

| Legacy Artifact | License / Author | Purpose | Rust Target (`Drop` / `Tier 1` / `Tier 2 Wasm` / `Tier 3 Builtin` / `Engine PR`) | Rough LOC | Notes / Traps |
|---|---|---|---|---:|---|
| `<crash/sound/image guard DLL>` | `<...>` | `<D2R.exe workaround>` | **Drop** | `0` | Not needed on Rust source |
| `<core gameplay DLL>` | `<...>` | `<inline hooks / formulas>` | **Engine/Server PR (`GameRules`)** | `~...` | Pair with `rule-gates-audit.sh` + TSV goldens |
| `<HUD / overlay DLL>` | `<...>` | `<ImGui / layered window>` | **Tier 2 Wasm (`d2r-mod-sdk`)** | `~...` | Must pass offline `wasm-gate` |
| `<stash/belt/vendor/pages DLL>` | `<...>` | `<inventory/stash/vendor QoL>` | **Tier 3 Builtin** | `~...` | Double opt-in `[config.<name>] enabled = true` |
| `<wiki / statbook DLL>` | `<...>` | `<large reference UI>` | **Tier 1 `[[reference_panels]]` / Engine UI** | `~...` | Avoid Wasm 64 MiB cap on huge tables |

## 4. Assets, Strings, Maps & Saves

- **Namespaced strings** (`data/local/lng/strings/<ns>/*.json`): `<file count>`, `<d2r: override count>`, rune letter collision check (`No`/`On`).
- **HD / Legacy assets**: `.sprite` count (`SpA1` v31), custom `.model`/`.skeleton`/`.animation` count, `.particles` count, `.flac`/`.wav` count (verify lowercase item codes).
- **DS1 / DT1 maps**: remade level count, `DS1EDIT_*` header marker check, planned DRLG parity sweep (`seeds 1..64` + vanilla `1..8` reference).
- **Saves**: legacy format (`v105` vs `05 'RD'` + `.d2rl` sidecar) -> fresh extended saves (`0x5844_0069`) or offline `d2r_extended_save_import` migration?

## 5. Exit Gate Checklist (Before Phase 1)

- [ ] Creator permission and third-party license boundaries confirmed (`knowledge/licensing-and-clean-room.md`).
- [ ] Zero unresolved `>1022` stat ID blockers or unowned custom `srvdofunc`/`cube op` slots.
- [ ] Every retired or approximated item logged in `docs/deviations.md`.
- [ ] `DataProfile`, `GameRules`, save strategy, and upstream-vs-fork branch topology recorded in ADRs.
