"""python -m quail verify STUDY   re-run every step from the journal and compare
python -m quail guide          the whole language on one page
"""

from __future__ import annotations

import sys
from importlib.resources import files
from pathlib import Path

from quail.expr import QuailError
from quail.table import replay


def verify(path: Path) -> int:
    if path.suffix == ".quail":
        path = path.with_suffix(".csv")
    folder = path.with_suffix(".quail")
    if not (folder / "journal.js").is_file():
        raise QuailError(f"No journal in {folder}")
    total = different = 0
    for _, error in replay(path):
        total += 1
        if error:
            print(error)
            different += 1
    print(f"{total - different} steps reproduced, {different} differ")
    return int(different > 0)


def main() -> int:
    match sys.argv[1:]:
        case ["guide"]:
            print(files("quail").joinpath("GUIDE.md").read_text(encoding="utf-8"))
            return 0
        case ["verify", study]:
            try:
                return verify(Path(study))
            except QuailError as error:
                print(error, file=sys.stderr)
                return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
