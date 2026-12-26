"""The Kit: the list is closed, standard library only, complete, and the export writes only it."""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from factory import kit

ROOT = Path(__file__).resolve().parents[2]
LISTED = json.loads((ROOT / "factory" / "kit.json").read_text())
FILES: list[str] = LISTED["files"]
EXCLUDED: dict[str, str] = LISTED["excluded"]
FACTORY_MODULES = [f for f in FILES if re.fullmatch(r"factory/[a-z_]+\.py", f)]
WORKFLOWS = [f for f in FILES if f.startswith(".github/workflows/")]
# Docs that may name this repository.
NAME_ALLOWLIST = {"docs/factory/setup.md"}


def imported(path: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse((ROOT / path).read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level:
            # `from .x import y` inside tests/factory: the sibling must ship too.
            base = Path(path).parent.as_posix()
            names.add(
                f"relative:{base}/{node.module}.py"
                if node.module
                else f"relative:{base}"
            )
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "factory":
                names |= {f"factory.{a.name}" for a in node.names}
            else:
                names.add(node.module)
    return names


def test_every_listed_file_exists():
    assert [f for f in FILES if not (ROOT / f).is_file()] == []


def test_imports_of_listed_modules_are_listed():
    for path in FACTORY_MODULES + [f for f in FILES if f.startswith("tests/factory/")]:
        for name in imported(path):
            if name.startswith("factory."):
                module = name.split(".")[1]
                assert f"factory/{module}.py" in FILES, f"{path} imports {name}"


def test_relative_imports_of_listed_tests_are_listed():
    for path in FILES:
        if not path.startswith("tests/factory/") or not path.endswith(".py"):
            continue
        for name in imported(path):
            if name.startswith("relative:") and name.endswith(".py"):
                assert name[len("relative:") :] in FILES, f"{path} imports {name}"


def test_workflows_run_listed_modules():
    for path in WORKFLOWS:
        for module in re.findall(
            r"python -m factory\.(\w+)", (ROOT / path).read_text()
        ):
            assert f"factory/{module}.py" in FILES, f"{path} runs factory.{module}"


def test_listed_modules_use_only_the_standard_library():
    for path in FACTORY_MODULES:
        for name in imported(path):
            top = name.split(".")[0]
            assert top == "factory" or top in sys.stdlib_module_names, (
                f"{path} imports {name}"
            )


def test_every_factory_module_is_placed_once():
    for path in sorted(ROOT.glob("factory/*.py")):
        rel = path.relative_to(ROOT).as_posix()
        assert (rel in FILES) != (rel in EXCLUDED), rel
    assert not set(FILES) & set(EXCLUDED)


def test_excluded_entries_have_reasons():
    assert all(r.strip() for r in EXCLUDED.values())


def test_listed_files_do_not_name_this_repository():
    pattern = re.compile(r"travism26|harness-lab")
    for path in FILES:
        if path in NAME_ALLOWLIST:
            continue
        for line in (ROOT / path).read_text().splitlines():
            code = line.split("#", 1)[0] if path.endswith((".py", ".yml")) else line
            assert not pattern.search(code), f"{path}: {line.strip()}"


def git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def init(tmp_path: Path, name: str = "t") -> Path:
    target = tmp_path / name
    target.mkdir()
    git("init", cwd=target)
    return target


def snapshot(target: Path) -> list[str]:
    return sorted(
        p.relative_to(target).as_posix()
        for p in target.rglob("*")
        if ".git" not in p.parts
    )


def test_export_copies_byte_identical_files(tmp_path, capsys):
    target = init(tmp_path)
    assert kit.main(["export", "--to", str(target)]) == 0
    for f in FILES:
        assert (target / f).read_bytes() == (ROOT / f).read_bytes()
    out = capsys.readouterr().out
    assert all(f"wrote {f}" in out for f in FILES)
    assert re.search(r"^kit from [0-9a-f]{40}$", out, re.MULTILINE)
    assert "factory/kind.json" in out and "docs/factory/setup.md" in out


def test_second_export_lists_every_conflict(tmp_path, capsys):
    target = init(tmp_path)
    assert kit.main(["export", "--to", str(target)]) == 0
    git("add", "-A", cwd=target)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "x", cwd=target)
    capsys.readouterr()
    assert kit.main(["export", "--to", str(target)]) == 1
    err = capsys.readouterr().err
    assert all(f in err.splitlines() for f in FILES)


def test_dirty_target_is_refused(tmp_path):
    target = init(tmp_path)
    (target / "stray.txt").write_text("x")
    assert kit.main(["export", "--to", str(target)]) == 1
    assert snapshot(target) == ["stray.txt"]


def test_non_repository_is_refused(tmp_path):
    target = tmp_path / "plain"
    target.mkdir()
    assert kit.main(["export", "--to", str(target)]) == 1
    assert snapshot(target) == []


def test_subfolder_of_a_checkout_is_refused(tmp_path):
    init(tmp_path)
    sub = tmp_path / "t" / "sub"
    sub.mkdir()
    assert kit.main(["export", "--to", str(sub)]) == 1
    assert snapshot(sub) == []


def test_this_checkout_is_refused():
    assert kit.main(["export", "--to", str(ROOT)]) == 1


def test_dry_run_writes_nothing(tmp_path, capsys):
    target = init(tmp_path)
    assert kit.main(["export", "--to", str(target), "--dry-run"]) == 0
    assert snapshot(target) == []
    assert "factory/kind.json" in capsys.readouterr().out


def test_run_as_a_module(tmp_path):
    target = init(tmp_path)
    done = subprocess.run(
        [sys.executable, "-m", "factory.kit", "export", "--to", str(target)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert (target / "factory" / "kind.json").is_file()


def test_unknown_command_exits_nonzero():
    with pytest.raises(SystemExit):
        kit.main([])
