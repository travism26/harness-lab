"""Read the dashboard's facts from GitHub or a fixtures directory.

The Ticket, Facts, Run records, and claim comments are factory/metrics.py.
This module adds the issue state, CI jobs, and as-of clipping those records
do not do.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

from factory import impact_backtest, metrics
from factory.dashboard_time import on_or_before, parse_time
from factory.github import GitHub
from factory.impact_backtest import PullRequest
from factory.switch_rule import is_factory_app
from factory.ticket import STARTED_PREFIX

_ISSUE_URL_RE = re.compile(r"/issues/(\d+)$")


class DashboardError(RuntimeError):
    pass


@dataclass
class Bundle:
    issue_events: list[dict] = field(default_factory=list)
    pr_events: list[dict] = field(default_factory=list)
    pr: dict = field(default_factory=dict)
    commits: list[dict] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)
    jobs_by_run: dict[int, list[dict]] = field(default_factory=dict)
    issue_state: str | None = None
    issue_closed_at: str | None = None


@dataclass
class TicketView:
    ticket: metrics.Ticket
    claim_at: datetime | None
    issue_events: list[dict]
    pr_events: list[dict]
    pr: dict
    jobs: list[dict]
    issue_state: str | None
    issue_closed_at: str | None
    failed_without_jobs: int


def _run_id(item: dict) -> int | None:
    value = item.get("id", item.get("run_id"))
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _bundle_from_fixture(directory: Path, issue: int) -> Bundle:
    folder = directory / f"ticket-{issue}"
    document = _read_json(folder / "ci-runs.json", {})
    runs = document.get("workflow_runs", []) if isinstance(document, dict) else []
    jobs_by_run: dict[int, list[dict]] = {}
    for job in document.get("jobs", []) if isinstance(document, dict) else []:
        run_id = _run_id(job)
        if run_id is not None:
            jobs_by_run.setdefault(run_id, []).append(job)
    issue_doc = _read_json(folder / "issue.json", {})
    if not isinstance(issue_doc, dict):
        issue_doc = {}
    return Bundle(
        issue_events=_read_json(folder / "issue-timeline.json", []),
        pr_events=_read_json(folder / "pr-timeline.json", []),
        pr=_read_json(folder / "pr.json", {}),
        commits=_read_json(folder / "pr-commits.json", []),
        runs=runs,
        jobs_by_run=jobs_by_run,
        issue_state=issue_doc.get("state"),
        issue_closed_at=issue_doc.get("closed_at"),
    )


def _bundle_from_live(gh: GitHub, repo: str, ticket: metrics.Ticket) -> Bundle:
    info = gh.issue_fields(repo, ticket.issue, "state,closedAt")
    jobs_by_run: dict[int, list[dict]] = {}
    pr: dict = {}
    pr_events: list[dict] = []
    commits: list[dict] = []
    runs: list[dict] = []
    if ticket.pr:
        pr_events = gh.label_events(repo, ticket.pr)
        pr = gh.pull_api(repo, ticket.pr)
        commits = gh.pull_commits(repo, ticket.pr)
        runs = gh.branch_runs(repo, f"factory/issue-{ticket.issue}")
        for run in runs:
            if run.get("name") != metrics.CI_WORKFLOW:
                continue
            run_id = _run_id(run)
            if run_id is None:
                continue
            stamped = []
            for job in gh.jobs(repo, run_id):
                item = dict(job)
                item["run_id"] = run_id
                stamped.append(item)
            jobs_by_run[run_id] = stamped
    return Bundle(
        issue_events=gh.label_events(repo, ticket.issue),
        pr_events=pr_events,
        pr=pr,
        commits=commits,
        runs=runs,
        jobs_by_run=jobs_by_run,
        issue_state=info.get("state"),
        issue_closed_at=info.get("closedAt"),
    )


def _clip_commits(commits: Sequence[dict], as_of: date) -> list[dict]:
    """Keep a commit with no author date: the metrics shape does not require one."""
    kept = []
    for commit in commits:
        author = (commit.get("commit") or {}).get("author") or {}
        when = parse_time(author.get("date"))
        if when is None or when.date() <= as_of:
            kept.append(commit)
    return kept


def _clip_pr(pr: dict, as_of: date) -> dict:
    if not pr:
        return {}
    created = parse_time(pr.get("created_at"))
    if created is None or created.date() > as_of:
        return {}
    clipped = dict(pr)
    merged = parse_time(pr.get("merged_at"))
    if merged is not None and merged.date() > as_of:
        clipped["merged_at"] = None
        clipped["state"] = "open"
    return clipped


def _jobs_for(
    runs: Sequence[dict], jobs_by_run: dict[int, list[dict]], as_of: date
) -> tuple[list[dict], int]:
    """CI jobs at or before `as_of`, and how many failed CI runs had no job list."""
    jobs: list[dict] = []
    missing = 0
    for run in runs:
        if run.get("name") != metrics.CI_WORKFLOW:
            continue
        run_id = _run_id(run)
        run_at = parse_time(run.get("created_at"))
        listed = jobs_by_run.get(run_id, []) if run_id is not None else []
        kept = []
        for job in listed:
            when = parse_time(job.get("started_at")) or run_at
            if when is None or when.date() > as_of:
                continue
            item = dict(job)
            item["_at"] = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            kept.append(item)
        jobs.extend(kept)
        if run.get("conclusion") == "failure" and not kept:
            missing += 1
    return jobs, missing


def _view(
    ticket: metrics.Ticket,
    bundle: Bundle,
    claim_at: datetime | None,
    app_slug: str,
    subjects: list[str],
    as_of: date,
) -> TicketView:
    issue_events = [
        e for e in bundle.issue_events if on_or_before(e.get("created_at"), as_of)
    ]
    pr_events = [
        e for e in bundle.pr_events if on_or_before(e.get("created_at"), as_of)
    ]
    runs = [r for r in bundle.runs if on_or_before(r.get("created_at"), as_of)]
    pr = _clip_pr(bundle.pr, as_of)
    jobs, missing = _jobs_for(runs, bundle.jobs_by_run, as_of)
    ticket.facts = metrics.Facts(
        app_slug,
        events=issue_events + pr_events,
        pr=pr,
        commits=_clip_commits(bundle.commits, as_of),
        runs=runs,
        main_subjects=subjects,
    )
    return TicketView(
        ticket=ticket,
        claim_at=claim_at,
        issue_events=issue_events,
        pr_events=pr_events,
        pr=pr,
        jobs=jobs,
        issue_state=bundle.issue_state,
        issue_closed_at=bundle.issue_closed_at,
        failed_without_jobs=missing,
    )


def _claim_times(
    comments: Sequence[dict], app_slug: str, as_of: date
) -> dict[int, datetime]:
    found: dict[int, datetime] = {}
    for comment in comments:
        login = (comment.get("user") or {}).get("login") or ""
        body = comment.get("body")
        if not (
            isinstance(body, str)
            and body.startswith(STARTED_PREFIX)
            and is_factory_app(login, app_slug)
        ):
            continue
        if not on_or_before(comment.get("created_at"), as_of):
            continue
        number = _ISSUE_URL_RE.search(str(comment.get("issue_url") or ""))
        when = parse_time(comment.get("created_at"))
        if number is None or when is None:
            continue
        issue = int(number.group(1))
        if issue not in found or when < found[issue]:
            found[issue] = when
    return found


def _clip_outcomes(prs: Sequence[PullRequest], as_of: date) -> list[PullRequest]:
    """Drop pull requests opened after `as_of`. A later merge is not merged yet."""
    kept = []
    for item in prs:
        if item.created_at.date() > as_of:
            continue
        if item.merged_at is not None and item.merged_at.date() > as_of:
            kept.append(replace(item, merged_at=None, merged_text=None, open=True))
        else:
            kept.append(item)
    return kept


def _load_records(
    comments: list[dict], backfill: Path | None, app_slug: str, as_of: date
) -> tuple[list[dict], list[int]]:
    live = metrics.records_in(comments, app_slug)
    old = metrics.read_backfill(backfill) if backfill else []
    metrics.check_schema(live + old)
    merged = [
        record
        for record in metrics.merge(live, old)
        if on_or_before(record.get("ts"), as_of)
    ]
    claim_comments = [c for c in comments if on_or_before(c.get("created_at"), as_of)]
    return merged, metrics.claimed_issues(claim_comments, app_slug)


def _signals(directory: Path) -> list[dict]:
    path = directory / "signals-issues.json"
    if not path.is_file():
        return []
    found = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(found, list):
        raise DashboardError(f"{path} is not a list")
    return found


def _outcomes_from_fixtures(directory: Path) -> tuple[list[PullRequest], list[str]]:
    if not (directory / "prs.json").is_file():
        return [], []
    return impact_backtest.read_fixtures(directory)


def load_views(
    *,
    comments: list[dict],
    records: list[dict],
    claimed: list[int],
    app_slug: str,
    subjects: list[str],
    as_of: date,
    bundle_for: Callable[[metrics.Ticket], Bundle],
) -> list[TicketView]:
    claims = _claim_times(comments, app_slug, as_of)
    tickets = metrics.tickets_from(records, claimed)
    return [
        _view(
            ticket,
            bundle_for(ticket),
            claims.get(ticket.issue),
            app_slug,
            subjects,
            as_of,
        )
        for ticket in tickets
    ]
