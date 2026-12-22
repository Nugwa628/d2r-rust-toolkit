"""Validate a 5andr0 Rust-stack mod's ``mod.toml`` manifest against ``d2-mod`` ``ModManifest`` rules.

Checks:
  * Required ``id`` (ASCII ``[A-Za-z0-9._-]+``) and ``name``, valid SemVer 2.0.0 ``version`` / ``min_version``
  * Valid ``side`` (``both`` | ``client`` | ``server``), ``data_profile`` (+ aliases), ``game_rules`` (+ aliases)
  * Valid ``capabilities`` subset of ``{hud, panel, world_read, input, debug, telemetry}``
  * Safe relative paths in ``[[asset_overlays]]``, Wasm modules, loot filters, and reference panels
  * Non-empty ``[[keybinds]]`` ``default`` / ``secondary_default``
  * Warnings for unknown top-level keys (serde ignores them silently) and deprecated ``author`` vs ``authors``
  * Warnings for the server double opt-in trap on the 7 FORK server builtins when ``[config.<name>] enabled = true``
    is missing, and for ``stash-tabs`` enabled alongside ``bankexpansionlayouthd.json``
  * Notes on client-only ``mods-state.json`` for server-relevant manifests
  * UPSTREAM vs FORK feature requirement classification

Python 3.11+ stdlib ``tomllib`` (with ``tomli`` fallback or clear error on <3.11).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
# SemVer 2.0.0 (major.minor.patch[-prerelease][+build])
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)

VALID_SIDES = frozenset({"both", "client", "server"})
VALID_CAPABILITIES = frozenset({"hud", "panel", "world_read", "input", "debug", "telemetry"})
DATA_PROFILE_ALIASES: dict[str, str] = {
    "legacy-114d": "legacy-114d",
    "114d": "legacy-114d",
    "1.14d": "legacy-114d",
    "d2r34-vanilla": "d2r34-vanilla",
    "d2r34": "d2r34-vanilla",
    "d2r-3.4": "d2r34-vanilla",
    "d2r34-extended": "d2r34-extended",
    "d2r-3.4-extended": "d2r34-extended",
    "extended": "d2r34-extended",
}
GAME_RULES_ALIASES: dict[str, str] = {
    "legacy-114d": "legacy-114d",
    "114d": "legacy-114d",
    "1.14d": "legacy-114d",
    "d2r34": "d2r34",
    "d2r-3.4": "d2r34",
    "classic-113c": "classic-113c",
    "classic-113c-extended": "classic-113c",
    "113c": "classic-113c",
    "1.13c": "classic-113c",
}
TABLE_PATCH_OPS = frozenset({"set", "add", "mul", "append", "remove_row", "insert_row"})
JSON_PATCH_OPS = frozenset({"set", "merge", "remove", "append"})
LOOT_FILTER_FORMATS = frozenset({"advanced", "bh"})

# All 7 FORK server builtins that require [config.<name>] enabled = true (double opt-in)
FORK_SERVER_BUILTINS = frozenset(
    {
        "player-pages",
        "stash-tabs",
        "stash-send",
        "belt-refill",
        "vendor-refresh",
        "combat-telemetry",
        "dev-menu",
    }
)
UPSTREAM_BUILTINS = frozenset({"ragdoll-physics"})

UPSTREAM_TOP_KEYS = frozenset(
    {
        "id",
        "name",
        "version",
        "min_version",
        "required",
        "client_only",
        "side",
        "description",
        "load_order",
        "enabled",
        "dependencies",
        "conflicts",
        "wasm_module",
        "builtin_plugin",
        "data_patches",
        "raw_overrides",
        "shader_overrides",
        "localization_overrides",
        "hooks",
    }
)
FORK_TOP_KEYS = frozenset(
    {
        "data_profile",
        "game_rules",
        "asset_overlays",
        "wasm_client_module",
        "wasm_server_module",
        "config",
        "license",
        "authors",
        "source_url",
        "credits",
        "keybinds",
        "loot_filters",
        "reference_panels",
        "capabilities",
    }
)
KNOWN_TOP_KEYS = UPSTREAM_TOP_KEYS | FORK_TOP_KEYS
SERVER_RAW_EXTS = (".txt", ".bin", ".ds1", ".dt1")


@dataclass
class ManifestReport:
    path: str = "<memory>"
    mod_id: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    upstream_features: list[str] = field(default_factory=list)
    fork_features: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def target_stack(self) -> str:
        return "FORK" if self.fork_features else "UPSTREAM"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "mod_id": self.mod_id,
            "ok": self.ok,
            "target_stack": self.target_stack,
            "upstream_features": sorted(set(self.upstream_features)),
            "fork_features": sorted(set(self.fork_features)),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "notes": list(self.notes),
        }

    def to_text(self) -> str:
        d = self.to_dict()
        status = "OK" if d["ok"] else "FAILED"
        lines = [
            f"manifest {d['path']} ({d['mod_id'] or '?'}): {status} "
            f"[target: {d['target_stack']}] "
            f"(errors={len(d['errors'])}, warnings={len(d['warnings'])}, notes={len(d['notes'])})"
        ]
        if d["upstream_features"]:
            lines.append("  [UPSTREAM] features: " + ", ".join(d["upstream_features"]))
        if d["fork_features"]:
            lines.append("  [FORK] features: " + ", ".join(d["fork_features"]))
        for err in d["errors"]:
            lines.append(f"  ERROR: {err}")
        for warn in d["warnings"]:
            lines.append(f"  WARNING: {warn}")
        for note in d["notes"]:
            lines.append(f"  NOTE: {note}")
        return "\n".join(lines)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _parse_semver(value: str) -> tuple[int, int, int, str | None] | None:
    m = SEMVER_RE.fullmatch(value)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)


def _semver_gt(a: tuple[int, int, int, str | None], b: tuple[int, int, int, str | None]) -> bool:
    if a[:3] != b[:3]:
        return a[:3] > b[:3]
    # Release (None) > prerelease
    if a[3] is None and b[3] is not None:
        return True
    if a[3] is not None and b[3] is None:
        return False
    return (a[3] or "") > (b[3] or "")


def _check_relative_path(value: Any, label: str, *, allow_empty: bool = False) -> str | None:
    if not isinstance(value, str):
        return f"{label} must be a string"
    if value == "":
        return None if allow_empty else f"{label} must not be empty"
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return f"{label} contains control characters: {value!r}"
    if value.startswith("/"):
        return f"{label} must be a relative path (no leading '/'): {value!r}"
    if "\\" in value:
        return f"{label} must use '/' separators (no '\\'): {value!r}"
    if ":" in value:
        return f"{label} must not contain ':': {value!r}"
    parts = PurePosixPath(value).parts
    if any(p in (".", "..") for p in parts):
        return f"{label} must not contain '.' or '..' components: {value!r}"
    return None


def _is_server_raw_path(vpath: str) -> bool:
    low = vpath.lower()
    return low.startswith("data/global/excel/") or low.endswith(SERVER_RAW_EXTS)


def _has_server_content(data: dict[str, Any]) -> bool:
    side = data.get("side", "both")
    client_only = data.get("client_only", False)
    if client_only is True or side == "client":
        return False
    if side == "server":
        return True
    if any(data.get(k) for k in ("data_profile", "game_rules", "asset_overlays", "wasm_module", "wasm_server_module", "builtin_plugin")):
        return True
    dp = data.get("data_patches")
    if isinstance(dp, dict) and dp.get("tables"):
        return True
    hooks = data.get("hooks")
    if isinstance(hooks, dict) and (hooks.get("c2s_opcodes") or hooks.get("s2c_opcodes")):
        return True
    raw = data.get("raw_overrides")
    if isinstance(raw, list) and any(
        isinstance(item, dict) and isinstance(item.get("virtual_path"), str) and _is_server_raw_path(item["virtual_path"])
        for item in raw
    ):
        return True
    return False


def _detect_bank_layout(data: dict[str, Any], mod_dir: Path | None) -> bool:
    # Check raw_overrides / data_patches.json references
    for item in data.get("raw_overrides", []) if isinstance(data.get("raw_overrides"), list) else []:
        if isinstance(item, dict):
            vp = str(item.get("virtual_path", "")).lower()
            if vp.endswith("bankexpansionlayouthd.json"):
                return True
    dp = data.get("data_patches")
    if isinstance(dp, dict) and isinstance(dp.get("json"), list):
        for item in dp["json"]:
            if isinstance(item, dict) and str(item.get("path", "")).lower().endswith("bankexpansionlayouthd.json"):
                return True
    if mod_dir is not None and mod_dir.is_dir():
        search_roots: list[Path] = [mod_dir]
        overlays = data.get("asset_overlays")
        if isinstance(overlays, list):
            for ov in overlays:
                if isinstance(ov, dict) and isinstance(ov.get("dir"), str):
                    if _check_relative_path(ov["dir"], "asset_overlays.dir") is None:
                        cand = mod_dir / ov["dir"]
                        if cand.is_dir():
                            search_roots.append(cand)
        for root in search_roots:
            for p in root.rglob("bankexpansionlayouthd.json"):
                if p.is_file():
                    return True
    return False


def parse_toml(text: str) -> dict[str, Any]:
    if tomllib is None:
        raise RuntimeError("Python 3.11+ (stdlib tomllib) is required to parse mod.toml")
    return tomllib.loads(text)


def check_manifest_dict(
    data: dict[str, Any],
    *,
    path: str = "<memory>",
    mod_dir: Path | None = None,
) -> ManifestReport:
    """Validate an already-parsed ``mod.toml`` dictionary."""
    rep = ManifestReport(path=path)

    # 1. Unknown top-level keys (serde does NOT use deny_unknown_fields)
    for key in sorted(data):
        if key not in KNOWN_TOP_KEYS:
            if key == "author":
                rep.warnings.append(
                    "top-level 'author' is ignored by d2-mod ModManifest (only scraped by d2r-client mods_ui.rs); "
                    "use 'authors = [...]' instead"
                )
            else:
                rep.warnings.append(
                    f"unknown top-level key {key!r} (d2-mod ModManifest ignores unknown serde fields silently)"
                )

    # 2. Required identity fields
    mod_id = data.get("id")
    if not isinstance(mod_id, str) or not mod_id:
        rep.errors.append("missing required string field 'id'")
    elif not PLUGIN_ID_RE.fullmatch(mod_id):
        rep.errors.append(f"invalid 'id' {mod_id!r}: must be non-empty ASCII [A-Za-z0-9._-]+")
    else:
        rep.mod_id = mod_id
        rep.upstream_features.append("core-manifest")

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        rep.errors.append("missing required non-empty string field 'name'")

    # 3. Versions (SemVer 2.0.0)
    version_raw = data.get("version", "0.1.0")
    parsed_ver = None
    if not isinstance(version_raw, str):
        rep.errors.append("'version' must be a SemVer 2.0.0 string")
    else:
        parsed_ver = _parse_semver(version_raw)
        if parsed_ver is None:
            rep.errors.append(f"invalid SemVer 'version': {version_raw!r}")

    if "min_version" in data:
        mv = data["min_version"]
        if not isinstance(mv, str):
            rep.errors.append("'min_version' must be a SemVer 2.0.0 string")
        else:
            parsed_mv = _parse_semver(mv)
            if parsed_mv is None:
                rep.errors.append(f"invalid SemVer 'min_version': {mv!r}")
            elif parsed_ver is not None and _semver_gt(parsed_mv, parsed_ver):
                rep.warnings.append(f"'min_version' ({mv}) is higher than 'version' ({version_raw})")

    # 4. Scalar core options
    for bkey in ("required", "client_only", "enabled"):
        if bkey in data and type(data[bkey]) is not bool:
            rep.errors.append(f"'{bkey}' must be a boolean")

    if "description" in data and not isinstance(data["description"], str):
        rep.errors.append("'description' must be a string")

    if "load_order" in data and not _is_int(data["load_order"]):
        rep.errors.append("'load_order' must be an integer")

    side = data.get("side", "both")
    if not isinstance(side, str) or side not in VALID_SIDES:
        rep.errors.append(f"invalid 'side' {side!r}: expected one of 'both', 'client', 'server'")

    if data.get("client_only") is True and side == "server":
        rep.errors.append("conflicting flags: client_only = true cannot be combined with side = 'server'")

    # 5. dependencies & conflicts
    deps_set: set[str] = set()
    conflicts_set: set[str] = set()
    for list_key, target_set in (("dependencies", deps_set), ("conflicts", conflicts_set)):
        if list_key not in data:
            continue
        val = data[list_key]
        if not isinstance(val, list):
            rep.errors.append(f"'{list_key}' must be an array of plugin IDs")
            continue
        for entry in val:
            if not isinstance(entry, str) or not PLUGIN_ID_RE.fullmatch(entry):
                rep.errors.append(f"invalid plugin ID in '{list_key}': {entry!r}")
            else:
                if entry in target_set:
                    rep.warnings.append(f"duplicate plugin ID {entry!r} in '{list_key}'")
                target_set.add(entry)
                if rep.mod_id and entry == rep.mod_id:
                    rep.warnings.append(f"mod lists its own id {entry!r} in '{list_key}'")
    overlap = sorted(deps_set & conflicts_set)
    if overlap:
        rep.errors.append(f"plugin IDs listed in both 'dependencies' and 'conflicts': {', '.join(overlap)}")

    # 6. FORK profile / ruleset fields
    if "data_profile" in data:
        rep.fork_features.append("data_profile")
        dp_val = data["data_profile"]
        if not isinstance(dp_val, str) or dp_val.lower() not in DATA_PROFILE_ALIASES:
            rep.errors.append(
                f"invalid 'data_profile' {dp_val!r}: expected legacy-114d, d2r34-vanilla, or d2r34-extended (or alias)"
            )
        if data.get("client_only") is True or side == "client":
            rep.warnings.append("'data_profile' is server-relevant but mod is marked client-only")

    if "game_rules" in data:
        rep.fork_features.append("game_rules")
        gr_val = data["game_rules"]
        if not isinstance(gr_val, str) or not PLUGIN_ID_RE.fullmatch(gr_val) or gr_val.lower() not in GAME_RULES_ALIASES:
            rep.errors.append(
                f"invalid 'game_rules' {gr_val!r}: expected legacy-114d, d2r34, or classic-113c (or alias)"
            )
        if data.get("client_only") is True or side == "client":
            rep.warnings.append("'game_rules' is server-relevant but mod is marked client-only")

    # 7. capabilities (FORK)
    if "capabilities" in data:
        rep.fork_features.append("capabilities")
        caps = data["capabilities"]
        if not isinstance(caps, list):
            rep.errors.append("'capabilities' must be an array of strings")
        else:
            seen_caps: set[str] = set()
            for cap in caps:
                if not isinstance(cap, str) or cap not in VALID_CAPABILITIES:
                    rep.errors.append(
                        f"invalid capability {cap!r}: expected subset of {sorted(VALID_CAPABILITIES)}"
                    )
                elif cap in seen_caps:
                    rep.warnings.append(f"duplicate capability {cap!r}")
                else:
                    seen_caps.add(cap)

    # 8. [[asset_overlays]] (FORK)
    if "asset_overlays" in data:
        rep.fork_features.append("asset_overlays")
        overlays = data["asset_overlays"]
        if not isinstance(overlays, list):
            rep.errors.append("'asset_overlays' must be an array of tables ([[asset_overlays]])")
        else:
            for idx, ov in enumerate(overlays):
                if not isinstance(ov, dict):
                    rep.errors.append(f"asset_overlays[{idx}] must be a table")
                    continue
                if "dir" not in ov:
                    rep.errors.append(f"asset_overlays[{idx}] missing required 'dir'")
                else:
                    if err := _check_relative_path(ov["dir"], f"asset_overlays[{idx}].dir"):
                        rep.errors.append(err)
                if "virtual_prefix" in ov:
                    if err := _check_relative_path(
                        ov["virtual_prefix"], f"asset_overlays[{idx}].virtual_prefix", allow_empty=True
                    ):
                        rep.errors.append(err)
                if "priority" in ov and not _is_int(ov["priority"]):
                    rep.errors.append(f"asset_overlays[{idx}].priority must be an integer")

    # 9. Wasm modules
    if "wasm_module" in data:
        rep.upstream_features.append("wasm_module")
        if err := _check_relative_path(data["wasm_module"], "wasm_module"):
            rep.errors.append(err)
    if "wasm_client_module" in data:
        rep.fork_features.append("wasm_client_module")
        if err := _check_relative_path(data["wasm_client_module"], "wasm_client_module"):
            rep.errors.append(err)
    if "wasm_server_module" in data:
        rep.fork_features.append("wasm_server_module")
        if err := _check_relative_path(data["wasm_server_module"], "wasm_server_module"):
            rep.errors.append(err)
        if data.get("client_only") is True or side == "client":
            rep.warnings.append("'wasm_server_module' is ignored when mod is client-only")

    # 10. builtin_plugin & server double opt-in trap
    if "builtin_plugin" in data:
        bp = data["builtin_plugin"]
        if not isinstance(bp, str) or not bp.strip():
            rep.errors.append("'builtin_plugin' must be a non-empty string")
        else:
            if bp in FORK_SERVER_BUILTINS:
                rep.fork_features.append(f"builtin_plugin:{bp}")
                cfg = data.get("config")
                section = cfg.get(bp) if isinstance(cfg, dict) else None
                enabled_cfg = section.get("enabled") if isinstance(section, dict) else None
                if enabled_cfg is not True:
                    extra_hint = (
                        " (for 'stash-tabs', enabled = false is expected when bankexpansionlayouthd.json handles tabs)"
                        if bp == "stash-tabs"
                        else ""
                    )
                    rep.warnings.append(
                        f"server builtin double opt-in: builtin_plugin = {bp!r} requires "
                        f"[config.{bp}] enabled = true or d2-server will leave it inactive{extra_hint}"
                    )
                if bp == "stash-tabs" and enabled_cfg is True:
                    if _detect_bank_layout(data, mod_dir):
                        rep.warnings.append(
                            "stash-tabs is enabled alongside bankexpansionlayouthd.json: "
                            "this duplicates native AdvancedStashSlotWidget tabs as generic grid tabs"
                        )
                    else:
                        rep.warnings.append(
                            "stash-tabs is enabled: ensure this mod does not also ship bankexpansionlayouthd.json "
                            "AdvancedStashSlotWidget tabs (or set [config.stash-tabs] enabled = false)"
                        )
            elif bp in UPSTREAM_BUILTINS:
                rep.upstream_features.append(f"builtin_plugin:{bp}")
            else:
                rep.upstream_features.append("builtin_plugin")
                rep.notes.append(f"builtin_plugin {bp!r} is not one of the 8 standard built-in plugins")

    # 11. [[keybinds]] (FORK)
    if "keybinds" in data:
        rep.fork_features.append("keybinds")
        kbs = data["keybinds"]
        if not isinstance(kbs, list):
            rep.errors.append("'keybinds' must be an array of tables ([[keybinds]])")
        else:
            seen_kb: set[str] = set()
            for idx, kb in enumerate(kbs):
                if not isinstance(kb, dict):
                    rep.errors.append(f"keybinds[{idx}] must be a table")
                    continue
                kb_id = kb.get("id")
                if not isinstance(kb_id, str) or not kb_id.strip():
                    rep.errors.append(f"keybinds[{idx}] missing required non-empty 'id'")
                else:
                    if kb_id in seen_kb:
                        rep.warnings.append(f"duplicate keybind id {kb_id!r}")
                    seen_kb.add(kb_id)
                if not isinstance(kb.get("label"), str) or not kb["label"].strip():
                    rep.errors.append(f"keybinds[{idx}] missing required non-empty 'label'")
                for field_name in ("default", "secondary_default"):
                    if field_name in kb:
                        val = kb[field_name]
                        if not isinstance(val, str) or not val.strip():
                            rep.errors.append(
                                f"keybinds[{idx}].{field_name} must be a non-empty, non-whitespace string"
                            )

    # 12. Tier 1 UPSTREAM patches / overrides / hooks
    if "data_patches" in data:
        dp = data["data_patches"]
        if not isinstance(dp, dict):
            rep.errors.append("'data_patches' must be a table")
        else:
            if "tables" in dp:
                rep.upstream_features.append("data_patches.tables")
                if not isinstance(dp["tables"], list):
                    rep.errors.append("'data_patches.tables' must be an array of tables")
                else:
                    for idx, p in enumerate(dp["tables"]):
                        if not isinstance(p, dict):
                            rep.errors.append(f"data_patches.tables[{idx}] must be a table")
                            continue
                        if not isinstance(p.get("table"), str) or not p["table"].strip():
                            rep.errors.append(f"data_patches.tables[{idx}] missing required 'table'")
                        op = p.get("op")
                        if not isinstance(op, str) or op not in TABLE_PATCH_OPS:
                            rep.errors.append(
                                f"data_patches.tables[{idx}].op {op!r} invalid; expected one of {sorted(TABLE_PATCH_OPS)}"
                            )
            if "json" in dp:
                rep.upstream_features.append("data_patches.json")
                if not isinstance(dp["json"], list):
                    rep.errors.append("'data_patches.json' must be an array of tables")
                else:
                    for idx, p in enumerate(dp["json"]):
                        if not isinstance(p, dict):
                            rep.errors.append(f"data_patches.json[{idx}] must be a table")
                            continue
                        if not isinstance(p.get("path"), str) or not p["path"].strip():
                            rep.errors.append(f"data_patches.json[{idx}] missing required 'path'")
                        op = p.get("op")
                        if not isinstance(op, str) or op not in JSON_PATCH_OPS:
                            rep.errors.append(
                                f"data_patches.json[{idx}].op {op!r} invalid; expected one of {sorted(JSON_PATCH_OPS)}"
                            )

    if "raw_overrides" in data:
        rep.upstream_features.append("raw_overrides")
        raw = data["raw_overrides"]
        if not isinstance(raw, list):
            rep.errors.append("'raw_overrides' must be an array of tables")
        else:
            for idx, item in enumerate(raw):
                if not isinstance(item, dict):
                    rep.errors.append(f"raw_overrides[{idx}] must be a table")
                    continue
                for fld in ("virtual_path", "file_path"):
                    if fld not in item:
                        rep.errors.append(f"raw_overrides[{idx}] missing required '{fld}'")
                    elif err := _check_relative_path(item[fld], f"raw_overrides[{idx}].{fld}"):
                        rep.errors.append(err)
                if "priority" in item and not _is_int(item["priority"]):
                    rep.errors.append(f"raw_overrides[{idx}].priority must be an integer")

    if "shader_overrides" in data:
        rep.upstream_features.append("shader_overrides")
        sh = data["shader_overrides"]
        if not isinstance(sh, list):
            rep.errors.append("'shader_overrides' must be an array of tables")
        else:
            for idx, item in enumerate(sh):
                if not isinstance(item, dict):
                    rep.errors.append(f"shader_overrides[{idx}] must be a table")
                    continue
                if not isinstance(item.get("slot"), str) or not item["slot"].strip():
                    rep.errors.append(f"shader_overrides[{idx}] missing required 'slot'")
                if "wgsl_path" not in item and "wgsl" not in item:
                    rep.errors.append(f"shader_overrides[{idx}] must provide 'wgsl_path' or 'wgsl'")
                if "wgsl_path" in item:
                    if err := _check_relative_path(item["wgsl_path"], f"shader_overrides[{idx}].wgsl_path"):
                        rep.errors.append(err)

    if "localization_overrides" in data:
        rep.upstream_features.append("localization_overrides")
        loc = data["localization_overrides"]
        if not isinstance(loc, list):
            rep.errors.append("'localization_overrides' must be an array of tables")
        else:
            for idx, item in enumerate(loc):
                if not isinstance(item, dict):
                    rep.errors.append(f"localization_overrides[{idx}] must be a table")
                    continue
                if not isinstance(item.get("key"), str) or not item["key"].strip():
                    rep.errors.append(f"localization_overrides[{idx}] missing required 'key'")
                if not isinstance(item.get("text"), str):
                    rep.errors.append(f"localization_overrides[{idx}] missing required string 'text'")

    if "hooks" in data:
        rep.upstream_features.append("hooks")
        hooks = data["hooks"]
        if not isinstance(hooks, dict):
            rep.errors.append("'hooks' must be a table")
        else:
            for hk in ("c2s_opcodes", "s2c_opcodes"):
                if hk in hooks:
                    ops = hooks[hk]
                    if not isinstance(ops, list) or any(not _is_int(x) or not (0 <= x <= 255) for x in ops):
                        rep.errors.append(f"'hooks.{hk}' must be an array of integers in 0..255")

    # 13. Remaining FORK tables/metadata
    if "config" in data:
        rep.fork_features.append("config")
        if not isinstance(data["config"], dict):
            rep.errors.append("'config' must be a table")

    for skey in ("license", "source_url"):
        if skey in data:
            rep.fork_features.append(skey)
            if not isinstance(data[skey], str) or not data[skey].strip():
                rep.errors.append(f"'{skey}' must be a non-empty string")

    if "authors" in data:
        rep.fork_features.append("authors")
        if not isinstance(data["authors"], list) or any(not isinstance(a, str) or not a.strip() for a in data["authors"]):
            rep.errors.append("'authors' must be an array of non-empty strings")

    if "credits" in data:
        rep.fork_features.append("credits")
        creds = data["credits"]
        if not isinstance(creds, list):
            rep.errors.append("'credits' must be an array of tables")
        else:
            for idx, c in enumerate(creds):
                if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip():
                    rep.errors.append(f"credits[{idx}] must be a table with a non-empty 'name'")

    if "loot_filters" in data:
        rep.fork_features.append("loot_filters")
        lfs = data["loot_filters"]
        if not isinstance(lfs, list):
            rep.errors.append("'loot_filters' must be an array of tables")
        else:
            for idx, lf in enumerate(lfs):
                if not isinstance(lf, dict):
                    rep.errors.append(f"loot_filters[{idx}] must be a table")
                    continue
                fmt = lf.get("format")
                if not isinstance(fmt, str) or fmt not in LOOT_FILTER_FORMATS:
                    rep.errors.append(f"loot_filters[{idx}].format {fmt!r} invalid; expected 'advanced' or 'bh'")
                if "path" not in lf:
                    rep.errors.append(f"loot_filters[{idx}] missing required 'path'")
                elif err := _check_relative_path(lf["path"], f"loot_filters[{idx}].path"):
                    rep.errors.append(err)

    if "reference_panels" in data:
        rep.fork_features.append("reference_panels")
        rps = data["reference_panels"]
        if not isinstance(rps, list):
            rep.errors.append("'reference_panels' must be an array of tables")
        else:
            for idx, rp in enumerate(rps):
                if not isinstance(rp, dict):
                    rep.errors.append(f"reference_panels[{idx}] must be a table")
                    continue
                for req in ("id", "title"):
                    if not isinstance(rp.get(req), str) or not rp[req].strip():
                        rep.errors.append(f"reference_panels[{idx}] missing required non-empty '{req}'")
                if "file" not in rp:
                    rep.errors.append(f"reference_panels[{idx}] missing required 'file'")
                elif err := _check_relative_path(rp["file"], f"reference_panels[{idx}].file"):
                    rep.errors.append(err)

    # 14. mods-state.json client-only note for server-relevant manifests
    if _has_server_content(data):
        rep.notes.append(
            "mods-state.json is client-only: d2-server ignores mods-state.json and relies exclusively on "
            "mod.toml's 'enabled' and 'load_order'"
        )

    rep.upstream_features = sorted(set(rep.upstream_features))
    rep.fork_features = sorted(set(rep.fork_features))
    return rep


def check_manifest_file(path: Path | str) -> ManifestReport:
    """Load and validate a ``mod.toml`` file (or a mod directory containing ``mod.toml``)."""
    p = Path(path)
    if p.is_dir():
        p = p / "mod.toml"
    text = p.read_text(encoding="utf-8")
    data = parse_toml(text)
    return check_manifest_dict(data, path=str(p), mod_dir=p.parent)


def _configure_parser(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("manifest", type=Path, help="path to mod.toml or a mod directory containing mod.toml")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failure (exit 1)")


def add_parser(sub) -> None:
    ap = sub.add_parser("check-manifest", help="validate a Rust-stack mod.toml manifest")
    _configure_parser(ap)


def run(args: argparse.Namespace) -> int:
    try:
        rep = check_manifest_file(args.manifest)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"check-manifest: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(rep.to_dict(), indent=2))
    else:
        print(rep.to_text())
    if rep.errors or (args.strict and rep.warnings):
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m rustkit.check_manifest", description=__doc__.split("\n\n")[0])
    _configure_parser(ap)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
