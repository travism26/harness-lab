"""The Impact backtest: one row per merged pull request, with the Impact level `classify` gives its
changed paths and one outcome label (reverted, followup_fix or none), then a short summary.

Definitions are in docs/factory/README.md, "Impact backtest". Standard library and `gh` only; no
model call, and nothing is posted.

  uv run python -m factory.impact_backtest --repo travism26/harness-lab
  uv run python -m factory.impact_backtest --fixtures tests/factory/fixtures/impact-backtest/known

A fixtures directory holds `prs.json` (a list of objects with number, title, body, state,
created_at, merged_at and files; state is merged, open or closed) and `main-subjects.json` (a list
of commit subjects on main).
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from factory.github import GitHub, GitHubError, author
from factory.impact import RULES_FILE, classify, load_rules
from factory.record import TOKEN_RE

FOLLOWUP_DAYS = 14
MIN_BAD_OUTCOMES = 5
LEVELS = ("high", "medium", "low")
FIX_WORD = re.compile(r"\b(?:fix|fixes|fixed|fixing)\b", re.IGNORECASE)
PR_LIMIT = "500"


class BacktestError(RuntimeError):
    pass


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    body: str
    created_at: datetime
    merged_at: datetime | None
    merged_text: str | None
    open: bool
    paths: tuple[str, ...]
    head_ref: str = ""
    author: str = ""
    factory: bool = False


def _when(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


def _pr(item: dict, state: str, paths: list[str]) -> PullRequest:
    merged = item.get("merged_at")
    return PullRequest(
        number=int(item["number"]),
        title=item.get("title") or "",
        body=item.get("body") or "",
        created_at=_when(item["created_at"]),
        merged_at=_when(merged) if merged else None,
        merged_text=merged or None,
        open=state == "open",
        paths=tuple(paths),
        head_ref=item.get("head_ref") or "",
        author=item.get("author") or "",
        factory=bool(item.get("factory", False)),
    )


def read_fixtures(directory: Path) -> tuple[list[PullRequest], list[str]]:
    if not directory.is_dir():
        raise BacktestError(f"{directory} is not a directory")
    texts = {}
    for name in ("prs.json", "main-subjects.json"):
        path = directory / name
        if not path.is_file():
            raise BacktestError(f"{path} is missing")
        text = path.read_text()
        if TOKEN_RE.search(text):
            raise BacktestError(
                f"{path} holds a token-shaped string; fixtures must not"
            )
        texts[name] = text
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        if TOKEN_RE.search(path.read_text()):
            raise BacktestError(
                f"{path} holds a token-shaped string; fixtures must not"
            )
    try:
        items = json.loads(texts["prs.json"])
        subjects = json.loads(texts["main-subjects.json"])
        prs = []
        for item in items:
            state = item["state"]
            if state not in ("merged", "open", "closed"):
                raise BacktestError(
                    f"pull request {item['number']} has state {state!r}"
                )
            if state == "closed":
                continue
            if state == "merged" and not item.get("merged_at"):
                raise BacktestError(
                    f"pull request {item['number']} is merged with no time"
                )
            prs.append(_pr(item, state, [str(p) for p in item["files"]]))
        if not isinstance(subjects, list):
            raise BacktestError("main-subjects.json is not a list")
        return prs, [str(s) for s in subjects]
    except (KeyError, TypeError, AttributeError) as e:
        raise BacktestError(f"a fixture has the wrong shape: {e!r}")


def _live_list(gh: GitHub, repo: str, state: str) -> list[dict]:
    out = gh._gh(
        [
            "pr",
            "list",
            "-R",
            repo,
            "--state",
            state,
            "--limit",
            PR_LIMIT,
            "--json",
            "number,title,body,createdAt,mergedAt,headRefName,author",
        ]
    )
    return json.loads(out)


def read_live(repo: str) -> tuple[list[PullRequest], list[str]]:
    gh = GitHub()
    prs = []
    for state in ("merged", "open"):
        for item in _live_list(gh, repo, state):
            item = {
                **item,
                "created_at": item.get("createdAt"),
                "merged_at": item.get("mergedAt"),
                "head_ref": item.get("headRefName"),
                "author": author(item),
            }
            merged = bool(item["merged_at"])
            if not merged and state != "open":
                continue
            prs.append(
                _pr(
                    item,
                    "merged" if merged else "open",
                    gh.pull_files(repo, item["number"]),
                )
            )
    return prs, gh.main_subjects(repo)


def _names(text: str, number: int) -> bool:
    return re.search(rf"#{number}(?!\d)", text) is not None


def is_reverted(row: PullRequest, subjects: list[str]) -> bool:
    return any(s.startswith("Revert") and _names(s, row.number) for s in subjects)


def is_followup(row: PullRequest, other: PullRequest) -> bool:
    assert row.merged_at is not None
    if other.number == row.number:
        return False
    if not (
        row.merged_at < other.created_at <= row.merged_at + timedelta(FOLLOWUP_DAYS)
    ):
        return False
    if not set(row.paths) & set(other.paths):
        return False
    return bool(
        FIX_WORD.search(other.title)
        or _names(other.title, row.number)
        or _names(other.body, row.number)
    )


def label(row: PullRequest, prs: list[PullRequest], subjects: list[str]) -> str:
    if is_reverted(row, subjects):
        return "reverted"
    if any(is_followup(row, other) for other in prs):
        return "followup_fix"
    return "none"


def render(prs: list[PullRequest], subjects: list[str]) -> str:
    rules = load_rules(RULES_FILE.read_text(encoding="utf-8"))
    rows = sorted(
        (p for p in prs if p.merged_at is not None),
        key=lambda p: (p.merged_at, p.number),
    )
    lines = ["| PR | Merged | Impact | Outcome |", "|---|---|---|---|"]
    bad: list[str] = []
    for row in rows:
        level = classify(list(row.paths), rules).level
        outcome = label(row, prs, subjects)
        if outcome != "none":
            bad.append(level)
        lines.append(f"| #{row.number} | {row.merged_text} | {level} | {outcome} |")
    lines += ["", f"Bad outcomes: {len(bad)}."]
    if len(bad) >= MIN_BAD_OUTCOMES:
        shares = ", ".join(
            f"{lv} {bad.count(lv)}/{len(bad)} ({round(100 * bad.count(lv) / len(bad))}%)"
            for lv in LEVELS
        )
        lines.append(f"Of those: {shares}.")
    else:
        lines.append(f"Sample too small (minimum {MIN_BAD_OUTCOMES}).")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--repo", help="read live through gh, for example OWNER/NAME")
    group.add_argument("--fixtures", help="read a fixtures directory instead of GitHub")
    args = parser.parse_args(argv)
    try:
        if args.fixtures:
            prs, subjects = read_fixtures(Path(args.fixtures))
        else:
            prs, subjects = read_live(args.repo)
        report = render(prs, subjects)
    except (BacktestError, GitHubError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
