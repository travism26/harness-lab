"""The Kit: copy the files another repository needs to run its own factory.

    uv run python -m factory.kit export --to <path> [--dry-run]

The list is `factory/kit.json`, so code decides what goes. This writes files and nothing else: no
commit, no push, no GitHub, no credentials, no model.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST_FILE = ROOT / "factory" / "kit.json"


class KitError(Exception):
    """The export is refused; nothing was written."""


def load(path: Path = LIST_FILE) -> dict:
    data = json.loads(path.read_text())
    if not isinstance(data.get("files"), list) or not isinstance(
        data.get("excluded"), dict
    ):
        raise KitError(f"{path}: needs a `files` list and an `excluded` object")
    return data


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise KitError(f"{cwd} is not the top of a git checkout")
    return done.stdout


def check_target(target: Path, source: Path = ROOT) -> None:
    """Refuse a target that is not a clean checkout other than the source."""
    if not target.is_dir():
        raise KitError(f"{target} is not a folder")
    top = _git(target, "rev-parse", "--show-toplevel").strip()
    if Path(top).resolve() != target.resolve():
        raise KitError(f"{target} is not the top of a git checkout")
    if target.resolve() == source.resolve():
        raise KitError(f"{target} is this checkout")
    if _git(target, "status", "--porcelain").strip():
        raise KitError(f"{target} has uncommitted changes")


def conflicts(files: list[str], target: Path) -> list[str]:
    return [f for f in files if (target / f).exists() or (target / f).is_symlink()]


def export(target: Path, dry_run: bool, source: Path = ROOT) -> list[str]:
    """The lines to print. Raises KitError, before any write, on a refusal."""
    files = load(source / "factory" / "kit.json")["files"]
    check_target(target, source)
    found = conflicts(files, target)
    if found:
        raise KitError("these files already exist:\n" + "\n".join(found))
    missing = [f for f in files if not (source / f).is_file()]
    if missing:
        raise KitError("listed files are missing here:\n" + "\n".join(missing))
    lines: list[str] = []
    for f in files:
        if not dry_run:
            dest = target / f
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / f, dest)
        lines.append(f"{'would write' if dry_run else 'wrote'} {f}")
    lines.append(f"kit from {_git(source, 'rev-parse', 'HEAD').strip()}")
    lines += [
        "Next steps:",
        "1. Edit factory/kind.json for this repository.",
        "2. Write the check the Kind file names.",
        "3. Follow docs/factory/setup.md.",
    ]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory.kit")
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="copy the factory into another checkout")
    exp.add_argument("--to", required=True, type=Path)
    exp.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        lines = export(args.to, args.dry_run)
    except KitError as err:
        print(f"refused: {err}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
