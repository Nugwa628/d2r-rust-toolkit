"""Read-only triage scanner for D2RLoader mods targeting the 5andr0 D2R Rust stack.

MIT License — clean-room toolkit implementation for d2r-rust-toolkit.

Scans a D2RLoader mod folder (``<game>/mods/<Mod>/``, ``<Mod>.mpq/``, or ``data/``)
without launching D2R or disassembling DLLs, and reports:
  * Mod identity, D2RLoader metadata/config, and target D2R build
  * Excel ``.txt`` / ``.bin`` inventory and ``DataProfile::D2r34Extended`` triggers
    (``itemstatcost`` > 511 -> FORK extended, > 1022 -> HARD BLOCKER; ``experience`` MaxLvl > 99 / > 127;
    ``uniqueitems``/``setitems`` > 4095; ``magicprefix``/``magicsuffix`` > 2047; extended Huffman item codes)
  * ``skills.txt`` / ``missiles.txt`` custom function slots (``srvdofunc`` 172..190, ``srvstfunc`` 71..90,
    ``cltdofunc`` 110..129, ``pSrvHitFunc`` 61..70) and POISON 1.13c slots (109/64/82)
  * ``cubemain.txt`` ``op`` values outside supported ``1..14, 27, 28``
  * ``itemtypes.txt`` fixed D2R index alignment (``warl=67``, ``h2h=68``, ``pelt=73``, ``rune=75``,
    ``hpot=77``, ``scha=83``, ``mcha=84``, ``gem4=96``, ``csch=108``)
  * Namespaced string dirs, ``d2r:`` override counts, rune-letter ``No``/``On`` UI-key collisions,
    case-insensitive path collisions, symlinks, junk files, and ``DS1EDIT_*`` markers in ``.ds1`` headers
  * ``d2rloader/plugins/*.dll`` PE ``RCDATA`` ID 1001 ABI extraction + import/filename classification
  * Optional ``--saves-dir`` ``.d2s``/``.d2i`` header version discriminator scan + ``.d2rl`` sidecars
  * Recommended ``data_profile``, ``game_rules``, ``[UPSTREAM]`` vs ``[FORK]`` blockers, and port tier per feature
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .export import is_junk, normalize_virtual_path
from .tsv import Table

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

# ---------------------------------------------------------------- Constants (verified against Rust stack)

VANILLA_STAT_ROW_LIMIT = 511
EXTENDED_STAT_ROW_LIMIT = 1023
VANILLA_MAX_STAT_ID = 510
EXTENDED_MAX_STAT_ID = 1022
VANILLA_MAX_LEVEL = 99
EXTENDED_MAX_LEVEL = 127
VANILLA_STATES_MAX_114D = 255
D2R34_STATES_MAX = 512
VANILLA_UNIQUE_MAX = 4095
VANILLA_SET_MAX = 4095
VANILLA_AFFIX_MAX = 2047

# Extended Huffman escape characters (D2RLoader extended second prefix tree: !$&+-@^ and A-T)
EXTENDED_HUFFMAN_CHARS = frozenset("!$&+-@^ABCDEFGHIJKLMNOPQRST")
VANILLA_HUFFMAN_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789 ")

SUPPORTED_CUBE_OPS = frozenset(range(1, 15)) | {27, 28}

ITEMTYPES_EXPECTED_ALIGNMENT: dict[str, int] = {
    "warl": 67,
    "h2h": 68,
    "pelt": 73,
    "rune": 75,
    "hpot": 77,
    "scha": 83,
    "mcha": 84,
    "gem4": 96,
    "csch": 108,
}

# Save header version discriminators (bytes 4..8 LE in .d2s, or 4..8 / 8..12 in .d2i)
SAVE_VERSION_CLASSIC_114D = 96
SAVE_VERSION_D2R_MIN = 97
SAVE_VERSION_D2R_MAX = 105
SAVE_VERSION_D2RLOADER_EXTENDED = 0x4452_0005  # bytes: 05 00 'R' 'D'
SAVE_VERSION_RUST_EXTENDED = 0x5844_0069  # bytes: 69 00 'D' 'X'

# PE Resource constants for D2RLoader plugin ABI manifest (RCDATA ID 1001)
PE_RT_RCDATA = 10
D2RL_PLUGIN_MANIFEST_RESOURCE_ID = 1001

SPA1_MAGIC = b"SpA1"
SPA1_HEADER_SIZE = 40

# Known D2RLoader / third-party plugin classifications (case-insensitive substring patterns on stem)
KNOWN_PLUGINS: list[tuple[tuple[str, ...], dict[str, str]]] = [
    (
        ("auto-belt-refill", "auto_belt_refill", "belt-refill", "belt_refill"),
        {
            "category": "tier3-builtin",
            "tier": "Tier 3 Builtin [FORK]",
            "replacement": "belt-refill builtin (d2-server + d2r-client)",
            "provenance": "FORK",
            "license_note": "Clean-room AGPL-3.0 engine builtin; MIT mod.toml",
        },
    ),
    (
        ("vendor-stock-refresh", "vendor_stock_refresh", "vendor-refresh", "vendor_refresh"),
        {
            "category": "tier3-builtin",
            "tier": "Tier 3 Builtin [FORK]",
            "replacement": "vendor-refresh builtin (d2-server + d2r-client)",
            "provenance": "FORK",
            "license_note": "Clean-room AGPL-3.0 engine builtin; MIT mod.toml",
        },
    ),
    (
        ("invtabs", "charm-inv", "charminv", "aaa-player-page-host", "player-pages"),
        {
            "category": "tier3-builtin",
            "tier": "Tier 3 Builtin [FORK]",
            "replacement": "player-pages builtin (page_id=6, 16x16, requires d2r34-extended)",
            "provenance": "FORK",
            "license_note": "Clean-room AGPL-3.0 engine builtin; MIT mod.toml (supersedes closed-source CharmInv)",
        },
    ),
    (
        ("devmenu", "dev-menu"),
        {
            "category": "tier3-builtin",
            "tier": "Tier 3 Builtin [FORK]",
            "replacement": "dev-menu builtin (off by default, exclude from stable release)",
            "provenance": "FORK",
            "license_note": "Clean-room AGPL-3.0 builtin; check mod content license for catalog.tsv",
        },
    ),
    (
        ("stash-send", "send-stash", "send_stash", "inventory-deposit"),
        {
            "category": "tier3-builtin",
            "tier": "Tier 3 Builtin [FORK]",
            "replacement": "stash-send builtin (d2-server + d2r-client)",
            "provenance": "FORK",
            "license_note": "Clean-room AGPL-3.0 engine builtin; MIT mod.toml",
        },
    ),
    (
        ("stash-tabs", "stash_tabs", "median_tabs", "rotw_stash"),
        {
            "category": "tier3-builtin",
            "tier": "Tier 3 Builtin / Tier 1 HD Layout [FORK]",
            "replacement": "bankexpansionlayouthd.json native AdvancedStashSlotWidget or stash-tabs builtin",
            "provenance": "FORK",
            "license_note": "Keep stash-tabs disabled if bankexpansionlayouthd.json already authors stackable tabs",
        },
    ),
    (
        ("buff-panel", "buff-hud", "buff_panel", "buff_hud"),
        {
            "category": "tier2-community-wasm",
            "tier": "Tier 2 Community Wasm [FORK]",
            "replacement": "d2r-community-mods/buff-hud + combat-telemetry builtin",
            "provenance": "FORK",
            "license_note": "MIT (preserve upstream copyright/NOTICE); verify fuel under wasm-gate (100M fork cap)",
        },
    ),
    (
        ("enemy-health-bars", "enemy_health_bars"),
        {
            "category": "tier2-community-wasm",
            "tier": "Tier 2 Community Wasm [FORK]",
            "replacement": "d2r-community-mods/enemy-health-bars (UnitBarRule)",
            "provenance": "FORK",
            "license_note": "Clean-room MIT Wasm replacement (avoids GPL-3.0 source-shipping obligations)",
        },
    ),
    (
        ("floating-damage", "floating_damage"),
        {
            "category": "tier2-community-wasm",
            "tier": "Tier 2 Community Wasm [FORK]",
            "replacement": "d2r-community-mods/floating-damage + combat-telemetry builtin",
            "provenance": "FORK",
            "license_note": "MIT (uses host built-in font; no bundled TTF needed)",
        },
    ),
    (
        ("monster-display", "monster_display"),
        {
            "category": "tier2-community-wasm",
            "tier": "Tier 2 Community Wasm [FORK]",
            "replacement": "d2r-community-mods/monster-display + combat-telemetry builtin",
            "provenance": "FORK",
            "license_note": "MIT (preserve upstream copyright/NOTICE); verify fuel under wasm-gate",
        },
    ),
    (
        ("map-reveal", "map_reveal"),
        {
            "category": "tier2-community-wasm",
            "tier": "Tier 2 Community Wasm [FORK]",
            "replacement": "d2r-community-mods/map-reveal",
            "provenance": "FORK",
            "license_note": "MIT (configure threshold_percent and excluded_levels in mod.toml)",
        },
    ),
    (
        ("controller qol", "controller-qol", "controller_qol"),
        {
            "category": "tier2-community-wasm-arr",
            "tier": "Tier 2 Community Wasm [FORK — ARR License Caveat]",
            "replacement": "d2r-community-mods/controller-qol (requires explicit author permission)",
            "provenance": "FORK",
            "license_note": "ALL RIGHTS RESERVED (not open source; revocable permission — do not copy or redistribute without permission)",
        },
    ),
    (
        ("legacy169", "legacy-169"),
        {
            "category": "engine-native",
            "tier": "Drop / Engine-Native [FORK]",
            "replacement": "Built into d2r-render (LegacyAspectMode) — plugin not needed",
            "provenance": "FORK",
            "license_note": "Superseded by engine feature",
        },
    ),
    (
        ("statbook", "stat-book"),
        {
            "category": "engine-native",
            "tier": "Drop / Engine-Native [FORK]",
            "replacement": "Built into d2r-ui (stat_book.rs) — plugin not needed",
            "provenance": "FORK",
            "license_note": "Superseded by engine UI feature",
        },
    ),
    (
        (
            "sound_guard",
            "sound-guard",
            "image_guard",
            "orig_asserts",
            "save_mode",
            "drawcap",
            "model_cache",
            "reassign_guard",
            "rotw_warn",
            "translation_guard",
        ),
        {
            "category": "drop-obsolete",
            "tier": "Drop (Obsolete D2RLoader Workaround)",
            "replacement": "Not needed on the Rust stack (no D2R.exe build/BIN-cache bug)",
            "provenance": "UPSTREAM",
            "license_note": "Drop during port",
        },
    ),
    (
        ("damage-overflow-fix", "damage_overflow_fix"),
        {
            "category": "audit-server",
            "tier": "Audit Server Math (Not Ported as Plugin)",
            "replacement": "Audit d2-server-game damage width (i32 vs i64) if mod exceeds ~8.39M fixed-point cap",
            "provenance": "UPSTREAM",
            "license_note": "MIT upstream; no Rust plugin currently shipped",
        },
    ),
]

DS1EDIT_MARKER_RE = re.compile(rb"DS1EDIT_[A-Z0-9_]+")
INT_RE = re.compile(r"^-?\d+$")


@dataclass
class Finding:
    severity: str  # "blocker", "server-pr", "fork", "warn", "info"
    provenance: str  # "UPSTREAM", "FORK", "BLOCKER"
    tier: str
    area: str
    message: str
    detail: str = ""

    def to_dict(self) -> dict[str, str]:
        d = {
            "severity": self.severity,
            "provenance": self.provenance,
            "tier": self.tier,
            "area": self.area,
            "message": self.message,
        }
        if self.detail:
            d["detail"] = self.detail
        return d


@dataclass
class TriageReport:
    mod_dir: str
    data_dir: str | None = None
    identity: dict[str, Any] = field(default_factory=dict)
    recommended_data_profile: str = "d2r34-vanilla"
    recommended_data_profile_provenance: str = "UPSTREAM"
    recommended_game_rules: str = "d2r34"
    recommended_game_rules_provenance: str = "UPSTREAM"
    extended_triggers: list[str] = field(default_factory=list)
    hard_blockers: list[dict[str, str]] = field(default_factory=list)
    server_engine_prs: list[dict[str, str]] = field(default_factory=list)
    fork_requirements: list[str] = field(default_factory=list)
    plugins: list[dict[str, Any]] = field(default_factory=list)
    saves: list[dict[str, Any]] = field(default_factory=list)
    asset_counts: dict[str, int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def add(self, severity: str, provenance: str, tier: str, area: str, message: str, detail: str = "") -> None:
        f = Finding(severity, provenance, tier, area, message, detail)
        self.findings.append(f)
        if severity == "blocker":
            self.hard_blockers.append(f.to_dict())
        elif severity == "server-pr":
            self.server_engine_prs.append(f.to_dict())
        if provenance == "FORK" and message not in self.fork_requirements:
            self.fork_requirements.append(f"[{area}] {message}")

    def require_extended(self, reason: str) -> None:
        self.recommended_data_profile = "d2r34-extended"
        self.recommended_data_profile_provenance = "FORK"
        if reason not in self.extended_triggers:
            self.extended_triggers.append(reason)

    def require_classic_113c(self) -> None:
        self.recommended_game_rules = "classic-113c"
        self.recommended_game_rules_provenance = "FORK"

    def to_dict(self) -> dict[str, Any]:
        return {
            "mod_dir": self.mod_dir,
            "data_dir": self.data_dir,
            "identity": self.identity,
            "recommended_data_profile": self.recommended_data_profile,
            "recommended_data_profile_provenance": self.recommended_data_profile_provenance,
            "recommended_game_rules": self.recommended_game_rules,
            "recommended_game_rules_provenance": self.recommended_game_rules_provenance,
            "extended_triggers": list(self.extended_triggers),
            "hard_blockers": list(self.hard_blockers),
            "server_engine_prs": list(self.server_engine_prs),
            "fork_requirements": list(self.fork_requirements),
            "plugins": list(self.plugins),
            "saves": list(self.saves),
            "asset_counts": dict(self.asset_counts),
            "findings": [f.to_dict() for f in self.findings],
        }


# ---------------------------------------------------------------- PE RCDATA #1001 parser (stdlib)


def _rva_to_offset(rva: int, sections: list[tuple[int, int, int, int]]) -> int | None:
    for vaddr, vsize, raw_ptr, raw_size in sections:
        span = max(vsize, raw_size)
        if vaddr <= rva < vaddr + span:
            off = raw_ptr + (rva - vaddr)
            return off
    return None


def parse_pe_rcdata_abi(data: bytes, resource_id: int = D2RL_PLUGIN_MANIFEST_RESOURCE_ID) -> int | None:
    """Extract a 32-bit LE DWORD from PE ``RT_RCDATA`` resource ``resource_id`` (1001 for D2RLoader ABI), or None."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off : pe_off + 4] != b"PE\x00\x00":
        return None
    num_sections = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    if opt_off + opt_size > len(data) or opt_size < 2:
        return None
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic == 0x10B:  # PE32
        dd_off = opt_off + 96
    elif magic == 0x20B:  # PE32+
        dd_off = opt_off + 112
    else:
        return None
    # Resource Table is DataDirectory[2] (offset +16 from DataDirectory[0])
    if dd_off + 24 > opt_off + opt_size:
        return None
    rsrc_rva, rsrc_size = struct.unpack_from("<II", data, dd_off + 16)
    if rsrc_rva == 0 or rsrc_size == 0:
        return None

    sec_off = opt_off + opt_size
    sections: list[tuple[int, int, int, int]] = []
    for i in range(num_sections):
        entry_off = sec_off + i * 40
        if entry_off + 40 > len(data):
            break
        vsize, vaddr, raw_size, raw_ptr = struct.unpack_from("<IIII", data, entry_off + 8)
        sections.append((vaddr, vsize, raw_ptr, raw_size))

    rsrc_base = _rva_to_offset(rsrc_rva, sections)
    if rsrc_base is None or rsrc_base + 16 > len(data):
        return None

    def iter_dir(dir_off: int) -> list[tuple[int, int]]:
        if dir_off + 16 > len(data):
            return []
        n_named, n_id = struct.unpack_from("<HH", data, dir_off + 12)
        total = n_named + n_id
        out: list[tuple[int, int]] = []
        cursor = dir_off + 16
        for _ in range(total):
            if cursor + 8 > len(data):
                break
            name_or_id, data_or_subdir = struct.unpack_from("<II", data, cursor)
            out.append((name_or_id, data_or_subdir))
            cursor += 8
        return out

    # Level 1: Resource Type == RT_RCDATA (10)
    for type_id, sub1 in iter_dir(rsrc_base):
        if type_id != PE_RT_RCDATA or not (sub1 & 0x8000_0000):
            continue
        lvl2_off = rsrc_base + (sub1 & 0x7FFF_FFFF)
        # Level 2: Resource Name/ID == resource_id (1001)
        for name_id, sub2 in iter_dir(lvl2_off):
            if name_id != resource_id or not (sub2 & 0x8000_0000):
                continue
            lvl3_off = rsrc_base + (sub2 & 0x7FFF_FFFF)
            # Level 3: Language -> Data Entry
            for _lang, data_ent_rel in iter_dir(lvl3_off):
                if data_ent_rel & 0x8000_0000:
                    continue
                ent_off = rsrc_base + data_ent_rel
                if ent_off + 16 > len(data):
                    continue
                payload_rva, payload_size = struct.unpack_from("<II", data, ent_off)
                payload_off = _rva_to_offset(payload_rva, sections)
                if payload_off is not None and payload_size >= 4 and payload_off + 4 <= len(data):
                    return struct.unpack_from("<I", data, payload_off)[0]
    return None


