"""Unit tests for rustkit.export (genericized MIT d2-mod exporter with P0 safety invariants)."""
from __future__ import annotations

import io
import json
import os
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from rustkit import __main__ as cli
from rustkit import export
from tools import spa1


def _make_sample_source(root: Path) -> Path:
    data = root / "data"
    (data / "global" / "excel").mkdir(parents=True)
    (data / "global" / "excel" / "misc.txt").write_text("name\tcode\r\nPotion\thp1\r\n", encoding="latin-1")
    (data / "local" / "lng" / "strings" / "sample").mkdir(parents=True)
    (data / "local" / "lng" / "strings" / "sample" / "items.json").write_text("[]\n", encoding="utf-8")
    (data / "sample-wiki").mkdir(parents=True)
    (data / "sample-wiki" / "wiki.tsv").write_text("Topic\tText\nIntro\tHello\n", encoding="utf-8")
    # Junk files that must be stripped automatically
    (data / "global" / "excel" / "backup.bak").write_text("junk", encoding="utf-8")
    (data / "global" / "excel" / "helper.dll").write_bytes(b"MZ")
    (data / ".DS_Store").write_bytes(b"junk")
    return data


def _make_login_art(art_dir: Path) -> Path:
    art_dir.mkdir(parents=True, exist_ok=True)
    client = {
        "schemaVersion": 1,
        "login": {
            "serviceName": "Example Realm",
            "backdrop": {"sprite": "assets/backdrop.sprite", "frame": 0, "fit": "cover"},
            "logo": {"sprite": "assets/logo.sprite", "frame": 0, "scale": 1.0},
        },
    }
    (art_dir / "client.json").write_text(json.dumps(client, indent=2), encoding="utf-8")
    px = bytes([10, 20, 30, 255] * 16)  # 4x4 RGBA
    png = spa1.rgba_to_png(4, 4, px)
    (art_dir / "backdrop.png").write_bytes(png)
    (art_dir / "logo.png").write_bytes(png)
    return art_dir


