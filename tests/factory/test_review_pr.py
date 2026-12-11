import json
import subprocess
from pathlib import Path

import pytest

from factory import review_pr
from factory.claude import Result
from factory.github import GitHubError
from factory.review_pr import (
    LEGACY_STOPPED_LABEL,
    Finding,
    Findings,
    Moves,
    charge_won,
    gate_line,
    label_moves,
    linked_ticket,
    parse_findings,
    parse_gate,
    review_gate,
)
from factory.ticket import Refused


@pytest.mark.parametrize(
    "labels,blocker,expected",
    [
        ([], True, Moves("rework", add=("factory:rework", "factory:rework-1"))),
        (
            ["rework", "rework:1"],
            True,
            Moves(
                "rework",
                add=("factory:rework", "factory:rework-2"),
                remove=("rework:1", "rework"),
            ),
        ),
        (
            ["rework", "rework:2"],
            True,
            Moves("human", add=("factory:stopped",), remove=("rework",)),
        ),
        (["rework", "rework:2"], False, Moves("pass", remove=("rework",))),
        (["rework:1"], False, Moves("pass")),
        (["factory-stopped", "rework:2"], True, Moves("human-owned")),
    ],
)
def test_two_rework_rounds_then_a_human(labels, blocker, expected):
    assert label_moves(labels, blocker) == expected


def test_linked_ticket_reads_closing_keywords_for_this_repo_only():
    assert linked_ticket("Closes #12", "o/r") == 12
    assert linked_ticket("fixes other/repo#3 and resolves #4", "o/r") == 4
    assert linked_ticket("mentions #5", "o/r") is None


ANSWER = """Here you go:
```json
{"spec_summary": "Missing a test.", "standards_summary": "Fine.",
 "spec_findings": [{"kind": "missing_requirement", "description": "no test",
   "resolution": "add one", "file_path": null}],
 "standards_findings": [{"kind": "baseline_smell", "description": "name",
   "resolution": "rename", "file_path": "a.py:1"}]}
```"""


def test_parse_findings_from_fenced_json():
    findings = parse_findings(ANSWER)
    assert findings.blocker
    assert findings.standards_findings[0].file_path == "a.py:1"


def test_only_spec_requirement_findings_block():
    f = Findings(
        "s",
        "t",
        [Finding("scope_creep", "d", "r")],
        [Finding("repo_standard", "d", "r")],
    )
    assert not f.blocker


@pytest.mark.parametrize(
    "text",
    [
        "no json",
        '{"spec_summary": "x"}',
        (
            '{"spec_summary": "", "standards_summary": "",'
            ' "spec_findings": [{"kind": "nitpick"}]}'
        ),
    ],
)
def test_parse_findings_rejects_bad_answers(text):
    with pytest.raises((ValueError, KeyError, TypeError)):
        parse_findings(text)


class FakeGitHub:
    def __init__(self, pr, issue=None, comments=(), ci=None, plant=None):
        self._pr, self._issue = pr, issue
        self.ci = ci
        self.plant = plant
        self.comments, self.added, self.removed = [], [], []
        self.updated = ""
        self._reads = 0
        self._thread, self._next = [], 1
        for body in comments:
            self._thread.append({"id": self._next, "body": body})
            self._next += 1

    def pr(self, repo, number):
        return self._pr

    def issue(self, repo, number):
        return self._issue or {"labels": []}

    def open_issues_labelled(self, repo, label):
        return [900]

    def create_issue(self, repo, title, body_file, labels):
        return 900

    def pr_comments(self, repo, number):
        if number == 900:
            return []
        self._reads += 1
        thread = list(self._thread)
        if self.plant and self._reads > 1:
            return [{"id": 0, "body": self.plant}] + thread
        return thread

    def ci_conclusion(self, repo, sha):
        return self.ci

    def comment(self, repo, number, path):
        body = path.read_text()
        if number == 900:
            self.signals = getattr(self, "signals", []) + [body]
            return 1
        self.comments.append(body)
        comment_id = self._next
        self._thread.append({"id": comment_id, "body": body})
        self._next += 1
        return comment_id

    def update_comment(self, repo, comment_id, path):
        body = path.read_text()
        self.updated = body
        for item in self._thread:
            if item["id"] == comment_id:
                item["body"] = body

    def add_labels(self, repo, number, labels):
        self.added += list(labels)

    def remove_labels(self, repo, number, labels):
        self.removed += list(labels)