def _scan_pe_heuristics(data: bytes) -> list[str]:
    low = data.lower()
    hits: list[str] = []
    for needle, label in (
        (b"d3d12.dll", "d3d12.dll"),
        (b"dxgi.dll", "dxgi.dll"),
        (b"imgui", "ImGui"),
        (b"updatelayeredwindow", "UpdateLayeredWindow"),
        (b"d2rloadergetplugininfo", "D2RLoaderGetPluginInfo"),
    ):
        if needle in low:
            hits.append(label)
    return hits


def classify_plugin(dll_path: Path) -> dict[str, Any]:
    stem_low = dll_path.stem.lower()
    raw = b""
    try:
        raw = dll_path.read_bytes()
    except OSError:
        pass
    abi = parse_pe_rcdata_abi(raw) if raw else None
    heuristics = _scan_pe_heuristics(raw) if raw else []

    info: dict[str, Any] = {
        "file": dll_path.name,
        "abi_version": abi,
        "heuristics": heuristics,
    }
    for patterns, spec in KNOWN_PLUGINS:
        if any(pat in stem_low for pat in patterns):
            info.update(spec)
            return info

    # Unknown custom DLL: classify with PE import/string hints
    is_overlay = any(h in heuristics for h in ("ImGui", "UpdateLayeredWindow", "d3d12.dll", "dxgi.dll"))
    if is_overlay:
        info.update(
            {
                "category": "unknown-overlay-dll",
                "tier": "Tier 2 Wasm (Candidate HUD Overlay) [FORK]",
                "replacement": "Custom overlay DLL detected (DXGI/ImGui/UpdateLayeredWindow) -> port to Tier 2 Wasm HUD",
                "provenance": "FORK",
                "license_note": "Verify author license before porting",
            }
        )
    else:
        info.update(
            {
                "category": "unknown-custom-dll",
                "tier": "Manual Classification Needed (Tier 2 Wasm / Tier 3 Builtin / Server PR)",
                "replacement": "Audit hooks in plugin source or d2rloader/logs/*.log and map per mechanism",
                "provenance": "FORK",
                "license_note": "Verify author license and clean-room rules before porting",
            }
        )
    return info


