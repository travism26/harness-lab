import ast
import json
import sys
from pathlib import Path

import pytest

from factory import ci_projects, impact
from factory.impact import (
    Finding,
    Impact,
    Rule,
    classify,
    format_report,
    load_rules,
    main,
)

ROOT = Path(__file__).resolve().parents[2]
RULES = load_rules((ROOT / "factory" / "impact_paths.json").read_text(encoding="utf-8"))

EXPECTED_ROWS = [
    (".github/workflows/*", "A workflow file decides what the factory and CI run."),
    (".github/actions/**", "A composite action is code a workflow runs."),
    ("factory/switch_rule.py", "The switch rule chooses the Claude Code login."),
    ("factory/labels.json", "Label config decides which issues the factory starts."),
    ("factory/claude.py", "This module runs Claude Code and scrubs credential values."),
    ("factory/github.py", "The GitHub client is the module that uses the App token."),
    (
        "uv.lock",
        "The root lockfile pins the dependency set every Python Project installs.",
    ),
    ("**/go.sum", "A Go lockfile pins the modules a Project builds."),
    ("**/package-lock.json", "An npm lockfile pins the packages a Project installs."),
    ("**/migrations/**", "A database migration is hard to undo."),
]


def reason_for(pattern):
    return dict(EXPECTED_ROWS)[pattern]


def test_real_rules_file_is_the_ten_rows():
    assert [(r.pattern, r.reason) for r in RULES] == EXPECTED_ROWS


def test_shared_tuples_match_ci_projects():
    assert impact.SHARED_PREFIXES == ci_projects.SHARED_PREFIXES
    assert impact.SHARED_FILES == ci_projects.SHARED_FILES


@pytest.mark.parametrize(
    "path,pattern",
    [
        (".github/workflows/ci.yml", ".github/workflows/*"),
        (".github/workflows/review.yaml", ".github/workflows/*"),
        (".github/actions/factory-preflight/action.yml", ".github/actions/**"),
        ("factory/switch_rule.py", "factory/switch_rule.py"),
        ("factory/labels.json", "factory/labels.json"),
        ("factory/claude.py", "factory/claude.py"),
        ("factory/github.py", "factory/github.py"),
        ("uv.lock", "uv.lock"),
        ("projects/agent-identity/go.sum", "**/go.sum"),
        ("go.sum", "**/go.sum"),
        ("projects/ts-sandbox/package-lock.json", "**/package-lock.json"),
        ("projects/harness/migrations/001_init.sql", "**/migrations/**"),
    ],
)
def test_sensitive_path_is_high_with_its_reason(path, pattern):
    result = classify([path], RULES)
    assert result.level == "high"
    assert result.findings == (Finding(path, reason_for(pattern)),)


def test_uv_lock_is_high_and_shared():
    result = classify(["uv.lock"], RULES)
    assert result.shared is True
    assert result.level == "high"


def test_docs_only_is_low():
    result = classify(
        [
            "docs/factory/README.md",
            "docs/adr/0008-one-repo-one-factory-projects-in-projects-dir.md",
        ],
        RULES,
    )
    assert result == Impact("low", 2, 1, False, ())


def test_three_folders_is_medium():
    paths = [
        "docs/agents/domain.md",
        "experiments/README.md",
        "projects/harness/README.md",
    ]
    assert classify(paths, RULES) == Impact("medium", 3, 3, False, ())


def test_two_folders_stay_low():
    result = classify(["docs/agents/domain.md", "projects/harness/README.md"], RULES)
    assert result == Impact("low", 2, 2, False, ())


def test_twenty_files_in_one_folder_stay_low():
    paths = [f"projects/harness/f{i}.py" for i in range(20)]
    assert classify(paths, RULES) == Impact("low", 20, 1, False, ())


@pytest.mark.parametrize("path", ["factory/ticket.py", "factory/ci_gate.py"])
def test_ordinary_factory_file_is_medium_and_shared(path):
    assert classify([path], RULES) == Impact("medium", 1, 1, True, ())


def test_root_manifest_is_medium_shared_no_folder():
    assert classify(["pyproject.toml"], RULES) == Impact("medium", 1, 0, True, ())


def test_two_projects_are_low_and_not_shared():
    result = classify(["projects/harness/a.py", "projects/agent-identity/b.py"], RULES)
    assert result == Impact("low", 2, 1, False, ())


@pytest.mark.parametrize(
    "path",
    [
        "experiments/clickhouse-podcast-analytics/schema/01_tables.sql",
        "projects/spring-sandbox/build.gradle",
        ".GitHub/workflows/ci.yml",
    ],
)
def test_quiet_paths_stay_low(path):
    result = classify([path], RULES)
    assert result.level == "low"
    assert result.shared is False
    assert result.findings == ()


def test_root_file_adds_no_folder():
    assert classify(["README.md"], RULES) == Impact("low", 1, 0, False, ())


@pytest.mark.parametrize("paths", [[], [""], ["", "   ", "\t"]])
def test_empty_input_is_the_empty_report(paths):
    assert classify(paths, RULES) == Impact("low", 0, 0, False, ())


def test_duplicates_count_once():
    result = classify(["docs/a.md", "docs/a.md", "./docs/a.md", "docs\\a.md"], RULES)
    assert result.files == 1


def test_dot_slash_and_backslash_forms_match_the_plain_path():
    plain = classify(["docs/agents/domain.md"], RULES)
    assert classify(["./docs/agents/domain.md"], RULES) == plain
    assert classify(["docs\\agents\\domain.md"], RULES) == plain


def test_trailing_slash_is_dropped():
    assert classify(["docs/agents/"], RULES).files == 1


