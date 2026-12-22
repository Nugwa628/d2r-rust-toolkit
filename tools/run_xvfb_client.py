#!/usr/bin/env python3
"""Strictly muted Linux Vulkan Xvfb runner for 5andr0 d2r-client live checks.

MIT License. Genericized from owner-authored live Linux Vulkan smoke harnesses.

Enforces:
  * Isolated D2R_SETTINGS_DIR, HOME, XDG_CONFIG_HOME, XDG_DATA_HOME, XDG_CACHE_HOME
  * Mandatory defense-in-depth mute environment:
      D2R_AUDIO=0, D2R_MUSIC=0, D2R_AUDIO_3D=0, D2R_AUDIO_STEAM=0,
      D2R_LOGO_VIDEO=0, D2R_AUDIO_OFFLINE=44100
  * Vulkan software WSI over Xvfb (MESA_VK_WSI_DEBUG=sw) & 32 MiB stack (RUST_MIN_STACK=33554432)
  * Desktop session hygiene: unsets WAYLAND_DISPLAY and XDG_SESSION_TYPE (zero focus steal)
  * Strict 16:9 Xvfb geometry (default 1600x900x24; d2r-map rejects non-16:9 such as 800x600)
  * Read-only retail install vs writable cache guard (D2R_GAME != D2R_GAME_FILES)
  * Game-stream-only `pactl` audit that NEVER matches or touches non-game apps (Firefox, Spotify, mpv, etc.)
  * Ordered teardown: d2r-client -> d2-server -> Xvfb (never kills Xvfb before d2r-client)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

DEFAULT_DISPLAY = ":96"
DEFAULT_GEOMETRY = "1600x900x24"
DEFAULT_AUDIO_OFFLINE_HZ = "44100"
DEFAULT_RUST_MIN_STACK = "33554432"

MANDATORY_MUTE_ENV: dict[str, str] = {
    "D2R_AUDIO": "0",
    "D2R_MUSIC": "0",
    "D2R_AUDIO_3D": "0",
    "D2R_AUDIO_STEAM": "0",
    "D2R_LOGO_VIDEO": "0",
    "D2R_AUDIO_OFFLINE": DEFAULT_AUDIO_OFFLINE_HZ,
}

MANDATORY_RUNTIME_ENV: dict[str, str] = {
    "MESA_VK_WSI_DEBUG": "sw",
    "RUST_MIN_STACK": DEFAULT_RUST_MIN_STACK,
}

UNSET_SESSION_VARS: tuple[str, ...] = (
    "WAYLAND_DISPLAY",
    "XDG_SESSION_TYPE",
)

LOW_SETTINGS_ENV: dict[str, str] = {
    "D2R_TEXTURE_QUALITY": "low",
    "D2R_TEXTURE_ANISOTROPY": "1x",
    "D2R_CHARACTER_DETAIL": "low",
    "D2R_ENVIRONMENT_DETAIL": "low",
    "D2R_TRANSPARENCY_QUALITY": "low",
    "D2R_VFX_QUALITY": "low",
    "D2R_VFX_LIGHTING_QUALITY": "low",
    "D2R_SHADOW_QUALITY": "1",
    "D2R_ANTIALIASING": "0",
    "D2R_AMBIENT_OCCLUSION": "0",
    "D2R_FRAMECAP": "15",
}

_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)(?:x(\d+))?$")
_DISPLAY_RE = re.compile(r"^:(\d+)$")

# Strict game-only matcher for PulseAudio/PipeWire sink-inputs.
# Matches ONLY D2R/Diablo/Wine game binaries/application names — never browsers, music players, or system apps.
_GAME_AUDIO_RE = re.compile(
    r"(?:^|[^a-z0-9])(d2r-client(?:\.exe)?|d2r(?:\.exe)?|diablo(?:\s*ii|\s*2)?|wine(?:64)?(?:-preloader)?)(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
_SINK_INPUT_HEADER_RE = re.compile(r"^Sink Input #(\d+)\s*$")
_PROP_RE = re.compile(r'^\s*([a-zA-Z0-9._-]+)\s*=\s*"([^"]*)"\s*$')


@dataclass(frozen=True)
class SinkInputMatch:
    index: str
    app_name: str
    binary: str
    raw_summary: str


def validate_display(display: str) -> str:
    """Validate private Xvfb display spec such as ':96' (rejects ':0' host desktop)."""
    m = _DISPLAY_RE.fullmatch(display.strip())
    if not m:
        raise ValueError(f"invalid Xvfb display {display!r}: expected ':<num>' (e.g. ':96')")
    if int(m.group(1)) == 0:
        raise ValueError("refusing host desktop display ':0'; use a private Xvfb display like ':96'")
    return f":{m.group(1)}"


def validate_geometry(geometry: str) -> tuple[int, int, int]:
    """Validate strict 16:9 Xvfb screen geometry (WxH or WxHxD, default depth 24)."""
    m = _GEOMETRY_RE.fullmatch(geometry.strip())
    if not m:
        raise ValueError(f"invalid geometry {geometry!r}: expected WxH or WxHxD (e.g. '1600x900x24')")
    width = int(m.group(1))
    height = int(m.group(2))
    depth = int(m.group(3) or "24")
    if width <= 0 or height <= 0:
        raise ValueError(f"geometry dimensions must be positive: {geometry!r}")
    if width * 9 != height * 16:
        raise ValueError(
            f"geometry {width}x{height} is not strict 16:9 "
            "(d2r-map rejects non-16:9 aspects such as 800x600; use 1600x900x24 or 800x450x24)"
        )
    if depth not in (16, 24, 32):
        raise ValueError(f"unsupported color depth {depth} in {geometry!r}; expected 16, 24, or 32")
    return width, height, depth


def validate_game_dirs(game_dir: Path, cache_dir: Path) -> tuple[Path, Path]:
    """Ensure D2R_GAME (read-only retail install) and D2R_GAME_FILES (writable cache) are distinct."""
    game_res = game_dir.resolve()
    cache_res = cache_dir.resolve()
    if game_res == cache_res:
        raise ValueError(
            f"D2R_GAME ({game_res}) and D2R_GAME_FILES ({cache_res}) must be different directories "
            "(D2R_GAME is the read-only retail install; D2R_GAME_FILES is a writable cache)"
        )
    try:
        cache_res.relative_to(game_res)
    except ValueError:
        pass
    else:
        raise ValueError(
            f"D2R_GAME_FILES ({cache_res}) must not be inside read-only D2R_GAME ({game_res})"
        )
    return game_res, cache_res


def build_muted_env(
    *,
    run_dir: Path,
    game_dir: Path,
    cache_dir: Path,
    display: str = DEFAULT_DISPLAY,
    translator: Path | None = None,
    mods_dir: Path | None = None,
    vk_icd: Path | None = None,
    low_settings: bool = False,
    extra_env: Mapping[str, str] | None = None,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Construct the strictly muted, isolated Linux Xvfb environment for d2r-client."""
    disp = validate_display(display)
    game_res, cache_res = validate_game_dirs(game_dir, cache_dir)
    run_res = run_dir.resolve()
    home_dir = run_res / "home"
    settings_dir = run_res / "settings"

    env = dict(os.environ if base_env is None else base_env)

    # Apply caller extras first so mandatory mute/isolation invariants can NEVER be overridden.
    if extra_env:
        env.update(extra_env)

    for var in UNSET_SESSION_VARS:
        env.pop(var, None)

    if low_settings:
        env.update(LOW_SETTINGS_ENV)

    env.update(
        {
            "DISPLAY": disp,
            "D2R_GAME": str(game_res),
            "D2R_GAME_FILES": str(cache_res),
            "D2R_SETTINGS_DIR": str(settings_dir),
            "HOME": str(home_dir),
            "XDG_CONFIG_HOME": str(home_dir / ".config"),
            "XDG_DATA_HOME": str(home_dir / ".local" / "share"),
            "XDG_CACHE_HOME": str(home_dir / ".cache"),
        }
    )

    if translator is not None:
        env["D2R_TRANSLATOR"] = str(translator.resolve())
    if mods_dir is not None:
        env["D2R_MODS_DIR"] = str(mods_dir.resolve())
    if vk_icd is not None:
        env["VK_ICD_FILENAMES"] = str(vk_icd)

    # Mandatory runtime and mute invariants always win last.
    env.update(MANDATORY_RUNTIME_ENV)
    env.update(MANDATORY_MUTE_ENV)
    return env


