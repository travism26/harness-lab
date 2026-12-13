"""The Impact backtest (docs/factory/README.md, "Impact backtest"), tested at its entry point:
a fixtures directory in, a markdown report and an exit code out."""

import json
import subprocess
from pathlib import Path

import pytest

from factory import impact, impact_backtest

FIXTURES = Path(__file__).parent / "fixtures" / "impact-backtest"
C = "factory/claude.py"


def _run(capsys, *argv):
    code = impact_backtest.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _pr(number, state="merged", created="2026-01-01T00:00:00Z", merged=None, **kw):
    base = {
        "number": number,
        "title": "Thing",
        "body": "Thing.",
        "state": state,
        "created_at": created,
        "merged_at": merged,
        "files": [C],
    }
    base.update(kw)
    return base


def _write(tmp_path, prs, subjects):
    (tmp_path / "prs.json").write_text(json.dumps(prs))
    (tmp_path / "main-subjects.json").write_text(json.dumps(subjects))
    return str(tmp_path)


def _outcomes(out):
    return {
        line.split("|")[1].strip(): line.split("|")[4].strip()
        for line in out.splitlines()
        if line.startswith("| #")
    }


@pytest.mark.parametrize("name", ["known", "small"])
def test_golden(capsys, name):
    code, out, _ = _run(capsys, "--fixtures", str(FIXTURES / name))
    assert code == 0
    assert out == (FIXTURES / name / "golden.md").read_text()


def test_small_has_no_share(capsys):
    _, out, _ = _run(capsys, "--fixtures", str(FIXTURES / "small"))
    assert "Sample too small (minimum 5)." in out
    assert "%" not in out
    assert "Of those" not in out


def _bad(n):
    prs = [
        _pr(9000 + i, merged=f"2026-01-0{i + 1}T00:00:00Z", files=[f"p{i}.md"])
        for i in range(n)
    ]
    return prs, [f'Revert "x (#{9000 + i})"' for i in range(n)]


def test_four_bad_is_too_small_and_five_has_share(capsys, tmp_path):
    _, out, _ = _run(capsys, "--fixtures", _write(tmp_path, *_bad(4)))
    assert "Bad outcomes: 4." in out and "Sample too small" in out
    _, out, _ = _run(capsys, "--fixtures", _write(tmp_path, *_bad(5)))
    assert "Bad outcomes: 5." in out
    assert "Of those: high 0/5 (0%), medium 0/5 (0%), low 5/5 (100%)." in out


def test_revert_needs_exact_number(capsys, tmp_path):
    d = _write(
        tmp_path, [_pr(9101, merged="2026-01-01T00:00:00Z")], ['Revert "N (#91010)"']
    )
    _, out, _ = _run(capsys, "--fixtures", d)
    assert _outcomes(out) == {"#9101": "none"}
    d = _write(
        tmp_path, [_pr(9, merged="2026-01-01T00:00:00Z")], ["Revert the flag, see #9"]
    )
    _, out, _ = _run(capsys, "--fixtures", d)
    assert _outcomes(out) == {"#9": "reverted"}
    d = _write(
        tmp_path, [_pr(9, merged="2026-01-01T00:00:00Z")], ["revert #9", "Add #9"]
    )
    _, out, _ = _run(capsys, "--fixtures", d)
    assert _outcomes(out) == {"#9": "none"}


def test_followup_window_edges(capsys, tmp_path):
    merged = "2026-01-01T00:00:00Z"
    cases = {
        "2026-01-15T00:00:00Z": "followup_fix",
        "2026-01-15T00:00:01Z": "none",
        "2026-01-01T00:00:00Z": "none",
    }
    for created, want in cases.items():
        prs = [_pr(1, merged=merged), _pr(2, "open", created, title="Fix it")]
        _, out, _ = _run(capsys, "--fixtures", _write(tmp_path, prs, []))
        assert _outcomes(out) == {"#1": want}, created


def test_followup_needs_word_or_number_and_path(capsys, tmp_path):
    merged = "2026-01-01T00:00:00Z"
    later = "2026-01-02T00:00:00Z"
    cases = [
        ({"title": "prefix"}, "none"),
        ({"title": "Fixing it"}, "followup_fix"),
        ({"title": "Note", "body": "See #1"}, "followup_fix"),
        ({"title": "Note", "body": "See #10"}, "none"),
        ({"title": "Fix", "files": ["other.md"]}, "none"),
        ({"title": "Fix", "state": "closed"}, "none"),
    ]
    for kw, want in cases:
        kw.setdefault("state", "open")
        prs = [_pr(1, merged=merged), _pr(2, created=later, **kw)]
        _, out, _ = _run(capsys, "--fixtures", _write(tmp_path, prs, []))
        assert _outcomes(out) == {"#1": want}, kw


def test_level_comes_from_classify(capsys, monkeypatch):
    seen = []

    def stand_in(paths, rules):
        seen.append(list(paths))
        return impact.Impact("high", len(paths), 0, False, ())

    monkeypatch.setattr(impact_backtest, "classify", stand_in)
    _, out, _ = _run(capsys, "--fixtures", str(FIXTURES / "known"))
    levels = {
        line.split("|")[3].strip()
        for line in out.splitlines()
        if line.startswith("| #")
    }
    assert levels == {"high"}
    assert ["docs/agents/domain.md"] in seen
    monkeypatch.undo()
    _, out, _ = _run(capsys, "--fixtures", str(FIXTURES / "known"))
    assert "| #9103 | 2026-01-03T00:00:00Z | medium |" in out


def test_fixtures_need_no_subprocess_or_client(capsys, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("must not be called")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(impact_backtest, "GitHub", boom)
    code, _, _ = _run(capsys, "--fixtures", str(FIXTURES / "known"))
    assert code == 0


def test_token_shaped_fixture_is_refused(capsys, tmp_path):
    d = _write(
        tmp_path, [_pr(1, merged="2026-01-01T00:00:00Z", body="ghp_" + "a" * 36)], []
    )
    code, out, err = _run(capsys, "--fixtures", d)
    assert code == 1 and out == "" and "token-shaped" in err


def test_missing_fixture_exits_1(capsys, tmp_path):
    code, out, err = _run(capsys, "--fixtures", str(tmp_path))
    assert code == 1 and out == "" and err


def test_flags_are_exclusive_and_required(capsys):
    for argv in ([], ["--repo", "a/b", "--fixtures", "x"]):
        with pytest.raises(SystemExit):
            impact_backtest.main(argv)
    capsys.readouterr()
