"""What each step computes, what the researcher sees of it, and what the agent is told.

compute  -> the instruction, result and evidence, identical for live work and replay
present  -> evidence for the page: counts at every condition, passages, near misses
brief    -> the few tokens the agent reads
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from difflib import get_close_matches
from heapq import merge
from itertools import chain, groupby
from typing import TYPE_CHECKING, Any

from quail.expr import (
    QuailError,
    code,
    columns,
    english,
    is_condition,
    outline,
    pattern,
    say,
    walk,
    words,
)
from quail.journal import Journal, Step

if TYPE_CHECKING:
    from quail.table import Table

Expr = list[Any]
Spec = dict[str, Any]
BLANK = "(blank)"
PREVIEW = 400
WORD = re.compile(r"\b[^\W\d_]\w{2,}")  # same word boundaries as .has()


def compute(t: Table, do: str, spec: Spec) -> Step:
    """A read fills in its chosen rows. A finding fills in its citations."""
    result = PERFORM[do](t, spec)
    return {"result": result, "spec": spec, "page": present(t, do, spec, result)}


def _rows(t: Table, spec: Spec) -> list[int]:
    return t._rows(spec["scope"], spec["where"])


def _digest(data: Any) -> str:
    """Row positions are stable within the fingerprinted CSV. Include group membership."""
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()[:16]


def _groups(t: Table, by: list[Expr], rows: Iterable[int]) -> dict[tuple[Any, ...], list[int]]:
    keys = [t._values(e) for e in by]
    result: dict[tuple[Any, ...], list[int]] = {}
    for i in rows:
        result.setdefault(tuple(k[i] for k in keys), []).append(i)
    return result


def _in_order(key: tuple[Any, ...], n: int) -> tuple[Any, ...]:
    """Numbers in order, then names by size, blanks last."""
    return tuple(
        (2, 0) if k is None else (0, k) if isinstance(k, (int, float)) else (1, -n, k) for k in key
    )


def _open(t: Table, spec: Spec) -> dict[str, Any]:
    return {"rows": t._size, "columns": list(t._columns), "repeated_ids": t._repeated}


def _inputs(t: Table, e: Expr, *, missing: bool = False) -> Iterator[str]:
    """Follow rules to source fields or labels. A blank check handles missing inputs."""
    if e[0] == "col":
        name, rule = e[1], t._columns[e[1]].rule
        if rule:
            yield from _inputs(t, rule, missing=missing)
        else:
            yield name
    elif not missing or e[0] != "blank":
        for part in e[1:]:
            if isinstance(part, list):
                yield from _inputs(t, part, missing=missing)


def _count(t: Table, spec: Spec) -> dict[str, Any]:
    rows, scope = _rows(t, spec), t._rows(spec["scope"])
    result: Spec = {"n": len(rows), "of": len(scope)}
    base = {}
    if by := spec["by"]:
        inside = _groups(t, by, rows)
        # Compare rates across source groups. Break down the matches for annotations
        # and for conditions fully determined by the group keys. The same expression
        # must have the same denominator when named or when the observed counts change.
        where = spec["where"]
        if t._legacy:  # Reproduce the original, data-dependent choice of denominator.
            used = {c for e in by for c in columns(e)}
            assigned = any(t._columns[c].origin != "file" for c in used)
            base = _groups(t, by, scope) if where and not assigned else inside
            settled = all(len(v) == len(base[k]) for k, v in inside.items())
            grouped = base is not inside and not (settled and used & set(columns(where)))
            base = base if grouped else inside
        else:
            assigned = any(t._columns[c].origin != "file" for e in by for c in _inputs(t, e))
            keys = {e[1] for e in by if e[0] == "col" and t._columns[e[1]].origin == "file"}
            grouped = where and not assigned and not set(_inputs(t, where)) <= keys
            base = _groups(t, by, scope) if grouped else inside
        result["share_of"] = "group" if grouped else "first" if len(by) > 1 else "all"
        totals: Counter[Any] = Counter()
        for key, members in inside.items():
            totals[key[0]] += len(members)
        groups = []
        for k, members in base.items():
            of = len(members) if grouped else totals[k[0]] if len(by) > 1 else len(rows)
            groups.append([list(k), len(inside.get(k, ())), of])
        result["groups"] = sorted(groups, key=lambda g: _in_order(tuple(g[0]), g[1]))
    result["rows"] = _digest([rows, list(base.items()) if base else scope])
    return result


def _describe(t: Table, spec: Spec) -> dict[str, Any]:
    values, groups = t._values(spec["value"]), []
    rows = _rows(t, spec)
    grouped = _groups(t, spec["by"], rows)
    for key, members in grouped.items():
        have = [values[i] for i in members if isinstance(values[i], (int, float))]
        if have:
            mean = statistics.fmean(have)
            middle = [round(mean, 3) if t._legacy else mean, statistics.median(have)]
            groups.append([list(key), len(have), *middle, min(have), max(have)])
    groups.sort(key=lambda g: _in_order(tuple(g[0]), g[1]))
    return {"n": len(rows), "rows": _digest(list(grouped.items())), "groups": groups}


def _read(t: Table, spec: Spec) -> dict[str, Any]:
    matching = _rows(t, spec)
    complete = spec["full"] and not t._legacy
    seen = {i for i, whole in t._seen.items() if whole or not complete}
    if spec["chosen"]:  # pick against the state under the writer lock, including other readers
        n = spec.setdefault("limit", len(spec["rows"]))
        asked: list[int] = t._pick(matching, seen, n, spec["top"])
    else:
        asked = list(spec["asked"] if "asked" in spec else spec["rows"])
        if not set(asked).issubset(matching):
            raise QuailError("A requested id is outside the selected rows")
    a, end = spec["around"], t._size  # neighbours in file order, for lines that say little alone
    near = (range(max(0, i - a), min(end, i + a + 1)) for i in (sorted(asked) if a else asked))
    spec["rows"] = list(dict.fromkeys(chain(*near)))
    spec["asked"] = asked
    clipped = []
    if not t._legacy and not complete and t._text not in spec["show"]:
        text = t._columns[t._text].values
        clipped = [i for i in spec["rows"] if len(str(text[i])) > PREVIEW]
    return {
        "n": len(matching),
        "of": len(t._rows(spec["scope"])),
        "asked": len(asked),
        "ids": [t._ids[i] for i in spec["rows"]],
        "left": len(set(matching) - seen - set(spec["rows"])),
        "again": sum(i in seen for i in spec["rows"]),
        **({"clipped": clipped} if clipped else {}),
    }


def _terms(t: Table, spec: Spec) -> dict[str, Any]:
    """Rank the positive gaps in row shares by pooled two-proportion z-score."""
    text = t._columns[t._text].values
    inside = set(_rows(t, spec))
    here: Counter[str] = Counter()
    there: Counter[str] = Counter()
    scope = t._rows(spec["scope"])
    a, b = len(inside), len(scope) - len(inside)
    if not a or not b:
        return {"n": a, "rest": b, "words": []}
    minimum = max(3, a // 500)
    for i in scope:
        terms = {w.lower() for w in WORD.findall(str(text[i]))} if text[i] is not None else set()
        (here if i in inside else there).update(terms)
    ranked = []
    for word, n in here.items():
        if n >= minimum:
            m = there[word]
            share = (n + m) / (a + b)
            if n * b > m * a:
                z = (n / a - m / b) / (share * (1 - share) * (1 / a + 1 / b)) ** 0.5
                ranked.append((z, word, n, m))
    ranked.sort(key=lambda r: (-r[0], r[1]))
    return {
        "n": a,
        "rest": b,
        "words": [[w, n, m] for z, w, n, m in ranked[: spec["limit"]] if z > 2],
        **({} if t._legacy else {"minimum": minimum}),
    }


def _agree(t: Table, spec: Spec) -> dict[str, Any]:
    rows = _rows(t, spec)

    def ratings(e: Expr) -> Iterator[Any]:
        # Two absent labels must not become agreement just because both tests return False.
        values = t._values(e)
        fields = set() if t._legacy else set(_inputs(t, e, missing=True))
        inputs = [t._columns[k].values for k in fields]
        for i in rows:
            yield None if any(c[i] is None for c in inputs) else values[i]

    pairs = list(zip(ratings(spec["a"]), ratings(spec["b"]), strict=True))
    cells = Counter(p for p in pairs if None not in p)
    n, same = sum(cells.values()), sum(c for (x, y), c in cells.items() if x == y)
    left: Counter[Any] = Counter()
    right: Counter[Any] = Counter()
    for (x, y), c in cells.items():
        left[x] += c
        right[y] += c
    # Keep the marginal totals exact until the final division.
    expected = sum(left[k] * right[k] for k in left)
    kappa = (same * n - expected) / (n * n - expected) if expected < n * n else None
    if t._legacy and kappa is not None:
        chance = expected / (n * n)
        kappa = round((same / n - chance) / (1 - chance), 3)
    table = sorted(([x, y, c] for (x, y), c in cells.items()), key=lambda r: (-r[2], str(r[:2])))
    omitted = sum((x is None) != (y is None) for x, y in pairs)
    result = {"n": n, "same": same, "kappa": kappa, "cells": table, "unpaired": omitted}
    if not t._legacy and (neither := len(pairs) - n - omitted):
        result["neither"] = neither
    return result


def _rule(t: Table, spec: Spec) -> dict[str, Any]:
    new = t._values(spec["rule"])
    if not is_condition(spec["rule"]):
        filled = Counter(v for v in new if v is not None)
        categories = not t._legacy and spec["rule"][0] == "pick"
        few = filled.most_common() if categories or len(filled) <= 20 else []
        return {
            "n": sum(filled.values()),
            "of": t._size,
            "distinct": len(filled),
            "rows": _digest(new),
            "groups": [[[k], c, t._size] for k, c in few],
        }
    hits = [i for i, v in enumerate(new) if v is True]
    result = {"n": len(hits), "of": t._size, "rows": _digest(hits)}
    old = t._columns.get(spec["name"])
    if old:
        before = {i for i, v in enumerate(old.values) if v is True}
        result |= {
            "was": len(before),
            "added": len(set(hits) - before),
            "removed": len(before - set(hits)),
        }
    return result


def _label(t: Table, spec: Spec) -> dict[str, Any]:
    old = t._columns.get(spec["name"])
    if old and old.origin != "supplied":
        raise QuailError(f"{spec['name']!r} is already taken")
    rows = {}
    for k, (value, quote) in spec["labels"].items():
        row = t._row(k)
        rows[row] = value
        if quote is not None:
            text = t._columns[t._text].values[row]
            if text is None or not quote.strip() or not _quote(quote).search(str(text)):
                raise QuailError(f"Use an exact quote for {k!r}. Check d.read([{k!r}], full=True)")
    changed = sum(1 for i, v in rows.items() if old and old.values[i] not in (None, v))
    total = sum(
        1 for i, v in enumerate(old.values if old else []) if v is not None and i not in rows
    )
    values = Counter(str(v) for v in rows.values() if v is not None)
    name_, known = spec["name"], {str(v) for v in old.values} if old else set()  # said once
    return {
        "n": len(rows),
        "rows": _digest(list(rows.items())),
        "values": [[[k], c, len(rows)] for k, c in values.most_common()],
        "quoted": sum(1 for _, q in spec["labels"].values() if q),
        "changed": changed,
        "unseen": [t._ids[i] for i, v in rows.items() if v is not None and i not in t._seen],
        "total": total + sum(values.values()),
        "undefined": [k for k in values if k not in {*known, *t._means[name_], *spec["means"]}],
    }


NUMBER = re.compile(r"(?<![\w.])[−+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)%?")


def _read_text(t: Table, read: Spec, p: Spec) -> str:
    """Only source words in this read, excluding any truncation marks."""
    source = name(t._columns[t._text].values[t._row(p["id"])])
    preview = "".join(p["text"])
    if read["full"] or t._text in read["show"] or preview == source:
        return source
    preview = re.sub(r" … \[[\d,]+ more characters\]$", "", preview)
    return preview if source.startswith(preview) else preview.removeprefix("… ")


def _finding(t: Table, spec: Spec) -> dict[str, Any]:
    """Look up figures and attributed excerpts in the cited steps."""
    token = r"#(\d+)" if t._legacy else r"\[#(\d+)\]"
    cites = sorted({int(n) for n in re.findall(token, spec["text"])})
    if not cites or cites[0] < 1 or cites[-1] > t._applied:
        raise QuailError("A finding cites the steps it rests on, as in [#4]")
    spec["cites"] = cites
    excerpts = {k: _quote(q) for k, q in spec.get("quotes", {}).items()}
    sources: dict[str, list[int]] = {k: [] for k in excerpts}
    known: list[float] = []
    rates: list[float] = []

    def rate(n: int, total: int) -> None:
        if total:
            rates.append(100 * n / total)

    def every(value: Any) -> None:
        """Numbers anywhere in a condition, a group's name or the evidence beside it."""
        if isinstance(value, dict | list):
            for item in value.values() if isinstance(value, dict) else value:
                every(item)
        elif type(value) in (int, float):
            known.append(value)

    for n in cites:
        step = t._journal.step(n)
        page, r = step["page"], step["result"]
        every([step["spec"].get(k) for k in ("scope", "where", "rule")])
        every([page.get(k) for k in ("scope", "where", "found")])
        every([g[0] for g in r.get("groups", [])])
        if step["do"] == "read" and not t._legacy:
            for p in page["passages"]:
                every(p["show"])
                k = p["id"]
                if k in excerpts and excerpts[k].search(_read_text(t, step["spec"], p)):
                    sources[k].append(n)
        if step["do"] == "label" and excerpts:
            for k, (_, quote) in step["spec"]["labels"].items():
                if k in excerpts and quote and excerpts[k].search(quote):
                    sources[k].append(n)
        known.extend(v for v in r.values() if type(v) in (int, float))
        if "of" in r:
            rate(r["n"], r["of"])
        if "same" in r:
            rate(r["same"], r["n"])
        for _, *numbers in r.get("groups", r.get("values", [])):
            known.extend(numbers)
            if len(numbers) == 2:
                rate(*numbers)
                rate(numbers[0], r["n"])
        for _, a, b in r.get("words", []):
            known.extend((a, b))
            rate(a, r["n"])
            rate(b, r["rest"])
        known.extend(c for _, _, c in r.get("cells", []))
    for k, excerpt in excerpts.items():
        text = t._columns[t._text].values[t._row(k)]
        match = excerpt.search(str(text))
        if not sources[k] or text is None or not match:
            raise QuailError(
                f"No cited read or label contains those words for {k!r}. "
                f"Cite d.read([{k!r}], full=True) and use exact words"
            )
        if excerpt.search(str(text), match.start() + 1):
            raise QuailError(f"Those words occur twice or more in {k!r}. Quote more context")
    loose = []
    for item in NUMBER.finditer(re.sub(token, " ", spec["text"])):
        found = item.group()
        if (
            not t._legacy
            and found.endswith("%")
            and item.string[item.start() - 1 : item.start()] in ("<", ">")
        ):
            if any(item.string[item.start() - 1 : item.end()] == _percent(r) for r in rates):
                continue
        plain = found.rstrip("%").replace(",", "").replace("−", "-")
        places = len(plain.partition(".")[2])
        pool = rates if found.endswith("%") else known
        if not any(abs(k - float(plain)) <= 0.5 * 10**-places + 1e-9 for k in pool):
            loose.append(found)
    return {"loose": loose, **({"sources": sources} if sources else {})}


