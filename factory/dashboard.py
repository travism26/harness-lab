"""A read-only factory dashboard: one HTML page and the JSON behind it.

Weekly stage metrics against a baseline, plus the stage that regressed furthest
this week. Definitions are in docs/factory/README.md, "Factory dashboard".
Standard library and `gh` only; no model call, and nothing is posted.

  uv run python -m factory.dashboard --repo travism26/harness-lab --as-of 2026-12-10 --out factory-dashboard.html
  uv run python -m factory.dashboard --fixtures tests/factory/fixtures/dashboard --as-of 2026-12-10 --backfill tests/factory/fixtures/dashboard/backfill.jsonl --out /tmp/factory-dashboard.html

`--out` is the HTML file. The JSON of the computed values is the same path with
a `.json` suffix. `--as-of` is the clock: week boundaries and stuck age use that
date and nothing else.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import statistics
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from factory import impact_backtest, metrics, signals
from factory.github import GitHub, GitHubError
from factory.impact_backtest import MIN_BAD_OUTCOMES, PullRequest, label
from factory.record import BACKFILL_FILE, REASONS
from factory.review_pr import (
    LEGACY_STOPPED_LABEL,
    REWORK_LABELS,
    STOPPED_LABELS,
    rework_round,
)
from factory.switch_rule import default_app_slug, is_factory_app
from factory.ticket import (
    FAILED_LABELS,
    PROGRESS_LABELS,
    RUN_LOCAL_LABEL,
    START_LABEL,
    STARTED_PREFIX,
)

MIN_SAMPLES = 3
FAIL_REASONS = ("check-failed", "no-change", "publish-failed", "cancelled")
APPROVAL_LABELS = ("ready-for-agent", "owner:implement")
KNOWN_SIGNAL_KINDS = tuple(kind for kind, _ in signals.EVENT_PHRASES)
_KIND_RE = re.compile(r"^- Kind: ([a-z0-9-]+)$", re.MULTILINE)
_ISSUE_URL_RE = re.compile(r"/issues/(\d+)$")

# Tie-break order for the worst-stage line. A failing check uses JOB_PRIORITY
# and then the job name, so names sort after CI and before rework.
STAGE_PRIORITY = {
    "first-pass Review": 0,
    "Implement drafts": 1,
    "Implement failures": 2,
    "CI first run": 3,
    "rework": 5,
    "stopped": 6,
    "owner commits": 7,
    "bad outcomes": 8,
    "queue wait": 9,
    "start to draft": 10,
    "draft to first Review PASS": 11,
    "draft to merge": 12,
}
JOB_PRIORITY = 4
DURATION_STAGES = (
    "queue wait",
    "start to draft",
    "draft to first Review PASS",
    "draft to merge",
)

POINTS_AT = {
    "implement": (
        "Implement prompt, the Project check, or Tickets that need local work"
    ),
    "first-pass": "Build prompt or Review criteria",
    "rework": "Rework loop and the review cap",
    "ci": "The named check",
    "cycle": "The slowest stage",
    "outcomes": "The stage where work waits, and quality after merge",
}

RULE = (
    "The worst stage is the eligible stage that regressed furthest from its "
    "baseline. The baseline pools every earlier ISO week. A stage is eligible "
    "when this week and the baseline each have at least 3 observations. Rate "
    "stages score by how many percentage points worse this week is (percents "
    "use the metrics report's rounding). A failing check scores by its failure "
    "rate the same way. Duration stages score by the percent the median slowed, "
    "rounded, and only when the baseline median is above zero. The highest "
    "score wins. A tie takes the earliest stage in this order: first-pass "
    "Review, Implement drafts, Implement failures, CI first run, then failing "
    "checks by job name, rework, stopped, owner commits, bad outcomes, queue "
    "wait, start to draft, draft to first Review PASS, draft to merge. A score "
    "of zero or less is not a regression: the line says none is worse than its "
    "baseline. When no stage is eligible, the line says this week has too "
    "little data."
)


class DashboardError(RuntimeError):
    pass


# ---- time, rates, durations -------------------------------------------------------


def parse_time(value: object) -> datetime | None:
    """A UTC timestamp. `Z` and numeric offsets both count; anything else does not."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def on_or_before(value: object, as_of: date) -> bool:
    when = parse_time(value)
    return when is not None and when.date() <= as_of


def iso_parts(when: datetime | date) -> tuple[int, int]:
    iso = when.isocalendar()
    return iso.year, iso.week


def week_id(when: datetime | date) -> str:
    year, week = iso_parts(when)
    return f"{year}-W{week:02d}"


def week_span(first: date, last: date) -> list[str]:
    """Every ISO week from `first` through `last`, inclusive, as `YYYY-Www`."""
    start = date.fromisocalendar(*iso_parts(first), 1)
    end = date.fromisocalendar(*iso_parts(last), 1)
    cursor = start
    weeks = []
    while cursor <= end:
        weeks.append(week_id(cursor))
        cursor += timedelta(days=7)
    return weeks


def percent(hit: int, total: int) -> int | None:
    """The metrics report's rounding: `round(100 * hit / total)`."""
    if total == 0:
        return None
    return round(100 * hit / total)


def rate_text(hit: int, total: int) -> str:
    if total == 0:
        return "n/a"
    share = percent(hit, total)
    return f"{hit}/{total} ({share}%)"


