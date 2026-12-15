"""ISO weeks and durations.

Share rounding stays in factory/metrics.py (`percent` and `_rate`). Durations
here extend that clock past one hour, which the metrics table does not.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta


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


def week_id_from_parts(parts: tuple[int, int]) -> str:
    return f"{parts[0]}-W{parts[1]:02d}"
