import re
import shutil
import subprocess
import sys
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
BASE = FIXTURES / "checklist"
PROJECT = Path(__file__).parent.parent
CASES = (
    "checklist-good",
    "checklist-header",
    "checklist-field",
    "checklist-value",
    "checklist-order",
    "checklist-rank",
    "checklist-notable",
)
SHARED = (
    "guide.json",
    "layers/01-codebase-shape.md",
    "layers/03-testing.md",
    "sources.md",
)


def run(folder: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "determinism_layers", str(folder)],
        capture_output=True,
        text=True,
        check=False,
    )


def rule_ids(stderr: str) -> set[str]:
    return set(re.findall(r"^.*?:\d+: ([a-z-]+): ", stderr, re.MULTILINE))


def guide(tmp_path: Path, name: str) -> Path:
    root = tmp_path / name
    shutil.copytree(BASE, root)
    shutil.copy(FIXTURES / name / "checklist.md", root / "checklist.md")
    return root


def assert_only(tmp_path: Path, name: str, rule: str) -> None:
    result = run(guide(tmp_path, name))
    assert result.returncode == 1, result.stderr
    assert rule_ids(result.stderr) == {rule}


def test_checklist_cases_keep_only_their_table() -> None:
    base_files = sorted(
        path.relative_to(BASE).as_posix() for path in BASE.rglob("*") if path.is_file()
    )
    assert base_files == sorted(SHARED)
    for name in CASES:
        files = sorted(
            path.relative_to(FIXTURES / name).as_posix()
            for path in (FIXTURES / name).rglob("*")
            if path.is_file()
        )
        assert files == ["checklist.md"], name


def test_checklist_good(tmp_path: Path) -> None:
    result = run(guide(tmp_path, "checklist-good"))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("4 checklist rows)")


def test_checklist_header(tmp_path: Path) -> None:
    assert_only(tmp_path, "checklist-header", "checklist-header")


def test_checklist_field(tmp_path: Path) -> None:
    assert_only(tmp_path, "checklist-field", "checklist-field")


def test_checklist_value(tmp_path: Path) -> None:
    assert_only(tmp_path, "checklist-value", "checklist-value")


def test_checklist_order(tmp_path: Path) -> None:
    assert_only(tmp_path, "checklist-order", "checklist-order")


def test_checklist_rank(tmp_path: Path) -> None:
    assert_only(tmp_path, "checklist-rank", "checklist-rank")


def test_real_checklist_has_sixteen_rows() -> None:
    result = run(PROJECT)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("16 checklist rows)")


def test_checklist_header_without_table(tmp_path: Path) -> None:
    assert_only(tmp_path, "checklist-notable", "checklist-header")