def clock(seconds: int) -> str:
    """A duration. Under an hour matches the metrics report (`10m 00s`)."""
    seconds = abs(int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours:02d}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {secs:02d}s"


def percentile(values: Sequence[int], p: float) -> int:
    """Nearest rank: the smallest value with at least `p` percent at or below it."""
    ordered = sorted(values)
    rank = math.ceil(p / 100 * len(ordered))
    rank = min(max(rank, 1), len(ordered))
    return ordered[rank - 1]


def median_seconds(values: Sequence[int]) -> int:
    return round(statistics.median(values))


def duration_text(values: Sequence[int]) -> str:
    if not values:
        return "n/a"
    return (
        f"{clock(median_seconds(values))} median, "
        f"{clock(percentile(values, 90))} p90 (n={len(values)})"
    )


# ---- labels -----------------------------------------------------------------------


def _actor(event: dict) -> str:
    return (event.get("actor") or {}).get("login") or ""


def _label(event: dict) -> str:
    name = (event.get("label") or {}).get("name")
    return name if isinstance(name, str) else ""


def is_stage_label(name: str) -> bool:
    """A factory stage a Ticket or PR can sit in, including the legacy names."""
    if name in FAILED_LABELS or name in PROGRESS_LABELS or name in REWORK_LABELS:
        return True
    if name in STOPPED_LABELS or name in (RUN_LOCAL_LABEL, START_LABEL):
        return True
    return rework_round([name]) > 0


def _stage_rank(name: str) -> int:
    if name in STOPPED_LABELS:
        return 5
    if name in REWORK_LABELS or rework_round([name]) > 0:
        return 4
    if name in FAILED_LABELS or name == RUN_LOCAL_LABEL:
        return 3
    if name in PROGRESS_LABELS:
        return 2
    return 1


def current_stage(events: Sequence[dict]) -> tuple[str, datetime] | None:
    """The stage label still on, and when it was last added.

    When two stage labels are on, the later one is the stage. The same timestamp
    keeps the later stage (stopped, then rework, then failed, then in progress).
    """
    on: dict[str, datetime] = {}
    for event in sorted(events, key=lambda item: item.get("created_at") or ""):
        name = _label(event)
        when = parse_time(event.get("created_at"))
        if not name or when is None:
            continue
        if event.get("event") == "labeled":
            on[name] = when
        elif event.get("event") == "unlabeled":
            on.pop(name, None)
    stages = {name: when for name, when in on.items() if is_stage_label(name)}
    if not stages:
        return None
    name = max(stages, key=lambda item: (stages[item], _stage_rank(item), item))
    return name, stages[name]


def queue_wait_seconds(
    events: Sequence[dict], app_slug: str
) -> tuple[int, datetime] | None:
    """Seconds from `ready-for-agent` or `owner:implement` to the bot's `factory:start`.

    The approval is the latest of those labels at or before the start. A Ticket
    with no `factory:start` (older timelines, where the bot only removed
    `ready-for-agent` or `ready-for-factory`) has no sample. Start-to-draft still
    counts that removal, through `Facts.start_to_draft`.
    """
    starts = [
        when
        for event in events
        if event.get("event") == "labeled"
        and _label(event) == START_LABEL
        and is_factory_app(_actor(event), app_slug)
        and (when := parse_time(event.get("created_at"))) is not None
    ]
    if not starts:
        return None
    start = min(starts)
    approvals = [
        when
        for event in events
        if event.get("event") == "labeled"
        and _label(event) in APPROVAL_LABELS
        and (when := parse_time(event.get("created_at"))) is not None
        and when <= start
    ]
    if not approvals:
        return None
    return int((start - max(approvals)).total_seconds()), start


def bot_label_hits(events: Sequence[dict], app_slug: str) -> list[tuple[datetime, str]]:
    """Bot-added `factory:failed` (including legacy `factory-failed`) and `factory:run-local`."""
    hits = []
    for event in events:
        if event.get("event") != "labeled":
            continue
        if not is_factory_app(_actor(event), app_slug):
            continue
        when = parse_time(event.get("created_at"))
        name = _label(event)
        if when is None:
            continue
        if name in FAILED_LABELS:
            hits.append((when, "factory:failed"))
        elif name == RUN_LOCAL_LABEL:
            hits.append((when, "factory:run-local"))
    return hits


# ---- worst stage ------------------------------------------------------------------


@dataclass(frozen=True)
class StageSample:
    """One stage's this-week observations and its baseline (every earlier week)."""

    name: str
    priority: int
    kind: str  # "higher", "lower", "job", "duration"
    this_hit: int
    this_n: int
    base_hit: int
    base_n: int
    this_values: tuple[int, ...] = ()
    base_values: tuple[int, ...] = ()
    base_weeks: tuple[tuple[int, int], ...] = ()


def stage_score(sample: StageSample) -> int | None:
    """How far this week regressed. `None` when the stage is not eligible.

    Positive means worse than the baseline. Zero or negative means it held or
    improved. Rates use percentage points of the rounded percents. Durations use
    the rounded percent the median slowed.
    """
    if sample.this_n < MIN_SAMPLES or sample.base_n < MIN_SAMPLES:
        return None
    if sample.kind == "duration":
        if not sample.this_values or not sample.base_values:
            return None
        base_median = median_seconds(sample.base_values)
        if base_median <= 0:
            return None
        this_median = median_seconds(sample.this_values)
        return round(100 * (this_median - base_median) / base_median)
    this_pct = percent(sample.this_hit, sample.this_n)
    base_pct = percent(sample.base_hit, sample.base_n)
    if this_pct is None or base_pct is None:
        return None
    if sample.kind == "higher":
        return base_pct - this_pct
    return this_pct - base_pct


