import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SRC = PROJECT / "src" / "determinism_layers"
PAGE = "layers/01-codebase-shape.md"
STEMS = (
    "01-codebase-shape",
    "02-static-analysis",
    "03-testing",
    "04-formal-methods",
    "05-runtime",
    "06-feedback-loop",
    "07-agent-judgment",
)
BANNED = ("socket", "http", "urllib", "subprocess")
POST_ROW = "| Post | https://example.com/post | 2026-12-11 | said | full |"
QUOTE = "> Synthetic quoted words for a fixture. [post](https://example.com/post)"


def run(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "determinism_layers", *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def rule_ids(stderr: str) -> set[str]:
    return set(re.findall(r"^.*?:\d+: ([a-z-]+): ", stderr, re.MULTILINE))


def copy_good(tmp_path: Path) -> Path:
    root = tmp_path / "guide"
    shutil.copytree(FIXTURES / "good", root)
    return root


def edit(root: Path, name: str, old: str, new: str) -> None:
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def assert_only(rule: str) -> None:
    result = run(FIXTURES / rule)
    assert result.returncode == 1
    assert result.stdout == ""
    assert rule_ids(result.stderr) == {rule}


def test_good_passes() -> None:
    result = run(FIXTURES / "good")
    assert result.returncode == 0
    assert result.stdout == "determinism-layers: ok (1 layers, 4 sources)\n"
    assert result.stderr == ""


def test_finding_line_format() -> None:
    result = run(FIXTURES / "missing-page")
    first = result.stderr.splitlines()[0]
    assert first.startswith(
        f"{(FIXTURES / 'missing-page').as_posix()}/guide.json:1: missing-page: "
    )


def test_missing_page() -> None:
    assert_only("missing-page")


def test_unlisted_page() -> None:
    assert_only("unlisted-page")


def test_heading() -> None:
    assert_only("heading")


def test_paid_off_parts() -> None:
    assert_only("paid-off-parts")


def test_untagged() -> None:
    assert_only("untagged")


def test_tag_link() -> None:
    assert_only("tag-link")


def test_quote_link() -> None:
    assert_only("quote-link")


def test_quote_long() -> None:
    assert_only("quote-long")


def test_broken_link() -> None:
    assert_only("broken-link")


def test_incomplete() -> None:
    assert_only("incomplete")


@pytest.mark.parametrize("args", [(), ("a", "b")])
def test_bad_command_line_exits_2(args: tuple[str, ...]) -> None:
    result = run(*args)
    assert result.returncode == 2
    assert result.stdout == ""


def test_folder_that_is_not_a_directory_exits_2(tmp_path: Path) -> None:
    assert run(tmp_path / "nope").returncode == 2
    assert run(FIXTURES / "good" / "guide.json").returncode == 2


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        '{"layers": []}',
        '{"layers": [], "complete": false, "extra": 1}',
        '{"layers": "01-codebase-shape", "complete": false}',
        '{"layers": [], "complete": "yes"}',
        '{"layers": ["99-unknown"], "complete": false}',
        '{"layers": ["01-codebase-shape", "01-codebase-shape"], "complete": false}',
        '{"layers": ["02-static-analysis", "01-codebase-shape"], "complete": false}',
    ],
)
def test_malformed_guide_json_exits_2(tmp_path: Path, content: str) -> None:
    root = copy_good(tmp_path)
    (root / "guide.json").write_text(content, encoding="utf-8")
    result = run(root)
    assert result.returncode == 2
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1


@pytest.mark.parametrize("name", ["guide.json", "sources.md", PAGE])
def test_non_utf8_input_exits_2(tmp_path: Path, name: str) -> None:
    root = copy_good(tmp_path)
    (root / name).write_bytes(b"\xff\xfe\x00")
    assert run(root).returncode == 2


@pytest.mark.parametrize("name", ["guide.json", "sources.md"])
def test_missing_input_exits_2(tmp_path: Path, name: str) -> None:
    root = copy_good(tmp_path)
    (root / name).unlink()
    assert run(root).returncode == 2


@pytest.mark.parametrize("words,expected", [(40, 0), (41, 1)])
def test_quote_word_boundary(tmp_path: Path, words: int, expected: int) -> None:
    root = copy_good(tmp_path)
    quote = "> " + " ".join(["word"] * words) + " [post](https://example.com/post)"
    edit(root, PAGE, QUOTE, quote)
    assert run(root).returncode == expected


def test_repeated_heading(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    edit(
        root,
        PAGE,
        "## Her words",
        "## In this Lab\n\n[inference] Again.\n\n## Her words",
    )
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"heading"})


