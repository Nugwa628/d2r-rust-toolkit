"""Unit tests for rustkit.tsv (Latin-1 CRLF tables, Expansion rows, fix_formula, CLI)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rustkit import tsv
from rustkit.__main__ import main


class TableTests(unittest.TestCase):
    SAMPLE = (
        "skill\t*Id\tcharclass\tcalc1\r\n"
        "Attack\t0\t\t10\r\n"
        "Expansion\t\t\t\r\n"
        "Fire Bolt\t1\tsor\tln12\r\n"
        "Ice Bolt\t2\tsor\tln34\r\n"
    )

    def test_parse_expansion_and_case_insensitive_lookups(self) -> None:
        t = tsv.Table.parse("skills", self.SAMPLE)
        self.assertEqual(len(t.rows), 4)
        self.assertEqual(len(t.records()), 3)
        self.assertEqual(t.id_col(), 1)
        self.assertTrue(t.has_col("CHARCLASS"))
        self.assertFalse(t.has_col("missing"))

        row = t.need("fire bolt")
        self.assertEqual(t.record_id(row), 1)
        self.assertEqual(t.get(row, "CALC1"), "ln12")
        self.assertEqual(t.as_dict(row), {"skill": "Fire Bolt", "*Id": "1", "charclass": "sor", "calc1": "ln12"})
        self.assertEqual(t.as_dict(t.need("Attack"), non_empty=True), {"skill": "Attack", "*Id": "0", "calc1": "10"})

        self.assertEqual([r[0] for r in t.where(CHARCLASS="SOR")], ["Fire Bolt", "Ice Bolt"])
        self.assertIsNone(t.find("Expansion"))
        with self.assertRaises(KeyError):
            t.need("NoSuchSkill")
        with self.assertRaises(KeyError):
            t.col("NoSuchColumn")

    def test_append_clone_delete_and_id_autofill(self) -> None:
        t = tsv.Table.parse("skills", self.SAMPLE)
        added = t.append({"skill": "Nova", "charclass": "sor", "calc1": "par1"})
        self.assertEqual(t.record_id(added), 3)
        self.assertEqual(t.get(added, "*Id"), "3")

        cloned = t.clone("Nova", "Frost Nova", {"calc1": "par2"})
        self.assertEqual(t.record_id(cloned), 4)
        self.assertEqual(t.get(cloned, "*Id"), "4")
        self.assertEqual(t.get(cloned, "charclass"), "sor")
        self.assertEqual(t.get(cloned, "calc1"), "par2")

        with self.assertRaises(KeyError):
            t.clone("Nova", "frost nova")

        t.set(cloned, "calc1", True)
        self.assertEqual(t.get(cloned, "calc1"), "1")
        t.set(cloned, "calc1", None)
        self.assertEqual(t.get(cloned, "calc1"), "")

        t.delete("Fire Bolt")
        self.assertIsNone(t.find("Fire Bolt"))
        self.assertEqual(t.record_id(t.need("Ice Bolt")), 1)

    def test_latin1_crlf_round_trip(self) -> None:
        raw_text = "name\tcode\tdesc\r\nÉpée\tepe\tLame d'été\r\n"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "weapons.txt"
            p.write_bytes(raw_text.encode("latin-1"))
            t = tsv.Table.load(p)
            self.assertEqual(t.get(t.need("épée"), "desc"), "Lame d'été")
            out_path = Path(tmp) / "weapons_out.txt"
            t.save(out_path)
            self.assertEqual(out_path.read_bytes(), raw_text.encode("latin-1"))

    def test_empty_table_parse(self) -> None:
        t = tsv.Table.parse("empty", "")
        self.assertEqual(t.header, [])
        self.assertEqual(t.rows, [])
        self.assertEqual(t.text(), "")

    def test_fix_formula(self) -> None:
        self.assertEqual(tsv.fix_formula("x*-5"), "x*(0-5)")
        self.assertEqual(tsv.fix_formula("min(0,-1*par1)"), "min(0,(0-1)*par1)")
        self.assertEqual(tsv.fix_formula("-5"), "-5")
        self.assertEqual(tsv.fix_formula("par1-5"), "par1-5")
        self.assertEqual(tsv.fix_formula("(a+b)-2"), "(a+b)-2")
        self.assertEqual(tsv.fix_formula("-3*ln12"), "(0-3)*ln12")

    def test_cli_show_and_find(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            excel = Path(tmp) / "data" / "global" / "excel"
            excel.mkdir(parents=True)
            (excel / "skills.txt").write_bytes(self.SAMPLE.encode("latin-1"))

            def cli(*args: str) -> tuple[int, str, str]:
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["tsv", *args])
                return code, out.getvalue(), err.getvalue()

            code, out, err = cli("show", "skills", "fire bolt", "--dir", tmp)
            self.assertEqual(code, 0, err)
            self.assertIn("skills 'Fire Bolt' (ID 1)", out)
            self.assertIn("calc1 = ln12", out)

            code, out, err = cli("show", str(excel / "skills.txt"), "1", "--column", "*Id", "--format", "json")
            self.assertEqual(code, 0, err)
            payload = json.loads(out)
            self.assertEqual(payload["key"], "Fire Bolt")
            self.assertEqual(payload["id"], 1)

            code, out, err = cli("find", "skills", "charclass=sor", "--dir", tmp)
            self.assertEqual(code, 0, err)
            self.assertIn("1: Fire Bolt", out)
            self.assertIn("2: Ice Bolt", out)

            self.assertEqual(cli("show", "skills", "missing", "--dir", tmp)[0], 1)
            self.assertEqual(cli("find", "skills", "charclass=bar", "--dir", tmp)[0], 1)
            self.assertEqual(cli("find", "skills", "badfilter", "--dir", tmp)[0], 2)


if __name__ == "__main__":
    unittest.main()