def _pr(labels=(), head="abc123", author="harness-factory[bot]", body="Closes #7"):
    return {
        "state": "OPEN",
        "title": "t",
        "body": body,
        "headRefOid": head,
        "author": {"login": author},
        "labels": [{"name": n} for n in labels],
    }


def _args(tmp_path, **kw):
    import argparse

    base = {
        "repo": "travism26/harness-lab",
        "pr": 3,
        "out": str(tmp_path),
        "base_sha": "b",
        "head_sha": "abc123",
        "code_dir": str(tmp_path),
        "login": "subscription",
        "app_slug": "harness-factory",
        "model": "sonnet",
        "max_budget_usd": 1.0,
    }
    base.update(kw)
    return argparse.Namespace(**base)


def _commits(repo: Path) -> tuple[str, str]:
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    (repo / "f").write_text("a\n")
    subprocess.run(["git", "-C", str(repo), "add", "f"], check=True)
    commit = ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*commit, "commit", "-q", "-m", "base"], check=True)
    base = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    (repo / "f").write_text("b\n")
    subprocess.run(["git", "-C", str(repo), "add", "f"], check=True)
    subprocess.run([*commit, "commit", "-q", "-m", "head"], check=True)
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    return base, head


def test_prepare_writes_the_parent_spec_the_reviewer_can_read(tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    base, head = _commits(code)
    issue = {
        "title": "List the runs",
        "body": "Parent spec: #287.\n\nDescribed in the parent spec.\n",
        "author": {"login": "travism26"},
    }
    spec = {"title": "The spec", "body": "Left out of the cost baseline.\n"}

    class GH(FakeGitHub):
        def _parent_number(self, repo, number):
            return 287

        def issue(self, repo, number):
            return spec if number == 287 else issue

    gh = GH(_pr(), issue=issue)
    out = tmp_path / "out"
    review_pr.prepare(
        _args(tmp_path, out=str(out), code_dir=str(code), base_sha=base, head_sha=head),
        gh,
    )
    assert (
        out / "spec.md"
    ).read_text() == "# The spec\n\nLeft out of the cost baseline.\n"
    prompt = review_pr.build_prompt(json.loads((out / "context.json").read_text()), out)
    assert f"`{out / 'spec.md'}`" in prompt
    assert "sentence of the Spec is a sentence of the requirement" in prompt


def test_prepare_refuses_when_the_parent_spec_cannot_be_read(tmp_path):
    issue = {
        "title": "List the runs",
        "body": "Parent spec: #287.\n",
        "author": {"login": "travism26"},
    }

    class GH(FakeGitHub):
        def _parent_number(self, repo, number):
            return 287

        def issue(self, repo, number):
            if number == 287:
                raise GitHubError("gh issue view failed: no token")
            return issue

    with pytest.raises(Refused, match="could not read the parent Spec #287"):
        review_pr.prepare(_args(tmp_path), GH(_pr(), issue=issue))


def test_prepare_refuses_the_subscription_for_someone_elses_ticket(tmp_path):
    gh = FakeGitHub(
        _pr(), issue={"title": "x", "body": "y", "author": {"login": "stranger"}}
    )
    with pytest.raises(RuntimeError, match="switch rule"):
        review_pr.prepare(_args(tmp_path), gh)


def test_review_writes_findings_from_the_agent(tmp_path):
    (tmp_path / "context.json").write_text(
        json.dumps(
            {
                "repo": "o/r",
                "pr": 3,
                "base_sha": "b",
                "head_sha": "abc123",
                "code_dir": "pr",
                "ticket": 7,
            }
        )
    )
    seen = {}

    def agent(prompt, **kw):
        seen.update(kw, prompt=prompt)
        return Result(True, ANSWER, "success", 0.1)

    assert review_pr.review(_args(tmp_path), run_agent=agent) == 0
    assert "Bash" in seen["disallowed_tools"] and seen["allowed_tools"] == [
        "Read",
        "Grep",
        "Glob",
    ]
    assert "`GLOSSARY-MAP.md`" in seen["prompt"]
    assert "`docs/design.md`" not in seen["prompt"]
    assert json.loads((tmp_path / "findings.json").read_text())["spec_findings"]


def test_review_fails_loudly_at_the_budget_cap(tmp_path):
    (tmp_path / "context.json").write_text(
        json.dumps(
            {
                "repo": "o/r",
                "pr": 3,
                "base_sha": "b",
                "head_sha": "h",
                "code_dir": "pr",
                "ticket": None,
            }
        )
    )
    agent = lambda prompt, **kw: Result(False, "", "error_max_budget_usd", 1.04)
    with pytest.raises(RuntimeError, match="budget cap"):
        review_pr.review(_args(tmp_path), run_agent=agent)


def _message(cost, turns, tokens):
    usage = {
        "input_tokens": tokens,
        "output_tokens": 2 * tokens,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": tokens,
    }
    return {
        "subtype": "success",
        "is_error": False,
        "num_turns": turns,
        "duration_ms": 100 * turns,
        "total_cost_usd": cost,
        "usage": usage,
        "result": "MODEL TEXT",
        "modelUsage": {
            "sonnet": {
                "inputTokens": tokens,
                "outputTokens": 2 * tokens,
                "cacheCreationInputTokens": 0,
                "cacheReadInputTokens": tokens,
            }
        },
    }


def _agent_that_answers(answers, calls):
    """Each answer is (success, text, cost); the fake writes a transcript for each run."""

    def agent(prompt, **kw):
        n = len(calls)
        calls.append(kw)
        kw["transcript"].write_text(f"transcript {n}\n")
        ok, text, cost = answers[n]
        return Result(
            ok,
            text,
            "success" if ok else "error_max_budget_usd",
            cost,
            _message(cost, n + 1, 10 * (n + 1)),
        )

    return agent


def _context(tmp_path):
    (tmp_path / "context.json").write_text(
        json.dumps(
            {
                "repo": "o/r",
                "pr": 3,
                "base_sha": "b",
                "head_sha": "h",
                "code_dir": "pr",
                "ticket": None,
            }
        )
    )


def test_review_runs_again_once_when_the_answer_does_not_parse(tmp_path, capsys):
    _context(tmp_path)
    calls = []
    agent = _agent_that_answers(
        [(True, '{"spec_findings": []}"', 0.25), (True, ANSWER, 0.5)], calls
    )
    assert review_pr.review(_args(tmp_path, max_budget_usd=1.0), run_agent=agent) == 0
    assert len(calls) == 2 and calls[1]["max_budget_usd"] == pytest.approx(0.75)
    assert calls[0]["max_budget_usd"] == 1.0
    assert json.loads((tmp_path / "findings.json").read_text())["spec_findings"]
    assert (tmp_path / "agent.jsonl").read_text() == "transcript 1\n"
    assert (tmp_path / "agent-unparsed.jsonl").read_text() == "transcript 0\n"
    saved = json.loads((tmp_path / "result.json").read_text())
    assert saved["total_cost_usd"] == pytest.approx(0.75)
    assert saved["num_turns"] == 3 and saved["duration_ms"] == 300
    assert saved["usage"] == {
        "input_tokens": 30,
        "output_tokens": 60,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 30,
    }
    assert saved["model_usage"]["sonnet"]["outputTokens"] == 60
    assert "MODEL TEXT" not in (tmp_path / "result.json").read_text()
    assert "$0.75" in capsys.readouterr().out


def test_review_fails_when_the_answer_does_not_parse_twice(tmp_path):
    _context(tmp_path)
    calls = []
    agent = _agent_that_answers(
        [(True, "no json", 0.1), (True, "still no json", 0.1)], calls
    )
    with pytest.raises(RuntimeError, match="twice"):
        review_pr.review(_args(tmp_path), run_agent=agent)
    assert len(calls) == 2
    assert json.loads((tmp_path / "result.json").read_text())[
        "total_cost_usd"
    ] == pytest.approx(0.2)


def test_review_does_not_retry_a_run_that_did_not_succeed(tmp_path):
    _context(tmp_path)
    calls = []
    agent = _agent_that_answers([(False, "", 0.5), (True, ANSWER, 0.1)], calls)
    with pytest.raises(RuntimeError, match="budget cap"):
        review_pr.review(_args(tmp_path), run_agent=agent)
    assert len(calls) == 1


def test_review_does_not_retry_when_the_first_run_spent_the_cap(tmp_path):
    _context(tmp_path)
    calls = []
    agent = _agent_that_answers([(True, "no json", 1.0), (True, ANSWER, 0.1)], calls)
    with pytest.raises(RuntimeError, match="could not be parsed"):
        review_pr.review(_args(tmp_path, max_budget_usd=1.0), run_agent=agent)
    assert len(calls) == 1


def test_review_scrubs_the_unparsed_transcript(tmp_path, monkeypatch):
    _context(tmp_path)
    monkeypatch.setenv("FACTORY_SUBSCRIPTION_TOKEN", "sk-secret-value")
    calls = []

    def agent(prompt, **kw):
        calls.append(kw)
        kw["transcript"].write_text("leak sk-secret-value")
        return Result(True, "no json" if len(calls) == 1 else ANSWER, "success", 0.1)

    review_pr.review(_args(tmp_path), run_agent=agent)
    assert "sk-secret-value" not in (tmp_path / "agent-unparsed.jsonl").read_text()


def _write_review(tmp_path, head="abc123"):
    (tmp_path / "context.json").write_text(
        json.dumps(
            {
                "repo": "o/r",
                "pr": 3,
                "base_sha": "b",
                "head_sha": head,
                "code_dir": "pr",
                "ticket": 7,
            }
        )
    )
    from dataclasses import asdict

    (tmp_path / "findings.json").write_text(json.dumps(asdict(parse_findings(ANSWER))))


def test_apply_posts_and_sends_to_rework(tmp_path):
    _write_review(tmp_path)
    gh = FakeGitHub(_pr(labels=["rework", "rework:1"]))
    review_pr.apply(_args(tmp_path), gh)
    assert gh.removed == ["rework:1", "rework"] and gh.added == [
        "factory:rework",
        "factory:rework-2",
    ]
    assert "round 2 of 2" in gh.comments[0]
    assert len(gh.signals) == 1
    assert "- Kind: rework" in gh.signals[0]
    assert "factory:signal rework-3-abc123-2" in gh.signals[0]


def test_apply_stopped_writes_a_stopped_signal(tmp_path):
    _write_review(tmp_path)
    gh = FakeGitHub(_pr(labels=["factory:rework-2"]))
    review_pr.apply(_args(tmp_path), gh)
    assert "- Kind: stopped" in gh.signals[0]
    assert "factory:signal stopped-3-abc123-2" in gh.signals[0]


def test_apply_a_lost_charge_writes_no_signal(tmp_path, monkeypatch):
    _write_review(tmp_path)
    monkeypatch.setattr(review_pr, "charge_won", lambda *a: False)
    gh = FakeGitHub(_pr())
    review_pr.apply(_args(tmp_path), gh)
    assert not hasattr(gh, "signals")


def test_apply_a_join_writes_no_signal(tmp_path):
    _write_review(tmp_path)
    gate = review_pr.gate_line("abc123", True, "ci", nonce="ab12")
    gh = FakeGitHub(_pr(), comments=[f"{review_pr.MARKER}\n{gate}\n"])
    review_pr.apply(_args(tmp_path), gh)
    assert not hasattr(gh, "signals")


def test_apply_a_failing_signal_write_changes_nothing_else(tmp_path):
    _write_review(tmp_path)
    gh = FakeGitHub(_pr())

    def boom(*a):
        raise GitHubError("down")

    gh.open_issues_labelled = boom
    assert review_pr.apply(_args(tmp_path), gh) == 0
    assert gh.added == ["factory:rework", "factory:rework-1"]


def test_apply_on_a_moved_head_changes_no_labels(tmp_path):
    _write_review(tmp_path, head="old")
    gh = FakeGitHub(_pr(head="new"))
    review_pr.apply(_args(tmp_path), gh)
    assert gh.added == [] and gh.removed == [] and "moved on" in gh.comments[0]


def test_gate_line_round_trips():
    line = gate_line(
        "ba2ea98635fd261912159e8bc8f4f54f1f5411d0",
        True,
        "ci",
        ci_run=99,
        nonce="abc",
        add=("rework", "rework:1"),
    )
    mark = parse_gate(line)
    assert mark.charged and mark.source == "ci" and mark.ci_run == 99
    assert mark.nonce == "abc" and mark.add == ("rework", "rework:1")


def test_review_joins_a_head_ci_already_charged():
    sha = "ba2ea98635fd261912159e8bc8f4f54f1f5411d0"
    comment = {
        "id": 1,
        "body": gate_line(
            sha, True, "ci", ci_run=5, nonce="aa", add=("rework", "rework:1")
        ),
    }
    moves = review_gate(["rework", "rework:1"], [comment], sha, True, "failure")
    assert moves == Moves("same-round")


def test_spec_pass_leaves_a_ci_failure_to_the_gate():
    moves = review_gate(["rework", "rework:1"], [], "ba2ea98635fd", False, "failure")
    assert moves == Moves("ci-blocked")


def test_charge_won_is_the_earliest_nonce():
    sha = "ba2ea98635fd"
    earlier = {
        "id": 1,
        "body": gate_line(sha, True, "review", nonce="aa", add=("rework", "rework:1")),
    }
    later = {
        "id": 2,
        "body": gate_line(
            sha, True, "ci", ci_run=3, nonce="bb", add=("rework", "rework:1")
        ),
    }
    assert charge_won([earlier, later], sha, "aa")
    assert not charge_won([earlier, later], sha, "bb")
    assert charge_won([], sha, "aa")


def test_ci_conclusion_writes_empty_on_malformed_json(tmp_path):
    class BadJson:
        def ci_conclusion(self, repo, sha):
            raise json.JSONDecodeError("Expecting value", "x", 0)

    args = _args(tmp_path, sha="abc123def456")
    assert review_pr.ci_conclusion(args, BadJson()) == 0
    assert (tmp_path / "ci-conclusion.txt").read_text() == ""

    class BadValue:
        def ci_conclusion(self, repo, sha):
            raise ValueError("not a conclusion")

    assert review_pr.ci_conclusion(args, BadValue()) == 0
    assert (tmp_path / "ci-conclusion.txt").read_text() == ""


def test_ci_conclusion_records_the_run_and_survives_a_failed_lookup(tmp_path):
    gh = FakeGitHub(_pr(), ci="success")
    args = _args(tmp_path, sha="abc123")
    assert review_pr.ci_conclusion(args, gh) == 0
    assert (tmp_path / "ci-conclusion.txt").read_text().strip() == "success"

    class Boom:
        def ci_conclusion(self, repo, sha):
            raise GitHubError("no actions permission")

    assert review_pr.ci_conclusion(args, Boom()) == 0
    assert (tmp_path / "ci-conclusion.txt").read_text() == ""


def test_apply_reads_the_recorded_ci_conclusion(tmp_path):
    sha = "abc123"
    (tmp_path / "context.json").write_text(
        json.dumps(
            {
                "repo": "o/r",
                "pr": 3,
                "base_sha": "b",
                "head_sha": sha,
                "code_dir": "pr",
                "ticket": 7,
            }
        )
    )
    from dataclasses import asdict

    (tmp_path / "findings.json").write_text(
        json.dumps(asdict(Findings("ok", "ok", [], [])))
    )
    (tmp_path / "ci-conclusion.txt").write_text("failure\n")
    gh = FakeGitHub(_pr(labels=("rework", "rework:1"), head=sha), ci="success")
    review_pr.apply(_args(tmp_path, head_sha=sha), gh)
    assert gh.removed == [] and gh.added == []
    assert "CI failed" in gh.comments[0]


def test_a_lost_charge_is_rewritten_and_moves_no_labels(tmp_path):
    _write_review(tmp_path)
    plant = gate_line(
        "abc123", True, "ci", ci_run=9, nonce="aa", add=("rework", "rework:1")
    )
    gh = FakeGitHub(_pr(labels=()), plant=plant)
    review_pr.apply(_args(tmp_path), gh)
    assert gh.added == [] and gh.removed == []
    assert "charged=0" in gh.updated and "already in a rework round" in gh.updated
    assert "Sent to rework:" not in gh.updated


def test_apply_does_not_list_workflow_runs_or_clear_in_progress(tmp_path):
    sha = "abc123"
    (tmp_path / "context.json").write_text(
        json.dumps(
            {
                "repo": "o/r",
                "pr": 3,
                "base_sha": "b",
                "head_sha": sha,
                "code_dir": "pr",
                "ticket": 7,
            }
        )
    )
    from dataclasses import asdict

    (tmp_path / "findings.json").write_text(
        json.dumps(asdict(Findings("ok", "ok", [], [])))
    )
    (tmp_path / "ci-conclusion.txt").write_text("success\n")

    class NoActions(FakeGitHub):
        def ci_conclusion(self, repo, sha):
            raise AssertionError("apply must not call the Actions API")

    gh = NoActions(
        _pr(labels=(), head=sha, body="Closes #7"),
        issue={"labels": [{"name": "in-progress"}]},
    )
    review_pr.apply(_args(tmp_path, head_sha=sha), gh)
    assert "in-progress" not in gh.removed
    assert not any("factory:settled" in comment for comment in gh.comments)


def test_apply_survives_a_non_string_file_path(tmp_path):
    _write_review(tmp_path)
    path = tmp_path / "findings.json"
    data = json.loads(path.read_text())
    data["standards_findings"] = [
        {"kind": "nit", "description": "d", "resolution": "r", "file_path": 12}
    ]
    path.write_text(json.dumps(data))
    gh = FakeGitHub(_pr())
    review_pr.apply(_args(tmp_path), gh)
    assert "(`12`)" in gh.comments[0]


def test_apply_keeps_a_quoted_comment_opener_readable_but_inert(tmp_path):
    _write_review(tmp_path)
    path = tmp_path / "findings.json"
    data = json.loads(path.read_text())
    data["standards_findings"] = [
        {
            "kind": "baseline_smell",
            "description": "write `<!--` here",
            "resolution": "r",
            "file_path": None,
        }
    ]
    path.write_text(json.dumps(data))
    gh = FakeGitHub(_pr())
    review_pr.apply(_args(tmp_path), gh)
    assert (
        "<!--" not in gh.comments[0].split("\n", 2)[2] and "&lt;" not in gh.comments[0]
    )
    assert "<!" in gh.comments[0]


def _answer(spec_kind=None, standards_kind="baseline_smell"):
    spec = (
        [{"kind": spec_kind, "description": "d", "resolution": "r", "file_path": None}]
        if spec_kind
        else []
    )
    return json.dumps(
        {
            "spec_summary": "s",
            "standards_summary": "t",
            "spec_findings": spec,
            "standards_findings": [
                {
                    "kind": standards_kind,
                    "description": "d",
                    "resolution": "r",
                    "file_path": None,
                }
            ],
        }
    )


def test_parse_findings_accepts_an_open_question_spec_finding():
    findings = parse_findings(_answer("open_question"))
    assert [f.kind for f in findings.spec_findings] == ["open_question"]


def test_an_open_question_does_not_block():
    question = Finding("open_question", "d", "r")
    assert not Findings("s", "t", [question]).blocker
    assert not Findings("s", "t", [question, Finding("scope_creep", "d", "r")]).blocker
    assert Findings(
        "s", "t", [question, Finding("missing_requirement", "d", "r")]
    ).blocker


def test_parse_findings_rejects_an_open_question_in_standards_findings():
    with pytest.raises(ValueError):
        parse_findings(_answer(None, standards_kind="open_question"))


def test_render_report_passes_with_an_open_question_as_a_note():
    findings = Findings("s", "t", [Finding("open_question", "the edge case", "decide")])
    report = review_pr.render_report(
        findings, {"head_sha": "abc123def456", "ticket": 7}, Moves("pass"), []
    )
    assert "## Factory review: PASS" in report
    assert "### Spec: NOTES" in report
    assert any(line.startswith("- **open_question** ") for line in report.splitlines())


def test_build_prompt_offers_the_open_question_kind(tmp_path):
    ctx = {
        "repo": "o/r",
        "pr": 3,
        "base_sha": "b",
        "head_sha": "h",
        "code_dir": "pr",
        "ticket": 7,
    }
    prompt = review_pr.build_prompt(ctx, tmp_path)
    assert '- "open_question":' in prompt
    assert 'scope_creep"|"open_question"' in prompt
    assert "state the breach as a fact" in prompt


@pytest.mark.parametrize("spec_blocker", [True, False])
def test_review_gate_moves_no_labels_on_a_human_owned_pr(spec_blocker):
    assert review_gate(
        ["factory-stopped", "rework:2"], [], "abc", spec_blocker, "success"
    ) == Moves("human-owned")


def test_review_yml_still_runs_on_ready_for_human_prs_but_never_on_forks():
    from pathlib import Path

    text = (Path(__file__).parents[2] / ".github/workflows/review.yml").read_text()
    fork = "github.event.pull_request.head.repo.full_name == github.repository"
    group = text.split("group: >-", 1)[1].split("cancel-in-progress", 1)[0]
    job_if = text.split("    if: >-", 1)[1].split("runs-on:", 1)[0]
    for part in (group, job_if):
        assert "factory-stopped" not in part
        assert fork in part


@pytest.mark.parametrize("blocker", [True, False])
def test_a_pr_with_the_legacy_stopped_label_is_still_stopped(blocker):
    legacy = [LEGACY_STOPPED_LABEL, "rework:2"]
    assert label_moves(legacy, blocker) == Moves("human-owned")
    assert review_gate(legacy, [], "abc", blocker, "success") == Moves("human-owned")


def test_the_human_owned_report_names_the_label_the_pr_carries():
    ctx = {"head_sha": "a" * 40, "ticket": 7}
    findings = Findings("s", "s")
    for label in (LEGACY_STOPPED_LABEL, "factory-stopped"):
        report = review_pr.render_report(
            findings, ctx, Moves("human-owned"), [label], None
        )
        assert f"labelled `{label}`, so no labels" in report
