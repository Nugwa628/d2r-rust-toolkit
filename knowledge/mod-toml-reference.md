# `mod.toml` Reference and Resolution Semantics

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per field & rule | Baseline: 2026-12-22
> Source of truth: `d2-proto/crates/d2-mod/src/{data_patch.rs,hooks.rs,manager.rs}` and `d2-server/crates/d2-server-game/src/realm_proof.rs`.

## 1. Complete Code-Verified `ModManifest` Schema

`ModManifest` does **not** use `#[serde(deny_unknown_fields)]`: unknown keys are silently ignored by `d2-mod`. Every key below is verified against `d2-proto/crates/d2-mod/src/data_patch.rs`.

| Key / Table | Type & Default | Validation & Runtime Semantics | Scope |
| --- | --- | --- | --- |
| `id` | `String` (required) | Validated by `PluginId::new`: non-empty ASCII `[A-Za-z0-9._-]`. Used as wire `mod_id` and dependency key. | `[UPSTREAM]` |
| `name` | `String` (required) | Human-readable display name. | `[UPSTREAM]` |
| `version` | `String` (`"0.1.0"`) | Strict SemVer 2.0.0 parsed by `d2_gs::d2r_mods::SemVer`. | `[UPSTREAM]` |
| `min_version` | `Option<String>` (`None`) | Minimum peer version advertised in D2GS `0xE9 ModManifest`; defaults to `version`. | `[UPSTREAM]` |
| `required` | `bool` (`true`) | If `true`, server `0xE9` handshake rejects clients missing this mod or below `min_version`. | `[UPSTREAM]` |
| `client_only` | `bool` (`false`) | Skipped by `d2-server`. Effective check: `is_client_only() = client_only \|\| side == Client`. | `[UPSTREAM]` |
| `side` | `"both"` \| `"client"` \| `"server"` (`"both"`) | `ModSide`. Setting `"server"` forces `has_server_content() = true` even without tables/Wasm. | `[UPSTREAM]` |
| `description` | `String` (`""`) | UI description shown in Mods panel. | `[UPSTREAM]` |
| `load_order` | `i32` (`0`) | Lower loads earlier; higher loads later and wins overrides. | `[UPSTREAM]` |
| `enabled` | `bool` (`true`) | Default active state (overridden on client only by `mods-state.json`). | `[UPSTREAM]` |
| `dependencies` | `Vec<String>` (`[]`) | Each validated as `PluginId`; all must be enabled or batch fails with `MissingDependency`. | `[UPSTREAM]` |
| `conflicts` | `Vec<String>` (`[]`) | Each validated as `PluginId`; checked bidirectionally -> `Conflict`. | `[UPSTREAM]` |
| `data_profile` | `Option<DataProfile>` (`None`) | `"legacy-114d"` (`114d`, `1.14d`), `"d2r34-vanilla"` (`d2r34`, `d2r-3.4`), or `"d2r34-extended"` (`d2r-3.4-extended`, `extended`). Server-relevant; conflicting enabled mods fail startup even if CLI overrides. | `[FORK]` |
| `game_rules` | `Option<String>` (`None`) | Validated as `PluginId`, parsed by `d2-server` as `GameRules` (`legacy-114d`, `d2r34`, `classic-113c` / `classic-113c-extended`). Server-relevant. | `[FORK]` |
| `[[asset_overlays]]` | `Vec<{dir, virtual_prefix="", priority=0}>` | Loose VFS overlay root under mod dir. `dir` must be relative (no leading `/`, `..`, `:`, or control chars). Sorted by `(priority, mod_order, declaration_order)`; later wins. | `[FORK]` |
| `wasm_module` | `Option<String>` (`None`) | Relative `.wasm` path loaded on both sides unless overridden by `wasm_{client,server}_module`. | `[UPSTREAM]` |
| `wasm_client_module` | `Option<String>` (`None`) | Client-only `.wasm` (replaces `wasm_module` on client; ignored on server). | `[FORK]` |
| `wasm_server_module` | `Option<String>` (`None`) | Server-only `.wasm` (replaces `wasm_module` on server; ignored on client). | `[FORK]` |
| `builtin_plugin` | `Option<String>` (`None`) | Slug looked up in `BuiltinPluginRegistry`. | `[UPSTREAM]` |
| `[[data_patches.tables]]` | `Vec<TablePatch>` (`[]`) | Keyed `.txt` TSV edits: `table`, `key_column="code"`, `row_key=""`, `nth=1`, `column`, `op`, `value`, `number`, `cells`, `phase`, `priority`. | `[UPSTREAM]` |
| `[[data_patches.json]]` | `Vec<JsonPatch>` (`[]`) | Keyed JSON edits: `path`, `pointer` (RFC 6901) OR `match_key` + `match_field="Key"` + `field`, `op`, `value`, `phase`, `priority`. | `[UPSTREAM]` |
| `[[raw_overrides]]` | `Vec<{virtual_path, file_path, priority?}>` | Whole-file `asset.read_raw` (`Phase::Replace`). Server only loads `data/global/excel/`, `.txt`, `.bin`, `.ds1`, `.dt1`. | `[UPSTREAM]` |
| `[[shader_overrides]]` | `Vec<{slot, wgsl_path?, wgsl?, priority?}>` | `shader.resolve_wgsl` (`Phase::Replace`) for named WGSL slots only (never translated DXBC). | `[UPSTREAM]` |
| `[[localization_overrides]]` | `Vec<{key, locale?, text, priority?}>` | `localization.resolve` text override. | `[UPSTREAM]` |
| `[hooks]` | `{c2s_opcodes: Vec<u8>, s2c_opcodes: Vec<u8>}` | Declarative on-demand D2GS opcode subscriptions (`0x00..=0xFF`). | `[UPSTREAM]` |
| `[config]` | `ModConfig` (`BTreeMap<String, toml::Value>`) | Arbitrary nested TOML queried by dotted paths (e.g. `get_bool("stash-send.enabled")`). Required by fork server builtins. | `[FORK]` |
| `license` | `Option<String>` (`None`) | SPDX license expression (e.g. `"MIT"`). | `[FORK]` |
| `authors` | `Vec<String>` (`[]`) | Author list. **Not** `author` (see Section 2). | `[FORK]` |
| `source_url` | `Option<String>` (`None`) | Source repository URL. | `[FORK]` |
| `[[credits]]` | `Vec<{name, role?, license?, url?}>` | Third-party attribution rows rendered in credits/Mods UI. | `[FORK]` |
| `[[keybinds]]` | `Vec<{id, label, default?, secondary_default?}>` | Exposed under `Mods` in Controls; rejects empty or whitespace-only `default` / `secondary_default`. | `[FORK]` |
| `[[loot_filters]]` | `Vec<{format: "advanced"\|"bh", path}>` | Mod-bundled loot filter file relative to mod dir. | `[FORK]` |
| `[[reference_panels]]` | `Vec<{id, title, file, key?}>` | Static reference panel document (e.g. `wiki.tsv`) with optional toggle key. | `[FORK]` |
| `capabilities` | `Vec<String>` (`[]`) | Validated against `{"hud", "panel", "world_read", "input", "debug", "telemetry"}` (`CAP_*` bits `0..=5`); any unknown string fails manifest parse. | `[FORK]` |