def _is_game_audio_identity(value: str) -> bool:
    return bool(value and _GAME_AUDIO_RE.search(value))


def find_game_audio_streams(pactl_output: str) -> list[SinkInputMatch]:
    """Parse `pactl list sink-inputs` (detailed) OR `pactl list short sink-inputs` and return ONLY game streams.

    Non-game applications (Firefox, Spotify, mpv, Chrome, VLC, Discord, OBS, etc.) are never matched.
    """
    matches: list[SinkInputMatch] = []
    if not pactl_output.strip():
        return matches

    lines = pactl_output.splitlines()
    if any(_SINK_INPUT_HEADER_RE.match(ln) for ln in lines):
        cur_id: str | None = None
        props: dict[str, str] = {}

        def flush() -> None:
            if cur_id is None:
                return
            app_name = props.get("application.name", "")
            binary = props.get("application.process.binary", "")
            media = props.get("media.name", "")
            if (
                _is_game_audio_identity(app_name)
                or _is_game_audio_identity(binary)
                or _is_game_audio_identity(media)
            ):
                matches.append(
                    SinkInputMatch(
                        index=cur_id,
                        app_name=app_name,
                        binary=binary,
                        raw_summary=f"Sink Input #{cur_id} app={app_name!r} binary={binary!r}",
                    )
                )

        for ln in lines:
            hdr = _SINK_INPUT_HEADER_RE.match(ln)
            if hdr:
                flush()
                cur_id = hdr.group(1)
                props = {}
                continue
            pm = _PROP_RE.match(ln)
            if pm and cur_id is not None:
                props[pm.group(1)] = pm.group(2)
        flush()
        return matches

    # Fallback: `pactl list short sink-inputs` tab-separated lines
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            continue
        cols = stripped.split("\t")
        idx = cols[0] if cols else "?"
        if _is_game_audio_identity(stripped):
            matches.append(
                SinkInputMatch(
                    index=idx,
                    app_name="",
                    binary="",
                    raw_summary=stripped,
                )
            )
    return matches


