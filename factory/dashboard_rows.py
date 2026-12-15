"""Weekly table cells: a rate, a count, or a duration, plus the all-time value.

The baseline for the worst-stage line is not a column here. All-time includes
the current week; the baseline pools only the earlier weeks.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from factory.dashboard_stage import DURATION_STAGES
from factory.dashboard_time import (
    clock,
    duration_text,
    median_seconds,
    week_id_from_parts,
)
from factory.metrics import _rate as rate_text


def _by_week(
    pairs: Sequence[tuple[tuple[int, int], int]],
) -> dict[str, tuple[int, int]]:
    grouped: dict[str, list[int]] = {}
    for week, hit in pairs:
        grouped.setdefault(week_id_from_parts(week), []).append(hit)
    return {week: (sum(hits), len(hits)) for week, hits in grouped.items()}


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
