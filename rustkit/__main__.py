"""rustkit command line: python3 -m rustkit <command> ...  (python3 -m rustkit <command> -h for options)

  knowledge search|get                 retrieve cited sections from knowledge/**/*.md and docs/*.md
  preflight / verify-lane              validate an issue lane and its delivery contract
  tsv show|find                        inspect D2R Excel .txt tables
  validate                             validate Excel .txt tables under a Rust-stack DataProfile
  check-manifest                       validate a Rust-stack mod.toml manifest (UPSTREAM vs FORK)
  triage                               read-only triage scanner for a D2RLoader mod folder (Track B)
  export                               export a built mod data tree as a verified d2-mod package (Track B)
"""
from __future__ import annotations

import argparse
import sys
from typing import Callable

from . import check_manifest, export, knowledge, lane, triage, tsv, validate

# Command dispatch table.
DISPATCH: dict[str, Callable[[argparse.Namespace], int]] = {
    "knowledge": knowledge.run,
    "preflight": lane.run,
    "verify-lane": lane.run,
    "tsv": tsv.run,
    "validate": validate.run,
    "check-manifest": check_manifest.run,
    "triage": triage.run,
    "export": export.run,
}

REGISTRARS = (
    knowledge.add_parser,
    lane.add_parsers,
    tsv.add_parser,
    validate.add_parser,
    check_manifest.add_parser,
    triage.add_parser,
    export.add_parser,
)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="rustkit",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    for register in REGISTRARS:
        register(sub)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    handler = DISPATCH.get(args.cmd)
    if handler is None:
        ap.error(f"unknown command: {args.cmd}")
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
