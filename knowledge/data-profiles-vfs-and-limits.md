> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified data layer, VFS, string, and ceiling audits (`d2-proto`, `d2-server`, `d2r-engine`, `d2r-client`)

# Data Profiles, VFS Overlays, Strings & Hard Limits

This page documents how the Rust stack separates **data/wire/save schemas** (`DataProfile`) from **gameplay rules** (`GameRules`), how server and client VFS overlays resolve assets and invalidate caches, where D2RLoader data assumptions diverge from the Rust stack, and every hard ceiling that can block a port.

---

## 1. `DataProfile` vs. `GameRules` & Startup Precedence

`[UPSTREAM]` has only a boolean `--d2r` / `DataKind` switch. `[FORK]` splits schema/wire/save encoding (`DataProfile` in `d2-proto/crates/d2-tables/src/profile.rs`) from gameplay rules (`GameRules` & `RuntimeProfile` in `d2-server/crates/d2-server-game/src/rules.rs`) so a mod can pair **D2R 3.4 data + Warlock + extended saves** with **Classic 1.13c gameplay rules**.

### 1.1 Profiles, Rulesets & Default Pairings `[FORK]`

| `DataProfile` (aliases) | Stat ID Width / Max | Max Char Level | Save Codec | Default `GameRules` (`GameRules::default_for_profile`) |
|---|---|---|---|---|
| `Legacy114d` (`legacy-114d`, `114d`, `1.14d`) | 9-bit, terminator `0x1FF` (max `510`) | `99` | Classic v96 | `Legacy114d` (`legacy-114d`, `114d`, `1.14d`) |
| `D2r34Vanilla` (`d2r34-vanilla`, `d2r34`, `d2r-3.4`) *(default)* | 9-bit, terminator `0x1FF` (max `510`) | `99` | Retail D2R v97–105 | `D2r34` (`d2r34`, `d2r-3.4`) |
| `D2r34Extended` (`d2r34-extended`, `d2r-3.4-extended`, `extended`) | 10-bit, terminator `0x3FF` (max `1022`), `CAP_WIDE_STATS` (`1 << 11`) | `127` | Extended `0x5844_0069` (`extended/`), extended Huffman codes | `Classic113cExtended` (`classic-113c`, `classic-113c-extended`, `113c`, `1.13c`) |

- **Auto-upgrade:** `TxtSaveTables::from_tables` (`d2-tables/src/txt_tables.rs`) automatically upgrades to `D2r34Extended` if any `itemstatcost.txt` row has ID `>= 511`.
- **Implied `--d2r`:** Selecting a D2R `data_profile` without passing `--d2r` automatically implies `--d2r` on `serve-tcpip`, `serve-control`, and `serve-realm`.

### 1.2 Startup Resolution Precedence & Hard Conflict Errors `[FORK]`

Evaluated in `d2-server/src/runtime_profile.rs`:

1. **CLI flags (`--data-profile`, `--game-rules`):** Duplicate flags are refused. Combining `--d2r` with `--data-profile legacy-114d` is a hard startup error.
2. **Enabled mod manifests (`mod.toml` `data_profile` / `game_rules`):** If two enabled mods declare **conflicting** `data_profile` or `game_rules` values, startup **ALWAYS fails** — even if the user passed explicit CLI overrides.
3. **Fallback:** `--d2r` selects `D2r34Vanilla` + `D2r34`; otherwise `Legacy114d` + `Legacy114d`.

> **Critical Client/Server Mismatch Trap:** `mods-state.json` (`{"version": 1, "enabled": {...}, "load_order": {...}}`) is **client-only** (`[UPSTREAM]`). `d2-server` never reads `mods-state.json` — embedded and dedicated servers rely exclusively on `mod.toml`'s `enabled` and `load_order` fields.

---

## 2. VFS Overlay Precedence & Cache Invalidation

### 2.1 Server `DataSource` (`d2-server-data`)

