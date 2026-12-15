"""A read-only factory dashboard: one HTML page and the JSON behind it.

Weekly stage metrics against a baseline, plus the stage that regressed furthest
this week. Definitions are in docs/factory/README.md, "Factory dashboard".
Standard library and `gh` only; no model call, and nothing is posted.

  uv run python -m factory.dashboard --repo travism26/harness-lab --as-of 2026-12-10 --out factory-dashboard.html
  uv run python -m factory.dashboard --fixtures tests/factory/fixtures/dashboard --as-of 2026-12-10 --backfill tests/factory/fixtures/dashboard/backfill.jsonl --out /tmp/factory-dashboard.html

`--out` is the HTML file. The JSON of the computed values is the same path with
a `.json` suffix. `--as-of` is the clock: week boundaries and stuck age use that
date and nothing else.

The pieces are factory/dashboard_load.py (GitHub and fixtures),
factory/dashboard_time.py (weeks and durations), factory/dashboard_stage.py
(the worst-stage rule), factory/dashboard_rows.py (weekly tables),
factory/dashboard_report.py (the computed values), and factory/dashboard_page.py
(HTML and JSON).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any

from factory import impact_backtest, metrics, signals
from factory.dashboard_load import (
    Bundle,
    DashboardError,
    _bundle_from_fixture,
    _bundle_from_live,
    _load_records,
    _outcomes_from_fixtures,
    _signals,
    load_views,
)
from factory.dashboard_page import write_report
from factory.dashboard_report import build_report
from factory.dashboard_stage import (
    RULE,
    StageSample,
    choose_worst,
    format_week_span,
    queue_wait_seconds,
    stage_score,
)
from factory.github import GitHub, GitHubError
from factory.record import BACKFILL_FILE
from factory.switch_rule import default_app_slug

__all__ = [
    "RULE",
    "StageSample",
    "choose_worst",
    "format_week_span",
    "impact_backtest",
    "metrics",
    "queue_wait_seconds",
    "stage_score",
]


def _as_of_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be YYYY-MM-DD") from None


def _stuck_days(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _assemble(
    *,
    repo: str | None,
    fixtures: Path | None,
    backfill: Path | None,
    app_slug: str,
    as_of: date,
    stuck_days: int,
    gh: GitHub | None = None,
) -> dict[str, Any]:
    if fixtures is not None:
        comments = metrics.read_fixtures(fixtures)
        records, claimed = _load_records(comments, backfill, app_slug, as_of)
        prs, subjects = _outcomes_from_fixtures(fixtures)
        signal_issues = _signals(fixtures)

        def bundle_for(ticket: metrics.Ticket) -> Bundle:
            return _bundle_from_fixture(fixtures, ticket.issue)

        views = load_views(
            comments=comments,
            records=records,
            claimed=claimed,
            app_slug=app_slug,
            subjects=subjects,
            as_of=as_of,
            bundle_for=bundle_for,
        )
    else:
        assert repo is not None
        github = gh or GitHub()
        comments = github.repo_comments(repo)
        records, claimed = _load_records(comments, backfill, app_slug, as_of)
        prs, subjects = impact_backtest.read_live(repo)
        signal_issues = github.signal_issues(repo, signals.LABEL)

        def bundle_for(ticket: metrics.Ticket) -> Bundle:
            return _bundle_from_live(github, repo, ticket)

        views = load_views(
            comments=comments,
            records=records,
            claimed=claimed,
            app_slug=app_slug,
            subjects=subjects,
            as_of=as_of,
            bundle_for=bundle_for,
        )
    return build_report(
        views, prs, subjects, signal_issues, app_slug, as_of, stuck_days
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--repo", help="read live through gh, for example travism26/harness-lab"
    )
    group.add_argument("--fixtures", help="read a fixtures directory instead of GitHub")
    parser.add_argument(
        "--as-of", required=True, type=_as_of_date, help="YYYY-MM-DD, the clock"
    )
    parser.add_argument(
        "--out", required=True, help="the HTML file; JSON is written beside it"
    )
    parser.add_argument(
        "--stuck-days",
        type=_stuck_days,
        default=3,
        help="list an open issue or PR stuck in one stage longer than this many days",
    )
    parser.add_argument(
        "--app-slug", default=None, help="default OWNER-factory, from --repo"
    )
    parser.add_argument(
        "--backfill",
        help=f"a backfill JSONL file; live runs read {BACKFILL_FILE} if it exists",
    )
    args = parser.parse_args(argv)
    app_slug = args.app_slug or default_app_slug(args.repo or metrics.FIXTURES_REPO)
    try:
        if args.fixtures:
            backfill = Path(args.backfill) if args.backfill else None
            report = _assemble(
                repo=None,
                fixtures=Path(args.fixtures),
                backfill=backfill,
                app_slug=app_slug,
                as_of=args.as_of,
                stuck_days=args.stuck_days,
            )
        else:
            default = BACKFILL_FILE if BACKFILL_FILE.is_file() else None
            backfill = Path(args.backfill) if args.backfill else default
            report = _assemble(
                repo=args.repo,
                fixtures=None,
                backfill=backfill,
                app_slug=app_slug,
                as_of=args.as_of,
                stuck_days=args.stuck_days,
            )
        json_path = write_report(Path(args.out), report)
    except (
        DashboardError,
        metrics.MetricsError,
        impact_backtest.BacktestError,
        GitHubError,
        OSError,
        ValueError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(report["worst"]["line"])
    print(f"wrote {args.out}")
    print(f"wrote {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