@pytest.mark.parametrize(
    "path", ["../secret", "/etc/passwd", "docs/../x", "docs//x", "docs/./x"]
)
def test_paths_outside_the_repo_are_dropped(path):
    assert classify([path], RULES) == Impact("low", 0, 0, False, ())


def test_findings_keep_path_order():
    paths = ["uv.lock", "docs/a.md", ".github/workflows/ci.yml"]
    result = classify(paths, RULES)
    assert [f.path for f in result.findings] == ["uv.lock", ".github/workflows/ci.yml"]


def test_first_matching_rule_wins():
    rules = (Rule("a/*", "first"), Rule("a/b", "second"))
    assert classify(["a/b"], rules).findings == (Finding("a/b", "first"),)


def test_star_does_not_cross_a_slash_and_double_star_does():
    rules = (Rule("a/*", "star"),)
    assert classify(["a/b/c"], rules).findings == ()
    deep = (Rule("a/**", "deep"),)
    assert len(classify(["a/b/c"], deep).findings) == 1
    assert len(classify(["a"], deep).findings) == 1


def test_question_mark_and_brackets_are_literal():
    assert classify(["ab"], (Rule("a?", "q"),)).findings == ()
    assert len(classify(["a?"], (Rule("a?", "q"),)).findings) == 1
    assert len(classify(["a[1]"], (Rule("a[1]", "b"),)).findings) == 1


def good(**row):
    return json.dumps({"patterns": [{"pattern": "x/y", "reason": "why", **row}]})


def test_load_rules_accepts_good_and_ignores_unknown_keys():
    text = json.dumps(
        {"patterns": [{"pattern": "x/y", "reason": "why", "extra": 1}], "more": 2}
    )
    assert load_rules(text) == (Rule("x/y", "why"),)


@pytest.mark.parametrize(
    "text",
    [
        good(reason="  "),
        good(pattern="/abs"),
        good(pattern="a/../b"),
        good(pattern="a//b"),
        good(pattern=""),
        json.dumps(
            {
                "patterns": [
                    {"pattern": "a", "reason": "r"},
                    {"pattern": "a", "reason": "s"},
                ]
            }
        ),
        json.dumps([]),
        json.dumps({"patterns": "no"}),
    ],
)
def test_load_rules_rejects(text):
    with pytest.raises(ValueError):
        load_rules(text)


def test_format_report_empty_shape():
    assert format_report(classify([], RULES)) == (
        "## Impact\n\n**Level:** low\n**Files:** 0\n**Folders:** 0\n**Shared:** no\n\n"
        "**Sensitive:** none\n"
    )


def test_format_report_hit_shape():
    report = format_report(classify([".github/workflows/ci.yml"], RULES))
    assert report == (
        "## Impact\n\n**Level:** high\n**Files:** 1\n**Folders:** 1\n**Shared:** yes\n\n"
        "**Sensitive:**\n"
        "- .github/workflows/ci.yml: A workflow file decides what the factory and CI run.\n"
    )
    assert "`" not in report


def run(tmp_path, capsys, content):
    paths = tmp_path / "paths.txt"
    paths.write_text(content, encoding="utf-8")
    code = main(["--paths", str(paths)])
    return code, capsys.readouterr()


def test_main_prints_report_and_exits_zero_for_high(tmp_path, capsys):
    code, out = run(tmp_path, capsys, ".github/workflows/ci.yml\n")
    assert code == 0
    assert out.out.startswith("## Impact\n\n**Level:** high\n")


def test_main_docs_only(tmp_path, capsys):
    code, out = run(
        tmp_path,
        capsys,
        "docs/factory/README.md\ndocs/adr/0008-one-repo-one-factory-projects-in-projects-dir.md\n",
    )
    assert code == 0
    assert out.out == (
        "## Impact\n\n**Level:** low\n**Files:** 2\n**Folders:** 1\n**Shared:** no\n\n"
        "**Sensitive:** none\n"
    )


@pytest.mark.parametrize("content", ["", "\n\n  \n"])
def test_main_empty_file_is_low_exit_zero(tmp_path, capsys, content):
    code, out = run(tmp_path, capsys, content)
    assert code == 0
    assert "**Files:** 0" in out.out


def test_main_missing_paths_file_exits_one(tmp_path, capsys):
    assert main(["--paths", str(tmp_path / "nope")]) == 1
    assert capsys.readouterr().err


def test_main_non_utf8_paths_file_exits_one(tmp_path, capsys):
    paths = tmp_path / "paths.txt"
    paths.write_bytes(b"\xff\xfe\x00bad\n")
    assert main(["--paths", str(paths)]) == 1
    assert capsys.readouterr().err


def test_main_missing_rules_file_exits_one(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(impact, "RULES_FILE", tmp_path / "missing.json")
    code, out = run(tmp_path, capsys, "a/b\n")
    assert code == 1
    assert out.err


def test_main_bad_rules_exit_one(tmp_path, capsys, monkeypatch):
    bad = tmp_path / "rules.json"
    bad.write_text(good(reason=""), encoding="utf-8")
    monkeypatch.setattr(impact, "RULES_FILE", bad)
    code, out = run(tmp_path, capsys, "a/b\n")
    assert code == 1
    assert out.err


def test_main_non_utf8_rules_exit_one(tmp_path, capsys, monkeypatch):
    bad = tmp_path / "rules.json"
    bad.write_bytes(b"\xff\xfe")
    monkeypatch.setattr(impact, "RULES_FILE", bad)
    code, _ = run(tmp_path, capsys, "a/b\n")
    assert code == 1


def test_main_without_paths_exits_two(capsys):
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_module_imports_standard_library_only():
    tree = ast.parse((ROOT / "factory" / "impact.py").read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module.split(".")[0])
    banned = {"subprocess", "socket", "http", "urllib"}
    assert not (mods - sys.stdlib_module_names)
    assert not (mods & banned)