# ---------------------------------------------------------------- Layout discovery


def _discover_layout(mod_dir: Path) -> tuple[Path | None, Path | None, list[Path]]:
    """Return ``(data_dir, mpq_dir, modinfo_paths)`` for a D2RLoader mod folder."""
    modinfo_paths: list[Path] = []
    if (mod_dir / "modinfo.json").is_file():
        modinfo_paths.append(mod_dir / "modinfo.json")

    mpq_dir: Path | None = None
    for child in sorted(mod_dir.iterdir()) if mod_dir.is_dir() else []:
        if child.is_dir() and not child.is_symlink() and child.name.lower().endswith(".mpq"):
            mpq_dir = child
            if (child / "modinfo.json").is_file():
                modinfo_paths.append(child / "modinfo.json")
            break

    data_dir: Path | None = None
    if mpq_dir is not None and (mpq_dir / "data").is_dir():
        data_dir = mpq_dir / "data"
    elif (mod_dir / "data").is_dir():
        data_dir = mod_dir / "data"
    elif (mod_dir / "global" / "excel").is_dir():
        data_dir = mod_dir
    return data_dir, mpq_dir, modinfo_paths


# ---------------------------------------------------------------- Individual scanners


def _scan_identity_and_config(mod_dir: Path, data_dir: Path | None, modinfo_paths: list[Path], report: TriageReport) -> None:
    for p in modinfo_paths:
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            report.add("warn", "UPSTREAM", "Tier 1", "identity", f"Failed to parse {p.name}: {exc}")
            continue
        if isinstance(obj, dict):
            if "name" in obj:
                report.identity["modinfo_name"] = obj["name"]
            if "savepath" in obj:
                report.identity["savepath"] = obj["savepath"]

    meta_path = mod_dir / "d2rloader" / "metadata.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            report.add("warn", "UPSTREAM", "Tier 1", "d2rloader", f"Failed to parse d2rloader/metadata.json: {exc}")
        else:
            if isinstance(meta, dict):
                report.identity["metadata_schema"] = meta.get("schemaVersion")
                if "namespace" in meta:
                    report.identity["namespace"] = meta["namespace"]
                if "load_order" in meta:
                    report.identity["load_order"] = meta["load_order"]

    cfg_path = mod_dir / "d2rloader" / "config" / "d2rloader.toml"
    if cfg_path.is_file():
        if tomllib is None:
            report.add("warn", "UPSTREAM", "Tier 1", "d2rloader", "Cannot parse d2rloader.toml without Python 3.11+ tomllib")
        else:
            try:
                cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8-sig"))
            except (OSError, Exception) as exc:
                report.add("warn", "UPSTREAM", "Tier 1", "d2rloader", f"Failed to parse d2rloader.toml: {exc}")
            else:
                d2rcore = cfg.get("d2rcore", {}) if isinstance(cfg, dict) else {}
                save_fmt = d2rcore.get("save_format", {}) if isinstance(d2rcore, dict) else {}
                if isinstance(save_fmt, dict) and str(save_fmt.get("mode", "")).lower() == "extended":
                    report.identity["d2rloader_save_mode"] = "extended"
                    report.require_extended("d2rloader.toml [d2rcore.save_format] mode = 'extended'")
                    report.add(
                        "fork",
                        "FORK",
                        "Profile / Ruleset [FORK]",
                        "save_format",
                        "d2rloader.toml enables extended save format -> requires data_profile = 'd2r34-extended'",
                    )
                stash = d2rcore.get("stash", {}) if isinstance(d2rcore, dict) else {}
                if isinstance(stash, dict) and stash.get("add_shared_tabs"):
                    tabs = stash["add_shared_tabs"]
                    report.identity["add_shared_tabs"] = tabs
                    report.add(
                        "fork",
                        "FORK",
                        "Tier 3 Builtin [FORK]",
                        "stash",
                        f"d2rloader.toml requests add_shared_tabs = {tabs} -> maps to ExtendedStash / stash-tabs",
                    )
                items = d2rcore.get("items", {}) if isinstance(d2rcore, dict) else {}
                if isinstance(items, dict) and items:
                    report.identity["d2rcore_items"] = dict(items)

    if data_dir is not None:
        build_file = data_dir / "global" / "dataversionbuild.txt"
        if build_file.is_file():
            try:
                build_str = build_file.read_text(encoding="utf-8", errors="replace").strip()
                report.identity["dataversionbuild"] = build_str
            except OSError:
                pass


