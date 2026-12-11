import argparse
import dataclasses
import json
import subprocess
from pathlib import Path

import pytest

from factory import kind, scope, ticket
from factory.claude import Result
from factory.github import GitHubError
from factory.review_pr import LEGACY_STOPPED_LABEL, MARKER

REPO = "travism26/harness-lab"


class FakeGitHub:
    def __init__(self, issue=None, pr=None, in_progress=(), comments=()):
        self._issue, self._pr = issue, pr
        self._in_progress, self._comments = list(in_progress), list(comments)
        self.posted, self.added, self.removed = [], [], []

    def issue(self, repo, number):
        return self._issue

    def pr(self, repo, number):
        return self._pr

    def open_issues_labelled(self, repo, label):
        return self._in_progress

    def pr_comments(self, repo, number):
        return self._comments

    def create_issue(self, repo, title, body_file, labels):
        self.created = (title, tuple(labels))
        return 900

    def pull_files(self, repo, number):
        return []

    def comment(self, repo, number, path):
        self.posted.append((number, path.read_text()))

    def add_labels(self, repo, number, labels):
        self.added += list(labels)

    def remove_labels(self, repo, number, labels):
        self.removed += list(labels)


def _issue(
    author="travism26", state="OPEN", labels=("factory:start", "project:harness")
):
    return {
        "title": "Add a loop",
        "body": "Acceptance: it loops",
        "state": state,
        "author": {"login": author},
        "labels": [{"name": n} for n in labels],
    }


def _root(tmp_path, name="harness", executable=True):
    check = tmp_path / "root" / "projects" / name / "check"
    check.parent.mkdir(parents=True, exist_ok=True)
    check.write_text("#!/usr/bin/env bash\n")
    check.chmod(0o755 if executable else 0o644)


def _args(tmp_path, **kw):
    base = {
        "root": str(tmp_path / "root"),
        "repo": REPO,
        "issue": 4,
        "pr": 9,
        "out": str(tmp_path / "out"),
        "login": "subscription",
        "app_slug": "harness-factory",
        "run_url": "https://run",
        "work": str(tmp_path),
        "model": "sonnet",
        "max_budget_usd": 5.0,
    }
    base.update(kw)
    return argparse.Namespace(**base)


class _ParentGitHub(FakeGitHub):
    """A Ticket whose GitHub parent is #287, the shape of issue #288."""

    def __init__(self, issue, spec=None, fail=False):
        super().__init__(issue=issue)
        self._spec = spec or {"title": "Spec", "body": "The exact line.\n"}
        self.fail = fail

    def _parent_number(self, repo, number):
        return 287

    def issue(self, repo, number):
        if number == 287:
            if self.fail:
                raise GitHubError("gh issue view failed: no token")
            return self._spec
        return self._issue