def audit_game_audio(
    tag: str,
    *,
    log_dir: Path | None = None,
    runner: Callable = subprocess.run,
) -> list[SinkInputMatch]:
    """Audit active PulseAudio/PipeWire sink-inputs and raise if any game audio stream is present."""
    if shutil.which("pactl") is None and runner is subprocess.run:
        print(f"[audio:{tag}] pactl not installed; skipping sink-input probe")
        return []
    proc = runner(["pactl", "list", "sink-inputs"], capture_output=True, text=True)
    raw = proc.stdout or ""
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"audio_{tag}.log").write_text(raw, encoding="utf-8")
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        print(
            f"[audio:{tag}] warning: pactl exited {proc.returncode}; audio stream check incomplete"
            + (f" ({err})" if err else ""),
            file=sys.stderr,
        )
        return []
    matches = find_game_audio_streams(raw)
    if matches:
        summary = "; ".join(m.raw_summary for m in matches)
        raise RuntimeError(f"UNMUTED GAME AUDIO STREAM DETECTED at {tag}: {summary}")
    print(f"[audio:{tag}] game_audio_streams=0")
    return matches


def stop_process(proc, label: str, *, grace_seconds: float = 6.0) -> None:
    """Gracefully terminate one process with SIGTERM, escalating to SIGKILL on timeout."""
    if proc is None:
        return
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3.0)
    print(f"[teardown] stopped {label}")


def teardown_processes(
    *,
    client=None,
    server=None,
    gateway=None,
    xvfb=None,
    grace_seconds: float = 6.0,
) -> list[str]:
    """Stop processes in strict safe order: d2r-client -> d2-server -> d2-gateway -> Xvfb.

    Returns the ordered list of labels that were actually requested to stop.
    """
    order: list[tuple[str, object]] = [
        ("d2r-client", client),
        ("d2-server", server),
        ("d2-gateway", gateway),
        ("Xvfb", xvfb),
    ]
    stopped: list[str] = []
    for label, proc in order:
        if proc is not None:
            stop_process(proc, label, grace_seconds=grace_seconds)
            stopped.append(label)
    return stopped


