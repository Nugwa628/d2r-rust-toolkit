"""Unit tests for rustkit.triage (Track B D2RLoader mod triage scanner)."""
from __future__ import annotations

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from rustkit import __main__ as cli
from rustkit import triage


def _write_tsv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["\t".join(header)] + ["\t".join(r) for r in rows]
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))


def _build_minimal_pe_with_rcdata(abi_value: int, extra_strings: bytes = b"") -> bytes:
    """Construct a minimal valid PE32+ binary containing RT_RCDATA ID 1001 with DWORD abi_value."""
    # DOS header (64 bytes) with e_lfanew = 0x40
    dos = bytearray(0x40)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, 0x40)

    # PE signature + COFF header (24 bytes) + Optional header PE32+ (240 bytes) + 1 section header (40 bytes)
    pe_sig = b"PE\x00\x00"
    coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 240, 0x2002)
    opt = bytearray(240)
    struct.pack_into("<H", opt, 0, 0x20B)  # PE32+
    # DataDirectory[2] (Resource) at opt + 112 + 16 = opt + 128
    rsrc_rva = 0x2000
    rsrc_raw = 0x200
    # Build .rsrc section:
    # Level 1 dir (off 0): 1 ID entry -> type 10 (RT_RCDATA), subdir at 24
    # Level 2 dir (off 24): 1 ID entry -> id 1001, subdir at 48
    # Level 3 dir (off 48): 1 ID entry -> lang 1033, data entry at 72
    # Data entry (off 72): payload RVA = rsrc_rva + 88, size = 4
    # Payload (off 88): <I abi_value
    rsrc = bytearray()
    rsrc += struct.pack("<IIHHHH", 0, 0, 0, 0, 0, 1)
    rsrc += struct.pack("<II", 10, 0x8000_0000 | 24)
    rsrc += struct.pack("<IIHHHH", 0, 0, 0, 0, 0, 1)
    rsrc += struct.pack("<II", 1001, 0x8000_0000 | 48)
    rsrc += struct.pack("<IIHHHH", 0, 0, 0, 0, 0, 1)
    rsrc += struct.pack("<II", 1033, 72)
    rsrc += struct.pack("<IIII", rsrc_rva + 88, 4, 0, 0)
    rsrc += struct.pack("<I", abi_value)
    rsrc += extra_strings

    struct.pack_into("<II", opt, 128, rsrc_rva, len(rsrc))
    sec = struct.pack("<8sIIIIIIHHI", b".rsrc\x00\x00\x00", len(rsrc), rsrc_rva, len(rsrc), rsrc_raw, 0, 0, 0, 0, 0x40000040)

    headers = bytes(dos) + pe_sig + coff + bytes(opt) + sec
    pad = b"\x00" * (rsrc_raw - len(headers))
    return headers + pad + bytes(rsrc)


