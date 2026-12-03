"""Report weakened Python tests in a saved unified diff.

`uv run python -m factory.test_weakening --diff <file>` prints one `path:line kind: excerpt`
line per weakening, then `count: N`, and exits 0 once the file was read. It is report-only: it
reads the diff text and nothing else, with no git, network, environment or model.

Kinds: `removed-assert` (old line), `loosened-assert` (new line), `added-skip`, `added-xfail`,
`deleted-test` (old line of the def) and `removed-raises` (old line). Only Python test paths are
read: a basename `test_*.py` or `*_test.py`, or a `tests` path segment. A file the diff creates
contributes nothing.

Within a hunk, a change group is a maximal run of removed and added lines. Removed asserts pair
with added asserts in order; a pair on the loosening table is `loosened-assert`, any other pair
is silent, and an unpaired removed assert is `removed-assert`.
"""

import argparse
import fnmatch
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

EXCERPT_MAX = 200
DEV_NULL = "/dev/null"

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ASSERT = re.compile(r"^assert(\s|\()")
_DEF = re.compile(r"^(?:async\s+)?def\s+(\w+)\b")
_SKIP = re.compile(r"pytest\.mark\.skip(?:if)?\b|pytest\.skip\(")
_XFAIL = re.compile(r"pytest\.mark\.xfail\b|pytest\.xfail\(")
_RAISES = "pytest.raises("
_COMPARE = re.compile(r"\s(?:not in|in|is not|is)\s|==|!=|>=|<=|>|<")
_BRACE_RENAME = re.compile(r"\{[^{}]*? => ([^{}]*)\}")
_LOOSER_ORDERED = frozenset({">=", "<=", ">", "<"})


@dataclass(frozen=True)
class Weakening:
    """One weakened test: where it is, what kind, and the stripped line text."""

    path: str
    line: int
    kind: str
    excerpt: str


@dataclass
class _Line:
    kind: str
    text: str
    old: int
    new: int
    index: int


@dataclass
class _Section:
    old_path: str | None = None
    new_path: str | None = None
    header_seen: bool = False
    skipped: bool = False
    hunks: list[list[_Line]] = field(default_factory=list)

    def path(self) -> str | None:
        if self.new_path is not None and self.new_path != DEV_NULL:
            return self.new_path
        if self.old_path is not None and self.old_path != DEV_NULL:
            return self.old_path
        return None

    def is_new_file(self) -> bool:
        return self.old_path == DEV_NULL


def _clean_path(raw: str) -> str:
    raw = raw.split("\t", 1)[0].strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        raw = raw[1:-1]
    if raw == DEV_NULL:
        return raw
    raw = _BRACE_RENAME.sub(lambda m: m.group(1), raw)
    if "=>" in raw:
        raw = raw.split("=>")[-1].strip()
    if raw.startswith(("a/", "b/")):
        raw = raw[2:]
    return raw


def _read_hunk(
    lines: Sequence[str], start: int, match: re.Match[str]
) -> tuple[list[_Line], int]:
    old = int(match.group(1))
    old_left = int(match.group(2)) if match.group(2) is not None else 1
    new = int(match.group(3))
    new_left = int(match.group(4)) if match.group(4) is not None else 1
    body: list[_Line] = []
    i = start + 1
    while i < len(lines) and (old_left > 0 or new_left > 0):
        text = lines[i]
        if text.startswith("\\"):
            i += 1
            continue
        tag = text[:1]
        if tag in ("", " ") and old_left > 0 and new_left > 0:
            body.append(_Line(" ", text[1:], old, new, i))
            old += 1
            new += 1
            old_left -= 1
            new_left -= 1
        elif tag == "-" and old_left > 0:
            body.append(_Line("-", text[1:], old, new, i))
            old += 1
            old_left -= 1
        elif tag == "+" and new_left > 0:
            body.append(_Line("+", text[1:], old, new, i))
            new += 1
            new_left -= 1
        else:
            break
        i += 1
    return body, i


