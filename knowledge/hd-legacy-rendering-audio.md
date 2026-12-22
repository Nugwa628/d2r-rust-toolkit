# HD Rendering, Legacy 2D, Audio, and Shader Caches

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Baseline: 2026-12-22
> Covers: `d2r-assets`, `d2r-render-*`, `d2r-particles`, `d2r-audio`, `d2r-legacy`, `d2r-shader-client`, and `dxbc-shader-translator`.

## 1. HD 3D Table-to-Screen Pipeline

| Stage | Tables / Virtual Paths | Key Crates & Entrypoints | Scope |
| --- | --- | --- | --- |
| **VFS & Overlays** | `data/...` via CASC + `[[asset_overlays]]` | `d2r-assets/src/gamefiles.rs` (`read`, `read_base`, `mount_overlays`); `prepared.rs` | Base `[UPSTREAM]`; `read_base` & overlay mounting `[FORK]` |
| **Monsters / NPCs** | `monstats.txt`, `monstats2.txt`, `data/hd/character/monsters.json` -> `{enemy,npc}/<token>.json` -> `.model`/`.skeleton`/`.animations` | `d2r-assets/src/monster_catalog.rs`; `d2r-render-actor/src/{map_actor,map_gpuskin}.rs`; `d2r-render-skills/src/map_cows/{mod,state_bindings,ambient_fx}.rs`, `map_cold.rs` | Base `[UPSTREAM]`; `state_bindings`, `ambient_fx`, key-8 `VariantTransformTable`, `DaIdentity`/B-spline deg 0/1/3 `[FORK]` |
| **Items** | `weapons/armor/misc/uniqueitems/setitems.txt`, `data/hd/items/{items,uniques,sets}.json` | `d2r-assets/src/item_catalog.rs`; `d2r-render-actor/src/{equip_actor,equipment_layer}.rs`; `d2r-render-skills/src/weaponcast.rs` | Base `[UPSTREAM]`; normalized quality keys & base-HD fallback `[FORK]` |
| **Skills & Missiles** | `skills.txt`, `missiles.txt`, `data/hd/missiles/missiles.json` -> `<name>.json` | `d2r-assets/src/skill_identity.rs`; `d2r-render-skills/src/map_particles/{cast,castapi,entity_vfx,generic/*,castapi/modelmissile,castapi/monfx}.rs` | Retail presenters `[UPSTREAM]`; `skill_identity`, `generic/*`, `entity_vfx`, `modelmissile`, generic `monfx` `[FORK]` |
| **Overlays** | `overlays.txt`, `data/hd/overlays/<folder>/<name>.json` | `d2r-render-skills/src/map_particles/entity_vfx.rs` (`overlay_norm_key`); `d2r-render/src/world_host/client/overlay_effects.rs` | Base `[UPSTREAM]`; digit-split fallback & multi-VFX `[FORK]` |
| **Particles (PVM)** | `.particles` / `.pkb` bytecode, `.texture`, `.model` | `d2r-particles/src/pvm/*`; `d2r-render-skills/src/map_particles/{native_particles,particle_gpu,batch,ribbon_batch}.rs` | Base `[UPSTREAM]`; `owner_scale`, `view.axisSide`, `Error::UnportedProgram` skip, `pair_keep`, ribbon batching `[FORK]` |
| **Decals & Lights** | Shared Grid26 `t4`/`t5`/`t8` (`MAX_POINTS=128`, `MAX_SPOTS=32`, 48 B `GeometryLight`, 64 B unit light) | `d2r-render/src/world_host/{decals,camp}.rs` (`DecalGridCache`); `d2r-render-map/src/{map_lights,spot_lights,player_light}.rs` | Base `[UPSTREAM]`; `DecalGridCache` diff, 128-light camp budget, conservative spot tile-binning `[FORK]` |
| **Terrain & Presets** | `levels/lvltypes/lvlprest.txt`, `.ds1`, `.dt1`, biome/preset JSONs | `d2r-map` (`MapPlan`); `d2r-render-map/src/*`; `d2r-render-scene/src/*` | Base `[UPSTREAM]`; floorless `0.0` height fallback, static model bank dedup, `Dt1Mask` fallback `[FORK]` |

