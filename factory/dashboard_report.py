"""Turn clipped Ticket views into the dashboard's computed values.

Weekly buckets and the worst stage come from factory/dashboard_rows.py and
factory/dashboard_stage.py. Outcome labels are factory/impact_backtest.py.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from factory import metrics, signals
from factory.dashboard_load import TicketView, _clip_outcomes
from factory.dashboard_rows import _count_row, _duration_row, _rate_row, _row, _slowest
from factory.dashboard_stage import (
    JOB_PRIORITY,
    MIN_SAMPLES,
    POINTS_AT,
    RULE,
    bot_label_hits,
    choose_worst,
    current_stage,
    duration_sample,
    queue_wait_seconds,
    rate_sample,
)
from factory.dashboard_time import (
    iso_parts,
    parse_time,
    week_id,
    week_id_from_parts,
    week_span,
)
from factory.impact_backtest import MIN_BAD_OUTCOMES, PullRequest, label
from factory.record import REASONS
from factory.review_pr import LEGACY_STOPPED_LABEL
from factory.switch_rule import is_factory_app

FAIL_REASONS = ("check-failed", "no-change", "publish-failed", "cancelled")
KNOWN_SIGNAL_KINDS = tuple(kind for kind, _ in signals.EVENT_PHRASES)
_KIND_RE = re.compile(r"^- Kind: ([a-z0-9-]+)$", re.MULTILINE)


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
    run = facts.first_ci_run()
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