def _parse_int(cell: str) -> int | None:
    s = cell.strip()
    if INT_RE.fullmatch(s):
        return int(s)
    return None


def _load_table(path: Path) -> Table | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        return Table.load(path)
    except OSError:
        return None


def _scan_excel(data_dir: Path, report: TriageReport) -> None:
    excel_dir = data_dir / "global" / "excel"
    if not excel_dir.is_dir():
        return

    # 1. Detect .bin files anywhere under excel/
    bin_files = sorted(
        p.relative_to(data_dir).as_posix()
        for p in excel_dir.rglob("*")
        if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".bin"
    )
    if bin_files:
        report.add(
            "warn",
            "UPSTREAM",
            "Tier 1 Cleanup",
            "excel",
            f"Found {len(bin_files)} compiled .bin file(s) under excel/ (must discard; Rust stack parses .txt directly)",
            detail=", ".join(bin_files[:10]),
        )

    # 2. Extra / plugin-owned tables under excel/d2rloader/
    d2rl_excel = excel_dir / "d2rloader"
    if d2rl_excel.is_dir():
        extra_txts = sorted(p.relative_to(data_dir).as_posix() for p in d2rl_excel.rglob("*.txt") if p.is_file())
        if extra_txts:
            report.add(
                "fork",
                "FORK",
                "Tier 1 / Tier 2 / Tier 3 [FORK]",
                "excel",
                f"Found {len(extra_txts)} plugin-owned Excel table(s) under excel/d2rloader/",
                detail=", ".join(extra_txts[:10]),
            )

    # 3. Dual-bank diff (excel/*.txt vs excel/base/*.txt)
    base_dir = excel_dir / "base"
    if base_dir.is_dir():
        mismatched_banks: list[str] = []
        for top_txt in sorted(excel_dir.glob("*.txt")):
            base_txt = base_dir / top_txt.name
            if base_txt.is_file():
                t_top = _load_table(top_txt)
                t_base = _load_table(base_txt)
                if t_top is not None and t_base is not None and len(t_top.records()) != len(t_base.records()):
                    mismatched_banks.append(f"{top_txt.name} ({len(t_top.records())} vs base {len(t_base.records())})")
        if mismatched_banks:
            report.add(
                "warn",
                "UPSTREAM",
                "Tier 1 Data",
                "excel",
                f"Dual-bank row count mismatch between excel/ and excel/base/ in {len(mismatched_banks)} table(s)",
                detail=", ".join(mismatched_banks[:10]),
            )

    # Helper to find a table in excel/ (falling back to excel/base/)
    def load_excel(name: str) -> Table | None:
        for d in (excel_dir, base_dir):
            if not d.is_dir():
                continue
            for p in d.iterdir():
                if p.is_file() and p.name.lower() == name.lower():
                    return _load_table(p)
        return None

    # 4. itemstatcost.txt ceilings (0-indexed stat IDs: vanilla 0..=510 [511 rows], extended 0..=1022 [1023 rows])
    isc = load_excel("itemstatcost.txt")
    if isc is not None:
        recs = isc.records()
        n_stats = len(recs)
        id_col = isc.col("*ID") if "*id" in {h.lower() for h in isc.header} else None
        max_explicit_id = -1
        if id_col is not None:
            for row in recs:
                if id_col < len(row):
                    v = _parse_int(row[id_col])
                    if v is not None and v > max_explicit_id:
                        max_explicit_id = v
        max_stat_id = max(n_stats - 1, max_explicit_id) if n_stats > 0 else max_explicit_id
        report.identity["itemstatcost_rows"] = n_stats
        if max_stat_id >= 0:
            report.identity["itemstatcost_max_id"] = max_stat_id
        if max_stat_id > EXTENDED_MAX_STAT_ID:
            report.require_extended(
                f"itemstatcost.txt reaches stat ID {max_stat_id} ({n_stats} rows; > {VANILLA_MAX_STAT_ID})"
            )
            report.add(
                "blocker",
                "BLOCKER",
                "Engine / Server PR (HARD BLOCKER)",
                "itemstatcost",
                f"HARD BLOCKER: itemstatcost.txt reaches stat ID {max_stat_id} ({n_stats} rows; > {EXTENDED_MAX_STAT_ID} 10-bit extended stat ceiling 0x3FF)",
                detail="Rust DataProfile::D2r34Extended uses 10-bit stat IDs (0..=1022, 1023 rows max, terminator 0x3FF); widening EXTENDED_STAT_ID_BITS is required.",
            )
        elif max_stat_id > VANILLA_MAX_STAT_ID:
            report.require_extended(
                f"itemstatcost.txt reaches stat ID {max_stat_id} ({n_stats} rows; > {VANILLA_MAX_STAT_ID})"
            )
            report.add(
                "fork",
                "FORK",
                "Profile / Ruleset [FORK]",
                "itemstatcost",
                f"itemstatcost.txt reaches stat ID {max_stat_id} ({n_stats} rows; > {VANILLA_MAX_STAT_ID}) -> requires data_profile = 'd2r34-extended'",
            )

    # 5. experience.txt MaxLvl
    exp = load_excel("experience.txt")
    if exp is not None:
        max_lvl = 0
        for row in exp.records():
            key = row[0].strip().lower() if row else ""
            if key == "maxlvl":
                for cell in row[1:]:
                    val = _parse_int(cell)
                    if val is not None and val > max_lvl:
                        max_lvl = val
            else:
                val = _parse_int(row[0]) if row else None
                if val is not None and val > max_lvl:
                    max_lvl = val
        if max_lvl > 0:
            report.identity["max_char_level"] = max_lvl
        if max_lvl > EXTENDED_MAX_LEVEL:
            report.require_extended(f"experience.txt MaxLvl = {max_lvl} (> {VANILLA_MAX_LEVEL})")
            report.add(
                "blocker",
                "BLOCKER",
                "Engine / Server PR (HARD BLOCKER)",
                "experience",
                f"HARD BLOCKER: experience.txt MaxLvl = {max_lvl} exceeds 7-bit extended ceiling ({EXTENDED_MAX_LEVEL})",
            )
        elif max_lvl > VANILLA_MAX_LEVEL:
            report.require_extended(f"experience.txt MaxLvl = {max_lvl} (> {VANILLA_MAX_LEVEL})")
            report.add(
                "fork",
                "FORK",
                "Profile / Ruleset [FORK]",
                "experience",
                f"experience.txt MaxLvl = {max_lvl} (> {VANILLA_MAX_LEVEL}) -> requires data_profile = 'd2r34-extended'",
            )

    # 6. states.txt ceiling
    states = load_excel("states.txt")
    if states is not None:
        n_states = len(states.records())
        report.identity["states_rows"] = n_states
        if n_states > D2R34_STATES_MAX:
            report.add(
                "blocker",
                "BLOCKER",
                "Engine / Server PR (HARD BLOCKER)",
                "states",
                f"HARD BLOCKER: states.txt has {n_states} rows (> {D2R34_STATES_MAX} D2R 3.4 ceiling)",
            )
        elif n_states > VANILLA_STATES_MAX_114D:
            report.add(
                "info",
                "UPSTREAM",
                "Tier 1 Data",
                "states",
                f"states.txt has {n_states} rows (> {VANILLA_STATES_MAX_114D} legacy-114d cap; OK under d2r34-*)",
            )

    # 7. uniqueitems / setitems / magicprefix / magicsuffix counts
    for fname, limit in (
        ("uniqueitems.txt", VANILLA_UNIQUE_MAX),
        ("setitems.txt", VANILLA_SET_MAX),
        ("magicprefix.txt", VANILLA_AFFIX_MAX),
        ("magicsuffix.txt", VANILLA_AFFIX_MAX),
    ):
        tbl = load_excel(fname)
        if tbl is not None:
            cnt = len(tbl.records())
            if cnt > limit:
                report.require_extended(f"{fname} has {cnt} rows (> {limit})")
                report.add(
                    "fork",
                    "FORK",
                    "Profile / Ruleset [FORK]",
                    fname[:-4],
                    f"{fname} has {cnt} rows (> {limit}) -> requires data_profile = 'd2r34-extended'",
                )

    # 8. Extended Huffman item codes in misc/weapons/armor.txt + AdvancedStashStackable
    ext_huffman_codes: list[str] = []
    adv_stash_count = 0
    for fname in ("misc.txt", "weapons.txt", "armor.txt"):
        tbl = load_excel(fname)
        if tbl is None or not tbl.has_col("code"):
            continue
        code_i = tbl.col("code")
        adv_i = tbl.col("AdvancedStashStackable") if fname == "misc.txt" and tbl.has_col("AdvancedStashStackable") else None
        for row in tbl.records():
            code = row[code_i].strip() if code_i < len(row) else ""
            if code and any(ch in EXTENDED_HUFFMAN_CHARS or ch not in VANILLA_HUFFMAN_CHARS for ch in code):
                if len(ext_huffman_codes) < 15:
                    ext_huffman_codes.append(f"{fname[:-4]}:{code}")
            if adv_i is not None and adv_i < len(row) and row[adv_i].strip() == "1":
                adv_stash_count += 1
    if ext_huffman_codes:
        report.require_extended(f"extended Huffman item codes ({', '.join(ext_huffman_codes[:5])})")
        report.add(
            "fork",
            "FORK",
            "Profile / Ruleset [FORK]",
            "item_codes",
            f"Detected non-vanilla Huffman item codes -> requires data_profile = 'd2r34-extended'",
            detail=", ".join(ext_huffman_codes[:10]),
        )
    if adv_stash_count > 0:
        report.identity["advanced_stash_stackable_items"] = adv_stash_count

    # 9. skills.txt custom slots & POISON 1.13c slots
    skills = load_excel("skills.txt")
    if skills is not None:
        custom_hits: list[str] = []
        poison_hits: list[str] = []
        move_only_hits: list[str] = []
        cols = {c: skills.col(c) for c in ("srvdofunc", "srvstfunc", "cltdofunc", "cltstfunc") if skills.has_col(c)}
        for idx, row in enumerate(skills.records()):
            sname = row[0].strip() if row else f"row#{idx}"
            if "srvdofunc" in cols:
                v = _parse_int(row[cols["srvdofunc"]])
                if v is not None:
                    if 172 <= v <= 190:
                        custom_hits.append(f"{sname}:srvdofunc={v}")
                    elif v == 109 and "townportal" not in sname.lower():
                        poison_hits.append(f"{sname}:srvdofunc=109")
            if "srvstfunc" in cols:
                v = _parse_int(row[cols["srvstfunc"]])
                if v is not None:
                    if v == 71:
                        move_only_hits.append(f"{sname}:srvstfunc=71")
                    elif 72 <= v <= 90:
                        custom_hits.append(f"{sname}:srvstfunc={v}")
                    elif v == 64:
                        poison_hits.append(f"{sname}:srvstfunc=64")
            if "cltdofunc" in cols:
                v = _parse_int(row[cols["cltdofunc"]])
                if v is not None and 110 <= v <= 129:
                    custom_hits.append(f"{sname}:cltdofunc={v}")
            if "cltstfunc" in cols:
                v = _parse_int(row[cols["cltstfunc"]])
                if v is not None and v == 82:
                    poison_hits.append(f"{sname}:cltstfunc=82")
        if move_only_hits:
            report.require_classic_113c()
            report.add(
                "fork",
                "FORK",
                "Profile / Ruleset [FORK]",
                "skills",
                f"skills.txt uses srvstfunc=71 (Move Only) in {len(move_only_hits)} row(s) -> requires game_rules = 'classic-113c'",
                detail=", ".join(move_only_hits[:8]),
            )
        if custom_hits:
            report.add(
                "server-pr",
                "FORK",
                "Engine / Server PR Required",
                "skills",
                f"skills.txt uses {len(custom_hits)} custom function slot(s) (srvdofunc 172..190 / srvstfunc 72..90 / cltdofunc 110..129)",
                detail=", ".join(custom_hits[:10]),
            )
        if poison_hits:
            report.require_classic_113c()
            report.add(
                "server-pr",
                "FORK",
                "Engine / Server PR or Table Remap Required",
                "skills",
                f"skills.txt contains {len(poison_hits)} POISON 1.13c function slot(s) (srvdofunc=109 / srvstfunc=64 / cltstfunc=82)",
                detail=", ".join(poison_hits[:10]),
            )

    # 10. missiles.txt custom slots
    missiles = load_excel("missiles.txt")
    if missiles is not None:
        m_hits: list[str] = []
        mcols = {
            c: missiles.col(c)
            for c in ("pSrvDoFunc", "pSrvHitFunc", "pSrvDmgFunc", "pCltDoFunc", "pCltHitFunc")
            if missiles.has_col(c)
        }
        for idx, row in enumerate(missiles.records()):
            mname = row[0].strip() if row else f"row#{idx}"
            for col_name, col_i in mcols.items():
                v = _parse_int(row[col_i])
                if v is None:
                    continue
                if col_name == "pSrvHitFunc" and 61 <= v <= 70:
                    m_hits.append(f"{mname}:{col_name}={v}")
                elif 172 <= v <= 190:
                    m_hits.append(f"{mname}:{col_name}={v}")
        if m_hits:
            report.add(
                "server-pr",
                "FORK",
                "Engine / Server PR Required",
                "missiles",
                f"missiles.txt uses {len(m_hits)} custom function slot(s) (pSrvHitFunc 61..70 or 172..190)",
                detail=", ".join(m_hits[:10]),
            )

    # 11. cubemain.txt unsupported op values
    cube = load_excel("cubemain.txt")
    if cube is not None and cube.has_col("op"):
        op_i = cube.col("op")
        bad_ops: list[str] = []
        for idx, row in enumerate(cube.records()):
            op = _parse_int(row[op_i])
            if op is not None and op != 0 and op not in SUPPORTED_CUBE_OPS:
                rname = row[0].strip() if row and row[0].strip() else f"row#{idx}"
                bad_ops.append(f"{rname}:op={op}")
        if bad_ops:
            report.add(
                "server-pr",
                "FORK",
                "Engine / Server PR Required",
                "cubemain",
                f"cubemain.txt uses {len(bad_ops)} unsupported cube op(s) outside 1..14, 27, 28",
                detail=", ".join(bad_ops[:10]),
            )

    # 12. itemtypes.txt fixed D2R alignment
    itemtypes = load_excel("itemtypes.txt")
    if itemtypes is not None and itemtypes.has_col("Code"):
        code_i = itemtypes.col("Code")
        by_code: dict[str, int] = {}
        for idx, row in enumerate(itemtypes.records()):
            c = row[code_i].strip().lower() if code_i < len(row) else ""
            if c and c not in by_code:
                by_code[c] = idx
        misaligned: list[str] = []
        for expected_code, expected_idx in ITEMTYPES_EXPECTED_ALIGNMENT.items():
            actual = by_code.get(expected_code)
            if actual != expected_idx:
                misaligned.append(f"{expected_code}={actual} (expected {expected_idx})")
        if misaligned:
            report.add(
                "warn",
                "UPSTREAM",
                "Tier 1 Data Alignment",
                "itemtypes",
                f"itemtypes.txt D2R fixed-index misalignment on {len(misaligned)} code(s)",
                detail=", ".join(misaligned),
            )

    # 13. gems.txt rune-letter UI-key collision check (No / On)
    gems = load_excel("gems.txt")
    if gems is not None and gems.has_col("letter"):
        let_i = gems.col("letter")
        ui_collisions: list[str] = []
        for idx, row in enumerate(gems.records()):
            letter = row[let_i].strip() if let_i < len(row) else ""
            if letter.lower() in ("no", "on"):
                gname = row[0].strip() if row else f"row#{idx}"
                ui_collisions.append(f"{gname} (letter={letter!r})")
        if ui_collisions:
            report.add(
                "warn",
                "FORK",
                "Tier 1 Strings / Engine Caveat [FORK]",
                "strings",
                f"gems.txt rune-letter collision with retail ui.json keys ('No'/'On') in {len(ui_collisions)} row(s)",
                detail=", ".join(ui_collisions)
                + " — do not key 'No'/'On' in namespaced string JSON (breaks @No/@On UI layouts)",
            )


