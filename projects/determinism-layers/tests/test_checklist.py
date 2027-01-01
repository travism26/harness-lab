import re
import shutil
import subprocess
import sys
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
PROJECT = Path(__file__).parent.parent


def run(folder: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "determinism_layers", str(folder)],
        capture_output=True,
        text=True,
        check=False,
    )


def rule_ids(stderr: str) -> set[str]:
    return set(re.findall(r"^.*?:\d+: ([a-z-]+): ", stderr, re.MULTILINE))


def assert_only(name: str, rule: str) -> None:
    result = run(FIXTURES / name)
    assert result.returncode == 1, result.stderr
    assert rule_ids(result.stderr) == {rule}


def test_checklist_good() -> None:
    result = run(FIXTURES / "checklist-good")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("4 checklist rows)")


def test_checklist_header() -> None:
    assert_only("checklist-header", "checklist-header")


def test_checklist_field() -> None:
    assert_only("checklist-field", "checklist-field")


def test_checklist_value() -> None:
    assert_only("checklist-value", "checklist-value")


def test_checklist_order() -> None:
    assert_only("checklist-order", "checklist-order")


def test_checklist_rank() -> None:
    assert_only("checklist-rank", "checklist-rank")


def test_real_checklist_has_sixteen_rows() -> None:
    result = run(PROJECT)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("16 checklist rows)")


def test_checklist_header_without_table() -> None:
    assert_only("checklist-notable", "checklist-header")


def test_checklist_header_when_only_a_heading(tmp_path: Path) -> None:
    root = tmp_path / "guide"
    shutil.copytree(FIXTURES / "checklist-good", root)
    (root / "checklist.md").write_text("# Checklist\n", encoding="utf-8")
    result = run(root)
    assert result.returncode == 1, result.stdout
    assert rule_ids(result.stderr) == {"checklist-header"}