PERFORM: dict[str, Callable[[Table, Spec], Spec]] = {
    "open": _open,
    "count": _count,
    "describe": _describe,
    "read": _read,
    "terms": _terms,
    "agree": _agree,
    "rule": _rule,
    "label": _label,
    "finding": _finding,
    "values": lambda t, spec: {"n": len(rows := _rows(t, spec)), "rows": _digest(rows)},
}


# For the researcher


def present(t: Table, do: str, spec: Spec, result: dict[str, Any]) -> dict[str, Any]:
    page: dict[str, Any] = {"say": headline(t, do, spec, result), "code": typed(t, do, spec)}
    scope, where = spec.get("scope"), spec.get("where")
    if do == "rule" and is_condition(spec["rule"]):
        where = spec["rule"]
    elif do == "rule" and spec["rule"][0] == "pick":
        page["pick"] = [
            [value, english(e) if (node := outline(e))["parts"] else node["say"]]
            for value, e in zip(spec["rule"][1::2], spec["rule"][2::2], strict=True)
        ]
    elif do == "rule" and not t._legacy:
        page["value"] = english(spec["rule"])
    base = t._rows(scope) if scope else range(t._size)
    if scope:
        page["scope"] = measured(t, scope, range(t._size))
    if where:
        kept = t._rows(scope, where)
        page["where"] = measured(t, where, base)
        page["found"] = forms(t, where, kept)
        if not t._legacy:
            # A negated judgement can include rows nobody has coded, even via a saved rule.
            used = {k for e in (scope, where) if e for k in _inputs(t, e, missing=True)}
            for k in sorted(used):
                col = t._columns[k]
                if col.origin == "supplied" and (n := sum(col.values[i] is None for i in kept)):
                    note = f"Includes {rows_word(n)} without a label for {say(k)}."
                    page.setdefault("warnings", []).append(note)
    marks = [*patterns(t, where), *patterns(t, scope)]
    if do == "read":
        size = None if spec["full"] and not t._legacy else PREVIEW
        page["passages"] = [
            passage(t, i, marks, size) | {"show": [t._columns[c].values[i] for c in spec["show"]]}
            for i in spec["rows"]
        ]
    elif do == "label":
        page["passages"] = [
            passage(t, t._row(k), [_quote(q)] if q else []) | {"label": v, "quote": bool(q)}
            for k, (v, q) in list(spec["labels"].items())[:60]
        ]
    elif do == "finding" and spec.get("quotes"):
        page["passages"] = [
            passage(t, t._row(k), [_quote(q)], margin=96) for k, q in spec["quotes"].items()
        ]
    elif where and do in ("count", "rule", "describe"):
        kept.sort(key=t._order.__getitem__)
        if "was" in result:
            previous = ["col", spec["name"]]
            before, after = set(t._rows(previous)), set(kept)
            # Centre a removed excerpt on the phrase the previous rule matched.
            old = marks if t._legacy else patterns(t, previous)
            page["passages"] = [
                passage(t, i, highlight) | {"moved": direction}
                for direction, moved, highlight in (
                    ("in", after - before, marks),
                    ("out", before - after, old),
                )
                for i in sorted(moved, key=t._order.__getitem__)[:2]
            ]
        else:
            start = (3 * t._applied) % max(1, len(kept))
            page["passages"] = [passage(t, i, marks) for i in (kept[start:] + kept[:start])[:3]]
        page["near"] = near(t, where, base, marks)
    if by := spec.get("by"):
        page["by"] = [english(e) if t._legacy else spoken(e) for e in by]
    return page


