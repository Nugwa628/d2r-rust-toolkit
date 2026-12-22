"""Unit tests for tools/drlg_parity.py."""
from __future__ import annotations

import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tools import drlg_parity


def _snap(
    level: int,
    seed: int,
    diff: int,
    *,
    status: str = "ok",
    rect: list[int] | None = None,
    drlg_type: int = 1,
    collision: str = "0x1234",
    rooms: list[dict] | None = None,
    warps: list[dict] | None = None,
    extra: dict | None = None,
) -> str:
    obj = {
        "level": level,
        "seed": seed,
        "diff": diff,
        "status": status,
        "rect": rect or [0, 0, 80, 80],
        "drlg_type": drlg_type,
        "collision_fnv1a64": collision,
        "rooms": rooms if rooms is not None else [
            {"x": 0, "y": 0, "w": 8, "h": 8, "preset_def": 10, "ds1": "a.ds1", "variant": 0, "flags": 1},
            {"x": 8, "y": 0, "w": 8, "h": 8, "preset_def": 11, "ds1": "b.ds1", "variant": 1, "flags": 0},
        ],
        "warps": warps if warps is not None else [{"x": 4, "y": 4, "dest": 2}],
    }
    if extra:
        obj.update(extra)
    return json.dumps(obj)


class TestDrlgParity(unittest.TestCase):
    def test_seed_zero_rejection(self) -> None:
        for bad in ("0", "0..64", "0..=10", "1,0,5", "-1..5", ""):
            with self.assertRaises(drlg_parity.UsageError):
                drlg_parity.validate_seeds_spec(bad)
        for ok in ("1", "1..64", "1..=64", "1,5,10..20"):
            drlg_parity.validate_seeds_spec(ok)

        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(err):
            s = Path(tmp) / "s.jsonl"
            e = Path(tmp) / "e.jsonl"
            s.write_text("", encoding="utf-8")
            e.write_text("", encoding="utf-8")
            rc = drlg_parity.main(["--server-jsonl", str(s), "--engine-jsonl", str(e), "--seeds", "0..10"])
        self.assertEqual(rc, 2)
        self.assertIn("ZeroSeed", err.getvalue())

    def test_offline_match_ignores_order_and_x_keys(self) -> None:
        rooms_a = [
            {"x": 0, "y": 0, "w": 8, "h": 8, "preset_def": 10, "ds1": "a.ds1", "variant": 0, "flags": 1},
            {"x": 8, "y": 0, "w": 8, "h": 8, "preset_def": 11, "ds1": "b.ds1", "variant": 1, "flags": 0},
        ]
        rooms_b = list(reversed(rooms_a))
        with tempfile.TemporaryDirectory() as tmp:
            s = Path(tmp) / "server.jsonl"
            e = Path(tmp) / "engine.jsonl"
            s.write_text(
                "\n".join([
                    _snap(2, 1, 0, rooms=rooms_a, extra={"x_debug": "server"}),
                    _snap(3, 1, 0, status="skipped"),
                ]) + "\n",
                encoding="utf-8",
            )
            e.write_text(
                "\n".join([
                    _snap(2, 1, 0, rooms=rooms_b, extra={"x_debug": "engine"}),
                    _snap(3, 1, 0, status="skipped"),
                ]) + "\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc = drlg_parity.main(["--server-jsonl", str(s), "--engine-jsonl", str(e)])
            self.assertEqual(rc, 0)
            self.assertIn("ok=1 mismatch=0 skipped=1 error=0", out.getvalue())

    def test_room_geom_and_preset_ds1_diffs_and_vanilla_reference(self) -> None:
        s_rooms = [
            {"x": 0, "y": 0, "w": 8, "h": 8, "preset_def": 10, "ds1": "a.ds1", "variant": 0, "flags": 1},
            {"x": 8, "y": 0, "w": 8, "h": 8, "preset_def": 11, "ds1": "b.ds1", "variant": 1, "flags": 0},
        ]
        e_rooms = [
            {"x": 0, "y": 0, "w": 8, "h": 8, "preset_def": 10, "ds1": "a_alt.ds1", "variant": 0, "flags": 1},
            {"x": 16, "y": 0, "w": 8, "h": 8, "preset_def": 11, "ds1": "b.ds1", "variant": 1, "flags": 0},
        ]
        geom, preset = drlg_parity.diff_rooms(s_rooms, e_rooms)
        self.assertEqual(geom, 2)
        self.assertEqual(preset, 1)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            # Level 2 has only a collision diff (also present in vanilla); Level 5 has a new mod regression
            s_path = p / "s.jsonl"
            e_path = p / "e.jsonl"
            s_path.write_text(
                "\n".join([
                    _snap(2, 1, 0, collision="0xaaa"),
                    _snap(5, 1, 0, rooms=s_rooms),
                ]) + "\n",
                encoding="utf-8",
            )
            e_path.write_text(
                "\n".join([
                    _snap(2, 1, 0, collision="0xbbb"),
                    _snap(5, 1, 0, rooms=e_rooms),
                ]) + "\n",
                encoding="utf-8",
            )
            vanilla_tsv = p / "vanilla.tsv"
            drlg_parity.write_tsv(
                str(vanilla_tsv),
                [
                    {
                        **dict.fromkeys(drlg_parity.REPORT_COLS, 0),
                        "level": 2,
                        "name": "Blood Moor",
                        "total": 1,
                        "mismatch": 1,
                        "collision_diff": 1,
                    },
                    {
                        **dict.fromkeys(drlg_parity.REPORT_COLS, 0),
                        "level": 5,
                        "name": "Cave",
                        "total": 1,
                        "ok": 1,
                    },
                ],
            )
            out_tsv = p / "report.tsv"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = drlg_parity.main([
                    "--server-jsonl", str(s_path),
                    "--engine-jsonl", str(e_path),
                    "--vanilla-tsv", str(vanilla_tsv),
                    "--out-tsv", str(out_tsv),
                ])
            self.assertEqual(rc, 1)
            self.assertIn("regressions=1 baseline_known=1", buf.getvalue())
            self.assertTrue(out_tsv.is_file())

    def test_live_mode_with_fake_binaries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            script = p / "fake_snap.py"
            line = _snap(1, 1, 0)
            script.write_text(
                f"#!{sys.executable}\nimport sys\nprint({line!r})\n",
                encoding="utf-8",
            )
            os.chmod(script, stat.S_IRWXU)
            levels_tsv = p / "levels.tsv"
            levels_tsv.write_text("level\tname\tact\tdrlg_type\tnew_ds1\tremade\tflat\n1\tRogue Encampment\t1\t2\t0\t0\t1\n", encoding="utf-8")
            saved_s = p / "saved_s.jsonl"
            out_tsv = p / "live_report.tsv"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = drlg_parity.main([
                    "--server-bin", str(script),
                    "--engine-bin", str(script),
                    "--seeds", "1..2",
                    "--levels-tsv", str(levels_tsv),
                    "--save-server-jsonl", str(saved_s),
                    "--out-tsv", str(out_tsv),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(saved_s.is_file())
            self.assertIn("Rogue Encampment", out_tsv.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
