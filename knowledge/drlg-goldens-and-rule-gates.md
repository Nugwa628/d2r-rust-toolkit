> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified Phase 2 & Sweep 2 gameplay/DRLG audits (`d2-server`, `d2r-engine`, `<mod>-tools`)

# DRLG Parity, C++20 Oracle Goldens & Server Rule-Gates

Porting gameplay rules and remade maps without silent combat drift or client/server walkability desync requires three mechanical verification systems: (1) a **Server Rule-Gate Index**, (2) **C++20 Oracle -> TSV Golden Emitters**, and (3) a **138-Level DRLG Parity & BFS Reachability Sweep**. All three harnesses are **`[FORK]`** (with individual engine/server DRLG bugfixes submitted as **`[PR OPEN]`**).

---

## 1. Mechanical Server Rule-Gate Index (`d2-server/docs/rule-gates/`) `[FORK]`

When a mod pairs D2R 3.4 data with Classic 1.13c rules (or repurposes vanilla skill IDs `< 360`), hardcoded D2R 3.4 rules and literal `skill_id == N` comparisons silently fire on mod skills.

### 1.1 The Three Reproducible `rg` Queries

Run these exact three `rg` queries from `d2-server/` against `crates/d2-server-game/src` to enumerate every rule branch and skill-ID comparison mechanically:

```sh
# 1. d2r34_rules — every D2R 3.4 ruleset / data-profile branch
rg -n 'uses_d2r34_rules\(|\.is_d2r34\(\)|GameRules::D2r34\b|uses_d2r_data\(' crates/d2-server-game/src

# 2. d2r34_skill — every D2R 3.4 skill / schema branch
rg -n 'uses_d2r34_skill\(|uses_d2r_schema\(' crates/d2-server-game/src

# 3. skill_id_compare — every literal skill ID equality, match, contains, or range check
rg -n '\b(skill_id|skill)\s*(==|!=)\s*[\w:]+|\.contains\(&(skill_id|skill)\)|matches!\(\s*(self\.)?(skill_id|skill)\b|\b(skill_id|skill)\s*(>=|<=|<|>)\s*\d+' crates/d2-server-game/src
```

### 1.2 The 396-Row Disposition Workflow

1. Record every hit in `d2-server/docs/rule-gates/INDEX.tsv` (396 audited rows in Median XL 2012) grouped across 9 domain audit files (`ai.md`, `ass.md`, `classes.md`, `combat.md`, `items.md`, `residual.md`, `skill_bar.md`, `skill_cast.md`, `warlock.md`, plus `uber-findings.md`).
2. Assign each row to an `owner_node` (`m2-21-items`, `m2-21-cast`, `m2-21-warlock`, `m2-21-bar`, `m2-21-ass`, `m2-21-classes`, `m2-21-combat`, `m2-21-ai`, `m2-21-residual`).
3. Cross-check against the target mod's `skills.txt` ID remapping table (flagging every vanilla ID `< 360` or `360..428` repurposed by the mod) and close every row with an explicit disposition:
   - `keep-113c` — authentic 1.13c ID-keyed behavior relied upon by the mod.
   - `gate-d2r34` — D2R 3.4-only behavior; gate behind `uses_d2r34_rules()`.
   - `strip-shorthand` — retail shorthand assumption invalid under modded skills; replace with table-driven logic.
4. **CI Gate:** Enforce **100% row coverage and `0` `pending` rows** before Phase 2 sign-off.
5. **Client Renderer Counterpart (prevents F1):** Apply the same discipline to `d2r-engine/crates/d2r-render*` by gating retail skill branches behind `d2r_assets::skill_identity::retail(id)` (`[FORK]`) and linting for un-gated `skill ==` / `matches!(skill, ...)` outside allow-lists (caught 76 leaked entry points in Median XL 2012).

---

## 2. C++20 Oracle -> TSV Golden Emitters (`<mod>-tools/golden/`) `[FORK]`

Hand-porting C++ combat/item/cube formulas from a D2RLoader plugin to Rust invites subtle off-by-one and rounding drift. Lock exact parity using compiled C++20 oracle emitters:

### 2.1 Harness Structure & CLI
- **Files:** `run_golden.py`, `emit_common.h`, `test_run_golden.py`, and one standalone `<rule>_emit.cpp` per gameplay rule.
- **How it works:** Compiles each `<rule>_emit.cpp` as C++20 directly against the read-only `*_logic.h` header in the legacy D2RLoader mod checkout into `<scratch-dir>/bin` (**zero writes to the oracle repo**), runs the binary to emit LF-only TAB-separated `.tsv` vectors stamped with **`# oracle <8-char-sha> <relpath>`**, and diffs against committed `.tsv` files consumed by Rust `cargo test`.
- **Exact CLI:**
  ```sh
  python3 -I run_golden.py \
    --oracle-root /path/to/cpp-mod-repo \
    --scratch-dir /tmp/golden-scratch \
    --out-dir /path/to/d2-server/crates/d2-server-game/src/ruleset/classic_113c/golden \
    --all --check
  ```
  - Exit codes: **`0`** = bit-identical match, **`1`** = golden drift detected, **`2`** = usage or C++ compile error.
