"""The shadow risk fixture report (docs/factory/README.md), tested at `main`. No model call, no gh."""

import json
import shutil
from pathlib import Path

import pytest

from factory import impact_backtest, shadow_risk

KNOWN = Path(__file__).parent / "fixtures" / "shadow-risk" / "known"
BACKTEST = Path(__file__).parent / "fixtures" / "impact-backtest"


def run(capsys, *argv):
    code = shadow_risk.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def copy(tmp_path):
    target = tmp_path / "fx"
    shutil.copytree(KNOWN, target)
    return target


def test_three_pr_table_is_exact(capsys):
    code, out, err = run(capsys, "--fixtures", str(KNOWN))
    assert code == 0 and err == ""
    assert out.split("\n## Summary")[0] == (
        "| PR | Merged | Impact | Outcome | Imp | Ver | Aln | Err | Rlb | Grade |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| #9401 | 2026-03-02T00:00:00Z | low | reverted | 0 | 0 | 1 | 0 | 0 | low |\n"
        "| #9402 | 2026-03-04T00:00:00Z | medium | none | 1 | 1 | 0 | 1 | 0 | medium |\n"
        "| #9403 | 2026-03-06T00:00:00Z | high | followup_fix | 2 | 1 | 0 | 1 | 1 | high |\n"
    )
    assert "| low | 1 | 1 | 0 | 1 | 0 | 0 | 1 | 1 | 0 | 1 | 0 | 0 |" in out
    assert "| high | 1 | 0 | 1 | 1 | 0 | 0 | 1 | 0 | 1 | 1 | 0 | 0 |" in out
    assert (
        "Low comparison: bad outcomes among low shadow grades 1/1; "
        "among low Impact levels 1/1." in out
    )
    assert "Usage: 3 PRs, model haiku, limit 30" in out and "cost_usd 0.0000" in out
    assert (
        out.rstrip().splitlines()[-1].startswith("Grade: high when any criterion is 2")
    )
    assert "## Rubric v1" in out


def test_limit_keeps_newest_and_prints_oldest_first(capsys):
    code, out, _ = run(capsys, "--fixtures", str(KNOWN), "--limit", "2")
    assert code == 0
    assert "#9401" not in out.split("## Summary")[0]
    assert out.index("#9402") < out.index("#9403")
    assert "Usage: 2 PRs" in out and "limit 2" in out


@pytest.mark.parametrize(
    "scores, expected",
    [
        ((0, 0, 0, 0, 0), "low"),
        ((1, 1, 0, 0, 0), "low"),
        ((1, 1, 1, 0, 0), "medium"),
        ((1, 1, 1, 1, 1), "medium"),
        ((0, 0, 2, 0, 0), "high"),
    ],
)
def test_grade_rule(scores, expected):
    assert shadow_risk.grade(scores) == expected


def test_unknown_outcome_is_never_none(monkeypatch, capsys):
    monkeypatch.setattr(impact_backtest, "label", lambda row, prs, subjects: None)
    code, out, _ = run(capsys, "--fixtures", str(KNOWN))
    assert code == 0
    assert "| unknown |" in out and "| none |" not in out
    # unknown counts in neither bad nor none
    assert "| medium | 1 | 0 | 0 | 0 | 0 | 1 |" in out


def test_non_factory_followup_counts(capsys):
    _, out, _ = run(capsys, "--fixtures", str(KNOWN))
    assert "| #9403 | 2026-03-06T00:00:00Z | high | followup_fix |" in out


def test_factory_flag_defaults_and_backtest_fixtures_load():
    for name in ("known", "small"):
        prs, _ = impact_backtest.read_fixtures(BACKTEST / name)
        assert all(
            p.head_ref == "" and p.author == "" and p.factory is False for p in prs
        )


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        {
            "impact": 3,
            "verification": 0,
            "alignment": 0,
            "error_detection": 0,
            "rollback_cost": 0,
        },
        {
            "impact": -1,
            "verification": 0,
            "alignment": 0,
            "error_detection": 0,
            "rollback_cost": 0,
        },
        {
            "impact": True,
            "verification": 0,
            "alignment": 0,
            "error_detection": 0,
            "rollback_cost": 0,
        },
        {"impact": 0},
    ],
)
def test_bad_reply_exits_1(tmp_path, capsys, reply):
    fx = copy(tmp_path)
    judgements = json.loads((fx / "judgements.json").read_text())
    judgements["9401"] = reply
    (fx / "judgements.json").write_text(json.dumps(judgements))
    code, out, err = run(capsys, "--fixtures", str(fx))
    assert code == 1 and out == "" and err.startswith("error:")


def test_missing_and_token_fixtures_exit_1(tmp_path, capsys):
    assert run(capsys, "--fixtures", str(tmp_path / "nope"))[0] == 1
    fx = copy(tmp_path)
    (fx / "judgements.json").unlink()
    code, out, err = run(capsys, "--fixtures", str(fx))
    assert code == 1 and out == "" and "judgements.json" in err
    fx = copy(tmp_path / "again") if False else None
    other = tmp_path / "tok"
    shutil.copytree(KNOWN, other)
    (other / "diffs" / "9401.diff").write_text("ghp_" + "a" * 36)
    code, out, err = run(capsys, "--fixtures", str(other))
    assert code == 1 and out == "" and "token-shaped" in err


def test_fixtures_flag_is_required(capsys):
    with pytest.raises(SystemExit):
        shadow_risk.main([])