def test_claim_labels_the_ticket_and_writes_it(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(issue=_issue())
    assert ticket.claim(_args(tmp_path), gh) == 0
    assert gh.removed == ["factory:start"] and gh.added == ["factory:in-progress"]
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert ctx["branch"] == "factory/issue-4" and ctx["pr"] is None
    assert ctx["project"] == "harness" and ctx["bootstrap"] is False
    prompt = ticket.build_prompt(tmp_path / "out")
    assert (
        "projects/harness/check" in prompt and "projects/harness/GLOSSARY.md" in prompt
    )
    assert "not on the base branch yet" not in prompt
    assert "./check" not in prompt and "factory-root" not in prompt
    assert "it loops" in (tmp_path / "out" / "ticket.md").read_text()


@pytest.mark.parametrize(
    "labels, executable, match",
    [
        (
            ("factory:start", "project:harness", "project:other"),
            True,
            "more than one",
        ),
        (
            ("factory:start", "project:missing"),
            True,
            "no executable `projects/missing/check`",
        ),
        (
            ("factory:start", "project:harness"),
            False,
            "no executable `projects/harness/check`",
        ),
    ],
)
def test_claim_refuses_a_ticket_without_a_buildable_project(
    tmp_path, labels, executable, match
):
    _root(tmp_path, executable=executable)
    args = _args(tmp_path)
    gh = FakeGitHub(issue=_issue(labels=labels))
    with pytest.raises(ticket.Refused, match=match):
        ticket.claim(args, gh)
    assert gh.added == [] and gh.removed == ["factory:start"]
    assert (
        "did not start" in gh.posted[0][1]
        and not (tmp_path / "out" / "context.json").exists()
    )


def _assert_factory_root_prompt(prompt):
    assert "run `./check` until it passes" in prompt
    for path in (
        "`factory/`",
        "`tests/factory/`",
        "`docs/factory/README.md`",
        "`GLOSSARY.md`",
        "`GLOSSARY-MAP.md`",
        "`docs/adr/`",
        "`.gitignore`",
    ):
        assert path in prompt
    assert "Limit edits to" in prompt
    assert "only checkout that will be published" in prompt
    assert "Leave that checkout untouched" in prompt
    assert "Do not edit a Project" in prompt and "`.github/`" in prompt
    assert "Build inside" not in prompt and "projects/harness/check" not in prompt
    assert "The Ticket is for the Project" not in prompt
    assert "not on the base branch yet" not in prompt
    assert "spec.md" not in prompt


def test_claim_factory_root_ticket_with_no_project_label(tmp_path, capsys):
    gh = FakeGitHub(issue=_issue(labels=("factory:start",)))
    assert ticket.claim(_args(tmp_path), gh) == 0
    assert gh.removed == ["factory:start"] and gh.added == ["factory:in-progress"]
    assert gh.posted and all("did not start" not in body for _, body in gh.posted)
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert ctx["project"] is None and ctx["bootstrap"] is False
    _assert_factory_root_prompt(ticket.build_prompt(tmp_path / "out"))

    work = tmp_path / "work"
    script = work / "check"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\necho ran > ran\nexit 0\n")
    script.chmod(0o755)
    assert ticket.verify(_args(tmp_path, work=str(work))) == 0
    assert (work / "ran").is_file()
    assert _check_json(tmp_path / "out")["result"] == "pass"


@pytest.mark.parametrize(
    "labels, executable, match",
    [
        (("project:harness", "project:other"), True, "more than one"),
        (("project:missing",), True, "no executable `projects/missing/check`"),
        (("project:harness",), False, "no executable `projects/harness/check`"),
    ],
)
def test_revise_refuses_a_ticket_without_a_buildable_project(
    tmp_path, labels, executable, match
):
    _root(tmp_path, executable=executable)
    gh = FakeGitHub(issue=_issue(labels=labels), pr=_pr(), comments=[{"body": MARKER}])
    with pytest.raises(RuntimeError, match=match):
        ticket.revise(_args(tmp_path), gh)
    assert "did not start a rework round" in gh.posted[0][1]
    assert not (tmp_path / "out" / "review.md").exists()


def test_revise_factory_root_ticket_is_not_refused(tmp_path):
    gh = FakeGitHub(
        issue=_issue(labels=()),
        pr=_pr(),
        comments=[{"body": f"{MARKER}\nfix the spec"}],
    )
    assert ticket.revise(_args(tmp_path), gh) == 0
    assert gh.posted == []
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert ctx["project"] is None and ctx["bootstrap"] is False and ctx["pr"] == 9
    prompt = ticket.build_prompt(tmp_path / "out")
    _assert_factory_root_prompt(prompt)
    assert "rework round" in prompt


def test_revise_refusal_through_the_cli_comments_with_the_run_url(
    tmp_path, monkeypatch, capsys
):
    _root(tmp_path, executable=False)
    gh = FakeGitHub(issue=_issue(labels=("project:harness",)), pr=_pr())
    monkeypatch.setattr(ticket, "GitHub", lambda: gh)
    run = "https://example.test/actions/runs/1"
    code = ticket.main(
        [
            "revise",
            "--repo",
            REPO,
            "--pr",
            "9",
            "--out",
            str(tmp_path / "out"),
            "--login",
            "subscription",
            "--app-slug",
            "harness-factory",
            "--root",
            str(tmp_path / "root"),
            "--run-url",
            run,
        ]
    )
    assert code == 1
    assert len(gh.posted) == 1
    comment = gh.posted[0][1]
    assert gh.posted[0][0] == 4
    assert "did not start a rework round" in comment
    assert "no executable `projects/harness/check`" in comment
    assert run in comment
    assert "AttributeError" not in capsys.readouterr().out
    rework = (
        Path(__file__).resolve().parents[2] / ".github" / "workflows" / "rework.yml"
    ).read_text()
    revise = rework.index("python -m factory.ticket revise")
    assert (
        '--run-url "$RUN_URL"'
        in rework[revise : rework.index("python -m factory.ticket build")]
    )


def test_claim_refuses_a_second_ticket_in_progress(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(issue=_issue(), in_progress=[2, 4])
    with pytest.raises(ticket.Refused, match="one Ticket at a time: #2"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.added == [] and gh.removed == ["factory:start"]
    assert "did not start" in gh.posted[0][1]


def test_claim_refuses_someone_elses_ticket_on_the_subscription(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(issue=_issue(author="stranger"))
    with pytest.raises(ticket.Refused, match="switch rule"):
        ticket.claim(_args(tmp_path), gh)


def test_claim_allows_someone_elses_ticket_on_openrouter(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(issue=_issue(author="stranger"))
    assert ticket.claim(_args(tmp_path, login="openrouter"), gh) == 0


def _pr(labels=("rework", "rework:1"), branch="factory/issue-4"):
    return {
        "state": "OPEN",
        "body": "Closes #4",
        "headRefName": branch,
        "author": {"login": "harness-factory[bot]"},
        "labels": [{"name": n} for n in labels],
    }


def test_revise_includes_every_blocker_on_this_head(tmp_path):
    _root(tmp_path)
    sha = "ba2ea98635fd261912159e8bc8f4f54f1f5411d0"
    from factory.review_pr import gate_line

    def comment(source, verdict, head=sha):
        charged = verdict == "BLOCKED" and source == "ci"
        return (
            f"{MARKER}\n{gate_line(head, charged, source)}\n"
            f"## Factory review: {verdict}\n\n{source} {verdict}\n"
        )

    comments = [
        {"body": comment("review", "PASS")},
        {"body": comment("review", "BLOCKED")},
        {"body": "a human wrote this"},
        {"body": comment("ci", "BLOCKED")},
        {
            "body": comment(
                "review", "BLOCKED", head="0000000000000000000000000000000000000000"
            )
        },
    ]
    pr = _pr()
    pr["headRefOid"] = sha
    gh = FakeGitHub(issue=_issue(), pr=pr, comments=comments)
    assert ticket.revise(_args(tmp_path), gh) == 0
    text = (tmp_path / "out" / "review.md").read_text()
    assert "review BLOCKED" in text and "ci BLOCKED" in text
    assert "review PASS" not in text
    assert "0000000000000000000000000000000000000000" not in text
    assert "CI failure" in ticket.build_prompt(tmp_path / "out")


def test_revise_takes_the_latest_factory_review(tmp_path):
    _root(tmp_path)
    comments = [
        {"body": f"{MARKER}\nold"},
        {"body": "human chat"},
        {"body": f"{MARKER}\nnew"},
    ]
    gh = FakeGitHub(issue=_issue(), pr=_pr(), comments=comments)
    assert ticket.revise(_args(tmp_path), gh) == 0
    out = tmp_path / "out"
    assert (out / "review.md").read_text().endswith("new")
    ctx = json.loads((out / "context.json").read_text())
    assert ctx["pr"] == 9 and ctx["bootstrap"] is False
    prompt = ticket.build_prompt(out)
    assert "rework round" in prompt and "not on the base branch yet" not in prompt


def test_only_the_rework_prompt_tells_the_agent_to_leave_open_questions(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(issue=_issue(), pr=_pr(), comments=[{"body": f"{MARKER}\nnew"}])
    ticket.revise(_args(tmp_path), gh)
    rework = ticket.build_prompt(tmp_path / "out")
    assert "Do not act on a finding of kind `open_question`" in rework
    ticket.claim(
        _args(tmp_path, out=str(tmp_path / "plain")), FakeGitHub(issue=_issue())
    )
    assert "open_question" not in ticket.build_prompt(tmp_path / "plain")


@pytest.mark.parametrize(
    "pr",
    [
        _pr(labels=("rework", "factory-stopped")),
        _pr(labels=("rework", LEGACY_STOPPED_LABEL)),
        _pr(labels=()),
        _pr(branch="fm/hand-made"),
    ],
)
def test_revise_refuses_prs_not_waiting_for_factory_rework(tmp_path, pr):
    _root(tmp_path)
    gh = FakeGitHub(issue=_issue(), pr=pr, comments=[{"body": MARKER}])
    with pytest.raises(RuntimeError):
        ticket.revise(_args(tmp_path), gh)


def test_build_runs_the_agent_in_the_work_checkout(tmp_path):
    _root(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "ticket.md").write_text("# t\n")
    (out / "context.json").write_text(json.dumps({"project": "harness"}))
    seen = {}

    def agent(prompt, **kw):
        seen.update(kw, prompt=prompt)
        return Result(True, "Added the loop.", "success", 0.5)

    assert ticket.build(_args(tmp_path), run_agent=agent) == 0
    assert seen["may_edit"] and "WebFetch" in seen["disallowed_tools"]
    assert seen["cwd"] == str(tmp_path.resolve())
    assert "`.factory/ticket.md`" in seen["prompt"]
    assert str((out / "ticket.md").resolve()) not in seen["prompt"]
    assert (tmp_path / ".factory" / "ticket.md").read_text() == "# t\n"
    assert "rework round" not in seen["prompt"]
    assert "`CLAUDE.md`, `GLOSSARY-MAP.md`" in seen["prompt"]
    assert "`docs/design.md`" not in seen["prompt"]
    assert "`projects/harness/check`" in seen["prompt"]
    assert "`projects/harness/`" in seen["prompt"]
    assert "projects/harness/GLOSSARY.md" in seen["prompt"]
    assert "projects/harness/docs/adr/" in seen["prompt"]
    assert "uv run pytest" not in seen["prompt"]
    assert (out / "summary.md").read_text() == "Added the loop.\n"


def test_pr_body_closes_the_ticket():
    assert ticket.pr_body({"issue": 4}, "Did it.").startswith("Closes #4\n")


def test_release_drops_in_progress(tmp_path):
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    ticket.release(_args(tmp_path), gh)
    assert gh.removed == ["in-progress"] and "failed" in gh.posted[0][1]


def _labels(tmp_path, names):
    path = tmp_path / "root" / "factory" / "labels.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "labels": [
                    {"name": f"project:{name}", "color": "c2e0c6", "description": name}
                    for name in names
                ]
            }
        )
    )


def test_claim_bootstraps_a_registered_project_with_no_check(tmp_path):
    _labels(tmp_path, ["ai-gateway"])
    gh = FakeGitHub(issue=_issue(labels=("factory:start", "project:ai-gateway")))
    assert ticket.claim(_args(tmp_path), gh) == 0
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert ctx["project"] == "ai-gateway" and ctx["bootstrap"] is True
    assert gh.removed == ["factory:start"] and gh.added == ["factory:in-progress"]
    prompt = ticket.build_prompt(tmp_path / "out")
    assert "projects/ai-gateway/check" in prompt
    assert "not on the base branch yet" in prompt
    assert "CODING_STANDARDS.md" in prompt and "nothing is published" in prompt
    assert "GLOSSARY-MAP.md" in prompt and "pyproject.toml" in prompt


def test_an_existing_check_stays_an_ordinary_ticket_when_the_name_is_registered(
    tmp_path,
):
    _root(tmp_path)
    _labels(tmp_path, ["harness"])
    gh = FakeGitHub(issue=_issue())
    assert ticket.claim(_args(tmp_path), gh) == 0
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert ctx["project"] == "harness" and ctx["bootstrap"] is False
    prompt = ticket.build_prompt(tmp_path / "out")
    assert (
        "`projects/harness/check`" in prompt
        and "not on the base branch yet" not in prompt
    )


def test_claim_refuses_an_unregistered_project_with_no_check(tmp_path):
    _labels(tmp_path, ["ai-gateway"])
    gh = FakeGitHub(issue=_issue(labels=("factory:start", "project:other")))
    with pytest.raises(ticket.Refused, match="not registered in `factory/labels.json`"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.added == [] and gh.removed == ["factory:start"]
    assert "did not start" in gh.posted[0][1]
    assert "no executable `projects/other/check`" in gh.posted[0][1]
    assert not (tmp_path / "out" / "context.json").exists()


@pytest.mark.parametrize("slug", ["../x", "a/b", "..", ".", "Bad", "a--b", "-ab"])
def test_claim_refuses_an_unsafe_slug(tmp_path, slug):
    _labels(tmp_path, ["ai-gateway", slug])
    gh = FakeGitHub(issue=_issue(labels=("factory:start", f"project:{slug}")))
    with pytest.raises(ticket.Refused, match="not a safe project name"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.added == [] and "did not start" in gh.posted[0][1]
    assert not (tmp_path / "x").exists()


def test_claim_refuses_an_unsafe_slug_even_when_a_check_file_exists(tmp_path):
    _root(tmp_path, name="Bad")
    _labels(tmp_path, ["Bad"])
    gh = FakeGitHub(issue=_issue(labels=("factory:start", "project:Bad")))
    with pytest.raises(ticket.Refused, match="not a safe project name"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.added == []


def test_a_registered_name_with_a_non_executable_check_is_refused(tmp_path):
    _root(tmp_path, executable=False)
    _labels(tmp_path, ["harness"])
    gh = FakeGitHub(issue=_issue())
    with pytest.raises(ticket.Refused, match="no executable `projects/harness/check`"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.added == [] and "not registered" not in gh.posted[0][1]


def test_revise_bootstraps_when_the_base_has_the_label_and_no_check(tmp_path):
    _labels(tmp_path, ["ai-gateway"])
    gh = FakeGitHub(
        issue=_issue(labels=("project:ai-gateway",)),
        pr=_pr(),
        comments=[{"body": MARKER}],
    )
    assert ticket.revise(_args(tmp_path), gh) == 0
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert (
        ctx["bootstrap"] is True and ctx["project"] == "ai-gateway" and ctx["pr"] == 9
    )
    prompt = ticket.build_prompt(tmp_path / "out")
    assert "not on the base branch yet" in prompt and "rework round" in prompt


@pytest.mark.parametrize(
    "slug, match",
    [
        ("other", "not registered in `factory/labels.json`"),
        ("../x", "not a safe project name"),
    ],
)
def test_revise_refuses_an_unregistered_or_unsafe_name(tmp_path, slug, match):
    _labels(tmp_path, ["ai-gateway"])
    gh = FakeGitHub(
        issue=_issue(labels=(f"project:{slug}",)), pr=_pr(), comments=[{"body": MARKER}]
    )
    with pytest.raises(RuntimeError, match=match):
        ticket.revise(_args(tmp_path), gh)
    assert "did not start a rework round" in gh.posted[0][1]
    assert not (tmp_path / "out" / "review.md").exists()


def _wrote(tmp_path, body, mode=0o755, bootstrap=True, project="ai-gateway"):
    out = tmp_path / "out"
    out.mkdir()
    (out / "context.json").write_text(
        json.dumps({"project": project, "bootstrap": bootstrap})
    )
    work = tmp_path / "work"
    if body is not None:
        check = work / "projects" / project / "check"
        check.parent.mkdir(parents=True)
        check.write_text(body)
        check.chmod(mode)
    return out, work


def _check_json(out):
    return json.loads((out / "check.json").read_text())


def _git_init(work):
    work.mkdir(parents=True, exist_ok=True)
    for cmd in (
        ["init", "-q"],
        ["add", "-A"],
        [
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "base",
        ],
    ):
        subprocess.run(["git", "-C", str(work), *cmd], check=True)


def test_verify_runs_the_check_of_an_existing_project_and_writes_pass(tmp_path):
    out, work = _wrote(
        tmp_path,
        "#!/bin/sh\necho ran > ran\nexit 0\n",
        bootstrap=False,
        project="harness",
    )
    assert ticket.verify(_args(tmp_path, out=str(out), work=str(work))) == 0
    assert (work / "ran").is_file()
    assert _check_json(out) == {"result": "pass", "touched_check": False}


def test_a_failing_check_gives_fail_and_exit_zero_with_the_exit_code(tmp_path):
    out, work = _wrote(
        tmp_path, "#!/bin/sh\necho boom\nexit 3\n", bootstrap=False, project="harness"
    )
    assert ticket.main(["verify", "--out", str(out), "--work", str(work)]) == 0
    assert _check_json(out)["result"] == "fail"
    text = (out / "check-output.txt").read_text()
    assert "exit code: 3" in text and "boom" in text
    assert "./projects/harness/check" in text


def test_check_output_keeps_the_last_200_lines(tmp_path):
    out, work = _wrote(
        tmp_path,
        "#!/bin/sh\nseq 1 500\n",
        bootstrap=False,
        project="harness",
    )
    ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    lines = (out / "check-output.txt").read_text().splitlines()
    assert "500" in lines and "301" in lines and "300" not in lines


def test_a_check_that_times_out_is_a_fail(tmp_path, monkeypatch):
    real = kind.get()
    monkeypatch.setattr(
        kind, "get", lambda: dataclasses.replace(real, check_timeout_seconds=1)
    )
    out, work = _wrote(
        tmp_path, "#!/bin/sh\nsleep 5\n", bootstrap=False, project="harness"
    )
    assert ticket.verify(_args(tmp_path, out=str(out), work=str(work))) == 0
    assert _check_json(out)["result"] == "fail"
    assert "timeout" in (out / "check-output.txt").read_text()


def test_a_factory_root_ticket_with_no_root_check_is_not_run(tmp_path):
    out, work = _wrote(tmp_path, None, bootstrap=False, project=None)
    work.mkdir()
    assert ticket.verify(_args(tmp_path, out=str(out), work=str(work))) == 0
    assert _check_json(out) == {"result": "not-run", "touched_check": False}


@pytest.mark.parametrize(
    "body, mode",
    [
        ("#!/bin/sh\nexit 0\n", 0o644),
        (None, None),
    ],
)
def test_a_bootstrap_with_no_executable_check_raises_and_says_why(tmp_path, body, mode):
    out, work = _wrote(tmp_path, body, mode if mode is not None else 0o755)
    work.mkdir(exist_ok=True)
    with pytest.raises(RuntimeError, match="nothing is published"):
        ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    assert (
        "executable `projects/ai-gateway/check`"
        in (out / "check-missing.md").read_text()
    )
    assert not (out / "check.json").exists()


def test_the_failure_comment_quotes_the_missing_check(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "check-missing.md").write_text("no check <!-- factory:run {} -->")
    body = ticket._failure_comment(out, "https://example/run/1")
    assert "no check" in body and "<!-- factory:run" not in body


def test_touched_check_is_true_only_when_the_diff_edits_the_check_file(tmp_path):
    out, work = _wrote(
        tmp_path, "#!/bin/sh\nexit 0\n", bootstrap=False, project="harness"
    )
    _git_init(work)  # commits the check as the base
    (work / "other.txt").write_text("x")
    ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    assert _check_json(out)["touched_check"] is False
    (work / "projects" / "harness" / "check").write_text("#!/bin/sh\nexit 0\n# edit\n")
    ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    assert _check_json(out)["touched_check"] is True


def test_a_deleted_or_de_executabled_check_counts_as_touched(tmp_path):
    out, work = _wrote(
        tmp_path, "#!/bin/sh\nexit 0\n", bootstrap=False, project="harness"
    )
    _git_init(work)
    check = work / "projects" / "harness" / "check"
    check.chmod(0o644)
    ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    assert _check_json(out) == {"result": "not-run", "touched_check": True}
    check.unlink()
    ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    assert _check_json(out) == {"result": "not-run", "touched_check": True}


def test_a_factory_root_ticket_runs_the_root_check_and_writes_pass(tmp_path):
    out, work = _wrote(tmp_path, None, bootstrap=False, project=None)
    work.mkdir()
    root_check = work / "check"
    root_check.write_text("#!/bin/sh\necho ran > ran\nexit 0\n")
    root_check.chmod(0o755)
    assert ticket.verify(_args(tmp_path, out=str(out), work=str(work))) == 0
    assert (work / "ran").is_file()
    assert _check_json(out) == {"result": "pass", "touched_check": False}
    assert "command: ./check" in (out / "check-output.txt").read_text()


def test_a_new_check_file_counts_as_touched(tmp_path):
    out, work = _wrote(tmp_path, None, bootstrap=False, project="harness")
    _git_init(work)
    check = work / "projects" / "harness" / "check"
    check.parent.mkdir(parents=True)
    check.write_text("#!/bin/sh\nexit 0\n")
    check.chmod(0o755)
    ticket.verify(_args(tmp_path, out=str(out), work=str(work)))
    assert _check_json(out) == {"result": "pass", "touched_check": True}


def test_the_new_check_does_not_see_factory_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "gh-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "actions-secret")
    monkeypatch.setenv("FACTORY_SUBSCRIPTION_TOKEN", "sub-secret")
    monkeypatch.setenv("FACTORY_OPENROUTER_KEY", "or-secret")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-secret")
    monkeypatch.setenv("FACTORY_SENTINEL", "kept")
    script = (
        "#!/bin/sh\n"
        "printf 'GH=%s\\nGITHUB=%s\\nSUB=%s\\nOR=%s\\nOAUTH=%s\\nSENTINEL=%s\\n' "
        '"$GH_TOKEN" "$GITHUB_TOKEN" "$FACTORY_SUBSCRIPTION_TOKEN" '
        '"$FACTORY_OPENROUTER_KEY" "$CLAUDE_CODE_OAUTH_TOKEN" "$FACTORY_SENTINEL" > seen\n'
    )
    out, work = _wrote(tmp_path, script)
    assert ticket.verify(_args(tmp_path, out=str(out), work=str(work))) == 0
    seen = (work / "seen").read_text()
    assert seen == "GH=\nGITHUB=\nSUB=\nOR=\nOAUTH=\nSENTINEL=kept\n"
    for secret in (
        "gh-secret",
        "actions-secret",
        "sub-secret",
        "or-secret",
        "oauth-secret",
    ):
        assert secret not in seen


def test_the_check_does_not_inherit_a_foreign_virtual_env(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/tmp/foreign/.venv")
    script = (
        "#!/bin/sh\n"
        'if [ -n "${VIRTUAL_ENV:-}" ]; then\n'
        '  echo "warning: VIRTUAL_ENV=$VIRTUAL_ENV does not match the project environment path"\n'
        "  exit 1\n"
        "fi\n"
        "exit 0\n"
    )
    out, work = _wrote(tmp_path, script)
    assert ticket.verify(_args(tmp_path, out=str(out), work=str(work))) == 0
    assert _check_json(out)["result"] == "pass"
    text = (out / "check-output.txt").read_text()
    assert "does not match the project environment path" not in text
    assert "/tmp/foreign/.venv" not in text


def test_workflows_run_the_new_check_before_publish_without_secrets():
    root = Path(__file__).resolve().parents[2]
    for name in ("implement.yml", "rework.yml"):
        text = (root / ".github" / "workflows" / name).read_text()
        build = text.index("python -m factory.ticket build")
        go = text.index("- name: Install Go for the new Project")
        step = text.index("- name: Run the check")
        verify = text.index("python -m factory.ticket verify")
        publish = text.index("python -m factory.ticket publish")
        assert build < go < step < verify < publish
        go_step = text[go:step]
        assert "steps.project.outputs.bootstrap == 'true'" in go_step
        assert (
            "hashFiles(format('work/projects/{0}/go.mod', steps.project.outputs.name))"
            in go_step
        )
        assert "actions/setup-go@v7.0.0" in go_step
        assert (
            "go-version-file: work/projects/${{ steps.project.outputs.name }}/go.mod"
            in go_step
        )
        assert (
            "cache-dependency-path: work/projects/${{ steps.project.outputs.name }}/go.sum"
            in go_step
        )
        check_step = text[step:verify]
        assert "if:" not in check_step and "bootstrap" not in check_step
        assert (
            "secrets." not in check_step and "preflight.outputs.token" not in check_step
        )
        assert 'GH_TOKEN: ""' in check_step and 'GITHUB_TOKEN: ""' in check_step
    implement = (root / ".github" / "workflows" / "implement.yml").read_text()
    assert "if: failure() && steps.claim.outcome == 'success'" in implement


def test_build_prompt_without_a_work_checkout_names_the_ticket_file(tmp_path):
    """The Bench's baseline calls build_prompt(out) and edits the current directory."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "ticket.md").write_text("# bench\n")
    (out / "context.json").write_text(
        json.dumps({"project": "harness", "bootstrap": False})
    )
    prompt = ticket.build_prompt(out)
    assert str((out / "ticket.md").resolve()) in prompt
    assert ".factory/ticket.md" not in prompt
    assert not (tmp_path / ".factory").exists()


def test_build_points_the_agent_at_the_work_checkout_not_the_factory_checkout(tmp_path):
    root = tmp_path / "repo"
    work = root / "work"
    out = root / "run-out"
    work.mkdir(parents=True)
    out.mkdir()
    (out / "ticket.md").write_text("# Flush\n")
    (out / "review.md").write_text("blocker\n")
    (out / "context.json").write_text(json.dumps({"project": "ai-gateway", "pr": 3}))
    seen = {}

    def agent(prompt, **kw):
        seen["prompt"] = prompt
        seen["cwd"] = kw["cwd"]
        return Result(True, "streamed it", "success", 0.2)

    assert (
        ticket.build(_args(tmp_path, out=str(out), work=str(work)), run_agent=agent)
        == 0
    )
    prompt = seen["prompt"]
    assert seen["cwd"] == str(work.resolve())
    assert "`.factory/ticket.md`" in prompt and "`.factory/review.md`" in prompt
    assert "rework round" in prompt
    assert str(root.resolve()) not in prompt
    assert (work / ".factory" / "ticket.md").read_text() == "# Flush\n"
    assert (work / ".factory" / "review.md").read_text() == "blocker\n"
    (out / "review.md").unlink()
    ticket.stage_ticket(out, work)
    assert not (work / ".factory" / "review.md").exists()
    assert (work / ".factory" / "ticket.md").read_text() == "# Flush\n"


def test_stage_ticket_refuses_a_missing_work_checkout(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "ticket.md").write_text("# t\n")
    with pytest.raises(RuntimeError, match="does not exist"):
        ticket.stage_ticket(out, tmp_path / "missing")


def _commit(path: Path, files: dict) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    for name, text in files.items():
        dest = path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            "init",
        ],
        cwd=path,
        check=True,
    )


def _publish_out(out: Path, summary: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "context.json").write_text(
        json.dumps(
            {
                "repo": REPO,
                "issue": 4,
                "title": "Add a loop",
                "branch": "factory/issue-4",
                "pr": None,
                "project": "harness",
                "bootstrap": False,
            }
        )
    )
    (out / "ticket.md").write_text("# t\n")
    (out / "summary.md").write_text(summary)


def test_an_unchanged_work_tree_posts_the_agent_summary(tmp_path, capsys):
    root = tmp_path / "repo"
    work = root / "work"
    out = root / "run-out"
    ignore = (Path(__file__).resolve().parents[2] / ".gitignore").read_text()
    assert "/.factory/" in ignore
    _commit(root, {"README.md": "factory\n"})
    _commit(work, {".gitignore": ignore, "README.md": "work\n"})
    _publish_out(out, "I edited the other checkout.\n")
    ticket.stage_ticket(out, work)
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", ".factory/ticket.md"], cwd=work, check=False
    )
    assert ignored.returncode == 0
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    args = _args(tmp_path, out=str(out), work=str(work))
    with pytest.raises(RuntimeError, match="nothing to publish") as raised:
        ticket.publish(args, gh)
    assert (out / "unchanged.md").read_text().strip() == str(raised.value)
    assert gh.posted == []
    assert "changes outside" not in (out / "unchanged.md").read_text()
    code = ticket.main(
        [
            "publish",
            "--out",
            str(out),
            "--work",
            str(work),
            "--app-slug",
            "harness-factory",
        ]
    )
    assert code == 1
    logged = capsys.readouterr().out
    assert "nothing to publish" in logged
    assert "posted on the Ticket" in logged
    assert "::error title=Factory publish failed::" in logged
    assert ticket.release(args, gh) == 0
    assert gh.removed == ["in-progress"]
    body = gh.posted[0][1]
    assert "I edited the other checkout." in body
    assert "The agent's summary:" in body
    assert "nothing to publish" in body
    assert "posted on the Ticket" in body
    assert "https://run" in body
    log = subprocess.run(
        ["git", "log", "--oneline"],
        cwd=work,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "factory:" not in log.stdout


def test_an_unchanged_work_tree_names_edits_in_the_factory_checkout(tmp_path):
    root = tmp_path / "repo"
    work = root / "work"
    out = root / "run-out"
    gateway = "projects/ai-gateway/internal/gateway/gateway.go"
    _commit(root, {gateway: "package gateway\n"})
    _commit(work, {".gitignore": "/.factory/\n", "README.md": "work\n"})
    _publish_out(out, "The change is in gateway.go.\n")
    (root / gateway).write_text("package gateway\n// streamed\n")
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    args = _args(tmp_path, out=str(out), work=str(work))
    with pytest.raises(RuntimeError, match="gateway.go") as raised:
        ticket.publish(args, gh)
    message = str(raised.value)
    assert "nothing to publish" in message
    assert gateway in message
    listed = message.split("pull request:\n", 1)[1]
    assert "work/" not in listed and "run-out" not in listed
    assert ticket.release(args, gh) == 0
    body = gh.posted[0][1]
    assert "The change is in gateway.go." in body and gateway in body


def test_release_leaves_the_summary_out_when_publish_did_not_refuse(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "summary.md").write_text("I changed files.\n")
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    ticket.release(_args(tmp_path, out=str(out)), gh)
    assert "I changed files." not in gh.posted[0][1]
    assert "failed" in gh.posted[0][1]


def test_publish_commits_when_the_work_tree_changed(tmp_path, monkeypatch, capsys):
    out = tmp_path / "out"
    _publish_out(out, "did it\n")
    calls = []

    def fake_git(work, *args):
        calls.append(args)
        if args[:2] == ("status", "--porcelain"):
            return " M README.md\n"
        return ""

    monkeypatch.setattr(ticket, "_git", fake_git)
    gh = FakeGitHub(issue=_issue())
    gh.bot_user_id = lambda slug: 42
    gh.create_draft_pr = lambda repo, base, head, title, body: (
        "https://github.com/travism26/harness-lab/pull/9"
    )
    monkeypatch.setenv("GH_TOKEN", "token")
    assert (
        ticket.publish(_args(tmp_path, out=str(out), work=str(tmp_path / "work")), gh)
        == 0
    )
    assert calls[0] == ("add", "-A")
    assert calls[1][0] == "status"
    assert any("commit" in c for c in calls)
    assert not (out / "unchanged.md").exists()
    assert "https://github.com/travism26/harness-lab/pull/9" in capsys.readouterr().out


def test_build_prompt_does_not_stage_files(tmp_path):
    out = tmp_path / "out"
    work = tmp_path / "work"
    work.mkdir()
    out.mkdir()
    (out / "ticket.md").write_text("# t\n")
    (out / "review.md").write_text("fix\n")
    (out / "context.json").write_text(json.dumps({"project": "harness"}))
    prompt = ticket.build_prompt(out, ".factory/ticket.md", ".factory/review.md")
    assert "`.factory/ticket.md`" in prompt and "`.factory/review.md`" in prompt
    assert list(work.iterdir()) == []


def test_a_branch_without_the_gitignore_line_does_not_commit_the_staged_ticket(
    tmp_path,
):
    work = tmp_path / "work"
    out = tmp_path / "out"
    _commit(work, {"README.md": "work\n"})
    _publish_out(out, "I edited gateway.go.\n")
    ticket.stage_ticket(out, work)
    ticket._exclude_staged(work)
    ignored = subprocess.run(
        ["git", "check-ignore", "-v", ".factory/ticket.md"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ignored.returncode == 0
    assert "info/exclude" in ignored.stdout
    exclude = (work / ".git" / "info" / "exclude").read_text().splitlines()
    assert exclude.count("/.factory/") == 1
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    with pytest.raises(RuntimeError, match="nothing to publish") as raised:
        ticket.publish(_args(tmp_path, out=str(out), work=str(work)), gh)
    assert (out / "unchanged.md").read_text().strip() == str(raised.value)
    log = subprocess.run(
        ["git", "log", "--oneline"],
        cwd=work,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "factory:" not in log.stdout
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=work,
        capture_output=True,
        text=True,
        check=True,
    )
    assert status.stdout.strip() == ""


def test_porcelain_path_takes_the_destination_of_a_rename():
    assert ticket._porcelain_path('R  "old file.go" -> "new file.go"') == "new file.go"
    assert (
        ticket._porcelain_path(' M "projects/ai-gateway/my file.go"')
        == "projects/ai-gateway/my file.go"
    )


def test_review_and_rework_check_out_the_factory_from_the_default_branch():
    """base.sha is frozen when the PR opens, so an open PR would run stale scripts."""
    root = Path(__file__).resolve().parents[2]
    for name in ("review.yml", "rework.yml"):
        text = (root / ".github" / "workflows" / name).read_text()
        start = text.index("- name: Check out the factory")
        step = text[start : text.index("\n\n", start)]
        assert "ref: ${{ github.event.repository.default_branch }}" in step
        assert "persist-credentials: false" in step
        for line in text.splitlines():
            if line.strip().startswith("ref:"):
                assert "base.sha" not in line


def test_release_labels_the_ticket_failed(tmp_path):
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    ticket.release(_args(tmp_path), gh)
    assert gh.added == ["factory:failed"]


def test_claim_removes_a_stale_failed_label(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(
        issue=_issue(labels=("factory:start", "factory-failed", "project:harness"))
    )
    ticket.claim(_args(tmp_path), gh)
    assert gh.removed == ["factory:start", "factory-failed"]


def test_revise_removes_a_stale_failed_label(tmp_path):
    _root(tmp_path)
    pr = _pr()
    pr["labels"] = pr["labels"] + [{"name": "factory-failed"}]
    pr["headRefOid"] = "ba2ea98635fd261912159e8bc8f4f54f1f5411d0"
    comment = f"{MARKER}\n## Factory review: BLOCKED\n\nx\n"
    gh = FakeGitHub(issue=_issue(), pr=pr, comments=[{"body": comment}])
    ticket.revise(_args(tmp_path), gh)
    assert gh.removed == ["factory-failed"]


def test_fail_pr_labels_the_pr_once(tmp_path):
    gh = FakeGitHub(pr=_pr())
    ticket.fail_pr(_args(tmp_path), gh)
    assert gh.added == ["factory:failed"]
    gh = FakeGitHub(pr={**_pr(), "labels": [{"name": "factory-failed"}]})
    ticket.fail_pr(_args(tmp_path), gh)
    assert gh.added == []


def test_claim_names_the_spec_and_the_approval(tmp_path):
    _root(tmp_path)
    gh = FakeGitHub(
        issue=_issue(labels=("factory:start", "project:harness", "ready-for-agent"))
    )
    gh.approval = lambda repo, number: {
        "spec": 229,
        "login": "travism26",
        "approved_at": "2026-11-25T11:27:00Z",
    }
    assert ticket.claim(_args(tmp_path), gh) == 0
    body = gh.posted[0][1]
    assert "#229" in body
    assert "travism26" in body
    assert "2026-11-25T11:27:00Z" in body


def test_claim_stops_before_the_agent_when_the_body_names_an_outside_path(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = (
        "## Parent\n\nSpec #226.\n\n"
        "Write `.claude/settings.json` and the root `pyproject.toml`.\n"
        "Do not edit `.github/workflows/x.yml`.\n"
    )
    gh = FakeGitHub(issue=issue)
    with pytest.raises(ticket.Refused, match="outside the allowed list"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.removed == ["factory:start"]
    assert gh.added == ["factory:run-local"]
    assert "factory:in-progress" not in gh.added
    assert not (tmp_path / "out" / "context.json").exists()
    assert gh.posted[0][1] == scope.run_local_comment(
        number=4,
        title="Add a loop",
        repo=REPO,
        parent=226,
        paths=[".claude/settings.json", "pyproject.toml"],
    )
    assert "Retry:" not in gh.posted[0][1]


def test_claim_writes_the_parent_spec_beside_the_ticket(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = (
        "Parent spec: #287.\n\nThe section is described in the parent spec.\n"
    )
    spec = {"title": "Unusual cost", "body": "Left out of the cost baseline.\n"}
    gh = _ParentGitHub(issue, spec)
    assert ticket.claim(_args(tmp_path), gh) == 0
    text = (tmp_path / "out" / "spec.md").read_text()
    assert text == "# Unusual cost\n\nLeft out of the cost baseline.\n"
    prompt = ticket.build_prompt(tmp_path / "out", ".factory/ticket.md")
    assert "`.factory/spec.md`" in prompt
    assert "no GitHub token" in prompt
    work = tmp_path / "work"
    work.mkdir()
    ticket.stage_ticket(tmp_path / "out", work)
    assert (work / ".factory" / "spec.md").read_text() == text


def test_claim_reads_a_parent_spec_named_only_in_the_body(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = "Parent spec: #287.\n"
    gh = FakeGitHub(issue=issue)
    gh.issue = lambda repo, number: (
        {"title": "From the body", "body": "Follow this.\n"} if number == 287 else issue
    )
    assert ticket.claim(_args(tmp_path), gh) == 0
    assert (tmp_path / "out" / "spec.md").read_text().startswith("# From the body\n")


def test_claim_refuses_when_the_parent_spec_cannot_be_read(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = (
        "Parent spec: #287.\n\nThe section is described in the parent spec.\n"
    )
    gh = _ParentGitHub(issue, fail=True)
    with pytest.raises(ticket.Refused, match="could not read the parent Spec #287"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.removed == ["factory:start"]
    assert "factory:in-progress" not in gh.added
    assert not (tmp_path / "out" / "context.json").exists()
    assert "could not read the parent Spec #287" in gh.posted[0][1]
    assert "no token" in gh.posted[0][1]


def test_revise_refuses_when_the_parent_spec_cannot_be_read(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = "Parent spec: #287.\n"
    gh = _ParentGitHub(issue, fail=True)
    gh._pr = _pr()
    gh._comments = [{"body": f"{MARKER}\nfix it"}]
    with pytest.raises(RuntimeError, match="could not read the parent Spec #287"):
        ticket.revise(_args(tmp_path), gh)
    assert "could not read the parent Spec #287" in gh.posted[0][1]
    assert not (tmp_path / "out" / "context.json").exists()


def test_claim_starts_when_the_body_stays_inside_the_edit_list(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = (
        "Edit `factory/ticket.py` and `docs/factory/README.md`. "
        "Do not edit `.github/workflows/x.yml`.\n"
    )
    gh = FakeGitHub(issue=issue)
    assert ticket.claim(_args(tmp_path), gh) == 0
    assert gh.added == ["factory:in-progress"]
    assert "factory:run-local" not in gh.added


def test_claim_bootstraps_when_the_body_names_the_root_manifest(tmp_path):
    _labels(tmp_path, ["ai-gateway"])
    issue = _issue(labels=("factory:start", "project:ai-gateway"))
    issue["body"] = "Add `projects/ai-gateway/check`, `pyproject.toml` and `uv.lock`.\n"
    gh = FakeGitHub(issue=issue)
    assert ticket.claim(_args(tmp_path), gh) == 0
    ctx = json.loads((tmp_path / "out" / "context.json").read_text())
    assert ctx["project"] == "ai-gateway" and ctx["bootstrap"] is True
    assert "factory:run-local" not in gh.added


def test_claim_stops_an_unlabelled_ticket_that_names_a_project(tmp_path):
    issue = _issue(labels=("factory:start",))
    issue["body"] = "Touch `projects/other/check`.\n"
    gh = FakeGitHub(issue=issue)
    with pytest.raises(ticket.Refused, match="projects/other/check"):
        ticket.claim(_args(tmp_path), gh)
    assert gh.added == ["factory:run-local"]
    assert not (tmp_path / "out" / "context.json").exists()


def test_revise_stops_when_the_ticket_names_an_outside_path(tmp_path):
    _root(tmp_path)
    issue = _issue(labels=("project:harness",))
    issue["body"] = "Also write `.claude/settings.json`.\n"
    gh = FakeGitHub(issue=issue, pr=_pr(), comments=[{"body": MARKER}])
    with pytest.raises(RuntimeError, match="outside the allowed list"):
        ticket.revise(_args(tmp_path), gh)
    assert gh.added == ["factory:run-local"]
    assert not (tmp_path / "out" / "review.md").exists()


def test_publish_does_not_commit_a_path_outside_the_edit_list(tmp_path):
    work = tmp_path / "work"
    out = tmp_path / "out"
    _commit(work, {".gitignore": "/.factory/\n", "README.md": "work\n"})
    _publish_out(out, "Added a hook.\n")
    dest = work / ".claude" / "settings.json"
    dest.parent.mkdir()
    dest.write_text("{}\n")
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    args = _args(tmp_path, out=str(out), work=str(work))
    with pytest.raises(RuntimeError, match="outside the allowed list"):
        ticket.publish(args, gh)
    assert json.loads((out / "scope.json").read_text())["paths"] == [
        ".claude/settings.json"
    ]
    log = subprocess.run(
        ["git", "log", "--oneline"],
        cwd=work,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "factory:" not in log.stdout
    assert ticket.release(args, gh) == 0
    assert gh.removed == ["in-progress"]
    assert gh.added == ["factory:run-local"]
    assert "`Closes #4`" in gh.posted[0][1]
    assert ".claude/settings.json" in gh.posted[0][1]
    assert not hasattr(gh, "created")


def test_an_unchanged_summary_that_names_an_outside_path_is_run_local(tmp_path):
    work = tmp_path / "work"
    out = tmp_path / "out"
    _commit(work, {".gitignore": "/.factory/\n", "README.md": "work\n"})
    _publish_out(out, "The hook has to live at `.claude/hooks/block_secret.py`.\n")
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    args = _args(tmp_path, out=str(out), work=str(work))
    with pytest.raises(RuntimeError, match="nothing to publish"):
        ticket.publish(args, gh)
    assert json.loads((out / "scope.json").read_text())["paths"] == [
        ".claude/hooks/block_secret.py"
    ]
    assert ticket.release(args, gh) == 0
    assert gh.added == ["factory:run-local"]
    assert "`Closes #4`" in gh.posted[0][1]


def test_an_unchanged_summary_that_only_refuses_github_stays_failed(tmp_path):
    work = tmp_path / "work"
    out = tmp_path / "out"
    _commit(work, {".gitignore": "/.factory/\n", "README.md": "work\n"})
    _publish_out(out, "Do not edit `.github/workflows/x.yml`.\n")
    gh = FakeGitHub(issue=_issue(labels=("in-progress",)))
    args = _args(tmp_path, out=str(out), work=str(work))
    with pytest.raises(RuntimeError, match="nothing to publish"):
        ticket.publish(args, gh)
    assert not (out / "scope.json").exists()
    assert ticket.release(args, gh) == 0
    assert gh.added == ["factory:failed"]
