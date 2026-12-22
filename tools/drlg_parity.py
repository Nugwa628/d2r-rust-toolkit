#!/usr/bin/env python3
"""DRLG parity comparator: diffs server and engine snapshot JSONL (schema v1) per (level, seed, diff).

MIT License — genericized for d2r-rust-toolkit.

Modes
  live     --server-bin B --engine-bin B       run both snapshot binaries, parse stdout JSONL, diff
  offline  --server-jsonl F --engine-jsonl F   diff two saved dumps

Per line (``x_*`` keys are ignored everywhere):
  status   both skipped -> skipped (non-failing); error on either side -> error; ok vs non-ok -> mismatch
  rect, drlg_type, collision_fnv1a64   exact equality
  rooms    multiset over (x,y,w,h,preset_def,ds1,variant,flags), so array order never matters;
           room_geom_diff counts rooms whose (x,y,w,h,flags) has no counterpart on the other side,
           preset_ds1_diff counts geometrically matched rooms whose (preset_def,ds1,variant) differ
  warps    sorted multiset of (x,y,dest)
  a (level,seed,diff) key present on one side only is a mismatch

Seed 0 note:
  ``d2r-map`` rejects seed 0 with ``ZeroSeed``. ``--seeds`` defaults to ``1..64`` and any
  seed specification containing 0 is rejected before invoking snapshot binaries.

Vanilla reference diffing:
  Pass ``--vanilla-tsv <baseline.tsv>`` (a previous ``--out-tsv`` report produced against
  vanilla data) to classify each mismatching level as pre-existing in vanilla vs a mod-only
  regression.

Exit codes: 0 no mismatch and no error (skipped allowed), 1 any mismatch or error, 2 usage or IO error.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess
import sys
from typing import Any

ROOM_KEYS = ("x", "y", "w", "h", "preset_def", "ds1", "variant", "flags")
REPORT_COLS = (
    "level",
    "name",
    "act",
    "drlg_type",
    "new_ds1",
    "remade",
    "flat",
    "total",
    "ok",
    "mismatch",
    "skipped",
    "error",
    "status_diff",
    "rect_diff",
    "type_diff",
    "room_geom_diff",
    "preset_ds1_diff",
    "warp_diff",
    "collision_diff",
    "missing",
    "first_mismatch",
)
FIELD_COLS = {
    "status": "status_diff",
    "rect": "rect_diff",
    "drlg_type": "type_diff",
    "warps": "warp_diff",
    "collision_fnv1a64": "collision_diff",
    "missing": "missing",
}
_RANGE_RE = re.compile(r"^(-?\d+)\.\.(=)?(-?\d+)$")


class UsageError(Exception):
    pass


def validate_seeds_spec(spec: str) -> None:
    """Validate a --seeds specification and reject seed 0 (engine rejects it with ZeroSeed)."""
    text = spec.strip()
    if not text:
        raise UsageError("--seeds must not be empty")
    for raw_part in text.split(","):
        part = raw_part.strip()
        if not part:
            raise UsageError(f"invalid --seeds entry in {spec!r}")
        m = _RANGE_RE.fullmatch(part)
        if m:
            start = int(m.group(1))
            end = int(m.group(3))
            if start > end:
                raise UsageError(f"invalid --seeds range {part!r}: start > end")
            if start <= 0 <= end:
                raise UsageError(
                    f"seed 0 is forbidden in --seeds {spec!r}: d2r-map rejects seed 0 with ZeroSeed (start at 1)"
                )
            if start < 0:
                raise UsageError(f"negative seed in --seeds {spec!r}")
        else:
            try:
                val = int(part)
            except ValueError as exc:
                raise UsageError(f"invalid --seeds token {part!r}: expected integer or start..end") from exc
            if val == 0:
                raise UsageError(
                    f"seed 0 is forbidden in --seeds {spec!r}: d2r-map rejects seed 0 with ZeroSeed (start at 1)"
                )
            if val < 0:
                raise UsageError(f"negative seed in --seeds {spec!r}")


def _norm(v: Any) -> Any:
    return tuple(_norm(i) for i in v) if isinstance(v, list) else v


def parse_jsonl(text: str, label: str) -> dict[tuple[int, int, int], dict[str, Any]]:
    out: dict[tuple[int, int, int], dict[str, Any]] = {}
    for n, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
            key = (int(obj["level"]), int(obj["seed"]), int(obj["diff"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise UsageError(f"{label}:{n}: bad snapshot line ({exc})") from exc
        if key in out:
            raise UsageError(f"{label}:{n}: duplicate key {key}")
        out[key] = obj
    return out


def room_counter(rooms: list[dict[str, Any]]) -> collections.Counter:
    return collections.Counter(tuple(_norm(r.get(k)) for k in ROOM_KEYS) for r in rooms)


def diff_rooms(sr: list[dict[str, Any]], er: list[dict[str, Any]]) -> tuple[int, int]:
    a, b = room_counter(sr), room_counter(er)
    if a == b:
        return 0, 0
    geo_a: collections.Counter = collections.Counter()
    geo_b: collections.Counter = collections.Counter()
    pre_a: dict[Any, collections.Counter] = collections.defaultdict(collections.Counter)
    pre_b: dict[Any, collections.Counter] = collections.defaultdict(collections.Counter)
    for k, c in a.items():
        geo_a[k[:4] + k[7:]] += c
        pre_a[k[:4] + k[7:]][k[4:7]] += c
    for k, c in b.items():
        geo_b[k[:4] + k[7:]] += c
        pre_b[k[:4] + k[7:]][k[4:7]] += c
    geom = sum(((geo_a - geo_b) + (geo_b - geo_a)).values())
    preset = 0
    for g in set(geo_a) & set(geo_b):
        preset += min(sum((pre_a[g] - pre_b[g]).values()), sum((pre_b[g] - pre_a[g]).values()))
    return geom, preset


def compare_pair(s: dict[str, Any], e: dict[str, Any]) -> tuple[str, list[str], str, int, int]:
    """Return (kind, fields, detail, geom, preset); kind is ok, mismatch, skipped or error."""
    ss, es = s.get("status"), e.get("status")
    if ss == "skipped" and es == "skipped":
        return "skipped", [], "", 0, 0
    if "error" in (ss, es):
        return "error", ["status"], f"server={ss}:{s.get('error', '')} engine={es}:{e.get('error', '')}", 0, 0
    if ss != es or ss != "ok":
        return "mismatch", ["status"], f"server={ss} engine={es}", 0, 0
    fields: list[str] = []
    details: list[str] = []
    geom = preset = 0
    for k in ("rect", "drlg_type", "collision_fnv1a64"):
        if _norm(s.get(k)) != _norm(e.get(k)):
            fields.append(k)
            details.append(f"{k} server={s.get(k)} engine={e.get(k)}")
    sw = sorted((_norm(w.get("x")), _norm(w.get("y")), _norm(w.get("dest"))) for w in s.get("warps") or [])
    ew = sorted((_norm(w.get("x")), _norm(w.get("y")), _norm(w.get("dest"))) for w in e.get("warps") or [])
    if sw != ew:
        fields.append("warps")
        details.append(f"warps server={len(sw)} engine={len(ew)}")
    if room_counter(s.get("rooms") or []) != room_counter(e.get("rooms") or []):
        geom, preset = diff_rooms(s.get("rooms") or [], e.get("rooms") or [])
        details.append(f"rooms geom={geom} preset_ds1={preset}")
    return ("mismatch" if details else "ok"), fields, "; ".join(details), geom, preset


def compare_dumps(
    server: dict[tuple[int, int, int], dict[str, Any]],
    engine: dict[tuple[int, int, int], dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in sorted(set(server) | set(engine)):
        s, e = server.get(key), engine.get(key)
        if s is None or e is None:
            side = "server" if s is None else "engine"
            rec: tuple[str, list[str], str, int, int] = ("mismatch", ["missing"], f"missing on {side}", 0, 0)
        else:
            rec = compare_pair(s, e)
        rows.append(dict(zip(("level", "seed", "diff", "kind", "fields", "detail", "geom", "preset"), key + rec)))
    return rows


def load_levels(path: str) -> dict[int, dict[str, str]]:
    meta: dict[int, dict[str, str]] = {}
    with open(path, encoding="utf-8") as fh:
        head = fh.readline().rstrip("\r\n").split("\t")
        for line in fh:
            if line.strip():
                row = dict(zip(head, line.rstrip("\r\n").split("\t")))
                meta[int(row["level"])] = row
    return meta


def load_report_tsv(path: str) -> dict[int, dict[str, int]]:
    """Load an existing drlg_parity --out-tsv report keyed by level ID for vanilla reference diffing."""
    baseline: dict[int, dict[str, int]] = {}
    with open(path, encoding="utf-8") as fh:
        head = fh.readline().rstrip("\r\n").split("\t")
        if "level" not in head or "mismatch" not in head:
            raise UsageError(f"vanilla reference report {path} missing required columns 'level' / 'mismatch'")
        for line in fh:
            if not line.strip():
                continue
            row = dict(zip(head, line.rstrip("\r\n").split("\t")))
            lvl = int(row["level"])
            baseline[lvl] = {
                col: int(row.get(col, "0") or "0")
                for col in (
                    "mismatch",
                    "error",
                    "status_diff",
                    "rect_diff",
                    "type_diff",
                    "room_geom_diff",
                    "preset_ds1_diff",
                    "warp_diff",
                    "collision_diff",
                    "missing",
                )
            }
    return baseline


def diff_against_vanilla(
    report: list[dict[str, Any]],
    vanilla: dict[int, dict[str, int]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Classify failing levels in ``report`` into ``(regressions, baseline_known)`` vs vanilla."""
    regressions: list[dict[str, Any]] = []
    known: list[dict[str, Any]] = []
    non_coll_cols = ("error", "status_diff", "rect_diff", "type_diff", "room_geom_diff", "preset_ds1_diff", "warp_diff", "missing")
    for d in report:
        if not (d["mismatch"] or d["error"]):
            continue
        base = vanilla.get(d["level"])
        if base is None:
            regressions.append(d)
            continue
        worse_non_coll = any(d[c] > base.get(c, 0) for c in non_coll_cols)
        worse_total = d["mismatch"] > base.get("mismatch", 0) or d["error"] > base.get("error", 0)
        if worse_non_coll or worse_total:
            regressions.append(d)
        else:
            known.append(d)
    return regressions, known