## 2. `d2r-client/docs/modding.md` Drift Table

`d2r-client/docs/modding.md` reflects an older `[UPSTREAM]` snapshot and diverges from live code in five critical ways:

| Area | `d2r-client/docs/modding.md` Claim | Actual Code Reality |
| --- | --- | --- |
| **`author` vs `authors`** | Shows `author = "Sanctuary Forge"`. | `ModManifest` parses `authors: Vec<String>` and has **no** `author` field (`d2-mod` ignores `author`). Separately, `d2r-client/src/mods_ui.rs` runs a hand-rolled line scraper (`extract_toml_author`) looking specifically for top-level `author = "..."`! Populate `authors = [...]` for schema compliance. |
| **Missing 19 fields** | Omits 19 `ModManifest` keys. | Code parses `min_version`, `required`, `client_only`, `side`, `data_profile`, `game_rules`, `[[asset_overlays]]`, `wasm_client_module`, `wasm_server_module`, `[hooks]`, `[config]`, `license`, `authors`, `source_url`, `[[credits]]`, `[[keybinds]]`, `[[loot_filters]]`, `[[reference_panels]]`, `capabilities`. |
| **`WasmLimits` defaults** | `init_fuel = 10_000_000`, `fuel_per_call = 5_000_000`, `max_memory_bytes = 16 MiB`. | Those are `[UPSTREAM]` defaults. `[FORK]` sets `init_fuel = 100_000_000`, `fuel_per_call = 100_000_000`, `max_memory_bytes = 64 MiB`. |
| **Hook & hostcall counts** | Lists 12 client/engine hooks and 5 Wasm host imports. | Code has **17** client/engine hooks (+`hud.tick`, `ui.panel.event`, `input.action`, `input.pad`, `ui.subtitle`) + **5** server hooks, and **15** `d2r_host` imports (13 `[UPSTREAM]` + `host_info`, `read_mod_file` `[FORK]`). |
| **Trapped Wasm lifecycle** | Implies only the failing callback aborts. | On `[FORK]` (`[PR OPEN]` `d2-proto#1`), **any** guest trap (including `OutOfFuel`) calls `stop_after_trap()`, permanently retiring that instance and deregistering all its hooks until restart. |