def measured(t: Table, e: Expr, rows: Iterable[int], node: Any = None) -> dict[str, Any]:
    """The outline of a condition with the number of rows that meet each part."""
    node = node or outline(e)
    rows = list(rows)
    values = t._values(node["expr"])
    result: dict[str, Any] = {"say": node["say"], "n": sum(1 for i in rows if values[i] is True)}
    inner = node["expr"][1] if node["expr"][0] == "not" else node["expr"]
    if node["parts"]:
        result["parts"] = [measured(t, p["expr"], rows, p) for p in node["parts"]]
        if node["expr"][0] == "and":  # how many are left after each condition in turn
            left = rows
            for part, shown in zip(node["parts"], result["parts"], strict=True):
                hits = t._values(part["expr"])
                left = [i for i in left if hits[i] is True]
                shown["left"] = len(left)
    else:
        notes = []
        for name in dict.fromkeys(columns(node["expr"])):
            values_here = t._columns[name].values
            missing = [i for i in rows if values_here[i] is None]
            if missing and inner[0] != "blank":
                n, yes = len(missing), sum(values[i] is True for i in missing)
                verb = "has" if n == 1 else "have"
                truth = "false" if not yes else "true" if yes == n else f"true for {yes:,}"
                notes.append(f"{rows_word(n)} {verb} no {name}: this line is {truth}")
        if notes:
            result["blank"] = ". ".join(notes)
        if inner[0] == "col" and (rule := t._columns[inner[1]].rule):
            if not t._legacy:
                verb = "does not match" if e[0] == "not" else "matches"
                result["say"] = f"{verb} the rule {say(inner[1])}"
            result["means"] = (
                measured(t, rule, rows) if is_condition(rule) else {"say": english(rule)}
            )
    return result