- **Fallback for mods without pure C++ headers:** Extract pure formula functions into standalone C++ snippets or Python calculators emitting the exact same `# oracle <sha> <relpath>` TSV format.

### 2.2 The 10 Worked Rules (Median XL 2012 Case Study)

| Golden Emitter | Rust Target (`ruleset/classic_113c/`) | Formula / Invariant Locked |
|---|---|---|
| `block_rate` | `block_rate.rs` | Shield block chance formula & level/dexterity scaling |
| `charm_dup` | `carry1.rs` | Duplicate unique/carry-1 charm detection & inventory enforcement |
| `charm_length` | `charm_length.rs` | Charm/conversion duration calculation & cap |
| `cube_dupe` | `cube.rs` | Horadric Cube `useitem` duplication guard & pair rules |
| `lob_aim` | `lob_aim.rs` | Lobbed missile aim trajectory & target clamping |
| `merc_equip` | `merc_equip.rs` | Hireling class-specific equipment slot legality |
| `pet_spread` | `pet_spread.rs` | Summoned pet spawn/spread ring placement offsets |
| `spirit_warp` | `owner_leash.rs` | Minion/pet owner-leash distance & teleport snap threshold |
| `stun_len` | `stun_len.rs` | Stun duration calculation & diminishing caps |
| `whirlwind` | `whirlwind.rs` | Classic 1.13c Whirlwind attack-frame cadence & weapon IAS breakpoints |

---

## 3. 138-Level DRLG Server-vs-Engine Parity

### 3.1 Why DRLG Diffs Are Live Gameplay Desync Blockers

On the Rust stack, `d2-server` sends **only** the map seed (`S2C 0x03`) and room descriptors (`0x07`/`0x08`) — it does **not** stream collision grids. `d2r-client` runs `d2r-map` locally to reconstruct collision and feeds `PieceGate` into click admission and `WalkPlanner`. Whenever `d2r-map` cannot resolve a tile (`known == 0`), `PieceGate` marks the sub-tile **`BLANK | WALL = 0x0021`** (impassable). Any server-vs-engine DRLG divergence therefore manifests in live play as invisible walls blocking open doorways, stairs, or boss rooms.

### 3.2 `drlg_snapshot` JSONL v1 Schema & Parity CLI `[FORK]`

Both `d2-server/crates/d2-server-drlg/examples/drlg_snapshot.rs` and `d2r-engine/crates/d2r-map/examples/drlg_snapshot.rs` emit canonical JSONL v1 records per `(level, seed, diff)`:
- `status` (`ok` / error reason), `rect`, `drlg_type`
- `rooms` multiset: `(x, y, w, h, preset_def, ds1, variant, flags)`
- `warps` multiset: `(x, y, dest)`
- `collision_fnv1a64`: FNV-1a 64-bit hash of the walkable/collision grid

**Run BOTH the mod sweep AND a vanilla reference sweep** so pre-existing `[UPSTREAM]` divergences are separated cleanly from mod DS1/DT1/preset bugs:

```sh
# 1. Mod sweep (64 seeds x 3 difficulties across all 138 levels)
python3 drlg_parity.py \
  --server-bin /path/to/server/drlg_snapshot \
  --engine-bin /path/to/engine/drlg_snapshot \
  --data-profile d2r34-extended \
  --mods-dir /path/to/mod-pkg \
  --levels all --seeds 1..64 --diffs 0..2

# 2. Mandatory vanilla reference sweep (8 seeds x 3 difficulties)
python3 drlg_parity.py \
  --server-bin /path/to/server/drlg_snapshot \
  --engine-bin /path/to/engine/drlg_snapshot \
  --data-profile d2r34-vanilla \
  --levels all --seeds 1..8 --diffs 0..2
```

> **NEVER start `--seeds` at `0` (F22):** `d2r-map` rejects seed `0` with `ZeroSeed`. Always use `--seeds 1..64` (mod) and `--seeds 1..8` (vanilla reference).

### 3.3 Concrete DRLG Parity Fixes & Baseline Limits

