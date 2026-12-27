"""A table of texts and its views. Each verb journals one replayable instruction and result."""

from __future__ import annotations

import csv
import hashlib
import heapq
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import get_close_matches
from functools import cached_property
from graphlib import CycleError, TopologicalSorter
from itertools import repeat
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

from quail.expr import HABITS, OPS, Expression, QuailError, columns, english, is_condition, join
from quail.journal import Journal, Step
from quail.steps import brief, compute, history, profile

Expr = list[Any]
NOTHING = {"", "NA", "N/A", "n/a", "NaN", "nan", "null", "None"}  # blanks, in a column of numbers


class UnknownColumn(QuailError, AttributeError):
    pass


@dataclass
class Column:
    """Source and supplied columns hold values. Rules resolve names against the live table."""

    origin: str
    data: list[Any]
    table: Table | None = None

    @property
    def rule(self) -> Expr | None:
        return self.data if self.table is not None else None

    @property
    def values(self) -> list[Any]:
        return self.table._values(self.data) if self.table is not None else self.data


def number(text: str) -> int | float | None:
    """Plain decimal numbers only. Keep codes like 007 and 1e5 as text."""
    if re.fullmatch(r"0|-?[1-9][0-9]{0,14}", text):
        return int(text)
    if re.fullmatch(r"-?(0|[1-9][0-9]{0,9})\.[0-9]{1,6}", text):
        return float(text)
    return None


def check_source(path: Path, fingerprint: str, spec: dict[str, Any]) -> None:
    if spec["hash"] != fingerprint:
        raise QuailError(
            f"{path.name} has changed since this study began. Restore it, or "
            "save the new version under another name to start a new study"
        )


def load(path: Path, text: str | None, first: Step | None) -> tuple[dict[str, Column], str, str]:
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    raw = path.read_bytes()
    fingerprint = "sha256:" + hashlib.sha256(raw).hexdigest()
    legacy = first is not None and first.get("v", 1) == 1
    if first:
        check_source(path, fingerprint, first["spec"])
        text = first["spec"].get("text")
    try:
        lines = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise QuailError(f"{path.name} is not UTF-8 text ({error})") from None
    reader = csv.reader(io.StringIO(lines, newline=""), strict=True)
    try:
        rows = list(reader)
    except csv.Error as exc:
        raise QuailError(
            f"Check the comma-separated CSV near line {reader.line_num}: {exc}"
        ) from None
    if len(rows) < 2:
        raise QuailError(f"{path.name} has no rows")
    header = rows.pop(0)
    if len(set(header)) != len(header) or not all(header):
        raise QuailError(f"{path.name} needs a distinct, non-empty name for every column")
    for i, row in enumerate(rows, 2):
        if len(row) != len(header):
            raise QuailError(f"{path.name}: record {i} has {len(row)} cells, not {len(header)}")
    if text is None:
        choices = [k for k in header if k != "id"]
        text = choices[0] if not legacy and len(choices) == 1 else "text"
        if not legacy and re.search(r"[;\t|]", text):
            # A regional export can look like one field containing every column, even emails.
            raise QuailError(
                f"{path.name} may use a different separator. Save a comma-separated CSV "
                "or choose the field explicitly with text="
            )
    if not legacy and text not in header:
        raise QuailError(
            f"Choose the field to quote with quail.open({path.name!r}, text='...'). "
            f"Columns: {', '.join(header)}"
        )
    result = {}
    for name, cells in zip(header, zip(*rows, strict=True), strict=True):
        if not legacy and name == text:  # Keep “1.00” and “NA” exactly as written.
            result[name] = Column("file", [c or None for c in cells])
            continue
        numbers = [number(c) if c else None for c in cells]
        missing = {""} if name == "id" and not legacy else NOTHING
        numeric = all(
            c in missing or (n is not None and (name != "id" or str(n) == c))
            for c, n in zip(cells, numbers, strict=True)
        )
        result[name] = Column("file", numbers if numeric else [c or None for c in cells])
    if legacy and "text" not in result:  # Reproduce the old longest-column guess.
        size = {
            k: sum(len(v) for v in col.values[:500] if isinstance(v, str))
            for k, col in result.items()
        }
        text = max(size, key=size.__getitem__)
    return result, fingerprint, text