def build_report(rows: list[dict[str, Any]], meta: dict[int, dict[str, str]]) -> list[dict[str, Any]]:
    levels: collections.OrderedDict[int, dict[str, Any]] = collections.OrderedDict()
    for r in rows:
        m = meta.get(r["level"], {})
        d = levels.setdefault(r["level"], dict.fromkeys(REPORT_COLS, 0))
        for col in ("name", "act", "drlg_type", "new_ds1", "remade", "flat"):
            d[col] = m.get(col, "")
        d["level"] = r["level"]
        d["total"] += 1
        d[r["kind"]] += 1
        if r["kind"] in ("mismatch", "error"):
            for f in r["fields"]:
                d[FIELD_COLS[f]] += 1
            d["room_geom_diff"] += r["geom"]
            d["preset_ds1_diff"] += r["preset"]
        if r["kind"] in ("mismatch", "error") and not d["first_mismatch"]:
            d["first_mismatch"] = f"seed={r['seed']} diff={r['diff']} {r['detail']}"[:200]
    return list(levels.values())


def write_tsv(path: str, report: list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(REPORT_COLS) + "\n")
        for d in report:
            fh.write("\t".join(str(d[c]).replace("\t", " ").replace("\n", " ") for c in REPORT_COLS) + "\n")


def run_binary(label: str, binary: str, args: list[str], timeout: float | None) -> str:
    try:
        proc = subprocess.run(
            [binary] + args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UsageError(f"{label}: cannot run {binary}: {exc}") from exc
    if proc.returncode != 0:
        raise UsageError(f"{label}: exit {proc.returncode}: {proc.stderr.strip()[-300:]}")
    return proc.stdout


def producer_args(a: argparse.Namespace) -> list[str]:
    out = ["--levels", a.levels, "--seeds", a.seeds, "--diff", a.diffs]
    for flag, val in (("--game-dir", a.game_dir), ("--mods-dir", a.mods_dir), ("--data-profile", a.data_profile)):
        if val:
            out += [flag, val]
    return out


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc}") from exc


