#!/usr/bin/env python3
"""Verify release binaries, manifests, permissions, signing, and upload hygiene for 5andr0 Rust-stack releases.

Standard library only (Python 3.9+). MIT License.

Checks:
  1. Unix 0755 executable permissions on Linux ELF binaries (prevents Permission denied os error 13).
  2. Zero `AutoVsync` regressions in Rust sources when `--source-root` is provided (strict `PresentMode::Fifo`).
  3. Embedded production brand strings in compiled launcher/server binaries (catches accidentally offline-only builds).
  4. Optional Authenticode verification (`osslsigncode verify`) and PE `.rsrc` icon count (`llvm-readobj --coff-resources`,
     default 7 resources = 6 RT_ICON + 1 RT_GROUP_ICON) on Windows EXEs.
  5. `SHA256SUMS` integrity and `channels/*.json` `manifestSha256` consistency against `release-manifest.json`.
  6. GitHub Release hygiene warnings: flags staging archive duplicates (`*-staging.7z` or identical hashes) and
     oversized full-game archives (>= 200 MiB, e.g. ~300 MiB CDN-only `.7z`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

ELF_MAGIC = b"\x7fELF"
AUTO_VSYNC_RE = re.compile(r"\bAutoVsync\b")
SHA256_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+)$")
PE_RESOURCES_COUNT_RE = re.compile(r"Total Number of Resources:\s*(\d+)")
DEFAULT_MAX_GITHUB_ASSET_MIB = 200
DEFAULT_EXPECTED_ICON_RESOURCES = 7


@dataclass
class VerificationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks_passed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "checks_passed": list(self.checks_passed),
        }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_elf_file(path: Path) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with path.open("rb") as fh:
            return fh.read(4) == ELF_MAGIC
    except OSError:
        return False


def check_linux_elf_permissions(paths: Iterable[Path], report: VerificationReport) -> None:
    """Verify every Linux ELF binary in *paths* (files or directories) has mode 0755."""
    targets: list[Path] = []
    for item in paths:
        if item.is_dir():
            for cand in sorted(item.rglob("*")):
                if is_elf_file(cand):
                    targets.append(cand)
        elif item.is_file():
            targets.append(item)
        else:
            report.errors.append(f"linux-elf: path does not exist: {item}")

    if not targets:
        report.warnings.append("linux-elf: no Linux ELF binaries found in provided paths")
        return

    for elf in targets:
        if elf.is_symlink():
            report.errors.append(f"linux-elf: refusing symlink binary: {elf}")
            continue
        if not is_elf_file(elf):
            report.errors.append(f"linux-elf: not an ELF binary: {elf}")
            continue
        mode = stat.S_IMODE(elf.stat().st_mode)
        if mode != 0o755:
            report.errors.append(
                f"linux-elf: {elf} has mode {oct(mode)}, expected 0o755 (executable bit required on Linux)"
            )
        else:
            report.checks_passed.append(f"linux-elf: {elf.name} mode 0o755 OK")


def _strip_rust_line_comment(line: str) -> str:
    idx = line.find("//")
    return line if idx == -1 else line[:idx]


def check_no_auto_vsync(source_root: Path, report: VerificationReport) -> None:
    """Fail if any `.rs` file under *source_root* references `AutoVsync` outside comments."""
    if not source_root.is_dir():
        report.errors.append(f"auto-vsync: source root does not exist: {source_root}")
        return
    hits: list[str] = []
    skip_dirs = {".git", "target", "node_modules"}
    for root, dirs, files in os.walk(source_root):
        dirs[:] = [d for d in sorted(dirs) if d not in skip_dirs]
        for name in sorted(files):
            if not name.endswith(".rs"):
                continue
            fpath = Path(root) / name
            try:
                text = fpath.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                report.errors.append(f"auto-vsync: cannot read {fpath}: {exc}")
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                code = _strip_rust_line_comment(line)
                if AUTO_VSYNC_RE.search(code):
                    rel = fpath.relative_to(source_root).as_posix()
                    hits.append(f"{rel}:{lineno}: {line.strip()}")
    if hits:
        for hit in hits:
            report.errors.append(f"auto-vsync regression (use PresentMode::Fifo): {hit}")
    else:
        report.checks_passed.append(f"auto-vsync: 0 occurrences under {source_root}")


def extract_brand_required_strings(brand_json_path: Path, report: VerificationReport) -> list[str]:
    """Read a production brand.json and return key strings that must be embedded in the launcher binary."""
    try:
        data = json.loads(brand_json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report.errors.append(f"brand-json: cannot parse {brand_json_path}: {exc}")
        return []
    if not isinstance(data, dict):
        report.errors.append(f"brand-json: root must be a JSON object: {brand_json_path}")
        return []

    required: list[str] = []
    for key in ("product", "displayName", "siteBaseUrl"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            required.append(val.strip())

    realm = data.get("realm")
    if not isinstance(realm, dict) or not realm.get("host"):
        report.errors.append(
            f"brand-json: {brand_json_path} is missing a 'realm.host' block "
            "(building without 'realm' silently produces an offline-only launcher!)"
        )
    else:
        for key in ("name", "host"):
            val = realm.get(key)
            if isinstance(val, str) and val.strip():
                required.append(val.strip())
    return required


def check_embedded_brand(
    binaries: Iterable[Path],
    required_strings: list[str],
    report: VerificationReport,
) -> None:
    """Verify every string in *required_strings* is embedded (UTF-8 or UTF-16LE) in each binary."""
    if not required_strings:
        report.warnings.append("brand-embed: no required brand strings specified")
        return
    for binary in binaries:
        if not binary.is_file():
            report.errors.append(f"brand-embed: binary not found: {binary}")
            continue
        blob = binary.read_bytes()
        missing = []
        for s in required_strings:
            if s.encode("utf-8") not in blob and s.encode("utf-16-le") not in blob:
                missing.append(s)
        if missing:
            report.errors.append(
                f"brand-embed: {binary.name} missing required production brand strings: {', '.join(missing)}"
            )
        else:
            report.checks_passed.append(
                f"brand-embed: {binary.name} contains all {len(required_strings)} required brand strings"
            )


def check_sha256sums(sums_path: Path, report: VerificationReport) -> dict[str, str]:
    """Verify every file listed in `SHA256SUMS` exists and matches its recorded SHA-256 digest."""
    verified: dict[str, str] = {}
    if not sums_path.is_file():
        report.errors.append(f"sha256sums: file not found: {sums_path}")
        return verified
    base = sums_path.parent
    lines = [ln.strip() for ln in sums_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        report.errors.append(f"sha256sums: {sums_path} is empty")
        return verified

    for lineno, line in enumerate(lines, 1):
        m = SHA256_LINE_RE.match(line)
        if not m:
            report.errors.append(f"sha256sums:{lineno}: malformed line: {line!r}")
            continue
        expected = m.group(1).lower()
        rel = m.group(2).strip()
        target = (base / rel).resolve()
        try:
            target.relative_to(base.resolve())
        except ValueError:
            report.errors.append(f"sha256sums:{lineno}: path escapes release directory: {rel!r}")
            continue
        if not target.is_file():
            report.errors.append(f"sha256sums:{lineno}: missing file: {rel}")
            continue
        actual = sha256_file(target)
        if actual != expected:
            report.errors.append(
                f"sha256sums:{lineno}: digest mismatch for {rel}: expected {expected}, got {actual}"
            )
        else:
            verified[rel] = actual

    if verified and not any(e.startswith("sha256sums:") for e in report.errors):
        report.checks_passed.append(f"sha256sums: {len(verified)} files verified in {sums_path.name}")
    return verified


def check_channel_manifest_hashes(
    channel_json_path: Path,
    manifest_json_path: Path,
    report: VerificationReport,
) -> None:
    """Verify `channel.json`'s `manifestSha256` matches `release-manifest.json` bytes on disk."""
    try:
        channel = json.loads(channel_json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report.errors.append(f"manifest-hash: cannot parse {channel_json_path}: {exc}")
        return
    if not manifest_json_path.is_file():
        report.errors.append(f"manifest-hash: release manifest not found: {manifest_json_path}")
        return

    expected = channel.get("manifestSha256")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        report.errors.append(
            f"manifest-hash: {channel_json_path.name} missing valid 64-hex 'manifestSha256'"
        )
        return
    actual = sha256_file(manifest_json_path)
    if actual != expected.lower():
        report.errors.append(
            f"manifest-hash: {channel_json_path.name} manifestSha256={expected.lower()} "
            f"!= {manifest_json_path.name} ({actual})"
        )
    else:
        report.checks_passed.append(
            f"manifest-hash: {channel_json_path.name} matches {manifest_json_path.name} ({actual[:12]}...)"
        )


def verify_authenticode(
    exe_paths: Iterable[Path],
    report: VerificationReport,
    *,
    ca_bundle: Path | None = None,
    tool: str = "osslsigncode",
    runner: Callable = subprocess.run,
) -> None:
    """Run `osslsigncode verify` on each Windows executable."""
    for exe in exe_paths:
        if not exe.is_file():
            report.errors.append(f"authenticode: executable not found: {exe}")
            continue
        cmd = [tool, "verify", "-in", str(exe)]
        if ca_bundle is not None:
            cmd += ["-CAfile", str(ca_bundle)]
        try:
            proc = runner(cmd, capture_output=True, text=True)
        except OSError as exc:
            report.errors.append(f"authenticode: failed to invoke {tool!r} for {exe.name}: {exc}")
            continue
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            tail = detail[-1] if detail else f"exit {proc.returncode}"
            report.errors.append(f"authenticode: {exe.name} failed verification ({tail})")
        else:
            report.checks_passed.append(f"authenticode: {exe.name} verified by {tool}")


def check_pe_icon_resources(
    exe_paths: Iterable[Path],
    report: VerificationReport,
    *,
    expected_count: int = DEFAULT_EXPECTED_ICON_RESOURCES,
    tool: str = "llvm-readobj",
    runner: Callable = subprocess.run,
) -> None:
    """Run `llvm-readobj --coff-resources` on Windows EXEs and verify expected icon resource count (default 7)."""
    for exe in exe_paths:
        if not exe.is_file():
            report.errors.append(f"pe-icons: executable not found: {exe}")
            continue
        cmd = [tool, "--coff-resources", str(exe)]
        try:
            proc = runner(cmd, capture_output=True, text=True)
        except OSError as exc:
            report.errors.append(f"pe-icons: failed to invoke {tool!r} for {exe.name}: {exc}")
            continue
        if proc.returncode != 0:
            report.errors.append(f"pe-icons: {tool} failed on {exe.name} (exit {proc.returncode})")
            continue
        m = PE_RESOURCES_COUNT_RE.search(proc.stdout or "")
        if not m:
            report.errors.append(f"pe-icons: could not parse 'Total Number of Resources' for {exe.name}")
            continue
        found = int(m.group(1))
        if found != expected_count:
            report.errors.append(
                f"pe-icons: {exe.name} has {found} COFF resources, expected {expected_count} "
                "(6 RT_ICON + 1 RT_GROUP_ICON)"
            )
        else:
            report.checks_passed.append(f"pe-icons: {exe.name} has {found} COFF icon resources")


def check_release_archive_hygiene(
    assets_dir: Path,
    report: VerificationReport,
    *,
    max_github_asset_bytes: int = DEFAULT_MAX_GITHUB_ASSET_MIB * 1024 * 1024,
) -> None:
    """Warn against uploading staging duplicates or oversized full-game archives (~300 MiB) to GitHub Releases."""
    if not assets_dir.is_dir():
        report.errors.append(f"archive-hygiene: directory not found: {assets_dir}")
        return
    seen_archive_hashes: dict[str, str] = {}
    for item in sorted(assets_dir.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(assets_dir).as_posix()
        low = item.name.lower()
        size = item.stat().st_size

        if "staging" in low and (low.endswith(".7z") or low.endswith(".zip")):
            report.warnings.append(
                f"archive-hygiene: staging archive '{rel}' must NOT be uploaded to GitHub Releases"
            )
        if size >= max_github_asset_bytes and (low.endswith(".7z") or low.endswith(".zip")):
            mib = size / (1024 * 1024)
            report.warnings.append(
                f"archive-hygiene: oversized game archive '{rel}' ({mib:.1f} MiB) belongs on CDN, "
                "not GitHub Releases (attach only signed launcher/server deliverables)"
            )
        if low.endswith(".7z") or low.endswith(".zip"):
            digest = sha256_file(item)
            if digest in seen_archive_hashes:
                report.warnings.append(
                    f"archive-hygiene: duplicate archive '{rel}' is byte-identical to '{seen_archive_hashes[digest]}' "
                    "(do not upload staging duplicates)"
                )
            else:
                seen_archive_hashes[digest] = rel


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="verify_release_binaries.py",
        description="Verify release binaries, permissions, brand strings, checksums, signing, and archive hygiene.",
    )
    ap.add_argument(
        "--linux-bin",
        type=Path,
        action="append",
        default=[],
        help="Linux ELF binary or directory of Linux binaries to verify for mode 0755 (repeatable)",
    )
    ap.add_argument(
        "--source-root",
        type=Path,
        help="Rust source root to check for zero `AutoVsync` regressions",
    )
    ap.add_argument(
        "--brand-binary",
        type=Path,
        action="append",
        default=[],
        help="Compiled launcher or server binary to inspect for embedded production brand strings (repeatable)",
    )
    ap.add_argument(
        "--brand-json",
        type=Path,
        help="Production brand.json (verifies realm block and derives required embedded strings)",
    )
    ap.add_argument(
        "--require-brand-string",
        action="append",
        default=[],
        help="Explicit production brand string required inside --brand-binary (repeatable)",
    )
    ap.add_argument(
        "--win-exe",
        type=Path,
        action="append",
        default=[],
        help="Windows .exe binary for optional Authenticode / PE icon checks (repeatable)",
    )
    ap.add_argument(
        "--verify-authenticode",
        action="store_true",
        help="Run osslsigncode verify on every --win-exe",
    )
    ap.add_argument("--ca-bundle", type=Path, help="Optional augmented CA bundle for osslsigncode verify")
    ap.add_argument("--osslsigncode-bin", default="osslsigncode", help="osslsigncode binary name/path")
    ap.add_argument(
        "--check-pe-icons",
        action="store_true",
        help="Run llvm-readobj --coff-resources on every --win-exe (checks 7 icon resources)",
    )
    ap.add_argument("--llvm-readobj-bin", default="llvm-readobj", help="llvm-readobj binary name/path")
    ap.add_argument(
        "--expected-icon-resources",
        type=int,
        default=DEFAULT_EXPECTED_ICON_RESOURCES,
        help=f"Expected COFF resource count on Windows EXEs (default: {DEFAULT_EXPECTED_ICON_RESOURCES})",
    )
    ap.add_argument("--sha256sums", type=Path, help="Path to SHA256SUMS file to verify")
    ap.add_argument("--channel-json", type=Path, help="Path to channels/<channel>.json to check manifestSha256")
    ap.add_argument("--release-manifest", type=Path, help="Path to release-manifest.json paired with --channel-json")
    ap.add_argument(
        "--github-assets-dir",
        type=Path,
        help="Directory of planned release archives to check for staging duplicates or oversized game archives",
    )
    ap.add_argument(
        "--max-github-asset-mib",
        type=int,
        default=DEFAULT_MAX_GITHUB_ASSET_MIB,
        help=f"Warn if an archive reaches this size in MiB (default: {DEFAULT_MAX_GITHUB_ASSET_MIB})",
    )
    ap.add_argument("--strict-warnings", action="store_true", help="Exit 1 on warnings as well as errors")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    report = VerificationReport()

    ran_any = False
    if args.linux_bin:
        ran_any = True
        check_linux_elf_permissions(args.linux_bin, report)

    if args.source_root:
        ran_any = True
        check_no_auto_vsync(args.source_root, report)

    required_strings = list(args.require_brand_string)
    if args.brand_json:
        ran_any = True
        required_strings.extend(extract_brand_required_strings(args.brand_json, report))
    if args.brand_binary:
        ran_any = True
        check_embedded_brand(args.brand_binary, required_strings, report)

    if args.verify_authenticode:
        ran_any = True
        if not args.win_exe:
            report.errors.append("authenticode: --verify-authenticode requires at least one --win-exe")
        else:
            verify_authenticode(
                args.win_exe, report, ca_bundle=args.ca_bundle, tool=args.osslsigncode_bin
            )

    if args.check_pe_icons:
        ran_any = True
        if not args.win_exe:
            report.errors.append("pe-icons: --check-pe-icons requires at least one --win-exe")
        else:
            check_pe_icon_resources(
                args.win_exe,
                report,
                expected_count=args.expected_icon_resources,
                tool=args.llvm_readobj_bin,
            )

    if args.sha256sums:
        ran_any = True
        check_sha256sums(args.sha256sums, report)

    if args.channel_json or args.release_manifest:
        ran_any = True
        if not (args.channel_json and args.release_manifest):
            report.errors.append("manifest-hash: both --channel-json and --release-manifest are required")
        else:
            check_channel_manifest_hashes(args.channel_json, args.release_manifest, report)

    if args.github_assets_dir:
        ran_any = True
        check_release_archive_hygiene(
            args.github_assets_dir,
            report,
            max_github_asset_bytes=args.max_github_asset_mib * 1024 * 1024,
        )

    if not ran_any:
        ap.error("no checks selected; pass at least one verification flag (see --help)")

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2))
    else:
        status = "OK" if report.ok else "FAILED"
        print(
            f"verify_release_binaries: {status} "
            f"(passed={len(report.checks_passed)}, warnings={len(report.warnings)}, errors={len(report.errors)})"
        )
        for line in report.checks_passed:
            print(f"  PASS: {line}")
        for line in report.warnings:
            print(f"  WARN: {line}")
        for line in report.errors:
            print(f"  ERROR: {line}")

    if report.errors or (args.strict_warnings and report.warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
