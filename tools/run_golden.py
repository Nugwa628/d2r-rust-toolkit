#!/usr/bin/env python3
"""Compile <rule>_emit.cpp golden emitters against read-only C++ oracle headers and write <rule>.tsv.

MIT License — genericized for d2r-rust-toolkit.

Usage:
  run_golden.py --oracle-root <cpp-repo> --scratch-dir <tmp> --out-dir <tsv-dir> \\
      --emitters-dir <dir> [--include-dir <subdir> ...] --all [--check]

Each emitter includes ``emit_common.h`` and stamps its first TSV line with
``# oracle <sha> <relpath>`` using ``GOLDEN_ORACLE_SHA`` passed on the compiler
command line. The oracle root is treated strictly as read-only.
"""
from __future__ import annotations

import argparse
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RULE_RE = re.compile(r"[A-Za-z0-9_]+")
MAX_DIFF_LINES = 40


class GoldenError(Exception):
    pass


def env_or(flag_value: str | None, env_name: str) -> str | None:
    return flag_value if flag_value is not None else os.environ.get(env_name)


def oracle_sha(oracle_root: Path, explicit_sha: str | None = None) -> str:
    if explicit_sha is not None:
        sha = explicit_sha.strip()
        if not sha:
            raise GoldenError("--oracle-sha must not be empty")
        return sha
    res = subprocess.run(["git", "-C", str(oracle_root), "rev-parse", "HEAD"], capture_output=True, text=True)
    if res.returncode != 0:
        raise GoldenError(f"git rev-parse HEAD failed in {oracle_root}: {res.stderr.strip()}")
    return res.stdout.strip()[:8]


def resolve_include_dirs(oracle_root: Path, include_dirs: list[str] | None) -> list[Path]:
    """Resolve repeatable --include-dir paths relative to oracle_root (or from GOLDEN_INCLUDE_DIRS)."""
    raw: list[str] = list(include_dirs or [])
    if not raw:
        env_dirs = os.environ.get("GOLDEN_INCLUDE_DIRS", "").strip()
        if env_dirs:
            raw = [part for part in env_dirs.split(os.pathsep) if part]
    if not raw:
        return [oracle_root]
    resolved: list[Path] = []
    for entry in raw:
        p = Path(entry)
        candidate = p if p.is_absolute() else (oracle_root / p)
        if candidate.is_dir():
            resolved.append(candidate.resolve())
        else:
            raise GoldenError(f"include dir does not exist: {candidate}")
    return resolved


def compile_emitter(
    cxx: str,
    rule: str,
    emitters_dir: Path,
    include_dirs: list[Path],
    scratch_dir: Path,
    sha: str,
    *,
    header_dir: Path = HERE,
    std: str = "c++20",
) -> Path:
    src = emitters_dir / f"{rule}_emit.cpp"
    if not src.is_file():
        raise GoldenError(f"emitter source not found: {src}")
    bin_dir = scratch_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe = bin_dir / f"{rule}_emit"
    cmd = [cxx, f"-std={std}", "-O2", f'-DGOLDEN_ORACLE_SHA="{sha}"', "-I", str(header_dir)]
    for inc in include_dirs:
        cmd += ["-I", str(inc)]
    cmd += [str(src), "-o", str(exe)]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        raise GoldenError(f"cannot run compiler {cxx!r}: {exc}") from exc
    if res.returncode != 0:
        raise GoldenError(f"compile failed for {rule}:\n{res.stderr.strip()}")
    return exe