## 3. Patch Operations, Phases, and Priority `[UPSTREAM]`

### Table Patch Ops (`[[data_patches.tables]]`)

- **Operations (`TablePatchOp`):** `set`, `add`, `mul`, `append`, `remove_row`, `insert_row`.
- **Conflict tracking (`PatchLog`):** Records cross-mod writes to the same cell as `Composed` (`add`, `mul`, `append`) vs `Override` (`set`), surfaced in the in-game Mods panel (`ModsPanelData::patch_overlaps`).
- **Row addressing:** Matches `key_column` (default `"code"`) == `row_key`; `nth` (1-based, default `1`) disambiguates duplicate keys.

### JSON Patch Ops (`[[data_patches.json]]`)

- **Operations (`JsonPatchOp`):** `set`, `merge`, `remove`, `append`.
- **Addressing modes:** Either RFC 6901 `pointer` (e.g. `"/components/0/scale"`) OR D2R array-of-objects matching via `match_key` + `match_field` (default `"Key"`) + `field`.

### Phases and Dispatch Ordering

- Hooks execute in strict tuple order: **`(Phase, priority, registration_seq)`**.
  - `Phase::Before` (`0`) -> `Phase::Replace` (`1`) -> `Phase::After` (`2`).
  - Table and JSON patches default to `Phase::Before` with `priority = manifest.load_order`.
  - `raw_overrides` and `shader_overrides` default to `Phase::Replace`.
- Any callback returning `HookFlow::Cancel` immediately halts remaining callbacks for that dispatch.

## 4. Discovery, Load Order, and Kahn Topological Sort `[UPSTREAM]`

1. **Discovery (`ModManager::discover_dir`):** Scans `<mods_root>/*/mod.toml` in sorted directory order.
2. **Validation (`enable_all`):**
   - Every `dependencies` entry must be in the wanted enabled set -> else `MissingDependency`.
   - Every `conflicts` entry is checked bidirectionally -> any overlap fails with `Conflict`.
3. **Topological sort:** Runs Kahn's algorithm backed by a `BTreeSet<(i32, PluginId)>` priority queue, breaking ties deterministically by `(load_order, id)`. Any remaining nodes with `indegree > 0` fail with `DependencyCycle`.
4. **Atomic batch rollback:** If any mod fails during activation, every mod already enabled in that batch is rolled back in reverse order. `disable_all` disables mods in reverse `active_order`.
5. **Intra-mod layer order:** Within a single mod, components register as `DataPatchPlugin` -> `WasmPlugin` -> `builtin_plugin`, and `on_disable` runs in reverse (`builtin_plugin` -> `WasmPlugin` -> `DataPatchPlugin`).

