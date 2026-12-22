#!/usr/bin/env python3
"""Check what a D2R Rust-stack project needs from the toolkit and environment, by capability.

Adapted from Nugwa628/d2rAI-toolkit (MIT) and rewritten for the 5andr0 Rust stack.

    python3 <toolkit>/tools/doctor.py [--project DIR] [--capability CAP ...] [--json]

Capabilities:
  docs       Python 3.9+ and git (default)
  data       Python stdlib table/JSON modules
  rust       rustc, cargo, rustup, and the wasm32-unknown-unknown target
  cross-win  clang, lld-link, and cargo-xwin or cargo-zigbuild
  game       read-only D2R_GAME (CASC), writable D2R_GAME_FILES cache, dxbc-shader-translator
  xvfb       Xvfb, xdotool, import (ImageMagick), and pactl
  realm      PostgreSQL 16 (initdb/pg_ctl), d2-gateway, and d2-server
  port       optional D2RLoader source mod directory check (D2R_PORT_SOURCE)

Each check reports `OK`, `MISSING` (required by a requested capability), or `OPTIONAL` (needed only by
other capabilities, or explicitly optional). Strictly read-only: never clones, moves, or deletes any
checkout or file. Exit 1 when anything is MISSING, else 0.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("_d2r_rust_toolkit_path", HERE / "toolkit_path.py")
tp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tp)

CAPS = ("docs", "data", "rust", "cross-win", "game", "xvfb", "realm", "port")
ALL = CAPS
PG16_DIRS = (
    Path("/usr/lib/postgresql/16/bin"),
    Path("/usr/pgsql-16/bin"),
    Path("/opt/homebrew/opt/postgresql@16/bin"),
)


@dataclass
class CheckResult:
    status: str  # "OK", "MISSING", "OPTIONAL"
    thing: str
    capabilities: list[str]
    fix: str = ""


@dataclass
class Report:
    wanted: set[str]
    json_mode: bool = False
    missing: bool = False
    entries: list[CheckResult] = field(default_factory=list)

    def _emit(self, status: str, caps, thing: str, fix: str = "") -> None:
        cap_list = list(caps)
        self.entries.append(CheckResult(status=status, thing=thing, capabilities=cap_list, fix=fix))
        if status == "MISSING":
            self.missing = True
        if not self.json_mode:
            if status == "OK":
                print(f"OK: {thing}")
            elif status == "MISSING":
                print(f"MISSING: {thing} - {fix}")
            else:
                suffix = f" (needed for: {', '.join(cap_list)})" if cap_list else ""
                print(f"OPTIONAL: {thing} - {fix}{suffix}")

    def line(self, caps, thing: str, ok: bool, fix: str = "") -> bool:
        if ok:
            self._emit("OK", caps, thing)
        elif self.wanted & set(caps):
            self._emit("MISSING", caps, thing, fix)
        else:
            self._emit("OPTIONAL", caps, thing, fix)
        return ok

    def optional(self, caps, thing: str, fix: str) -> None:
        self._emit("OPTIONAL", caps, thing, fix)


def _run(cmd: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True)
    except OSError:
        return None


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    return _run(["git", "-C", str(root), *args])


def _tool_version(exe: str) -> str:
    res = _run([exe, "--version"])
    if res and res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip().splitlines()[0]
    return ""


def _find_pg_tool(name: str, env: dict[str, str]) -> tuple[str | None, str]:
    """Locate a PostgreSQL 16 binary on PATH or standard PG16 install directories."""
    candidates: list[str] = []
    pg_bin = env.get("PG16_BIN") or env.get("POSTGRESQL_BIN")
    if pg_bin:
        p = Path(pg_bin) / name
        if p.is_file() and os.access(p, os.X_OK):
            candidates.append(str(p))
    on_path = shutil.which(name, path=env.get("PATH"))
    if on_path:
        candidates.append(on_path)
    for d in PG16_DIRS:
        p = d / name
        if p.is_file() and os.access(p, os.X_OK):
            candidates.append(str(p))
    seen: set[str] = set()
    first_found: tuple[str | None, str] = (None, "")
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        ver = _tool_version(cand)
        if first_found[0] is None:
            first_found = (cand, ver)
        if " 16." in ver or ver.endswith(" 16"):
            return cand, ver
    return first_found


def _resolve_binary(env: dict[str, str], env_var: str, exe_name: str) -> str | None:
    override = env.get(env_var)
    if override:
        p = Path(override).expanduser()
        return str(p) if p.is_file() and os.access(p, os.X_OK) else None
    return shutil.which(exe_name, path=env.get("PATH"))


def check_pin(r: Report, project: Path, tk: Path) -> bool:
    """Return False when the found toolkit is not at the pin (other checks would describe the wrong commit)."""
    found = tp.read_pin(project, tk)
    if found is None:
        r.optional(
            (),
            "toolkit.version pin",
            f"none found from {project}, so any toolkit commit is used; to pin: "
            f'git -C "{tk}" rev-parse HEAD > toolkit.version',
        )
        return True
    _, pin = found
    problem = tp.check_pin(project, tk)
    if problem is None:
        return r.line(ALL, f"toolkit pin {pin}", True)
    if not tp._SHA.fullmatch(pin):
        return r.line(ALL, f"toolkit pin {pin}", False, problem)
    res = _git(tk, "rev-parse", "--verify", "-q", f"{pin}^{{commit}}")
    sha = res.stdout.strip() if res and res.returncode == 0 and res.stdout.strip() else pin
    pinned = f"{tk}-{sha[:12]}"
    return r.line(
        ALL,
        f"toolkit pin {pin}",
        False,
        f"{problem}; make a pinned worktree and point {tp.ENV_TOOLKIT} at it, then rerun:\n"
        f'    git -C "{tk}" worktree add --detach "{pinned}" {sha}\n'
        f'    export {tp.ENV_TOOLKIT}="{pinned}"',
    )


def check_data(r: Report) -> None:
    required = ("json", "csv", "pathlib", "struct")
    missing = []
    for mod in required:
        try:
            importlib.import_module(mod)
        except ImportError:
            missing.append(mod)
    r.line(
        ("data",),
        f"Python stdlib data modules ({', '.join(required)})",
        not missing,
        f"missing stdlib modules: {', '.join(missing)}",
    )


def check_rust(r: Report, env: dict[str, str]) -> None:
    path_env = env.get("PATH")
    rustc = shutil.which("rustc", path=path_env)
    cargo = shutil.which("cargo", path=path_env)
    rustup = shutil.which("rustup", path=path_env)

    rustc_label = f"rustc ({_tool_version(rustc)})" if rustc and _tool_version(rustc) else "rustc"
    r.line(("rust",), rustc_label, rustc is not None, "install Rust via https://rustup.rs and put ~/.cargo/bin on PATH")
    r.line(("rust",), "cargo", cargo is not None, "install Rust via https://rustup.rs so cargo is on PATH")
    r.line(("rust",), "rustup", rustup is not None, "install rustup to manage Rust toolchains and targets")

    wasm_ok = False
    if rustup is not None:
        res = _run([rustup, "target", "list", "--installed"])
        if res and res.returncode == 0:
            wasm_ok = "wasm32-unknown-unknown" in res.stdout.splitlines()
    r.line(
        ("rust",),
        "rustup target wasm32-unknown-unknown",
        wasm_ok,
        "run `rustup target add wasm32-unknown-unknown` (needed for WASM mod plugins)",
    )


def check_cross_win(r: Report, env: dict[str, str]) -> None:
    path_env = env.get("PATH")
    clang = shutil.which("clang", path=path_env)
    lld_link = shutil.which("lld-link", path=path_env)
    xwin = shutil.which("cargo-xwin", path=path_env)
    zigbuild = shutil.which("cargo-zigbuild", path=path_env)

    r.line(("cross-win",), "clang", clang is not None, "install LLVM/clang (e.g. `sudo apt install clang`)")
    r.line(("cross-win",), "lld-link", lld_link is not None, "install LLD (e.g. `sudo apt install lld`)")
    builder = "cargo-xwin" if xwin else ("cargo-zigbuild" if zigbuild else "cargo-xwin or cargo-zigbuild")
    r.line(
        ("cross-win",),
        f"Windows cross-build driver ({builder})",
        xwin is not None or zigbuild is not None,
        "install `cargo-xwin` (`cargo install cargo-xwin`) or `cargo-zigbuild` (`cargo install cargo-zigbuild`)",
    )


def check_game(r: Report, env: dict[str, str]) -> None:
    game_raw = env.get("D2R_GAME", "").strip()
    game = Path(game_raw).expanduser() if game_raw else None
    game_ok = bool(
        game
        and game.is_dir()
        and ((game / ".build.info").is_file() or (game / "Data" / "data").is_dir())
    )
    r.line(
        ("game",),
        f"D2R_GAME read-only CASC ({game_raw or 'unset'})",
        game_ok,
        "set D2R_GAME to a read-only D2R retail install containing .build.info / Data/data (never write into it)",
    )

    cache_raw = env.get("D2R_GAME_FILES", "").strip()
    cache = Path(cache_raw).expanduser() if cache_raw else None
    same_as_game = bool(game and cache and game.exists() and cache.exists() and game.resolve() == cache.resolve())
    cache_ok = bool(cache and cache.is_dir() and os.access(cache, os.W_OK) and not same_as_game)
    if same_as_game:
        cache_fix = "D2R_GAME_FILES must be a separate writable cache directory, NOT the read-only D2R_GAME install"
    else:
        cache_fix = "create a writable cache folder and set D2R_GAME_FILES=/path/to/cache (separate from D2R_GAME)"
    r.line(("game",), f"D2R_GAME_FILES writable cache ({cache_raw or 'unset'})", cache_ok, cache_fix)

    translator = _resolve_binary(env, "D2R_TRANSLATOR", "dxbc-shader-translator")
    r.line(
        ("game",),
        f"dxbc-shader-translator ({translator or 'not found'})",
        translator is not None,
        "build or install dxbc-shader-translator and put it on PATH or set D2R_TRANSLATOR=/path/to/dxbc-shader-translator",
    )


def check_xvfb(r: Report, env: dict[str, str]) -> None:
    path_env = env.get("PATH")
    tools = (
        ("Xvfb", "install Xvfb (e.g. `sudo apt install xvfb`)"),
        ("xdotool", "install xdotool (e.g. `sudo apt install xdotool`)"),
        ("import", "install ImageMagick so `import` is available (e.g. `sudo apt install imagemagick`)"),
        ("pactl", "install PulseAudio/PipeWire utils so `pactl` is available (e.g. `sudo apt install pulseaudio-utils`)"),
    )
    for exe, fix in tools:
        r.line(("xvfb",), exe, shutil.which(exe, path=path_env) is not None, fix)


def check_realm(r: Report, env: dict[str, str]) -> None:
    initdb, initdb_ver = _find_pg_tool("initdb", env)
    initdb_is_16 = bool(initdb and (" 16." in initdb_ver or initdb_ver.endswith(" 16")))
    initdb_label = f"PostgreSQL 16 initdb ({initdb_ver or initdb or 'not found'})"
    r.line(
        ("realm",),
        initdb_label,
        initdb_is_16,
        "install PostgreSQL 16 (`sudo apt install postgresql-16`) and ensure initdb 16 is on PATH or PG16_BIN",
    )

    pg_ctl, pg_ctl_ver = _find_pg_tool("pg_ctl", env)
    pg_ctl_is_16 = bool(pg_ctl and (" 16." in pg_ctl_ver or pg_ctl_ver.endswith(" 16")))
    pg_ctl_label = f"PostgreSQL 16 pg_ctl ({pg_ctl_ver or pg_ctl or 'not found'})"
    r.line(
        ("realm",),
        pg_ctl_label,
        pg_ctl_is_16,
        "install PostgreSQL 16 (`sudo apt install postgresql-16`) and ensure pg_ctl 16 is on PATH or PG16_BIN",
    )

    gateway = _resolve_binary(env, "D2_GATEWAY_BIN", "d2-gateway")
    r.line(
        ("realm",),
        f"d2-gateway ({gateway or 'not found'})",
        gateway is not None,
        "build d2-gateway (`cargo build --release --features quic`) and put it on PATH or set D2_GATEWAY_BIN",
    )

    server = _resolve_binary(env, "D2_SERVER_BIN", "d2-server")
    r.line(
        ("realm",),
        f"d2-server ({server or 'not found'})",
        server is not None,
        "build d2-server (`cargo build --release --features quic`) and put it on PATH or set D2_SERVER_BIN",
    )


def check_port(r: Report, env: dict[str, str]) -> None:
    src_raw = (env.get("D2R_PORT_SOURCE") or env.get("D2R_SOURCE_MOD") or "").strip()
    if not src_raw:
        r.optional(
            ("port",),
            "D2RLoader source mod dir (D2R_PORT_SOURCE not set)",
            "set D2R_PORT_SOURCE=/path/to/source-mod when porting a D2RLoader mod",
        )
        return
    src = Path(src_raw).expanduser()
    r.line(
        ("port",),
        f"D2RLoader source mod dir ({src_raw})",
        src.is_dir(),
        f"D2R_PORT_SOURCE={src_raw} does not exist or is not a directory",
    )


def run_doctor(project: Path, capabilities: set[str], json_mode: bool = False, env: dict[str, str] | None = None) -> tuple[int, dict]:
    env = dict(os.environ if env is None else env)
    r = Report(wanted=capabilities, json_mode=json_mode)
    project = project.resolve()
    tk: Path | None = None

    r.line(ALL, f"Python {sys.version.split()[0]}", sys.version_info >= (3, 9), "install Python 3.9 or newer")
    git_ok = r.line(ALL, "git", shutil.which("git", path=env.get("PATH")) is not None, "install git and put it on PATH")
    if git_ok:
        try:
            tk = tp.find_toolkit_dir(project, env=env)
        except tp.ToolkitNotFound as e:
            r.line(ALL, "toolkit", False, f"{e} (git clone {tp.TOOLKIT_DIRNAME} beside the project, then rerun)")
        else:
            r.line(ALL, f"toolkit {tk}", True)
            if check_pin(r, project, tk):
                check_data(r)
                check_rust(r, env)
                check_cross_win(r, env)
                check_game(r, env)
                check_xvfb(r, env)
                check_realm(r, env)
                check_port(r, env)

    payload = {
        "ok": not r.missing,
        "project": str(project),
        "toolkit": str(tk) if tk is not None else None,
        "requested_capabilities": sorted(capabilities),
        "checks": [
            {
                "status": c.status,
                "thing": c.thing,
                "capabilities": c.capabilities,
                "fix": c.fix,
            }
            for c in r.entries
        ],
    }
    return int(r.missing), payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check a D2R Rust-stack project's toolkit and toolchain prerequisites (read-only).")
    ap.add_argument("--project", type=Path, default=Path.cwd(), help="project folder (default: current folder)")
    ap.add_argument(
        "--capability",
        action="append",
        choices=CAPS,
        help="capability to require (repeatable; default: docs)",
    )
    ap.add_argument("--all", action="store_true", help="require every capability")
    ap.add_argument("--json", dest="json_mode", action="store_true", help="emit machine-readable JSON output")
    a = ap.parse_args(argv)
    wanted = set(CAPS) if a.all else set(a.capability or ["docs"])
    rc, payload = run_doctor(a.project, wanted, json_mode=a.json_mode)
    if a.json_mode:
        print(json.dumps(payload, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())
