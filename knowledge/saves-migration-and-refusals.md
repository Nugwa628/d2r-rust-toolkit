> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified save codec, offline importer, and online realm audits (`d2-proto`, `d2-server`, `d2-gateway`, `d2r-client`)

# Saves, D2RLoader Migration & Hard Refusals

All extended save, extended stash, and D2RLoader offline-import capabilities are **`[FORK]`** (`d2-proto/crates/d2-save/src/{d2r,offline_import,stash/extended}.rs`, `bin/d2r_extended_save_import.rs`). `[UPSTREAM]` supports only Classic v96 and Retail D2R v97–105.

---

## 1. Save & Stash Format Discriminator Table

The 4-byte version header at bytes `+4..+8` (`u32 LE`) strictly isolates every save format so extended saves never corrupt vanilla readers and unimported D2RLoader saves never enter live gameplay silently:

| Format | Header `+4..+8` (`u32 LE`) | Stat ID Width & Terminator | Item Stat Params | Max Char Level | Sidecar | Stash Format (`+4..+12`) | Storage Subdir | Availability |
|---|---|---|---|---:|---|---|---|---|
| **Classic 1.14d** | `96` (`0x60`) | 9-bit, `0x1FF` (511) | `Save Param Bits` | `99` | None | N/A | root | `[UPSTREAM]` |
| **Retail D2R** | `97..=105` (`0x69`) | 9-bit, `0x1FF` (511) | `Save Param Bits` | `99` | None | `fmt=1/2`, `ver=105` | root | `[UPSTREAM]` |
| **D2RLoader Offline Extended** | `0x4452_0005` (`05 00 'R' 'D'`) | **16-bit**, `0xFFFF` | **Fixed 32-bit** | `127` | `<name>.d2rl` (`D2RL` v2, hdr `>= 0x2c`, body SHA-256 + save checksum/len/SHA-256) | `fmt=1/2`, `ver=105` or `0x4452_0005`, kinds `0, 1, 2` | D2RLoader mod save folder | Import-only `[FORK]` |
| **Rust `D2r34Extended`** | `0x5844_0069` (`69 00 'D' 'X'`) | **10-bit**, `0x3FF` (1023), max ID **`1022`** | `Save Param Bits` | `127` | **None** | `EXTENDED_STASH_FORMAT` / `EXTENDED_STASH_VERSION`, kinds `0` (`10x10`), `1` (advanced), `2` (Chronicle), `3` (`16x16` grid), `4` (extra advanced) | **`extended/`** | `[FORK]` |

### Key Extended Save Extensions (`0x5844_0069`) `[FORK]`

- **Custom player page mapping (Charm Inventory):** Engine extra page `6` (`EXTENDED_CUSTOM_ENGINE_PAGE = 6`, `16x16` `invtabs` / `CharmInv`) is serialized on disk as **`StoredPos::page = 7`** (`EXTENDED_CUSTOM_STORED_PAGE`, `d2-save/src/d2r.rs`). Both `d2-save` and `d2-server` `native_items.rs` (`tables.inventory_grids.is_extra_page`) must accept extra pages or placing a charm on page 6 disconnects on the next autosave.
- **Exact skill-point spend trailer (`XSK1 ... XSKE`):** Appended inside `items.trailing` so respeccing skills whose `skpoints` formula costs `!= 1` point/rank refunds the exact spent points across save/reload (instead of refunding 1 point/rank or granting free points on 0-cost ranks). Note: parser must reject a truncated `XSK1` block even if unrelated trailing bytes precede it.
- **Extended Huffman item codes:** Uses 9-bit escape `0b000101111` + 27-character second prefix tree (`! $ & + - @ ^ A..T`) matching D2RLoader's extended item-code alphabet.
- **Widened item fields imported from `05 'RD'` (`offline_import.rs`):** `auto_affix` (16b), normal charm (`1+16b`), magic (`16+16b`), set/unique (16b), rare/crafted (`16+16b + 8x(1+16b)`), tempered (`16+16b`), runeword (16b), Chronicle trailer (`0x1000_0000` / compact `0x2000_0000`), `stash_stack` (`1(+8)b`), and compact `quest_difficulty` (stat 356).

---

## 2. Offline Migration CLI (`d2r_extended_save_import`) `[FORK]`

Source: `d2-proto/crates/d2-save/src/bin/d2r_extended_save_import.rs`.

```sh
d2r_extended_save_import \
  --tables <MOD_EXCEL_DIR> \
  --input <SOURCE.d2s|SOURCE.d2i> \
  --output <DEST_IN_EXTENDED_DIR> \
  [--vanilla-tables <VANILLA_EXCEL_DIR>] \
  [--kind auto|character|stash] \
  [--source auto|offline-extended|vanilla] \
  [--sidecar <FILE.d2rl>] \
  [--require-sidecar | --no-sidecar] \
  [--force]
```

### Flags & Non-Destructive Safety Rules

- **`--tables <MOD_EXCEL_DIR>`:** Required. Mod Excel tables used to decode extended item codes, stat bit widths, and `Save Param Bits`.
- **`--vanilla-tables <VANILLA_EXCEL_DIR>`:** Optional; supplied when importing a vanilla v96/v97–105 save (`--source vanilla`) into a mod's `D2r34Extended` format.
- **`--kind` / `--source`:** Auto-detects character (`.d2s`) vs shared stash (`.d2i`) and `offline-extended` (`05 'RD'`) vs `vanilla` unless explicitly constrained.
- **`--sidecar` / `--require-sidecar` / `--no-sidecar`:** By default, if `<input>.d2rl` exists it is verified; `--require-sidecar` fails if absent; `--no-sidecar` skips verification.
- **Read-only inputs & atomic output:**
  1. Creates and canonicalizes the `--output` parent directory **before** comparing paths against `--input` and `--sidecar` — preventing `--force --output newdir/../Hero.d2s` path-traversal overwrites.
  2. Refuses to overwrite `--input` or `--sidecar` in place under any flag combination.
  3. Writes into an exclusive (`create_new`) unique sibling temp file, calls `sync_all()`, and commits via `hard_link` (refuses existing destination without `--force`) or atomic `rename` (with `--force`).
  4. Preserves vanilla stash headers (`withdraw_only`, season, extra metadata) verbatim and asserts lossless round-trip on `ExtendedStash` re-encode.

