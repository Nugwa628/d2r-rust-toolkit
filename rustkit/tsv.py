"""D2R tab-separated tables (data/global/excel/*.txt): read, query, edit, and round-trip write.

Engine rules followed:
  * The first column is the row's key (case-insensitive lookups). Rows whose key is "Expansion" are separators the
    engine skips; every other row, even one with a blank key, is a record. A record's ID is its 0-based position
    among records, so appending preserves every existing ID.
  * Comment columns start with '*'. The "*Id"/"*ID" comment column, when present, is filled with the record ID.
  * Files are read and written in latin-1 (byte-exact round trip) with CRLF line endings.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ENCODING = "latin-1"


class Table:
    """In-memory representation of a D2R Excel ``.txt`` TSV table."""

    def __init__(self, name: str, header: list[str], rows: list[list[str]]):
        self.name = name
        self.header = header
        self.rows = rows
        self._cols = {c.lower(): i for i, c in reversed(list(enumerate(header)))}

    # ---- parsing / writing ----
    @classmethod
    def parse(cls, name: str, text: str) -> "Table":
        lines = text.replace("\r\n", "\n").split("\n")
        while lines and lines[-1] == "":
            lines.pop()
        if not lines:
            return cls(name, [], [])
        header = lines[0].split("\t")
        if header and header[0].startswith("\xef\xbb\xbf"):
            header[0] = header[0][3:]
        rows = []
        for line in lines[1:]:
            cells = line.split("\t")
            cells += [""] * (len(header) - len(cells))
            rows.append(cells[: max(len(header), len(cells))])
        return cls(name, header, rows)

    @classmethod
    def load(cls, path: Path | str, name: str | None = None) -> "Table":
        p = Path(path)
        return cls.parse(name or p.stem, p.read_text(encoding=ENCODING))

    def text(self) -> str:
        if not self.header:
            return ""
        return "\r\n".join("\t".join(r) for r in [self.header] + self.rows) + "\r\n"

    def save(self, path: Path | str) -> None:
        with Path(path).open("w", encoding=ENCODING, newline="") as fh:
            fh.write(self.text())

    # ---- columns ----
    def col(self, column: str) -> int:
        i = self._cols.get(column.lower())
        if i is None:
            raise KeyError(f"{self.name}: no column '{column}'")
        return i

    def has_col(self, column: str) -> bool:
        return column.lower() in self._cols

    def id_col(self) -> int | None:
        for i, c in enumerate(self.header):
            if c.startswith("*") and c[1:].strip().lower() == "id":
                return i
        return None

    # ---- records ----
    def is_record(self, row: list[str]) -> bool:
        return bool(row) and row[0] != "Expansion"

    def records(self) -> list[list[str]]:
        return [r for r in self.rows if self.is_record(r)]

    def record_id(self, row: list[str]) -> int:
        n = 0
        for r in self.rows:
            if r is row:
                return n
            if self.is_record(r):
                n += 1
        raise ValueError("row not in table")

    def find(self, key: str, column: str | None = None) -> list[str] | None:
        i = 0 if column is None else self.col(column)
        k = key.lower()
        for r in self.rows:
            if self.is_record(r) and i < len(r) and r[i].lower() == k:
                return r
        return None

    def need(self, key: str, column: str | None = None) -> list[str]:
        r = self.find(key, column)
        if r is None:
            raise KeyError(f"{self.name}: no row '{key}'" + (f" in column {column}" if column else ""))
        return r

    def where(self, **conditions: str) -> list[list[str]]:
        idx = {self.col(c): str(v).lower() for c, v in conditions.items()}
        return [r for r in self.records() if all(i < len(r) and r[i].lower() == v for i, v in idx.items())]

    def get(self, row: list[str], column: str) -> str:
        i = self.col(column)
        return row[i] if i < len(row) else ""

    def set(self, row: list[str], column: str, value) -> None:
        if isinstance(value, bool):
            value = int(value)
        row[self.col(column)] = "" if value is None else str(value)

    def update(self, row: list[str], values: dict) -> None:
        for c, v in values.items():
            self.set(row, c, v)

    def as_dict(self, row: list[str], non_empty: bool = True) -> dict[str, str]:
        return {c: v for c, v in zip(self.header, row) if v != "" or not non_empty}

    # ---- edits ----
    def append(self, values: dict | list[str]) -> list[str]:
        row = list(values) if isinstance(values, list) else [""] * len(self.header)
        row += [""] * (len(self.header) - len(row))
        if isinstance(values, dict):
            self.update(row, values)
        self.rows.append(row)
        self._fill_id(row)
        return row

    def clone(self, source_key: str, new_key: str, values: dict | None = None) -> list[str]:
        if self.find(new_key) is not None:
            raise KeyError(f"{self.name}: '{new_key}' already exists")
        row = list(self.need(source_key))
        row[0] = new_key
        self.rows.append(row)
        self._fill_id(row)
        if values:
            self.update(row, values)
        return row

    def delete(self, key: str) -> None:
        """Remove a row. Shifts IDs of later records: only safe for keyed tables."""
        row = self.need(key)
        self.rows.remove(row)

    def _fill_id(self, row: list[str]) -> None:
        i = self.id_col()
        if i is not None and self.is_record(row):
            row[i] = str(self.record_id(row))


NEGATIVE = re.compile(r"(?<![\w)\]'.])-(\d+)")


def fix_formula(expr: str) -> str:
    """Rewrite bare negative literals in BBE formulas: 'x*-5' -> 'x*(0-5)'.

    Only for formula columns; plain numeric columns keep '-5'.
    """
    if "-" not in expr or re.fullmatch(r"-?\d+", expr.strip()):
        return expr
    return NEGATIVE.sub(lambda m: f"(0-{m.group(1)})", expr)


# ---- CLI ----
def _resolve_table_path(target: str, directory: Path | None) -> Path:
    p = Path(target)
    if p.is_file():
        return p
    stem = target[:-4] if target.lower().endswith(".txt") else target
    roots: list[Path] = []
    if directory is not None:
        roots.extend([
            directory / "data" / "global" / "excel",
            directory / "global" / "excel",
            directory / "excel",
            directory,
        ])
    for root in roots:
        for name in (f"{stem}.txt", f"{stem.lower()}.txt"):
            cand = root / name
            if cand.is_file():
                return cand
    raise FileNotFoundError(f"table file not found: {target}")


def add_parser(sub) -> None:
    parser = sub.add_parser("tsv", help="inspect D2R Excel .txt tables (show/find)")
    commands = parser.add_subparsers(dest="tsv_cmd", required=True)

    p_show = commands.add_parser("show", help="print one row's non-empty columns")
    p_show.add_argument("table", help="path to .txt file, or table name when --dir is given")
    p_show.add_argument("key", help="row key (or value in --column)")
    p_show.add_argument("--dir", type=Path, help="data or excel directory to search for <table>.txt")
    p_show.add_argument("--column", help="match key against this column instead of column 0")
    p_show.add_argument("--all", action="store_true", help="include empty columns")
    p_show.add_argument("--format", choices=("text", "json"), default="text")

    p_find = commands.add_parser("find", help="find rows matching COL=VAL conditions")
    p_find.add_argument("table", help="path to .txt file, or table name when --dir is given")
    p_find.add_argument("conditions", nargs="+", help="COL=VAL filters (case-insensitive)")
    p_find.add_argument("--dir", type=Path, help="data or excel directory to search for <table>.txt")
    p_find.add_argument("--format", choices=("text", "json"), default="text")


def run(args: argparse.Namespace) -> int:
    try:
        path = _resolve_table_path(args.table, args.dir)
        tbl = Table.load(path)
    except (OSError, ValueError) as exc:
        print(f"tsv: {exc}", file=sys.stderr)
        return 2

    if args.tsv_cmd == "show":
        try:
            row = tbl.find(args.key, args.column)
        except KeyError as exc:
            print(f"tsv: {exc}", file=sys.stderr)
            return 2
        if row is None:
            print(f"tsv: {tbl.name}: no row '{args.key}'", file=sys.stderr)
            return 1
        rid = tbl.record_id(row)
        data = tbl.as_dict(row, non_empty=not args.all)
        if args.format == "json":
            print(json.dumps({"table": tbl.name, "id": rid, "key": row[0], "columns": data}, indent=2))
        else:
            print(f"{tbl.name} '{row[0]}' (ID {rid})")
            for c, v in data.items():
                print(f"  {c} = {v}")
        return 0

    if args.tsv_cmd == "find":
        conds: dict[str, str] = {}
        for item in args.conditions:
            if "=" not in item:
                print(f"tsv: condition must be COL=VAL, got {item!r}", file=sys.stderr)
                return 2
            k, v = item.split("=", 1)
            conds[k] = v
        try:
            matches = tbl.where(**conds)
        except KeyError as exc:
            print(f"tsv: {exc}", file=sys.stderr)
            return 2
        if not matches:
            return 1
        if args.format == "json":
            payload = [{"id": tbl.record_id(r), "key": r[0], "columns": tbl.as_dict(r)} for r in matches]
            print(json.dumps({"table": tbl.name, "matches": payload}, indent=2))
        else:
            for r in matches:
                print(f"  {tbl.record_id(r)}: {r[0]}")
        return 0

    return 2