def _scan_strings_and_tree(data_dir: Path, report: TriageReport) -> None:
    # Namespaced string dirs and d2r: keys
    strings_root = data_dir / "local" / "lng" / "strings"
    if strings_root.is_dir():
        ns_dirs = sorted(p.name for p in strings_root.iterdir() if p.is_dir() and not p.is_symlink())
        top_jsons = sorted(p.name for p in strings_root.glob("*.json") if p.is_file() and not p.is_symlink())
        d2r_overrides = 0
        for jp in strings_root.rglob("*.json"):
            if not jp.is_file() or jp.is_symlink():
                continue
            try:
                entries = json.loads(jp.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(entries, list):
                for item in entries:
                    if isinstance(item, dict) and isinstance(item.get("Key"), str) and item["Key"].startswith("d2r:"):
                        d2r_overrides += 1
        if ns_dirs:
            report.identity["string_namespaces"] = ns_dirs
            report.add(
                "fork",
                "FORK",
                "Tier 1 Asset Overlay [FORK]",
                "strings",
                f"Detected {len(ns_dirs)} namespaced string dir(s) ({', '.join(ns_dirs)}) with {d2r_overrides} d2r: override key(s)",
                detail="FORK d2r-assets discovers data/local/lng/strings/<ns>/*.json automatically; note [[localization_overrides]] is ignored by item_catalog.rs",
            )
        elif top_jsons:
            report.add(
                "info",
                "UPSTREAM",
                "Tier 1 Asset Overlay",
                "strings",
                f"Detected {len(top_jsons)} top-level retail string override file(s) under data/local/lng/strings/",
            )

    # Full data/ tree walk for path hygiene, symlinks, case collisions, junk, DS1EDIT_*, and asset counts
    counts: dict[str, int] = {
        "total": 0,
        "txt": 0,
        "json": 0,
        "sprite": 0,
        "lowend_sprite": 0,
        "model": 0,
        "particles": 0,
        "texture": 0,
        "flac": 0,
        "wav": 0,
        "ds1": 0,
        "dt1": 0,
        "dc6": 0,
        "dcc": 0,
        "cof": 0,
    }
    seen_files: dict[str, str] = {}
    seen_dirs: dict[str, str] = {}
    symlinks: list[str] = []
    junk_files: list[str] = []
    collisions: list[str] = []
    invalid_paths: list[str] = []
    ds1edit_files: list[str] = []
    bad_sprites: list[str] = []

    for dirpath, dirnames, filenames in os.walk(data_dir, followlinks=False):
        dirnames.sort()
        for name in list(dirnames):
            ab = Path(dirpath) / name
            rel = ab.relative_to(data_dir).as_posix()
            if ab.is_symlink():
                symlinks.append(rel)
                dirnames.remove(name)
        for name in sorted(filenames):
            ab = Path(dirpath) / name
            rel = ab.relative_to(data_dir).as_posix()
            if ab.is_symlink():
                symlinks.append(rel)
                continue
            if is_junk(name):
                junk_files.append(rel)
            try:
                key = normalize_virtual_path(rel)
            except ValueError as exc:
                invalid_paths.append(f"{rel} ({exc})")
                continue
            if key in seen_files:
                collisions.append(f"{seen_files[key]} vs {rel}")
            else:
                seen_files[key] = rel
            parts = rel.split("/")
            for i in range(1, len(parts)):
                seen_dirs.setdefault(key.rsplit("/", len(parts) - i)[0], "/".join(parts[:i]))

            counts["total"] += 1
            low = name.lower()
            if low.endswith(".lowend.sprite"):
                counts["lowend_sprite"] += 1
            elif low.endswith(".sprite"):
                counts["sprite"] += 1
                try:
                    with open(ab, "rb") as fh:
                        head = fh.read(SPA1_HEADER_SIZE)
                    if len(head) < SPA1_HEADER_SIZE or head[:4] != SPA1_MAGIC:
                        bad_sprites.append(rel)
                except OSError:
                    bad_sprites.append(rel)
            else:
                ext = low.rsplit(".", 1)[-1] if "." in low else ""
                if ext in counts:
                    counts[ext] += 1
                if ext == "ds1":
                    try:
                        # DS1 file list strings live near the start of the file (read first 64 KiB)
                        with open(ab, "rb") as fh:
                            chunk = fh.read(65536)
                        if DS1EDIT_MARKER_RE.search(chunk):
                            ds1edit_files.append(rel)
                    except OSError:
                        pass

    for key, rel in seen_dirs.items():
        if key in seen_files:
            collisions.append(f"{seen_files[key]} vs dir {rel}")

    report.asset_counts = counts

    if symlinks:
        report.add(
            "warn",
            "UPSTREAM",
            "Tier 1 Hygiene (Exporter Rejects)",
            "hygiene",
            f"Found {len(symlinks)} symlink(s) in data/ tree (rustkit export rejects symlinks)",
            detail=", ".join(symlinks[:10]),
        )
    if collisions:
        report.add(
            "warn",
            "UPSTREAM",
            "Tier 1 Hygiene (Exporter Rejects)",
            "hygiene",
            f"Found {len(collisions)} case-insensitive path collision(s) in data/ tree",
            detail="; ".join(collisions[:10]),
        )
    if invalid_paths:
        report.add(
            "warn",
            "UPSTREAM",
            "Tier 1 Hygiene (Exporter Rejects)",
            "hygiene",
            f"Found {len(invalid_paths)} invalid POSIX virtual path(s) in data/ tree",
            detail="; ".join(invalid_paths[:10]),
        )
    if junk_files:
        report.add(
            "warn",
            "UPSTREAM",
            "Tier 1 Cleanup",
            "hygiene",
            f"Found {len(junk_files)} junk file(s) (.dll/.pdb/.bak/OS metadata) in data/ tree",
            detail=", ".join(junk_files[:10]),
        )
    if ds1edit_files:
        report.add(
            "fork",
            "FORK",
            "Engine Support [FORK]",
            "drlg",
            f"Found DS1EDIT_* editor markers in {len(ds1edit_files)} .ds1 header(s) -> requires FORK d2r-map F16 marker stripping",
            detail=", ".join(ds1edit_files[:10]),
        )
    if bad_sprites:
        report.add(
            "warn",
            "UPSTREAM",
            "Tier 1 Assets",
            "assets",
            f"Found {len(bad_sprites)} .sprite file(s) missing valid SpA1 header",
            detail=", ".join(bad_sprites[:10]),
        )


def _scan_plugins(mod_dir: Path, report: TriageReport) -> None:
    plug_dir = mod_dir / "d2rloader" / "plugins"
    if not plug_dir.is_dir():
        return
    for dll in sorted(plug_dir.glob("*.dll")):
        if not dll.is_file() or dll.is_symlink():
            continue
        info = classify_plugin(dll)
        report.plugins.append(info)
        sev = "warn" if info["category"] in ("unknown-custom-dll", "unknown-overlay-dll", "tier2-community-wasm-arr") else (
            "fork" if info["provenance"] == "FORK" else "info"
        )
        abi_str = f"ABI {info['abi_version']}" if info["abi_version"] is not None else "ABI unknown"
        report.add(
            sev,
            info["provenance"],
            info["tier"],
            "plugins",
            f"{dll.name} ({abi_str}) -> {info['replacement']}",
            detail=info["license_note"],
        )
    mpqs = sorted(p.name for p in plug_dir.glob("*.mpq") if not p.is_symlink())
    if mpqs:
        report.add(
            "info",
            "UPSTREAM",
            "Tier 1 Assets",
            "plugins",
            f"Found {len(mpqs)} companion plugin .mpq file(s) under d2rloader/plugins/",
            detail=", ".join(mpqs[:10]),
        )


def classify_save_file(path: Path) -> dict[str, Any]:
    """Read bytes 0..12 of a ``.d2s`` or ``.d2i`` file and classify its save format."""
    sidecar = Path(str(path) + ".d2rl").is_file() or path.with_suffix(".d2rl").is_file()
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        return {"file": path.name, "kind": path.suffix.lower().lstrip("."), "format": "unreadable", "error": str(exc)}

    if len(head) < 8:
        return {"file": path.name, "kind": path.suffix.lower().lstrip("."), "format": "truncated", "sidecar": sidecar}

    magic, ver_u32 = struct.unpack_from("<II", head, 0)
    # For .d2i shared stash headers, bytes 4..8 may be stash format (1 or 2) with version in bytes 8..12
    effective_ver = ver_u32
    if path.suffix.lower() == ".d2i" and ver_u32 in (1, 2) and len(head) >= 12:
        effective_ver = struct.unpack_from("<I", head, 8)[0]

    if effective_ver == SAVE_VERSION_D2RLOADER_EXTENDED:
        fmt = "d2rloader-offline-extended (05 'RD')"
        action = "Refused at runtime; convert via FORK d2r_extended_save_import"
        prov = "FORK"
    elif effective_ver == SAVE_VERSION_RUST_EXTENDED:
        fmt = "rust-d2r34-extended (0x5844_0069)"
        action = "Native FORK DataProfile::D2r34Extended save"
        prov = "FORK"
    elif effective_ver == SAVE_VERSION_CLASSIC_114D:
        fmt = "classic-114d (v96)"
        action = "UPSTREAM Legacy114d; requires import for d2r34-extended"
        prov = "UPSTREAM"
    elif SAVE_VERSION_D2R_MIN <= effective_ver <= SAVE_VERSION_D2R_MAX:
        fmt = f"retail-d2r (v{effective_ver})"
        action = "UPSTREAM D2r34Vanilla; requires import for d2r34-extended"
        prov = "UPSTREAM"
    else:
        fmt = f"unknown (magic=0x{magic:08x}, version=0x{effective_ver:08x})"
        action = "Inspect with d2-server check-save"
        prov = "UPSTREAM"

    return {
        "file": path.name,
        "kind": path.suffix.lower().lstrip("."),
        "magic": f"0x{magic:08x}",
        "version": effective_ver,
        "version_hex": f"0x{effective_ver:08x}",
        "format": fmt,
        "sidecar_d2rl": sidecar,
        "provenance": prov,
        "action": action,
    }


def _scan_saves(saves_dir: Path, report: TriageReport) -> None:
    if not saves_dir.is_dir():
        raise FileNotFoundError(f"--saves-dir does not exist or is not a directory: {saves_dir}")
    found_d2rloader_ext = 0
    for p in sorted(saves_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        if p.suffix.lower() not in (".d2s", ".d2i"):
            continue
        info = classify_save_file(p)
        report.saves.append(info)
        if info.get("version") == SAVE_VERSION_D2RLOADER_EXTENDED:
            found_d2rloader_ext += 1
    if found_d2rloader_ext:
        report.require_extended("saves-dir contains D2RLoader 05 'RD' offline extended saves")
        report.add(
            "fork",
            "FORK",
            "Save Migration [FORK]",
            "saves",
            f"Found {found_d2rloader_ext} D2RLoader offline extended save(s) (05 'RD') -> convert with d2r_extended_save_import",
        )


# ---------------------------------------------------------------- Entry point & formatting


def triage_mod(mod_dir: Path, *, saves_dir: Path | None = None) -> TriageReport:
    """Scan a D2RLoader mod directory (read-only) and return a structured ``TriageReport``."""
    mod_dir = Path(mod_dir)
    if not mod_dir.is_dir():
        raise FileNotFoundError(f"mod directory does not exist: {mod_dir}")
    data_dir, _mpq_dir, modinfo_paths = _discover_layout(mod_dir)
    report = TriageReport(
        mod_dir=str(mod_dir),
        data_dir=str(data_dir) if data_dir is not None else None,
    )
    _scan_identity_and_config(mod_dir, data_dir, modinfo_paths, report)
    if data_dir is not None:
        _scan_excel(data_dir, report)
        _scan_strings_and_tree(data_dir, report)
    else:
        report.add("warn", "UPSTREAM", "Tier 1", "layout", "No data/ directory discovered under mod directory")
    _scan_plugins(mod_dir, report)
    if saves_dir is not None:
        _scan_saves(Path(saves_dir), report)
    return report


def format_report_text(report: TriageReport) -> str:
    lines: list[str] = []
    lines.append(f"D2RLoader Mod Triage: {report.mod_dir}")
    if report.data_dir:
        lines.append(f"  data dir:      {report.data_dir}")
    if report.identity:
        for k in ("modinfo_name", "savepath", "namespace", "dataversionbuild", "itemstatcost_rows", "max_char_level"):
            if k in report.identity:
                lines.append(f"  {k:14s} {report.identity[k]}")
    lines.append(
        f"  data_profile:  {report.recommended_data_profile} [{report.recommended_data_profile_provenance}]"
    )
    lines.append(
        f"  game_rules:    {report.recommended_game_rules} [{report.recommended_game_rules_provenance}]"
    )

    if report.extended_triggers:
        lines.append("")
        lines.append("Extended Profile Triggers ([FORK] d2r34-extended):")
        for trig in report.extended_triggers:
            lines.append(f"  - {trig}")

    if report.hard_blockers:
        lines.append("")
        lines.append(f"HARD BLOCKERS ({len(report.hard_blockers)}):")
        for b in report.hard_blockers:
            lines.append(f"  ! [{b['area']}] {b['message']}")
            if b.get("detail"):
                lines.append(f"      {b['detail']}")

    if report.server_engine_prs:
        lines.append("")
        lines.append(f"Server / Engine PRs Needed ({len(report.server_engine_prs)}):")
        for pr in report.server_engine_prs:
            lines.append(f"  * [{pr['area']}] {pr['message']}")
            if pr.get("detail"):
                lines.append(f"      {pr['detail']}")

    if report.plugins:
        lines.append("")
        lines.append(f"Plugin DLLs ({len(report.plugins)}):")
        for p in report.plugins:
            abi = f"ABI {p['abi_version']}" if p["abi_version"] is not None else "ABI ?"
            lines.append(f"  - {p['file']} ({abi}) -> [{p['tier']}] {p['replacement']}")
            if p.get("license_note"):
                lines.append(f"      license: {p['license_note']}")

    if report.saves:
        lines.append("")
        lines.append(f"Saves Scanned ({len(report.saves)}):")
        for s in report.saves:
            sc = " + .d2rl" if s.get("sidecar_d2rl") else ""
            lines.append(f"  - {s['file']}{sc}: {s['format']} -> {s.get('action', '')}")

    other = [f for f in report.findings if f.severity not in ("blocker", "server-pr") and f.area != "plugins"]
    if other:
        lines.append("")
        lines.append(f"Other Findings ({len(other)}):")
        for f in other:
            lines.append(f"  [{f.severity.upper()}/{f.provenance}] ({f.tier}) {f.area}: {f.message}")
            if f.detail:
                lines.append(f"      {f.detail}")

    return "\n".join(lines) + "\n"


def _configure_parser(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("mod_dir", type=Path, help="D2RLoader mod folder (<game>/mods/<Mod>/, <Mod>.mpq/, or data/)")
    ap.add_argument("--saves-dir", type=Path, default=None, help="optional directory of .d2s/.d2i saves to inspect")
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit machine-readable JSON report")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 if any Server/Engine PR or warning is found (default: exit 1 only on HARD BLOCKERS)",
    )


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    ap = subparsers.add_parser(
        "triage",
        help="read-only triage scanner for a D2RLoader mod folder targeting the Rust stack",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _configure_parser(ap)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="rustkit triage",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _configure_parser(ap)
    return ap


def run(args: argparse.Namespace) -> int:
    try:
        report = triage_mod(args.mod_dir, saves_dir=args.saves_dir)
    except (OSError, ValueError) as exc:
        print(f"triage: error: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_report_text(report), end="")

    if report.hard_blockers:
        return 1
    if args.strict and (report.server_engine_prs or any(f.severity == "warn" for f in report.findings)):
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
