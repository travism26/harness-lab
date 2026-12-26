"""The factory dashboard (docs/factory/README.md, "Factory dashboard").

A fixtures directory and a fixed --as-of in, HTML and JSON out. The JSON matches
the golden file byte for byte, and a second run matches the first.
"""

import json
from pathlib import Path

import pytest

from factory import dashboard, impact_backtest

FIXTURES = Path(__file__).parent / "fixtures" / "dashboard"
GOLDEN = FIXTURES / "dashboard.json"
BACKFILL = FIXTURES / "backfill.jsonl"
AS_OF = "2026-12-10"
BOT = "travism26-factory[bot]"
OWNER = "travism26"


def _run(capsys, *argv):
    code = dashboard.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _args(*extra):
    return [
        "--fixtures",
        str(FIXTURES),
        "--as-of",
        AS_OF,
        "--backfill",
        str(BACKFILL),
        *extra,
    ]


def _row(report, metric_id, label):
    metric = next(item for item in report["metrics"] if item["id"] == metric_id)
    return next(item for item in metric["rows"] if item["label"] == label)


def _week(row, iso_week):
    return next(cell["value"] for cell in row["weeks"] if cell["iso_week"] == iso_week)


def _event(name, when, login, kind="labeled"):
    return {
        "event": kind,
        "label": {"name": name},
        "actor": {"login": login},
        "created_at": when,
    }


def _marker(record):
    return "<!-- factory:run " + json.dumps(record) + " -->"


def _record(**fields):
    base = {
        "schema": 1,
        "attempt": 1,
        "repo": "travism26/harness-lab",
        "outcome": "ok",
        "reason": None,
        "verdict": None,
    }
    base.update(fields)
    return base


def test_golden_json_and_a_second_run_match_byte_for_byte(tmp_path, capsys):
    first = tmp_path / "once.html"
    second = tmp_path / "twice.html"
    code, _, err = _run(capsys, *_args("--out", str(first)))
    assert code == 0, err
    code, _, err = _run(capsys, *_args("--out", str(second)))
    assert code == 0, err
    assert first.with_suffix(".json").read_bytes() == GOLDEN.read_bytes()
    assert (
        second.with_suffix(".json").read_bytes()
        == first.with_suffix(".json").read_bytes()
    )
    assert second.read_bytes() == first.read_bytes()


def test_html_shows_every_value_the_worst_line_and_escaped_text(tmp_path, capsys):
    out = tmp_path / "page.html"
    code, _, err = _run(capsys, *_args("--out", str(out)))
    assert code == 0, err
    report = json.loads(out.with_suffix(".json").read_text())
    page = out.read_text()
    line = report["worst"]["line"]
    assert line == (
        "Worst stage this week: first-pass Review 40%, baseline 62% (weeks 48-49)"
    )
    assert page.count(line) == 1
    assert page.index(line) < page.index("<h2>")
    assert _row(report, "first-pass", "First Review PASS")["all_time"] == "7/13 (54%)"
    assert (
        _week(_row(report, "first-pass", "First Review PASS"), "2026-W50")
        == "2/5 (40%)"
    )
    assert _week(_row(report, "implement", "Drafts opened"), "2026-W47") == "2/3 (67%)"
    assert _week(_row(report, "implement", "Drafts opened"), "2026-W50") == "5/5 (100%)"
    assert _row(report, "implement", "Drafts opened")["all_time"] == "16/17 (94%)"
    assert _week(_row(report, "rework", "Rework rounds per draft"), "2026-W48") == (
        "2 rounds / 4 drafts"
    )
    assert _week(_row(report, "rework", "Stopped"), "2026-W48") == "1/4 (25%)"
    assert _week(_row(report, "ci", "factory tests"), "2026-W50") == "1/6 (17%)"
    assert report["metrics"][4]["queue_wait_missing"] == 1
    assert _week(_row(report, "cycle", "queue wait"), "2026-W48") == (
        "5m 00s median, 5m 00s p90 (n=3)"
    )
    assert _week(_row(report, "cycle", "queue wait"), "2026-W50") == (
        "5m 30s median, 5m 30s p90 (n=5)"
    )
    for metric in report["metrics"]:
        assert metric["points_at"] in page
        for row in metric["rows"]:
            assert row["all_time"] in page
            for cell in row["weeks"]:
                assert cell["value"] in page
    assert "issue #433 ready-for-human 20 days" in page
    assert "issue #434 in-progress 9 days" in page
    assert "PR #531 (issue #431) factory:rework 4 days" in page
    stuck = page.split('id="stuck"', 1)[1].split("</ul>", 1)[0]
    assert "#432" not in stuck
    assert "check &lt;project&gt; &amp; &quot;quotes&quot;" in page
    assert "check <project>" not in page
    raw = page + out.with_suffix(".json").read_text()
    for secret in (
        "TITLE_SHOULD_NOT_LEAK",
        "REVIEW_SHOULD_NOT_LEAK",
        "SIGNAL_SHOULD_NOT_LEAK",
        "SUBJECT_SHOULD_NOT_LEAK",
        "<script>",
    ):
        assert secret not in raw
    assert "implement-failed" in page
    assert _row(report, "outcomes", "reverted")["all_time"] == "1"
    assert _row(report, "outcomes", "followup_fix")["all_time"] == "1"
    assert "Sample too small (minimum 5)." in page


