"""Factory stage labels and the worst-stage rule.

Tie-break order for the worst-stage line: the priorities below, then the name.
A failing check uses JOB_PRIORITY and then the job name, so names sort after CI
and before rework. The rule text is docs/factory/README.md, "Factory dashboard".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from factory.dashboard_time import clock, median_seconds, parse_time
from factory.metrics import percent
from factory.review_pr import REWORK_LABELS, STOPPED_LABELS, rework_round
from factory.switch_rule import is_factory_app
from factory.ticket import (
    FAILED_LABELS,
    PROGRESS_LABELS,
    RUN_LOCAL_LABEL,
    START_LABEL,
)

MIN_SAMPLES = 3
APPROVAL_LABELS = ("ready-for-agent", "owner:implement", "builder:spec-ready")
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
    """Seconds from `ready-for-agent`, `builder:spec-ready`, or `owner:implement`
    to the bot's `factory:start`.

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


@dataclass(frozen=True)
class StageSample:
    """One stage's this-week observations and its baseline (every earlier week).

    `kind` is `higher`, `lower`, `job`, or `duration`.
    """

    name: str
    priority: int
    kind: str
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