def test_out_of_order_heading(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    edit(root, PAGE, "## Her words", "## TMP")
    edit(root, PAGE, "## In this Lab", "## Her words")
    edit(root, PAGE, "## TMP", "## In this Lab")
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"heading"})


def test_extra_heading_allowed(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    edit(
        root,
        PAGE,
        "## Her words",
        "## An extra section\n\n[inference] Extra.\n\n## Her words",
    )
    assert run(root).returncode == 0


@pytest.mark.parametrize("label", ["Signal:", "Baseline:", "No effect:"])
def test_missing_paid_off_label(tmp_path: Path, label: str) -> None:
    root = copy_good(tmp_path)
    edit(root, PAGE, label, label.rstrip(":"))
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"paid-off-parts"})


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://github.com/travism26/harness-lab/blob/main/README.md", True),
        ("https://github.com/travism26/harness-lab", True),
        ("https://github.com/travism26/harness-lab-other/x", False),
        ("#anchor", False),
    ],
)
def test_lab_link_target(tmp_path: Path, url: str, ok: bool) -> None:
    root = copy_good(tmp_path)
    edit(
        root,
        PAGE,
        "[sources](../sources.md) and [run](https://example.com/lab)",
        f"[x]({url})",
    )
    if url.startswith("https://"):
        row = f"| Repo | {url} | 2026-12-11 | lab | full |"
        edit(root, "sources.md", POST_ROW, POST_ROW + "\n" + row)
    result = run(root)
    expected = (0, set()) if ok else (1, {"tag-link"})
    assert (result.returncode, rule_ids(result.stderr)) == expected


def test_dotfile_in_layers_is_skipped(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    (root / "layers" / ".DS_Store").write_bytes(b"\x00")
    assert run(root).returncode == 0


def test_nested_file_in_layers_is_unlisted(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    (root / "layers" / "sub").mkdir()
    (root / "layers" / "sub" / "x.txt").write_text("x", encoding="utf-8")
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"unlisted-page"})


def test_fence_content_is_ignored(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    fenced = "```text\n```\n[bad](nope.md) https://example.com/nope\n> quote\nloose text\n```\n"
    block = f"~~~~\n{fenced}~~~~\n"
    edit(
        root,
        PAGE,
        "[inference] Synthetic stack notes.",
        "[inference] Synthetic stack notes.\n\n" + block,
    )
    assert run(root).returncode == 0


def test_links_are_found_in_every_form(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    forms = "[a](nope.md) ![b](<gone.png>) [c]: other.md <https://example.com/x> see https://example.com/y."
    (root / "notes.md").write_text(f"{forms}\n", encoding="utf-8")
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"broken-link"})


def test_footnote_is_not_a_relative_link(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    (root / "notes.md").write_text("[^1]: See the post.\n", encoding="utf-8")
    assert run(root).returncode == 0


def test_quote_rules_apply_to_every_markdown_file(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    (root / "notes.md").write_text("> a bare quote\n", encoding="utf-8")
    result = run(root)
    assert (result.returncode, rule_ids(result.stderr)) == (1, {"quote-link"})


def test_complete_guide_passes(tmp_path: Path) -> None:
    root = copy_good(tmp_path)
    for stem in STEMS[1:]:
        shutil.copy(root / PAGE, root / "layers" / f"{stem}.md")
    (root / "checklist.md").write_text(
        "# Checklist\n"
        "\n"
        "| Rank | Layer | Step | Effort | Impact | First action | Signal | Why this rank |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| 1 | [1](layers/01-codebase-shape.md) | Only step | S | high | Run it. | It passes. | Score. |\n",
        encoding="utf-8",
    )
    (root / "guide.json").write_text(
        json.dumps({"layers": list(STEMS), "complete": True}), encoding="utf-8"
    )
    result = run(root)
    assert result.returncode == 0
    assert (
        result.stdout
        == "determinism-layers: ok (7 layers, 4 sources, 1 checklist rows)\n"
    )


def bad_imports(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module or "")
    tops = {name.split(".")[0] for name in names}
    return {
        top
        for top in tops
        if top in BANNED
        or (top not in sys.stdlib_module_names and top != "determinism_layers")
    }


@pytest.mark.parametrize(
    "source",
    [
        "import http.client",
        "from urllib.parse import quote",
        "import socket",
        "import subprocess",
        "import requests",
    ],
)
def test_import_check_catches_violations(source: str) -> None:
    assert bad_imports(source)


def test_imports_are_standard_library_only() -> None:
    files = sorted(SRC.glob("*.py"))
    assert files
    for path in files:
        assert bad_imports(path.read_text(encoding="utf-8")) == set(), path.name
