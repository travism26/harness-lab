"""The factory's per-repository values: `factory/kind.json`, read strictly.

A Kind holds the base branch, the Projects folder, the edit list, the Lab check and its
timeout, and optional prompt files. It holds no Brake: the rework cap, draft-only PRs,
the spend caps, the denied tools, the reviewer's read-only tools, label names and the
switch rule stay in code, and the loader refuses any key it does not know.

By default the file is the one beside this module, which is the factory checkout on the
default branch, never the work checkout or a pull request head (ADR 0007). Nothing loads
at import: the first `get()` reads the file, and later calls reuse it.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / "kind.json"
PROMPT_KEYS = ("build", "factory_root", "bootstrap", "review")
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_BRANCH = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")
_TOP = {"name", "base_branch", "projects_dir", "edit_list", "check", "prompts"}
_REQUIRED = {"name", "base_branch", "projects_dir", "edit_list", "check"}
_EDIT = ("root_dirs", "root_files", "bootstrap_files")
_CHECK = ("root", "timeout_seconds")


class KindError(ValueError):
    """The Kind file is not one the factory will run with. The message names the key."""


@dataclass(frozen=True)
class Kind:
    """The values in a Kind file. `prompts` maps a prompt key to an existing file's path."""

    name: str
    base_branch: str
    projects_dir: str
    root_dirs: tuple[str, ...]
    root_files: tuple[str, ...]
    bootstrap_files: tuple[str, ...]
    check_root: str
    check_timeout_seconds: int
    prompts: dict

    @property
    def lab_check(self) -> str:
        """The Lab check as a path from the repository root, like `check`."""
        return self.check_root.removeprefix("./")

    def prompt_text(self, key: str) -> str | None:
        """The override file's text for `key`, or None when the Kind sets none."""
        path = self.prompts.get(key)
        return None if path is None else path.read_text()


def _object(value, key: str, required: set, allowed: set) -> dict:
    """`value` as an object holding every `required` key and no key outside `allowed`."""
    if not isinstance(value, dict):
        raise KindError(f"`{key or 'kind'}` must be an object")
    prefix = f"{key}." if key else ""
    for k in value:
        if k not in allowed:
            raise KindError(f"`{prefix}{k}` is not a key a Kind may set")
    for k in sorted(required - set(value)):
        raise KindError(f"`{prefix}{k}` is missing")
    return value


def _text(value, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise KindError(f"`{key}` must be a non-empty string")
    return value


def _rel(value, key: str) -> str:
    text = _text(value, key)
    parts = text.split("/")
    if text.startswith("/") or "\\" in text or ".." in parts or "\n" in text:
        raise KindError(f"`{key}` must be a path inside the repository: {text!r}")
    return text


def _entries(value, key: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise KindError(f"`{key}` must be a list of paths")
    found = []
    for item in value:
        path = _rel(item, key).removeprefix("./").rstrip("/")
        if not path or path == "." or ".." in path.split("/"):
            raise KindError(
                f"`{key}` has an entry that is not a repository path: {item!r}"
            )
        if path == ".github" or path.startswith(".github/"):
            raise KindError(
                f"`{key}` may not hold `.github` or a path under it: {item!r}"
            )
        found.append(path)
    return tuple(found)


def load(path: Path | str) -> Kind:
    """Read and check the Kind at `path`. Prompt paths are relative to its folder."""
    path = Path(path)
    try:
        data = json.loads(path.read_text())
    except OSError as e:
        raise KindError(f"cannot read the Kind file {path}: {e}") from e
    except ValueError as e:
        raise KindError(f"the Kind file {path} is not valid JSON: {e}") from e
    data = _object(data, "", _REQUIRED, _TOP)
    edit = _object(data["edit_list"], "edit_list", set(_EDIT), set(_EDIT))
    check = _object(data["check"], "check", set(_CHECK), set(_CHECK))
    name = _text(data["name"], "name")
    branch = _text(data["base_branch"], "base_branch")
    if _BRANCH.fullmatch(branch) is None or ".." in branch:
        raise KindError(f"`base_branch` is not a safe branch name: {branch!r}")
    projects_dir = _text(data["projects_dir"], "projects_dir")
    if _SLUG.fullmatch(projects_dir) is None:
        raise KindError(
            f"`projects_dir` must be a safe slug (lowercase letters, digits, single "
            f"hyphens): {projects_dir!r}"
        )
    check_root = _rel(check["root"], "check.root")
    seconds = check["timeout_seconds"]
    if (
        isinstance(seconds, bool)
        or not isinstance(seconds, int)
        or not 1 <= seconds <= 3600
    ):
        raise KindError("`check.timeout_seconds` must be an integer from 1 to 3600")
    prompts = _object(data.get("prompts", {}), "prompts", set(), set(PROMPT_KEYS))
    folder = path.resolve().parent
    files = {}
    for key, rel in prompts.items():
        rel = _rel(rel, f"prompts.{key}")
        target = (folder / rel).resolve()
        if not target.is_relative_to(folder):
            raise KindError(f"`prompts.{key}` must stay inside {folder}: {rel!r}")
        if not target.is_file():
            raise KindError(
                f"`prompts.{key}` names a file that does not exist: {rel!r}"
            )
        files[key] = target
    return Kind(
        name=name,
        base_branch=branch,
        projects_dir=projects_dir,
        root_dirs=_entries(edit["root_dirs"], "edit_list.root_dirs"),
        root_files=_entries(edit["root_files"], "edit_list.root_files"),
        bootstrap_files=_entries(edit["bootstrap_files"], "edit_list.bootstrap_files"),
        check_root=check_root,
        check_timeout_seconds=seconds,
        prompts=files,
    )


_path: Path | None = None
_loaded: Kind | None = None


def get() -> Kind:
    """The Kind in use: loaded on first call, then reused."""
    global _loaded
    if _loaded is None:
        _loaded = load(_path or DEFAULT_PATH)
    return _loaded


def use(path: Path | str | None) -> None:
    """Point `get()` at another Kind file (None for the default). For tests."""
    global _path, _loaded
    _path = None if path is None else Path(path)
    _loaded = None