def test_stuck_days_uses_as_of_and_the_threshold(tmp_path, capsys):
    out = tmp_path / "page.html"
    code, _, err = _run(capsys, *_args("--stuck-days", "4", "--out", str(out)))
    assert code == 0, err
    stuck = json.loads(out.with_suffix(".json").read_text())["stuck"]
    assert [item["number"] for item in stuck] == [433, 434]
    code, _, err = _run(capsys, *_args("--stuck-days", "20", "--out", str(out)))
    assert code == 0, err
    assert json.loads(out.with_suffix(".json").read_text())["stuck"] == []


def test_the_clock_is_as_of_not_today(tmp_path, capsys):
    """A review, a failure and a label removal the day after --as-of do not count."""
    folder = tmp_path / "fx" / "ticket-7"
    folder.mkdir(parents=True)
    success = _record(
        ts="2026-12-01T12:00:00Z", workflow="implement", run_id=1, issue=7, pr=70
    )
    failure = _record(
        ts="2026-12-11T12:00:00Z",
        workflow="implement",
        run_id=2,
        issue=7,
        pr=None,
        outcome="fail",
        reason="check-failed",
    )
    review = _record(
        ts="2026-12-11T13:00:00Z",
        workflow="review",
        run_id=3,
        issue=7,
        pr=70,
        verdict="PASS",
    )
    (folder / "issue-comments.json").write_text(
        json.dumps(
            [
                {
                    "id": 1,
                    "user": {"login": BOT},
                    "created_at": "2026-12-01T09:00:00Z",
                    "issue_url": "https://api.github.com/repos/travism26/harness-lab/issues/7",
                    "body": "The factory started this Ticket.\n",
                },
                {
                    "id": 2,
                    "user": {"login": BOT},
                    "created_at": "2026-12-01T12:00:00Z",
                    "body": "opened\n" + _marker(success),
                },
                {
                    "id": 3,
                    "user": {"login": BOT},
                    "created_at": "2026-12-11T12:00:00Z",
                    "body": "failed\n" + _marker(failure),
                },
            ]
        )
    )
    (folder / "issue-timeline.json").write_text(
        json.dumps(
            [
                _event("factory-failed", "2026-12-01T08:00:00Z", BOT),
                _event("factory-failed", "2026-12-01T08:30:00Z", BOT, "unlabeled"),
                _event("factory:failed", "2026-12-01T08:40:00Z", OWNER),
                _event("factory:in-progress", "2026-12-01T10:00:00Z", BOT),
                _event("factory:in-progress", "2026-12-11T10:00:00Z", BOT, "unlabeled"),
            ]
        )
    )
    (folder / "issue.json").write_text(
        json.dumps({"state": "closed", "closed_at": "2026-12-11T00:00:00Z"})
    )
    (folder / "pr.json").write_text(
        json.dumps(
            {
                "number": 70,
                "state": "open",
                "created_at": "2026-12-01T12:05:00Z",
                "merged_at": None,
            }
        )
    )
    (folder / "pr-comments.json").write_text(
        json.dumps(
            [
                {
                    "id": 4,
                    "user": {"login": BOT},
                    "created_at": "2026-12-11T13:00:00Z",
                    "body": "REVIEW_SHOULD_NOT_LEAK\n" + _marker(review),
                }
            ]
        )
    )
    (folder / "pr-timeline.json").write_text("[]")
    (folder / "pr-commits.json").write_text("[]")
    out = tmp_path / "page.html"
    code, _, err = _run(
        capsys,
        "--fixtures",
        str(tmp_path / "fx"),
        "--as-of",
        AS_OF,
        "--out",
        str(out),
    )
    assert code == 0, err
    report = json.loads(out.with_suffix(".json").read_text())
    assert _row(report, "first-pass", "First Review PASS")["all_time"] == "n/a"
    assert _row(report, "implement", "check-failed")["all_time"] == "0"
    assert _row(report, "implement", "factory:failed")["all_time"] == "1"
    assert report["stuck"] == [
        {
            "age_days": 9,
            "issue": 7,
            "kind": "issue",
            "label": "factory:in-progress",
            "number": 7,
            "pr": 70,
        }
    ]
    assert "REVIEW_SHOULD_NOT_LEAK" not in out.read_text()


