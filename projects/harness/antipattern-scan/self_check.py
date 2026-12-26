#!/usr/bin/env python3
"""Self-check for `projects/harness/antipattern-scan/scan.py`. Prints `ok <name>` per check."""
import ast
import hashlib
import importlib.util
import io
import json
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCAN = HERE / "scan.py"
FIX = HERE / "fixtures"
CATS = ["booster", "verification-ritual", "mandatory-delegation", "scripted-reasoning", "hidden-budget"]


def fail(msg):
    print(f"FAIL {msg}", file=sys.stderr)
    sys.exit(1)


def expect(cond, msg):
    if not cond:
        fail(msg)


def run(*args):
    return subprocess.run([sys.executable, str(SCAN), *map(str, args)], capture_output=True, text=True)


def hit_lines(report: Path):
    text = report.read_text(encoding="utf-8")
    body = text.split("## Hits\n\n", 1)[1]
    return [] if body == "none\n" else body.splitlines()


def tree_hash(root: Path):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)

        files_only = td / "files-only.json"
        files_only.write_text(json.dumps({
            "instruction_names": ["CLAUDE.md", "AGENTS.md"], "claude_subdirs": ["skills", "commands", "agents"],
            "prompt_constants": {}, "skip_dirs": [".git"],
        }))

        planted = td / "planted"
        planted.mkdir()
        shutil.copy(FIX / "planted.md", planted / "CLAUDE.md")
        (planted / "notes.md").write_text("IMPORTANT double-check must delegate think step by step time limit\n")
        (planted / "decoy.py").write_text('X = "IMPORTANT double-check"\n')
        rep = td / "planted-report.md"
        r = run("--root", planted, "--include", files_only, "--report", rep)
        expect(r.returncode == 0 and r.stdout == "hits: 5\n" and r.stderr == "", "planted run")
        hits = hit_lines(rep)
        expect(len(hits) == 5, f"planted: expected 5 hits, got {hits}")
        expect([h.split(" ")[1] for h in hits] == CATS, f"planted: categories {hits}")
        expect(all(h.startswith("CLAUDE.md:") for h in hits), "planted: only CLAUDE.md")
        print("ok planted")

        clean = td / "clean"
        clean.mkdir()
        shutil.copy(FIX / "clean.md", clean / "CLAUDE.md")
        rep = td / "clean-report.md"
        r = run("--root", clean, "--include", files_only, "--report", rep)
        expect(r.returncode == 0 and r.stdout == "hits: 0\n", "clean run")
        expect(hit_lines(rep) == [], "clean: expected zero hits")
        print("ok clean")

        pm = td / "pm"
        (pm / "factory").mkdir(parents=True)
        shutil.copy(FIX / "prompt_module.py", pm / "factory" / "prompts.py")
        inc = td / "pm-include.json"
        inc.write_text(json.dumps({
            "instruction_names": ["CLAUDE.md"], "claude_subdirs": [],
            "prompt_constants": {"factory/prompts.py": ["_FIRST", "_SECOND", "PROMPT"]},
            "skip_dirs": [".git"],
        }))
        rep = td / "pm-report.md"
        r = run("--root", pm, "--include", inc, "--report", rep)
        expect(r.returncode == 0, "prompt module run")
        want = [
            "factory/prompts.py:2 booster IMPORTANT",
            "factory/prompts.py:4 verification-ritual double-check",
            "factory/prompts.py:5 hidden-budget time limit",
        ]
        expect(hit_lines(rep) == want, f"prompt module: {hit_lines(rep)}")
        print("ok prompt module")

        out = td / "out"
        out.mkdir()
        sentinel = out / "sentinel.txt"
        sentinel.write_text("keep\n")
        before_tree = tree_hash(planted)
        r = run("--root", planted, "--include", files_only, "--report", out / "report.md")
        expect(r.returncode == 0, "write boundary run")
        expect(sentinel.read_text() == "keep\n", "write boundary: sentinel changed")
        expect(sorted(p.name for p in out.iterdir()) == ["report.md", "sentinel.txt"], "write boundary: extra files")
        expect(tree_hash(planted) == before_tree, "write boundary: root changed")
        print("ok write boundary")

        prev = td / "prev-report.md"
        prev.write_bytes(b"previous\n")
        cases = {
            "missing": {"factory/gone.py": ["X"]},
            "not-a-string": {"factory/prompts.py": ["LIMIT_N"]},
        }
        (pm / "factory" / "prompts.py").write_text("LIMIT_N = 5\n")
        for label, consts in cases.items():
            bad = td / f"bad-{label}.json"
            bad.write_text(json.dumps({
                "instruction_names": ["CLAUDE.md"], "claude_subdirs": [],
                "prompt_constants": consts, "skip_dirs": [".git"],
            }))
            r = run("--root", pm, "--include", bad, "--report", prev)
            expect(r.returncode == 1, f"failures {label}: exit {r.returncode}")
            expect(r.stdout == "", f"failures {label}: stdout not empty")
            expect(len(r.stderr.splitlines()) == 1, f"failures {label}: stderr {r.stderr!r}")
            expect(prev.read_bytes() == b"previous\n", f"failures {label}: report changed")
            expect(sorted(p.name for p in td.glob(".report-*")) == [], f"failures {label}: temp left")
        print("ok failures")

        rep = td / "again.md"
        r = run("--root", planted, "--include", files_only, "--report", rep)
        expect(r.returncode == 0 and hit_lines(rep), "exit code with hits")
        print("ok exit code with hits")

        tree = ast.parse(SCAN.read_text(encoding="utf-8"))
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                expect(node.level == 0, "import ban: relative import")
                mods.add((node.module or "").split(".")[0])
        banned = {"socket", "http", "urllib", "subprocess", "requests"}
        expect(mods <= set(sys.stdlib_module_names), f"import ban: non-stdlib {mods - set(sys.stdlib_module_names)}")
        expect(not (mods & banned), f"import ban: {mods & banned}")
        print("ok import ban")

        spec = importlib.util.spec_from_file_location("antipattern_scan", SCAN)
        scan = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scan)
        real = socket.socket

        def poisoned(*a, **k):
            raise RuntimeError("network is off")

        committed = (HERE / "report.md").read_bytes()
        socket.socket = poisoned
        try:
            outs = []
            for i in range(2):
                rep = td / f"real-{i}.md"
                o, e = io.StringIO(), io.StringIO()
                with redirect_stdout(o), redirect_stderr(e):
                    code = scan.main(["--report", str(rep)])
                expect(code == 0 and e.getvalue() == "", "offline real run: exit")
                outs.append(rep.read_bytes())
        finally:
            socket.socket = real
        expect(outs[0] == committed, "offline real run: differs from committed report.md")
        expect(outs[0] == outs[1], "offline real run: second run differs")
        print("ok offline real run")


if __name__ == "__main__":
    main()
