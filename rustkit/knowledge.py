"""Local Markdown section index for knowledge/**/*.md and docs/*.md.

All returned evidence is verbatim source text with exact 1-based inclusive line numbers,
document SHA-256, provenance header, and deterministic byte-bounded pagination.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_BYTES = 8000  # Documented context proxy, independent of the user's tokenizer.
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^ {0,3}(?:`{3,}|~{3,})")


def words(text: str) -> set[str]:
    return set(re.findall(r"[\w]+", text.casefold()))


def anchor(title: str) -> str:
    return re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")


@dataclass(frozen=True)
class Section:
    doc: str
    title: str
    slug: str
    start: int
    lines: tuple[str, ...]
    provenance: tuple[str, ...]
    sha256: str
    collection: str

    def excerpt(self, first: int, stop: int) -> dict:
        return {
            "source": f"{self.collection}/{self.doc}.md",
            "heading": self.title,
            "anchor": self.slug,
            "start_line": self.start + first,
            "end_line": self.start + stop - 1,
            "source_sha256": self.sha256,
            "provenance": "\n".join(self.provenance),
            "text": "\n".join(self.lines[first:stop]),
            "next_line": self.start + stop if stop < len(self.lines) else None,
        }


def sections(path: Path, collection: str = "knowledge", doc: str | None = None):
    raw = path.read_bytes()
    yield from parse_sections(raw, doc if doc is not None else path.stem, collection)


def parse_sections(raw: bytes, doc: str, collection: str):
    lines = raw.decode("utf-8-sig").splitlines()
    headings: list[tuple[int, str]] = []
    fence: str | None = None
    for i, line in enumerate(lines):
        if match := FENCE.match(line):
            token = match[0].strip()
            if fence is None:
                fence = token
            elif token.startswith(fence) and not line[match.end():].strip():
                fence = None
            continue
        if fence is None and (match := HEADING.match(line)):
            headings.append((i, match[2]))
    if not headings or headings[0][0]:
        headings.insert(0, (0, doc))
    provenance_end = headings[1][0] if len(headings) > 1 else 1
    provenance = tuple(lines[: 1 if collection == "docs" else provenance_end])
    digest = hashlib.sha256(raw).hexdigest()
    used: set[str] = set()
    for (start, title), (end, _) in zip(headings, headings[1:] + [(len(lines), "")]):
        slug = base = anchor(title)
        suffix = 0
        while slug in used:
            suffix += 1
            slug = f"{base}-{suffix}"
        used.add(slug)
        if end > start:
            yield Section(doc, title, slug, start + 1, tuple(lines[start:end]), provenance, digest, collection)


class Index:
    """In-memory inverted index covering both ``knowledge/**/*.md`` and ``docs/*.md``."""

    def __init__(self, root: Path = ROOT):
        self.root = Path(root)
        self.sections: list[Section] = []
        self.postings: dict[str, set[int]] = defaultdict(set)
        self._index_dir(self.root / "knowledge", "knowledge", recursive=True)
        self._index_dir(self.root / "docs", "docs", recursive=False)

    def _index_dir(self, base: Path, collection: str, *, recursive: bool) -> None:
        if not base.is_dir():
            return
        iterator = base.rglob("*.md") if recursive else base.glob("*.md")
        paths = sorted((p for p in iterator if p.is_file()), key=lambda p: p.relative_to(base).as_posix())
        for path in paths:
            doc = path.relative_to(base).with_suffix("").as_posix()
            for section in sections(path, collection=collection, doc=doc):
                idx = len(self.sections)
                self.sections.append(section)
                for word in words("\n".join(section.lines) + " " + section.doc + " " + collection):
                    self.postings[word].add(idx)

    @property
    def knowledge(self) -> list[Section]:
        return [s for s in self.sections if s.collection == "knowledge"]

    @property
    def docs(self) -> list[Section]:
        return [s for s in self.sections if s.collection == "docs"]

    def search(self, query: str) -> list[int]:
        terms = words(query)
        if not terms:
            return []
        candidates = set().union(*(self.postings[term] for term in terms))
        return sorted(
            candidates,
            key=lambda i: (
                -sum(i in self.postings[term] for term in terms),
                -len(terms & words(self.sections[i].title)),
                query.casefold() not in self.sections[i].title.casefold(),
                self.sections[i].collection,
                self.sections[i].doc,
                self.sections[i].start,
            ),
        )


def encode(results: list[dict]) -> str:
    return json.dumps({"results": results}, ensure_ascii=True, indent=2)


def render(results: list[dict], output_format: str = "json") -> str:
    if output_format == "json":
        return encode(results)
    blocks = []
    for hit in results:
        source = hit["source"]
        start, end = hit["start_line"], hit["end_line"]
        header = f"{source}#{hit['anchor']}:{start}-{end} (sha256 {hit['source_sha256']})"
        parts = [header]
        context = hit["provenance"].strip()
        excerpt = hit["text"].rstrip()
        if context and not excerpt.startswith(context):
            parts.append(context)
        parts.append(excerpt)
        if hit["next_line"] is not None:
            parts.append(f"Continue with --start-line {hit['next_line']}.")
        blocks.append("\n\n".join(parts))
    return "\n\n---\n\n".join(blocks)


def size(results: list[dict], output_format: str) -> int:
    return len(render(results, output_format).encode("utf-8")) + 1


def bounded(section: Section, first: int, results: list[dict], budget: int, output_format: str) -> dict | None:
    """Fit whole source lines within ``budget`` bytes, always offering a resume line number."""
    previous: dict | None = None
    for stop in range(first + 1, len(section.lines) + 1):
        hit = section.excerpt(first, stop)
        if size(results + [hit], output_format) > budget:
            return previous if stop > first + 1 else None
        previous = hit
    return previous


def positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def _parse_document(raw: str) -> tuple[str, str]:
    """Validate and split a document specifier into ``(collection, stem)``."""
    if not raw or "\\" in raw or ":" in raw or raw.startswith("/"):
        raise ValueError(f"invalid document path: {raw}")
    cleaned = raw[:-3] if raw.casefold().endswith(".md") else raw
    parts = PurePosixPath(cleaned).parts
    if not parts or any(p in (".", "..") for p in parts) or "/".join(parts) != cleaned.rstrip("/"):
        raise ValueError(f"invalid document path: {raw}")
    lower_first = parts[0].casefold()
    if lower_first == "docs":
        if len(parts) < 2:
            raise ValueError(f"invalid document path: {raw}")
        return "docs", "/".join(parts[1:])
    if lower_first == "knowledge":
        if len(parts) < 2:
            raise ValueError(f"invalid document path: {raw}")
        return "knowledge", "/".join(parts[1:])
    return "knowledge", "/".join(parts)


def add_parser(sub) -> None:
    parser = sub.add_parser("knowledge", help="retrieve cited sections from knowledge/**/*.md and docs/*.md")
    commands = parser.add_subparsers(dest="lookup", required=True)
    p = commands.add_parser("search", help="search indexed sections across knowledge/ and docs/")
    p.add_argument("query")
    p.add_argument("--limit", type=positive, default=5)
    p = commands.add_parser("get", help="fetch a cited section by document and heading/anchor")
    p.add_argument("document", help="knowledge path (e.g. tables or reference/cube) or docs/<name>")
    p.add_argument("--section", required=True, help="heading title or exact anchor")
    p.add_argument("--start-line", type=positive, help="resume from next_line in earlier output")
    for p in commands.choices.values():
        p.add_argument(
            "--format",
            choices=("json", "text"),
            default="json",
            help="text keeps citations and source excerpts with less formatting overhead",
        )
        p.add_argument(
            "--max-bytes",
            type=positive,
            default=OUTPUT_BYTES,
            help=f"bound serialized output (default: {OUTPUT_BYTES})",
        )
        p.add_argument(
            "--root",
            type=Path,
            default=None,
            help="toolkit root containing knowledge/ and docs/ (default: toolkit checkout)",
        )


def lookup(args: argparse.Namespace, index: Index) -> list[dict]:
    output_format = args.format
    if args.lookup == "get":
        collection, stem = _parse_document(args.document)
        entries = index.docs if collection == "docs" else index.knowledge
        choices = [s for s in entries if s.doc.casefold() == stem.casefold()]
        if not choices:
            raise ValueError(f"no document {args.document}")
        # Prefer an exact anchor or title over a unique partial title.
        needle = args.section.casefold()
        matches = [s for s in choices if needle == s.slug]
        if not matches:
            matches = [s for s in choices if needle == s.title.casefold()]
        if not matches:
            matches = [s for s in choices if needle in s.title.casefold()]
        if len(matches) != 1:
            raise ValueError("select a unique section: " + ", ".join(s.slug for s in (matches or choices)))
        section = matches[0]
        first = (args.start_line or section.start) - section.start
        if first < 0 or first >= len(section.lines):
            raise ValueError("--start-line is outside this section")
        hit = bounded(section, first, [], args.max_bytes, output_format)
        if hit is None:
            raise ValueError("budget cannot fit the next source line and its provenance; raise --max-bytes")
        return [hit]

    results: list[dict] = []
    terms = words(args.query)
    for i in index.search(args.query)[: args.limit]:
        section = index.sections[i]
        # Keep the best hits diverse, and start at the strongest matching line within a large section.
        share = max(args.max_bytes // args.limit, 1600)
        budget = min(args.max_bytes, size(results, output_format) + share)
        hit = bounded(section, 0, results, budget, output_format)
        if hit is None or hit["next_line"] is not None:
            first = max(range(len(section.lines)), key=lambda n: len(words(section.lines[n]) & terms))
            hit = bounded(section, first, results, budget, output_format)
        if hit is not None:
            results.append(hit)
    return results


def run(args: argparse.Namespace) -> int:
    try:
        root = getattr(args, "root", None) or ROOT
        results = lookup(args, Index(root))
    except (OSError, ValueError) as exc:
        print(f"knowledge: {exc}", file=sys.stderr)
        return 2
    if not results:
        print("knowledge: no matching evidence within the output budget", file=sys.stderr)
        return 1
    output = render(results, args.format) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(output.encode("utf-8"))
    else:
        sys.stdout.write(output)
    return 0
