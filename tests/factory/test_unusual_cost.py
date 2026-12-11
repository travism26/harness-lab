"""The Unusual cost section of the metrics report (docs/factory/README.md, "Metrics report")."""

from pathlib import Path

import pytest

from factory import metrics, unusual_cost

FIXTURES = Path(__file__).parent / "fixtures" / "metrics"


def _run(workflow, n, cost, attempt=1, issue=5, pr=7, repo="o/r"):
    return {
        "workflow": workflow,
        "run_id": n,
        "attempt": attempt,
        "issue": issue,
        "pr": pr,
        "repo": repo,
        "cost_usd": cost,
    }


def _ties(cost=0.10, count=30):
    return [_run("implement", i, cost) for i in range(count)]


def test_a_run_over_the_threshold_is_listed_with_its_identity():
    records = [*_ties(), _run("implement", 999, 10.0, issue=11, pr=12, attempt=1)]
    out = unusual_cost.section(records)
    assert "implement: 1 unusual run (31 runs, threshold 3 sd)." in out
    bullets = [line for line in out.splitlines() if line.startswith("- implement ")]
    assert bullets == [
        (
            "- implement 10.000000, "
            "issue [11](https://github.com/o/r/issues/11), "
            "pr [12](https://github.com/o/r/pull/12), "
            "run [999](https://github.com/o/r/actions/runs/999), "
            "attempt 1, +5.39 sd"
        )
    ]
    assert "/attempts/" not in bullets[0]
    assert unusual_cost.NONE_LISTED not in out


def test_a_run_equal_to_the_line_stays_off_the_list():
    records = [*_ties(), _run("implement", 999, 10.0)]
    out = unusual_cost.section(records, cost_sd=5.4)
    assert "implement: no unusual run (31 runs, threshold 5.4 sd)." in out
    assert not any(line.startswith("- ") for line in out.splitlines())
    assert unusual_cost.NONE_LISTED in out


def test_a_workflow_under_the_minimum_is_skipped_with_its_count():
    out = unusual_cost.section(_ties(count=5))
    assert "implement: skipped, 5 runs with a cost (minimum 30)." in out
    assert unusual_cost.NONE_LISTED in out


def test_missing_zero_and_non_finite_costs_are_counted_once_and_left_out():
    records = [
        *_ties(),
        _run("implement", 900, None),
        _run("implement", 901, 0),
        _run("review", 902, -1),
        _run("review", 903, float("nan")),
        {"workflow": "review", "cost_usd": True},
        {"workflow": "  ", "cost_usd": None},
        {"cost_usd": 4},
    ]
    out = unusual_cost.section(records)
    assert "Left out of the cost baseline: 5 runs with a missing or zero cost." in out
    assert "implement: no spread in log cost (30 runs)." in out
    assert "review" not in out


def test_two_attempts_of_one_run_are_two_runs_and_the_dear_one_is_listed():
    records = [
        *_ties(count=29),
        _run("implement", 7, 0.10, attempt=1),
        _run("implement", 7, 10.0, attempt=2, issue=None, pr=None),
    ]
    out = unusual_cost.section(records)
    bullets = [line for line in out.splitlines() if line.startswith("- ")]
    assert len(bullets) == 1
    assert "attempt 2, +5.39 sd" in bullets[0]
    assert "https://github.com/o/r/actions/runs/7/attempts/2" in bullets[0]
    assert "issue none" in bullets[0] and "pr none" in bullets[0]


def test_equal_costs_say_there_is_no_spread():
    out = unusual_cost.section(_ties(cost=1.0))
    assert "implement: no spread in log cost (30 runs)." in out
    assert unusual_cost.NONE_LISTED in out


def test_a_cheaper_run_stays_off_when_only_the_dearer_one_qualifies():
    records = [*_ties(), _run("implement", 999, 10.0)]
    out = unusual_cost.section(records)
    assert out.count("0.100000") == 0
    assert "10.000000" in out


def test_workflows_are_ordered_and_an_unknown_name_comes_last():
    records = _ties(count=2) + [
        _run("review", 1, 1),
        _run("audit", 2, 1),
        _run("rework", 3, 1),
    ]
    out = unusual_cost.section(records, min_runs=30)
    lines = [
        line
        for line in out.splitlines()
        if line.startswith(("implement", "rework", "review", "audit"))
    ]
    assert lines == [
        "implement: skipped, 2 runs with a cost (minimum 30).",
        "rework: skipped, 1 runs with a cost (minimum 30).",
        "review: skipped, 1 runs with a cost (minimum 30).",
        "audit: skipped, 1 runs with a cost (minimum 30).",
    ]
    assert "research" not in out


def test_bullets_sort_by_distance_then_run_then_attempt():
    records = [
        *_ties(count=28),
        _run("implement", 4, 10.0, attempt=2),
        _run("implement", 4, 12.0, attempt=1),
        _run("implement", 3, 12.0, attempt=1),
    ]
    out = unusual_cost.section(records, cost_sd=1)
    bullets = [line for line in out.splitlines() if line.startswith("- ")]
    runs = [line.split("run ", 1)[1].split(",", 1)[0] for line in bullets]
    assert runs == [
        "[3](https://github.com/o/r/actions/runs/3)",
        "[4](https://github.com/o/r/actions/runs/4)",
        "[4](https://github.com/o/r/actions/runs/4/attempts/2)",
    ]


def test_a_number_without_a_repo_is_not_a_link():
    out = unusual_cost.section([*_ties(), _run("implement", 999, 10.0, repo=None)])
    assert "run 999" in out
    assert "https://" not in out


def test_the_table_stays_ahead_of_the_section(capsys):
    code = metrics.main(
        ["--fixtures", str(FIXTURES), "--backfill", str(FIXTURES / "backfill.jsonl")]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("| Ticket | Draft |")
    header = out.split("Left out of the cost baseline:", 1)[0]
    assert "| Total (" in header
    assert header.rstrip().endswith("|")
    assert "Left out of the cost baseline: 6 runs with a missing or zero cost." in out
    for line in (
        "implement: skipped, 4 runs with a cost (minimum 30).",
        "rework: skipped, 2 runs with a cost (minimum 30).",
        "review: skipped, 5 runs with a cost (minimum 30).",
    ):
        assert line in out
    assert out.rstrip().endswith("No unusual run.")
    assert "## Unusual cost" not in out
    assert "priced runs" not in out


@pytest.mark.parametrize(
    "flag",
    [
        ["--cost-sd", "0"],
        ["--cost-sd", "x"],
        ["--min-cost-runs", "1"],
        ["--min-cost-runs", "2.5"],
    ],
)
def test_a_bad_flag_exits_non_zero_and_prints_no_report(capsys, flag):
    with pytest.raises(SystemExit) as exit_:
        metrics.main(["--fixtures", str(FIXTURES), *flag])
    assert exit_.value.code != 0
    assert capsys.readouterr().out == ""
