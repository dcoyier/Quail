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
from pathlib import Path
from typing import Any, BinaryIO

from quail.expr import QuailError

try:
    import fcntl
except ImportError:  # Windows: appends still work, but only one writer at a time is safe
    fcntl = None  # type: ignore[assignment]

type Step = dict[str, Any]
PAGE = Path(__file__).with_name("watch.html")


class Journal:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "journal.js"
        self.offset = 0  # how far this process has read
        self.last = 0  # the number of the last step

    def new(self) -> Iterator[Step]:
        """Steps written since the last look, by this process or any other."""
        if self.path.exists():
            with self.path.open("rb") as stream:
                yield from self._read(stream)

    def _read(self, stream: BinaryIO) -> Iterator[Step]:
        stream.seek(self.offset)
        for line in stream:
            if not line.endswith(b"\n"):
                if stream.writable():  # only under the writer lock can we know this is a crash
                    stream.truncate(self.offset)
                break
            if not line.startswith(b"quail(") or not line.endswith(b");\n"):
                raise QuailError(f"Broken journal at step {self.last + 1}")
            try:
                step = json.loads(line[6:-3])
            except ValueError as exc:
                raise QuailError(f"Broken journal at step {self.last + 1}") from exc
            if not isinstance(step, dict) or step.get("n") != self.last + 1:
                raise QuailError(f"Expected step {self.last + 1}")
            self.offset += len(line)
            self.last += 1
            yield step

    @contextmanager
    def writing(self) -> Iterator[BinaryIO]:
        self.folder.mkdir(exist_ok=True)
        with self.path.open("a+b") as stream:
            if fcntl:
                fcntl.flock(stream, fcntl.LOCK_EX)
            page = self.folder / "watch.html"
            if not page.exists() or page.read_bytes() != PAGE.read_bytes():
                page.write_bytes(PAGE.read_bytes())
            yield stream  # closing the file releases the lock

    def append(self, stream: BinaryIO, step: Step) -> Step:
        step = {
            "n": self.last + 1,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            **step,
        }
        text = json.dumps(step, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
        line = f"quail({text});\n".encode()
        stream.write(line)
        stream.flush()
        self.last += 1
        self.offset += len(line)
        return step
