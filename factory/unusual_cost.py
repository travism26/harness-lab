"""The metrics report's Unusual cost section (docs/factory/README.md, "Metrics report").

Each workflow learns its usual cost on a log scale: the mean and standard deviation of the natural
log of the cost of its priced Factory runs. A run more than `cost_sd` standard deviations above
the mean is listed. A workflow with fewer than `min_runs` priced runs is skipped, with its count.
A missing or zero cost is counted once, on one line, and kept out of the baseline. Each attempt
is its own run, as the merged Run records already key them by run id plus attempt.
"""

import math
import statistics

DEFAULT_COST_SD = 3.0
DEFAULT_MIN_COST_RUNS = 30
NONE_LISTED = "No unusual run."


def _priced(record: dict) -> bool:
    cost = record.get("cost_usd")
    return (
        isinstance(cost, (int, float))
        and not isinstance(cost, bool)
        and math.isfinite(cost)
        and cost > 0
    )


def _links(record: dict) -> str:
    repo = record.get("repo")
    if not repo:
        return "no links"
    base = f"https://github.com/{repo}"
    links = []
    if record.get("issue"):
        links.append(f"{base}/issues/{record['issue']}")
    if record.get("pr"):
        links.append(f"{base}/pull/{record['pr']}")
    if record.get("run_id"):
        links.append(
            f"{base}/actions/runs/{record['run_id']}/attempts/{record.get('attempt') or 1}"
        )
    return ", ".join(links) or "no links"


def _ref(prefix: str, number) -> str:
    return f"{prefix}{number}" if number else "none"


def section(
    records: list[dict],
    cost_sd: float = DEFAULT_COST_SD,
    min_runs: int = DEFAULT_MIN_COST_RUNS,
) -> str:
    """The section as markdown, from the merged Run records."""
    left_out = sum(1 for r in records if not _priced(r))
    lines = [
        "## Unusual cost",
        "",
        f"{left_out} left-out runs (missing or zero cost, not in any average).",
    ]
    bullets = []
    by_workflow: dict[str, list[dict]] = {}
    for r in records:
        if _priced(r):
            by_workflow.setdefault(str(r.get("workflow")), []).append(r)
    for workflow in sorted(by_workflow):
        runs = by_workflow[workflow]
        if len(runs) < min_runs:
            lines.append(
                f"- {workflow} skipped with {len(runs)} priced runs (minimum {min_runs})."
            )
            continue
        logs = [math.log(r["cost_usd"]) for r in runs]
        mean, sd = statistics.fmean(logs), statistics.stdev(logs)
        lines.append(
            f"- {workflow}: {len(runs)} priced runs, usual cost ${math.exp(mean):.2f}."
        )
        if sd == 0:
            continue
        for r, log in zip(runs, logs):
            distance = (log - mean) / sd
            if distance > cost_sd:
                bullets.append(
                    f"- {workflow} ${r['cost_usd']:.2f}, issue {_ref('#', r.get('issue'))}, "
                    f"pull request {_ref('#', r.get('pr'))}, run {r.get('run_id')} "
                    f"attempt {r.get('attempt')}, {distance:.1f} SD above usual "
                    f"(threshold {cost_sd:g}), {_links(r)}"
                )
    lines.append("")
    lines.extend(bullets or [NONE_LISTED])
    return "\n".join(lines) + "\n"
