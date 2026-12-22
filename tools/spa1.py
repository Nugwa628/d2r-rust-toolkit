#!/usr/bin/env python3
"""SpA1 sprite codec: RGBA8 (version 31) encode, decode, header validation, and lowend halving.

MIT License — genericized for d2r-rust-toolkit.

Core SpA1 encode/decode/header inspection and basic PNG read/write + 2x2 box-filter
lowend downscaling work with Python's standard library alone. When Pillow is
installed, ``png_rgba`` uses it for full PNG color-mode support and ``lowend``
uses Lanczos resampling.
"""
from __future__ import annotations

import argparse
import io
import struct
import sys
import zlib
from pathlib import Path
from typing import NamedTuple

MAGIC = b"SpA1"
VERSION_RGBA8 = 31
HEADER_STRUCT = struct.Struct("<4sHHIIIIIIII")
TAIL_MARKER = 4
SPA1_BC1_VERSIONS = (57, 58)
SPA1_BC3_VERSIONS = (61, 62)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class Header(NamedTuple):
    version: int
    frame_width: int
    width: int
    height: int
    frames: int
    data_bytes: int
    tail: int


def encode(
    width: int,
    height: int,
    rgba: bytes,
    *,
    frames: int = 1,
    frame_width: int | None = None,
) -> bytes:
    """Encode raw RGBA8 pixels into a SpA1 version 31 sprite byte buffer."""
    if width <= 0 or height <= 0:
        raise ValueError(f"bad sprite size {width}x{height}")
    if frames <= 0:
        raise ValueError(f"bad frame count {frames}")
    if frame_width is None:
        if frames != 1:
            raise ValueError("frame_width is required when frames > 1")
        frame_width = width
    if frame_width <= 0 or frame_width > 0xFFFF:
        raise ValueError(f"bad frame width {frame_width}")
    if frame_width > width // frames:
        raise ValueError(f"frame width {frame_width} exceeds stride {width // frames}")
    if len(rgba) != width * height * 4:
        raise ValueError(f"expected {width * height * 4} RGBA bytes, got {len(rgba)}")
    head = HEADER_STRUCT.pack(
        MAGIC,
        VERSION_RGBA8,
        frame_width,
        width,
        height,
        0,
        frames,
        0,
        0,
        len(rgba),
        TAIL_MARKER,
    )
    return head + rgba


def header(data: bytes) -> Header:
    """Validate and parse a strict SpA1 version 31 (RGBA8) sprite header."""
    if len(data) < HEADER_STRUCT.size:
        raise ValueError(f"sprite: {len(data)} bytes, header needs {HEADER_STRUCT.size}")
    (
        magic,
        version,
        frame_width,
        width,
        height,
        _z0,
        frames,
        _z1,
        _z2,
        data_bytes,
        tail,
    ) = HEADER_STRUCT.unpack_from(data)
    if magic != MAGIC:
        raise ValueError(f"sprite: magic {magic!r} is not {MAGIC!r}")
    if version != VERSION_RGBA8:
        raise ValueError(f"sprite: unsupported version {version} (only {VERSION_RGBA8} RGBA8)")
    if width == 0 or height == 0:
        raise ValueError(f"sprite: bad size {width}x{height}")
    if frames == 0 or frame_width == 0 or frame_width > width // frames:
        raise ValueError(
            f"sprite: inconsistent frame layout (frames {frames}, frame width {frame_width}, width {width})"
        )
    payload = len(data) - HEADER_STRUCT.size
    if data_bytes != width * height * 4 or payload != data_bytes:
        raise ValueError(
            f"sprite: payload {payload} bytes, header says {data_bytes}, size needs {width * height * 4}"
        )
    return Header(version, frame_width, width, height, frames, data_bytes, tail)


