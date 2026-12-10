"""The Unusual cost section of the metrics report (docs/factory/README.md, "Metrics report")."""

from pathlib import Path

import pytest

from factory import metrics, unusual_cost

FIXTURES = Path(__file__).parent / "fixtures" / "metrics"


def _run(workflow, n, cost, attempt=1, issue=5, pr=7):
    return {
        "workflow": workflow,
        "run_id": n,
        "attempt": attempt,
        "issue": issue,
        "pr": pr,
        "repo": "o/r",
        "cost_usd": cost,
    }


def _baseline(workflow="implement", count=30):
    return [_run(workflow, i, 1.0 + (i % 3) * 0.1) for i in range(count)]


def test_a_run_over_the_threshold_is_listed_with_its_identity():
    out = unusual_cost.section(
        [*_baseline(), _run("implement", 999, 50.0, issue=11, pr=12)]
    )
    bullets = [line for line in out.splitlines() if line.startswith("- implement $")]
    assert len(bullets) == 1
    for part in (
        "$50.00",
        "issue #11",
        "pull request #12",
        "run 999",
        "attempt 1",
        "SD above",
    ):
        assert part in bullets[0]
    assert "https://github.com/o/r/pull/12" in bullets[0]
    assert unusual_cost.NONE_LISTED not in out


def test_a_threshold_flag_changes_what_is_listed():
    records = [*_baseline(), _run("implement", 999, 50.0)]
    assert unusual_cost.NONE_LISTED in unusual_cost.section(records, cost_sd=100)


def test_a_workflow_under_the_minimum_is_skipped_with_its_count():
    out = unusual_cost.section([*_baseline(count=4), _run("implement", 999, 500.0)])
    assert "implement skipped with 5 priced runs" in out
    assert unusual_cost.NONE_LISTED in out


def test_missing_and_zero_costs_are_counted_once_and_left_out_of_the_baseline():
    records = [
        *_baseline(),
        _run("implement", 900, None),
        _run("implement", 901, 0),
        _run("review", 902, None),
    ]
    out = unusual_cost.section(records)
    assert out.count("3 left-out runs") == 1
    assert "implement: 30 priced runs" in out
    assert "review skipped" not in out


def test_two_attempts_of_one_run_are_two_runs():
    records = [
        _run("implement", 1, 1.0, attempt=1),
        _run("implement", 1, 1.0, attempt=2),
    ]
    assert "implement skipped with 2 priced runs" in unusual_cost.section(records)


def test_the_table_stays_ahead_of_the_section(capsys):
    code = metrics.main(
        ["--fixtures", str(FIXTURES), "--backfill", str(FIXTURES / "backfill.jsonl")]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("| Ticket | Draft |")
    assert out.index("| Total (") < out.index("## Unusual cost")
    assert "6 left-out runs" in out
    for line in (
        "implement skipped with 4",
        "rework skipped with 2",
        "review skipped with 5",
    ):
        assert line in out
    assert out.rstrip().endswith("No unusual run.")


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
