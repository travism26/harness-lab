"""The shadow risk report: a model-judged risk grade for merged factory pull requests, beside the
model-free Impact level and the post-merge outcome from the Impact backtest. Report-only.

This slice reads a fixtures directory only; it makes no model call and runs no `gh`.

  uv run python -m factory.shadow_risk --fixtures tests/factory/fixtures/shadow-risk/known [--limit 30]

A fixtures directory holds the Impact backtest's `prs.json` and `main-subjects.json` (a pull
request may also carry `head_ref`, `author` and `"factory": true`), `judgements.json` (recorded
judge replies keyed by pull request number; each reply is a JSON object, or a string holding
one, with the five scores) and optional `diffs/<number>.diff`.

Rubric v1 scores five criteria 0 (low risk) to 2 (high risk). The Impact level is the model-free
one from `factory/impact.py`; the judge's `impact` criterion is a different thing, shown as `Imp`.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from factory import impact_backtest
from factory.impact import RULES_FILE, classify, load_rules
from factory.impact_backtest import BacktestError, PullRequest
from factory.record import TOKEN_RE
from factory.switch_rule import default_app_slug, is_factory_app

RUBRIC_VERSION = "v1"
CRITERIA = ("impact", "verification", "alignment", "error_detection", "rollback_cost")
GRADES = ("low", "medium", "high")
DEFAULT_LIMIT = 30
DEFAULT_MODEL = "haiku"
DEFAULT_REPO = "travism26/harness-lab"
FACTORY_BRANCH = "factory/issue-"
OUTCOMES = ("reverted", "followup_fix", "none", "unknown")

RUBRIC = {
    "impact": "0 isolated, docs or tests; 1 a single module or local behaviour; "
    "2 shared factory, workflow or security code, or a broad blast radius",
    "verification": "0 automated tests and checks directly prove the change; "
    "1 partial coverage or indirect checks; 2 no tests or an unverified runtime path",
    "alignment": "0 tightly scoped to the stated title or Ticket; 1 minor incidental edits; "
    "2 scope drift or unrelated changes",
    "error_detection": "0 failures surface loudly and immediately; 1 delayed or manual "
    "detection; 2 silent failure or data corruption risk",
    "rollback_cost": "0 trivial revert (two-way door); 1 a revert needs cleanup or a "
    "follow-up; 2 one-way or hard to reverse",
}


class ShadowRiskError(RuntimeError):
    pass


@dataclass(frozen=True)
class Row:
    number: int
    merged: str
    impact: str
    outcome: str
    scores: tuple[int, ...]
    grade: str


def validate_scores(reply: object, number: int) -> tuple[int, ...]:
    if isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except ValueError as e:
            raise ShadowRiskError(f"judge reply for #{number} is not JSON: {e}")
    if not isinstance(reply, dict):
        raise ShadowRiskError(f"judge reply for #{number} is not a JSON object")
    scores = []
    for name in CRITERIA:
        if name not in reply:
            raise ShadowRiskError(f"judge reply for #{number} has no {name!r} score")
        score = reply[name]
        if type(score) is not int or not 0 <= score <= 2:
            raise ShadowRiskError(
                f"judge reply for #{number} has an invalid {name!r} score: {score!r}"
            )
        scores.append(score)
    return tuple(scores)


def grade(scores: tuple[int, ...]) -> str:
    if 2 in scores or sum(scores) >= 6:
        return "high"
    return "medium" if sum(scores) >= 3 else "low"


def is_factory_pr(pr: PullRequest, repo: str) -> bool:
    return (
        pr.factory
        or pr.head_ref.startswith(FACTORY_BRANCH)
        or is_factory_app(pr.author, default_app_slug(repo))
    )


def select(prs: list[PullRequest], repo: str, limit: int) -> list[PullRequest]:
    merged = [p for p in prs if p.merged_at is not None and is_factory_pr(p, repo)]
    merged.sort(key=lambda p: (p.merged_at, p.number))
    return merged[-limit:] if limit > 0 else []


def _read_json(path: Path) -> object:
    if not path.is_file():
        raise ShadowRiskError(f"{path} is missing")
    text = path.read_text()
    if TOKEN_RE.search(text):
        raise ShadowRiskError(f"{path} holds a token-shaped string; fixtures must not")
    try:
        return json.loads(text)
    except ValueError as e:
        raise ShadowRiskError(f"{path} is not JSON: {e}")


def read_fixtures(
    directory: Path,
) -> tuple[list[PullRequest], list[str], dict[str, object]]:
    prs, subjects = impact_backtest.read_fixtures(directory)
    judgements = _read_json(directory / "judgements.json")
    if not isinstance(judgements, dict):
        raise ShadowRiskError("judgements.json is not an object keyed by PR number")
    return prs, subjects, judgements


def build_rows(
    prs: list[PullRequest],
    subjects: list[str],
    judgements: dict[str, object],
    repo: str,
    limit: int,
) -> list[Row]:
    rules = load_rules(RULES_FILE.read_text(encoding="utf-8"))
    rows = []
    for pr in select(prs, repo, limit):
        if str(pr.number) not in judgements:
            raise ShadowRiskError(f"judgements.json has no reply for #{pr.number}")
        scores = validate_scores(judgements[str(pr.number)], pr.number)
        outcome = impact_backtest.label(pr, prs, subjects) or "unknown"
        rows.append(
            Row(
                pr.number,
                pr.merged_text or "",
                classify(list(pr.paths), rules).level,
                outcome,
                scores,
                grade(scores),
            )
        )
    return rows


def _counts(rows: list[Row], key: str, value: str) -> list[int]:
    chosen = [r for r in rows if getattr(r, key) == value]
    n = {o: sum(r.outcome == o for r in chosen) for o in OUTCOMES}
    return [
        len(chosen),
        n["reverted"],
        n["followup_fix"],
        n["reverted"] + n["followup_fix"],
        n["none"],
        n["unknown"],
    ]


def render_report(rows: list[Row], model: str, limit: int) -> str:
    lines = [
        "| PR | Merged | Impact | Outcome | Imp | Ver | Aln | Err | Rlb | Grade |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        s = " | ".join(str(x) for x in r.scores)
        lines.append(
            f"| #{r.number} | {r.merged} | {r.impact} | {r.outcome} | {s} | {r.grade} |"
        )
    names = ("total", "reverted", "followup_fix", "bad", "none", "unknown")
    columns = [f"Shadow {n}" for n in names] + [f"Impact {n}" for n in names]
    lines += [
        "",
        "## Summary",
        "",
        f"| Level | {' | '.join(columns)} |",
        f"|{'---|' * (len(columns) + 1)}",
    ]
    bad = {}
    for level in GRADES:
        shadow = _counts(rows, "grade", level)
        imp = _counts(rows, "impact", level)
        bad[level] = (shadow[3], shadow[0], imp[3], imp[0])
        lines.append(
            f"| {level} | {' | '.join(map(str, shadow))} | {' | '.join(map(str, imp))} |"
        )
    sb, st, ib, it = bad["low"]
    lines += [
        "",
        (
            f"Low comparison: bad outcomes among low shadow grades {sb}/{st}; "
            f"among low Impact levels {ib}/{it}."
        ),
        "",
        (
            f"Usage: {len(rows)} PRs, model {model}, limit {limit}, input_tokens 0, "
            "output_tokens 0, cache_creation_input_tokens 0, cache_read_input_tokens 0, "
            "cost_usd 0.0000."
        ),
        "",
        f"## Rubric {RUBRIC_VERSION}",
        "",
        (
            "Each criterion scores 0 (low risk), 1 (moderate risk) or 2 (high risk). "
            "`Imp` is the judge's `impact` criterion, not the Impact level."
        ),
        "",
    ]
    lines += [f"- {name}: {text}" for name, text in RUBRIC.items()]
    lines += [
        "",
        (
            "Grade: high when any criterion is 2 or the sum is at least 6; medium when no "
            "criterion is 2 and the sum is 3 to 5; low when no criterion is 2 and the sum is "
            "at most 2."
        ),
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fixtures", required=True, help="a fixtures directory")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--repo", default=DEFAULT_REPO, help="OWNER/NAME, for the App slug"
    )
    args = parser.parse_args(argv)
    try:
        prs, subjects, judgements = read_fixtures(Path(args.fixtures))
        rows = build_rows(prs, subjects, judgements, args.repo, args.limit)
        report = render_report(rows, args.model, args.limit)
    except (ShadowRiskError, BacktestError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