def format_week_span(weeks: Sequence[tuple[int, int]]) -> str:
    ordered = sorted(set(weeks))
    if not ordered:
        return "weeks none"
    if len({year for year, _ in ordered}) == 1:
        lo, hi = ordered[0][1], ordered[-1][1]
        if lo == hi:
            return f"week {lo}"
        return f"weeks {lo}-{hi}"
    start = f"{ordered[0][0]}-W{ordered[0][1]:02d}"
    end = f"{ordered[-1][0]}-W{ordered[-1][1]:02d}"
    return f"weeks {start} to {end}"


def _sample_bits(sample: StageSample) -> tuple[str, str]:
    if sample.kind == "duration":
        return (
            clock(median_seconds(sample.this_values)),
            clock(median_seconds(sample.base_values)),
        )
    this_pct = percent(sample.this_hit, sample.this_n)
    base_pct = percent(sample.base_hit, sample.base_n)
    if sample.kind == "job":
        return f"{this_pct}% failed", f"{base_pct}% failed"
    return f"{this_pct}%", f"{base_pct}%"


def choose_worst(samples: Sequence[StageSample], week_number: int) -> dict[str, Any]:
    """The worst-stage line. See `RULE` and docs/factory/README.md."""
    scored: list[tuple[int, StageSample]] = []
    for sample in samples:
        points = stage_score(sample)
        if points is not None:
            scored.append((points, sample))
    if not scored:
        line = (
            "Worst stage this week: too little data "
            f"(week {week_number} has fewer than {MIN_SAMPLES} observations "
            "for every stage)."
        )
        return {
            "baseline": None,
            "baseline_weeks": None,
            "line": line,
            "score": None,
            "stage": None,
            "status": "too-little-data",
            "this_week": None,
        }
    value, sample = min(
        scored, key=lambda item: (-item[0], item[1].priority, item[1].name)
    )
    if value is None or value <= 0:
        line = (
            f"Worst stage this week: none worse than its baseline (week {week_number})."
        )
        return {
            "baseline": None,
            "baseline_weeks": None,
            "line": line,
            "score": None,
            "stage": None,
            "status": "none-worse",
            "this_week": None,
        }
    this_bit, base_bit = _sample_bits(sample)
    span = format_week_span(sample.base_weeks)
    line = (
        f"Worst stage this week: {sample.name} {this_bit}, baseline {base_bit} ({span})"
    )
    return {
        "baseline": base_bit,
        "baseline_weeks": span,
        "line": line,
        "score": value,
        "stage": sample.name,
        "status": "stage",
        "this_week": this_bit,
    }


def rate_sample(
    name: str,
    priority: int,
    kind: str,
    observations: Sequence[tuple[tuple[int, int], int]],
    this_week: tuple[int, int],
) -> StageSample:
    this = [hit for week, hit in observations if week == this_week]
    base = [(week, hit) for week, hit in observations if week < this_week]
    return StageSample(
        name=name,
        priority=priority,
        kind=kind,
        this_hit=sum(this),
        this_n=len(this),
        base_hit=sum(hit for _, hit in base),
        base_n=len(base),
        base_weeks=tuple(sorted({week for week, _ in base})),
    )


def duration_sample(
    name: str,
    observations: Sequence[tuple[tuple[int, int], int]],
    this_week: tuple[int, int],
) -> StageSample:
    this = [seconds for week, seconds in observations if week == this_week]
    base = [(week, seconds) for week, seconds in observations if week < this_week]
    return StageSample(
        name=name,
        priority=STAGE_PRIORITY[name],
        kind="duration",
        this_hit=0,
        this_n=len(this),
        base_hit=0,
        base_n=len(base),
        this_values=tuple(this),
        base_values=tuple(seconds for _, seconds in base),
        base_weeks=tuple(sorted({week for week, _ in base})),
    )


# ---- loading ----------------------------------------------------------------------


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


# ---- observations -----------------------------------------------------------------


@dataclass
class Draft:
    issue: int
    pr: int | None
    cohort_at: datetime
    opened_at: datetime | None
    review_at: datetime | None
    verdict: str | None
    rounds: int
    stopped: bool
    first_ci: str | None
    first_ci_at: datetime | None
    merged_at: datetime | None
    owner_commits: int
    queue_s: int | None
    queue_at: datetime | None
    start_s: int | None
    pass_at: datetime | None
    pass_s: int | None
    merge_s: int | None
    jobs: list[tuple[datetime, str, str]]


def _earliest_pass(
    ticket: metrics.Ticket, opened_at: datetime
) -> tuple[datetime, int] | None:
    passes = []
    for record in ticket.records:
        if record.get("workflow") != "review" or record.get("verdict") != "PASS":
            continue
        if record.get("pr") != ticket.pr:
            continue
        when = parse_time(record.get("ts"))
        if when is None:
            continue
        passes.append(when)
    if not passes:
        return None
    when = min(passes)
    if when < opened_at:
        return None
    return when, int((when - opened_at).total_seconds())


