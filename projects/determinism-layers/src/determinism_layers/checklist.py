"""Check the ranked checklist: its table shape, values, order and ranks."""

import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from determinism_layers.guide import CHECKLIST, LAYER_STEMS, Finding, GuideError

HEADER = (
    "Rank",
    "Layer",
    "Step",
    "Effort",
    "Impact",
    "First action",
    "Signal",
    "Why this rank",
)
EFFORT = {"S": 1, "M": 2, "L": 3}
IMPACT = {"low": 1, "medium": 2, "high": 3}
_SEPARATOR = re.compile(r"^\s*\|?(\s*:?-+:?\s*\|)+\s*$")
_LAYER_LINK = re.compile(r"^\[(\d+)\]\(layers/(\d\d-[a-z-]+)\.md\)$")


@dataclass(frozen=True)
class Row:
    line: int
    cells: tuple[str, ...]


@dataclass(frozen=True)
class ChecklistReport:
    findings: tuple[Finding, ...]
    rows: int


def _split(text: str) -> tuple[str, ...]:
    body = text.strip()
    body = body.removeprefix("|").removesuffix("|")
    return tuple(cell.strip() for cell in body.split("|"))


def _finding(line: int, rule: str, message: str) -> Finding:
    return Finding(CHECKLIST, line, rule, message)


def _layer_number(cell: str) -> int | None:
    match = _LAYER_LINK.match(cell)
    if match is None or match.group(2) not in LAYER_STEMS:
        return None
    number = LAYER_STEMS.index(match.group(2)) + 1
    return number if int(match.group(1)) == number else None


def score(row: Row) -> Fraction:
    return Fraction(IMPACT[row.cells[4]], EFFORT[row.cells[3]])


def sort_key(row: Row) -> tuple[Fraction, int, str]:
    layer = _layer_number(row.cells[1]) or 0
    return (-score(row), layer, row.cells[2].lower())


def _table_rows(lines: list[str]) -> tuple[int, list[Row]] | None:
    """Return the header's line number and the rows under it, if there is a table."""
    in_fence = False
    start = None
    for number, text in enumerate(lines, 1):
        if text.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        elif not in_fence and text.lstrip().startswith("|"):
            start = number
            break
    if start is None:
        return None
    rows: list[Row] = []
    for number in range(start + 2, len(lines) + 1):
        text = lines[number - 1]
        if not text.lstrip().startswith("|"):
            break
        rows.append(Row(number, _split(text)))
    return start, rows


def check_checklist(root: Path) -> ChecklistReport:
    path = root / CHECKLIST
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise GuideError(f"cannot read {CHECKLIST}: {error}") from error
    lines = text.splitlines()
    found = _table_rows(lines)
    if found is None:
        if all(not line.strip() or line.startswith("#") for line in lines):
            return ChecklistReport((), 0)
        message = "no checklist table found"
        return ChecklistReport((_finding(1, "checklist-header", message),), 0)
    start, rows = found
    separator = lines[start] if start < len(lines) else ""
    if _split(lines[start - 1]) != HEADER or not _SEPARATOR.match(separator):
        message = "header must be | " + " | ".join(HEADER) + " | with a separator row"
        return ChecklistReport((_finding(start, "checklist-header", message),), 0)

    findings: list[Finding] = []
    sortable: list[Row] = []
    for row in rows:
        problems = _row_problems(row)
        findings.extend(problems)
        if not problems:
            sortable.append(row)
    if not findings:
        findings.extend(_order_and_rank(rows, sortable))
    return ChecklistReport(tuple(findings), len(rows))


def _row_problems(row: Row) -> list[Finding]:
    cells = row.cells
    if len(cells) != len(HEADER):
        message = f"row has {len(cells)} cells, expected {len(HEADER)}"
        return [_finding(row.line, "checklist-field", message)]
    out = [
        _finding(row.line, "checklist-field", f"empty cell: {name}")
        for name, cell in zip(HEADER, cells, strict=True)
        if not cell
    ]
    if out:
        return out
    if not cells[0].isdecimal():
        out.append(_finding(row.line, "checklist-field", "Rank is not a number"))
    if _layer_number(cells[1]) is None:
        message = "Layer must be a link like [3](layers/03-testing.md)"
        out.append(_finding(row.line, "checklist-field", message))
    if cells[3] not in EFFORT:
        message = f"Effort must be S, M or L, not {cells[3]!r}"
        out.append(_finding(row.line, "checklist-value", message))
    if cells[4] not in IMPACT:
        message = f"Impact must be low, medium or high, not {cells[4]!r}"
        out.append(_finding(row.line, "checklist-value", message))
    return out


def _order_and_rank(rows: list[Row], sortable: list[Row]) -> list[Finding]:
    findings: list[Finding] = []
    expected = sorted(sortable, key=sort_key)
    for actual, wanted in zip(sortable, expected, strict=True):
        if actual is not wanted:
            message = (
                f"out of order: expected {wanted.cells[2]!r} here, "
                f"found {actual.cells[2]!r}"
            )
            findings.append(_finding(actual.line, "checklist-order", message))
            break
    if findings:
        return findings
    for position, row in enumerate(rows, 1):
        if int(row.cells[0]) != position:
            message = f"rank is {row.cells[0]}, expected {position}"
            findings.append(_finding(row.line, "checklist-rank", message))
    return findings