- **Base storage `[UPSTREAM]` (`DataKind`):**
  - `Legacy`: Classic MPQs via `stormlib-rs` (`Patch_D2.mpq` -> `d2exp.mpq` -> `d2data.mpq`, case-insensitive; `--classic` permits missing `d2exp.mpq`). Note: pure-Rust `d2-mpq` is used in tests/tools, while live `LegacyArchives` uses `stormlib-rs`.
  - `D2r`: Reads D2R CASC (`casc-reader`) or loose dir (`data/global/excel/base/*.txt`), verifies `data/global/dataversionbuild.txt` against `d2_compat::LATER_BUILD.builds` (`&[93847, 95032]`) unless `--d2r-unverified-build`, converts to 1.14d via `d2-compat`, and compiles `.bin` in memory.
  - `D2rNative` (`--d2r`): Reads top-level `data/global/excel/*.txt` (or `base/` when `native_base = true`) and compiles gameplay records via `compile_for_profile`.
- **Server read precedence (`DataSource::read_own`):**
  1. Mounted `[[asset_overlays]]` from enabled mods, sorted by `(priority, mod_order, declaration_order)` — **later wins** (`[FORK]`).
  2. `--config-dir` / `--mod-dir` loose text-table overrides (refuses symlinks and case-ambiguous entries).
  3. Base storage (MPQ, CASC, or loose extraction).
  4. Global `d2-mod` hooks: `asset.read_raw`, then `table.parse_tsv` ahead of `.txt -> .bin` compilation (`[UPSTREAM]`).

### 2.2 Client / Engine `GameFiles` (`d2r-assets`)

- **Base storage `[UPSTREAM]`:** `casc-reader` (`CascSource::open`: default 128 MiB encoded span / 512 MiB output; `open_media` raises to `MEDIA_BYTES = 1 GiB` for `.webm` movies `> 100 MiB`). Default is direct in-memory CASC read with a `64 MiB` LRU (`D2R_GAME_FILES_MEM_MIB`, max single cached entry `16 MiB`); set `D2R_GAME_FILES_MIRROR=1` or `D2R_GAME_FILES_OFFLINE=1` for `<cache>/game/data/...`.
  - **Env-var trap `[UPSTREAM]`:** `D2R_GAME` is the **read-only** retail install directory; `D2R_GAME_FILES` is a **writable** cache directory for prepared outputs. Pointing `D2R_GAME_FILES` at `$D2R_GAME` causes CASC I/O errors.
- **Client read precedence:**
  1. Mounted `OverlayIndex` (`BTreeMap<String, OverlayFile>`), populated from `[[asset_overlays]]` sorted by `(priority, mod_order, declaration_order)` — **later wins** (`[FORK]`). Within any overlay root, duplicate ASCII case-folded paths, escaping symlinks, and symlink cycles fail closed.
  2. Base CASC storage (or mirror).
  3. `apply_global_asset_hooks`: `asset.read_raw` -> `table.parse_tsv` (`.txt`/`.tsv`) or `asset.parse_json` (`.json`), protected by thread-local `IN_ASSET_HOOK` re-entrancy guard. Unhooked reads use `GameFilesAssetReader` (`read_io_unhooked`).
- **Prepared cache live keys `[FORK]`:**
  - Stock files key the prepared cache (`d2r-assets/src/prepared.rs`) by CASC `ckey`.
  - Overlay files compute `OverlayFile::key = SHA-256("d2r-assets/overlay/v1\0" || path || 0 || bytes)[..16]`.
  - When `g.has_overlays()` is true, `InstalledGame::is_live()` returns `true`, forcing transitive dependency revalidation across prepared entries so stale cached outputs are never served after an overlay edit.
  - When `has_asset_hooks(rel)` is true, `content_key()` returns `None` (forcing read+hash validation). Non-asset hooks (HUD/UI/input/lifecycle) leave `has_global_asset_hooks() == false` so read-only caches remain fast.

---

## 3. D2RLoader vs. Rust-Stack Data Differences