def wait_for_x11_socket(display: str, timeout: float = 10.0) -> Path:
    disp_num = validate_display(display)[1:]
    sock = Path(f"/tmp/.X11-unix/X{disp_num}")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sock.exists():
            return sock
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for Xvfb socket {sock}")


def wait_for_log_pattern(log_path: Path, pattern: str, timeout: float = 45.0) -> None:
    regex = re.compile(pattern, re.IGNORECASE)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if log_path.is_file():
            text = log_path.read_text(encoding="utf-8", errors="replace")
            if regex.search(text):
                return
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for /{pattern}/ in {log_path}")


def capture_screenshot(display: str, out_path: Path, runner: Callable = subprocess.run) -> Path:
    """Capture the private Xvfb root window with ImageMagick `import`."""
    disp = validate_display(display)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    runner(["import", "-display", disp, "-window", "root", str(out_path)], check=True)
    return out_path


def _parse_env_overrides(items: Iterable[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"invalid --env {item!r}: expected KEY=VALUE")
        k, v = item.split("=", 1)
        if not k:
            raise ValueError(f"invalid --env {item!r}: empty variable name")
        out[k] = v
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="run_xvfb_client.py",
        description="Run d2r-client under a strictly muted, isolated Linux Vulkan Xvfb display.",
    )
    ap.add_argument("--client-bin", type=Path, required=True, help="Path to native Linux d2r-client binary")
    ap.add_argument("--game-dir", type=Path, required=True, help="Read-only retail D2R install (D2R_GAME)")
    ap.add_argument("--cache-dir", type=Path, required=True, help="Writable asset cache dir (D2R_GAME_FILES)")
    ap.add_argument("--run-dir", type=Path, required=True, help="Isolated run dir for settings/home/logs/shots")
    ap.add_argument("--server-bin", type=Path, help="Optional standalone d2-server binary to manage alongside client")
    ap.add_argument("--server-arg", action="append", default=[], help="Argument forwarded to --server-bin (repeatable)")
    ap.add_argument("--translator", type=Path, help="Path to dxbc-shader-translator (D2R_TRANSLATOR)")
    ap.add_argument("--mods-dir", type=Path, help="Mod packages directory (D2R_MODS_DIR)")
    ap.add_argument("--vk-icd", type=Path, help="Optional Vulkan ICD JSON path (VK_ICD_FILENAMES)")
    ap.add_argument("--display", default=DEFAULT_DISPLAY, help=f"Private Xvfb display (default: {DEFAULT_DISPLAY})")
    ap.add_argument(
        "--geometry",
        default=DEFAULT_GEOMETRY,
        help=f"Strict 16:9 Xvfb geometry WxHxD (default: {DEFAULT_GEOMETRY})",
    )
    ap.add_argument("--low-settings", action="store_true", help="Apply low-graphics env profile for smoke runs")
    ap.add_argument("--env", action="append", default=[], help="Extra KEY=VALUE env var (cannot override mute/isolation)")
    ap.add_argument("--wait-log", help="Optional regex to wait for in client.log before capturing/exiting")
    ap.add_argument("--duration", type=float, default=15.0, help="Seconds to run after startup/readiness (default: 15)")
    ap.add_argument("--timeout", type=float, default=45.0, help="Startup/readiness wait timeout in seconds (default: 45)")
    ap.add_argument("--screenshot", type=Path, help="Optional PNG path captured via `import` before teardown")
    ap.add_argument("--dry-run", action="store_true", help="Validate config and print exact launch plan/env without running")
    ap.add_argument(
        "client_args",
        nargs=argparse.REMAINDER,
        help="Arguments passed to d2r-client (prefix with `--` to separate options)",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    client_args = list(args.client_args)
    if client_args and client_args[0] == "--":
        client_args = client_args[1:]

    try:
        display = validate_display(args.display)
        w, h, d = validate_geometry(args.geometry)
        geometry = f"{w}x{h}x{d}"
        extra = _parse_env_overrides(args.env)
        env = build_muted_env(
            run_dir=args.run_dir,
            game_dir=args.game_dir,
            cache_dir=args.cache_dir,
            display=display,
            translator=args.translator,
            mods_dir=args.mods_dir,
            vk_icd=args.vk_icd,
            low_settings=args.low_settings,
            extra_env=extra,
        )
    except ValueError as exc:
        print(f"run_xvfb_client: {exc}", file=sys.stderr)
        return 2

    xvfb_cmd = ["Xvfb", display, "-screen", "0", geometry, "-nolisten", "tcp"]
    server_cmd = [str(args.server_bin), *args.server_arg] if args.server_bin else None
    client_cmd = [str(args.client_bin), *client_args]

    plan = {
        "dry_run": args.dry_run,
        "display": display,
        "geometry": geometry,
        "xvfb_cmd": xvfb_cmd,
        "server_cmd": server_cmd,
        "client_cmd": client_cmd,
        "teardown_order": ["d2r-client", "d2-server", "Xvfb"],
        "unset_env": list(UNSET_SESSION_VARS),
        "enforced_env": {
            k: env[k]
            for k in (
                "DISPLAY",
                *MANDATORY_MUTE_ENV.keys(),
                *MANDATORY_RUNTIME_ENV.keys(),
                "D2R_GAME",
                "D2R_GAME_FILES",
                "D2R_SETTINGS_DIR",
                "HOME",
                "XDG_CONFIG_HOME",
                "XDG_DATA_HOME",
                "XDG_CACHE_HOME",
                "D2R_TRANSLATOR",
                "D2R_MODS_DIR",
                "VK_ICD_FILENAMES",
            )
            if k in env
        },
    }

    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return 0

    for sub in ("home", "settings", "logs", "shots"):
        (args.run_dir / sub).mkdir(parents=True, exist_ok=True)
    logs_dir = args.run_dir / "logs"

    audit_game_audio("before", log_dir=logs_dir)

    xvfb_proc = server_proc = client_proc = None
    open_logs = []
    exit_code = 0

    def _check_child_health() -> int | None:
        for label, proc in (("d2r-client", client_proc), ("d2-server", server_proc)):
            if proc is not None:
                rc = proc.poll()
                if rc is not None and rc != 0:
                    print(f"[error] {label} exited prematurely with code {rc}", file=sys.stderr)
                    return 1
        return None

    try:
        xvfb_log = (logs_dir / "xvfb.log").open("w", encoding="utf-8")
        open_logs.append(xvfb_log)
        xvfb_proc = subprocess.Popen(xvfb_cmd, stdout=xvfb_log, stderr=subprocess.STDOUT)
        wait_for_x11_socket(display, timeout=10.0)

        if server_cmd is not None:
            srv_log = (logs_dir / "server.log").open("w", encoding="utf-8")
            open_logs.append(srv_log)
            server_proc = subprocess.Popen(server_cmd, env=env, stdout=srv_log, stderr=subprocess.STDOUT)

        cli_log_path = logs_dir / "client.log"
        cli_log = cli_log_path.open("w", encoding="utf-8")
        open_logs.append(cli_log)
        client_proc = subprocess.Popen(client_cmd, env=env, stdout=cli_log, stderr=subprocess.STDOUT)

        if args.wait_log:
            wait_for_log_pattern(cli_log_path, args.wait_log, timeout=args.timeout)
        if args.duration > 0:
            deadline = time.monotonic() + args.duration
            while time.monotonic() < deadline:
                failed = _check_child_health()
                if failed is not None:
                    exit_code = failed
                    break
                time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))

        if exit_code == 0:
            failed = _check_child_health()
            if failed is not None:
                exit_code = failed

        audit_game_audio("during", log_dir=logs_dir)
        if exit_code == 0 and args.screenshot:
            capture_screenshot(display, args.screenshot)
    finally:
        teardown_processes(client=client_proc, server=server_proc, xvfb=xvfb_proc)
        for fh in open_logs:
            fh.close()
        audit_game_audio("after", log_dir=logs_dir)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