## 2. Data-Only Capabilities vs Engine Rust Code

### What Works Data-Only (`[FORK]`; most fail or mis-fire `[UPSTREAM]`)

1. **Skill identity gate (`d2r-assets/src/skill_identity.rs`):** Compares 15 `skills.txt` columns (`skill`, `srvdofunc`, `cltdofunc`, `srvstfunc`, `cltstfunc`, `srvmissile*`, `cltmissile*`, `anim`) and 4 `missiles.txt` columns (`pSrvDoFunc`, `pCltDoFunc`, `pSrvHitFunc`, `pCltHitFunc`) of the active overlay against `GameFiles::read_base`. Repurposed skill IDs fail `skill_identity::retail(id)` so hardcoded retail presenters never hijack mod skills.
2. **Generic data-driven skill/missile presenter (`d2r-render-skills/src/map_particles/generic/`):** Dispatches non-retail skills by `skills.txt`/`missiles.txt` functions across `create`, `lob`, `cltdo_a`, `cltdo_b`, `missdo`, `missdo_tail`, and `misshit` families with `PlanGuard` (`MAX_PLAN_DEPTH = 8`), formula nesting cap (`MAX_EXPR_DEPTH = 64`), multi-program + uniform entity scale (`entity_vfx.rs` + `owner_scale`), zero-program invisible carriers (`null.json` chains), player model-only missiles (`castapi/modelmissile.rs`), and `auralencalc` evaluation (`[PR OPEN]` `d2r-engine#14`).
3. **Custom 3D monsters, stand-ins, palettes & ambient FX:**
   - `state_bindings.rs` reads `UnitRootComponent.state_machine_filename` / `StateMachineDefinitionComponent` to remap missing stand-in modes (`GetHit -> neutral`, `Run -> walk`) and searches adjacent skeleton directories.
   - `d2r-animation` supports `DaIdentity` curve dims and degree 0/1/2/3 B-splines for custom Granny2/M3D exports.
   - `VariantTransformTable` palettes apply via kind-level key-8 body + per-unit `root16`.
   - `ambient_fx.rs` derives `ObjectEffectDefinitionComponent` and `VfxDefinitionComponent` automatically from monster entity JSONs (no hardcoded `ACTOR_AMBIENT_FX` table needed). `monfx.rs` loads `SpawnObjectEffect` for any monster timeline (`[PR OPEN]` `d2r-engine#11`).
   - Floorless/model-only maps fall back to `0.0` unit ground height when `Floorless::Resident` has zero floor fields (`[PR OPEN]` `d2r-engine#12`).
4. **Overlay normalization (`overlay_norm_key`):** Digit-split fallback (e.g. `suncast2.json` <-> `suncast_2.json`) plus multi-VFX loading.
5. **Unported `.particles` safety (`[PR OPEN]` `d2r-engine#26`):** Programs returning `Error::UnportedProgram` are omitted from `NativeSet` and memoized in `unported: BTreeSet<String>` (with `if n == 0 { continue; }` zero-frame guard) instead of aborting scene/stage open.

### What Still Requires Engine Rust Code

- Any `srvdofunc`, `cltdofunc`, `pCltDoFunc`, or `pCltHitFunc` ID not registered in `generic/*.rs`.
- Unported PopcornFX PVM host functions inside custom `.particles` bytecode (in the Median XL 2012 census, 459/584 packed cleanly after adding `new_host`/`view.axisSide`, while **125 unported programs** remain skipped safely via `Error::UnportedProgram`).
- Entity JSONs with non-uniform scale or non-identity orientation (explicitly rejected by `entity_vfx.rs`).
- Retail-only context mesh overrides for ambient FX (`CONTEXT_OVERRIDE_ENTITIES` currently lists only `tyrael2.json` and `malachai.json`).

## 3. HD Sprites (`SpA1`), Item Icons, and Stash UI Art