def save_text(path: str, text: str) -> None:
    try:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    except OSError as exc:
        raise UsageError(f"cannot write {path}: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="drlg_parity", description="Compare server and engine DRLG snapshots.")
    p.add_argument("--server-bin", help="path to d2-server-drlg drlg_snapshot binary")
    p.add_argument("--engine-bin", help="path to d2r-map drlg_snapshot binary")
    p.add_argument("--server-jsonl", help="offline server snapshot JSONL file")
    p.add_argument("--engine-jsonl", help="offline engine snapshot JSONL file")
    p.add_argument("--game-dir", help="read-only D2R install directory (passed to snapshot binaries)")
    p.add_argument("--mods-dir", help="optional mods directory (passed to snapshot binaries)")
    p.add_argument("--data-profile", help="optional data profile (passed to snapshot binaries)")
    p.add_argument("--levels", default="all", help="levels spec passed to snapshot binaries (default: all)")
    p.add_argument(
        "--seeds",
        default="1..64",
        help="seed range/list (default: 1..64; seed 0 is forbidden because d2r-map rejects ZeroSeed)",
    )
    p.add_argument("--diffs", default="0..2", help="difficulty range/list (default: 0..2)")
    p.add_argument("--levels-tsv", help="optional level metadata TSV manifest to join into the report")
    p.add_argument("--vanilla-tsv", help="optional vanilla baseline --out-tsv report to distinguish mod regressions")
    p.add_argument("--out-tsv", help="write per-level summary report TSV to this path")
    p.add_argument("--save-server-jsonl", help="save live server JSONL output to this path")
    p.add_argument("--save-engine-jsonl", help="save live engine JSONL output to this path")
    p.add_argument("--timeout", type=float, default=None, help="seconds per snapshot binary")
    return p


def run(argv: list[str]) -> int:
    p = build_parser()
    a = p.parse_args(argv)
    live = bool(a.server_bin or a.engine_bin)
    offline = bool(a.server_jsonl or a.engine_jsonl)
    if (
        live == offline
        or (live and not (a.server_bin and a.engine_bin))
        or (offline and not (a.server_jsonl and a.engine_jsonl))
    ):
        p.error("give either --server-bin and --engine-bin, or --server-jsonl and --engine-jsonl")
    validate_seeds_spec(a.seeds)
    if live:
        texts = [
            run_binary(n, b, producer_args(a), a.timeout)
            for n, b in (("server", a.server_bin), ("engine", a.engine_bin))
        ]
        for path, text in ((a.save_server_jsonl, texts[0]), (a.save_engine_jsonl, texts[1])):
            if path:
                save_text(path, text)
    else:
        texts = [read_text(a.server_jsonl), read_text(a.engine_jsonl)]
    rows = compare_dumps(parse_jsonl(texts[0], "server"), parse_jsonl(texts[1], "engine"))
    meta: dict[int, dict[str, str]] = {}
    if a.levels_tsv:
        try:
            meta = load_levels(a.levels_tsv)
        except (OSError, KeyError, ValueError) as exc:
            raise UsageError(f"cannot read levels manifest {a.levels_tsv}: {exc}") from exc
    report = build_report(rows, meta)
    if a.out_tsv:
        try:
            write_tsv(a.out_tsv, report)
        except OSError as exc:
            raise UsageError(f"cannot write {a.out_tsv}: {exc}") from exc
    counts = collections.Counter(r["kind"] for r in rows)
    print(
        f"drlg_parity: {len(rows)} keys, {len(report)} levels: ok={counts['ok']} mismatch={counts['mismatch']} "
        f"skipped={counts['skipped']} error={counts['error']}"
    )
    if a.vanilla_tsv:
        try:
            vanilla = load_report_tsv(a.vanilla_tsv)
        except (OSError, KeyError, ValueError) as exc:
            raise UsageError(f"cannot read vanilla reference report {a.vanilla_tsv}: {exc}") from exc
        regressions, known = diff_against_vanilla(report, vanilla)
        print(
            f"drlg_parity vs vanilla ({a.vanilla_tsv}): "
            f"regressions={len(regressions)} baseline_known={len(known)}"
        )
        for d in regressions[:20]:
            print(
                f"  REGRESSION level {d['level']} {d['name']}: mismatch={d['mismatch']} error={d['error']} "
                f"first: {d['first_mismatch']}"
            )
        return 1 if regressions else 0

    for d in [d for d in report if d["mismatch"] or d["error"]][:20]:
        print(
            f"  level {d['level']} {d['name']}: mismatch={d['mismatch']} error={d['error']} "
            f"first: {d['first_mismatch']}"
        )
    return 1 if counts["mismatch"] or counts["error"] else 0


def main(argv: list[str] | None = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(f"drlg_parity: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