class TestTriage(unittest.TestCase):
    def test_minimal_vanilla_mod(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp) / "MyVanillaMod"
            data = mod / "MyVanillaMod.mpq" / "data"
            excel = data / "global" / "excel"
            (mod / "modinfo.json").parent.mkdir(parents=True, exist_ok=True)
            (mod / "modinfo.json").write_text(json.dumps({"name": "MyVanillaMod", "savepath": "MyVanillaMod/"}), encoding="utf-8")
            (data / "global").mkdir(parents=True, exist_ok=True)
            (data / "global" / "dataversionbuild.txt").write_text("93847\n", encoding="utf-8")
            _write_tsv(excel / "itemstatcost.txt", ["Stat", "*ID"], [[f"stat_{i}", str(i)] for i in range(400)])
            _write_tsv(excel / "experience.txt", ["Level", "Amazon"], [["MaxLvl", "99"], ["0", "0"], ["99", "3520485254"]])

            rep = triage.triage_mod(mod)
            self.assertEqual(rep.recommended_data_profile, "d2r34-vanilla")
            self.assertEqual(rep.recommended_data_profile_provenance, "UPSTREAM")
            self.assertEqual(rep.recommended_game_rules, "d2r34")
            self.assertEqual(rep.hard_blockers, [])
            self.assertEqual(rep.identity["dataversionbuild"], "93847")

    def test_stat_count_extended_and_hard_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 539 rows -> FORK d2r34-extended, no blocker
            mod_ok = Path(tmp) / "ext_mod"
            _write_tsv(
                mod_ok / "data" / "global" / "excel" / "itemstatcost.txt",
                ["Stat", "*ID"],
                [[f"s{i}", str(i)] for i in range(539)],
            )
            rep_ok = triage.triage_mod(mod_ok)
            self.assertEqual(rep_ok.recommended_data_profile, "d2r34-extended")
            self.assertEqual(rep_ok.recommended_data_profile_provenance, "FORK")
            self.assertEqual(rep_ok.hard_blockers, [])

            # 1023 rows (IDs 0..=1022) -> valid FORK d2r34-extended boundary, NO hard blocker
            mod_max_ok = Path(tmp) / "max_ext_ok"
            _write_tsv(
                mod_max_ok / "data" / "global" / "excel" / "itemstatcost.txt",
                ["Stat", "*ID"],
                [[f"s{i}", str(i)] for i in range(1023)],
            )
            rep_max_ok = triage.triage_mod(mod_max_ok)
            self.assertEqual(rep_max_ok.recommended_data_profile, "d2r34-extended")
            self.assertEqual(rep_max_ok.hard_blockers, [])

            # Sparse explicit *ID > 1022 with < 1023 rows -> HARD BLOCKER
            mod_sparse = Path(tmp) / "sparse_id_blocker"
            _write_tsv(
                mod_sparse / "data" / "global" / "excel" / "itemstatcost.txt",
                ["Stat", "*ID"],
                [["s0", "0"], ["s_high", "1025"]],
            )
            rep_sparse = triage.triage_mod(mod_sparse)
            self.assertEqual(len(rep_sparse.hard_blockers), 1)
            self.assertIn("1025", rep_sparse.hard_blockers[0]["message"])

            # 1024 rows (max ID 1023 == 0x3FF terminator) -> HARD BLOCKER (> 1022)
            mod_block = Path(tmp) / "too_many_stats"
            _write_tsv(
                mod_block / "data" / "global" / "excel" / "itemstatcost.txt",
                ["Stat", "*ID"],
                [[f"s{i}", str(i)] for i in range(1024)],
            )
            rep_block = triage.triage_mod(mod_block)
            self.assertEqual(rep_block.recommended_data_profile, "d2r34-extended")
            self.assertEqual(len(rep_block.hard_blockers), 1)
            self.assertIn("1022", rep_block.hard_blockers[0]["message"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["triage", str(mod_block), "--json"])
            self.assertEqual(rc, 1)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(len(parsed["hard_blockers"]), 1)

    def test_extended_triggers_levels_affixes_huffman_and_d2rloader_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp) / "big_mod"
            excel = mod / "data" / "global" / "excel"
            cfg = mod / "d2rloader" / "config"
            cfg.mkdir(parents=True)
            (cfg / "d2rloader.toml").write_text(
                '[d2rcore.save_format]\nmode = "extended"\n[d2rcore.stash]\nadd_shared_tabs = 4\n',
                encoding="utf-8",
            )
            (mod / "d2rloader" / "metadata.json").write_text(
                json.dumps({"schemaVersion": 1, "namespace": "custom-ns"}), encoding="utf-8"
            )
            _write_tsv(excel / "experience.txt", ["Level", "Amazon"], [["MaxLvl", "120"]])
            _write_tsv(excel / "misc.txt", ["name", "code", "AdvancedStashStackable"], [["Orb", "!@A", "1"]])
            _write_tsv(excel / "uniqueitems.txt", ["index"], [[f"u{i}"] for i in range(4100)])
            _write_tsv(excel / "magicprefix.txt", ["Name"], [[f"p{i}"] for i in range(2050)])

            rep = triage.triage_mod(mod)
            self.assertEqual(rep.recommended_data_profile, "d2r34-extended")
            self.assertEqual(rep.identity["namespace"], "custom-ns")
            self.assertEqual(rep.identity["add_shared_tabs"], 4)
            self.assertEqual(rep.identity["advanced_stash_stackable_items"], 1)
            trig_text = " ".join(rep.extended_triggers)
            self.assertIn("d2rloader.toml", trig_text)
            self.assertIn("MaxLvl = 120", trig_text)
            self.assertIn("Huffman", trig_text)
            self.assertIn("uniqueitems.txt", trig_text)
            self.assertIn("magicprefix.txt", trig_text)

    def test_skills_missiles_cube_itemtypes_and_bin_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp) / "rules_mod"
            excel = mod / "data" / "global" / "excel"
            excel.mkdir(parents=True)
            (excel / "skills.bin").write_bytes(b"\x00\x01\x02\x03")
            _write_tsv(
                excel / "skills.txt",
                ["skill", "srvdofunc", "srvstfunc", "cltdofunc", "cltstfunc"],
                [
                    ["TownPortal", "109", "", "", ""],  # allowed for townportal
                    ["CustomDo", "175", "", "", ""],  # custom srvdofunc 172..190
                    ["MoveOnly", "", "71", "", ""],  # classic-113c Move Only
                    ["CustomStart", "", "75", "", ""],  # custom srvstfunc 72..90
                    ["CustomClt", "", "", "115", ""],  # custom cltdofunc 110..129
                    ["PoisonSkill", "109", "64", "", "82"],  # POISON 1.13c slots
                ],
            )
            _write_tsv(
                excel / "missiles.txt",
                ["Missile", "pSrvDoFunc", "pSrvHitFunc"],
                [["CustomMiss", "180", "65"]],
            )
            _write_tsv(
                excel / "cubemain.txt",
                ["description", "op"],
                [["Supported", "27"], ["Supported2", "28"], ["SigmaOp", "35"]],
            )
            # Build itemtypes with intentional misalignment (put warl at 0 instead of 67)
            _write_tsv(excel / "itemtypes.txt", ["ItemType", "Code"], [["Warlock", "warl"], ["Rune", "rune"]])
            _write_tsv(excel / "gems.txt", ["name", "letter"], [["Great Rune No", "No"], ["Great Rune On", "On"]])

            rep = triage.triage_mod(mod)
            self.assertEqual(rep.recommended_game_rules, "classic-113c")
            areas = {f.area for f in rep.findings}
            self.assertIn("excel", areas)  # .bin warning
            self.assertIn("skills", areas)
            self.assertIn("missiles", areas)
            self.assertIn("cubemain", areas)
            self.assertIn("itemtypes", areas)
            self.assertIn("strings", areas)  # gems.txt No/On collision
            pr_areas = {pr["area"] for pr in rep.server_engine_prs}
            self.assertEqual(pr_areas, {"skills", "missiles", "cubemain"})

    def test_hygiene_strings_ds1edit_and_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp) / "full_mod"
            data = mod / "data"
            # Namespaced strings + d2r: override
            ns_dir = data / "local" / "lng" / "strings" / "mymod"
            ns_dir.mkdir(parents=True)
            (ns_dir / "items.json").write_text(
                json.dumps([{"id": 1, "Key": "d2r:OptionsHD", "enUS": "Options"}]), encoding="utf-8"
            )
            # Case collision, junk, symlink, DS1EDIT_ marker
            tiles = data / "global" / "tiles"
            tiles.mkdir(parents=True)
            (tiles / "Map.ds1").write_bytes(b"\x12\x00\x00\x00DS1EDIT_WRKSPC_TILE_X\x00")
            (tiles / "dup.txt").write_text("a", encoding="utf-8")
            (tiles / "DUP.txt").write_text("b", encoding="utf-8")
            (tiles / "leftover.bak").write_text("junk", encoding="utf-8")
            (tiles / "link.txt").symlink_to(tiles / "dup.txt")

            # Plugins with PE RCDATA 1001 ABI 4 & 5 + heuristics
            plugs = mod / "d2rloader" / "plugins"
            plugs.mkdir(parents=True)
            (plugs / "d2rl-auto-belt-refill.dll").write_bytes(_build_minimal_pe_with_rcdata(4))
            (plugs / "d2rl-enemy-health-bars.dll").write_bytes(_build_minimal_pe_with_rcdata(5))
            (plugs / "Controller QOL Updates.dll").write_bytes(_build_minimal_pe_with_rcdata(4))
            (plugs / "sound_guard.dll").write_bytes(_build_minimal_pe_with_rcdata(4))
            (plugs / "my_custom_hud.dll").write_bytes(
                _build_minimal_pe_with_rcdata(5, b"\x00dxgi.dll\x00ImGui::Begin\x00")
            )

            rep = triage.triage_mod(mod)
            messages = "\n".join(f.message for f in rep.findings)
            self.assertIn("namespaced string dir", messages)
            self.assertIn("case-insensitive path collision", messages)
            self.assertIn("symlink", messages)
            self.assertIn("junk file", messages)
            self.assertIn("DS1EDIT_*", messages)

            by_file = {p["file"]: p for p in rep.plugins}
            self.assertEqual(by_file["d2rl-auto-belt-refill.dll"]["abi_version"], 4)
            self.assertEqual(by_file["d2rl-auto-belt-refill.dll"]["category"], "tier3-builtin")
            self.assertEqual(by_file["d2rl-enemy-health-bars.dll"]["abi_version"], 5)
            self.assertEqual(by_file["d2rl-enemy-health-bars.dll"]["category"], "tier2-community-wasm")
            self.assertEqual(by_file["Controller QOL Updates.dll"]["category"], "tier2-community-wasm-arr")
            self.assertIn("ALL RIGHTS RESERVED", by_file["Controller QOL Updates.dll"]["license_note"])
            self.assertEqual(by_file["sound_guard.dll"]["category"], "drop-obsolete")
            self.assertEqual(by_file["my_custom_hud.dll"]["category"], "unknown-overlay-dll")
            self.assertIn("ImGui", by_file["my_custom_hud.dll"]["heuristics"])

    def test_saves_dir_inspection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp) / "save_mod"
            (mod / "data" / "global" / "excel").mkdir(parents=True)
            saves = Path(tmp) / "saves"
            saves.mkdir()
            (saves / "classic.d2s").write_bytes(struct.pack("<II", 0xAA55AA55, 96) + b"\x00" * 16)
            (saves / "retail.d2s").write_bytes(struct.pack("<II", 0xAA55AA55, 105) + b"\x00" * 16)
            (saves / "offline_ext.d2s").write_bytes(struct.pack("<II", 0xAA55AA55, 0x4452_0005) + b"\x00" * 16)
            (saves / "offline_ext.d2s.d2rl").write_bytes(b"D2RL" + b"\x00" * 44)
            (saves / "rust_ext.d2s").write_bytes(struct.pack("<II", 0xAA55AA55, 0x5844_0069) + b"\x00" * 16)
            (saves / "shared.d2i").write_bytes(struct.pack("<III", 0xAA55AA55, 2, 0x4452_0005) + b"\x00" * 16)

            rep = triage.triage_mod(mod, saves_dir=saves)
            self.assertEqual(rep.recommended_data_profile, "d2r34-extended")
            by_name = {s["file"]: s for s in rep.saves}
            self.assertIn("classic-114d", by_name["classic.d2s"]["format"])
            self.assertIn("retail-d2r", by_name["retail.d2s"]["format"])
            self.assertIn("05 'RD'", by_name["offline_ext.d2s"]["format"])
            self.assertTrue(by_name["offline_ext.d2s"]["sidecar_d2rl"])
            self.assertIn("0x5844_0069", by_name["rust_ext.d2s"]["format"])
            self.assertIn("05 'RD'", by_name["shared.d2i"]["format"])

            text = triage.format_report_text(rep)
            self.assertIn("Saves Scanned (5):", text)


if __name__ == "__main__":
    unittest.main()