class View:
    """Some rows of a table. d[scope][condition] measures the condition against the scope."""

    def __init__(self, table: Table, scope: Expr | None = None, where: Expr | None = None) -> None:
        self._table, self._scope, self._where = table, scope, where

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, str):
            return self._table._column(key)
        if not isinstance(key, Expression) or not is_condition(key._e):
            raise QuailError('Use d["column"] for a column or d[condition] for some of the rows')
        self._table._check(key._e, condition=True)
        scope = self._scope or self._where
        if self._scope and self._where:
            scope = join("and", self._scope, self._where)
        return View(self._table, scope, key._e)

    def __getattr__(self, name: str) -> Any:
        hint = 'Columns belong to d. Use d[cond].describe(d.text.hits("tax*"))'
        raise UnknownColumn(HABITS.get(name, hint))

    def __iter__(self) -> Iterator[Any]:
        raise QuailError(HABITS["iterrows"])

    def __repr__(self) -> str:
        return f"{len(self):,} rows. Try .count(by=...), .read(8) or .terms()"

    def __len__(self) -> int:
        self._table._sync()
        return len(self._table._rows(self._scope, self._where))

    def _do(self, do: str, **spec: Any) -> Result:
        return self._table._take(do, {"scope": self._scope, "where": self._where, **spec})

    def _expr(self, value: Any) -> Expr:
        if isinstance(value, str):
            return self._table._column(value)._e
        if not isinstance(value, Expression):
            name = getattr(value, "__name__", "column")
            raise QuailError(f"Use d[{name!r}] to select a column by name")
        self._table._check(value._e)
        return value._e

    def count(self, *by: Any, **named: Any) -> Result:
        """How many rows; with by, how many in each group and what share of the group that is."""
        extra = named.pop("by", ())
        if named:
            raise QuailError(HABITS["groupby"])
        by = (*by, *(extra if isinstance(extra, (list, tuple)) else (extra,)))
        return self._do("count", by=[self._expr(b) for b in by])

    def describe(self, value: Any, by: Any = None) -> Result:
        """Mean, median and range of a number."""
        return self._do(
            "describe", value=self._expr(value), by=[] if by is None else [self._expr(by)]
        )

    def read(
        self, which: Any = 8, *show: str, top: Any = None, full: bool = False, around: int = 0
    ) -> Result:
        """Prefer unseen rows, then fill from earlier reads. A list selects specific ids."""
        table = self._table
        if isinstance(which, str):
            raise QuailError(f"Put ids in a list, as in .read([{which!r}])")
        rank = self._expr(top) if top is not None else None
        # perform replaces the requested slots with actual row numbers under the journal lock.
        chosen = isinstance(which, int)
        if type(around) is not int or around < 0 or (chosen and which < 0):
            raise QuailError("Use nonnegative whole numbers for the sample and its neighbours")
        rows = range(which) if chosen else [table._row(i) for i in which]
        if not chosen and len(rows) != len(set(rows)):
            raise QuailError("Request each row id once")
        for name in show:
            if not isinstance(name, str):
                raise QuailError('Give column names as strings, as in .read(8, "year")')
            table._column(name)
        spec = {"show": list(show), "full": full, "top": rank, "around": around}
        return self._do("read", rows=rows, chosen=chosen, **spec)

    def terms(self, n: int = 15) -> Result:
        """Words found in a larger share of these rows than in the rest of the scope."""
        if type(n) is not int or n < 1:
            raise QuailError("Choose a positive number of words, as in .terms(10)")
        return self._do("terms", limit=n)

    def agree(self, a: Any, b: Any) -> Result:
        """Compare paired ratings with Cohen's kappa. Blank inputs omit a rating, even in rules."""
        return self._do("agree", a=self._expr(a), b=self._expr(b))

    def values(self, *what: Any) -> list[Any]:
        """Take values out into ordinary Python. The journal notes what left."""
        exprs = [["col", "id"] if isinstance(w, str) and w == "id" else self._expr(w) for w in what]
        self._do("values", what=exprs)
        ids = self._table._ids  # as read() prints them and label() takes them, never repeated
        columns = [ids if e == ["col", "id"] else self._table._values(e) for e in exprs]
        rows = self._table._rows(self._scope, self._where)
        return [columns[0][i] if len(columns) == 1 else tuple(c[i] for c in columns) for i in rows]