- **`SpA1` format (`d2r-assets/src/sprite.rs`, `[UPSTREAM]`):** 40-byte little-endian header: `<u32 'SpA1' (0x3141_7053), u16 version, u16 frame_width, u32 strip_width, u32 height, u32 0, u32 frames, u32 0, u32 0, u32 data_bytes, u32 4>`.
  - `version`: **`31`** = uncompressed RGBA8, `57`/`58` = BC1, `61`/`62` = BC3. Frames sit side-by-side at `stride = strip_width / frames`.
  - `.lowend.sprite` is a half-resolution sibling (`max(1, w/2) x max(1, h/2)` Lanczos downscale).
- **Item icon paths (`d2r-assets/src/item_catalog.rs`, `[UPSTREAM]` + `[FORK]`):**
  - Classic: `data/global/items/<invfile>.dc6`.
  - HD: `data/hd/global/ui/items/<weapon|armor|misc>/<asset>.sprite` (and `.lowend.sprite`); `VarInvGfx` alternates append `graphic_index + 1` (e.g. `ring1..ring5`).
- **Unique/set normalization & base-HD fallback (`[FORK]` / `[PR OPEN]` `d2r-engine#13` + `d2r-client#9`):**
  - Lookup order: `hd_quality_key(index)` -> `hd_quality_key_flat(index)` -> if prefix matches `[A-Za-z0-9_-]+:`, `hd_quality_key(local)` -> `hd_quality_key_flat(local)` (trimmed/lowercased JSON keys).
  - If an identified unique/set row lacks a `uniques.json`/`sets.json` entry or its `.sprite` is missing from storage, falls back to the base item's HD chain (preserving `VarInvGfx` index). Stays `Art::Unresolved` only if `gfx_index` is undecoded or neither unique nor base HD `.sprite` exists.
- **Stash & inventory layouts (`d2r-ui/src/{stash_tabs,inventory_layout,inventory_tabs}.rs`, `[FORK]`):** Reads `bankexpansionlayouthd.json` (including embedded 10x8 cube), adding generic `NamedTab`, multi-page `SlotPage` + `SubPageSelector` + `OverlayBackdrop`, dynamic `GridDims`, and left-side extra inventory pages.

## 4. Audio (`d2r-audio`) `[UPSTREAM]` + `[FORK]`

- **Table chain (`d2r-audio/src/tables.rs`, `[UPSTREAM]`):** Reads Latin-1 TSVs via `GameFiles`: `data/global/excel/{sounds,skills,missiles,levels,soundenviron}.txt` + `data/hd/global/excel/soundchannels.json`. Searches HD (`data/hd/global/<sfx|music>/<file>`) before legacy (`data/global/...`), lowercased with `/`; `IsLocal=1` resolves under locale tree. Supports 2D/3D spatialization, Steam Audio DSP, voice stealing (`D2R_AUDIO_STEAL`), and device-free offline render (`D2R_AUDIO_OFFLINE=<hz>`).
- **Decoder constraints (`d2r-audio/src/decode.rs`, `[UPSTREAM]`):** Symphonia-backed, strictly allowing **FLAC (`fLaC`)** and **PCM RIFF/WAVE (`RIFF....WAVE`)** only (MP3 and unknown formats fail explicitly). Enforces mandatory SHA-256 verification, `256 MiB` input cap, `MAX_SAMPLES = 64 MiB`, `8–192 kHz`, `1–2` channels, and finite samples `|v| <= 16.0`.
- **Item sounds & lowercase item-code fix (`d2r-audio/src/items.rs`, `[FORK]` / `[PR OPEN]` `d2r-engine#25`):**
  - Default drop delay is `12` ticks at `25 Hz` (`0.48 s`): plays `item_flippy` immediately + delayed `dropsound`; pickup plays 2D `item_pickup`; right-click/belt plays `usesound` if `useable`.
  - `[UPSTREAM]` keyed `ItemTables::base` by exact table cell case while `ItemCatalog` folded lowercase, breaking mod codes containing uppercase/symbols (e.g. `"!@B"`). `[FORK]` folds both insert and lookup via `.to_ascii_lowercase()`.
  - `boss_death_followup` (`d2r-client`, `[FORK]`) keys by `monstats.txt` `Id` rather than brittle row numbers.

