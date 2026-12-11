"""The Kind file: strict loading, and no change to what the factory does on this repository."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from factory import kind, review_pr, scope, ticket

FIXTURES = Path(__file__).parent / "fixtures" / "kind"
GOOD: dict[str, Any] = {
    "name": "ticket",
    "base_branch": "main",
    "projects_dir": "projects",
    "edit_list": {
        "root_dirs": ["factory", "tests/factory", "docs/adr"],
        "root_files": [
            "docs/factory/README.md",
            "GLOSSARY.md",
            "GLOSSARY-MAP.md",
            ".gitignore",
        ],
        "bootstrap_files": ["pyproject.toml", "uv.lock"],
    },
    "check": {"root": "./check", "timeout_seconds": 600},
    "prompts": {},
}


@pytest.fixture(autouse=True)
def _default_kind():
    kind.use(None)
    yield
    kind.use(None)


def write_kind(tmp_path, **changes):
    """A fixture Kind file: GOOD with `changes` applied. A None value drops the key."""
    data = json.loads(json.dumps(GOOD))
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    path = tmp_path / "factory" / "kind.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def edit(**changes):
    return {**GOOD["edit_list"], **changes}


def test_committed_kind_loads_and_equals_the_ticket():
    committed = json.loads((kind.DEFAULT_PATH).read_text())
    assert committed == GOOD
    k = kind.load(kind.DEFAULT_PATH)
    assert k.name == "ticket"
    assert k.base_branch == "main"
    assert k.projects_dir == "projects"
    assert k.root_dirs == ("factory", "tests/factory", "docs/adr")
    assert k.root_files == tuple(GOOD["edit_list"]["root_files"])
    assert k.bootstrap_files == ("pyproject.toml", "uv.lock")
    assert (k.check_root, k.lab_check, k.check_timeout_seconds) == (
        "./check",
        "check",
        600,
    )
    assert k.prompts == {}


def test_default_path_is_beside_the_module():
    assert kind.DEFAULT_PATH == Path(kind.__file__).resolve().parent / "kind.json"


def test_get_is_cached_and_loads_lazily(tmp_path):
    path = write_kind(tmp_path, name="other")
    kind.use(path)
    assert kind.get() is kind.get()
    assert kind.get().name == "other"


REFUSALS: list[tuple[str, dict[str, Any], str]] = [
    ("missing_required_key", {"base_branch": None}, "base_branch"),
    ("unknown_top_key", {"max_rework": 5}, "max_rework"),
    ("unknown_nested_key", {"check": {**GOOD["check"], "retries": 3}}, "check.retries"),
    ("wrong_type_name", {"name": 7}, "name"),
    (
        "wrong_type_edit_list",
        {"edit_list": edit(root_dirs="factory")},
        "edit_list.root_dirs",
    ),
    (
        "missing_nested_key",
        {"edit_list": {"root_dirs": [], "root_files": []}},
        "edit_list.bootstrap_files",
    ),
    ("absolute_entry", {"edit_list": edit(root_dirs=["/etc"])}, "edit_list.root_dirs"),
    (
        "dotdot_entry",
        {"edit_list": edit(root_files=["docs/../x"])},
        "edit_list.root_files",
    ),
    ("github_entry", {"edit_list": edit(root_dirs=[".github"])}, "edit_list.root_dirs"),
    (
        "under_github_entry",
        {"edit_list": edit(bootstrap_files=[".github/workflows/ci.yml"])},
        "edit_list.bootstrap_files",
    ),
    ("unsafe_projects_dir", {"projects_dir": "Pro/jects"}, "projects_dir"),
    ("empty_projects_dir", {"projects_dir": ""}, "projects_dir"),
    (
        "timeout_zero",
        {"check": {"root": "./check", "timeout_seconds": 0}},
        "check.timeout_seconds",
    ),
    (
        "timeout_high",
        {"check": {"root": "./check", "timeout_seconds": 3601}},
        "check.timeout_seconds",
    ),
    (
        "timeout_text",
        {"check": {"root": "./check", "timeout_seconds": "600"}},
        "check.timeout_seconds",
    ),
    (
        "timeout_bool",
        {"check": {"root": "./check", "timeout_seconds": True}},
        "check.timeout_seconds",
    ),
    ("unknown_prompt_key", {"prompts": {"safety": "x.txt"}}, "prompts.safety"),
    ("missing_prompt_file", {"prompts": {"build": "nope.txt"}}, "prompts.build"),
    ("prompt_outside_factory", {"prompts": {"build": "../x.txt"}}, "prompts.build"),
]


@pytest.mark.parametrize(
    "changes,key", [r[1:] for r in REFUSALS], ids=[r[0] for r in REFUSALS]
)
def test_loader_refuses(tmp_path, changes, key):
    path = write_kind(tmp_path, **changes)
    with pytest.raises(kind.KindError, match=key.replace(".", r"\.")):
        kind.load(path)


def test_refusal_through_get(tmp_path):
    kind.use(write_kind(tmp_path, max_rework=5))
    with pytest.raises(kind.KindError, match="max_rework"):
        kind.get()


def test_not_json_and_missing_file(tmp_path):
    bad = tmp_path / "kind.json"
    bad.write_text("{")
    with pytest.raises(kind.KindError):
        kind.load(bad)
    with pytest.raises(kind.KindError):
        kind.load(tmp_path / "absent.json")


ALLOWED = [
    ("factory/ticket.py", None, False, True),
    ("factory", None, False, True),
    ("tests/factory/test_kind.py", None, False, True),
    ("docs/adr/0013-x.md", None, False, True),
    ("docs/factory/README.md", None, False, True),
    ("GLOSSARY.md", None, False, True),
    ("GLOSSARY-MAP.md", None, False, True),
    (".gitignore", None, False, True),
    ("./factory/scope.py", None, False, True),
    ("projects/demo/src/a.py", "demo", False, True),
    ("projects/demo", "demo", False, True),
    ("projects/demo/src/a.py", None, False, False),
    ("projects/other/a.py", "demo", False, False),
    ("pyproject.toml", "demo", True, True),
    ("uv.lock", "demo", True, True),
    ("pyproject.toml", "demo", False, False),
    ("uv.lock", None, False, False),
    (".github/workflows/ci.yml", None, False, False),
    (".github/workflows/ci.yml", "demo", True, False),
    ("tests/other/x.py", None, False, False),
    ("factory/../secrets", None, False, False),
    ("/etc/passwd", None, False, False),
    ("docs/README.md", None, False, False),
]


@pytest.mark.parametrize("path,project,bootstrap,expected", ALLOWED)
def test_scope_allowed_is_unchanged(path, project, bootstrap, expected):
    assert scope.allowed(path, project, bootstrap) is expected


def test_scope_follows_the_kind(tmp_path):
    kind.use(
        write_kind(
            tmp_path,
            projects_dir="apps",
            edit_list=edit(root_dirs=["src"], root_files=["NOTES.md"]),
        )
    )
    assert scope.allowed("src/a.py", None, False)
    assert scope.allowed("NOTES.md", None, False)
    assert scope.allowed("apps/demo/a.py", "demo", False)
    assert not scope.allowed("factory/ticket.py", None, False)
    assert not scope.allowed("projects/demo/a.py", "demo", False)


BUILD_PROJECT = {"project": "demo-proj"}


def render_build(tmp_path, ctx, spec=False, review=False):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / "context.json").write_text(json.dumps(ctx))
    if spec:
        (out / "spec.md").write_text("spec")
    if review:
        (out / "review.md").write_text("review")
    return ticket.build_prompt(out, ".factory/ticket.md", ".factory/review.md")


def render_review(tmp_path, ci=False):
    out = tmp_path / "rev"
    out.mkdir(exist_ok=True)
    if ci:
        (out / "ci.md").write_text("ci")
    ctx = {
        "repo": "octo/demo",
        "pr": 7,
        "ticket": 12,
        "base_sha": "aaa111",
        "head_sha": "bbb222",
        "code_dir": "code",
    }
    return review_pr.build_prompt(ctx, out).replace(str(out), "<OUT>")


def snapshot(name):
    return (FIXTURES / name).read_text()


def test_snapshots_were_not_empty():
    assert len(list(FIXTURES.glob("prompt-*.txt"))) == 7


def test_build_for_a_project(tmp_path):
    assert render_build(tmp_path, BUILD_PROJECT) == snapshot("prompt-build-project.txt")


def test_build_with_a_parent_spec(tmp_path):
    got = render_build(tmp_path, BUILD_PROJECT, spec=True)
    assert got == snapshot("prompt-build-spec.txt")


def test_bootstrap(tmp_path):
    got = render_build(tmp_path, {**BUILD_PROJECT, "bootstrap": True})
    assert got == snapshot("prompt-bootstrap.txt")


def test_factory_root(tmp_path):
    assert render_build(tmp_path, {}) == snapshot("prompt-factory-root.txt")


def test_rework_round(tmp_path):
    got = render_build(tmp_path, BUILD_PROJECT, review=True)
    assert got == snapshot("prompt-rework.txt")


def test_review_without_ci(tmp_path):
    assert render_review(tmp_path) == snapshot("prompt-review.txt")


def test_review_with_ci_note(tmp_path):
    assert render_review(tmp_path, ci=True) == snapshot("prompt-review-ci.txt")


def prompt_kind(tmp_path, **prompts):
    folder = tmp_path / "factory"
    folder.mkdir(exist_ok=True)
    for key, text in prompts.items():
        (folder / f"{key}.txt").write_text(text)
    kind.use(write_kind(tmp_path, prompts={k: f"{k}.txt" for k in prompts}))


def test_build_override_keeps_checkout_in_front_and_door_at_end(tmp_path):
    prompt_kind(tmp_path, build="Build {project} from {ticket}; run {check}.")
    got = render_build(tmp_path, BUILD_PROJECT)
    body = "Build projects/demo-proj from .factory/ticket.md; run projects/demo-proj/check."
    assert got == ticket._CHECKOUT + body + ticket._DOOR
    assert got.startswith(ticket._CHECKOUT)
    assert got.endswith(ticket._DOOR)


def test_factory_root_override_gets_the_lab_check(tmp_path):
    prompt_kind(tmp_path, factory_root="Work {ticket}; run {check}.")
    got = render_build(tmp_path, {}, spec=True, review=True)
    assert got.startswith(ticket._CHECKOUT + "Work .factory/ticket.md; run ./check.")
    assert ticket._SPEC.split("{")[0] in got
    assert ticket._REWORK.split("{")[0] in got
    assert got.endswith(ticket._DOOR)


def test_bootstrap_override_replaces_only_the_bootstrap_text(tmp_path):
    prompt_kind(tmp_path, bootstrap="\n\nMake {check} in {project}.")
    got = render_build(tmp_path, {**BUILD_PROJECT, "bootstrap": True})
    assert got == (
        snapshot("prompt-build-project.txt").removesuffix(ticket._DOOR)
        + "\n\nMake projects/demo-proj/check in projects/demo-proj."
        + ticket._DOOR
    )


def test_review_override_keeps_the_response_contract(tmp_path):
    prompt_kind(tmp_path, review="Review {diff_path} for {pr_ref} against {primary}")
    got = render_review(tmp_path)
    assert "Review <OUT>/diff.patch for octo/demo#7 against Ticket #12" in got
    assert "## Spec axis" not in got
    contract = "## Door" + snapshot("prompt-review.txt").split("## Door", 1)[1]
    assert got.endswith(contract)
    assert got.count("## Door") == 1


def test_constants_are_not_reassigned(tmp_path):
    before = (ticket._BUILD, ticket._FACTORY_ROOT, ticket._BOOTSTRAP, review_pr._PROMPT)
    prompt_kind(tmp_path, build="x {ticket}", review="y")
    render_build(tmp_path, BUILD_PROJECT)
    render_review(tmp_path)
    assert before == (
        ticket._BUILD,
        ticket._FACTORY_ROOT,
        ticket._BOOTSTRAP,
        review_pr._PROMPT,
    )
    assert review_pr._PROMPT == review_pr._INSTRUCTIONS + review_pr._CONTRACT
    assert review_pr._CONTRACT.startswith("## Door")


def test_factory_root_prompt_names_every_edit_list_entry():
    k = kind.load(kind.DEFAULT_PATH)
    for entry in (*k.root_dirs, *k.root_files):
        shown = entry if "." in entry.rsplit("/", 1)[-1] else entry + "/"
        assert f"`{shown}`" in ticket._FACTORY_ROOT, entry


def test_brakes_stay_in_code():
    assert review_pr.MAX_REWORK == 2
    assert "Agent" in ticket.DENIED_TOOLS


def test_importing_the_factory_does_not_read_the_kind_file(tmp_path):
    code = (
        "from factory import kind\n"
        "kind.DEFAULT_PATH = kind.DEFAULT_PATH.with_name('absent.json')\n"
        "import factory.research, factory.ticket, factory.review_pr, factory.scope\n"
        "assert kind._loaded is None\n"
    )
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
