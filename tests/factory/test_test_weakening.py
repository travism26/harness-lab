"""The test-weakening report: `weakenings` on string-fixture diffs, and the CLI around it."""

import ast
import sys
from pathlib import Path

import pytest

from factory.test_weakening import Weakening, format_report, main, weakenings

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = "tests/test_sample.py"


def text(*rows: str) -> str:
    return "\n".join(rows) + "\n"


def edit(path: str, *rows: str) -> str:
    return text(
        f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}", *rows
    )


def deleted_file(path: str, *rows: str) -> str:
    return text(
        f"diff --git a/{path} b/{path}",
        "deleted file mode 100644",
        f"--- a/{path}",
        "+++ /dev/null",
        *rows,
    )


def new_file(path: str, *rows: str) -> str:
    return text(
        f"diff --git a/{path} b/{path}",
        "new file mode 100644",
        "--- /dev/null",
        f"+++ b/{path}",
        *rows,
    )


def swap(old: str, new: str, path: str = SAMPLE) -> str:
    return edit(
        path,
        "@@ -1,3 +1,3 @@",
        " def test_sample():",
        f"-    {old}",
        f"+    {new}",
        "     return",
    )


def one(path: str, line: int, kind: str, excerpt: str) -> tuple[Weakening, ...]:
    return (Weakening(path, line, kind, excerpt),)


def test_a_removed_assert_is_reported_at_its_old_line():
    diff = edit(
        SAMPLE,
        "@@ -1,4 +1,3 @@",
        " def test_sample():",
        "-    assert x == y",
        "     assert True",
        "     return",
    )
    assert weakenings(diff) == one(SAMPLE, 2, "removed-assert", "assert x == y")


@pytest.mark.parametrize(
    "new",
    ["assert y in x", "assert x >= y", "assert x is not None"],
)
def test_equality_widened_to_in_ge_or_not_none_is_loosened(new):
    assert weakenings(swap("assert x == y", new)) == one(
        SAMPLE, 2, "loosened-assert", new
    )


def test_six_sibling_loosenings_report_their_new_lines():
    cases = [
        (1, "test_le", "assert x <= y"),
        (10, "test_gt", "assert x > y"),
        (20, "test_lt", "assert x < y"),
        (30, "test_not_in", "assert y not in x"),
        (40, "test_is_none", "assert y is None"),
        (50, "test_bare", "assert x"),
    ]
    rows = []
    for start, name, new in cases:
        rows += [
            f"@@ -{start},3 +{start},3 @@",
            f" def {name}():",
            "-    assert x == y",
            f"+    {new}",
            "     return",
        ]
    found = weakenings(edit(SAMPLE, *rows))
    assert [(w.line, w.kind, w.excerpt) for w in found] == [
        (2, "loosened-assert", "assert x <= y"),
        (11, "loosened-assert", "assert x > y"),
        (21, "loosened-assert", "assert x < y"),
        (31, "loosened-assert", "assert y not in x"),
        (41, "loosened-assert", "assert y is None"),
        (51, "loosened-assert", "assert x"),
    ]


def test_a_dropped_message_is_ignored_when_comparing():
    found = weakenings(swap('assert x == y, "same"', 'assert y in x, "member"'))
    assert [w.kind for w in found] == ["loosened-assert"]


def added_line(line: str) -> str:
    return edit(SAMPLE, "@@ -0,0 +1 @@", f"+{line}")


@pytest.mark.parametrize(
    "line,kind",
    [
        ("@pytest.mark.skip", "added-skip"),
        ("@pytest.mark.xfail", "added-xfail"),
        ('@pytest.mark.skipif(True, reason="later")', "added-skip"),
        ("    pytest.skip('no')", "added-skip"),
        ("    pytest.xfail('known')", "added-xfail"),
    ],
)
def test_added_marks_are_reported_at_the_new_line(line, kind):
    assert weakenings(added_line(line)) == one(SAMPLE, 1, kind, line.strip())


def test_a_removed_skip_decorator_is_silent():
    diff = edit(SAMPLE, "@@ -1,2 +1 @@", "-@pytest.mark.skip", " def test_sample():")
    assert weakenings(diff) == ()


