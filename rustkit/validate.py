"""Validate D2R Excel TXT tables for the 5andr0 D2R Rust stack.

Supports profile-aware validation via ``--profile`` (``legacy-114d``, ``d2r34-vanilla``,
``d2r34-extended``) enforcing the ceilings verified in ``d2-tables/src/profile.rs``,
``d2-server-data/src/data_tables/tables.rs``, ``d2-server-game/src/item/cube.rs``, and
``d2-server-game/src/ruleset/classic_113c/slot_contract.rs``:
  * ``itemstatcost.txt`` max stat ID: 510 (9-bit legacy/vanilla) vs 1022 (10-bit extended)
  * ``states.txt`` max records: 255 (legacy-114d) vs 512 (d2r34-vanilla / d2r34-extended)
  * ``experience.txt`` MaxLvl ceiling: 99 (legacy/vanilla) vs 127 (extended)
  * ``skills.txt`` / ``missiles.txt`` ``slot_contract`` check: custom slots 172..190 flagged as
    "Needs Rust server/engine extension"
  * ``cubemain.txt`` ``op`` check: ops outside 1..14, 27, 28 flagged as
    "Needs Rust server/engine extension"
  * BBE formula syntax, 255-byte limit, 31-byte quoted name limit, and bare-negative checks
  * Cross-table reference checks (both optional D2R data guide schema and built-in explicit refs)

Severities:
  error   the engine/server rejects the value, exceeds profile ceilings, or points at a missing row
  plugin  needs a Rust server/engine extension (custom slots 172..190, unsupported cube ops,
          extra calc codes/functions, or >30 class skills under d2r34-extended)
  warn    suspicious, or an error that pristine base data also produces

Python standard library only.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, NamedTuple

csv.field_size_limit(1 << 30)

ENCODING = "latin-1"  # byte-exact round trip; lengths below are byte lengths


# ---- Rust-stack profiles (d2-proto/crates/d2-tables/src/profile.rs) ------------------------------------------------
@dataclass(frozen=True)
class ProfileLimits:
    name: str
    stat_id_max: int
    states_max: int
    max_char_level: int
    max_class_skills: int
    extended_saves: bool
    extended_huffman: bool


PROFILES: dict[str, ProfileLimits] = {
    "legacy-114d": ProfileLimits(
        name="legacy-114d",
        stat_id_max=510,
        states_max=255,
        max_char_level=99,
        max_class_skills=30,
        extended_saves=False,
        extended_huffman=False,
    ),
    "d2r34-vanilla": ProfileLimits(
        name="d2r34-vanilla",
        stat_id_max=510,
        states_max=512,
        max_char_level=99,
        max_class_skills=30,
        extended_saves=False,
        extended_huffman=False,
    ),
    "d2r34-extended": ProfileLimits(
        name="d2r34-extended",
        stat_id_max=1022,
        states_max=512,
        max_char_level=127,
        max_class_skills=30,
        extended_saves=True,
        extended_huffman=True,
    ),
}

PROFILE_ALIASES: dict[str, str] = {
    "legacy-114d": "legacy-114d",
    "114d": "legacy-114d",
    "1.14d": "legacy-114d",
    "d2r34-vanilla": "d2r34-vanilla",
    "d2r34": "d2r34-vanilla",
    "d2r-3.4": "d2r34-vanilla",
    "d2r34-extended": "d2r34-extended",
    "d2r-3.4-extended": "d2r34-extended",
    "extended": "d2r34-extended",
}


def resolve_profile(name: str) -> ProfileLimits:
    key = PROFILE_ALIASES.get(name.strip().lower())
    if key is None:
        valid = ", ".join(sorted(PROFILES))
        raise ValueError(f"unknown profile {name!r}; expected one of: {valid}")
    return PROFILES[key]


# ---- engine facts --------------------------------------------------------------------------------------------------
BBE_FUNCS = {"min", "max", "rand", "skill", "miss", "stat", "sklvl", "sksrc", "cond"}
CONDITIONS: dict[str, set[str] | None | tuple] = {
    "IsType": {"player", "monster", "object", "missile", "item", "roomtile"},
    "IsClass": None,
    "Desecrated": (),
    "IsDesecratedZonesEnabled": (),
    "Difficulty": {"normal", "nightmare", "hell"},
    "MonsterTestElite": {"unique", "champion", "super", "minion", "herald"},
    "ItemIsType": None,
    "ItemIsModType": {"unique", "set", "rare", "magic", "crafted", "lowquality", "normal", "hiquality", "tempered"},
    "MonsterHasMod": None,
}
COND_TABLES = {
    "IsClass": [
        ("playerclass", "Code"),
        ("monstats", "Id"),
        ("missiles", "Missile"),
        ("weapons", "code"),
        ("armor", "code"),
        ("misc", "code"),
    ],
    "ItemIsType": [("itemtypes", "Code")],
    "MonsterHasMod": [("monumod", "uniquemod")],
}
STAT_MODES = {"accr", "base", "mod"}
SCOPE_CODES = {"Skill": "skillcalc", "Missile": "misscalc", "Monster": "moncalc"}
MAX_FORMULA = 255        # bytes per formula cell
MAX_FORMULA_NAME = 31    # 32 bytes including NUL terminator
MAX_ITEMS_PER_SET = 6
MAX_CLASS_SKILLS = 30
# Function-number columns
FUNC_COLUMN = re.compile(r"(func\d*|^(init|populate|operate|client)fn|^pspell|^op)$", re.I)
# Custom function slots validated by d2-server slot_contract (172..=190)
SLOT_CONTRACT_RANGE = (172, 190)
SLOT_CONTRACT_COLUMNS: dict[str, tuple[str, ...]] = {
    "skills": ("srvdofunc", "srvstfunc", "cltdofunc", "cltstfunc"),
    "missiles": ("psrvdofunc", "psrvhitfunc", "psrvdmgfunc", "pcltdofunc", "pclthitfunc"),
}
PLUGIN_FUNC_SLOTS = {
    (table, col): SLOT_CONTRACT_RANGE
    for table, cols in SLOT_CONTRACT_COLUMNS.items()
    for col in cols
}
# Cube ops supported by d2-server-game/src/item/cube.rs (0 / blank = none)
SUPPORTED_CUBE_OPS = frozenset(range(1, 15)) | {27, 28}
ITEM_GFX_COMPONENTS = {"hdv", "rhv", "lhv", "shv"}
ROW_KEYS = {("books", "name")}
AUTO_TC = re.compile(r"^(weap|armo|mele|bow|mag[a-z]*|rar[a-z]*)\d+$", re.I)
TOKEN = re.compile(
    r"\s*(?:(?P<num>\d+)|(?P<str>'[^']*')|(?P<id>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<op><=|>=|==|!=|[-+*/%^()?:<>,.]))"
)
INT = re.compile(r"-?\d+")
EXPLICIT_REFS = [
    ("skills", r"skilldesc", "skilldesc", "skilldesc"),
    ("skills", r"anim|seqtrans", "plrmode", "Code"),
    ("skills", r"(srv|clt)missile[a-d]?", "missiles", "Missile"),
    ("skills", r"aurastate|auratargetstate|passivestate|state\d", "states", "state"),
    ("skills", r"(srv|sum|tgt|prg|cast|itemcast|clt)overlay[ab]?", "overlay", "overlay"),
    ("missiles", r"explosionmissile|(clt)?(hit)?submissile\d", "missiles", "Missile"),
    ("missiles", r"progoverlay", "overlay", "overlay"),
    ("states", r"overlay\d|pgsvoverlay|castoverlay|removerlay", "overlay", "overlay"),
    ("states", r"missile", "missiles", "Missile"),
]
# Heuristic BBE formula columns checked even when no external data guide is provided.
FALLBACK_FORMULA_SCOPES = {
    "skills": "Skill",
    "missiles": "Missile",
    "monstats": "Monster",
}
FALLBACK_FORMULA_COL = re.compile(r"(?:^calc\d*$|calc\d*$|^petmax$)", re.I)


# ---- report --------------------------------------------------------------------------------------------------------
class Finding(NamedTuple):
    table: str
    row: str
    column: str
    message: str


class Report:
    def __init__(self, profile: str = "d2r34-vanilla") -> None:
        self.profile = profile
        self.errors: list[Finding] = []
        self.warnings: list[Finding] = []
        self.plugin: list[Finding] = []
        self.tables: list[str] = []
        self.notes: list[str] = []
        self._groups: dict[tuple[str, str, str, str], list[tuple[str, str]]] = defaultdict(list)
        self._seen: set[tuple] = set()
        self.raw: list[tuple[str, str, str, str, str, str]] = []

    @property
    def extension(self) -> list[Finding]:
        """Alias for ``plugin`` (findings needing a Rust server/engine extension)."""
        return self.plugin

    def add(self, sev: str, table: str, row: str, column: str, problem: str, value: str = "") -> None:
        key = (sev, table, row, column, problem, value)
        if key in self._seen:
            return
        self._seen.add(key)
        self.raw.append(key)
        msg = f"{problem}: {value}" if value != "" else problem
        f = Finding(table, row, column, msg)
        {"error": self.errors, "warn": self.warnings, "plugin": self.plugin}[sev].append(f)
        self._groups[(sev, table, column, problem)].append((row, value))

    @property
    def summary(self) -> dict:
        by_table: dict[str, dict[str, int]] = defaultdict(lambda: {"error": 0, "plugin": 0, "warn": 0})
        for (sev, table, _c, _p), items in self._groups.items():
            by_table[table][sev] += len(items)
        return {
            "profile": self.profile,
            "errors": len(self.errors),
            "plugin": len(self.plugin),
            "warnings": len(self.warnings),
            "tables": len(self.tables),
            "by_table": dict(by_table),
        }

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_markdown(self, examples: int = 3) -> str:
        s = self.summary
        out = [
            "# Validation report",
            "",
            f"profile `{s['profile']}` — errors {s['errors']}, needs extension {s['plugin']}, "
            f"warnings {s['warnings']} ({s['tables']} tables)",
            "",
        ]
        names = {
            "error": "Errors",
            "plugin": "Needs Rust server/engine extension",
            "warn": "Warnings",
        }
        for sev in ("error", "plugin", "warn"):
            groups = sorted(
                ((k, v) for k, v in self._groups.items() if k[0] == sev),
                key=lambda kv: (-len(kv[1]), kv[0][1], kv[0][2]),
            )
            if not groups:
                continue
            out += [
                f"## {names[sev]}",
                "",
                "| Table | Column | Problem | Count | Examples (row: value) |",
                "|---|---|---|---|---|",
            ]
            for (_s, table, col, problem), items in groups:
                ex = "; ".join(f"{r}: {v[:90]}" if v else r for r, v in items[:examples])
                out.append("| " + " | ".join(_md(x) for x in (table, col, problem, str(len(items)), ex)) + " |")
            out.append("")
        if self.notes:
            out += ["## Not checked", ""] + [f"- {_md(n)}" for n in self.notes] + [""]
        return "\n".join(out)


def _md(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


# ---- inputs --------------------------------------------------------------------------------------------------------
def load_js(path: Path) -> dict:
    t = path.read_text("utf-8-sig")
    return json.loads(t[t.index("=") + 1 :].strip().rstrip(";"))


def cell(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1].strip()
    return v


class Table(NamedTuple):
    header: list[str]
    rows: list[list[str]]
    lines: list[int]
    col: dict[str, int]

    def get(self, row: list[str], column: str) -> str:
        i = self.col.get(column.lower())
        return row[i] if i is not None and i < len(row) else ""

    def has(self, column: str) -> bool:
        return column.lower() in self.col

    def id_col(self) -> str | None:
        for h in self.header:
            if h.startswith("*") and h[1:].strip().lower() == "id":
                return h
        return None


def read_table(path: Path) -> Table:
    with path.open(encoding=ENCODING, newline="") as fh:
        raw = list(csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))
    if not raw:
        return Table([], [], [], {})
    header = [h.strip() for h in raw[0]]
    if header and header[0].startswith("\xef\xbb\xbf"):
        header[0] = header[0][3:]
    rows, lines = [], []
    for n, r in enumerate(raw[1:], start=2):
        r = [cell(c) for c in r]
        if not any(r) or r[0] == "Expansion" or r[0].lower().startswith("*end*"):
            continue
        rows.append(r)
        lines.append(n)
    col: dict[str, int] = {}
    for i, h in enumerate(header):
        col.setdefault(h.lower(), i)
    return Table(header, rows, lines, col)


def excel_root(p: Path | None) -> Path | None:
    """Accept a mod/data root (…/data), its global folder, or the excel folder itself."""
    if p is None:
        return None
    for cand in (p / "data" / "global" / "excel", p / "global" / "excel", p / "excel", p):
        if cand.is_dir() and any(cand.glob("*.txt")):
            return cand
    return None


class Bank:
    """One table bank: the mod's copy of a table, else pristine base data."""

    def __init__(self, name: str, mod: Path, base: Path | None):
        self.name = name
        self.mod, self.d2r = mod, base
        self._cache: dict[tuple[str, bool], Table | None] = {}
        self._vals: dict[tuple, set[str] | None] = {}

    def prefix(self, table: str) -> str:
        return f"{self.name}/{table}" if self.name else table

    def _load(self, name: str, pristine: bool) -> Table | None:
        key = (name.lower(), pristine)
        if key not in self._cache:
            roots = [self.d2r] if pristine else [self.mod, self.d2r]
            hit = None
            for root in roots:
                if root is None:
                    continue
                p = root / f"{name.lower()}.txt"
                if p.exists():
                    hit = read_table(p)
                    break
            self._cache[key] = hit
        return self._cache[key]

    def table(self, name: str) -> Table | None:
        return self._load(name, False)

    def pristine(self, name: str) -> Table | None:
        return self._load(name, True)

    def values(self, name: str, column: str, pristine: bool = False) -> set[str] | None:
        key = (name.lower(), column.lower(), pristine)
        if key not in self._vals:
            t = self._load(name, pristine)
            if t is None or not t.has(column):
                self._vals[key] = None
            else:
                self._vals[key] = {v for r in t.rows if (v := t.get(r, column)) != ""}
        return self._vals[key]

    def lower_values(self, name: str, column: str) -> set[str]:
        key = (name.lower(), column.lower(), "lower")
        if key not in self._vals:
            self._vals[key] = {v.lower() for v in self.values(name, column) or ()}
        return self._vals[key]

    def mod_tables(self) -> list[str]:
        return sorted(p.stem.lower() for p in self.mod.glob("*.txt"))