class Count(NamedTuple):
    n: int
    of: int

    @property
    def share(self) -> float | None:
        return self.n / self.of if self.of else None


class Summary(NamedTuple):
    n: int
    mean: float
    median: float
    min: float
    max: float


class Result:
    """A finished step. Printing it shows what the agent needs; r["group"] and r.n give numbers."""

    def __init__(self, table: Table, step: Step, first: bool | None = None) -> None:
        self._table, self.step, self._first = table, step, first

    def __repr__(self) -> str:
        return brief(self._table, self.step, self._first)

    @property
    def cite(self) -> str:
        """A reference for finding(), fixed even when later work changes the rule."""
        return f"[#{self.step['n']}]"

    @property
    def n(self) -> int:
        """Rows counted by the step. A read can show just a sample of these."""
        result = self.step["result"]
        if self.step["do"] == "finding":
            raise QuailError("A finding has no row count. Use the step it cites")
        return int(result["rows" if self.step["do"] == "open" else "n"])

    def items(self) -> Iterator[tuple[Any, Count | Summary]]:
        """(group, numbers): the count and its total, or n, mean, median, min and max."""
        row = Summary if self.step["do"] == "describe" else Count
        for key, *numbers in self.step["result"].get("groups", []):
            yield (key[0] if len(key) == 1 else tuple(key)), row(*numbers)

    __iter__ = items

    def __getitem__(self, group: Any) -> Any:
        return dict(self.items())[group]

    @property
    def ids(self) -> list[str]:
        if "ids" not in self.step["result"]:
            raise QuailError("Only read() lists row IDs. Try d[condition].read(8).ids")
        return list(self.step["result"]["ids"])