def _fail_key(record: dict) -> str | None:
    if record.get("workflow") != "implement":
        return None
    reason = record.get("reason")
    if reason in FAIL_REASONS:
        return str(reason)
    if record.get("outcome") != "fail":
        return None
    if reason in REASONS:
        return str(reason)
    return "other"


def _issue_open(state: str | None, closed_at: str | None, as_of: date) -> bool:
    if (state or "").lower() == "open":
        return True
    closed = parse_time(closed_at)
    return closed is not None and closed.date() > as_of


def _pr_open(pr: dict, as_of: date) -> bool:
    if not pr:
        return False
    merged = parse_time(pr.get("merged_at"))
    if merged is not None and merged.date() <= as_of:
        return False
    closed = parse_time(pr.get("closed_at"))
    if closed is not None and closed.date() <= as_of:
        return False
    if (pr.get("state") or "").lower() == "open":
        return True
    return closed is not None and closed.date() > as_of


def _stuck_item(
    kind: str,
    number: int,
    issue: int,
    pr: int | None,
    events: Sequence[dict],
    as_of: date,
    stuck_days: int,
) -> dict[str, Any] | None:
    stage = current_stage(events)
    if stage is None:
        return None
    name, when = stage
    age = (as_of - when.date()).days
    if age <= stuck_days:
        return None
    return {
        "age_days": age,
        "issue": issue,
        "kind": kind,
        "label": name,
        "number": number,
        "pr": pr,
    }


def _draft_from(view: TicketView, app_slug: str) -> Draft | None:
    ticket = view.ticket
    facts = ticket.facts
    assert facts is not None
    implement_times = [
        when
        for record in ticket.implement
        if (when := parse_time(record.get("ts"))) is not None
    ]
    cohort = view.claim_at or (min(implement_times) if implement_times else None)
    if cohort is None:
        return None
    opened = parse_time(facts.pr.get("created_at")) if facts.pr else None
    review = ticket.first_review if opened is not None else None
    review_at = parse_time((review or {}).get("ts")) if review else None
    verdict = (review or {}).get("verdict") if review else None
    if verdict not in ("PASS", "BLOCKED"):
        verdict = None
    run = _earliest_ci(facts.runs)
    first = facts.first_ci
    first_at = parse_time(run.get("created_at")) if run else None
    merged = parse_time(facts.pr.get("merged_at")) if facts.pr else None
    queue = queue_wait_seconds(view.issue_events + view.pr_events, app_slug)
    passed = _earliest_pass(ticket, opened) if opened is not None else None
    merge_s = None
    if opened is not None and merged is not None and merged >= opened:
        merge_s = int((merged - opened).total_seconds())
    jobs = []
    for job in view.jobs:
        when = parse_time(job.get("_at") or job.get("started_at"))
        name = job.get("name")
        conclusion = job.get("conclusion") or ""
        if when is None or not isinstance(name, str) or not name or not conclusion:
            continue
        jobs.append((when, name, str(conclusion)))
    return Draft(
        issue=ticket.issue,
        pr=ticket.pr if opened is not None else None,
        cohort_at=cohort,
        opened_at=opened,
        review_at=review_at,
        verdict=verdict,
        rounds=facts.rework_rounds if opened is not None else 0,
        stopped=bool(facts.escalated) if opened is not None else False,
        first_ci=first,
        first_ci_at=first_at if first not in (None, "pending") else None,
        merged_at=merged,
        owner_commits=facts.owner_commits if merged is not None else 0,
        queue_s=queue[0] if queue else None,
        queue_at=queue[1] if queue else None,
        start_s=facts.start_to_draft if opened is not None else None,
        pass_at=passed[0] if passed else None,
        pass_s=passed[1] if passed else None,
        merge_s=merge_s,
        jobs=jobs,
    )


def _earliest_ci(runs: Sequence[dict]) -> dict | None:
    ci = sorted(
        (run for run in runs if run.get("name") == metrics.CI_WORKFLOW),
        key=lambda run: run.get("created_at") or "",
    )
    return ci[0] if ci else None


def signal_observations(
    issues: Sequence[dict], app_slug: str, as_of: date
) -> list[tuple[datetime, str]]:
    """Factory App signal comments, by kind. The comment body is not kept.

    A comment counts when it starts with `signals.MARKER_PREFIX` and the App
    wrote it, the same test `factory/retro.py` uses. The kind is the `Kind`
    line `factory/signals.py` writes. Any other text is ignored.
    """
    found = []
    for issue in issues:
        for comment in issue.get("comments") or []:
            body = comment.get("body") or ""
            if not isinstance(body, str) or not body.startswith(signals.MARKER_PREFIX):
                continue
            login = (
                (comment.get("author") or {}).get("login")
                or (comment.get("user") or {}).get("login")
                or ""
            )
            if not is_factory_app(str(login), app_slug):
                continue
            when = parse_time(comment.get("createdAt") or comment.get("created_at"))
            if when is None or when.date() > as_of:
                continue
            match = _KIND_RE.search(body)
            if match is None or match.group(1) not in KNOWN_SIGNAL_KINDS:
                continue
            found.append((when, match.group(1)))
    return found