class Schema:
    def __init__(self, guide_dir: Path | None):
        self.files: dict[str, dict] = {}
        if guide_dir is not None:
            for p in sorted(guide_dir.glob("*.js")):
                try:
                    self.files[p.stem.lower()] = load_js(p)
                except (ValueError, UnicodeDecodeError):
                    continue
        self.enums = {f["name"]: f for f in self.files.get("enums", {}).get("fields", [])}
        self._fields: dict[str, tuple[list, set[str]]] = {}

    def has(self, table: str) -> bool:
        f = self.files.get(table)
        return bool(f) and not f.get("guideOnly")

    def _table_fields(self, table: str) -> tuple[list[tuple[re.Pattern, dict]], set[str]]:
        if table not in self._fields:
            f = self.files[table]
            ignore = {n.lower() for n in f.get("ignoreFields", [])}
            pats = []
            fields = [(fld, False) for fld in f["fields"]]
            for extra in f.get("appendFiles", []):
                fields += [(fld, True) for fld in self.files.get(extra.lower(), {}).get("fields", [])]
            for fld, appended in fields:
                names = [fld["name"], *fld.get("altNames", [])]
                if appended and any(n.lower() in ignore for n in names):
                    continue
                for n in names:
                    pats.append((re.compile(re.escape(n).replace("\\#", r"\d+").replace("#", r"\d+"), re.I), fld))
            self._fields[table] = (pats, ignore)
        return self._fields[table]

    def field(self, table: str, column: str) -> tuple[dict | None, bool]:
        pats, ignore = self._table_fields(table)
        exact = [fld for p, fld in pats if p.pattern.replace("\\", "") == column]
        if exact:
            return exact[0], False
        for p, fld in pats:
            if p.fullmatch(column):
                return fld, False
        return None, column.lower() in ignore

    def allowed(self, spec: dict) -> set[str] | None:
        v = spec.get("d2rExcel", {}).get("validation", {})
        owner = spec
        if v.get("type") == "foreign" and v.get("foreignField") in self.enums:
            owner = self.enums[v["foreignField"]]
            v = owner.get("d2rExcel", {}).get("validation", {}) or {"type": "table"}
        if v.get("type") == "table" and owner.get("table"):
            col = v.get("tableModelColumn", 0)
            return {str(r[col]).strip() for r in owner["table"][v.get("tableStartRow", 1) :] if col < len(r)}
        return None