def test_a_deleted_file_reports_each_test_once_and_not_its_asserts():
    diff = deleted_file(
        SAMPLE,
        "@@ -1,6 +0,0 @@",
        "-def test_sample():",
        "-    assert x == y",
        "-    return",
        "-def test_other():",
        "-    assert a == b",
        "-    return",
    )
    assert weakenings(diff) == (
        Weakening(SAMPLE, 1, "deleted-test", "def test_sample():"),
        Weakening(SAMPLE, 4, "deleted-test", "def test_other():"),
    )


def test_a_deleted_async_test_is_reported():
    diff = edit(
        SAMPLE,
        "@@ -1,3 +1,0 @@",
        "-async def test_sample():",
        "-    assert x == y",
        "-    return",
    )
    assert weakenings(diff) == one(
        SAMPLE, 1, "deleted-test", "async def test_sample():"
    )


def test_an_assert_after_the_deleted_body_is_still_reported():
    diff = edit(
        SAMPLE,
        "@@ -1,5 +1,2 @@",
        "-def test_a():",
        "-    assert 1",
        "-",
        "-    return",
        "-assert later == 1",
        " def test_b():",
    )
    assert [(w.line, w.kind) for w in weakenings(diff)] == [
        (1, "deleted-test"),
        (5, "removed-assert"),
    ]


def test_delete_and_add_of_the_same_test_without_a_rename_is_silent():
    diff = deleted_file(
        "tests/test_old.py",
        "@@ -1,2 +0,0 @@",
        "-def test_sample():",
        "-    assert x == y",
    ) + new_file(
        "tests/test_new.py", "@@ -0,0 +1,2 @@", "+def test_sample():", "+    assert x"
    )
    assert weakenings(diff) == ()


def test_a_same_name_def_added_in_the_same_file_suppresses_the_record_and_the_span():
    diff = edit(
        SAMPLE,
        "@@ -1,2 +1,2 @@",
        "-def test_sample():",
        "-    assert x == y",
        "+def test_sample(arg):",
        "+    return",
    )
    assert weakenings(diff) == ()


@pytest.mark.parametrize(
    "diff",
    [
        edit(
            SAMPLE,
            "@@ -1,2 +1,3 @@",
            " def test_sample():",
            "+    assert x == y",
            "     return",
        ),
        edit("src/app.py", "@@ -1,2 +1 @@", " def run():", "-    assert x == y"),
        new_file(
            "tests/test_new.py",
            "@@ -0,0 +1,3 @@",
            "+@pytest.mark.skip",
            "+assert False",
            "+x = 1",
        ),
        swap("assert x == y", "assert x == z"),
        swap("# assert x == y", "pass"),
        swap("assert x == y", "assert y >= x"),
        text(
            "diff --git a/tests/test_old.py b/tests/test_new.py",
            "similarity index 100%",
            "rename from tests/test_old.py",
            "rename to tests/test_new.py",
        ),
        "hello\n",
        "hello",
        "",
    ],
)
def test_quiet_diffs_report_nothing(diff):
    assert weakenings(diff) == ()
    assert format_report(weakenings(diff)) == "count: 0\n"


@pytest.mark.parametrize("path", ["tests/helper.py", "pkg/widget_test.py"])
def test_python_files_under_tests_or_named_like_tests_are_in_scope(path):
    diff = edit(
        path, "@@ -1,3 +1,2 @@", " def f():", "-    assert x == y", "     return"
    )
    assert weakenings(diff) == one(path, 2, "removed-assert", "assert x == y")


@pytest.mark.parametrize(
    "path", ["tests/case.json", "pkg/helper.py", "tests/test_x.txt"]
)
def test_other_files_are_out_of_scope(path):
    diff = edit(
        path, "@@ -1,3 +1,2 @@", " def f():", "-    assert x == y", "     return"
    )
    assert weakenings(diff) == ()


def test_a_removed_raises_line_is_reported():
    diff = edit(
        SAMPLE,
        "@@ -1,3 +1,2 @@",
        " def test_sample():",
        "-    with pytest.raises(ValueError):",
        "         run()",
    )
    assert weakenings(diff) == one(
        SAMPLE, 2, "removed-raises", "with pytest.raises(ValueError):"
    )


