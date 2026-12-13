"""Parse the one table in sources.md and report its bad rows."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

HEADER = ("Source", "URL", "Retrieved", "Kind", "Read")
KINDS = ("said", "skill", "doc", "lab")
READS = ("full", "part", "loaded")

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SEPARATOR_CELL = re.compile(r":?-+:?")


@dataclass(frozen=True)
class Source:
    line: int
    cells: tuple[str, ...]

    @property
    def url(self) -> str:
        return self.cells[1] if len(self.cells) > 1 else ""

    @property
    def read(self) -> str:
        return self.cells[4] if len(self.cells) > 4 else ""


@dataclass(frozen=True)
class SourceProblem:
    line: int
    message: str


@dataclass(frozen=True)
class SourceTable:
    sources: tuple[Source, ...]
    problems: tuple[SourceProblem, ...]


def _split_cells(text: str) -> tuple[str, ...]:
    body = text.strip()
    body = body.removeprefix("|").removesuffix("|")
    return tuple(cell.strip() for cell in body.split("|"))


def _is_separator(cells: tuple[str, ...]) -> bool:
    return all(_SEPARATOR_CELL.fullmatch(cell) for cell in cells)


def _is_real_date(value: str) -> bool:
    if not _DATE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _row_problems(source: Source) -> tuple[str, ...]:
    if len(source.cells) != len(HEADER):
        return (f"row has {len(source.cells)} cells, expected {len(HEADER)}",)
    _, url, retrieved, kind, read = source.cells
    problems: list[str] = []
    if not url.startswith("https://") or len(url) == len("https://") or " " in url:
        problems.append(f"URL is not an https URL: {url!r}")
    if not _is_real_date(retrieved):
        problems.append(f"Retrieved is not a real YYYY-MM-DD date: {retrieved!r}")
    if kind not in KINDS:
        problems.append(f"Kind must be one of {', '.join(KINDS)}: {kind!r}")
    if read not in READS:
        problems.append(f"Read must be one of {', '.join(READS)}: {read!r}")
    return tuple(problems)


def parse_sources(lines: Iterable[tuple[int, str]]) -> SourceTable:
    """Parse numbered lines. A row bad in one cell still lists its URL."""
    rows = [
        (number, _split_cells(text))
        for number, text in lines
        if text.lstrip().startswith("|")
    ]
    problems: list[SourceProblem] = []
    if not rows:
        problems.append(SourceProblem(1, "no table with the header " + _header_text()))
        return SourceTable((), tuple(problems))
    first_number, first_cells = rows[0]
    if first_cells == HEADER:
        rows = rows[1:]
        if rows and _is_separator(rows[0][1]):
            rows = rows[1:]
    elif len(rows) > 1 and _is_separator(rows[1][1]):
        problems.append(SourceProblem(first_number, "header must be " + _header_text()))
        rows = rows[2:]
    else:
        problems.append(SourceProblem(first_number, "missing header " + _header_text()))
    sources = tuple(Source(number, cells) for number, cells in rows)
    seen: set[str] = set()
    for source in sources:
        problems.extend(SourceProblem(source.line, m) for m in _row_problems(source))
        if source.url and source.url in seen:
            problems.append(SourceProblem(source.line, f"URL repeats: {source.url}"))
        seen.add(source.url)
    return SourceTable(sources, tuple(problems))


def _header_text() -> str:
    return "| " + " | ".join(HEADER) + " |"