| Area | D2RLoader Behavior | Rust-Stack Behavior | Status & Action |
|---|---|---|---|
| **`.bin` compiler cache** | Compiles `.txt` to `<game>\d2rloader\data\compiler\<ver>\*.bin`; shipping any `.bin` forces a "custom BIN set"; first start drops mod `sounds.txt`. | `d2-server-data` and `d2r-assets` parse `.txt` TSV directly from the merged VFS on every launch. No `.bin` cache, no `-txt` flag. | `[UPSTREAM]` Discard all `*.bin` files during export. |
| **Blank `*ID` & spacers** | Retail D2R ignores `*ID` comment columns and skips only `"Expansion"` in column 0. | Strict parsers broke when mod `setitems.txt`/`uniqueitems.txt` left `*ID` blank. Fixed to fall back to sequential record index, skipping only `"Expansion"` before incrementing and skipping blank-item stubs. | `[FORK]` / `[PR OPEN]` (`d2r-engine#9`, `d2r-client#8`) |
| **Duplicate `Waypoint` indices** | Retail tolerated distinct `levels.txt` rows sharing a `Waypoint` index. | Strict `WaypointLevels::parse` and `waypoints_panel` rejected duplicate indices; fixed to allow shared waypoint indices and keep the first row in the UI panel. | `[FORK]` / `[PR OPEN]` (`d2-proto#3`, `d2r-engine#8`) |
| **Virtual paths & case collisions** | Windows backslash-tolerant; `<Mod>.mpq/data/` tolerates mixed case. | Strict POSIX virtual paths (`d2-mod` `normalize_virtual_asset_path`): forward slashes only, no leading `/`, no drive letters (`:`), no `.`/`..`, no control chars, no symlinks; ASCII case-folded lookup where **any case-insensitive collision is a hard error**. | `[FORK]` Enforce via `python3 -m rustkit export` (genericized from `export_d2mod.py`) before packaging. |
| **Uppercase/punctuation item codes** | Retail lookups are case-insensitive. | `item_catalog` folds item codes to ASCII lowercase; `d2r-audio/src/items.rs` originally missed uppercase codes like `!@B` until ASCII-lowercase folding was added. | `[FORK]` / `[PR OPEN]` (`d2r-engine#25`) |
| **UI layouts (`*hd.json`)** | `bankexpansionlayouthd.json` required `medtab` hook to avoid tab 6 assert. | Carried over verbatim via `[[asset_overlays]]`; `AdvancedStashSlotWidget` nodes natively drive 1:1 stackable tabs backed by `stash.materials`. | `[FORK]` Keep `stash-tabs` builtin `enabled = false` for slotted tabs. |

---

## 4. Namespaced Strings & Localization Traps `[FORK]`

- **Auto-discovery:** Unlike D2RLoader (which requires `d2rloader/metadata.json`), the Rust stack automatically discovers `data/local/lng/strings/<ns>/*.json` from mounted `[[asset_overlays]]` (and server `--mod-dir`). Namespaced strings are **never** enumerated from retail CASC storage.
- **Precedence & encoding:** Files are sorted by lowercase path; **later files overwrite earlier files**, while within a single file the **first** entry for a key wins. UTF-8 BOM is stripped. Server enforces `u16` string IDs (`ArchiveError::FieldWidth` if `> 65535`).
- **Key registration (`insert_namespaced_key` in `d2r-assets/src/item_catalog.rs`):**
  - `d2r:<vanilla_key>` (case-insensitive prefix) registers **both** `<vanilla_key>` (overriding retail strings) and `d2r:<vanilla_key>`.
  - Unqualified keys without `:` register **both** `<key>` and `<ns>:<key>` (so `@<ns>:<key>` layout references and bare lookups both resolve).
  - `SkillNames::load_from_files` must also overlay namespaced strings; otherwise oskill tooltips (`descfunc 27/28`) render raw `ITEM_NONCLASSSKILL[596]`.
- **TRAP 1 — `[[localization_overrides]]` misses `item_catalog`:** `d2r-assets/src/item_catalog.rs` does **not** invoke the `localization.resolve` hook. Putting item, affix, or rune strings in `mod.toml` `[[localization_overrides]]` (`[UPSTREAM]`) has **zero effect** on item/rune tooltips! Always ship item/rune string overrides as JSON under `data/local/lng/strings/<ns>/*.json` via `[[asset_overlays]]`.
- **TRAP 2 — Great Rune letter `"No"` / `"On"` UI-key collision:** Because `d2r-ui` (`assets.rs`) ALSO ingests namespaced string JSON files, adding `"No"` or `"On"` keys to a rune-letter overlay (`rune_letters_pack.py`) overwrites retail `ui.json`'s `"NO"` / `"ON"` strings used by `@No` and `@On` UI layout buttons! Because `item_catalog.rs` does not fall back to raw `gems.txt` `letter` cells, Great Rune letters `"No"` and `"On"` must be skipped in string packs and remain unresolved until `item_catalog.rs` adds raw-cell fallback.

---

## 5. Exact Hard Limits Reference