def test_a_draft_is_counted_in_the_claim_week_and_the_review_in_its_own(
    tmp_path, capsys
):
    folder = tmp_path / "fx" / "ticket-8"
    folder.mkdir(parents=True)
    opened = _record(
        ts="2026-11-24T12:00:00Z", workflow="implement", run_id=8, issue=8, pr=80
    )
    review = _record(
        ts="2026-12-01T13:00:00Z",
        workflow="review",
        run_id=9,
        issue=8,
        pr=80,
        verdict="PASS",
    )
    (folder / "issue-comments.json").write_text(
        json.dumps(
            [
                {
                    "id": 1,
                    "user": {"login": BOT},
                    "created_at": "2026-11-24T09:00:00Z",
                    "issue_url": "https://api.github.com/repos/travism26/harness-lab/issues/8",
                    "body": "The factory started this Ticket.\n",
                },
                {
                    "id": 2,
                    "user": {"login": BOT},
                    "created_at": "2026-11-24T12:00:00Z",
                    "body": _marker(opened),
                },
            ]
        )
    )
    (folder / "issue-timeline.json").write_text("[]")
    (folder / "issue.json").write_text(json.dumps({"state": "open", "closed_at": None}))
    (folder / "pr.json").write_text(
        json.dumps(
            {
                "number": 80,
                "state": "open",
                "created_at": "2026-12-01T12:00:00Z",
                "merged_at": None,
            }
        )
    )
    (folder / "pr-comments.json").write_text(
        json.dumps(
            [
                {
                    "id": 3,
                    "user": {"login": BOT},
                    "created_at": "2026-12-01T13:00:00Z",
                    "body": _marker(review),
                }
            ]
        )
    )
    (folder / "pr-timeline.json").write_text("[]")
    out = tmp_path / "page.html"
    code, _, err = _run(
        capsys,
        "--fixtures",
        str(tmp_path / "fx"),
        "--as-of",
        AS_OF,
        "--out",
        str(out),
    )
    assert code == 0, err
    report = json.loads(out.with_suffix(".json").read_text())
    opened_row = _row(report, "implement", "Drafts opened")
    review_row = _row(report, "first-pass", "First Review PASS")
    assert _week(opened_row, "2026-W48") == "1/1 (100%)"
    assert _week(review_row, "2026-W48") == "n/a"
    assert _week(review_row, "2026-W49") == "1/1 (100%)"


