"""The command line: `python -m determinism_layers <folder>`."""

import sys
from collections.abc import Sequence
from pathlib import Path

from determinism_layers.guide import GuideError, check_guide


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
    except GuideError as error:
        print(f"determinism-layers: {error}", file=sys.stderr)
        return 2
    for finding in report.findings:
        where = (folder / finding.path).as_posix()
        print(
            f"{where}:{finding.line}: {finding.rule}: {finding.message}",
            file=sys.stderr,
        )
    if report.findings:
        return 1
    print(f"determinism-layers: ok ({report.layers} layers, {report.sources} sources)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
