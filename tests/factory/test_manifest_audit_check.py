"""The manifest-audit check runs mypy: a planted bad assignment turns it red."""

from pathlib import Path

from tests.factory.test_checks_lint import CLEAN, ROOT, _copy_check, _run, _stand_in_uv

BAD = 'VALUE: int = "no"\n'


def test_a_planted_bad_assignment_turns_the_manifest_audit_check_red(
    tmp_path: Path,
) -> None:
    env = _stand_in_uv(tmp_path)
    folder = tmp_path / "tree"
    check = _copy_check(ROOT / "projects" / "manifest-audit" / "check", folder)
    (folder / "pyproject.toml").write_text(
        (ROOT / "projects" / "manifest-audit" / "pyproject.toml").read_text()
    )
    (folder / "src").mkdir()
    (folder / "src" / "planted.py").write_text("VALUE: int = 1\n")
    (folder / "tests").mkdir()
    (folder / "tests" / "ok.py").write_text(CLEAN)
    clean = _run(check, env)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    (folder / "src" / "planted.py").write_text(BAD)
    planted = _run(check, env)
    assert planted.returncode != 0
    assert "incompatible" in (planted.stdout + planted.stderr).lower()