def test_worst_stage_rule():
    baseline = ((2026, 48), (2026, 49))
    first = dashboard.StageSample(
        "first-pass Review", 0, "higher", 2, 5, 5, 8, base_weeks=baseline
    )
    assert dashboard.stage_score(first) == 22
    chosen = dashboard.choose_worst([first], 50)
    assert chosen["line"] == (
        "Worst stage this week: first-pass Review 40%, baseline 62% (weeks 48-49)"
    )
    slow = dashboard.StageSample(
        "start to draft",
        10,
        "duration",
        0,
        3,
        0,
        3,
        this_values=(660, 660, 660),
        base_values=(600, 600, 600),
        base_weeks=baseline,
    )
    assert dashboard.stage_score(slow) == 10
    assert dashboard.choose_worst([slow, first], 50)["stage"] == "first-pass Review"
    tied = dashboard.StageSample(
        "CI first run", 3, "higher", 2, 5, 5, 8, base_weeks=((2026, 48),)
    )
    assert dashboard.choose_worst([tied, first], 50)["stage"] == "first-pass Review"
    alpha = dashboard.StageSample(
        "alpha", 4, "job", 2, 4, 0, 4, base_weeks=((2026, 48),)
    )
    zebra = dashboard.StageSample(
        "zebra", 4, "job", 2, 4, 0, 4, base_weeks=((2026, 48),)
    )
    assert dashboard.choose_worst([zebra, alpha], 50)["stage"] == "alpha"
    assert dashboard.choose_worst([zebra, alpha], 50)["line"].startswith(
        "Worst stage this week: alpha 50% failed, baseline 0% failed (week 48)"
    )
    thin = dashboard.StageSample("first-pass Review", 0, "higher", 1, 2, 1, 2)
    assert dashboard.choose_worst([thin], 50)["status"] == "too-little-data"
    better = dashboard.StageSample(
        "first-pass Review", 0, "higher", 8, 8, 5, 8, base_weeks=((2026, 48),)
    )
    assert dashboard.choose_worst([better], 50)["status"] == "none-worse"
    assert dashboard.format_week_span([(2025, 52), (2026, 1)]) == (
        "weeks 2025-W52 to 2026-W01"
    )


def test_queue_wait_uses_owner_implement_and_needs_factory_start():
    start = "2026-12-08T10:05:30Z"
    events = [
        _event("owner:implement", "2026-12-08T10:00:00Z", OWNER),
        _event("factory:start", start, BOT),
    ]
    waited = dashboard.queue_wait_seconds(events, "travism26-factory")
    assert waited is not None
    assert waited[0] == 330
    ready = [
        _event("builder:spec-ready", "2026-12-08T10:00:00Z", OWNER),
        _event("factory:start", start, BOT),
    ]
    waited_ready = dashboard.queue_wait_seconds(ready, "travism26-factory")
    assert waited_ready is not None
    assert waited_ready[0] == 330
    legacy = [
        _event("ready-for-factory", "2026-11-24T10:00:00Z", OWNER),
        _event("ready-for-factory", "2026-11-24T12:00:00Z", BOT, "unlabeled"),
    ]
    assert dashboard.queue_wait_seconds(legacy, "travism26-factory") is None


def test_a_token_shaped_fixture_is_refused(tmp_path, capsys):
    folder = tmp_path / "fx"
    folder.mkdir()
    (folder / "notes.txt").write_text("ghp_abcdefghijklmnop")
    code, _, err = _run(
        capsys,
        "--fixtures",
        str(folder),
        "--as-of",
        AS_OF,
        "--out",
        str(tmp_path / "page.html"),
    )
    assert code == 1
    assert "token-shaped" in err


