"""Print an Impact block for a list of changed paths: sensitive areas and spread.

Run `uv run python -m factory.impact --paths <file>` from the repo root. The file holds one
relative path per line. The module reads no git state, makes no model or network call, and exits 0
for every level once both the paths file and `factory/impact_paths.json` were read.

Level table, first row that applies:

- high: at least one counted path matches a rule in `factory/impact_paths.json`.
- medium: no finding, and a counted path is shared or the top-level folder count is 3 or more.
- low: everything else.

The file count does not change the level. A path is shared when it equals `pyproject.toml` or
`uv.lock`, or starts with `factory/` or `.github/`.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SHARED_PREFIXES = ("factory/", ".github/")
SHARED_FILES = ("pyproject.toml", "uv.lock")
FOLDER_THRESHOLD = 3
RULES_FILE = Path(__file__).with_name("impact_paths.json")


class RulesError(ValueError):
    """The rules JSON breaks the contract."""


@dataclass(frozen=True)
class Rule:
    pattern: str
    reason: str


@dataclass(frozen=True)
class Finding:
    path: str
    reason: str


@dataclass(frozen=True)
class Impact:
    level: str
    files: int
    folders: int
    shared: bool
    findings: tuple[Finding, ...]


def _segments_ok(path: str) -> list[str] | None:
    if not path or path.startswith("/"):
        return None
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    return parts


def load_rules(text: str) -> tuple[Rule, ...]:
    """Parse the rules JSON. Raises ValueError for anything the contract rejects."""
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("patterns"), list):
        raise RulesError("rules must be an object with a patterns list")
    rules: list[Rule] = []
    seen: set[str] = set()
    for row in data["patterns"]:
        if not isinstance(row, dict):
            raise RulesError("each pattern row must be an object")
        pattern = row.get("pattern")
        reason = row.get("reason")
        if not isinstance(pattern, str) or not isinstance(reason, str):
            raise RulesError("each row needs a string pattern and a string reason")
        if not reason.strip():
            raise RulesError(f"blank reason for pattern {pattern!r}")
        if pattern in seen:
            raise RulesError(f"duplicate pattern {pattern!r}")
        if _segments_ok(pattern) is None:
            raise RulesError(f"bad pattern {pattern!r}")
        seen.add(pattern)
        rules.append(Rule(pattern, reason))
    return tuple(rules)


def _normalize(line: str) -> str | None:
    path = line.strip().replace("\\", "/")
    path = path.removeprefix("./").rstrip("/")
    return path if _segments_ok(path) is not None else None


def _segment_matches(pattern: str, segment: str) -> bool:
    regex = ".*".join(re.escape(piece) for piece in pattern.split("*"))
    return re.fullmatch(regex, segment, re.DOTALL) is not None


def _match(pattern: list[str], path: list[str]) -> bool:
    if not pattern:
        return not path
    head, rest = pattern[0], pattern[1:]
    if head == "**":
        return any(_match(rest, path[i:]) for i in range(len(path) + 1))
    if not path:
        return False
    return _segment_matches(head, path[0]) and _match(rest, path[1:])


def _is_shared(path: str) -> bool:
    return path in SHARED_FILES or path.startswith(SHARED_PREFIXES)


def classify(paths: list[str], rules: tuple[Rule, ...]) -> Impact:
    """Count the paths, find sensitive ones, and set the level."""
    counted: list[str] = []
    seen: set[str] = set()
    for line in paths:
        path = _normalize(line)
        if path is not None and path not in seen:
            seen.add(path)
            counted.append(path)
    folders = {path.split("/")[0] for path in counted if "/" in path}
    findings: list[Finding] = []
    for path in counted:
        for rule in rules:
            if _match(rule.pattern.split("/"), path.split("/")):
                findings.append(Finding(path, rule.reason))
                break
    shared = any(_is_shared(path) for path in counted)
    if findings:
        level = "high"
    elif shared or len(folders) >= FOLDER_THRESHOLD:
        level = "medium"
    else:
        level = "low"
    return Impact(level, len(counted), len(folders), shared, tuple(findings))


def format_report(result: Impact) -> str:
    lines = [
        "## Impact",
        "",
        f"**Level:** {result.level}",
        f"**Files:** {result.files}",
        f"**Folders:** {result.folders}",
        f"**Shared:** {'yes' if result.shared else 'no'}",
        "",
    ]
    if result.findings:
        lines.append("**Sensitive:**")
        lines.extend(f"- {f.path}: {f.reason}" for f in result.findings)
    else:
        lines.append("**Sensitive:** none")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="factory.impact", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--paths", required=True, type=Path, help="file of changed paths, one per line"
    )
    args = parser.parse_args(argv)
    try:
        paths_text = args.paths.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read paths file {args.paths}: {exc}", file=sys.stderr)
        return 1
    try:
        rules = load_rules(RULES_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"cannot load rules {RULES_FILE}: {exc}", file=sys.stderr)
        return 1
    print(format_report(classify(paths_text.splitlines(), rules)), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