def patterns(t: Table, e: Expr | None) -> list[re.Pattern[str]]:
    """Highlight positive tests on the displayed text, never matches in other fields."""
    if not e:
        return []
    if e[0] == "col":
        return patterns(t, t._columns[e[1]].rule)
    if e[0] in ("has", "matches", "hits") and e[1] == ["col", t._text]:
        return [pattern(e[2]) if e[0] == "matches" else words(*e[2:])]
    if e[0] in ("and", "or") or (not t._legacy and e[0] in ("eq", "gt", "ge", "lt", "le")):
        return [p for a in e[1:] if isinstance(a, list) for p in patterns(t, a)]
    return []


def _quote(text: str) -> re.Pattern[str]:
    raw = r"\s+".join(map(re.escape, text.split()))
    return re.compile(re.sub(r"['’]", "['’]", re.sub('[“”"]', '[“”"]', raw)))


def _spans(text: str, marks: list[re.Pattern[str]]) -> Iterator[tuple[int, int]]:
    """Merge sorted matches without counting the same span twice."""
    streams = ((m.span() for m in p.finditer(text)) for p in marks)
    return (span for span, _ in groupby(merge(*streams)))


def forms(t: Table, e: Expr, rows: list[int]) -> list[list[Any]]:
    """Counts of distinct matched spans, including zero-width matches."""
    marks, text = patterns(t, e), t._columns[t._text].values
    seen: Counter[str] = Counter()
    if marks:
        for i in rows:
            if text[i] is not None:
                raw = str(text[i])
                seen.update(raw[a:b].lower() or "(empty match)" for a, b in _spans(raw, marks))
    return [[w if len(w) <= 100 else w[:99] + "…", n] for w, n in seen.most_common(12)]


