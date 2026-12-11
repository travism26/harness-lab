"""The metrics report's Unusual cost section (docs/factory/README.md, "Metrics report").

Each workflow learns its usual cost on a log scale: `statistics.mean` and `statistics.stdev`
of the natural log of the cost of its priced Factory runs. A run is listed when its log cost is
strictly more than that mean plus `cost_sd` standard deviations. A workflow with fewer than
`min_runs` priced runs is skipped. A missing, zero, negative, or non-finite cost is counted on
one line and kept out of the baseline. A record with a blank workflow is ignored. Each attempt
is its own run.
"""

import math
import statistics

DEFAULT_COST_SD = 3.0
DEFAULT_MIN_COST_RUNS = 30
NONE_LISTED = "No unusual run."
_ORDER = ("implement", "rework", "review", "research")


def _priced(record: dict) -> bool:
    cost = record.get("cost_usd")
    return (
        isinstance(cost, (int, float))
        and not isinstance(cost, bool)
        and math.isfinite(cost)
        and cost > 0
    )


def _workflow(record: dict) -> str | None:
    name = record.get("workflow")
    if not isinstance(name, str):
        return None
    name = name.strip()
    return name or None


def _whole(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _threshold(value: float) -> str:
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def _link(repo: object, kind: str, number: int | None, attempt: int | None) -> str:
    if number is None:
        return "none"
    if not isinstance(repo, str) or not repo:
        return str(number)
    if kind == "issue":
        url = f"https://github.com/{repo}/issues/{number}"
    elif kind == "pr":
        url = f"https://github.com/{repo}/pull/{number}"
    else:
        url = f"https://github.com/{repo}/actions/runs/{number}"
        if attempt is not None and attempt > 1:
            url = f"{url}/attempts/{attempt}"
    return f"[{number}]({url})"


def _bullet(record: dict, distance: float) -> str:
    repo = record.get("repo")
    attempt = _whole(record.get("attempt"))
    shown = str(attempt) if attempt is not None else "none"
    return (
        f"- {record['workflow']} {record['cost_usd']:.6f}, "
        f"issue {_link(repo, 'issue', _whole(record.get('issue')), None)}, "
        f"pr {_link(repo, 'pr', _whole(record.get('pr')), None)}, "
        f"run {_link(repo, 'run', _whole(record.get('run_id')), attempt)}, "
        f"attempt {shown}, +{distance:.2f} sd"
    )


def _order(names: set[str]) -> list[str]:
    first = [name for name in _ORDER if name in names]
    rest = sorted(name for name in names if name not in _ORDER)
    return first + rest


def section(
    records: list[dict],
    cost_sd: float = DEFAULT_COST_SD,
    min_runs: int = DEFAULT_MIN_COST_RUNS,
) -> str:
    """The section as markdown, from the merged Run records."""
    left_out = 0
    by_workflow: dict[str, list[dict]] = {}
    for record in records:
        name = _workflow(record)
        if name is None:
            continue
        if _priced(record):
            by_workflow.setdefault(name, []).append(record)
        else:
            left_out += 1
    lines = [
        f"Left out of the cost baseline: {left_out} runs with a missing or zero cost."
    ]
    any_bullet = False
    for workflow in _order(set(by_workflow)):
        runs = by_workflow[workflow]
        count = len(runs)
        if count < min_runs:
            lines.append(
                f"{workflow}: skipped, {count} runs with a cost (minimum {min_runs})."
            )
            continue
        logs = [math.log(run["cost_usd"]) for run in runs]
        mean = statistics.mean(logs)
        sd = statistics.stdev(logs)
        if sd == 0:
            lines.append(f"{workflow}: no spread in log cost ({count} runs).")
            continue
        hits: list[tuple[float, dict]] = []
        for run, log in zip(runs, logs):
            if log > mean + cost_sd * sd:
                hits.append(((log - mean) / sd, run))
        if not hits:
            lines.append(
                f"{workflow}: no unusual run ({count} runs, "
                f"threshold {_threshold(cost_sd)} sd)."
            )
            continue
        hits.sort(
            key=lambda item: (
                -item[0],
                _whole(item[1].get("run_id")) or 0,
                _whole(item[1].get("attempt")) or 0,
            )
        )
        word = "run" if len(hits) == 1 else "runs"
        lines.append(
            f"{workflow}: {len(hits)} unusual {word} ({count} runs, "
            f"threshold {_threshold(cost_sd)} sd)."
        )
        lines.extend(_bullet(run, distance) for distance, run in hits)
        any_bullet = True
    if not any_bullet:
        lines.append(NONE_LISTED)
    return "\n".join(lines) + "\n"
