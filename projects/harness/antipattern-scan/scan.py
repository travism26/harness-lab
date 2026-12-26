#!/usr/bin/env python3
"""Model-free scan of the Lab's instruction files for five harness anti-patterns.

Reads the files and prompt constants named by `projects/harness/antipattern-scan/include.json`,
applies `projects/harness/antipattern-scan/patterns.json` line by line, and writes one report.
Standard library only; no network, no model.
"""
import argparse
import ast
import bisect
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


class ScanError(Exception):
    pass


def load_json(path):
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ScanError(f"cannot read {path}: {exc}")


def load_patterns(path):
    data = load_json(path)
    cats = []
    try:
        for cat in data["categories"]:
            flags = 0 if cat["case_sensitive"] else re.IGNORECASE
            pats = []
            for pat in cat["patterns"]:
                for key in ("reason", "url"):
                    if not isinstance(pat[key], str):
                        raise ScanError(f"pattern {key} is not a string")
                exempt = pat.get("exempt_if_line")
                pats.append(
                    (
                        re.compile(pat["regex"], flags),
                        re.compile(exempt) if exempt else None,
                    )
                )
            cats.append((str(cat["name"]), bool(cat.get("one_hit_per_line")), pats))
    except (KeyError, TypeError, re.error) as exc:
        raise ScanError(f"malformed pattern file {path}: {exc!r}")
    return cats


def load_include(path):
    data = load_json(path)
    try:
        return {
            "names": set(data["instruction_names"]),
            "subdirs": set(data["claude_subdirs"]),
            "constants": {k: list(v) for k, v in data["prompt_constants"].items()},
            "skip": set(data["skip_dirs"]),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ScanError(f"malformed include file {path}: {exc!r}")


def find_files(root, inc):
    found = []
    for cur, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in inc["skip"] and Path(cur, d).resolve() != HERE
        )
        for name in sorted(files):
            full = Path(cur, name)
            if full.is_symlink():
                continue
            parts = full.relative_to(root).parts
            ok = name in inc["names"]
            for i, part in enumerate(parts[:-2]):
                if part == ".claude" and parts[i + 1] in inc["subdirs"]:
                    ok = True
            if ok:
                found.append("/".join(parts))
    return sorted(found)


def read_text(path):
    try:
        return Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ScanError(f"cannot read {path}: {exc}")


def _segments(node, assigns, listed, seen):
    """Segments are (text, first source line of its literal)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [(node.value, node.lineno)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _segments(node.left, assigns, listed, seen) + _segments(
            node.right, assigns, listed, seen
        )
    if isinstance(node, ast.JoinedStr):
        out = []
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                if part.conversion != -1 or part.format_spec is not None:
                    raise ScanError("unresolvable f-string field")
                out += _segments(part.value, assigns, listed, seen)
            else:
                out += _segments(part, assigns, listed, seen)
        return out
    if isinstance(node, ast.Name):
        if node.id in listed:
            return []
        if node.id not in assigns or node.id in seen:
            raise ScanError(f"unresolvable name {node.id}")
        return _segments(assigns[node.id], assigns, listed, seen | {node.id})
    raise ScanError("unresolvable expression")


def prompt_segments(rel, text, names):
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise ScanError(f"cannot parse {rel}: {exc.msg}")
    assigns = {}
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            assigns[stmt.targets[0].id] = stmt.value
    listed = set(names)
    out = {}
    for name in names:
        if name not in assigns:
            raise ScanError(f"{rel}: no assignment for {name}")
        try:
            out[name] = _segments(assigns[name], assigns, listed, {name})
        except ScanError as exc:
            raise ScanError(f"{rel}:{name}: {exc}")
    return out


def scan_lines(lines, cats):
    """Yield (cat_index, line_index, column, text) for each hit."""
    for ci, (_, one, pats) in enumerate(cats):
        for li, line in enumerate(lines):
            found = []
            for pi, (rx, exempt) in enumerate(pats):
                if exempt and exempt.search(line):
                    continue
                for m in rx.finditer(line):
                    trig = "trigger" in m.re.groupindex
                    found.append((m.start(), pi, m.group("trigger") if trig else m.group(0)))
            found.sort()
            if one:
                found = found[:1]
            for col, _, txt in found:
                yield ci, li, col, txt


def _source_line(segs, seg_starts, at):
    """Source line of the character at offset `at` in the joined segment text."""
    si = bisect.bisect_right(seg_starts, at) - 1
    while len(segs[si][0]) == 0 or seg_starts[si] + len(segs[si][0]) <= at:
        si += 1
    seg_text, seg_line = segs[si]
    return seg_line + seg_text.count("\n", 0, at - seg_starts[si])


def run_scan(root, inc, cats):
    files = find_files(root, inc)
    hits = []
    for rel in files:
        text = read_text(Path(root, rel))
        lines = [ln.rstrip("\r") for ln in text.split("\n")]
        for ci, li, col, txt in scan_lines(lines, cats):
            hits.append((ci, rel, li + 1, col, txt))
    consts = []
    for rel in sorted(inc["constants"]):
        names = inc["constants"][rel]
        segs_by_name = prompt_segments(rel, read_text(Path(root, rel)), names)
        for name in names:
            consts.append(f"{rel}:{name}")
            segs = segs_by_name[name]
            full = "".join(t for t, _ in segs)
            lines = full.split("\n")
            starts = []
            pos = 0
            for ln in lines:
                starts.append(pos)
                pos += len(ln) + 1
            seg_starts = []
            pos = 0
            for t, _ in segs:
                seg_starts.append(pos)
                pos += len(t)
            for ci, li, col, txt in scan_lines(lines, cats):
                line = _source_line(segs, seg_starts, starts[li] + col)
                hits.append((ci, rel, line, col, txt))
    hits.sort(key=lambda h: h[:4])
    return sorted(files), sorted(consts), hits


def render(cats, files, consts, hits):
    out = ["# Anti-pattern scan", "", "## Counts", ""]
    for ci, (name, _, _) in enumerate(cats):
        out.append(f"{name}: {sum(1 for h in hits if h[0] == ci)}")
    out += ["", "## Read", ""]
    out += [f"file {f}" for f in files]
    out += [f"constant {c}" for c in consts]
    out += ["", "## Hits", ""]
    if hits:
        out += [f"{h[1]}:{h[2]} {cats[h[0]][0]} {h[4]}" for h in hits]
    else:
        out.append("none")
    return "\n".join(out) + "\n"


def write_report(path, text):
    folder = Path(path).resolve().parent
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".report-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-8"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=HERE.parents[2])
    ap.add_argument("--include", type=Path, default=HERE / "include.json")
    ap.add_argument("--patterns", type=Path, default=HERE / "patterns.json")
    ap.add_argument("--report", type=Path, default=HERE / "report.md")
    args = ap.parse_args(argv)
    try:
        cats = load_patterns(args.patterns)
        inc = load_include(args.include)
        files, consts, hits = run_scan(args.root, inc, cats)
        write_report(args.report, render(cats, files, consts, hits))
    except (ScanError, OSError) as exc:
        msg = " ".join(str(exc).split()) or type(exc).__name__
        print(msg, file=sys.stderr)
        return 1
    print(f"hits: {len(hits)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