def emit_rule(
    rule: str,
    args: argparse.Namespace,
    include_dirs: list[Path],
    scratch_dir: Path,
    sha: str,
    dest_dir: Path,
) -> Path:
    exe = compile_emitter(
        args.cxx,
        rule,
        args.emitters_dir,
        include_dirs,
        scratch_dir,
        sha,
        header_dir=args.header_dir,
        std=args.std,
    )
    res = subprocess.run([str(exe)], capture_output=True)
    if res.returncode != 0:
        raise GoldenError(f"emitter {rule} exited {res.returncode}: {res.stderr.decode(errors='replace').strip()}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"{rule}.tsv"
    out.write_bytes(res.stdout)
    return out


def diff_summary(rule: str, expected: bytes, actual: bytes) -> str:
    a = expected.decode(errors="replace").splitlines(keepends=True)
    b = actual.decode(errors="replace").splitlines(keepends=True)
    lines = list(difflib.unified_diff(a, b, f"{rule}.tsv (committed)", f"{rule}.tsv (regenerated)"))
    shown = "".join(lines[:MAX_DIFF_LINES])
    more = len(lines) - MAX_DIFF_LINES
    return shown + (f"... {more} more diff lines\n" if more > 0 else "")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("rules", nargs="*", help="rule names; compiles <emitters-dir>/<rule>_emit.cpp")
    p.add_argument("--oracle-root", help="read-only oracle repo root (env GOLDEN_ORACLE_ROOT)")
    p.add_argument("--oracle-sha", help="override oracle SHA stamp (default: git rev-parse HEAD[:8] of --oracle-root)")
    p.add_argument("--scratch-dir", help="dir for compiled emitters (env GOLDEN_SCRATCH_DIR)")
    p.add_argument("--out-dir", help="dir for <rule>.tsv files (env GOLDEN_OUT_DIR)")
    p.add_argument(
        "--include-dir",
        action="append",
        dest="include_dirs",
        default=[],
        help="repeatable include directory (relative to --oracle-root, or absolute; env GOLDEN_INCLUDE_DIRS)",
    )
    p.add_argument("--emitters-dir", type=Path, default=HERE, help="dir holding *_emit.cpp (default: this script's dir)")
    p.add_argument("--header-dir", type=Path, default=HERE, help="dir holding emit_common.h (default: this script's dir)")
    p.add_argument("--cxx", default="g++", help="C++ compiler (default: g++)")
    p.add_argument("--std", default="c++20", help="C++ standard flag without -std= (default: c++20)")
    p.add_argument("--all", action="store_true", help="emit every *_emit.cpp in --emitters-dir, sorted")
    p.add_argument("--check", action="store_true", help="regenerate and diff against --out-dir; exit 1 on drift")
    return p


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def run(args: argparse.Namespace) -> int:
    oracle = env_or(args.oracle_root, "GOLDEN_ORACLE_ROOT")
    scratch = env_or(args.scratch_dir, "GOLDEN_SCRATCH_DIR")
    out = env_or(args.out_dir, "GOLDEN_OUT_DIR")
    for name, val, flag in (
        ("oracle root", oracle, "--oracle-root"),
        ("scratch dir", scratch, "--scratch-dir"),
        ("out dir", out, "--out-dir"),
    ):
        if not val:
            raise GoldenError(f"missing {name}: pass {flag} or set the matching GOLDEN_* environment variable")
    oracle_root = Path(oracle).resolve()
    scratch_dir = Path(scratch).resolve()
    out_dir = Path(out).resolve()
    if not oracle_root.is_dir():
        raise GoldenError(f"oracle root is not a directory: {oracle_root}")
    if oracle_root == scratch_dir or oracle_root in scratch_dir.parents:
        raise GoldenError("scratch dir must not be inside the read-only oracle root")
    if oracle_root == out_dir or oracle_root in out_dir.parents:
        raise GoldenError("out dir must not be inside the read-only oracle root")
    if shutil.which(args.cxx) is None:
        raise GoldenError(f"compiler not found: {args.cxx}")
    args.emitters_dir = args.emitters_dir.resolve()
    args.header_dir = args.header_dir.resolve()
    include_dirs = resolve_include_dirs(oracle_root, args.include_dirs)

    rules = list(args.rules)
    if args.all:
        rules += sorted(p.name[: -len("_emit.cpp")] for p in args.emitters_dir.glob("*_emit.cpp"))
    if not rules:
        raise GoldenError(
            "no rules given: name rules or pass --all (and no *_emit.cpp found)"
            if args.all
            else "no rules given: name rules or pass --all"
        )
    bad = [r for r in rules if not RULE_RE.fullmatch(r)]
    if bad:
        raise GoldenError(f"invalid rule name(s): {', '.join(bad)}")
    rules = list(dict.fromkeys(rules))
    sha = oracle_sha(oracle_root, args.oracle_sha)
    scratch_dir.mkdir(parents=True, exist_ok=True)

    if not args.check:
        for rule in rules:
            path = emit_rule(rule, args, include_dirs, scratch_dir, sha, out_dir)
            print(f"emitted {rule} -> {path}")
        return 0

    drifted: list[str] = []
    with tempfile.TemporaryDirectory(dir=scratch_dir) as tmp:
        for rule in rules:
            fresh = emit_rule(rule, args, include_dirs, scratch_dir, sha, Path(tmp)).read_bytes()
            committed = out_dir / f"{rule}.tsv"
            if not committed.is_file():
                drifted.append(rule)
                print(f"DRIFT {rule}: missing {committed}", file=sys.stderr)
            elif committed.read_bytes() != fresh:
                drifted.append(rule)
                print(f"DRIFT {rule}: {committed} differs from regenerated output", file=sys.stderr)
                print(diff_summary(rule, committed.read_bytes(), fresh), end="", file=sys.stderr)
            else:
                print(f"ok {rule}")
    if drifted:
        print(f"golden check failed: {len(drifted)} of {len(rules)} drifted: {', '.join(drifted)}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return run(parse_args(sys.argv[1:] if argv is None else argv))
    except GoldenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