---

## 3. Complete Hard Refusal Matrix

Every condition below fails closed with an explicit error — never silently truncates or coerces data:

### 3.1 Runtime Format Isolation (`SaveFormat::detect_for_profile`, `d2-save/src/d2r.rs`) `[FORK]`

| Scenario | Error Variant | Exact Diagnostic |
|---|---|---|
| Opening a D2RLoader `05 'RD'` save under **any** profile | `FormatError::OfflineExtended` | `"an unimported offline extended save (05 'RD'); convert it with d2r_extended_save_import first"` |
| Opening a retail v97–105 or classic v96 save under `D2r34Extended` | `FormatError::RequiresImport` | `"save version {version} is not an extended save; import it with d2r_extended_save_import first"` |
| Opening a Rust `0x5844_0069` save under `D2r34Vanilla` or `Legacy114d` | `FormatError::Extended` | `"an extended D2R save; vanilla readers cannot open it"` |
| Opening a Warlock (class `7`) or bound-demon save under a vanilla/legacy profile | Profile refusal | Rejected in `d2r.rs` class/demon validation |

### 3.2 Importer Refusals (`offline_import.rs`, `d2r_extended_save_import.rs`) `[FORK]`

1. **Stat ID `>= 1023` (`EXTENDED_STAT_ID_TERMINATOR = 0x3FF`):**
   - Refused with `"offline character stat id {id} exceeds 10-bit extended limit"` or `"offline item stat id {id} exceeds 10-bit extended limit"`.
   - Also refused if any stat ID is absent from `itemstatcost.txt` or has `CSvBits` / `Save Bits == 0` or `> 32`.
2. **`Save Param Bits` overflow:**
   - D2RLoader `05 'RD'` stores fixed 32-bit item params; Rust `D2r34Extended` stores table-defined `Save Param Bits`. If `(param >> col.save_param_bits) != 0`, import fails closed rather than silently losing high bits.
3. **`.d2rl` sidecar integrity failure (`verify_d2rl_sidecar`):**
   - Refuses bad `D2RL` magic, version `!= 2`, header size `< 0x2c`, body length mismatch, body SHA-256 mismatch, stored vs computed `.d2s` checksum mismatch, `.d2s` length mismatch, or `.d2s` SHA-256 mismatch.
4. **Already-extended input:**
   - Passing a Rust `EXTENDED_VERSION` (`0x5844_0069`) `.d2s` or `EXTENDED_STASH_VERSION` `.d2i` to `d2r_extended_save_import` is refused.
5. **Unknown item base code:**
   - Any decoded 4-char item code absent from loaded `weapons.txt`, `armor.txt`, or `misc.txt` fails import.
6. **Chronicle & stash structural limits:**
   - Refuses stash gold `> GOLD_LIMIT`, unknown stash tab kind, multiple Chronicle sections, extra trailing bytes in any stash page, Chronicle item `count > 8`, or nested socket fillers.

---

## 4. Operational Save Traps Caught in Production

1. **Foreign `.d2s` breaking offline `CREATE NEW` (`[PR OPEN]` `d2r-client#7`, Sweep 1 P1-6):**
   - *Symptom:* Dropping a single D2RLoader `0x4452_0005` save or `.d2i` shared stash into `d2r-saves/` disabled 3.4 offline character creation for the entire folder (`create_scan.rs` aborted readiness).
   - *Fix:* Skip foreign save versions and `.d2i` shared stashes with a warning during 3.4 roster scanning.
2. **Online realm version mismatch (`invalid native realm save (code 0x9)` / `JOIN_NO_SUCH_GAME = 0x2a`) `[FORK]`:**
   - *Symptom:* Online character creation succeeded on `d2-gateway` (writing vanilla v105) while `d2-server --mods-dir ...` ran `D2r34Extended` (`0x5844_0069`), crashing joins with `UnexpectedEof` or `0x2a`.
   - *Three stacked causes fixed in `beta-1.0.1`:* (a) `d2-gateway` lacked `--mods-dir` and hardcoded `version == 105` in 4 files; (b) `d2-server/src/realm/store/pair.rs` hardcoded `image[4..8] != 105` when `--shared-stash` was active; (c) `d2-proto/crates/d2-gs/src/d2gs.rs` rejected `EXTENDED_CAPABILITIES` in non-stash native realm joins.
   - *Rule:* Always pass `--mods-dir` to **both** `d2-gateway` and `d2-server`, thread `expected_save_version` end-to-end, and test realm creation + `--shared-stash` join in a headless cross-repo E2E gate before deploy.
3. **Level `> 99` autosave crash (Sweep 1 P0-1) `[FORK]`:**
   - Ensure both `d2-save` and `d2r-client` validate character levels against `profile.max_character_level()` (`99` vanilla, `127` extended) rather than hardcoded `99`.
4. **`pSpell=3` permanent consumables saving unbounded stat IDs (`[PR OPEN]` `d2-server#5`):**
   - Keep `extra_saved_stats` strictly within `STAT_GOLDBANK + 1 .. profile.stat_id_terminator()` (`< 0x1FF` vanilla, `< 0x3FF` extended) so saved stats never collide with the stat-list terminator and lock characters out on rejoin.