def near(
    t: Table, e: Expr, rows: Iterable[int], marks: list[re.Pattern[str]]
) -> list[dict[str, Any]]:
    """Rows that fail exactly one of the conditions: where a rule is most worth arguing with."""
    node = outline(e)
    if e[0] != "and":
        return []
    tests = [t._values(p["expr"]) for p in node["parts"]]
    missed: list[list[int]] = [[] for _ in tests]
    for i in rows:
        fails = [k for k, test in enumerate(tests) if test[i] is not True]
        if len(fails) == 1:
            missed[fails[0]].append(i)

    def closest(k: int, found: list[int]) -> int:
        part = node["parts"][k]["expr"]
        # Prefer a row that nearly has the wording, such as "bioterrorism" for terror*.
        terms = [s for s in part[2:] if " " not in s.strip()] if part[0] == "has" else []
        stems = [s.strip("* ")[:6].lower() for s in terms]
        text = t._columns[t._text].values
        related = [i for i in found if any(s in str(text[i]).lower() for s in stems if len(s) > 3)]
        return min(related or found, key=t._order.__getitem__)

    return [
        {
            "fails": k,
            "n": len(found),
            "passage": passage(t, closest(k, found), marks),
        }
        for k, found in enumerate(missed)
        if found
    ]


def passage(
    t: Table,
    row: int,
    marks: list[re.Pattern[str]],
    size: int | None = 600,
    *,
    margin: int | None = None,
) -> dict[str, Any]:
    """Text split so that every second piece is a match."""
    value = t._columns[t._text].values[row]
    text = name(value)
    spans = ((a, b) for a, b in _spans(text, marks if value is not None else []) if b > a)
    first = next(spans, (0, 0))
    if margin is not None:  # show the entire quotation with a little context
        start, end = max(0, first[0] - margin), min(len(text), first[1] + margin)
        # Avoid clipping the last few words or cutting a word in half.
        left = text.rfind(" ", max(0, start - 32), start)
        right = text.find(" ", end, end + 32)
        start = 0 if start <= 32 else left + 1 if left >= 0 else start
        end = len(text) if len(text) - end <= 32 else right if right >= 0 else end
    elif size is None or (not t._legacy and len(text) <= size):
        start, end = 0, len(text)
    else:
        start = max(0, first[0] - size // 2) if first[0] > size * 0.8 else 0
        end = min(len(text), start + size)
    pieces, at = [], start
    for a, b in chain([first], spans):
        if a >= end:
            break
        if b > at:
            pieces.extend([text[at:a], text[max(at, a) : min(b, end)]])
            at = min(b, end)
    pieces.append(text[at:end])
    pieces[0] = ("… " if start else "") + pieces[0]
    if end < len(text):
        pieces[-1] += " …" if margin is not None else f" … [{len(text) - end:,} more characters]"
    if not t._legacy:  # Extra columns belong in the report only if explicitly requested.
        return {"id": t._ids[row], "text": pieces}
    about = [
        f"{n} {c.values[row]}"
        for n, c in t._columns.items()
        if c.origin == "file"
        and n not in ("id", t._text)
        and c.values[row] is not None
        and len(str(c.values[row])) < 40
    ]
    return {"id": t._ids[row], "text": pieces, "about": " · ".join(about[:4])}


def rows_word(n: int) -> str:
    return f"{n:,} row{'' if n == 1 else 's'}"


def spoken(e: Expr, legacy: bool = False) -> str:
    """A grouping as people say it; the exact form is in the code beside it."""
    if not legacy and e == ["step", ["col", "year"], 10]:
        return "decade"
    if e[0] == "step":
        return f"{english(e[1])}, in steps of {e[2]}"
    return ("whether " if e[0] != "col" and is_condition(e) else "") + english(e)


def headline(t: Table, do: str, spec: Spec, result: dict[str, Any]) -> str:
    by = " and ".join(spoken(e, t._legacy) for e in spec.get("by", []))
    split = f" by {by}" if by else ""
    match do:
        case "open":
            chosen = f", quoting {spec['text']}" if spec.get("text") else ""
            return f"Open {spec['file']}{chosen}"
        case "count":
            return "Count rows" + split
        case "describe":
            return f"Summarise {english(spec['value'])}" + split
        case "read":
            beside = ""
            if k := spec["around"]:
                beside = (
                    f", with {k} either side"
                    if t._legacy
                    else f", with up to {rows_word(k)} on each side"
                )
            if not t._legacy:
                if not spec["chosen"]:
                    return "Read by ID" + beside
                if result["asked"] == result["n"] and not spec["top"]:
                    return ("Read all matching rows" if spec["where"] else "Read all rows") + beside
                order = f"ranked by {english(spec['top'])}" if spec["top"] else "shuffled"
                return f"Read a sample, {order}, unseen rows first{beside}"
            if not spec["chosen"]:
                return f"Show the agent {rows_word(result['asked'])} it asked for by id{beside}"
            how = f"ranked by {english(spec['top'])}" if spec["top"] else "drawn at random"
            again = f", {result['again']} shown before" if result["again"] else ""
            return f"Show the agent {rows_word(result['asked'])}, {how}{again}{beside}"
        case "terms":
            if t._legacy:
                return "Find words that set these rows apart"
            return "Find words more common in these rows"
        case "agree":
            a, b = english(spec["a"]), english(spec["b"])
            return f"Compare [{a}] with [{b}]" if t._legacy else f"Compare {a} with {b}"
        case "rule":
            verb = "Change the rule" if "was" in result else "Save the rule"
            tail = (
                f": {english(spec['rule'])}" if t._legacy and not is_condition(spec["rule"]) else ""
            )
            return f"{verb} {say(spec['name'])}{tail}"
        case "label":
            return f"Label {rows_word(result['n'])} for {say(spec['name'])}"
        case "values":
            tail = ", outside this record" if t._legacy else ""
            return f"Export {', '.join(map(english, spec['what']))} to Python{tail}"
        case _:
            return "Finding"


def typed(t: Table, do: str, spec: Spec) -> str:
    """The code for a step, written from the instruction rather than copied from the agent."""
    view = "d" + "".join(f"[{code(spec[k])}]" for k in ("scope", "where") if spec.get(k))
    by = f"by=[{', '.join(code(e) for e in spec.get('by', []))}]" if spec.get("by") else ""
    match do:
        case "open":
            title = f", title={spec['title']!r}" if spec.get("title") else ""
            text = f", text={spec['text']!r}" if spec.get("text") else ""
            return f"d = quail.open({spec['file']!r}{title}{text})"
        case "rule":
            return f"{code(['col', spec['name']])} = {code(spec['rule'])}"
        case "describe":
            group = f", by={code(spec['by'][0])}" if spec["by"] else ""
            return f"{view}.describe({code(spec['value'])}{group})"
        case "terms":
            return f"{view}.terms({spec['limit']})"
        case "read":
            args = [str(spec["limit"] if spec["chosen"] else [t._ids[i] for i in spec["asked"]])]
            args.extend(map(repr, spec["show"]))
            if spec["top"]:
                args.append(f"top={code(spec['top'])}")
            if spec["full"]:
                args.append("full=True")
            if spec["around"]:
                args.append(f"around={spec['around']}")
            return f"{view}.read({', '.join(args)})"
        case "agree":
            return f"{view}.agree({code(spec['a'])}, {code(spec['b'])})"
        case "values":
            args_ = [
                "'id'" if not t._legacy and e == ["col", "id"] else code(e) for e in spec["what"]
            ]
            return f"{view}.values({', '.join(args_)})"
        case "label":
            return f"d.label({spec['name']!r}, …)"
        case "finding":
            quotes = f", quotes={spec['quotes']!r}" if spec.get("quotes") else ""
            return f"d.finding({spec['text']!r}{quotes})"
        case _:
            return f"{view}.{do}({by})"


# For the agent


def _percent(p: float) -> str:
    """Use the same precision and rounding as the reader. Reserve 0 and 100 for exact rates."""
    if 0 < p < 0.1:
        return "<0.1%"
    if 99.9 < p < 100:
        return ">99.9%"
    return f"{int(p * 10 + 0.5) / 10:.1f}%"


def share(n: int, of: int) -> str:
    return _percent(100 * n / of) if of else "–"


def outcome(step: Step) -> Iterator[str]:
    """The answer in a few words."""
    spec, r = step["spec"], step["result"]
    match step["do"]:
        case "count":
            yield f"{r['n']:,}/{r['of']:,} rows ({share(r['n'], r['of'])})"
            if r.get("groups"):
                yield from _table(spec, r)
        case "describe":
            yield f"{english(spec['value'])}: n, mean, median, min, max"
            for key, n, mean, *rest in r["groups"]:
                yield " ".join(
                    [*map(name, key), f"{n:,}", f"{mean:,.7g}", *(f"{x:,}" for x in rest)]
                )
            if missing := r["n"] - sum(g[1] for g in r["groups"]):
                yield f"{missing:,} blank or nonnumeric"
        case "read":
            beside = f" with up to {spec['around']} either side" if spec["around"] else ""
            # Neighbours can make the number previously returned exceed the number requested.
            shown = f" of {len(r['ids'])}" if beside else ""
            again = f", {r['again']}{shown} shown before" if r["again"] else ""
            line = f"{r['asked']} of {r['n']:,} rows{beside}{again}"
            if spec["chosen"] and (spec["full"] or r["asked"] < r["n"]):
                left = "not yet returned in full" if spec["full"] else "left"
                line += f", {r['left']:,} {left}"
            yield line
            if clipped := r.get("clipped"):
                yield f"{len(clipped)} clipped. Use read([id], full=True) for the rest"
        case "terms":
            if not r["n"] or not r["rest"]:
                yield f"No comparison ({r['n']:,} rows vs {r['rest']:,})"
            elif r["n"] < 3:
                yield f"Only {rows_word(r['n'])} selected. A word needs at least 3"
            else:
                yield f"Rows containing each word, selected/rest ({r['n']:,}/{r['rest']:,})"
                yield (
                    ", ".join(
                        f"{w} {share(a, r['n'])}/{share(b, r['rest'])}" for w, a, b in r["words"]
                    )
                    or "No words cleared the cutoff"
                )
        case "agree":
            same = f"{r['same']:,}/{r['n']:,} agree ({share(r['same'], r['n'])})"
            kappa = "undefined" if r["kappa"] is None else f"{r['kappa']:.4g}"
            if kappa == "1" and r["same"] < r["n"]:
                kappa = ">0.999"  # older journals rounded to three decimal places
            omitted = f", {r['unpaired']:,} omitted with one value" if r["unpaired"] else ""
            neither = f", {r['neither']:,} with neither value" if "neither" in r else ""
            yield f"{same}, kappa {kappa}{omitted}{neither}"
            yield f"{english(spec['a'])} | {english(spec['b'])}"
            for x, y, c in r["cells"][:12]:
                yield f"{name(x)} | {name(y)} {c:,}"
            if len(r["cells"]) > 12:
                yield f"… {len(r['cells']) - 12} more pairs"
        case "rule":
            change = f" (was {r['was']:,}: +{r['added']:,} −{r['removed']:,})" if "was" in r else ""
            yield f"{spec['name']} {r['n']:,}/{r['of']:,} rows{change}"
            if r.get("groups"):
                groups = r["groups"]
                more = f", … {len(groups) - 12} more" if len(groups) > 12 else ""
                yield ", ".join(f"{name(k[0])} {c:,}" for k, c, _ in groups[:12]) + more
        case "label":
            tally = ", ".join(f"{k} {n}" for (k,), n, _ in r["values"][:12])
            yield f"{spec['name']}: {tally}. {r['quoted']} quoted, {r['total']} labelled in all"
            if r["undefined"]:
                yield f'no definition of {", ".join(r["undefined"])}: add means={{"value": "..."}}'
            if r["changed"]:
                yield f"{r['changed']} replaced an earlier label"
            if ids := r["unseen"]:
                yield f"{len(ids)} never shown by read() to {step['by']}: {', '.join(ids[:5])}"
        case "finding":
            yield "saved"
            if r["loose"]:
                yield f"note: numbers not in the cited steps: {', '.join(r['loose'])}"
        case "open":
            yield f"{r['rows']:,} rows"
        case "values":
            yield f"{r['n']:,} rows"


def brief(t: Table, step: Step, first: bool | None) -> str:
    spec, page = step["spec"], step["page"]
    lines = list(outcome(step))
    if step["do"] == "read":
        asked = set(spec["asked"])
        for row, p in zip(spec["rows"], page["passages"], strict=True):
            text = name(t._columns[t._text].values[row]) if spec["full"] else "".join(p["text"])
            prefix = "context " if row not in asked else ""
            lines.append(
                " | ".join([prefix + p["id"], *map(name, p["show"]), " ".join(text.split())])
            )
    if first and (where := spec.get("where") or spec.get("rule")):
        # Literal matches repeat the request. Wildcards and regexes can surprise the analyst.
        if page.get("found") and any(
            a[0] == "matches" or a[0] in ("has", "hits") and any("*" in w for w in a[2:])
            for a in walk(where)
        ):
            found = [f"{' '.join(w.split())[:64]} {n}" for w, n in page["found"][:8]]
            lines.append("uses: " + ", ".join(found) + (", …" if len(page["found"]) > 8 else ""))
        lines.extend(
            dict.fromkeys(_doubts(t, where, None if page.get("warnings") else page.get("where")))
        )
    lines.extend(page.get("warnings", []))
    code = ""
    if first is None:  # Recall the saved instruction without another journal entry.
        if step["do"] == "finding":
            lines[0] = spec["text"]
            lines.extend(f"{k} | {q}" for k, q in spec.get("quotes", {}).items())
        else:
            code = page["code"] + "\n"
            if "was" in step["result"] and page.get("passages"):
                examples = [f"{p['moved']} {p['id']!r}" for p in page["passages"]]
                lines.append("examples: " + ", ".join(examples))
    return f"{code}#{step['n']} " + "\n".join(lines)


def _table(spec: Spec, r: Spec) -> Iterator[str]:
    by, basis = list(map(english, spec["by"])), r["share_of"]
    groups = [g for g in r["groups"] if g[1]]
    of_what = "% of " + ("all rows in each group" if basis == "group" else f"matches per {by[0]}")
    lines, label = [], " | ".join(by)
    if len(by) == 1:
        mix = f" | share of these {r['n']:,}" if spec["where"] else ""
        yield f"{label}: rows{mix}" + (" | rate in the group" if basis == "group" else "")
        for (k,), n, of in groups:
            mix = f" | {share(n, r['n'])}" if spec["where"] else ""
            rate = f" | {share(n, of)} of {of:,}" if basis == "group" else ""
            lines.append(f"{name(k)} {n:,}{mix}{rate}")
    elif len(by) == 2 and len({g[0][1] for g in groups}) <= 8:
        cells = {tuple(k): f"{n:,}/{of:,} {share(n, of)}" for k, n, of in r["groups"]}
        first: Counter[Any] = Counter()
        second: Counter[Any] = Counter()
        for (x, y), n, _ in groups:
            first[x] += n
            second[y] += n
        cols = [y for y, _ in second.most_common()]
        yield " | ".join([by[0], *map(name, cols)]) + f" ({of_what})"
        for x in sorted(first, key=lambda x: _in_order((x,), first[x])):
            lines.append(" | ".join([name(x), *(cells.get((x, y), "–") for y in cols)]))
    else:
        yield f"{label}: {of_what}"
        for key, n, of in groups:
            lines.append(f"{' | '.join(map(name, key))} {n:,}/{of:,} {share(n, of)}")
    yield from lines[:40]
    if len(lines) > 40:
        yield f"… {len(lines) - 40} more groups"
    shown = {g[0][0] for g in groups}
    if none := [name(k) for k in dict.fromkeys(g[0][0] for g in r["groups"]) if k not in shown]:
        yield f"none in {len(none)} more: {', '.join(none[:6])}" + (", …" if len(none) > 6 else "")


def name(value: Any) -> str:
    return BLANK if value is None else str(value)


def _doubts(t: Table, e: Expr, node: dict[str, Any] | None) -> Iterator[str]:
    """Cheap signs that a condition does not mean what was intended."""
    if e[0] in ("eq", "isin") and e[1][0] == "col":
        have = {v for v in t._values(e[1]) if v is not None}
        for wanted in e[2:]:
            if not isinstance(wanted, list) and wanted not in have:
                close = (
                    get_close_matches(str(wanted), map(str, have), 1, 0.5)
                    if len(have) < 5000
                    else []
                )
                yield f"note: no row has {english(e[1])} {say(wanted)}" + (
                    f"; closest is {say(close[0])}" if close else ""
                )
    for part in e[1:]:
        if isinstance(part, list):
            yield from _doubts(t, part, None)

    def blanks(n: dict[str, Any]) -> Iterator[str]:
        if "blank" in n:
            yield f"note: {n['blank']}"
        for p in n.get("parts", []):
            yield from blanks(p)

    if node:
        yield from blanks(node)


def history(t: Table, last: int) -> str:
    lines = []
    end = t._journal.last + 1
    for n in range(max(1, end - last), end):
        s = t._journal.step(n)
        r = s["result"]
        summary = s["page"]["say"]
        if s["do"] == "finding":
            summary = s["spec"]["text"]
        elif s["do"] != "read" and "n" in r:
            summary += f": {r['n']:,}" + (f" of {r['of']:,}" if "of" in r else "")
            if "was" in r:
                summary += f" (+{r['added']:,} −{r['removed']:,})"
        lines.append(f"#{s['n']} [{s['by']}] {' '.join(summary.split())}")
    return "\n".join(lines)


def profile(t: Table) -> str:
    """Handoff, without disclosing the distribution of another coder's labels."""
    t._sync()
    lines = [f"{t._path.name}: {t._size:,} rows. {t._journal.folder.name}/watch.html"]
    authors: defaultdict[str, dict[str, str]] = defaultdict(dict)
    findings = []
    for s in Journal(t._journal.folder).new():
        if s["do"] == "open" and s["spec"].get("title"):
            lines.insert(0, s["spec"]["title"])
        elif s["do"] == "label":
            authors[s["spec"]["name"]].update(dict.fromkeys(s["spec"]["labels"], s["by"]))
        if s["do"] == "finding":
            findings.append(f"#{s['n']} {s['spec']['text']}")
    if t._repeated:
        lines.append(f"note: {t._repeated} repeated ids, disambiguated with suffixes")
    for col, column in t._columns.items():
        if column.rule:
            lines.append(f"{col} [rule]: {english(column.rule)}")
            continue
        have = [v for v in column.values if v is not None]
        if column.origin == "supplied":
            by = {
                authors[col][k] for k, v in zip(t._ids, column.values, strict=True) if v is not None
            }
            who = " by " + ", ".join(sorted(by)) if by else ""
            lines.append(f"{col}: {rows_word(len(have))} labelled{who}")
            lines.extend(f"  {v} = {meaning}" for v, meaning in t._means[col].items())
            continue
        # Describe source fields without quoting unrelated free text or IDs into the chat.
        blank = f", {t._size - len(have):,} blank" if len(have) < t._size else ""
        if col == t._text:
            about = "main text"
            if have:
                median = statistics.median(len(str(v).split()) for v in have)
                about += f", median {median:g} words"
        elif have and col != "id" and isinstance(have[0], (int, float)):
            about = f"{min(have)} to {max(have)}"
        else:
            n = len(set(have))
            kind = "ID" if col == "id" else "text value"
            about = f"{n:,} distinct {kind}" + ("s" if n != 1 else "")
        lines.append(f"{col}: {about}{blank}")
    return "\n".join(lines + findings)