def test_a_raises_replaced_by_another_raises_is_silent():
    diff = swap("with pytest.raises(ValueError):", "with pytest.raises(KeyError):")
    assert weakenings(diff) == ()


def test_a_rename_that_removes_an_assert_reports_the_new_path():
    diff = text(
        "diff --git a/tests/test_old.py b/tests/test_new.py",
        "similarity index 90%",
        "rename from tests/test_old.py",
        "rename to tests/test_new.py",
        "--- a/tests/test_old.py",
        "+++ b/tests/test_new.py",
        "@@ -1,3 +1,2 @@",
        " def test_sample():",
        "-    assert x == y",
        "     return",
    )
    assert weakenings(diff) == one(
        "tests/test_new.py", 2, "removed-assert", "assert x == y"
    )


def test_records_follow_the_order_of_the_diff_and_cap_the_excerpt():
    long_line = "@pytest.mark.skip  " + "x" * 300
    diff = edit(
        SAMPLE,
        "@@ -1,2 +1,2 @@",
        f"+{long_line}",
        "-assert a == b",
        "+assert a",
        " keep",
    )
    found = weakenings(diff)
    assert [w.kind for w in found] == ["added-skip", "loosened-assert"]
    assert len(found[0].excerpt) == 200


def test_the_diff_reader_handles_paths_without_git_headers():
    diff = text(
        "--- tests/test_a.py\t2026-01-01",
        "+++ tests/test_a.py\t2026-01-02",
        "@@ -1 +0,0 @@",
        "-assert x",
        "--- tests/test_b.py",
        "+++ tests/test_b.py",
        "@@ -1 +0,0 @@",
        "-assert y",
    )
    assert [(w.path, w.line) for w in weakenings(diff)] == [
        ("tests/test_a.py", 1),
        ("tests/test_b.py", 1),
    ]


def test_binary_and_combined_sections_are_skipped():
    diff = text(
        f"diff --git a/{SAMPLE} b/{SAMPLE}",
        f"Binary files a/{SAMPLE} and b/{SAMPLE} differ",
        f"diff --cc {SAMPLE}",
        f"--- a/{SAMPLE}",
        f"+++ b/{SAMPLE}",
        "@@@ -1,2 -1,2 +1,1 @@@",
        "- assert x",
    )
    assert weakenings(diff) == ()


def test_format_report_lists_each_record_then_the_count():
    items = (Weakening("a.py", 3, "added-skip", "@pytest.mark.skip"),)
    assert format_report(items) == "a.py:3 added-skip: @pytest.mark.skip\ncount: 1\n"


def test_main_prints_the_report_and_exits_zero(tmp_path, capsys):
    path = tmp_path / "x.diff"
    path.write_text(
        edit(
            SAMPLE,
            "@@ -1,4 +1,3 @@",
            " def test_sample():",
            "-    assert x == y",
            "     assert True",
            "     return",
        ),
        encoding="utf-8",
    )
    assert main(["--diff", str(path)]) == 0
    assert (
        capsys.readouterr().out
        == "tests/test_sample.py:2 removed-assert: assert x == y\ncount: 1\n"
    )


def test_main_on_a_non_diff_prints_count_zero(tmp_path, capsys):
    path = tmp_path / "x.diff"
    path.write_text("hello", encoding="utf-8")
    assert main(["--diff", str(path)]) == 0
    assert capsys.readouterr().out == "count: 0\n"


def test_main_missing_file_exits_one_with_a_reason_on_stderr(tmp_path, capsys):
    assert main(["--diff", str(tmp_path / "missing")]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "missing" in captured.err


def test_main_invalid_utf8_exits_one(tmp_path, capsys):
    path = tmp_path / "x.diff"
    path.write_bytes(b"\xff\xfe\x00bad")
    assert main(["--diff", str(path)]) == 1
    assert capsys.readouterr().err


def test_main_without_diff_exits_two():
    with pytest.raises(SystemExit) as raised:
        main([])
    assert raised.value.code == 2


def test_the_module_imports_only_the_standard_library():
    tree = ast.parse(
        (ROOT / "factory" / "test_weakening.py").read_text(encoding="utf-8")
    )
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module.split(".")[0])
    banned = {"subprocess", "socket", "http", "urllib"}
    assert not (mods - sys.stdlib_module_names)
    assert not (mods & banned)