| Limit / Subsystem | `[UPSTREAM]` Vanilla / Legacy | `[FORK]` `D2r34Extended` | Code Location & Port Impact |
|---|---|---|---|
| **Stat ID width & max ID** | **9-bit**, terminator `0x1FF` (511), max ID **`510`** | **10-bit**, terminator `0x3FF` (1023), max ID **`1022`** | `d2-proto/crates/d2-tables/src/profile.rs`. **HARD BLOCKER if mod has `> 1022` stats** (D2RLoader uses 16-bit `0xFFFF`; Median XL 2012 peaks at ID `538`). |
| **Classic `.d2s` char stats cap** | `MAX_STATS = 512` | Extended uses 10-bit table up to `1022` | `d2-proto/crates/d2-save/src/save_sections.rs` |
| **States (`states.txt`)** | `255` (`WORDS = 8`, `0xFF` = `STATE_LIST_END` on wire) | **Server `StateMask` widened to `512`** (`WORDS = 16`, F10); wire `0xA8`/`0xAA` state ID still `u8` (`0..=254`, `WIRE_STATE_LIMIT = 0xFF`) | `d2-server` `monster/states.rs`, `d2-gs/src/unit_states.rs`. States `>= 255` work server-side without truncation, but cannot be sent as raw `u8` wire state IDs. |
| **State packet size (`0xA8`/`0xAA`)** | Max `255` bytes | Max `255` bytes | `d2-proto/crates/d2-gs/src/unit_states.rs` |
| **Character level ceiling** | **`99`** (`VANILLA_MAX_CHARACTER_LEVEL`) | **`127`** (`EXTENDED_MAX_CHARACTER_LEVEL`, 7-bit stat 12 ceiling) | `d2-tables/src/profile.rs` (Median XL 2012 caps at 120; P0-1 crashed autosave before widening). |
| **Excel sheet columns** | `MAX_COLUMNS = 280` (`0x118`), `MAX_MAPPED = 280` | `280` | `d2-server-data/src/data_tables/excel.rs` |
| **Legacy table row caps** (`compile_legacy_overrides`, `legacy_limits: true`) | `pettype`/`states`: `255`; `itemstatcost`: `511`; `levels`: `1023`; `skills`/`skilldesc`/`monstats`/`monequip`/`uniqueitems`/`sets`/`setitems`: `32766` | Lifted in `compile_for_profile` for native D2R | `d2-server-data/src/data_tables/tables.rs` |
| **Item codes (Huffman)** | 4-byte ASCII space-padded, **37 chars** (`' '`, `0-9`, `a-z`, max 9 bits) | **9-bit escape `0b000101111` + 27 extra chars** (`! $ & + - @ ^ A-T`, max 8 bits) | `d2-proto/crates/d2-bits/src/runtime.rs`, `d2-tables/src/txt_tables/d2r.rs` |
| **Calc / BBE formula rules** | `d2-tables` calc parser (vanilla 255-byte BBE compiled formula ceiling) | `d2-tables::calc` VM adds `.accr` (`0`), `.base` (`1`), `.mod` (`2`), comparisons (`>`, `<`, `==`), ternaries (`a?b:c`), `blvl`, `ulvl`, `skill('X'.lvl)`; compiled BBE bytecode respects the **255-byte** formula limit | `d2-proto/crates/d2-tables/src/calc.rs`, `d2-server-data/src/data_tables/calc.rs`. Compile every mod formula cell in CI (F15). |
| **D2GS Mod Wire Limits** | `MAX_MOD_MANIFEST_ENTRIES = 256`, `MAX_MOD_STRING_LEN = 128`, `MAX_MOD_MESSAGE_PAYLOAD = 16 KiB`, `MAX_MOD_PACKET_BIN = 64 KiB` | Same wire caps; builtin sub-protocols stay `<= 224 B` | `d2-gs/src/d2r_mods.rs`, `d2-mod/src/net.rs` |
| **Wasm Sandbox (`WasmLimits`)** | `init_fuel = 10M`, `fuel_per_call = 5M`, `max_memory_bytes = 16 MiB` | **`init_fuel = 100M`**, **`fuel_per_call = 100M`**, `cleanup_fuel = 250k`, **`max_memory_bytes = 64 MiB`**, `MAX_CUSTOM_DISPATCH_DEPTH = 8` | `d2-proto/crates/d2-mod/src/wasm_host.rs` (`read_mod_file` max `16 MiB`, path max `1024 B`). |
