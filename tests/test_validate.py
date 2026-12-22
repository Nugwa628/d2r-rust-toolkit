"""Unit tests for rustkit.validate (profile ceilings, slot_contract, cube ops, BBE formulas, refs)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rustkit import validate
from rustkit.__main__ import main

COMP_DESC = 'Comma "," separated inputs. For a list of possible component inputs, see the $!compcode!$ file.'
GUIDE = {
    "monstats2": [
        {"name": "Id", "type": {"type": "text"}},
        {
            "name": "COMPv",
            "altNames": ["HDv", "TRv", "RHv", "LHv", "SHv"],
            "type": {"type": "parse", "description": COMP_DESC},
        },
    ],
    "books": [{"name": "Name", "type": {"type": "string"}}],
    "monstats": [{"name": "Id", "type": {"type": "text"}}, {"name": "NameStr", "type": {"type": "string"}}],
    "skills": [
        {"name": "skill", "type": {"type": "text"}},
        {"name": "srvdofunc", "type": {"type": "int"}},
        {"name": "calc1", "type": {"type": "parse", "description": "Skill scope BBE formula."}},
        {
            "name": "ItemTarget",
            "type": {"type": "int"},
            "d2rExcel": {"validation": {"type": "table", "tableModelColumn": 0, "tableStartRow": 1}},
            "table": [["Code", "Name"], ["0 (or empty)", "Attacker"], ["1", "Caster"], ["4", "Fallback"]],
        },
    ],
}


class ValidateRustStackTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _write_tables(self, tables: dict[str, str], *, with_guide: bool = False) -> tuple[Path, Path | None]:
        data_dir = self.tmp / "data"
        excel = data_dir / "global" / "excel"
        excel.mkdir(parents=True, exist_ok=True)
        for name, content in tables.items():
            (excel / f"{name}.txt").write_text(content, encoding="latin-1")
        guide_dir = None
        if with_guide:
            guide_dir = self.tmp / "guide"
            guide_dir.mkdir(parents=True, exist_ok=True)
            for name, fields in GUIDE.items():
                (guide_dir / f"{name}.js").write_text("var x = " + json.dumps({"fields": fields}) + ";", encoding="utf-8")
        return data_dir, guide_dir

    def test_profile_resolution_and_aliases(self) -> None:
        self.assertEqual(validate.resolve_profile("1.14d").name, "legacy-114d")
        self.assertEqual(validate.resolve_profile("d2r34").name, "d2r34-vanilla")
        self.assertEqual(validate.resolve_profile("extended").name, "d2r34-extended")
        with self.assertRaises(ValueError):
            validate.resolve_profile("unknown-profile")

    def test_profile_ceilings_itemstatcost_states_and_maxlvl(self) -> None:
        # 512 stats (max ID 511), 256 states, MaxLvl 120
        isc_rows = ["Stat\t*ID"] + [f"stat_{i}\t{i}" for i in range(512)]
        state_rows = ["state\t*ID"] + [f"st_{i}\t{i}" for i in range(256)]
        exp_rows = ["Level\tAmazon\tSorceress", "MaxLvl\t120\t120"]
        data_dir, _ = self._write_tables(
            {
                "itemstatcost": "\r\n".join(isc_rows) + "\r\n",
                "states": "\r\n".join(state_rows) + "\r\n",
                "experience": "\r\n".join(exp_rows) + "\r\n",
            }
        )

        # legacy-114d: all 3 fail (stat > 510, states > 255, MaxLvl > 99)
        rep_legacy = validate.validate(data_dir, profile="legacy-114d")
        err_tables = {f.table for f in rep_legacy.errors}
        self.assertEqual(err_tables, {"itemstatcost", "states", "experience"})

        # d2r34-vanilla: states passes (<= 512), itemstatcost & experience fail
        rep_van = validate.validate(data_dir, profile="d2r34-vanilla")
        self.assertEqual({f.table for f in rep_van.errors}, {"itemstatcost", "experience"})

        # d2r34-extended: all 3 pass (stat <= 1022, states <= 512, MaxLvl <= 127)
        rep_ext = validate.validate(data_dir, profile="d2r34-extended")
        self.assertEqual(rep_ext.errors, [])

        # Exceed extended ceilings: stat ID 1023, 513 states, MaxLvl 128
        isc_over = ["Stat\t*ID", "bigstat\t1023"]
        states_over = ["state"] + [f"s{i}" for i in range(513)]
        exp_over = ["Level\tAmazon", "MaxLvl\t128"]
        data_over, _ = self._write_tables(
            {
                "itemstatcost": "\r\n".join(isc_over) + "\r\n",
                "states": "\r\n".join(states_over) + "\r\n",
                "experience": "\r\n".join(exp_over) + "\r\n",
            }
        )
        rep_over = validate.validate(data_over, profile="d2r34-extended")
        self.assertEqual({f.table for f in rep_over.errors}, {"itemstatcost", "states", "experience"})

    def test_slot_contract_and_cube_ops_need_rust_extension(self) -> None:
        data_dir, _ = self._write_tables(
            {
                "skills": (
                    "skill\tsrvdofunc\tsrvstfunc\r\n"
                    "CustomDo\t175\t10\r\n"
                    "NormalSkill\t152\t71\r\n"
                ),
                "missiles": (
                    "Missile\tpSrvHitFunc\r\n"
                    "CustomMiss\t180\r\n"
                    "PlainMiss\t14\r\n"
                ),
                "cubemain": (
                    "description\top\r\n"
                    "Valid1\t14\r\n"
                    "Valid27\t27\r\n"
                    "Valid28\t28\r\n"
                    "CustomOp\t35\r\n"
                    "BadOp\tnotanint\r\n"
                ),
            }
        )
        rep = validate.validate(data_dir, profile="d2r34-extended")
        self.assertEqual(len(rep.errors), 1)
        self.assertEqual(rep.errors[0].table, "cubemain")

        ext_tables = sorted((f.table, f.column) for f in rep.plugin)
        self.assertEqual(ext_tables, [("cubemain", "op"), ("missiles", "pSrvHitFunc"), ("skills", "srvdofunc")])
        md = rep.to_markdown()
        self.assertIn("## Needs Rust server/engine extension", md)
        self.assertNotIn("D2RLoader", md)

    def test_bbe_formulas_and_cross_table_refs_without_guide(self) -> None:
        long_formula = "1+" * 130 + "1"
        data_dir, _ = self._write_tables(
            {
                "skillcalc": "code\r\nln12\r\npar1\r\n",
                "missiles": "Missile\r\nfirebolt\r\n",
                "skills": (
                    "skill\tsrvmissile\tcalc1\r\n"
                    "GoodSkill\tfirebolt\tmin(0,(0-1)*par1)\r\n"
                    "BadNeg\tfirebolt\tmin(0,-1*par1)\r\n"
                    f"TooLong\tfirebolt\t{long_formula}\r\n"
                    "BadRef\tno_such_missile\tbadfunc(par1)\r\n"
                ),
            }
        )
        rep = validate.validate(data_dir, profile="d2r34-vanilla")
        msgs = [f.message for f in rep.errors]
        self.assertTrue(any("bare negative literal" in m for m in msgs), msgs)
        self.assertTrue(any("longer than 255 bytes" in m for m in msgs), msgs)
        self.assertTrue(any("unknown formula function" in m for m in msgs), msgs)
        self.assertTrue(any("no missiles.Missile: no_such_missile" in m for m in msgs), msgs)

    def test_guide_checks_and_namespaced_strings(self) -> None:
        data_dir, guide_dir = self._write_tables(
            {
                "compcode": "code\r\nhlm\r\nlit\r\n",
                "weapons": "name\tcode\talternategfx\r\nAxe\taxe\taxe\r\n",
                "armor": "name\tcode\talternategfx\r\nHelm\tfhl\tfhl\r\n",
                "misc": "name\tcode\talternategfx\r\nOrb\tob1\tob1\r\n",
                "monstats2": "Id\tHDv\tTRv\tRHv\tLHv\tSHv\r\nhero\thlm,fhl\tlit\taxe\tob1\t\r\nbad\tzzz\tfhl\t\t\t\r\n",
                "books": "Name\r\nTome of Town Portal\r\n",
                "monstats": "Id\tNameStr\r\nzombie\tZombie\r\nmodmob\tModKey\r\nghost\tMissingKey\r\n",
                "skills": "skill\tsrvdofunc\tItemTarget\tcalc1\r\nNova\t175\t5\t\r\nOther\t10\t6\t\r\n",
            },
            with_guide=True,
        )
        strings_dir = self.tmp / "strings"
        ns_dir = strings_dir / "examplemod"
        ns_dir.mkdir(parents=True)
        (strings_dir / "monsters.json").write_text(json.dumps([{"id": 1, "Key": "Zombie"}]), encoding="utf-8")
        (ns_dir / "custom.json").write_text(json.dumps([{"id": 2, "Key": "d2r:ModKey"}]), encoding="utf-8")

        rep = validate.validate(
            data_dir,
            guide_dir,
            strings_dir=strings_dir,
            profile="d2r34-vanilla",
            plugin_values={"skills.ItemTarget": ["5"]},
        )
        mon_errs = [f for f in rep.errors if f.table == "monstats"]
        self.assertEqual(len(mon_errs), 1)
        self.assertIn("MissingKey", mon_errs[0].message)
        sk_errs = [f for f in rep.errors if f.table == "skills"]
        self.assertEqual(len(sk_errs), 1)
        self.assertIn("6", sk_errs[0].message)
        self.assertTrue(any(f.column == "srvdofunc" for f in rep.plugin))

    def test_cli_validate_command(self) -> None:
        data_dir, _ = self._write_tables({"experience": "Level\tAmazon\r\nMaxLvl\t120\r\n"})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code_van = main(["validate", "--data", str(data_dir), "--profile", "d2r34-vanilla"])
        self.assertEqual(code_van, 1)

        out2, err2 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
            code_ext = main(["validate", "--data", str(data_dir), "--profile", "d2r34-extended"])
        self.assertEqual(code_ext, 0, err2.getvalue())
        self.assertIn("d2r34-extended", out2.getvalue())


if __name__ == "__main__":
    unittest.main()