def header_lenient(data: bytes) -> Header:
    """Parse a SpA1 header allowing RGBA8 (v31) as well as BC1 (57/58) and BC3 (61/62)."""
    if len(data) < HEADER_STRUCT.size:
        raise ValueError(f"sprite: {len(data)} bytes, header needs {HEADER_STRUCT.size}")
    (
        magic,
        version,
        frame_width,
        width,
        height,
        _z0,
        frames,
        _z1,
        _z2,
        data_bytes,
        tail,
    ) = HEADER_STRUCT.unpack_from(data)
    if magic != MAGIC:
        raise ValueError(f"sprite: magic {magic!r} is not {MAGIC!r}")
    if width == 0 or height == 0:
        raise ValueError(f"sprite: bad size {width}x{height}")
    if version in SPA1_BC1_VERSIONS or version in SPA1_BC3_VERSIONS:
        block = 16 if version in SPA1_BC3_VERSIONS else 8
        need = ((width + 3) // 4) * ((height + 3) // 4) * block
    else:
        need = width * height * 4
    stride = width // max(frames, 1)
    if frames == 0 or frame_width == 0 or frame_width > stride or len(data) < HEADER_STRUCT.size + need:
        raise ValueError(f"sprite: inconsistent header for {len(data)} bytes")
    return Header(version, frame_width, width, height, frames, data_bytes, tail)


def decode(data: bytes) -> tuple[Header, bytes]:
    """Decode a SpA1 version 31 (RGBA8) sprite into ``(Header, rgba_bytes)``."""
    head = header(data)
    return head, data[HEADER_STRUCT.size : HEADER_STRUCT.size + head.data_bytes]


# ---------------------------------------------------------------- pure-stdlib PNG helpers


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _png_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def rgba_to_png(width: int, height: int, rgba: bytes) -> bytes:
    """Encode raw RGBA8 bytes to a non-interlaced 8-bit RGBA PNG using stdlib zlib."""
    if width <= 0 or height <= 0:
        raise ValueError(f"bad PNG size {width}x{height}")
    if len(rgba) != width * height * 4:
        raise ValueError(f"expected {width * height * 4} RGBA bytes, got {len(rgba)}")
    stride = width * 4
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        raw.extend(rgba[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return PNG_SIGNATURE + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _stdlib_png_rgba(data: bytes) -> tuple[int, int, bytes]:
    """Decode a non-interlaced 8-bit PNG (color types 0, 2, 4, 6) into RGBA8 using stdlib only."""
    if len(data) < 33 or data[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG file")
    pos = 8
    width = height = bit_depth = color_type = interlace = None
    idat_parts: list[bytes] = []
    seen_iend = False
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = data[pos + 4 : pos + 8]
        start = pos + 8
        end = start + length
        if end + 4 > len(data):
            raise ValueError("truncated PNG chunk")
        payload = data[start:end]
        pos = end + 4
        if ctype == b"IHDR":
            if length != 13:
                raise ValueError("invalid IHDR length")
            width, height, bit_depth, color_type, comp, flt, interlace = struct.unpack(">IIBBBBB", payload)
            if comp != 0 or flt != 0:
                raise ValueError("unsupported PNG compression/filter method")
        elif ctype == b"IDAT":
            idat_parts.append(payload)
        elif ctype == b"IEND":
            seen_iend = True
            break
    if width is None or height is None or not seen_iend:
        raise ValueError("incomplete PNG stream")
    if width <= 0 or height <= 0:
        raise ValueError(f"bad PNG dimensions {width}x{height}")
    if bit_depth != 8:
        raise ValueError(f"stdlib PNG decoder only supports 8-bit channels (got {bit_depth})")
    if interlace != 0:
        raise ValueError("stdlib PNG decoder does not support Adam7 interlacing (install Pillow)")
    channels_by_type = {0: 1, 2: 3, 4: 2, 6: 4}
    if color_type not in channels_by_type:
        raise ValueError(f"stdlib PNG decoder unsupported color type {color_type} (install Pillow)")
    bpp = channels_by_type[color_type]
    stride = width * bpp
    raw = zlib.decompress(b"".join(idat_parts))
    if len(raw) != height * (stride + 1):
        raise ValueError(f"unexpected decompressed PNG size {len(raw)} (expected {height * (stride + 1)})")

    out_rows = bytearray(height * stride)
    prev = bytes(stride)
    for y in range(height):
        row_in = y * (stride + 1)
        ftype = raw[row_in]
        src_row = raw[row_in + 1 : row_in + 1 + stride]
        cur = bytearray(stride)
        if ftype == 0:
            cur[:] = src_row
        elif ftype == 1:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src_row[i] + left) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (src_row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src_row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                cur[i] = (src_row[i] + _paeth(a, b, c)) & 0xFF
        else:
            raise ValueError(f"unknown PNG filter type {ftype}")
        out_rows[y * stride : (y + 1) * stride] = cur
        prev = bytes(cur)

    if color_type == 6:
        return width, height, bytes(out_rows)
    rgba = bytearray(width * height * 4)
    if color_type == 2:
        for i in range(width * height):
            rgba[i * 4 : i * 4 + 3] = out_rows[i * 3 : i * 3 + 3]
            rgba[i * 4 + 3] = 255
    elif color_type == 4:
        for i in range(width * height):
            g = out_rows[i * 2]
            rgba[i * 4 : i * 4 + 4] = bytes((g, g, g, out_rows[i * 2 + 1]))
    else:  # color_type == 0
        for i in range(width * height):
            g = out_rows[i]
            rgba[i * 4 : i * 4 + 4] = bytes((g, g, g, 255))
    return width, height, bytes(rgba)


def _optional_pillow():
    try:
        from PIL import Image
    except ImportError:
        return None
    return Image


def png_rgba(src: Path | str | bytes, *, require_rgba_mode: bool = True) -> tuple[int, int, bytes]:
    """Decode a PNG file or bytes into ``(width, height, rgba_bytes)``.

    Uses Pillow when installed; falls back to the built-in stdlib PNG decoder when absent.
    When ``require_rgba_mode`` is True (default), non-RGBA PNGs raise ValueError under Pillow
    and non-RGBA color types raise ValueError under stdlib to preserve strict RGBA checks.
    """
    raw = src if isinstance(src, bytes) else Path(src).read_bytes()
    Image = _optional_pillow()
    if Image is not None:
        with Image.open(io.BytesIO(raw)) as img:
            if require_rgba_mode and img.mode != "RGBA":
                raise ValueError(f"expected RGBA PNG, got {img.mode}")
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            return img.width, img.height, img.tobytes()
    if require_rgba_mode and len(raw) >= 26 and raw[:8] == PNG_SIGNATURE and raw[12:16] == b"IHDR":
        color_type = raw[25]
        if color_type != 6:
            raise ValueError(f"expected RGBA PNG (color type 6), got color type {color_type}")
    return _stdlib_png_rgba(raw)


def _stdlib_lowend(width: int, height: int, rgba: bytes) -> tuple[int, int, bytes]:
    """Half-resolution 2x2 box-filter downscale using pure Python stdlib."""
    if len(rgba) != width * height * 4:
        raise ValueError(f"expected {width * height * 4} RGBA bytes, got {len(rgba)}")
    lw, lh = max(1, width // 2), max(1, height // 2)
    out = bytearray(lw * lh * 4)
    for y in range(lh):
        sy0 = min(y * 2, height - 1)
        sy1 = min(y * 2 + 1, height - 1)
        for x in range(lw):
            sx0 = min(x * 2, width - 1)
            sx1 = min(x * 2 + 1, width - 1)
            idxs = (
                (sy0 * width + sx0) * 4,
                (sy0 * width + sx1) * 4,
                (sy1 * width + sx0) * 4,
                (sy1 * width + sx1) * 4,
            )
            dst = (y * lw + x) * 4
            for ch in range(4):
                out[dst + ch] = (rgba[idxs[0] + ch] + rgba[idxs[1] + ch] + rgba[idxs[2] + ch] + rgba[idxs[3] + ch] + 2) >> 2
    return lw, lh, bytes(out)


def lowend(width: int, height: int, rgba: bytes) -> tuple[int, int, bytes]:
    """Generate a half-resolution ``(width, height, rgba)`` pair for ``.lowend.sprite``."""
    if width <= 0 or height <= 0:
        raise ValueError(f"bad sprite size {width}x{height}")
    if len(rgba) != width * height * 4:
        raise ValueError(f"expected {width * height * 4} RGBA bytes, got {len(rgba)}")
    Image = _optional_pillow()
    if Image is not None:
        lanczos = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
        lw, lh = max(1, width // 2), max(1, height // 2)
        resized = Image.frombytes("RGBA", (width, height), rgba).resize((lw, lh), lanczos)
        return lw, lh, resized.tobytes()
    return _stdlib_lowend(width, height, rgba)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="spa1", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="validate and print SpA1 sprite header metadata")
    p_ins.add_argument("sprite", type=Path, help="path to .sprite file")
    p_ins.add_argument("--lenient", action="store_true", help="also accept BC1/BC3 versions (57/58/61/62)")

    p_enc = sub.add_parser("encode", help="encode an RGBA PNG into a SpA1 v31 .sprite")
    p_enc.add_argument("input_png", type=Path, help="source PNG path")
    p_enc.add_argument("output_sprite", type=Path, help="destination .sprite path")
    p_enc.add_argument("--lowend", type=Path, help="also write a half-res .lowend.sprite here")
    p_enc.add_argument("--frames", type=int, default=1, help="frame count (default: 1)")
    p_enc.add_argument("--frame-width", type=int, default=None, help="frame width (required if --frames > 1)")
    p_enc.add_argument("--convert-rgba", action="store_true", help="convert non-RGBA PNGs to RGBA instead of rejecting")

    p_dec = sub.add_parser("decode", help="decode a SpA1 v31 .sprite into an RGBA PNG")
    p_dec.add_argument("input_sprite", type=Path, help="source .sprite path")
    p_dec.add_argument("output_png", type=Path, help="destination PNG path")

    p_low = sub.add_parser("lowend", help="generate a half-res .lowend.sprite from an existing SpA1 v31 .sprite")
    p_low.add_argument("input_sprite", type=Path, help="source .sprite path")
    p_low.add_argument("output_sprite", type=Path, help="destination .lowend.sprite path")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "inspect":
            raw = args.sprite.read_bytes()
            head = header_lenient(raw) if args.lenient else header(raw)
            print(
                f"{args.sprite}: SpA1 v{head.version} {head.width}x{head.height} "
                f"(frames={head.frames}, frame_width={head.frame_width}, data_bytes={head.data_bytes}, tail={head.tail})"
            )
            return 0
        if args.cmd == "encode":
            w, h, rgba = png_rgba(args.input_png, require_rgba_mode=not args.convert_rgba)
            blob = encode(w, h, rgba, frames=args.frames, frame_width=args.frame_width)
            args.output_sprite.parent.mkdir(parents=True, exist_ok=True)
            args.output_sprite.write_bytes(blob)
            print(f"encoded {args.output_sprite} ({w}x{h}, {len(blob)} bytes)")
            if args.lowend is not None:
                lw, lh, lrgba = lowend(w, h, rgba)
                lfw = max(1, (args.frame_width or (w // args.frames)) // 2) if args.frames > 1 else lw
                lblob = encode(lw, lh, lrgba, frames=args.frames, frame_width=lfw)
                args.lowend.parent.mkdir(parents=True, exist_ok=True)
                args.lowend.write_bytes(lblob)
                print(f"encoded {args.lowend} ({lw}x{lh}, {len(lblob)} bytes)")
            return 0
        if args.cmd == "decode":
            head, rgba = decode(args.input_sprite.read_bytes())
            png = rgba_to_png(head.width, head.height, rgba)
            args.output_png.parent.mkdir(parents=True, exist_ok=True)
            args.output_png.write_bytes(png)
            print(f"decoded {args.output_png} ({head.width}x{head.height}, {len(png)} bytes)")
            return 0
        if args.cmd == "lowend":
            head, rgba = decode(args.input_sprite.read_bytes())
            lw, lh, lrgba = lowend(head.width, head.height, rgba)
            lfw = max(1, head.frame_width // 2) if head.frames > 1 else lw
            lblob = encode(lw, lh, lrgba, frames=head.frames, frame_width=lfw)
            args.output_sprite.parent.mkdir(parents=True, exist_ok=True)
            args.output_sprite.write_bytes(lblob)
            print(f"wrote {args.output_sprite} ({lw}x{lh}, {len(lblob)} bytes)")
            return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"spa1: error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