## 5. Legacy 2D Path (`d2r-legacy`)

### Decoders and GPU Lighting `[UPSTREAM]` + `[FORK]`

- **`palette.rs` `[UPSTREAM]`:** `pal.dat` (768 B, 256xBGR), `pal.pl2` (`0x6C327` = 443,175 B: 1,024 B RGBX base + 32 light levels + 3 alpha levels + additive/multiplicative/max/darken colormaps), `palshift.dat`.
- **`dc6.rs` `[UPSTREAM]` + `d2r-ui/src/dc6_sheet.rs` `[FORK]`:** Classic indexed RLE UI/overlay/missile sprites and heterogeneous multi-frame classic UI sheets.
- **`dcc.rs` `[UPSTREAM]` + `equal_cell` fix `[FORK]`:** Directional cell-compressed actor sprites. Fork fixes `equal_cell()` so cells whose `(w, h)` change across frames (when frame boxes cross 4 px boundaries) clear to transparent (`[0; 25]`) per Paul Siramy's DCC spec rather than leaking stale pixels from previous poses.
- **`cof.rs` & `anim_data.rs` `[UPSTREAM]`:** Composite layers, directions (`classic_dir_to_dcc`), weapon classes, draw effects, and `animdata.d2` frame count/speed.
- **`dt1.rs` `[UPSTREAM]` + `[FORK]`:** Isometric tile libraries. `[FORK]` (`[PR OPEN]` `d2r-engine#6`) skips hidden/blank/`KillEdge` DS1 tiles and matches W5 seed tiles by key; `[FORK]` (`[PR OPEN]` `d2r-engine#16`) precomputes opaque row spans per DT1 tile to eliminate per-pixel branching.
- **GPU radial lighting (`LEGACY_BLIT_WGSL`, `[FORK]` / `[PR OPEN]` `d2r-engine#16`):** Instead of `[UPSTREAM]` per-pixel CPU lighting, the CPU compositor writes an indexed `LegacyIndexedFrame` and uploads it + `pal.pl2` LUTs + dynamic `GpuLegacyLight` list to the GPU fragment shader (`LegacyGpuLighting`), cutting bare Legacy 16:9 CPU time by **~8–9.5x**.

### 16:9 Widescreen, Classic UI, and `G`-Key Hot-Swap `[FORK]`

- `LegacyResolution` (`640x480` or `800x600`) with `LegacyAspectMode`: `Pillarbox4x3` keeps 4:3; widescreen (`display.legacy_widescreen` / `D2R_LEGACY_ASPECT`) expands width up to `base_h * 16 / 9` (`1066x600` or `853x480`).
- Full classic DC6 UI across all 11 gameplay panels anchored with `data/global/ui/panel/800borderframe.dc6` stone chrome (`UiMode::Classic`; upstream `LegacyUiCoordinator` is opt-in via `D2R_LEGACY_UI_COORDINATOR=1` to avoid double-rendering).
- Pressing **`G`** hot-swaps HD 3D <-> Legacy 2D live.

### Legacy Attack Animations — **IN-PROGRESS / UNVERIFIED** `[FORK]`

Merged on fork (`LegacyHeroMode` expanded with `Attack`/`a1`, `Attack2`/`a2`, `Throw`/`th`, `Kick`/`kk`, `Special1..4`/`s1..s4`, `Cast`/`sc`; `LegacyAction` sharing `ModeTables` loaded independently of HD; FCR vs `attack_rate_pct.clamp(15, 175)`; 6 D2MOO `SQ` tables + 2 stand-in `A1` rows for D2R-only Cleave/Mirrored Blades), **with open blocking caveats:**
- **Missing-weapon check IN-PROGRESS / UNVERIFIED:** Offline contact sheets showed missing weapons in frames 10–16 of Amazon `a22ht` (Great Hunt), all frames of Paladin `a21hs` (Hammerstrike), and all frames of Necromancer `s11ht`/`a11ht` (Angel of Death), despite raw DCC frames containing pixels. Comparison of all 23,435 decoded DCCs against OpenDiablo2's reference decoder (body occlusion vs weapon-layer lookup vs `dcc.rs` `equal_cell` regression) is **in-progress**. Release push and upstream legacy PRs remain held.
- **Not yet verified in a live running game:** Only offline unit tests and PNG contact strips have run so far.
- **Shapeshift human-body gap:** Legacy 2D does not swap player tokens for Werewolf/Werebear (`wl`/`wb`), so shapeshifted Druids draw base human class modes in Legacy.
- **Attack-sequence rate note:** Classic D2 subtracts `30` from attack rate on attack-type sequences; `LegacyAction` matches HD's rate so both views agree.