class TestExport(unittest.TestCase):
    def test_copy_and_hardlink_export_with_wiki_and_junk_strip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = _make_sample_source(base / "src")
            out = base / "out" / "sample-mod"

            used = export.export(
                src,
                out,
                mod_id="sample-mod",
                name="Sample Mod",
                version="1.2.3",
                data_profile="d2r34-extended",
                game_rules="classic-113c",
                mode="copy",
            )
            self.assertEqual(used["copy"], 3)
            self.assertEqual(used["hardlink"], 0)
            mod_toml = (out / "mod.toml").read_text(encoding="utf-8")
            self.assertTrue(mod_toml.startswith(export.OWNERSHIP_HEADER))
            meta = tomllib.loads(mod_toml)
            self.assertEqual(meta["id"], "sample-mod")
            self.assertEqual(meta["data_profile"], "d2r34-extended")
            self.assertEqual(meta["game_rules"], "classic-113c")
            self.assertEqual(meta["reference_panels"][0]["file"], "data/sample-wiki/wiki.tsv")
            self.assertFalse((out / "data" / "global" / "excel" / "backup.bak").exists())
            self.assertFalse((out / "data" / "global" / "excel" / "helper.dll").exists())
            self.assertFalse((out / "data" / ".DS_Store").exists())

            # Re-exporting over an owned package with hardlink mode succeeds atomically
            used2 = export.export(
                src,
                out,
                mod_id="sample-mod",
                name="Sample Mod",
                version="1.2.4",
                mode="hardlink",
                wiki_panel="none",
            )
            self.assertEqual(used2["copy"] + used2["hardlink"], 3)
            meta2 = tomllib.loads((out / "mod.toml").read_text(encoding="utf-8"))
            self.assertEqual(meta2["version"], "1.2.4")
            self.assertNotIn("reference_panels", meta2)

    def test_ownership_guard_refuses_foreign_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = _make_sample_source(base / "src")
            out = base / "foreign"
            out.mkdir()
            (out / "mod.toml").write_text('id = "hand-written"\nname = "Hand"\nversion = "0.1.0"\n', encoding="utf-8")

            with self.assertRaises(export.ExportError) as ctx:
                export.export(src, out, mod_id="sample-mod")
            self.assertIn("refusing to replace", str(ctx.exception))
            self.assertIn("hand-written", (out / "mod.toml").read_text(encoding="utf-8"))

    def test_symlink_rejection_in_source_escape_and_ancestors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            secret = base / "outside.txt"
            secret.write_text("secret", encoding="utf-8")

            # 1. Escaping file symlink inside source
            src1 = _make_sample_source(base / "src1")
            (src1 / "global" / "excel" / "escape.txt").symlink_to(secret)
            with self.assertRaises(export.ExportError) as ctx:
                export.export(src1, base / "out1", mod_id="s1")
            self.assertIn("escapes source root", str(ctx.exception))

            # 2. Internal symlink inside source
            src2 = _make_sample_source(base / "src2")
            (src2 / "global" / "excel" / "internal.txt").symlink_to(src2 / "global" / "excel" / "misc.txt")
            with self.assertRaises(export.ExportError) as ctx:
                export.export(src2, base / "out2", mod_id="s2")
            self.assertIn("unsupported symlink", str(ctx.exception))

            # 3. Symlink ancestor on --out
            src3 = _make_sample_source(base / "src3")
            real_out_parent = base / "real_out"
            real_out_parent.mkdir()
            link_parent = base / "link_out"
            link_parent.symlink_to(real_out_parent)
            with self.assertRaises(export.ExportError) as ctx:
                export.export(src3, link_parent / "pkg", mod_id="s3")
            self.assertIn("must not traverse a symlink", str(ctx.exception))

            # 4. Overlap refusal
            with self.assertRaises(export.ExportError) as ctx:
                export.export(src3, src3 / "nested_out", mod_id="s4")
            self.assertIn("must not contain each other", str(ctx.exception))

    def test_case_insensitive_file_and_dir_collisions_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = _make_sample_source(base / "src_file_coll")
            (src / "global" / "excel" / "MISC.txt").write_text("dup", encoding="latin-1")
            with self.assertRaises(export.ExportError) as ctx:
                export.export(src, base / "out1", mod_id="coll1")
            self.assertIn("collide case-insensitively", str(ctx.exception))

            src2 = _make_sample_source(base / "src_dir_coll")
            (src2 / "Global").write_text("file named Global vs dir global", encoding="utf-8")
            with self.assertRaises(export.ExportError) as ctx:
                export.export(src2, base / "out2", mod_id="coll2")
            self.assertIn("collide case-insensitively", str(ctx.exception))

    def test_normalize_virtual_path_rules(self) -> None:
        self.assertEqual(export.normalize_virtual_path("Global/Excel/Misc.TXT"), "global/excel/misc.txt")
        for bad in ("", "/abs/path", "a\\b", "C:/foo", "a//b", "a/../b", "a/./b", "bad\x01name"):
            with self.assertRaises(ValueError):
                export.normalize_virtual_path(bad)

    def test_login_art_and_verify_only_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = _make_sample_source(base / "src")
            art = _make_login_art(base / "art")
            out = base / "pkg"

            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = cli.main(
                    [
                        "export",
                        "--id",
                        "example-mod",
                        "--name",
                        "Example Mod",
                        "--version",
                        "0.2.0",
                        "--source",
                        str(src),
                        "--out",
                        str(out),
                        "--login-art",
                        str(art),
                        "--require-login",
                    ]
                )
            self.assertEqual(rc, 0, out_buf.getvalue())
            self.assertTrue((out / "client.json").is_file())
            self.assertTrue((out / "assets" / "backdrop.sprite").is_file())
            self.assertTrue((out / "assets" / "logo.sprite").is_file())

            # --verify-only passes on intact package
            out_buf2 = io.StringIO()
            with redirect_stdout(out_buf2):
                rc2 = cli.main(["export", "--verify-only", "--out", str(out), "--require-login"])
            self.assertEqual(rc2, 0, out_buf2.getvalue())

            # Adding an unreferenced file under assets/ causes verify to fail
            (out / "assets" / "stray.sprite").write_bytes(b"stray")
            err_buf = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_buf):
                rc3 = cli.main(["export", "--verify-only", "--out", str(out), "--require-login"])
            self.assertEqual(rc3, 1)
            self.assertIn("does not reference", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
