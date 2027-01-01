"""The command line: `python -m determinism_layers <folder>`."""

import sys
from collections.abc import Sequence
from pathlib import Path

from determinism_layers.checklist import check_checklist
from determinism_layers.guide import CHECKLIST, GuideError, check_guide


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m determinism_layers <folder>", file=sys.stderr)
        return 2
    folder = Path(argv[0])
    if not folder.is_dir():
        print(f"determinism-layers: not a folder: {argv[0]}", file=sys.stderr)
        return 2
    try:
        report = check_guide(folder)
        findings = list(report.findings)
        rows = None
        if (folder / CHECKLIST).is_file():
            checklist = check_checklist(folder)
            findings.extend(checklist.findings)
            rows = checklist.rows
    except GuideError as error:
        print(f"determinism-layers: {error}", file=sys.stderr)
        return 2
    for finding in findings:
        where = (folder / finding.path).as_posix()
        print(
            f"{where}:{finding.line}: {finding.rule}: {finding.message}",
            file=sys.stderr,
        )
    if findings:
        return 1
    counts = f"{report.layers} layers, {report.sources} sources"
    if rows is not None:
        counts += f", {rows} checklist rows"
    print(f"determinism-layers: ok ({counts})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