def _parse(diff: str) -> list[_Section]:
    lines = diff.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines = [line.rstrip("\r") for line in lines]
    sections: list[_Section] = []
    current: _Section | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            current = _Section()
            sections.append(current)
        elif line.startswith(("diff --cc ", "diff --combined ")):
            current = _Section(skipped=True)
            sections.append(current)
        elif current is not None and current.skipped:
            pass
        elif line.startswith(("Binary files ", "GIT binary patch")):
            if current is not None:
                current.skipped = True
        elif line.startswith("rename from ") and current is not None:
            current.old_path = _clean_path(line[len("rename from ") :])
        elif line.startswith("rename to ") and current is not None:
            current.new_path = _clean_path(line[len("rename to ") :])
        elif (
            line.startswith("--- ")
            and i + 1 < len(lines)
            and lines[i + 1].startswith("+++ ")
        ):
            if current is None or current.header_seen:
                current = _Section()
                sections.append(current)
            current.old_path = _clean_path(line[4:])
            current.new_path = _clean_path(lines[i + 1][4:])
            current.header_seen = True
            i += 1
        elif current is not None and (match := _HUNK.match(line)):
            body, i = _read_hunk(lines, i, match)
            current.hunks.append(body)
            continue
        i += 1
    return sections


def _in_scope(path: str) -> bool:
    if not path.endswith(".py"):
        return False
    pure = PurePosixPath(path)
    name = pure.name
    return (
        fnmatch.fnmatchcase(name, "test_*.py")
        or fnmatch.fnmatchcase(name, "*_test.py")
        or "tests" in pure.parts
    )


def _excerpt(text: str) -> str:
    return text.strip()[:EXCERPT_MAX]


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip())


def _mask(body: str) -> str:
    """`body` with every character inside brackets or a string replaced by NUL."""
    out: list[str] = []
    depth = 0
    quote = ""
    escaped = False
    for ch in body:
        if quote:
            out.append("\0")
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
            out.append("\0")
        elif ch in "([{":
            out.append(ch if depth == 0 else "\0")
            depth += 1
        elif ch in ")]}":
            depth = max(depth - 1, 0)
            out.append(ch if depth == 0 else "\0")
        else:
            out.append(ch if depth == 0 else "\0")
    return "".join(out)


def _assert_body(line: str) -> str:
    body = re.sub(r"\s+", " ", line.strip()[len("assert") :]).strip()
    comma = _mask(body).find(",")
    if comma != -1:
        body = body[:comma].strip()
    return body


def _comparison(body: str) -> tuple[str, str, str] | None:
    """`(left, op, right)` when the body has exactly one top-level comparison operator."""
    found = list(_COMPARE.finditer(_mask(body)))
    if len(found) != 1:
        return None
    hit = found[0]
    return body[: hit.start()].strip(), hit.group().strip(), body[hit.end() :].strip()


def _is_loosened(old_line: str, new_line: str) -> bool:
    old = _comparison(_assert_body(old_line))
    if old is None or old[1] != "==":
        return False
    left, _, right = old
    operands = {left, right}
    new_body = _assert_body(new_line)
    new = _comparison(new_body)
    if new is None:
        return new_body in operands
    new_left, op, new_right = new
    if op in _LOOSER_ORDERED:
        return (new_left, new_right) == (left, right)
    if op in ("in", "not in"):
        return {new_left, new_right} == operands and new_left != new_right
    if op in ("is", "is not"):
        return new_right == "None" and new_left in operands
    return False


def _deleted_spans(hunk: Sequence[_Line]) -> tuple[list[_Line], set[int]]:
    """The removed `def test_` lines of a hunk and the old line numbers inside their bodies."""
    old_side = [line for line in hunk if line.kind in (" ", "-")]
    defs: list[_Line] = []
    span: set[int] = set()
    for pos, line in enumerate(old_side):
        found = _DEF.match(line.text.strip())
        if line.kind != "-" or not found or not found.group(1).startswith("test_"):
            continue
        defs.append(line)
        base = _indent(line.text)
        for later in old_side[pos + 1 :]:
            stripped = later.text.strip()
            if not stripped or stripped.startswith("@"):
                continue
            if _indent(later.text) <= base:
                break
            span.add(later.old)
    return defs, span