## 6. Shaders, Out-of-Process Translation, and Multi-Tier Caches

### Named WGSL Slots vs DXBC Translation Boundary `[UPSTREAM]`

- `shader.resolve_wgsl` (`[[shader_overrides]]` in `mod.toml`, `d2r-render-core/src/wgsl_hooks.rs`) intercepts named WGSL shaders compiled through `shader_checks` (zero-cost `Cow::Borrowed` when no hooks registered).
- **Hard boundary:** Original D2R DXBC shaders translated to SPIR-V/WGSL are **never** intercepted by `shader.resolve_wgsl`.

### Out-of-Process `dxbc-shader-translator` and Persistent Worker Pool `[UPSTREAM]` + `[FORK]`

- `d2r-shader-client` invokes the separate sibling binary `dxbc-shader-translator` (`D2R_TRANSLATOR` or next to the client binary) over JSON RPC (`SCHEMA = "pretrans-rpc-v3"`) to keep GPL-3.0 Iridia code out of the AGPL engine.
- **`[FORK]` persistent worker pool (`[PR OPEN]` `d2r-engine#5`):** Keeps `dxbc-shader-translator serve` workers warm (`D2R_TRANSLATOR_WORKERS`, `D2R_TRANSLATOR_IDLE_SECS`; disable with `D2R_TRANSLATOR_SERVE=0`), cutting 7-zone spawns from **21–153 -> 2 workers**.

### Multi-Tier Caches (First-Run Generation)

1. **Disk shader cache (`D2R_TRANSLATED` / `D2R_SHADER_CACHE_DIR`, default `$XDG_CACHE_HOME/d2res/translated`) `[UPSTREAM]`:** `blobs/<sha256>`, append-only Zstd-5 `t-<16hex>/bundle.bin` + `bundle.idx` + `bundle.lock` (52 B sorted entries, torn-write recovery; `D2R_TRANSLATED_BUNDLE=0` for per-file `.res.json.zst`, `D2R_TRANSLATED_COMPRESS=0` uncompressed), plus `requests.log` warm-up list (`D2R_PRETRANS_WARM=0` off).
2. **256 MiB decoded shader RAM LRU (`[FORK]` / `[PR OPEN]` `d2r-engine#5`):** `D2R_SHADER_MEM_CACHE=0` off, `D2R_SHADER_MEM_CACHE_MB=<N>` (default `256`). Hits **88–97%** across zone hops, cutting disk bundle decode from `1.67–4.62 s -> 151.8 ms`.
3. **`pair_keep` particle shader-pair & GPU pipeline cache (`[FORK]` / `[PR OPEN]` `d2r-engine#10`):** Bounded 256-entry CPU LRU + 256-entry `DeviceScopedLru` (`D2R_PARTICLE_PAIRS_KEEP=0` off), keyed decoupled from positional index/container path with per-entry invalidation (never invalidating the whole cache when a shared bundle appends). Achieved **57/58** hits on Act IV Lava hops and cut 7-zone `catlap1177` wall time **37.9 s -> 4.2 s (9.0x)**.
4. **Other caches `[UPSTREAM]`:** `D2R_GAME_FILES` (64 MiB in-memory CASC LRU by default; `D2R_GAME_FILES_MIRROR=1` / `OFFLINE=1` for disk mirror), `D2R_PREPARED_DIR` (prepared mesh/texture/grass bundles; overlay keys hash content SHA-256 and `is_live()` stays `true` when overlays or asset hooks exist), and `D2R_SHADER_MODULE_MEMO` device WGSL memo.
