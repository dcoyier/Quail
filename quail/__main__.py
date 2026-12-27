"""python -m quail verify STUDY   re-run every step from the journal and compare
python -m quail guide          the whole language on one page
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from quail.expr import QuailError
from quail.journal import Journal
from quail.steps import perform, present
from quail.table import Table

KEYS = ("result", "spec", "page")


def folder(name: str) -> Path:
    path = Path(name)
    path = path if path.suffix == ".quail" else path.with_suffix(".quail")
    if not (path / "journal.js").is_file():
        raise QuailError(f"No journal in {path}")
    return path


def verify(study: Path) -> int:
    """Replay instructions against the original CSV, including the evidence shown."""
    table = Table.__new__(Table)
    source, journal = study.with_suffix(".csv"), Journal(study)
    table._begin(source, journal)
    different = 0
    for step in journal.new():
        table._agent = step["by"]
        do, spec, n = step["do"], step["spec"].copy(), step["n"]
        if n == 1 and do != "open":
            raise QuailError("Journal has no initial source fingerprint")
        fresh = perform(table, do, spec)
        page = present(table, do, spec, fresh)
        # Compared as text, because Python counts True and 1 as equal.
        now, then = (json.dumps(x) for x in ([fresh, spec, page], [step[k] for k in KEYS]))
        if now != then:
            different += 1
            what = "result" if json.dumps(fresh) != json.dumps(step["result"]) else "evidence"
            print(f"#{n} {what} differs: {page['say']}")
        table._apply({**step, "spec": spec, "result": fresh})
    if not journal.last or journal.offset != journal.path.stat().st_size:
        raise QuailError("Empty or incomplete journal")
    print(f"{journal.last - different} steps reproduced, {different} differ")
    return int(different > 0)


def main() -> int:
    match sys.argv[1:]:
        case ["guide"]:
            print(Path(__file__).with_name("GUIDE.md").read_text(encoding="utf-8"))
            return 0
        case ["verify", study]:
            try:
                return verify(folder(study))
            except QuailError as error:
                print(error, file=sys.stderr)
                return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