def _by_week(
    pairs: Sequence[tuple[tuple[int, int], int]],
) -> dict[str, tuple[int, int]]:
    grouped: dict[str, list[int]] = {}
    for week, hit in pairs:
        grouped.setdefault(week_id_from_parts(week), []).append(hit)
    return {week: (sum(hits), len(hits)) for week, hits in grouped.items()}


def week_id_from_parts(parts: tuple[int, int]) -> str:
    return f"{parts[0]}-W{parts[1]:02d}"


def _count_by_week(
    pairs: Sequence[tuple[tuple[int, int], str]], key: str
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for week, name in pairs:
        if name != key:
            continue
        ident = week_id_from_parts(week)
        counts[ident] = counts.get(ident, 0) + 1
    return counts


def _row(
    label: str, all_time: str, span: Sequence[str], weeks: dict[str, str]
) -> dict[str, Any]:
    return {
        "all_time": all_time,
        "label": label,
        "weeks": [{"iso_week": week, "value": weeks.get(week, "n/a")} for week in span],
    }


def _rate_row(
    label: str,
    pairs: Sequence[tuple[tuple[int, int], int]],
    span: Sequence[str],
) -> dict[str, Any]:
    grouped = _by_week(pairs)
    total_hit = sum(hit for _, hit in pairs)
    cells = {
        week: rate_text(*grouped[week]) if week in grouped else "n/a" for week in span
    }
    return _row(label, rate_text(total_hit, len(pairs)), span, cells)


def _count_row(
    label: str,
    pairs: Sequence[tuple[tuple[int, int], str]],
    key: str,
    span: Sequence[str],
) -> dict[str, Any]:
    grouped = _count_by_week(pairs, key)
    cells = {week: str(grouped.get(week, 0)) for week in span}
    total = sum(1 for _, name in pairs if name == key)
    return _row(label, str(total), span, cells)


def _duration_row(
    name: str,
    pairs: Sequence[tuple[tuple[int, int], int]],
    span: Sequence[str],
) -> dict[str, Any]:
    grouped: dict[str, list[int]] = {}
    for week, seconds in pairs:
        grouped.setdefault(week_id_from_parts(week), []).append(seconds)
    cells = {
        week: duration_text(grouped[week]) if week in grouped else "n/a"
        for week in span
    }
    values = [seconds for _, seconds in pairs]
    return _row(name, duration_text(values), span, cells)


def _slowest(
    pairs_by_stage: dict[str, list[tuple[tuple[int, int], int]]], week: str | None
) -> str:
    best_name = None
    best_median = None
    for name in DURATION_STAGES:
        values = [
            seconds
            for parts, seconds in pairs_by_stage[name]
            if week is None or week_id_from_parts(parts) == week
        ]
        if not values:
            continue
        current = median_seconds(values)
        if best_median is None or current > best_median:
            best_median = current
            best_name = name
    if best_name is None or best_median is None:
        return "n/a"
    return f"{best_name} ({clock(best_median)})"


def _parts(when: datetime) -> tuple[int, int]:
    return iso_parts(when)


def build_report(
    views: Sequence[TicketView],
    outcomes: Sequence[PullRequest],
    subjects: Sequence[str],
    signal_issues: Sequence[dict],
    app_slug: str,
    as_of: date,
    stuck_days: int,
) -> dict[str, Any]:
    drafts = [
        draft for view in views if (draft := _draft_from(view, app_slug)) is not None
    ]
    this_week = iso_parts(as_of)
    failures: list[tuple[tuple[int, int], str]] = []
    failure_flags: list[tuple[tuple[int, int], int]] = []
    for view in views:
        for record in view.ticket.implement:
            when = parse_time(record.get("ts"))
            if when is None:
                continue
            key = _fail_key(record)
            failure_flags.append((_parts(when), 1 if key else 0))
            if key:
                failures.append((_parts(when), key))
    label_hits: list[tuple[tuple[int, int], str]] = []
    for view in views:
        events = view.issue_events + view.pr_events
        for when, name in bot_label_hits(events, app_slug):
            label_hits.append((_parts(when), name))

    claim_flags = [(_parts(d.cohort_at), 1 if d.opened_at else 0) for d in drafts]
    review_flags = [
        (_parts(d.review_at), 1 if d.verdict == "PASS" else 0)
        for d in drafts
        if d.review_at is not None
    ]
    opened = [d for d in drafts if d.opened_at is not None]
    rework_flags = [
        (_parts(d.opened_at), 1 if d.rounds else 0) for d in opened if d.opened_at
    ]
    round_pairs = [(_parts(d.opened_at), d.rounds) for d in opened if d.opened_at]
    stop_flags = [
        (_parts(d.opened_at), 1 if d.stopped else 0) for d in opened if d.opened_at
    ]
    merged = [d for d in opened if d.merged_at is not None]
    owner_flags = [
        (_parts(d.merged_at), 1 if d.owner_commits else 0)
        for d in merged
        if d.merged_at
    ]
    ci_flags = [
        (_parts(d.first_ci_at), 1 if d.first_ci == "success" else 0)
        for d in drafts
        if d.first_ci_at is not None and d.first_ci not in (None, "pending")
    ]
    job_obs: dict[str, list[tuple[tuple[int, int], int]]] = {}
    for draft in drafts:
        for when, name, conclusion in draft.jobs:
            job_obs.setdefault(name, []).append(
                (_parts(when), 1 if conclusion == "failure" else 0)
            )
    queue_pairs = [
        (_parts(d.queue_at), d.queue_s)
        for d in drafts
        if d.queue_at and d.queue_s is not None
    ]
    start_pairs = [
        (_parts(d.opened_at), d.start_s)
        for d in opened
        if d.opened_at is not None and d.start_s is not None
    ]
    pass_pairs = [
        (_parts(d.pass_at), d.pass_s)
        for d in drafts
        if d.pass_at is not None and d.pass_s is not None
    ]
    merge_pairs = [
        (_parts(d.merged_at), d.merge_s)
        for d in merged
        if d.merged_at is not None and d.merge_s is not None
    ]
    missing_queue = sum(1 for d in opened if d.queue_s is None)

    clipped = _clip_outcomes(outcomes, as_of)
    outcome_pairs: list[tuple[tuple[int, int], str]] = []
    for pull in clipped:
        if pull.merged_at is None:
            continue
        outcome_pairs.append(
            (_parts(pull.merged_at), label(pull, clipped, list(subjects)))
        )
    bad_flags = [
        (week, 1 if name in ("reverted", "followup_fix") else 0)
        for week, name in outcome_pairs
    ]

    dated = [d.cohort_at.date() for d in drafts]
    dated += [
        when.date() for when, _ in signal_observations(signal_issues, app_slug, as_of)
    ]
    if dated:
        span = week_span(min(dated), as_of)
    else:
        span = [week_id(as_of)]

    samples = [
        rate_sample("first-pass Review", 0, "higher", review_flags, this_week),
        rate_sample("Implement drafts", 1, "higher", claim_flags, this_week),
        rate_sample("Implement failures", 2, "lower", failure_flags, this_week),
        rate_sample("CI first run", 3, "higher", ci_flags, this_week),
        rate_sample("rework", 5, "lower", rework_flags, this_week),
        rate_sample("stopped", 6, "lower", stop_flags, this_week),
        rate_sample("owner commits", 7, "lower", owner_flags, this_week),
        rate_sample("bad outcomes", 8, "lower", bad_flags, this_week),
        duration_sample("queue wait", queue_pairs, this_week),
        duration_sample("start to draft", start_pairs, this_week),
        duration_sample("draft to first Review PASS", pass_pairs, this_week),
        duration_sample("draft to merge", merge_pairs, this_week),
    ]
    for name in sorted(job_obs):
        samples.append(rate_sample(name, JOB_PRIORITY, "job", job_obs[name], this_week))
    worst = choose_worst(samples, this_week[1])

    def rounds_text(
        pairs: Sequence[tuple[tuple[int, int], int]], week: str | None
    ) -> str:
        chosen = [
            (parts, rounds)
            for parts, rounds in pairs
            if week is None or week_id_from_parts(parts) == week
        ]
        if not chosen:
            return "n/a"
        total = sum(rounds for _, rounds in chosen)
        unit = "round" if total == 1 else "rounds"
        draft_unit = "draft" if len(chosen) == 1 else "drafts"
        return f"{total} {unit} / {len(chosen)} {draft_unit}"

    round_cells = {week: rounds_text(round_pairs, week) for week in span}
    duration_map = {
        "queue wait": queue_pairs,
        "start to draft": start_pairs,
        "draft to first Review PASS": pass_pairs,
        "draft to merge": merge_pairs,
    }
    slow_cells = {week: _slowest(duration_map, week) for week in span}

    job_names = sorted(
        job_obs, key=lambda name: (-sum(hit for _, hit in job_obs[name]), name)
    )
    if worst["stage"] in job_obs and worst["stage"] not in job_names[:5]:
        shown_jobs = job_names[:5] + [worst["stage"]]
    else:
        shown_jobs = job_names[:5]

    stuck = []
    for view in views:
        issue = view.ticket.issue
        if _issue_open(view.issue_state, view.issue_closed_at, as_of):
            found = _stuck_item(
                "issue",
                issue,
                issue,
                view.ticket.pr,
                view.issue_events,
                as_of,
                stuck_days,
            )
            if found:
                stuck.append(found)
        if _pr_open(view.pr, as_of):
            number = view.pr.get("number") or view.ticket.pr
            if isinstance(number, int):
                found = _stuck_item(
                    "pr", number, issue, number, view.pr_events, as_of, stuck_days
                )
                if found:
                    stuck.append(found)
    stuck.sort(key=lambda item: (-item["age_days"], item["kind"], item["number"]))

    signal_pairs = [
        (_parts(when), kind)
        for when, kind in signal_observations(signal_issues, app_slug, as_of)
    ]
    bad_total = sum(hit for _, hit in bad_flags)
    note = None
    if bad_total < MIN_BAD_OUTCOMES:
        note = f"Sample too small (minimum {MIN_BAD_OUTCOMES})."

    queue_line = (
        f"Queue wait has no sample for {missing_queue} draft"
        f"{'' if missing_queue == 1 else 's'} "
        "(no factory:start on the timeline). Start to draft still uses the bot's "
        "removal of ready-for-agent, ready-for-factory or factory:start."
    )
    failed_without = sum(view.failed_without_jobs for view in views)
    limitations = [
        queue_line,
        (
            "Revert subjects have no date, so a revert is counted even when its "
            "commit landed after --as-of. A follow-up pull request created after "
            "--as-of is left out."
        ),
        (
            "Open or closed is the state at read time, except a close timestamp "
            "after --as-of still counts as open. A Ticket reopened after --as-of "
            "stays open in this report."
        ),
        (
            "Rework rounds, stops, factory:failed and factory:run-local count "
            "labels the factory bot added, including legacy rework:N, "
            f"factory-stopped, {LEGACY_STOPPED_LABEL} and factory-failed. Stuck lists the "
            "stage label still on an open issue or PR, whoever added it."
        ),
        "A commit with no author date is kept. The metrics commit shape does not require one.",
        (
            "Signal comments are counted by kind only. Their text is not shown. "
            "No issue carries factory:signals today, so this is often zero."
        ),
    ]
    if failed_without:
        limitations.append(
            f"{failed_without} failed CI run"
            f"{'' if failed_without == 1 else 's'} had no job list, "
            "so a failing check from that run is missing."
        )

    reason_rows = [
        _count_row(reason, failures, reason, span)
        for reason in (*FAIL_REASONS, "other")
    ]
    metrics_out = [
        {
            "id": "implement",
            "name": "1. Implement",
            "points_at": POINTS_AT["implement"],
            "rows": [
                _rate_row("Drafts opened", claim_flags, span),
                _rate_row("Failed runs", failure_flags, span),
                *reason_rows,
                _count_row("factory:failed", label_hits, "factory:failed", span),
                _count_row("factory:run-local", label_hits, "factory:run-local", span),
            ],
        },
        {
            "id": "first-pass",
            "name": "2. First-pass Review",
            "points_at": POINTS_AT["first-pass"],
            "rows": [_rate_row("First Review PASS", review_flags, span)],
        },
        {
            "id": "rework",
            "name": "3. Rework and human handoff",
            "points_at": POINTS_AT["rework"],
            "rows": [
                _row(
                    "Rework rounds per draft",
                    rounds_text(round_pairs, None),
                    span,
                    round_cells,
                ),
                _rate_row("Drafts with rework", rework_flags, span),
                _rate_row("Stopped", stop_flags, span),
                _rate_row("Merged with owner commits", owner_flags, span),
            ],
        },
        {
            "id": "ci",
            "name": "4. CI",
            "points_at": POINTS_AT["ci"],
            "rows": [
                _rate_row("First run passed", ci_flags, span),
                *[_rate_row(name, job_obs[name], span) for name in shown_jobs],
            ],
        },
        {
            "id": "cycle",
            "name": "5. Cycle time",
            "points_at": POINTS_AT["cycle"],
            "queue_wait_missing": missing_queue,
            "queue_wait_line": queue_line,
            "rows": [
                _duration_row("queue wait", queue_pairs, span),
                _duration_row("start to draft", start_pairs, span),
                _duration_row("draft to first Review PASS", pass_pairs, span),
                _duration_row("draft to merge", merge_pairs, span),
                _row("Slowest stage", _slowest(duration_map, None), span, slow_cells),
            ],
        },
        {
            "id": "outcomes",
            "name": "6. Stuck now and bad outcomes",
            "points_at": POINTS_AT["outcomes"],
            "note": note,
            "stuck_days": stuck_days,
            "rows": [
                _rate_row("Bad outcomes", bad_flags, span),
                _count_row("reverted", outcome_pairs, "reverted", span),
                _count_row("followup_fix", outcome_pairs, "followup_fix", span),
                _count_row("none", outcome_pairs, "none", span),
            ],
        },
    ]
    signal_rows = [
        _count_row(kind, signal_pairs, kind, span) for kind in KNOWN_SIGNAL_KINDS
    ]
    return {
        "as_of": as_of.isoformat(),
        "failed_ci_runs_without_jobs": failed_without,
        "iso_week": week_id(as_of),
        "limitations": limitations,
        "metrics": metrics_out,
        "min_samples": MIN_SAMPLES,
        "rule": RULE,
        "signals": {
            "points_at": "Factory signals (counts by kind; comment text is not shown)",
            "rows": signal_rows,
        },
        "stuck": stuck,
        "stuck_days": stuck_days,
        "worst": worst,
    }


# ---- html -------------------------------------------------------------------------

_CSS = """
body { margin: 0; background: #f4f1ea; color: #1c1915; font-family: sans-serif; line-height: 1.45; }
main { max-width: 1080px; margin: 0 auto; padding: 24px 20px 48px; }
.worst { margin: 0 0 12px; padding: 14px 16px; background: #fff; border-left: 8px solid #9b2226; font-size: 1.35rem; }
.meta, .rule, .points, .note, footer li { color: #3d3832; }
h1 { font-size: 1.1rem; font-weight: 600; margin: 0 0 16px; }
h2 { font-size: 1.05rem; margin: 28px 0 4px; }
table { border-collapse: collapse; background: #fff; margin: 8px 0 4px; }
th, td { border: 1px solid #ddd4c6; padding: 4px 8px; text-align: right; vertical-align: top; }
th:first-child, td:first-child { text-align: left; }
th { background: #efeae1; font-weight: 600; }
.wrap { overflow-x: auto; }
ul { margin: 8px 0; padding-left: 1.2rem; }
footer { margin-top: 28px; font-size: 0.92rem; }
svg text { font-size: 10px; fill: #3d3832; }
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _bars(row: dict[str, Any]) -> str:
    percents = []
    for cell in row["weeks"]:
        match = re.search(r"\((\d+)%\)$", str(cell["value"]))
        percents.append(int(match.group(1)) if match else None)
    if not any(item is not None for item in percents):
        return ""
    width = 56
    height = 96
    parts = [
        (
            f'<svg viewBox="0 0 {width * len(percents)} {height}" '
            f'width="{width * len(percents)}" height="{height}" role="img" '
            f'aria-label="{_esc(row["label"])}">'
        )
    ]
    for index, pct in enumerate(percents):
        label = str(row["weeks"][index]["iso_week"])[-3:]
        x = index * width
        if pct is None:
            parts.append(f'<text x="{x}" y="92">{_esc(label)}</text>')
            continue
        bar = round(pct / 100 * 58)
        parts.append(
            f'<rect x="{x}" y="{64 - bar}" width="28" height="{bar}" fill="#3d5a80"/>'
        )
        parts.append(f'<text x="{x}" y="92">{_esc(label)}</text>')
        percent_y = 60 - bar
        if percent_y < 14:
            parts.append(f'<text x="{x + 1}" y="18" fill="#ffffff">{pct}%</text>')
        else:
            parts.append(f'<text x="{x}" y="{percent_y}">{pct}%</text>')
    parts.append("</svg>")
    return "".join(parts)


def _table(metric: dict[str, Any]) -> str:
    rows = metric["rows"]
    if not rows:
        return ""
    weeks = [cell["iso_week"] for cell in rows[0]["weeks"]]
    head = "".join(f"<th>{_esc(week)}</th>" for week in ["", "all-time", *weeks])
    body = []
    for row in rows:
        cells = "".join(f"<td>{_esc(cell['value'])}</td>" for cell in row["weeks"])
        body.append(
            f"<tr><th>{_esc(row['label'])}</th><td>{_esc(row['all_time'])}</td>{cells}</tr>"
        )
    chart = _bars(rows[0])
    return f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>{chart}'


def _stuck_list(report: dict[str, Any]) -> str:
    if not report["stuck"]:
        return "<p>No open issue or PR is sitting in one factory stage past the threshold.</p>"
    items = []
    for item in report["stuck"]:
        if item["kind"] == "pr":
            who = f"PR #{item['number']} (issue #{item['issue']})"
        else:
            who = f"issue #{item['number']}"
        items.append(
            f"<li>{_esc(who)} {_esc(item['label'])} {_esc(item['age_days'])} days</li>"
        )
    return f'<ul id="stuck">{"".join(items)}</ul>'


def render_html(report: dict[str, Any]) -> str:
    """One self-contained page. Every value comes from `report`; GitHub text is escaped."""
    sections = []
    for metric in report["metrics"]:
        extra = ""
        if metric["id"] == "cycle":
            extra = f'<p class="note">{_esc(metric["queue_wait_line"])}</p>'
        if metric["id"] == "outcomes":
            note = (
                metric.get("note") or "The bad-outcome sample is large enough to share."
            )
            extra = (
                f'<p class="note">{_esc(note)}</p>'
                f"<h3>Stuck now, longer than {int(report['stuck_days'])} days</h3>"
                f"{_stuck_list(report)}"
            )
        sections.append(
            f'<section id="{_esc(metric["id"])}">'
            f"<h2>{_esc(metric['name'])}</h2>"
            f'<p class="points">Points at: {_esc(metric["points_at"])}</p>'
            f"{_table(metric)}{extra}</section>"
        )
    signal_section = (
        '<section id="signals"><h2>Signals</h2>'
        f'<p class="points">{_esc(report["signals"]["points_at"])}</p>'
        f"{_table(report['signals'])}</section>"
    )
    limits = "".join(f"<li>{_esc(item)}</li>" for item in report["limitations"])
    body = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Factory dashboard</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<main>",
        f'<p class="worst">{_esc(report["worst"]["line"])}</p>',
        (
            f'<p class="meta">As of {_esc(report["as_of"])} '
            f"({_esc(report['iso_week'])}). "
            "All-time includes this week. The baseline in the line above does not. "
            f"Stuck means longer than {int(report['stuck_days'])} days.</p>"
        ),
        "<h1>Factory dashboard</h1>",
        *sections,
        signal_section,
        "<footer>",
        "<h2>How the worst stage is chosen</h2>",
        f'<p class="rule">{_esc(report["rule"])}</p>',
        "<h2>Limits of this page</h2>",
        f"<ul>{limits}</ul>",
        "<p>Read-only. Standard library and gh. No model call. Nothing was posted.</p>",
        "</footer>",
        "</main>",
        "</body>",
        "</html>",
        "",
    ]
    return "\n".join(body)


def write_report(out: Path, report: dict[str, Any]) -> Path:
    if out.suffix.lower() == ".json":
        raise DashboardError("--out is the HTML file; the JSON is written beside it")
    page = render_html(report)
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    out.write_text(page, encoding="utf-8", newline="\n")
    json_path = out.with_suffix(".json")
    json_path.write_text(payload, encoding="utf-8", newline="\n")
    return json_path


# ---- entry point ------------------------------------------------------------------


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