def test_a_missing_fixtures_directory_is_an_error(tmp_path, capsys):
    code, _, err = _run(
        capsys,
        "--fixtures",
        str(tmp_path / "missing"),
        "--as-of",
        AS_OF,
        "--out",
        str(tmp_path / "page.html"),
    )
    assert code == 1
    assert "not a directory" in err


def test_a_bad_as_of_is_refused(capsys):
    with pytest.raises(SystemExit) as caught:
        dashboard.main(
            ["--fixtures", str(FIXTURES), "--as-of", "12/10/2026", "--out", "x.html"]
        )
    assert caught.value.code == 2


def test_the_page_does_not_read_the_clock():
    source = Path(dashboard.__file__).read_text()
    assert ".now(" not in source
    assert ".today(" not in source


def test_the_readme_states_the_command_the_rule_and_where_to_publish():
    readme = Path("docs/factory/README.md").read_text()
    assert (
        "uv run python -m factory.dashboard --repo travism26/harness-lab "
        "--as-of YYYY-MM-DD --out factory-dashboard.html"
    ) in readme
    assert dashboard.RULE in readme
    assert "public/factory/index.html" in readme
    assert "travism26/travism26.github.io" in readme
    assert "https://travism26.github.io/factory/" in readme


def test_live_mode_reads_the_same_facts_through_gh(monkeypatch, tmp_path, capsys):
    def load(issue, name, default):
        path = FIXTURES / f"ticket-{issue}" / name
        return json.loads(path.read_text()) if path.is_file() else default

    prs = {}
    for folder in FIXTURES.glob("ticket-*"):
        issue = int(folder.name.split("-", 1)[1])
        prs[issue] = load(issue, "pr.json", {}).get("number")

    def issue_for(number):
        return next(issue for issue, pr in prs.items() if number in (issue, pr))

    class FakeGitHub:
        def repo_comments(self, repo):
            comments = []
            for folder in sorted(FIXTURES.glob("ticket-*")):
                for name in dashboard.metrics.COMMENT_FILES:
                    path = folder / name
                    if path.is_file():
                        comments.extend(json.loads(path.read_text()))
            return comments

        def label_events(self, repo, number):
            issue = issue_for(number)
            name = "issue-timeline.json" if number == issue else "pr-timeline.json"
            return load(issue, name, [])

        def pull_api(self, repo, number):
            return load(issue_for(number), "pr.json", {})

        def pull_commits(self, repo, number):
            return load(issue_for(number), "pr-commits.json", [])

        def branch_runs(self, repo, branch):
            return load(int(branch.rsplit("-", 1)[1]), "ci-runs.json", {}).get(
                "workflow_runs", []
            )

        def jobs(self, repo, run_id):
            found = []
            for folder in FIXTURES.glob("ticket-*"):
                document = load(int(folder.name.split("-", 1)[1]), "ci-runs.json", {})
                for job in document.get("jobs", []):
                    if job.get("run_id") == run_id:
                        found.append(job)
            return found

        def issue_fields(self, repo, number, fields):
            document = load(number, "issue.json", {})
            return {
                "state": document.get("state"),
                "closedAt": document.get("closed_at"),
            }

        def signal_issues(self, repo, label):
            return json.loads((FIXTURES / "signals-issues.json").read_text())

    monkeypatch.setattr(dashboard, "GitHub", FakeGitHub)
    monkeypatch.setattr(
        dashboard.impact_backtest,
        "read_live",
        lambda repo: impact_backtest.read_fixtures(FIXTURES),
    )
    out = tmp_path / "live.html"
    code, _, err = _run(
        capsys,
        "--repo",
        "travism26/harness-lab",
        "--as-of",
        AS_OF,
        "--backfill",
        str(BACKFILL),
        "--out",
        str(out),
    )
    assert code == 0, err
    assert out.with_suffix(".json").read_bytes() == GOLDEN.read_bytes()