## 5. Side Filtering and the `mods-state.json` Caveat

### Side Filtering (`server_mode`) `[UPSTREAM]` + `[FORK]`

- **On `d2-server` (`server_mode = true`):** A mod is skipped if:
  1. `client_only == true` or `side == "client"`; OR
  2. `has_server_content()` is `false` (i.e. none of `side == "server"`, `data_profile`, `game_rules`, `asset_overlays`, `data_patches.tables`, `[hooks]`, `wasm_module`, `wasm_server_module`, `builtin_plugin`, or a server-eligible `raw_overrides` path under `data/global/excel/` or `.txt`/`.bin`/`.ds1`/`.dt1`); OR
  3. Its only active component is an unregistered client-side `builtin_plugin`.
- **On `d2r-client` (`server_mode = false`):** An unregistered non-client-only `builtin_plugin` is logged and tolerated rather than failing startup.

### Client-Only `mods-state.json` Caveat `[UPSTREAM]`

`d2r-client` persists user UI toggles and order overrides to `<mods_dir>/mods-state.json` (schema v1, written atomically via temp file + `sync_all` + rename):

```json
{"version": 1, "enabled": {"my-mod": true}, "load_order": {"my-mod": 10}}
```

> **TRAP:** `d2-server` **never reads `mods-state.json`**. Both embedded `serve-control` and dedicated `serve-realm` servers rely exclusively on `enabled` and `load_order` inside each mod's `mod.toml`. Toggling a mod off in the client Mods panel will NOT disable it on `d2-server` and can trigger a `0xEB ModReject` or manifest digest mismatch if the mod is `required = true`.

## 6. Canonical Mod Manifest Digest `[FORK]`

On multi-node QUIC realms (`--features quic`), `d2-server/crates/d2-server-game/src/realm_proof.rs` defines two paired digest functions:
- **`canonical_mod_manifest_digest` (server/gateway):** Deterministic SHA-256 over sorted `(mod_id, min_version)` pairs from enabled server/both mods. An empty set produces the canonical vanilla digest.
- **`canonical_mod_handshake_digest` (client):** Deterministic SHA-256 over sorted `(mod_id, version)` pairs from the client's `0xEA ModHandshake`.

`d2-gateway` auto-derives this digest from `--mods-dir` at startup (unless overridden by `--manifest-sha256`), embeds the 32-byte `mod_manifest_sha256` inside every Ed25519 `JoinTicket`, and `d2-server` rejects any join whose negotiated digest differs (`TicketReject::ManifestMismatch`). Every enabled `server`/`both` mod must match identically across gateway, nodes, and clients.

## 7. Minimal `mod.toml` Templates

### Tier 1 Keyed Table Patch `[UPSTREAM]`

```toml
id = "axe-boost"
name = "Axe Boost"
version = "1.0.0"

[[data_patches.tables]]
table = "weapons"
key_column = "code"
row_key = "hax"
column = "maxdam"
op = "set"
value = "77"
```

### Tier 1 Full Asset Overlay + Extended Profile `[FORK]`

```toml
id = "median-xl-2012"
name = "Median XL 2012"
version = "0.1.0"
data_profile = "d2r34-extended"
game_rules = "classic-113c"

[[asset_overlays]]
dir = "data"
virtual_prefix = "data"
priority = 0
```

### Tier 2 Client-Only Wasm Plugin `[FORK]`

```toml
id = "my-hud-qol"
name = "My HUD QoL"
version = "0.1.0"
side = "client"
client_only = true
wasm_client_module = "my_hud_qol.wasm"
capabilities = ["hud", "world_read"]
license = "MIT"
authors = ["Your Name"]
```