class Table(View):
    _repeated = 0

    def __init__(
        self,
        path: str | Path,
        title: str | None = None,
        *,
        text: str | None = None,
        resume: str | Path | None = None,
    ) -> None:
        source = Path(path).expanduser().resolve()
        folder = source.with_suffix(".quail")
        if resume is None:
            for step in self._begin(source, Journal(folder), text):
                self._apply(step)
        else:
            if folder.exists():
                raise QuailError(f"{folder.name} already exists. Open without resume= to continue")
            with TemporaryDirectory(dir=source.parent) as tmp:
                staged = Journal(Path(tmp) / "study")
                staged.from_report(Path(resume).expanduser())
                for _, error in self._replay(source, staged, text):
                    if error:
                        raise QuailError(error)
                staged.folder = staged.folder.rename(folder)
                self._memo.clear()  # discard scratch columns computed for verification
        # New steps belong to this caller, even after replaying an older study.
        self._agent = os.environ.get("QUAIL_AGENT", "agent")
        self._legacy = False
        if not self._journal.last:
            spec = {"file": source.name, "hash": self._hash}
            if self._text != "text":
                spec["text"] = self._text
            self._take("open", {**spec, "title": title} if title else spec)

    def _begin(self, source: Path, journal: Journal, text: str | None = None) -> Iterator[Step]:
        """Use the original text column and CSV conventions when reopening or replaying."""
        if not source.is_file():
            raise QuailError(f"No such file: {source}")
        self._path, self._journal = source, journal
        steps = journal.new()
        first = next(steps, None)
        self._columns, self._hash, self._text = load(source, text, first)
        if text is not None and text != self._text:
            raise QuailError(f"This study quotes {self._text!r}. Use a new file to change it")
        super().__init__(self)
        self._size = len(next(iter(self._columns.values())).values)
        self._memo: dict[str, list[Any]] = {}
        self._shown: dict[str, dict[int, bool]] = defaultdict(dict)  # row -> returned in full
        self._means: dict[str, dict[str, str]] = defaultdict(dict)
        self._told: set[str] = set()
        self._applied = 0
        self._ids = self._make_ids()
        if first:
            yield first
            yield from steps

    def _replay(
        self, source: Path, journal: Journal, text: str | None = None
    ) -> Iterator[tuple[Step, str | None]]:
        """Rebuild a usable table while checking the recorded evidence against the CSV."""
        for step in self._begin(source, journal, text):
            self._agent = step["by"]
            self._legacy = step.get("v", 1) == 1
            try:
                fresh = compute(self, step["do"], step["spec"].copy())
                self._apply(step | fresh)
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise QuailError(f"Invalid instruction at step {step['n']}") from exc
            # Compared as text, because Python counts True and 1 as equal.
            difference = None
            for key, value in fresh.items():
                if json.dumps(value) != json.dumps(step[key]):
                    what = "result" if key == "result" else "evidence"
                    difference = f"#{step['n']} {what} differs: {fresh['page']['say']}"
                    break
            yield step, difference
        if not journal.last or journal.offset != journal.path.stat().st_size:
            raise QuailError("Empty or incomplete journal")

    # Rows and columns

    def _make_ids(self) -> list[str]:
        source = self._columns.get("id")
        if source is None:
            return [str(i) for i in range(1, self._size + 1)]
        reserved = {str(v) for v in source.values if v is not None}
        seen: Counter[str] = Counter()
        ids = []
        for i, value in enumerate(source.values, 1):
            base = str(value) if value is not None else f"row{i}"
            while value is None and base in reserved:
                base += "~"
            seen[base] += 1
            name = base
            if seen[base] > 1:
                while (name := f"{base}~{seen[base]}") in reserved:
                    seen[base] += 1
            ids.append(name)
        self._repeated = len(ids) - len(seen)
        return ids

    @cached_property
    def _places(self) -> dict[str, int]:
        return {name: i for i, name in enumerate(self._ids)}

    def _row(self, name: Any) -> int:
        try:
            return self._places[str(name)]
        except KeyError:
            raise QuailError(f"No row has id {name!r}") from None

    def _column(self, name: str) -> Expression:
        self._sync()
        if name not in self._columns:
            close = get_close_matches(name, self._columns, 1)
            hint = f"Use d[{close[0]!r}]" if close else "Use print(d) to see the columns"
            raise UnknownColumn(f"No column {name!r}. {HABITS.get(name, hint)}")
        return Expression(["col", name])

    def __getattr__(self, name: str) -> Expression:
        if name.startswith("_"):
            raise AttributeError(name)
        return self._column(name)

    def _check(self, e: Expr, condition: bool = False) -> None:
        op = e[0]
        if op == "col":
            self._column(e[1])
            col = self._columns[e[1]]
            if condition and not (
                (col.rule and is_condition(col.rule))
                or (
                    col.origin == "supplied" and all(isinstance(x, bool | None) for x in col.values)
                )
            ):
                raise QuailError(f"Compare {english(e)} to a value or use .blank()")
            return
        for part in e[1:]:
            if isinstance(part, list):
                self._check(part, op in ("and", "or", "not", "pick"))
        if op in ("eq", "lt", "le", "gt", "ge", "isin", "step") and e[1][0] == "col":
            kinds = {type(v) for v in self._columns[e[1][1]].values if v is not None}
            if kinds == {str} and any(isinstance(a, int | float) for a in e[2:]):
                have = self._columns[e[1][1]].values
                odd = next((v for v in have if v and number(v) is None), None)
                hint = f", such as {odd!r}" if odd is not None else ". Use a quoted string"
                raise QuailError(f"{english(e[1])} holds text{hint}")
            arg = next((a for a in e[2:] if isinstance(a, str)), None)
            if arg is not None and kinds and kinds <= {int, float}:
                n = number(arg)
                fix = f"Write {n}" if n is not None else "Use an unquoted number"
                raise QuailError(f"{english(e[1])} holds numbers. {fix}, not {arg!r}")

    def _values(self, e: Expr) -> list[Any]:
        if e[0] == "col":
            return self._columns[e[1]].values
        key = json.dumps(e)
        if key not in self._memo:
            parts = [self._values(p) if isinstance(p, list) else repeat(p) for p in e[1:]]
            if len(self._memo) >= 128:
                self._memo.pop(next(iter(self._memo)))
            self._memo[key] = list(map(OPS[e[0]].run, *parts))
        return self._memo[key]

    def _rows(self, *conditions: Expr | None) -> list[int]:
        masks = [self._values(e) for e in conditions if e]
        if not masks:
            return list(range(self._size))
        return [
            i for i, hits in enumerate(zip(*masks, strict=True)) if all(h is True for h in hits)
        ]

    @cached_property
    def _order(self) -> list[bytes]:
        """One repeatable shuffle per file."""
        return [hashlib.blake2b(name.encode(), digest_size=8).digest() for name in self._ids]

    @property
    def _seen(self) -> dict[int, bool]:
        return self._shown[self._agent]

    def _pick(self, rows: list[int], seen: set[int], n: int, top: Expr | None) -> list[int]:
        if top is None:
            return heapq.nsmallest(n, rows, key=lambda i: (i in seen, self._order[i]))
        score = self._values(top)
        return heapq.nlargest(
            n,
            (i for i in rows if score[i] is not None),
            key=lambda i: (i not in seen, score[i], -i),
        )

    def steps(self, n: int = 20) -> None:
        self._sync()
        print(history(self, n))

    def step(self, n: int) -> Result:
        """Recall the recorded instruction and answer without taking another step."""
        self._sync()
        return Result(self, self._journal.step(n))

    def report(self) -> Path:
        """Replay this study and save a standalone HTML report, including source excerpts."""
        steps = []
        for step, error in replay(self._path):
            if error:
                raise QuailError(error)
            steps.append(step)
        return self._journal.report(steps)

    # The journal

    def _sync(self) -> None:
        for step in self._journal.new():
            self._apply(step)

    def _take(self, do: str, spec: dict[str, Any]) -> Result:
        """Take one step: compute it, describe it, write it down."""
        with self._journal.writing() as stream:
            for step in self._journal._read(stream):  # whatever landed while we waited for the lock
                self._apply(step)
            if do == "open" and self._journal.last:  # another writer started this study
                return Result(self, self._journal.step(1), False)
            if do in ("rule", "label"):
                name = spec["name"]
                old = self._columns.get(name)
                kind = "rule" if do == "rule" else "supplied"
                if name == "id" or hasattr(type(self), name) or (old and old.origin != kind):
                    raise QuailError(f"{name!r} is already taken. Choose another name")
                if do == "rule":
                    spec["rule"] = self._definition(name, spec["rule"])
            record = {"by": self._agent, "do": do, **compute(self, do, spec)}
            step = self._journal.append(stream, record)
        where = spec.get("where") or spec.get("rule")
        first = where is not None and where[0] != "col" and json.dumps(where) not in self._told
        self._apply(step)
        return Result(self, step, first)

    def _apply(self, step: Step) -> None:
        """Bring this process up to date with one step, whoever took it."""
        spec = step["spec"]
        self._applied = step["n"]
        self._told.add(json.dumps(spec.get("where") or spec.get("rule")))
        match step["do"]:
            case "open":
                if step.get("v") == 2 and spec.get("text", "text") != self._text:
                    raise QuailError(
                        "Another writer chose a different text column. Reopen the study"
                    )
                check_source(self._path, self._hash, spec)  # concurrent first open
            case "rule":
                self._columns[spec["name"]] = Column("rule", spec["rule"], self)
                self._memo.clear()
            case "label":
                old = self._columns.get(spec["name"])
                values = old.values if old else [None] * self._size
                for name, (value, _) in spec["labels"].items():
                    if name in self._places:
                        values[self._places[name]] = value
                self._columns[spec["name"]] = Column("supplied", values)
                self._means[spec["name"]].update(spec["means"])
                self._memo.clear()
            case "read":
                shown = self._shown[step["by"]]
                whole = spec["full"] or self._text in spec["show"]
                text = self._columns[self._text].values
                # Older journals record the preview itself, without a list of clipped rows.
                for i, p in zip(spec["rows"], step["page"]["passages"], strict=True):
                    complete = whole or text[i] is None or "".join(p["text"]) == str(text[i])
                    shown[i] = shown.get(i, False) or complete

    # Writing

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_"):
            object.__setattr__(self, name, value)
        else:
            self[name] = value

    def __setitem__(self, name: str, value: Any) -> None:
        """A mapping picks the first matching condition."""
        if isinstance(value, dict) and value:
            if not all(isinstance(v, Expression) and is_condition(v._e) for v in value.values()):
                raise QuailError('Use {"topic": condition} or d.label("name", {id: value})')
            value = Expression(["pick", *(x for k, v in value.items() for x in (str(k), v._e))])
        if not isinstance(value, Expression):
            raise QuailError(f"Assign a rule or use d.label({name!r}, {{id: value}})")
        self._check(value._e, condition=value._e[0] == "col")
        print(self._take("rule", {"name": name, "rule": value._e}))

    def _definition(self, name: str, rule: Expr) -> Expr:
        """Extend the previous definition in place. Other names stay live."""
        old = self._columns.get(name)

        def expand(e: Expr) -> Expr:
            if e == ["col", name] and old and old.rule:
                return old.rule
            args = [expand(a) if isinstance(a, list) else a for a in e[1:]]
            return join(e[0], *args) if e[0] in ("and", "or") else [e[0], *args]

        rule = expand(rule)
        if old and old.rule and is_condition(old.rule) != is_condition(rule):
            raise QuailError(f"{name} was saved as another kind of rule. Choose a new name")
        deps = {k: list(columns(c.rule)) for k, c in self._columns.items() if c.rule}
        deps[name] = list(columns(rule))
        try:
            TopologicalSorter(deps).prepare()
        except CycleError as error:
            cycle = " -> ".join(reversed(error.args[1]))
            raise QuailError(f"Break the rule cycle {cycle} before saving") from None
        return rule

    def label(
        self, name: str, labels: Any = None, *args: Any, means: Any = None, **kw: Any
    ) -> None:
        """Record {id: value} or {id: (value, "exact quote")}. None clears one.
        means={value: definition} is the codebook entry for each value."""
        hint = 'Use d.label("stance", {id: "for", other_id: ("against", "quote")})'
        if args or kw or not isinstance(labels, dict) or not labels or not isinstance(name, str):
            raise QuailError(hint)
        plain = {}
        for key, given in labels.items():
            pair = given if isinstance(given, (tuple, list)) else (given, None)
            if len(pair) != 2 or not isinstance(pair[1], str | None):
                raise QuailError(hint)
            value, quote = pair
            if not isinstance(value, str | int | float | None):
                raise QuailError(hint)
            plain[self._ids[self._row(key)]] = [value, quote]
        if len(plain) != len(labels):
            raise QuailError("Use one label per row id")
        given = {str(k): str(v) for k, v in dict(means or {}).items()}
        print(self._take("label", {"name": name, "labels": plain, "means": given}))

    def finding(self, text: str, *, quotes: dict[Any, str] | None = None) -> None:
        """Attach {id: exact words} from a cited read or label, as in [#4]."""
        if quotes is not None and (
            not isinstance(quotes, dict)
            or not all(isinstance(q, str) and q.strip() for q in quotes.values())
        ):
            raise QuailError('Use quotes={"id": "exact words from a cited read or label"}')
        words = {self._ids[self._row(k)]: q for k, q in (quotes or {}).items()}
        if quotes and len(quotes) != len(words):
            raise QuailError("Use one quote per row id")
        print(self._take("finding", {"text": text, "quotes": words}))

    def __repr__(self) -> str:
        return profile(self)


def replay(source: Path) -> Iterator[tuple[Step, str | None]]:
    """Check a saved study independently of any live table."""
    return Table.__new__(Table)._replay(source, Journal(source.with_suffix(".quail")))
