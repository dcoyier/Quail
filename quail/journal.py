"""The journal: one append-only file that is at once the record, the state and the live page's feed.

Every line is quail({...}) so a browser can load it as a script straight from disk, with no
server. Each step holds a complete instruction in plain JSON, which is why another process,
another agent or `python -m quail verify` can pick the work up without the Python that made it.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from html import escape
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, BinaryIO

from quail.expr import QuailError

try:
    import fcntl
except ImportError:  # Windows: appends still work, but only one writer at a time is safe
    fcntl = None  # type: ignore[assignment]

Step = dict[str, Any]
PAGE = files("quail").joinpath("watch.html")
SNAPSHOT = '<script type="application/json" id="snapshot">'


def encoded(value: object) -> str:
    """Plain JSON, including inside a script element containing quoted source text."""
    return json.dumps(value, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def _summary(step: Step) -> str:
    """Keep the quoted evidence readable in previews that disable scripts."""
    text = escape(step["spec"]["text"])
    if loose := step["result"]["loose"]:
        text += f'<p class="check">Unmatched figures · {escape(", ".join(loose))}</p>'
    for q in step["page"].get("passages", []):
        quote = "".join(
            f"<mark>{escape(t)}</mark>" if i % 2 else escape(t) for i, t in enumerate(q["text"])
        )
        text += (
            f'<figure><blockquote dir="auto">{quote}</blockquote>'
            f"<figcaption>Row {escape(q['id'])}</figcaption></figure>"
        )
    return f"<li>{text}</li>"


def parse(line: bytes, n: int) -> Step:
    line = line.rstrip(b"\r\n")
    if not line.startswith(b"quail(") or not line.endswith(b");"):
        raise QuailError(f"Broken journal at step {n}")
    try:
        step = json.loads(line[6:-2])
    except ValueError as exc:
        raise QuailError(f"Broken journal at step {n}") from exc
    if not isinstance(step, dict) or type(step.get("n")) is not int or step["n"] != n:
        raise QuailError(f"Expected step {n}")
    if any(not isinstance(step.get(k), dict) for k in ("spec", "result", "page")) or any(
        not isinstance(step.get(k), str) for k in ("at", "by", "do")
    ):
        raise QuailError(f"Broken journal at step {n}")
    if n == 1 and (step["do"] != "open" or "hash" not in step["spec"]):
        raise QuailError("Journal has no initial source fingerprint")
    version = step.get("v", 1)
    if type(version) is not int or version not in (1, 2):
        raise QuailError(f"Unknown journal version at step {n}")
    return step


class Journal:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "journal.js"
        self.offset = 0  # how far this process has read
        self._need_lf = False  # a complete record may lack its final line break
        self._starts: list[int] = []  # byte offsets, for reading a single cited step

    @property
    def last(self) -> int:
        return len(self._starts)

    def step(self, n: int) -> Step:
        if type(n) is not int or not 1 <= n <= self.last:
            raise QuailError(f"No step #{n}. Use d.steps() to see recent steps")
        with self.path.open("rb") as stream:
            stream.seek(self._starts[n - 1])
            return parse(stream.readline(), n)

    def new(self) -> Iterator[Step]:
        """Steps written since the last look, by this process or any other."""
        if self.path.exists():
            with self.path.open("rb") as stream:
                yield from self._read(stream)

    def _read(self, stream: BinaryIO) -> Iterator[Step]:
        if stream.seek(0, 2) < self.offset:
            raise QuailError("Journal was shortened. Reopen the study before continuing")
        stream.seek(self.offset)
        for line in stream:
            if self._need_lf and line == b"\n":  # another writer supplied the separator
                self.offset += 1
                self._need_lf = False
                continue
            if not line.endswith((b"\n", b");", b");\r")):
                if stream.writable():  # only under the writer lock can we know this is a crash
                    stream.truncate(self.offset)
                break
            step = parse(line, self.last + 1)
            self._need_lf = not line.endswith(b"\n")
            self._starts.append(self.offset)
            self.offset += len(line)
            yield step

    @contextmanager
    def writing(self) -> Iterator[BinaryIO]:
        self.folder.mkdir(mode=0o700, exist_ok=True)
        with self.path.open("a+b") as stream:
            if fcntl:
                fcntl.flock(stream, fcntl.LOCK_EX)
            page = self.folder / "watch.html"
            template = PAGE.read_bytes()
            if not page.exists() or page.read_bytes() != template:
                page.write_bytes(template)
            yield stream  # closing the file releases the lock

    def append(self, stream: BinaryIO, step: Step) -> Step:
        step = {
            "v": 2,
            "n": self.last + 1,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            **step,
        }
        line = f"quail({encoded(step)});\n".encode()
        if self._need_lf:
            stream.write(b"\n")
            self.offset += 1
            self._need_lf = False
        stream.write(line)
        stream.flush()
        self._starts.append(self.offset)
        self.offset += len(line)
        return step

    def from_report(self, report: Path) -> None:
        """Recover inert JSON in a new, temporary journal. Never run the supplied HTML."""
        try:
            text = report.read_text(encoding="utf-8")
            steps = json.loads(text.partition(SNAPSHOT)[2].partition("</script>")[0])
            if not isinstance(steps, list):
                raise ValueError
        except (OSError, ValueError) as exc:
            raise QuailError(f"No Quail study in {report.name}") from exc
        with self.writing() as stream:
            for step in steps:
                stream.write(f"quail({encoded(step)});\n".encode())

    def report(self, steps: list[Step]) -> Path:
        """Use the live template with an embedded snapshot and a plain-text fallback."""
        study = steps[0]["spec"]
        title = escape(study.get("title") or study["file"])
        summary = "".join(_summary(s) for s in steps if s["do"] == "finding")
        snapshot = f"<h1>{title}</h1><ol>{summary}</ol>{SNAPSHOT}{encoded(steps)}</script>"
        page = self.folder / "report.html"
        template = PAGE.read_text(encoding="utf-8")
        with TemporaryDirectory(dir=self.folder) as folder:
            temp = Path(folder) / page.name
            temp.write_text(template.replace("<!-- snapshot -->", snapshot), encoding="utf-8")
            temp.replace(page)
        return page