def _groups(hunk: Sequence[_Line]) -> Iterable[tuple[list[_Line], list[_Line]]]:
    removed: list[_Line] = []
    added: list[_Line] = []
    for line in hunk:
        if line.kind == "-":
            removed.append(line)
        elif line.kind == "+":
            added.append(line)
        else:
            if removed or added:
                yield removed, added
            removed, added = [], []
    if removed or added:
        yield removed, added


def _is_assert(line: _Line) -> bool:
    return bool(_ASSERT.match(line.text.strip()))


def _is_raises(line: _Line) -> bool:
    text = line.text.strip()
    return not text.startswith("#") and _RAISES in text


def weakenings(diff: str) -> tuple[Weakening, ...]:
    """Every weakening in the unified diff `diff`, in appearance order."""
    sections = _parse(diff)
    added_defs = {
        found.group(1)
        for section in sections
        for hunk in section.hunks
        for line in hunk
        if line.kind == "+" and (found := _DEF.match(line.text.strip()))
    }
    records: list[tuple[int, Weakening]] = []
    for section in sections:
        path = section.path()
        if (
            section.skipped
            or section.is_new_file()
            or path is None
            or not _in_scope(path)
        ):
            continue
        for hunk in section.hunks:
            defs, span = _deleted_spans(hunk)
            for line in defs:
                found = _DEF.match(line.text.strip())
                if found and found.group(1) not in added_defs:
                    records.append(
                        (
                            line.index,
                            Weakening(
                                path, line.old, "deleted-test", _excerpt(line.text)
                            ),
                        )
                    )
            for removed, added in _groups(hunk):
                for line in added:
                    text = line.text.strip()
                    if text.startswith("#"):
                        continue
                    if _SKIP.search(text):
                        records.append(
                            (
                                line.index,
                                Weakening(path, line.new, "added-skip", _excerpt(text)),
                            )
                        )
                    elif _XFAIL.search(text):
                        records.append(
                            (
                                line.index,
                                Weakening(
                                    path, line.new, "added-xfail", _excerpt(text)
                                ),
                            )
                        )
                old_asserts = [line for line in removed if _is_assert(line)]
                new_asserts = [line for line in added if _is_assert(line)]
                for n, old_line in enumerate(old_asserts):
                    if n < len(new_asserts):
                        new_line = new_asserts[n]
                        if _is_loosened(old_line.text, new_line.text):
                            records.append(
                                (
                                    new_line.index,
                                    Weakening(
                                        path,
                                        new_line.new,
                                        "loosened-assert",
                                        _excerpt(new_line.text),
                                    ),
                                )
                            )
                    elif old_line.old not in span:
                        records.append(
                            (
                                old_line.index,
                                Weakening(
                                    path,
                                    old_line.old,
                                    "removed-assert",
                                    _excerpt(old_line.text),
                                ),
                            )
                        )
                old_raises = [line for line in removed if _is_raises(line)]
                new_raises = [line for line in added if _is_raises(line)]
                for line in old_raises[len(new_raises) :]:
                    if line.old not in span:
                        records.append(
                            (
                                line.index,
                                Weakening(
                                    path,
                                    line.old,
                                    "removed-raises",
                                    _excerpt(line.text),
                                ),
                            )
                        )
    records.sort(key=lambda pair: pair[0])
    return tuple(weakening for _, weakening in records)


def format_report(items: Iterable[Weakening]) -> str:
    """One `path:line kind: excerpt` line per item, then `count: N`."""
    rows = [f"{w.path}:{w.line} {w.kind}: {w.excerpt}" for w in items]
    rows.append(f"count: {len(rows)}")
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m factory.test_weakening",
        description="List weakened Python tests in a unified diff file (report only).",
    )
    parser.add_argument("--diff", required=True, help="path to a saved unified diff")
    args = parser.parse_args(argv)
    try:
        with open(args.diff, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        print(f"test_weakening: cannot read {args.diff}: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(format_report(weakenings(text)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
