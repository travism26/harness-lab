from pathlib import Path

import pytest
from test_guide import FIXTURES, POST_ROW, assert_only, copy_good, edit, rule_ids, run

DOC_ROW = "| Doc | https://example.com/doc | 2026-12-11 | doc | full |"


def test_source_row() -> None:
    assert_only("source-row")


def test_unlisted_source() -> None:
    assert_only("unlisted-source")


def test_source_unread() -> None:
    assert_only("source-unread")


def test_unlisted_source_and_source_unread_differ_by_one_cell() -> None:
    left = (FIXTURES / "unlisted-source" / "sources.md").read_text().splitlines()
    right = (FIXTURES / "source-unread" / "sources.md").read_text().splitlines()
    cells = [
        (a, b)
        for x, y in zip(left, right, strict=True)
        for a, b in zip(x.split("|"), y.split("|"), strict=True)
        if a != b
    ]
    assert len(left) == len(right)
    assert len(cells) == 1
    for name in ("guide.json", "layers/01-codebase-shape.md"):
        one = (FIXTURES / "unlisted-source" / name).read_bytes()
        two = (FIXTURES / "source-unread" / name).read_bytes()
        assert one == two


@pytest.mark.parametrize(
    "row",
    [
        "| X | https://example.com/x | 2026-12-11 | doc |",
        "| X | https://example.com/x | 2026-12-11 | doc | full | extra |",
        "| X | http://example.com/x | 2026-12-11 | doc | full |",
        "| X | example.com/x | 2026-12-11 | doc | full |",
        "| X |  | 2026-12-11 | doc | full |",
        "| X | https://example.com/x | 20261211 | doc | full |",
        "| X | https://example.com/x | 2026-02-30 | doc | full |",
        "| X | https://example.com/x | 2026-2-3 | doc | full |",
        "| X | https://example.com/x |  | doc | full |",
        "| X | https://example.com/x | 2026-12-11 | blog | full |",
        "| X | https://example.com/x | 2026-12-11 | doc | all |",
        "| X | https://example.com/post | 2026-12-11 | doc | full |",
    ],
)
def test_bad_source_row(tmp_path: Path, row: str) -> None:
    root = copy_good(tmp_path)
    edit(root, "sources.md", POST_ROW, POST_ROW + "\n" + row)
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"source-row"})


def test_bad_cell_does_not_unlist_the_url(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    edit(
        root,
        "sources.md",
        POST_ROW,
        "| Post | https://example.com/post | 2026-12-11 | blog | full |",
    )
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"source-row"})


@pytest.mark.parametrize("header", ["| Name | URL | Retrieved | Kind | Read |", None])
def test_bad_or_missing_header_is_one_finding(
    tmp_path: Path, header: str | None
) -> None:
    root = copy_good(tmp_path)
    old = "| Source | URL | Retrieved | Kind | Read |\n| --- | --- | --- | --- | --- |"
    edit(
        root,
        "sources.md",
        old,
        header + "\n| --- | --- | --- | --- | --- |" if header else "",
    )
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"source-row"})
    assert len(result.stderr.splitlines()) == 1


def test_no_table_is_one_finding(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    (root / "sources.md").write_text("no table here\n", encoding="utf-8")
    result = run(root)
    assert rule_ids(result.stderr) >= {"source-row"}


def test_loaded_source_may_back_an_inference_line(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    edit(root, "sources.md", DOC_ROW, DOC_ROW.replace("| full |", "| loaded |"))
    edit(
        root,
        "layers/01-codebase-shape.md",
        "[doc] A synthetic note about a tool's docs.",
        "[inference] A synthetic note about a tool's docs.",
    )
    assert run(root).returncode == 0
