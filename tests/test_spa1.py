"""Unit tests for tools/spa1.py (SpA1 v31 RGBA8 codec, header validation, stdlib PNG & lowend)."""
from __future__ import annotations

import io
import struct
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path

from tools import spa1


class TestSpa1(unittest.TestCase):
    def test_encode_decode_roundtrip_single_and_multiframe(self) -> None:
        w, h = 4, 2
        rgba = bytes((i * 17) & 0xFF for i in range(w * h * 4))
        blob = spa1.encode(w, h, rgba)
        head, decoded = spa1.decode(blob)
        self.assertEqual(head.version, 31)
        self.assertEqual(head.width, w)
        self.assertEqual(head.height, h)
        self.assertEqual(head.frame_width, w)
        self.assertEqual(head.frames, 1)
        self.assertEqual(head.data_bytes, len(rgba))
        self.assertEqual(head.tail, 4)
        self.assertEqual(decoded, rgba)

        # Multi-frame strip: 8x2 with 2 frames of width 4
        rgba2 = bytes(8 * 2 * 4)
        blob2 = spa1.encode(8, 2, rgba2, frames=2, frame_width=4)
        head2 = spa1.header(blob2)
        self.assertEqual(head2.frames, 2)
        self.assertEqual(head2.frame_width, 4)
        with self.assertRaises(ValueError):
            spa1.encode(8, 2, rgba2, frames=2)  # missing frame_width

    def test_header_validation_errors_and_lenient_bc(self) -> None:
        with self.assertRaises(ValueError):
            spa1.header(b"short")
        bad_magic = spa1.HEADER_STRUCT.pack(b"NOPE", 31, 2, 2, 2, 0, 1, 0, 0, 16, 4) + b"\x00" * 16
        with self.assertRaises(ValueError):
            spa1.header(bad_magic)
        bad_ver = spa1.HEADER_STRUCT.pack(b"SpA1", 99, 2, 2, 2, 0, 1, 0, 0, 16, 4) + b"\x00" * 16
        with self.assertRaises(ValueError):
            spa1.header(bad_ver)
        truncated = spa1.encode(2, 2, b"\x00" * 16)[:-1]
        with self.assertRaises(ValueError):
            spa1.header(truncated)

        # Lenient header accepts BC1 (version 57: 4x4 -> 1 block = 8 bytes)
        bc1 = spa1.HEADER_STRUCT.pack(b"SpA1", 57, 4, 4, 4, 0, 1, 0, 0, 8, 4) + b"\x00" * 8
        head = spa1.header_lenient(bc1)
        self.assertEqual(head.version, 57)

    def test_stdlib_png_roundtrip_and_all_filters(self) -> None:
        w, h = 4, 4
        rgba = bytes(((x * 40 + y * 20) & 0xFF) for y in range(h) for x in range(w) for _ in range(4))
        png = spa1.rgba_to_png(w, h, rgba)
        dw, dh, drgba = spa1._stdlib_png_rgba(png)
        self.assertEqual((dw, dh, drgba), (w, h, rgba))

        # Test RGB (color_type=2) with Sub filter (1) -> expanded to RGBA with alpha=255
        stride = 2 * 3
        row0 = bytes([1, 10, 20, 30, 5, 5, 5])  # pixels: (10,20,30), (15,25,35)
        ihdr = struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)
        idat = zlib.compress(row0)
        rgb_png = (
            spa1.PNG_SIGNATURE
            + spa1._png_chunk(b"IHDR", ihdr)
            + spa1._png_chunk(b"IDAT", idat)
            + spa1._png_chunk(b"IEND", b"")
        )
        rw, rh, rrgba = spa1._stdlib_png_rgba(rgb_png)
        self.assertEqual((rw, rh), (2, 1))
        self.assertEqual(rrgba, bytes([10, 20, 30, 255, 15, 25, 35, 255]))

    def test_lowend_halving_and_stdlib_fallback(self) -> None:
        # Solid 4x4 image -> 2x2 identical color
        rgba = bytes([100, 150, 200, 255] * 16)
        lw, lh, lrgba = spa1._stdlib_lowend(4, 4, rgba)
        self.assertEqual((lw, lh), (2, 2))
        self.assertEqual(lrgba, bytes([100, 150, 200, 255] * 4))

        # 1x1 clamps to 1x1
        lw1, lh1, _ = spa1.lowend(1, 1, bytes([1, 2, 3, 255]))
        self.assertEqual((lw1, lh1), (1, 1))

    def test_cli_encode_inspect_decode_lowend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rgba = bytes([255, 0, 128, 255] * 16)
            src_png = p / "icon.png"
            src_png.write_bytes(spa1.rgba_to_png(4, 4, rgba))
            spr = p / "icon.sprite"
            low = p / "icon.lowend.sprite"
            dec_png = p / "decoded.png"
            low2 = p / "icon2.lowend.sprite"

            with redirect_stdout(io.StringIO()):
                self.assertEqual(spa1.main(["encode", str(src_png), str(spr), "--lowend", str(low)]), 0)
                self.assertEqual(spa1.main(["inspect", str(spr)]), 0)
                self.assertEqual(spa1.main(["decode", str(spr), str(dec_png)]), 0)
                self.assertEqual(spa1.main(["lowend", str(spr), str(low2)]), 0)

            self.assertEqual(spa1.header(low.read_bytes()).width, 2)
            self.assertEqual(spa1.header(low2.read_bytes()).width, 2)
            self.assertEqual(spa1.png_rgba(dec_png), (4, 4, rgba))


if __name__ == "__main__":
    unittest.main()