| Finding | Scope | Symptom | Root Cause & Exact Fix |
|---|---|---|---|
| **F16 (`DS1EDIT_*` + server overlay mount)** | `[UPSTREAM]` engine + `[FORK]` harness | 23 remade levels failed across 4,347 tuples (`missing archive member` / `DS1EDIT_WRKSPC...`). | (1) Server `drlg_snapshot` mounted mod dir only as text overrides instead of calling `init_server_mods`; (2) 24 DS1Edit-authored `.ds1` headers listed fake editor markers (`DS1EDIT_WRKSPC_*`, `DS1EDIT_VERSION`, `DS1EDIT_SAVE_COUNT`). Unified both walkers in `d2r-map/src/ds1.rs` skipping ASCII case-insensitive `DS1EDIT_*` entries -> **`4,743 -> 0` errors**. |
| **F17 (`Dt1Mask` preset libraries)** | `[FORK]` (upstreamable) | 12 remade DS1 levels had blocked collision on every seed. | Engine `piece_collision` loaded DT1s only from the DS1 header list, whereas `d2-server-drlg` resolves `lvltypes.txt` x `lvlprest.Dt1Mask`. `CollisionTables::preset_libs` appends missing `Dt1Mask` libraries. |
| **F18 (Single-room maze warp union)** | `[PR OPEN]` `d2r-engine#2` | Remade levels 35, 36 (and 47, 92) dropped stair warps on engine. | For single-room maze instances (1 room over the whole DS1), `d2r-map` `warps.rs` (`scanned_bits`) checked only cell `(0, 0)`, dropping stair cells at tile `x >= 8` or `y >= 8`. Fixed to union all scanned warp cells. |
| **F19 (Room flags `0x80000` / `0x800000`)** | `[FORK]` harness | 39 levels differed only in room flags. | Wired `PrestRow.outdoors` (`0x80000`) and `PrestRow.populate == 0` (`0x800000`) into engine `drlg_snapshot`. |
| **Levels 7, 17, 107, 133 non-collision desyncs** | `[FORK]` (`d2-server` + `d2r-engine`) | 100%-seed road/gate/warp/chest divergence in both mod & vanilla (`F21`). | **Lvl 7 (Tamoe Highland):** `d2-server-drlg` `exit_links.rs` omitted Monastery Gate (`0x1a`) orth exit `[tx+27, ty+13, kind: 1]`. **Lvl 17 (Burial Grounds):** `wild.rs` wrote `0x30400` (`Bord*o.ds1`) instead of `0x40400` (`Bord*oe.ds1`). **Lvl 107 (RoF):** `act45.rs` ORed `open_vis_flags` (`0x10 << i`) into `base_flags` for all rooms instead of 3-room special case. **Lvl 133 (Matron's Den):** `d2r-map` `maze.rs` added `133` to `19 \| 133 => m.special_place(CRYPT, CRYPT_CHEST)?`. Result: **`121,402 -> 0` non-collision diffs**. |
| **Level 125 (Toraja) `PickTile` DT1 parity** | `[FORK]` `d2r-engine` | 1,150 falsely blocked wall/doorway sub-tiles across 321 records. | `d2r-map` `collision.rs` used DS1 header order and forward scan without candidate caps/rarity. Fixed to use `room_dt1_list(level_type, def)`, iterate DT1 tiles in **reverse order**, cap at **`MAX_CANDIDATES = 40`**, apply exact DT1 rarity rules (`total == 0 -> choices[0]`, `total > 0 -> filter rarity > 0`), and sum rarities via checked nonnegative `try_fold` (preventing wrapping `i32` overflow / negative rarities). Walkable diff dropped **-91.6%** (`+1,150 -> +97`). |
| **F20 (Static variant collision gate)** | `[UPSTREAM]` baseline | Small collision-only hash diffs (`<= 1.286%` main-comp shrink) on multi-variant tiles. | Engine's static collision gate keeps ambiguous multi-candidate variant tiles `unknown` while server picks a seeded variant. Tracked as benign **only when** BFS reachability confirms 0 severed warps/doorways. |

### 3.4 8-Neighbor SMALL-Footprint BFS Warp/Doorway Reachability Audit

Collision hash diffs alone do not tell you whether a map is playable or soft-locked. After running `drlg_parity.py`, run a **SMALL-footprint BFS reachability audit** across all remade levels verifying that every warp and doorway remains connected on the engine collision grid:

- **Use 8-neighbor BFS, never 4-neighbor BFS:** 45-degree diagonal staircases (such as Level 107 River of Flame) connect diagonally; 4-neighbor BFS produces false-positive unreachable-warp alarms.
- **Re-run from scratch:** Always re-run `drlg_parity.py` + the BFS reachability probe whenever `d2-server-drlg` or `d2r-map` changes rather than trusting earlier summary notes (Median XL 2012 Sweep 2 re-running from scratch caught 24 remade levels and Level 125's 1,150 blocked doorway sub-tiles that earlier bookkeeping had marked green).
