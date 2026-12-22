"""Generic MIT exporter for D2R mod data trees -> ``d2-mod`` packages (``mod.toml`` + ``data/``).

MIT License — genericized for d2r-rust-toolkit.

Preserves all safety invariants:
  * Pre-resolve symlink rejection on ``--source``, ``--out``, ``--login-art``, and all ancestors
  * Refusal to overwrite ``--out`` unless empty or owned by ``# generated-by: rustkit export``
  * Refusal to allow ``--source``, ``--out``, and ``--login-art`` to overlap
  * Junk stripping (``.dll``, ``.pdb``, ``.bak``, ``.tmp``, ``.orig``, ``.rej``, ``.swp``, ``~``, OS metadata)
  * Strict POSIX virtual path validation mirroring ``d2-mod`` ``normalize_virtual_asset_path``
  * Case-insensitive file/file and file/directory collision rejection
  * Hardlink-safe writes (``_write_new`` unlinks before ``O_CREAT | O_EXCL | O_NOFOLLOW``)
  * Full self-verification of staged temp package before atomic swap with rollback
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import shutil
import stat
import struct
import sys
import tempfile
import unicodedata
import zlib
from pathlib import Path, PurePosixPath
from typing import Any

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

OWNERSHIP_HEADER = "# generated-by: rustkit export\n"
MARKER = "mod.toml"
CLIENT_JSON = "client.json"
LOGIN_ASSETS_DIR = "assets"
SPRITE_SUFFIX = ".sprite"
MAX_CLIENT_JSON_BYTES = 1 << 20
MAX_LOGIN_PNG_BYTES = 64 << 20
MAX_SPRITE_BYTES = 16 << 20
MAX_LOGIN_DIM = 4096
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SOURCE_CANDIDATES = ("work/mod/data", "work/mod", "build/data", "dist/data")

JUNK_NAMES = frozenset({".ds_store", "thumbs.db", "desktop.ini"})
JUNK_SUFFIXES = (".bak", ".tmp", ".orig", ".rej", ".swp", ".dll", ".pdb", "~")
PACKAGE_ENTRIES = (MARKER, "data", CLIENT_JSON, LOGIN_ASSETS_DIR)

PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DEVICE_NAMES = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{i}" for i in range(1, 10)]
    + [f"lpt{i}" for i in range(1, 10)]
)

SPA1_MAGIC = b"SpA1"
SPA1_VERSION_RGBA8 = 31
SPA1_HEADER = struct.Struct("<4sHHIIIIIIII")
SPA1_TAIL_MARKER = 4
SPA1_BC1_VERSIONS = (57, 58)
SPA1_BC3_VERSIONS = (61, 62)

_SIDECAR_KEYS = frozenset({"schemaVersion", "login", "realm"})
_LOGIN_KEYS = ("backdrop", "logo", "panel", "serviceName", "title", "instructions")
_BACKDROP_KEYS = ("sprite", "frame", "fit")
_LOGO_KEYS = ("sprite", "frame", "anchor", "pivot", "offset", "scale")
_BACKDROP_FITS = ("cover", "contain", "stretch")


class ExportError(Exception):
    pass


def _require_tomllib() -> Any:
    if tomllib is None:
        raise ExportError("TOML parsing requires Python 3.11+ (stdlib tomllib) or tomli")
    return tomllib


# ---------------------------------------------------------------- SpA1 & PNG helpers (stdlib + optional Pillow)


def _spa1_encode(width: int, height: int, rgba: bytes, *, frames: int = 1, frame_width: int | None = None) -> bytes:
    if width <= 0 or height <= 0:
        raise ValueError(f"bad sprite size {width}x{height}")
    if frames <= 0:
        raise ValueError(f"bad frame count {frames}")
    if frame_width is None:
        if frames != 1:
            raise ValueError("frame_width is required when frames > 1")
        frame_width = width
    if frame_width <= 0 or frame_width > 0xFFFF or frame_width > width // frames:
        raise ValueError(f"bad frame width {frame_width}")
    if len(rgba) != width * height * 4:
        raise ValueError(f"expected {width * height * 4} RGBA bytes, got {len(rgba)}")
    head = SPA1_HEADER.pack(
        SPA1_MAGIC, SPA1_VERSION_RGBA8, frame_width, width, height, 0, frames, 0, 0, len(rgba), SPA1_TAIL_MARKER
    )
    return head + rgba


def _spa1_header(data: bytes) -> tuple[dict[str, int] | None, str | None]:
    if len(data) < SPA1_HEADER.size:
        return None, f"sprite: {len(data)} bytes, header needs {SPA1_HEADER.size}"
    magic, version, frame_width, strip_width, height, _, frames, _, _, data_bytes, _ = SPA1_HEADER.unpack_from(data)
    if magic != SPA1_MAGIC:
        return None, f"sprite: magic {magic.hex()} is not SpA1"
    if version in SPA1_BC1_VERSIONS or version in SPA1_BC3_VERSIONS:
        block = 16 if version in SPA1_BC3_VERSIONS else 8
        need = ((strip_width + 3) // 4) * ((height + 3) // 4) * block
    else:
        need = strip_width * height * 4
    stride = strip_width // max(frames, 1)
    if frames == 0 or frame_width == 0 or frame_width > stride or len(data) < SPA1_HEADER.size + need:
        return None, f"sprite: inconsistent header for {len(data)} bytes"
    return {
        "version": version,
        "frame_width": frame_width,
        "strip_width": strip_width,
        "height": height,
        "frames": frames,
        "data_bytes": data_bytes,
        "stride": stride,
    }, None


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png_rgba(data: bytes) -> tuple[int, int, bytes]:
    """Decode RGBA PNG bytes using Pillow if installed, else pure-stdlib 8-bit RGBA PNG decoder."""
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        with Image.open(io.BytesIO(data)) as img:
            if img.mode != "RGBA":
                raise ValueError(f"expected RGBA PNG, got {img.mode}")
            return img.width, img.height, img.tobytes()

    if len(data) < 33 or data[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG file")
    pos = 8
    width = height = bit_depth = color_type = interlace = None
    idat_parts: list[bytes] = []
    seen_iend = False
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = data[pos + 4 : pos + 8]
        start, end = pos + 8, pos + 8 + length
        if end + 4 > len(data):
            raise ValueError("truncated PNG chunk")
        payload = data[start:end]
        pos = end + 4
        if ctype == b"IHDR":
            if length != 13:
                raise ValueError("invalid IHDR length")
            width, height, bit_depth, color_type, comp, flt, interlace = struct.unpack(">IIBBBBB", payload)
            if comp != 0 or flt != 0:
                raise ValueError("unsupported PNG compression/filter")
        elif ctype == b"IDAT":
            idat_parts.append(payload)
        elif ctype == b"IEND":
            seen_iend = True
            break
    if width is None or height is None or not seen_iend:
        raise ValueError("incomplete PNG stream")
    if bit_depth != 8 or color_type != 6 or interlace != 0:
        raise ValueError(f"expected non-interlaced 8-bit RGBA PNG (got depth={bit_depth}, type={color_type})")
    stride = width * 4
    raw = zlib.decompress(b"".join(idat_parts))
    if len(raw) != height * (stride + 1):
        raise ValueError("unexpected decompressed PNG size")
    out = bytearray(height * stride)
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
                cur[i] = (src_row[i] + (cur[i - 4] if i >= 4 else 0)) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (src_row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = cur[i - 4] if i >= 4 else 0
                cur[i] = (src_row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = cur[i - 4] if i >= 4 else 0
                b = prev[i]
                c = prev[i - 4] if i >= 4 else 0
                cur[i] = (src_row[i] + _paeth(a, b, c)) & 0xFF
        else:
            raise ValueError(f"unknown PNG filter type {ftype}")
        out[y * stride : (y + 1) * stride] = cur
        prev = bytes(cur)
    return width, height, bytes(out)


# ---------------------------------------------------------------- Path & client.json validation


def _is_control(ch: str) -> bool:
    return unicodedata.category(ch) == "Cc"


def is_safe_segment(text: Any) -> bool:
    if not isinstance(text, str) or text in ("", ".", "..") or text.endswith((".", " ")):
        return False
    if any(_is_control(c) or c in '/\\<>:"|?*' for c in text):
        return False
    return text.split(".")[0].lower() not in DEVICE_NAMES


def is_junk(name: str) -> bool:
    low = name.lower()
    return low in JUNK_NAMES or low.endswith(JUNK_SUFFIXES)


def normalize_virtual_path(rel: str) -> str:
    """Mirror of d2-mod normalize_virtual_asset_path: returns the ASCII-lowercased lookup key or raises ValueError."""
    if not rel:
        raise ValueError("empty path")
    if "\\" in rel:
        raise ValueError("backslash (forward slashes only)")
    if rel.startswith("/"):
        raise ValueError("leading slash")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in rel):
        raise ValueError("control character or NUL")
    segments = rel.split("/")
    if len(segments[0]) >= 2 and segments[0][0].isascii() and segments[0][0].isalpha() and segments[0][1] == ":":
        raise ValueError("Windows drive letter")
    for seg in segments:
        if seg == "":
            raise ValueError("empty segment")
        if seg in (".", ".."):
            raise ValueError(f"'{seg}' segment")
    return "".join(c.lower() if c.isascii() else c for c in rel)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: set[str] = set()
    for key, _ in pairs:
        if key in seen:
            raise ValueError(f"duplicate JSON key '{key}'")
        seen.add(key)
    return dict(pairs)


def _reject_constant(name: str) -> None:
    raise ValueError(f"non-finite number {name}")


def _as_f32(value: Any) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        single = struct.unpack("<f", struct.pack("<f", float(value)))[0]
    except (OverflowError, struct.error):
        return None
    return single if math.isfinite(single) else None


def _sprite_path_problem(rel: Any) -> str | None:
    if not isinstance(rel, str) or not rel or "\\" in rel or "\0" in rel:
        return f"sprite path {rel!r} is not a relative path with forward slashes"
    segments = rel.split("/")
    if rel.startswith("/") or any(s in ("", ".", "..") for s in segments):
        return f"sprite path {rel!r} must be relative with no `..`, `.` or root"
    if not all(is_safe_segment(s) for s in segments):
        return f"sprite path {rel!r} has an unsafe segment"
    suffix = PurePosixPath(rel).suffix.lower()
    if suffix == ".png":
        return f"sprite path {rel!r}: PNG is not supported, ship a SpA1 .sprite"
    if suffix != ".sprite":
        return f"sprite path {rel!r} must end in .sprite"
    return None


def _layer_problems(
    layer: Any,
    what: str,
    allowed: tuple[str, ...],
    sprites: dict[str, tuple[str, int]],
    name: str,
) -> list[str]:
    if not isinstance(layer, dict):
        return [f"{what} must be an object"]
    problems = [f"{what}: unknown key {k!r} (allowed: {', '.join(allowed)})" for k in sorted(set(layer) - set(allowed))]
    rel = layer.get("sprite")
    if not isinstance(rel, str):
        problems.append(f"{what}.sprite must be a string")
    else:
        message = _sprite_path_problem(rel)
        if message:
            problems.append(f"{what}: {message}")
    frame = layer.get("frame", 0)
    if type(frame) is not int or not 0 <= frame <= 0xFFFFFFFF:
        problems.append(f"{what}.frame must be a non-negative integer")
    if name == "backdrop" and "fit" in layer and layer["fit"] not in _BACKDROP_FITS:
        problems.append(f'{what}.fit must be "cover", "contain" or "stretch", not {json.dumps(layer["fit"])}')
    if name == "logo":
        for key in ("anchor", "pivot", "offset"):
            value = layer.get(key, [0.0, 0.0])
            if not (isinstance(value, list) and len(value) == 2 and all(_as_f32(v) is not None for v in value)):
                problems.append(f"{what}.{key} must be an array of two finite numbers")
        if "scale" in layer and not ((_as_f32(layer["scale"]) or 0.0) > 0.0):
            problems.append(f"{what}.scale must be a positive finite number")
    if not problems:
        sprites[name] = (rel, frame)
    return problems


def client_json_problems(data: bytes) -> tuple[list[str], dict[str, tuple[str, int]]]:
    """Return ``(problems, sprites)`` for a mod's ``client.json``."""
    sprites: dict[str, tuple[str, int]] = {}
    if len(data) > MAX_CLIENT_JSON_BYTES:
        return [f"{CLIENT_JSON} is {len(data)} bytes, over the {MAX_CLIENT_JSON_BYTES} byte limit"], sprites
    try:
        root = json.loads(data.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as error:
        return [f"{CLIENT_JSON} is not valid JSON: {error}"], sprites
    except RecursionError:
        return [f"{CLIENT_JSON} is not valid JSON: nested too deeply"], sprites
    if not isinstance(root, dict):
        return [f"{CLIENT_JSON} must be an object"], sprites
    problems = [f"{CLIENT_JSON}: unknown key '{k}'" for k in sorted(set(root) - _SIDECAR_KEYS)]
    version = root.get("schemaVersion", 1)
    if type(version) is not int or version != 1:
        problems.append(f"{CLIENT_JSON}: schemaVersion must be 1, found {json.dumps(version)}")
    if "login" not in root:
        return problems, sprites
    login = root["login"]
    if not isinstance(login, dict):
        return problems + ["login must be an object"], sprites
    problems += [
        f"login: unknown key {k!r} (allowed: {', '.join(_LOGIN_KEYS)})"
        for k in sorted(set(login) - set(_LOGIN_KEYS))
    ]
    for name, allowed in (("backdrop", _BACKDROP_KEYS), ("logo", _LOGO_KEYS)):
        if name in login:
            problems += _layer_problems(login[name], f"login.{name}", allowed, sprites, name)
    if "panel" in login and not isinstance(login["panel"], bool):
        problems.append("login.panel must be a boolean")
    for key in ("serviceName", "title", "instructions"):
        if key in login:
            if not isinstance(login[key], str):
                problems.append(f"login.{key} must be a string")
            elif not login[key].strip():
                problems.append(f"login.{key} must not be empty")
    return problems, sprites


# ---------------------------------------------------------------- Symlink, IO & TOML generation


def _toml_str(value: str) -> str:
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        raise ExportError(f"TOML string must not contain control characters: {value!r}")
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def find_wiki_rel(root: Path) -> str | None:
    for p in sorted(root.glob("*/wiki.tsv")):
        if p.is_file() and not p.is_symlink():
            return p.relative_to(root).as_posix()
    return None


def wiki_panel_entry(rel: str, *, panel_id: str = "wiki", title: str = "Wiki", key: str = "J") -> dict[str, str]:
    return {"id": panel_id, "title": title, "file": f"data/{rel}", "key": key}


def render_mod_toml(
    *,
    mod_id: str,
    name: str,
    version: str = "0.1.0",
    data_profile: str | None = None,
    game_rules: str | None = None,
    wiki_rel: str | None = None,
    wiki_id: str = "wiki",
    wiki_title: str = "Wiki",
    wiki_key: str = "J",
) -> str:
    if not mod_id or not PLUGIN_ID_RE.fullmatch(mod_id):
        raise ExportError(f"invalid --id {mod_id!r}: expected ASCII [A-Za-z0-9._-]+")
    if not name or not name.strip():
        raise ExportError("--name must not be empty")
    if not version or not version.strip():
        raise ExportError("--version must not be empty")
    lines = [
        OWNERSHIP_HEADER.rstrip("\n"),
        f"id = {_toml_str(mod_id)}",
        f"name = {_toml_str(name)}",
        f"version = {_toml_str(version)}",
    ]
    if data_profile:
        lines.append(f"data_profile = {_toml_str(data_profile)}")
    if game_rules:
        lines.append(f"game_rules = {_toml_str(game_rules)}")
    lines += [
        "",
        "[[asset_overlays]]",
        'dir = "data"',
        'virtual_prefix = "data"',
        "priority = 0",
    ]
    if wiki_rel:
        normalize_virtual_path(wiki_rel)
        lines += [
            "",
            "[[reference_panels]]",
            f"id = {_toml_str(wiki_id)}",
            f"title = {_toml_str(wiki_title)}",
            f"file = {_toml_str(f'data/{wiki_rel}')}",
            f"key = {_toml_str(wiki_key)}",
        ]
    return "\n".join(lines) + "\n"


def _check_no_symlink_components(path: Path, label: str) -> None:
    """Reject ``path`` if it or any ancestor directory component is a symlink (checked before resolve)."""
    raw = Path(path)
    abs_path = raw if raw.is_absolute() else Path(os.getcwd()) / raw
    cur = Path(abs_path.anchor)
    for part in abs_path.parts[1:]:
        if part == ".":
            continue
        cur = cur / part
        try:
            mode = os.lstat(cur).st_mode
        except OSError:
            continue
        if stat.S_ISLNK(mode):
            raise ExportError(f"{label} must not traverse a symlink: {cur}")


def _check_no_symlink_steps(base: Path, rel: str) -> None:
    cur = base
    for part in Path(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise ExportError(f"source path component must not be a symlink: {cur}")


def resolve_source(arg: str | Path | None) -> Path:
    env_src = os.environ.get("D2MOD_SOURCE", "")
    root = Path(arg) if arg else (Path(env_src) if env_src else None)
    if root is None:
        raise ExportError("pass --source <path> (or set D2MOD_SOURCE) pointing to the built data/ tree or its parent")
    _check_no_symlink_components(root, "source root")
    p = root.resolve()
    if p.name == "data" and p.is_dir():
        return p
    for cand in SOURCE_CANDIDATES:
        _check_no_symlink_steps(p, cand)
        c = p / cand
        if c.name == "data" and (c / "global" / "excel").is_dir():
            return c.resolve()
    if (p / "data").is_symlink():
        raise ExportError(f"discovered data/ directory must not be a symlink: {p / 'data'}")
    if (p / "data").is_dir():
        return (p / "data").resolve()
    raise ExportError(f"--source {p} is not a data/ tree and contains no built data/ child")


def iter_files(root: Path):
    """Yield (relative posix path, absolute Path) for regular files in sorted order; refuse symlinks and strip junk."""
    real_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in list(dirnames):
            ab = Path(dirpath) / name
            if ab.is_symlink():
                raise ExportError(f"unsupported symlink in source tree: {ab.relative_to(root).as_posix()}")
        for name in sorted(filenames):
            if is_junk(name):
                continue
            ab = Path(dirpath) / name
            if ab.is_symlink():
                real = Path(os.path.realpath(ab))
                if real != real_root and real_root not in real.parents:
                    raise ExportError(
                        f"source symlink escapes source root: {ab.relative_to(root).as_posix()} -> {real}"
                    )
                raise ExportError(f"unsupported symlink in source tree: {ab.relative_to(root).as_posix()}")
            yield ab.relative_to(root).as_posix(), ab


def place(src: Path, dst: Path, mode: str) -> str:
    """Copy or hardlink src to dst, returning the mode actually used (hardlink falls back to copy)."""
    if mode == "hardlink":
        try:
            os.link(src, dst)
            return "hardlink"
        except OSError:
            pass
    shutil.copyfile(src, dst)
    shutil.copystat(src, dst)
    return "copy"


def _is_exporter_owned(out: Path) -> bool:
    marker = out / MARKER
    if not marker.is_file() or marker.is_symlink():
        return False
    try:
        return marker.read_text(encoding="utf-8").startswith(OWNERSHIP_HEADER)
    except OSError:
        return False


def _open_regular(path: Path, what: str):
    """Open ``path`` read-only without following a symlink; returns ``(handle or None, problem or None)``."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        return None, f"cannot read {what} {path}: {exc.strerror or exc}"
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None, f"{what} must be a regular file, not a directory: {path}"
    return os.fdopen(fd, "rb"), None


def _read_regular(path: Path, limit: int, what: str) -> bytes:
    handle, problem = _open_regular(path, what)
    if problem:
        raise ExportError(problem)
    with handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ExportError(f"{what} {path} is larger than {limit} bytes")
    return data


def _write_new(dst: Path, data: bytes) -> bool:
    """Replace ``dst`` with a freshly created file so existing hardlinks are never written through."""
    replaced = os.path.lexists(dst)
    if replaced:
        os.unlink(dst)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(dst, flags, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return replaced


def _login_stem(layer: str, rel: str) -> str:
    parts = rel.split("/")
    stem = parts[1][: -len(SPRITE_SUFFIX)] if len(parts) == 2 and parts[1].endswith(SPRITE_SUFFIX) else ""
    if parts[0] != LOGIN_ASSETS_DIR or not stem or not is_safe_segment(stem):
        raise ExportError(f"login.{layer}.sprite {rel!r} must be {LOGIN_ASSETS_DIR}/<name>{SPRITE_SUFFIX} with a safe name")
    return stem


def _encode_login_png(png_path: Path, layer: str) -> bytes:
    data = _read_regular(png_path, MAX_LOGIN_PNG_BYTES, f"login.{layer} PNG")
    if data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        raise ExportError(f"login.{layer} PNG {png_path} is not a PNG file")
    width, height = struct.unpack(">II", data[16:24])
    if width > MAX_LOGIN_DIM or height > MAX_LOGIN_DIM:
        raise ExportError(f"login.{layer} PNG is {width}x{height}, over the {MAX_LOGIN_DIM} pixel limit")
    try:
        sprite = _spa1_encode(*_png_rgba(data))
    except (ValueError, OSError, EOFError, RuntimeError, SyntaxError) as exc:
        raise ExportError(f"login.{layer} PNG {png_path} cannot be decoded: {exc}") from exc
    if len(sprite) > MAX_SPRITE_BYTES:
        raise ExportError(f"login.{layer} sprite is {len(sprite)} bytes, over the {MAX_SPRITE_BYTES} byte limit")
    return sprite


def prepare_login_art(login_art: Path) -> tuple[bytes, dict[str, bytes]]:
    """Return ``(client.json bytes, {sprite stem: SpA1 bytes})`` for a login art directory."""
    login_art = Path(login_art)
    _check_no_symlink_components(login_art, "login art")
    if login_art.is_symlink() or not login_art.is_dir():
        raise ExportError(f"login art must be a real directory, not a symlink: {login_art}")
    raw = _read_regular(login_art / CLIENT_JSON, MAX_CLIENT_JSON_BYTES, f"login art {CLIENT_JSON}")
    problems, layers = client_json_problems(raw)
    if problems:
        raise ExportError(f"login art {CLIENT_JSON}: " + "; ".join(problems))
    if not layers:
        raise ExportError(f"login art {CLIENT_JSON} declares no login.backdrop or login.logo sprite")
    sprites: dict[str, bytes] = {}
    for layer, (rel, frame) in sorted(layers.items()):
        stem = _login_stem(layer, rel)
        if frame != 0:
            raise ExportError(f"login.{layer}.frame is {frame}, exported login sprites hold the single frame 0")
        if stem not in sprites:
            sprites[stem] = _encode_login_png(login_art / f"{stem}.png", layer)
    return raw, sprites


def _source_entries(source: Path) -> list[tuple[str, Path]]:
    """Return every exportable ``(relative posix path, file)``, refusing case-insensitive collisions."""
    entries = list(iter_files(source))
    files: dict[str, str] = {}
    dirs: dict[str, str] = {}
    for rel, _ in entries:
        try:
            key = normalize_virtual_path(rel)
        except ValueError as exc:
            raise ExportError(f"invalid virtual path data/{rel}: {exc}") from exc
        if key in files:
            raise ExportError(f"source paths collide case-insensitively: data/{files[key]} vs data/{rel}")
        files[key] = rel
        parts = rel.split("/")
        for i in range(1, len(parts)):
            dirs.setdefault(key.rsplit("/", len(parts) - i)[0], "/".join(parts[:i]))
    for key, rel in dirs.items():
        if key in files:
            raise ExportError(f"source paths collide case-insensitively: data/{files[key]} vs directory data/{rel}")
    return entries


def _overlaps(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def _swap_into_place(stage: Path, out: Path) -> None:
    """Move ``stage`` to ``out``, preserving previous package in a sibling backup holder until swap completes."""
    if not os.path.lexists(out):
        stage.rename(out)
        return
    holder = Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}.bak."))
    prev = holder / "prev"
    try:
        out.rename(prev)
        try:
            stage.rename(out)
        except BaseException:
            if not os.path.lexists(out):
                prev.rename(out)
            raise
    finally:
        if not os.path.lexists(prev):
            shutil.rmtree(holder, ignore_errors=True)
    shutil.rmtree(holder, ignore_errors=True)


def export(
    source: Path,
    out: Path,
    *,
    mod_id: str,
    name: str | None = None,
    version: str = "0.1.0",
    data_profile: str | None = None,
    game_rules: str | None = None,
    mode: str = "copy",
    wiki_panel: str | None = "auto",
    wiki_id: str = "wiki",
    wiki_title: str = "Wiki",
    wiki_key: str = "J",
    login_art: Path | None = None,
    require_login: bool = False,
) -> dict[str, int]:
    """Export ``source`` into ``out`` as a verified ``d2-mod`` package.

    Stages and self-verifies before atomically swapping into ``out``; any failure leaves ``out`` untouched.
    """
    _check_no_symlink_components(source, "source root")
    _check_no_symlink_components(out, "--out")
    if login_art is not None:
        _check_no_symlink_components(login_art, "login art")
    if require_login and login_art is None:
        raise ExportError("--require-login cannot be used without --login-art")

    source, out = source.resolve(), out.resolve()
    if _overlaps(source, out):
        raise ExportError("--out and --source must not contain each other")
    if login_art is not None and _overlaps(out, Path(login_art).resolve()):
        raise ExportError("--out and --login-art must not contain each other")
    if out.exists() and not (_is_exporter_owned(out) or (out.is_dir() and not any(out.iterdir()))):
        raise ExportError(f"refusing to replace {out}: not an empty dir or a rustkit export-owned package")

    display_name = name if name is not None else mod_id
    login = prepare_login_art(login_art) if login_art is not None else None
    entries = _source_entries(source)

    wiki_rel: str | None
    if wiki_panel is None or wiki_panel == "none":
        wiki_rel = None
    elif wiki_panel == "auto":
        wiki_rel = find_wiki_rel(source)
    else:
        rel_clean = wiki_panel.removeprefix("data/")
        try:
            normalize_virtual_path(rel_clean)
        except ValueError as exc:
            raise ExportError(f"invalid --wiki-panel path {wiki_panel!r}: {exc}") from exc
        if not (source / rel_clean).is_file() or (source / rel_clean).is_symlink():
            raise ExportError(f"--wiki-panel file not found in source tree: {rel_clean}")
        wiki_rel = rel_clean

    toml_text = render_mod_toml(
        mod_id=mod_id,
        name=display_name,
        version=version,
        data_profile=data_profile,
        game_rules=game_rules,
        wiki_rel=wiki_rel,
        wiki_id=wiki_id,
        wiki_title=wiki_title,
        wiki_key=wiki_key,
    )
    expected_meta: dict[str, Any] = {"id": mod_id, "name": display_name, "version": version}
    if data_profile:
        expected_meta["data_profile"] = data_profile
    if game_rules:
        expected_meta["game_rules"] = game_rules

    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}.stage."))
    used: dict[str, int] = {"copy": 0, "hardlink": 0}
    try:
        os.chmod(stage, 0o755)
        (stage / "data").mkdir()
        _write_new(stage / MARKER, toml_text.encode("utf-8"))
        made: set[Path] = set()
        for rel, ab in entries:
            dst = stage / "data" / rel
            if dst.parent not in made:
                dst.parent.mkdir(parents=True, exist_ok=True)
                made.add(dst.parent)
            used[place(ab, dst, mode)] += 1
        if login is not None:
            client_bytes, login_sprites = login
            _write_new(stage / CLIENT_JSON, client_bytes)
            (stage / LOGIN_ASSETS_DIR).mkdir()
            for stem, sprite in login_sprites.items():
                _write_new(stage / LOGIN_ASSETS_DIR / f"{stem}{SPRITE_SUFFIX}", sprite)
            used["login_sprites"] = len(login_sprites)
        errors, _ = verify(
            stage,
            expected_meta=expected_meta,
            require_login=require_login or (login_art is not None),
            expect_wiki_auto=(wiki_panel == "auto"),
            wiki_id=wiki_id,
            wiki_title=wiki_title,
            wiki_key=wiki_key,
        )
        if errors:
            raise ExportError(f"staged package failed verification ({len(errors)} errors): " + "; ".join(errors[:5]))
        _swap_into_place(stage, out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return used


# ---------------------------------------------------------------- Verification


def categorise(rel: str, counts: dict[str, int]) -> None:
    low = rel.lower()
    ext = low.rsplit(".", 1)[-1] if "." in low.rsplit("/", 1)[-1] else ""
    counts["total"] += 1
    if ext == "txt":
        counts["txt_all"] += 1
        if low.startswith("global/excel/"):
            counts["txt_excel"] += 1
    elif ext == "json":
        counts["json_all"] += 1
        if low.startswith("local/lng/strings/"):
            counts["json_strings"] += 1
    elif ext in ("model", "particles", "ds1", "dt1", "sprite", "flac"):
        counts[ext] += 1


def _file_problem(out: Path, rel: str) -> str | None:
    cur = out
    mode = 0
    for part in rel.split("/"):
        cur = cur / part
        try:
            mode = os.lstat(cur).st_mode
        except OSError:
            return f"{rel}: missing"
        if stat.S_ISLNK(mode):
            return f"{rel}: must not be a symlink"
    return None if stat.S_ISREG(mode) else f"{rel}: not a regular file"


def _read_package_file(out: Path, rel: str, limit: int) -> tuple[bytes | None, str | None]:
    problem = _file_problem(out, rel)
    if problem:
        return None, problem
    handle, problem = _open_regular(out / rel, rel)
    if problem:
        return None, f"{rel}: {problem}"
    with handle:
        data = handle.read(limit + 1)
    return (None, f"{rel}: larger than {limit} bytes") if len(data) > limit else (data, None)


def _login_sprite_problems(out: Path, layer: str, rel: str, frame: int) -> list[str]:
    try:
        _login_stem(layer, rel)
    except ExportError as exc:
        return [str(exc)]
    data, problem = _read_package_file(out, rel, MAX_SPRITE_BYTES)
    if problem:
        return [f"login.{layer}.sprite {problem}"]
    assert data is not None
    head, error = _spa1_header(data)
    if error:
        return [f"{rel}: {error}"]
    assert head is not None
    width, height, frames = head["frame_width"], head["height"], head["frames"]
    if not (width > 0 and head["strip_width"] > 0 and height > 0 and frames > 0):
        return [f"{rel}: zero dimension ({width}x{height}, {frames} frames)"]
    problems: list[str] = []
    if frame >= frames:
        problems.append(f"{rel}: login.{layer}.frame {frame} is not below the {frames} frames")
    if width > MAX_LOGIN_DIM or height > MAX_LOGIN_DIM:
        problems.append(f"{rel}: {width}x{height} frame is over the {MAX_LOGIN_DIM} pixel limit")
    return problems


def _unreferenced_assets(out: Path, referenced: set[str]) -> list[str]:
    allowed_dirs = {LOGIN_ASSETS_DIR}
    for rel in referenced:
        parts = rel.split("/")
        allowed_dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))
    problems: list[str] = []
    for dirpath, dirnames, filenames in os.walk(out / LOGIN_ASSETS_DIR, followlinks=False):
        dirnames.sort()
        for name in dirnames + sorted(filenames):
            ab = Path(dirpath) / name
            rel = ab.relative_to(out).as_posix()
            real_dir = ab.is_dir() and not ab.is_symlink()
            if rel not in (allowed_dirs if real_dir else referenced):
                problems.append(f"{LOGIN_ASSETS_DIR}/ holds {rel}, which {CLIENT_JSON} does not reference")
    return problems


def _has_service_name(raw: bytes) -> bool:
    try:
        login = json.loads(raw.decode("utf-8")).get("login")
    except (UnicodeDecodeError, ValueError, RecursionError, AttributeError):
        return False
    name = login.get("serviceName") if isinstance(login, dict) else None
    return isinstance(name, str) and bool(name.strip())


def _login_problems(out: Path, require_login: bool) -> list[str]:
    client, assets = out / CLIENT_JSON, out / LOGIN_ASSETS_DIR
    assets_present = os.path.lexists(assets)
    if not os.path.lexists(client):
        problems = [f"{LOGIN_ASSETS_DIR}/ exists without {CLIENT_JSON}"] if assets_present else []
        if require_login:
            problems.append(f"{CLIENT_JSON} is missing but login art is required")
        return problems
    raw, problem = _read_package_file(out, CLIENT_JSON, MAX_CLIENT_JSON_BYTES)
    if problem:
        return [problem]
    assert raw is not None
    problems, layers = client_json_problems(raw)
    if problems:
        return problems
    if require_login:
        problems += [
            f"{CLIENT_JSON} lacks login.{name} (login art is required)"
            for name in ("backdrop", "logo")
            if name not in layers
        ]
        if not _has_service_name(raw):
            problems.append(f"{CLIENT_JSON} lacks login.serviceName (login art is required)")
    for layer, (rel, frame) in sorted(layers.items()):
        problems += _login_sprite_problems(out, layer, rel, frame)
    if assets_present:
        if assets.is_symlink() or not assets.is_dir():
            problems.append(f"{LOGIN_ASSETS_DIR} must be a real directory")
        else:
            problems += _unreferenced_assets(out, {rel for rel, _ in layers.values()})
    return problems


def _verify_data(
    out: Path,
    *,
    expected_meta: dict[str, Any] | None = None,
    expect_wiki_auto: bool = False,
    wiki_id: str = "wiki",
    wiki_title: str = "Wiki",
    wiki_key: str = "J",
) -> tuple[list[str], dict[str, int]]:
    tl = _require_tomllib()
    errors: list[str] = []
    counts = dict.fromkeys(
        ("total", "txt_excel", "txt_all", "model", "particles", "ds1", "dt1", "sprite", "flac", "json_strings", "json_all"),
        0,
    )
    out = out.resolve()
    toml_path = out / MARKER
    if toml_path.is_symlink():
        return [f"{MARKER}: must not be a symlink"], counts
    try:
        meta = tl.loads(toml_path.read_text(encoding="utf-8"))
    except (OSError, Exception) as exc:
        return [f"{MARKER}: {exc}"], counts

    for req_key in ("id", "name", "version"):
        if not isinstance(meta.get(req_key), str) or not meta[req_key].strip():
            errors.append(f"{MARKER}: missing or invalid {req_key}")
    if expected_meta:
        for key, want in expected_meta.items():
            if meta.get(key) != want:
                errors.append(f"{MARKER}: {key} = {meta.get(key)!r}, expected {want!r}")

    expected_overlay = {"dir": "data", "virtual_prefix": "data", "priority": 0}
    overlays = meta.get("asset_overlays")
    if not (isinstance(overlays, list) and len(overlays) == 1 and isinstance(overlays[0], dict)):
        errors.append(f"{MARKER}: asset_overlays must hold exactly one table")
    else:
        for key, want in expected_overlay.items():
            if overlays[0].get(key) != want or type(overlays[0].get(key)) is not type(want):
                errors.append(f"{MARKER}: asset_overlays[0].{key} = {overlays[0].get(key)!r}, expected {want!r}")

    stray = sorted(p.name for p in out.iterdir() if p.name not in PACKAGE_ENTRIES) if out.is_dir() else []
    if stray:
        errors.append(f"unexpected entries beside {', '.join(PACKAGE_ENTRIES)}: {stray}")

    root = out / "data"
    if root.is_symlink():
        return errors + [f"data/ overlay root must not be a symlink: {root} -> {os.path.realpath(root)}"], counts
    if not root.is_dir():
        return errors + ["data/ directory missing"], counts

    wiki_rel = find_wiki_rel(root)
    panels = meta.get("reference_panels")
    if expect_wiki_auto and wiki_rel is not None:
        expected = wiki_panel_entry(wiki_rel, panel_id=wiki_id, title=wiki_title, key=wiki_key)
        if not (isinstance(panels, list) and expected in panels):
            errors.append(f"{MARKER}: reference_panels missing wiki entry for data/{wiki_rel}")
    elif panels:
        if not isinstance(panels, list):
            errors.append(f"{MARKER}: reference_panels must be a list of tables")
        else:
            for panel in panels:
                rel_file = panel.get("file") if isinstance(panel, dict) else None
                if not isinstance(rel_file, str) or not (out / rel_file).is_file() or (out / rel_file).is_symlink():
                    errors.append(f"{MARKER}: reference_panels file missing: {rel_file!r}")

    seen_files: dict[str, str] = {}
    seen_dirs: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in dirnames + filenames:
            ab = Path(dirpath) / name
            rel = ab.relative_to(root).as_posix()
            if ab.is_symlink():
                real = Path(os.path.realpath(ab))
                if real != root and root not in real.parents:
                    errors.append(f"symlink escapes overlay root: data/{rel} -> {real}")
                else:
                    errors.append(f"symlink in overlay (use copy/hardlink): data/{rel}")
        for name in sorted(filenames):
            ab = Path(dirpath) / name
            rel = ab.relative_to(root).as_posix()
            if ab.is_symlink():
                continue
            try:
                key = normalize_virtual_path(rel)
            except ValueError as exc:
                errors.append(f"invalid virtual path data/{rel}: {exc}")
                continue
            if is_junk(name):
                errors.append(f"junk file exported: data/{rel}")
            if key in seen_files:
                errors.append(f"case-insensitive collision: data/{seen_files[key]} vs data/{rel}")
            else:
                seen_files[key] = rel
            parts = rel.split("/")
            for i in range(1, len(parts)):
                seen_dirs.setdefault(key.rsplit("/", len(parts) - i)[0], "/".join(parts[:i]))
            categorise(rel, counts)
    for key, rel in seen_dirs.items():
        if key in seen_files:
            errors.append(f"case-insensitive collision: data/{seen_files[key]} vs directory data/{rel}")
    return errors, counts


def verify(
    out: Path,
    *,
    expected_meta: dict[str, Any] | None = None,
    require_login: bool = False,
    expect_wiki_auto: bool = False,
    wiki_id: str = "wiki",
    wiki_title: str = "Wiki",
    wiki_key: str = "J",
) -> tuple[list[str], dict[str, int]]:
    """Verify an exported ``d2-mod`` package directory; returns ``(errors, counts)``."""
    errors, counts = _verify_data(
        out,
        expected_meta=expected_meta,
        expect_wiki_auto=expect_wiki_auto,
        wiki_id=wiki_id,
        wiki_title=wiki_title,
        wiki_key=wiki_key,
    )
    out = Path(out).resolve()
    errors += _login_problems(out, require_login)
    return errors, counts


def print_counts(counts: dict[str, int]) -> None:
    for key, val in counts.items():
        print(f"  {key:13s} {val}")


# ---------------------------------------------------------------- CLI integration


def _configure_parser(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--id", dest="mod_id", help="mod package ID (ASCII [A-Za-z0-9._-]+; required when exporting)")
    ap.add_argument("--name", help="mod display name (defaults to --id when exporting)")
    ap.add_argument("--version", default="0.1.0", help="SemVer version string (default: 0.1.0)")
    ap.add_argument("--profile", dest="data_profile", default=None, help="optional data_profile (e.g. d2r34-extended)")
    ap.add_argument("--rules", dest="game_rules", default=None, help="optional game_rules (e.g. classic-113c)")
    ap.add_argument("--source", help="built data/ tree, or its parent (or set D2MOD_SOURCE)")
    ap.add_argument("--out", help="destination package directory (or set D2MOD_OUT)")
    ap.add_argument(
        "--mode",
        choices=("copy", "hardlink"),
        default="copy",
        help="copy (default) or hardlink with per-file fallback to copy; never symlinks",
    )
    ap.add_argument("--verify-only", "--verify", dest="verify_only", action="store_true", help="only validate --out")
    wiki_grp = ap.add_mutually_exclusive_group()
    wiki_grp.add_argument(
        "--wiki-panel",
        default="auto",
        help="wiki TSV path relative to data/, 'auto' (default: discover */wiki.tsv), or 'none'",
    )
    wiki_grp.add_argument("--no-wiki-panel", action="store_true", help="disable reference panel auto-discovery")
    ap.add_argument("--wiki-id", default="wiki", help="reference panel id (default: wiki)")
    ap.add_argument("--wiki-title", default="Wiki", help="reference panel title (default: Wiki)")
    ap.add_argument("--wiki-key", default="J", help="reference panel keybind (default: J)")
    ap.add_argument("--login-art", type=Path, default=None, help="optional login art dir with client.json and PNGs")
    ap.add_argument(
        "--require-login",
        action="store_true",
        help="fail verification unless client.json declares valid backdrop, logo, and serviceName",
    )


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    ap = subparsers.add_parser(
        "export",
        help="export a built D2R mod data tree as a verified d2-mod package (mod.toml + data/)",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _configure_parser(ap)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="rustkit export",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _configure_parser(ap)
    return ap


def run(args: argparse.Namespace) -> int:
    out_raw = args.out or os.environ.get("D2MOD_OUT", "")
    if not out_raw:
        print("error: pass --out <dir> (or set D2MOD_OUT)", file=sys.stderr)
        return 2
    out = Path(out_raw)
    wiki_panel = "none" if args.no_wiki_panel else args.wiki_panel
    require_login = bool(args.require_login)

    expected_meta: dict[str, Any] | None = None
    if args.mod_id or args.name or args.data_profile or args.game_rules:
        expected_meta = {}
        if args.mod_id:
            expected_meta["id"] = args.mod_id
        if args.name:
            expected_meta["name"] = args.name
        if args.version and not args.verify_only:
            expected_meta["version"] = args.version
        if args.data_profile:
            expected_meta["data_profile"] = args.data_profile
        if args.game_rules:
            expected_meta["game_rules"] = args.game_rules

    try:
        if not args.verify_only:
            if not args.mod_id:
                raise ExportError("pass --id <mod-id> when exporting a package")
            source = resolve_source(args.source)
            print(f"source: {source}\nout:    {out}\nmode:   {args.mode}")
            used = export(
                source,
                out,
                mod_id=args.mod_id,
                name=args.name,
                version=args.version,
                data_profile=args.data_profile,
                game_rules=args.game_rules,
                mode=args.mode,
                wiki_panel=wiki_panel,
                wiki_id=args.wiki_id,
                wiki_title=args.wiki_title,
                wiki_key=args.wiki_key,
                login_art=args.login_art,
                require_login=require_login,
            )
            print(
                f"exported {used['copy'] + used['hardlink']} files "
                f"(copied {used['copy']}, hardlinked {used['hardlink']})"
            )
            if args.login_art is not None:
                print(f"login art: {used.get('login_sprites', 0)} sprites from {args.login_art}")
                require_login = True
        errors, counts = verify(
            out,
            expected_meta=expected_meta,
            require_login=require_login,
            expect_wiki_auto=(not args.verify_only and wiki_panel == "auto"),
            wiki_id=args.wiki_id,
            wiki_title=args.wiki_title,
            wiki_key=args.wiki_key,
        )
    except ExportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"verify {out}:")
    print_counts(counts)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print(f"verify FAILED ({len(errors)} errors)", file=sys.stderr)
        return 1
    print(f"verify OK: {MARKER} parses, {counts['total']} files")
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