def load_strings(dirs: Iterable[Path]) -> tuple[set[str], dict[str, int]]:
    """Load D2R string keys, including namespaced ``strings/<ns>/*.json`` overlays."""
    keys: set[str] = set()
    ids: dict[str, int] = {}
    taken: set[str] = set()
    for d in dirs:
        base_dir = Path(d)
        if not base_dir.is_dir():
            continue
        for p in sorted(base_dir.glob("*.json")):
            if p.name.lower() in taken:
                continue
            taken.add(p.name.lower())
            _ingest_string_json(p, keys, ids, namespace=None)
        # Namespaced strings (FORK): data/local/lng/strings/<ns>/*.json
        for sub in sorted(base_dir.iterdir()):
            if not sub.is_dir():
                continue
            ns = sub.name
            for p in sorted(sub.glob("*.json")):
                _ingest_string_json(p, keys, ids, namespace=ns)
    return keys, ids


def _ingest_string_json(path: Path, keys: set[str], ids: dict[str, int], namespace: str | None) -> None:
    try:
        data = json.loads(path.read_text("utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError):
        return
    if not isinstance(data, list):
        return
    for entry in data:
        if not isinstance(entry, dict) or "Key" not in entry:
            continue
        raw_key = str(entry["Key"])
        k = raw_key.encode("utf-8").decode(ENCODING)
        keys.add(k)
        if isinstance(entry.get("id"), int):
            ids.setdefault(k, entry["id"])
        if namespace is not None:
            if k.lower().startswith("d2r:"):
                stripped = k[4:]
                keys.add(stripped)
                if isinstance(entry.get("id"), int):
                    ids.setdefault(stripped, entry["id"])
            elif ":" not in k:
                keys.add(f"{namespace}:{k}")


# ---- validator -----------------------------------------------------------------------------------------------------
class Validator:
    def __init__(
        self,
        bank: Bank,
        schema: Schema,
        report: Report,
        strings: set[str] | None,
        string_ids: dict[str, int],
        extra: dict,
        func_max: dict[tuple[str, str], int],
        profile: ProfileLimits,
        plugin_values: dict | None = None,
    ):
        self.b, self.schema, self.r = bank, schema, report
        self.strings, self.string_ids = strings, string_ids
        self.extra = {k: set(v) for k, v in (extra or {}).items()}
        self.func_max = func_max
        self.profile = profile
        self.plugin_values: dict[tuple[str, str], set[str]] = {}
        for k, vals in (plugin_values or {}).items():
            tb, _, c = k.partition(".")
            if not (tb and c and isinstance(vals, list)):
                raise ValueError(f'pluginValues: use "<table>.<column>": [values], not {k!r}: {vals!r}')
            self.plugin_values[(tb.lower(), c.lower())] = {str(x) for x in vals}
        self.has_base = bank.d2r is not None
        self.same: set[tuple[str, str, str, str]] | None = None
        self.fallback = False

    # -- findings --
    def add(
        self,
        sev: str,
        table: str,
        row: str,
        column: str,
        problem: str,
        value: str = "",
        item: str | None = None,
    ) -> None:
        shown = f"{item} in {value}" if item else value
        known = self.same is not None and (self.b.prefix(table), column.lower(), problem, shown) in self.same
        if self.fallback:
            if known:
                return
            problem = f"{problem} (in pristine base copy, which the mod does not ship)"
        elif sev == "error" and known:
            sev, problem = "warn", f"{problem} (pristine base data has the same value)"
        self.r.add(sev, self.b.prefix(table), row, column, problem, shown)

    @staticmethod
    def rid(t: Table, i: int) -> str:
        key = t.rows[i][0] if t.rows[i] else ""
        return f"{key} (line {t.lines[i]})" if key else f"line {t.lines[i]}"

    # -- reference helpers --
    def ref_check(self, table: str, row: str, col: str, v: str, target: str, tcol: str, what: str = "") -> None:
        vals = self.b.values(target, tcol)
        if vals is None:
            note = f"{self.b.prefix(table)}.{col}: reference target {target}.{tcol} not found"
            if note not in self.r.notes:
                self.r.notes.append(note)
            return
        if v not in vals and v.lower() not in self.b.lower_values(target, tcol):
            self.add("error", table, row, col, what or f"no {target}.{tcol}", v)

    def calc_status(self, calc_table: str, code: str) -> tuple[str, str] | None:
        base_vals = self.b.values(calc_table, "code", pristine=True) if self.has_base else None
        mod_vals = self.b.values(calc_table, "code")
        if base_vals is None and mod_vals is None:
            note = f"{calc_table}: table not available (calc identifiers not checked)"
            if note not in self.r.notes:
                self.r.notes.append(note)
            return None
        known = base_vals if base_vals is not None else (mod_vals or set())
        if code in known:
            return None
        if code in self.extra.get(calc_table, set()):
            return "plugin", f"{calc_table} code requires Rust server/engine extension"
        if mod_vals and code in mod_vals:
            return "plugin", f"{calc_table} code added by mod (requires Rust server/engine extension in d2-tables::calc)"
        return "error", f"unknown {calc_table} code"

    # -- formulas --
    def check_bbe(self, table: str, col: str, row: str, text: str, scope: str) -> None:
        if len(text.encode(ENCODING)) > MAX_FORMULA:
            self.add("error", table, row, col, f"formula longer than {MAX_FORMULA} bytes", text)
        src = text.strip()
        tokens: list[tuple[str, str]] = []
        pos = 0
        while pos < len(src):
            m = TOKEN.match(src, pos)
            if not m or m.end() == pos:
                self.add("error", table, row, col, "formula: unreadable text", text)
                return
            assert m.lastgroup is not None
            tokens.append((m.lastgroup, m.group(m.lastgroup)))
            pos = m.end()
        depth = 0
        for k, v in tokens:
            if k == "op":
                depth += (v == "(") - (v == ")")
                if depth < 0:
                    break
        if depth < 0:
            self.add("error", table, row, col, "formula: ')' without a matching '('", text)
        elif depth > 0:
            self.add("warn", table, row, col, "formula: unclosed '('", text)
        # Bare negative literal inside an expression: write (0-N)
        if not re.fullmatch(r"-\s*\d+", src):
            for i, (k, v) in enumerate(tokens):
                if k == "op" and v == "-" and i + 1 < len(tokens) and tokens[i + 1][0] == "num":
                    if i == 0:
                        self.add("warn", table, row, col, "formula starts with a negative literal", text)
                    elif tokens[i - 1][0] == "op" and tokens[i - 1][1] != ")":
                        self.add(
                            "error",
                            table,
                            row,
                            col,
                            "formula: bare negative literal inside an expression (write (0-N))",
                            text,
                        )
                        break
        for k, v in tokens:
            if k == "str" and len(v) - 2 > MAX_FORMULA_NAME:
                self.add(
                    "error",
                    table,
                    row,
                    col,
                    f"quoted name longer than {MAX_FORMULA_NAME} bytes in a formula (32-byte buffer)",
                    v,
                )
        calc_table = SCOPE_CODES.get(scope)
        consumed: set[int] = set()

        def tok(j: int) -> tuple[str, str]:
            return tokens[j] if 0 <= j < len(tokens) else ("", "")

        def code(ct: str, c: str, j: int, label: str) -> None:
            consumed.add(j)
            st = self.calc_status(ct, c)
            if st:
                self.add(st[0], table, row, col, f"{label}{st[1]}", text, c)

        for i, (k, v) in enumerate(tokens):
            if k != "id" or i in consumed:
                continue
            if tok(i + 1)[1] == "(":
                if v not in BBE_FUNCS:
                    if v in self.extra.get("functions", set()):
                        self.add("plugin", table, row, col, "formula function requires Rust server/engine extension", text, f"{v}()")
                    else:
                        self.add("error", table, row, col, "unknown formula function", text, f"{v}()")
                    continue
                if v in ("skill", "sksrc", "sklvl", "miss", "stat"):
                    if tok(i + 2)[0] != "str":
                        self.add("error", table, row, col, f"{v}(): first argument must be a quoted name", text)
                        continue
                    name = tok(i + 2)[1][1:-1]
                    target = {
                        "miss": ("missiles", "Missile"),
                        "stat": ("itemstatcost", "Stat"),
                    }.get(v, ("skills", "skill"))
                    names = self.b.values(*target)
                    if names is not None and name not in names and name.lower() not in self.b.lower_values(*target):
                        self.add("error", table, row, col, f"{v}(): unknown {target[0]} name", text, name)
                    j = i + 3
                    subs = []
                    while tok(j)[1] == "." and tok(j + 1)[0] in ("id", "num"):
                        subs.append((j + 1, tok(j + 1)[1]))
                        consumed.add(j + 1)
                        j += 2
                    want = 2 if v == "sklvl" else 1
                    if len(subs) != want:
                        self.add("error", table, row, col, f"{v}(): expected {want} '.' sub-code(s)", text)
                        continue
                    if v == "stat":
                        if subs[0][1] not in STAT_MODES:
                            self.add("error", table, row, col, "stat(): unknown mode (accr/base/mod)", text, subs[0][1])
                        continue
                    if v == "sklvl":
                        lvl = subs[0][1]
                        if not lvl.isdigit():
                            if calc_table:
                                code(calc_table, lvl, subs[0][0], "sklvl() level: ")
                            else:
                                self.add("error", table, row, col, f"{scope} scope formulas take no identifiers", text, lvl)
                    sub = subs[-1][1]
                    code("misscalc" if v == "miss" else "skillcalc", sub, subs[-1][0], f"{v}(): ")
                elif v == "cond":
                    if tok(i + 2)[0] != "str":
                        self.add("error", table, row, col, "cond(): first argument must be a quoted condition name", text)
                        continue
                    cname = tok(i + 2)[1][1:-1]
                    param = None
                    if tok(i + 3)[1] == ",":
                        consumed.add(i + 4)
                        param = tok(i + 4)[1].strip("'")
                    if cname not in CONDITIONS:
                        if cname in self.extra.get("conditions", set()):
                            self.add("plugin", table, row, col, "cond() condition requires Rust server/engine extension", text, cname)
                        else:
                            self.add("error", table, row, col, "cond(): unknown condition", text, cname)
                        continue
                    allowed = CONDITIONS[cname]
                    if allowed == ():
                        if param is not None:
                            self.add("warn", table, row, col, f"cond('{cname}') takes no parameter", text)
                    elif param is None:
                        self.add("error", table, row, col, f"cond('{cname}') needs a parameter", text)
                    else:
                        if allowed is None:
                            allowed = set()
                            for t, c in COND_TABLES.get(cname, []):
                                allowed |= self.b.values(t, c) or set()
                        if allowed and param.lower() not in {a.lower() for a in allowed}:
                            self.add("error", table, row, col, f"cond('{cname}'): unknown parameter", text, param)
                continue
            if tok(i - 1)[1] == ".":
                continue
            if not calc_table:
                self.add("error", table, row, col, f"{scope} scope formulas take no identifiers", text, v)
            else:
                code(calc_table, v, i, "")

    # -- tables --
    def check_table(self, table: str, fallback: bool = False) -> None:
        t = self.b.table(table)
        if t is None or not self.schema.has(table):
            return
        if not fallback:
            self.r.tables.append(self.b.prefix(table))
        self.fallback = fallback
        try:
            self._check_table(t, table)
        finally:
            self.fallback = False

    def _check_table(self, t: Table, table: str) -> None:
        for ci, col in enumerate(t.header):
            if not col or col.startswith("*"):
                continue
            spec, ignored = self.schema.field(table, col)
            explicit = next(
                ((tt, tc) for tb, pat, tt, tc in EXPLICIT_REFS if tb == table and re.fullmatch(pat, col, re.I)),
                None,
            )
            if spec is None:
                if not ignored:
                    self.add("warn", table, "-", col, "column not in data guide")
                if explicit:
                    self._check_column(t, ci, col, {}, explicit, table)
                continue
            self._check_column(t, ci, col, spec, explicit, table)

    def check_table_without_guide(self, table: str) -> None:
        """Run explicit cross-table refs and BBE formula checks when no data guide is supplied."""
        t = self.b.table(table)
        if t is None:
            return
        self.r.tables.append(self.b.prefix(table))
        formula_scope = FALLBACK_FORMULA_SCOPES.get(table)
        for ci, col in enumerate(t.header):
            if not col or col.startswith("*"):
                continue
            explicit = next(
                ((tt, tc) for tb, pat, tt, tc in EXPLICIT_REFS if tb == table and re.fullmatch(pat, col, re.I)),
                None,
            )
            is_formula = formula_scope is not None and FALLBACK_FORMULA_COL.search(col) is not None
            if explicit is None and not is_formula:
                continue
            for i, r in enumerate(t.rows):
                if ci >= len(r) or r[ci] == "":
                    continue
                row = self.rid(t, i)
                v = r[ci]
                if explicit is not None:
                    self.ref_check(table, row, col, v, explicit[0], explicit[1])
                if is_formula and formula_scope is not None:
                    self.check_bbe(table, col, row, v, formula_scope)

    def _check_column(
        self,
        t: Table,
        ci: int,
        col: str,
        spec: dict,
        explicit: tuple[str, str] | None,
        table: str,
    ) -> None:
        typ = spec.get("type", {}) if spec else {}
        kind = typ.get("type") if isinstance(typ, dict) else typ
        desc = re.sub(r"\s+", " ", (typ.get("description", "") if isinstance(typ, dict) else ""))
        allowed = self.schema.allowed(spec) if spec else None
        allowed_num = {int(a) for a in allowed if INT.fullmatch(a)} if allowed else set()
        ref = None
        if kind == "reference" and typ.get("file"):
            ref = (typ["file"].lower(), typ.get("field") or "")
            if ref[0] == "enums":
                ref = None
        elif explicit and kind not in ("parse",):
            ref = explicit
        is_func = kind in ("int", None, "") and FUNC_COLUMN.search(col) is not None
        fmax = None
        if is_func:
            fmax = self.func_max.get((table, col.lower()))
            if allowed_num:
                fmax = max(fmax or 0, max(allowed_num))
        scope = None
        alts: list[tuple[str, str]] | None = None
        params: list[tuple[str, str]] | None = None
        comp = False
        if kind == "parse":
            m = re.search(r"(Skill|Missile|Item|Monster|Treasure Class) scope BBE", desc)
            if m:
                scope = m.group(1)
            elif desc.startswith("A number or references"):
                params = re.findall(r"\$!([^!#]+)#([^!]+)!\$", desc)
            elif re.match(r"Reference", desc) and "described below" not in desc:
                alts = re.findall(r"\$!([^!#]+)#([^!]+)!\$", desc)
            elif "compcode" in desc:
                comp = True
        dlen = typ.get("dataLength") if isinstance(typ, dict) else 0
        alt_set = None
        if alts:
            alt_set = set()
            for f, fl in alts:
                alt_set |= self.b.values(f, fl) or set()
        param_set = None
        if params:
            param_set = set()
            for f, fl in params:
                param_set |= self.b.lower_values(f, fl)
        comp_set = self.b.values("compcode", "code") if comp else None
        if comp_set and col.lower() in ITEM_GFX_COMPONENTS:
            comp_set = comp_set.union(*(self.b.values(f, "alternategfx") or () for f in ("weapons", "armor", "misc")))
        declared = self.plugin_values.get((table, col.lower()), set())

        for i, r in enumerate(t.rows):
            if ci >= len(r):
                continue
            v = r[ci]
            if v == "":
                continue
            row = self.rid(t, i)
            if kind == "int" and not INT.fullmatch(v):
                self.add("error", table, row, col, "not an integer", v)
                continue
            if kind == "boolean" and v not in ("0", "1"):
                self.add("error", table, row, col, "not 0/1", v)
                continue
            if kind in ("text", "string", "parse") and dlen and len(v.encode(ENCODING)) > dlen and not scope:
                self.add("error", table, row, col, f"longer than {dlen} bytes", v)
            if (
                kind == "string"
                and self.strings is not None
                and v not in self.strings
                and (table, col.lower()) not in ROW_KEYS
            ):
                self.add("error", table, row, col, "string key not in the string tables", v)
            if is_func and INT.fullmatch(v):
                n = int(v)
                slot = PLUGIN_FUNC_SLOTS.get((table, col.lower()))
                if slot and slot[0] <= n <= slot[1]:
                    self.add(
                        "plugin",
                        table,
                        row,
                        col,
                        f"custom slot {slot[0]}-{slot[1]} requires Rust server/engine extension (slot_contract)",
                        v,
                    )
                elif table == "cubemain" and col.lower() == "op":
                    if n != 0 and n not in SUPPORTED_CUBE_OPS:
                        self.add(
                            "plugin",
                            table,
                            row,
                            col,
                            "cube op outside d2-server supported set (1..14, 27, 28); "
                            "requires Rust server/engine extension",
                            v,
                        )
                elif fmax is not None and n > fmax:
                    self.add(
                        "plugin",
                        table,
                        row,
                        col,
                        f"function number above base highest ({fmax}); requires Rust server/engine extension",
                        v,
                    )
                elif allowed_num and n not in allowed_num:
                    self.add("warn", table, row, col, "function number not in the data guide's list", v)
            elif allowed is not None and v not in allowed:
                if INT.fullmatch(v) and int(v) in allowed_num:
                    pass
                elif v in declared:
                    self.add("plugin", table, row, col, "value outside base list that a Rust server/engine extension provides", v)
                else:
                    self.add("error", table, row, col, "value not in allowed list", v)
            if ref is not None:
                self.ref_check(table, row, col, v, ref[0], ref[1])
            if alt_set is not None and alt_set and v not in alt_set:
                self.add("error", table, row, col, "not any of " + ", ".join(f"{f}.{fl}" for f, fl in alts), v)
            if param_set is not None and not INT.fullmatch(v) and v.lower() not in param_set:
                self.add("warn", table, row, col, "parameter is neither a number nor a known name", v)
            if comp_set:
                for part in v.split(","):
                    if part.strip() and part.strip() not in comp_set:
                        self.add("error", table, row, col, "unknown compcode", part.strip())
            if scope:
                self.check_bbe(table, col, row, v, scope)

    # -- engine and profile rules --
    def engine_rules(self, shipped: set[str], pristine: bool = False) -> list[tuple[str, str, str, str, str, str, str]]:
        """Profile ceilings, slot_contract, cube ops, and cross-table rules enforced by the Rust stack."""
        b = self.b
        get = b.pristine if pristine else b.table
        vals = lambda t, c: b.values(t, c, pristine=pristine)  # noqa: E731
        out: list[tuple[str, str, str, str, str, str, str]] = []

        def emit(sev: str, table: str, t: Table, i: int, col: str, problem: str, value: str = "") -> None:
            out.append((sev, table, t.rows[i][0], self.rid(t, i), col, problem, value))

        def rule(name: str) -> bool:
            return (pristine or name in shipped) and get(name) is not None

        # 1. Profile ceiling: itemstatcost max stat ID (510 vanilla/legacy vs 1022 extended)
        if rule("itemstatcost"):
            t = get("itemstatcost")
            assert t is not None
            id_col = t.id_col()
            for i, r in enumerate(t.rows):
                sid = i
                if id_col is not None:
                    raw_id = t.get(r, id_col)
                    if INT.fullmatch(raw_id):
                        sid = max(sid, int(raw_id))
                if sid > self.profile.stat_id_max:
                    col_name = id_col or "Stat"
                    if self.profile.stat_id_max == 510:
                        msg = (
                            f"stat ID exceeds {self.profile.name} 9-bit ceiling (max {self.profile.stat_id_max}); "
                            "requires --profile d2r34-extended (max 1022)"
                        )
                    else:
                        msg = f"stat ID exceeds {self.profile.name} 10-bit ceiling (max {self.profile.stat_id_max})"
                    emit("error", "itemstatcost", t, i, col_name, msg, str(sid))

        # 2. Profile ceiling: states max count (255 legacy vs 512 vanilla/extended)
        if rule("states"):
            t = get("states")
            assert t is not None
            if len(t.rows) > self.profile.states_max:
                emit(
                    "error",
                    "states",
                    t,
                    self.profile.states_max,
                    "state",
                    f"states table has {len(t.rows)} records (exceeds {self.profile.name} ceiling of {self.profile.states_max})",
                    str(len(t.rows)),
                )

        # 3. Profile ceiling: experience MaxLvl (99 legacy/vanilla vs 127 extended)
        if rule("experience"):
            t = get("experience")
            assert t is not None
            for i, r in enumerate(t.rows):
                if r and r[0].lower() == "maxlvl":
                    for ci, col in enumerate(t.header[1:], start=1):
                        if not col or col.startswith("*") or ci >= len(r):
                            continue
                        v = r[ci]
                        if INT.fullmatch(v) and int(v) > self.profile.max_char_level:
                            hint = (
                                "; requires --profile d2r34-extended (max 127)"
                                if self.profile.max_char_level == 99
                                else " (7-bit stat 12 ceiling)"
                            )
                            emit(
                                "error",
                                "experience",
                                t,
                                i,
                                col,
                                f"MaxLvl exceeds {self.profile.name} ceiling ({self.profile.max_char_level}){hint}",
                                v,
                            )

        # 4. slot_contract: skills and missiles custom slots 172..=190
        for tbl_name, cols in SLOT_CONTRACT_COLUMNS.items():
            if not rule(tbl_name):
                continue
            t = get(tbl_name)
            assert t is not None
            lo, hi = SLOT_CONTRACT_RANGE
            for col in cols:
                if not t.has(col):
                    continue
                ci = t.col[col.lower()]
                actual_col = t.header[ci]
                for i, r in enumerate(t.rows):
                    if ci >= len(r) or r[ci] == "":
                        continue
                    v = r[ci]
                    if INT.fullmatch(v):
                        n = int(v)
                        if lo <= n <= hi:
                            emit(
                                "plugin",
                                tbl_name,
                                t,
                                i,
                                actual_col,
                                f"custom slot {lo}-{hi} requires Rust server/engine extension (slot_contract)",
                                v,
                            )

        # 5. cubemain op check: d2-server supports 1..14, 27, 28
        if rule("cubemain"):
            t = get("cubemain")
            assert t is not None
            if t.has("op"):
                ci = t.col["op"]
                actual_col = t.header[ci]
                for i, r in enumerate(t.rows):
                    if ci >= len(r) or r[ci] == "":
                        continue
                    v = r[ci]
                    if not INT.fullmatch(v):
                        emit("error", "cubemain", t, i, actual_col, "not an integer", v)
                    else:
                        n = int(v)
                        if n != 0 and n not in SUPPORTED_CUBE_OPS:
                            emit(
                                "plugin",
                                "cubemain",
                                t,
                                i,
                                actual_col,
                                "cube op outside d2-server supported set (1..14, 27, 28); "
                                "requires Rust server/engine extension",
                                v,
                            )

        # 6. Cross-table engine rules
        if rule("treasureclassex"):
            t = get("treasureclassex")
            assert t is not None
            known: set[str] = set()
            for tn, c in (
                ("weapons", "code"),
                ("armor", "code"),
                ("misc", "code"),
                ("itemtypes", "Code"),
                ("treasureclassex", "Treasure Class"),
                ("uniqueitems", "index"),
                ("setitems", "index"),
            ):
                known |= vals(tn, c) or set()
            known_l = {k.lower() for k in known}
            pos = {r[0].lower(): i for i, r in enumerate(t.rows) if r and r[0]}
            for ci, c in enumerate(t.header):
                if not re.fullmatch(r"Item\d+", c):
                    continue
                for i, r in enumerate(t.rows):
                    v = r[ci] if ci < len(r) else ""
                    name = v.split(",", 1)[0].strip()
                    if not name:
                        continue
                    if name.lower() not in known_l and not AUTO_TC.match(name):
                        emit(
                            "error",
                            "treasureclassex",
                            t,
                            i,
                            c,
                            "not an item, item type, treasure class, unique or set item",
                            v,
                        )
                    elif pos.get(name.lower(), -1) > i:
                        emit("error", "treasureclassex", t, i, c, "names a treasure class defined further down", v)

        if rule("setitems"):
            t = get("setitems")
            assert t is not None
            counts: dict[str, list[int]] = defaultdict(list)
            for i, r in enumerate(t.rows):
                if t.get(r, "set"):
                    counts[t.get(r, "set")].append(i)
            for name, idx in counts.items():
                if len(idx) > MAX_ITEMS_PER_SET:
                    emit(
                        "error",
                        "setitems",
                        t,
                        idx[0],
                        "set",
                        f"set has {len(idx)} items (maximum allowed is {MAX_ITEMS_PER_SET})",
                        name,
                    )

        if rule("monstats") and get("monstats").has("MonStatsEx"):  # type: ignore[union-attr]
            t = get("monstats")
            assert t is not None
            for i, r in enumerate(t.rows):
                if not t.get(r, "MonStatsEx"):
                    emit("error", "monstats", t, i, "MonStatsEx", "blank (a required link to monstats2)")

        if rule("hireling") and self.string_ids:
            t = get("hireling")
            assert t is not None
            for i, r in enumerate(t.rows):
                a, z = t.get(r, "NameFirst"), t.get(r, "NameLast")
                if a and z and not (self.string_ids.get(a, -1) < self.string_ids.get(z, -1)):
                    emit(
                        "error",
                        "hireling",
                        t,
                        i,
                        "NameLast",
                        "string id not above NameFirst's (the name range must run upwards)",
                        f"{a}..{z}",
                    )

        lv, lp, lm = get("levels"), get("lvlprest"), get("lvlmaze")
        if lv and (pristine or shipped & {"levels", "lvlprest", "lvlmaze"}):
            if lp:
                claimed = {lp.get(r, "LevelId") for r in lp.rows}
                for i, r in enumerate(lv.rows):
                    if lv.get(r, "DrlgType") == "2" and lv.get(r, "Id") not in claimed:
                        emit("error", "levels", lv, i, "DrlgType", "preset level that no lvlprest row claims", lv.get(r, "Id"))
            if lm:
                have = {lm.get(r, "Level") for r in lm.rows}
                for i, r in enumerate(lv.rows):
                    if lv.get(r, "DrlgType") == "1" and lv.get(r, "Id") not in have:
                        emit("error", "levels", lv, i, "DrlgType", "maze level without a lvlmaze row", lv.get(r, "Id"))
            dep = {lv.get(r, "Id"): (i, lv.get(r, "Depend")) for i, r in enumerate(lv.rows)}
            for start, (i, _d) in dep.items():
                seen, u = [], start
                while dep.get(u, (0, ""))[1] not in ("", "0") and u not in seen:
                    seen.append(u)
                    u = dep[u][1]
                if u == start and seen:
                    emit("error", "levels", lv, i, "Depend", "Depend chain loops back to this level", " -> ".join(seen))

        sk, sd = get("skills"), get("skilldesc")
        if sk and (pristine or shipped & {"skills", "skilldesc"}):
            per_class: dict[str, list[int]] = defaultdict(list)
            for i, r in enumerate(sk.rows):
                cc = sk.get(r, "charclass")
                if cc:
                    per_class[cc].append(i)
                    if not sk.get(r, "skilldesc"):
                        emit("error", "skills", sk, i, "skilldesc", "class skill without a skilldesc")
                    if sk.get(r, "anim") == "SQ" and sk.get(r, "seqnum") in ("", "0"):
                        emit("error", "skills", sk, i, "seqnum", "class skill with anim SQ (sequence) but no seqnum")
            for cc, idx in sorted(per_class.items()):
                if len(idx) > self.profile.max_class_skills:
                    if self.profile.extended_saves:
                        emit(
                            "plugin",
                            "skills",
                            sk,
                            idx[self.profile.max_class_skills],
                            "charclass",
                            f"{len(idx)} class skills: requires d2r34-extended save format "
                            f"(vanilla saves hold {self.profile.max_class_skills})",
                            cc,
                        )
                    else:
                        emit(
                            "error",
                            "skills",
                            sk,
                            idx[self.profile.max_class_skills],
                            "charclass",
                            f"{len(idx)} class skills ({self.profile.name} saves hold "
                            f"{self.profile.max_class_skills} per class; use --profile d2r34-extended)",
                            cc,
                        )
            if sd:
                where = {}
                for r in sd.rows:
                    where.setdefault(
                        r[0].lower(),
                        (sd.get(r, "SkillPage"), sd.get(r, "SkillRow"), sd.get(r, "SkillColumn")),
                    )
                for cc, idx in sorted(per_class.items()):
                    cells: dict[tuple, list[int]] = defaultdict(list)
                    for i in idx:
                        p = where.get(sk.get(sk.rows[i], "skilldesc").lower())
                        if p and p[0] not in ("", "0"):
                            cells[p].append(i)
                    for p, rows in cells.items():
                        if len(rows) > 1:
                            emit(
                                "error",
                                "skills",
                                sk,
                                rows[1],
                                "skilldesc",
                                f"class '{cc}': skills share skill tree page {p[0]} row {p[1]} column {p[2]} "
                                "(skilldesc SkillPage/SkillRow/SkillColumn)",
                                ", ".join(sk.rows[j][0] for j in rows),
                            )

        if not pristine and rule("inventory") and self.has_base:
            inv, ref = get("inventory"), b.pristine("inventory")
            if inv and ref and len(inv.rows) != len(ref.rows):
                out.append(
                    (
                        "error",
                        "inventory",
                        "",
                        "-",
                        "-",
                        f"{len(inv.rows)} rows; base layout has {len(ref.rows)} (one per page and resolution)",
                        "",
                    )
                )
        return out

    def run(self) -> None:
        shipped = set(self.b.mod_tables())
        if self.schema.files:
            for t in sorted(shipped):
                if self.schema.has(t):
                    self.check_table(t)
                elif t not in self.schema.files:
                    self.r.notes.append(f"{self.b.prefix(t)}: not in data guide (schema checks skipped)")
        else:
            for t in sorted(shipped):
                self.check_table_without_guide(t)

        found = self.engine_rules(shipped)
        same = set()
        if self.has_base:
            same = {(t, k.lower(), c, p, v) for _s, t, k, _l, c, p, v in self.engine_rules(shipped, True)}
        for sev, table, key, label, col, problem, value in found:
            if sev == "error" and (table, key.lower(), col, problem, value) in same:
                sev, problem = "warn", f"{problem} (pristine base data has the same)"
            self.r.add(sev, self.b.prefix(table), label, col, problem, value)


def function_maxima(base_data_dir: Path | None) -> dict[tuple[str, str], int]:
    """Highest number pristine base tables use in each function column (both banks)."""
    out: dict[tuple[str, str], int] = {}
    root = excel_root(base_data_dir)
    if root is None:
        return out
    for d in (root, root / "base"):
        if not d.is_dir():
            continue
        for p in d.glob("*.txt"):
            t = read_table(p)
            for ci, h in enumerate(t.header):
                if not FUNC_COLUMN.search(h):
                    continue
                nums = [int(r[ci]) for r in t.rows if ci < len(r) and INT.fullmatch(r[ci])]
                if nums:
                    k = (p.stem.lower(), h.lower())
                    out[k] = max(out.get(k, max(nums)), max(nums))
    return out


def validate(
    data_dir: Path,
    guide_dir: Path | None = None,
    strings_dir: Path | list[Path] | None = None,
    extra_calc_codes: dict | None = None,
    base_data_dir: Path | None = None,
    profile: str = "d2r34-vanilla",
    plugin_values: dict | None = None,
) -> Report:
    """Validate both table banks of a mod's data root under the requested Rust-stack profile."""
    prof = resolve_profile(profile)
    data_dir = Path(data_dir)
    guide_dir = Path(guide_dir) if guide_dir else None
    base_data_dir = Path(base_data_dir) if base_data_dir else None

    report = Report(profile=prof.name)
    schema = Schema(guide_dir)
    if guide_dir is not None and not schema.files:
        raise FileNotFoundError(f"no data guide *.js files in {guide_dir}")
    if guide_dir is None:
        report.notes.append(
            "no data guide supplied: running Rust-stack profile ceilings, slot_contract, cube ops, "
            "BBE formula checks, and explicit cross-table ref checks"
        )

    mod_root = excel_root(data_dir)
    if mod_root is None:
        raise FileNotFoundError(f"no global/excel/*.txt under {data_dir}")
    d2r_root = excel_root(base_data_dir)
    if base_data_dir and d2r_root is None:
        raise FileNotFoundError(f"no global/excel/*.txt under {base_data_dir}")

    if strings_dir is None:
        candidates = [
            data_dir / "local" / "lng" / "strings",
            data_dir / "data" / "local" / "lng" / "strings",
            base_data_dir / "local" / "lng" / "strings" if base_data_dir else None,
        ]
        dirs = [p for p in candidates if p and p.is_dir()]
    else:
        dirs = [Path(strings_dir)] if isinstance(strings_dir, (str, Path)) else [Path(p) for p in strings_dir]
    strings, ids = load_strings(dirs) if dirs else (None, {})
    if strings is None:
        report.notes.append("string keys: no string tables given (not checked)")

    func_max = function_maxima(base_data_dir)
    if not func_max:
        report.notes.append("function numbers: no base data supplied (slot_contract 172-190 and cube ops still checked)")
    if not base_data_dir:
        report.notes.append(
            "no base data supplied: unshipped tables cannot be resolved and errors are not compared against pristine data"
        )

    banks = [Bank("", mod_root, d2r_root)]
    if (mod_root / "base").is_dir() and any((mod_root / "base").glob("*.txt")):
        base_sub = (d2r_root / "base") if d2r_root and (d2r_root / "base").is_dir() else None
        banks.append(Bank("base", mod_root / "base", base_sub))

    for bank in banks:
        v = Validator(bank, schema, report, strings, ids, extra_calc_codes or {}, func_max, prof, plugin_values)
        unshipped: list[str] = []
        if bank.d2r is not None and schema.files:
            shipped = set(bank.mod_tables())
            pristine = Bank(bank.name, bank.d2r, bank.d2r)
            scratch = Report(profile=prof.name)
            pv = Validator(pristine, schema, scratch, strings, ids, extra_calc_codes or {}, func_max, prof, plugin_values)
            for t in pristine.mod_tables():
                if schema.has(t):
                    pv.check_table(t)
                    if t not in shipped:
                        unshipped.append(t)
            v.same = {(t, c.lower(), p, val) for _s, t, _r, c, p, val in scratch.raw}
        v.run()
        for t in unshipped:
            v.check_table(t, fallback=True)
    return report


def _configure_parser(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--data", required=True, type=Path, help="mod data root (contains global/excel or data/global/excel)")
    ap.add_argument(
        "--profile",
        default="d2r34-vanilla",
        help="Rust-stack DataProfile: legacy-114d, d2r34-vanilla (default), or d2r34-extended (aliases accepted)",
    )
    ap.add_argument(
        "--guide",
        type=Path,
        help="optional D2R data guide folder (dataguide/data/files); auto-detected under --base/--data when present",
    )
    ap.add_argument("--base", type=Path, help="pristine base data root to compare against and fall back to")
    ap.add_argument(
        "--strings",
        type=Path,
        nargs="+",
        action="extend",
        help="string JSON folders, mod's first (default: <data>/local/lng/strings, <base>/local/lng/strings)",
    )
    ap.add_argument("--extra-calc-codes", type=Path, help="JSON: {skillcalc|misscalc|moncalc|functions|conditions: [...]}")
    ap.add_argument("--report", type=Path, help="write the Markdown report to this path")
    ap.add_argument("--examples", type=int, default=3)


def add_parser(sub) -> None:
    ap = sub.add_parser("validate", help="validate Excel .txt tables under a Rust-stack DataProfile")
    _configure_parser(ap)


def run(args: argparse.Namespace) -> int:
    guide = args.guide
    if guide is None:
        for root in (args.base, args.data):
            if root:
                for sub in ("global/dataguide/data/files", "data/global/dataguide/data/files"):
                    cand = root / sub
                    if cand.is_dir():
                        guide = cand
                        break
            if guide is not None:
                break
    try:
        extra = json.loads(args.extra_calc_codes.read_text("utf-8")) if args.extra_calc_codes else None
        rep = validate(args.data, guide, args.strings, extra, args.base, profile=args.profile)
    except (OSError, ValueError) as exc:
        print(f"validate: {exc}", file=sys.stderr)
        return 2
    md = rep.to_markdown(args.examples)
    if args.report:
        args.report.write_text(md + "\n", encoding="utf-8")
    s = rep.summary
    print(
        f"validate [{s['profile']}]: errors {s['errors']}, needs extension {s['plugin']}, "
        f"warnings {s['warnings']} ({s['tables']} tables)"
    )
    for line in md.splitlines():
        if line.startswith("| ") and not line.startswith("| Table") and not args.report:
            print(line)
    return 1 if rep.errors else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m rustkit.validate", description=__doc__.split("\n\n")[0])
    _configure_parser(ap)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
