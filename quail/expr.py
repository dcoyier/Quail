"""JSON expression trees. OPS pairs each computation with its English and Python renderings.
Blanks fail comparisons. Negation always includes every row that failed the original test.
"""

from __future__ import annotations

import json
import keyword
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any


class QuailError(Exception):
    """An expected mistake, with the way out in the message."""


HABITS = {
    name: f"Use {example}"
    for names, example in {
        "contains str match": '.has("word*") or .matches(r"...")',
        "groupby group_by by value_counts crosstab share pivot_table": (
            "d[condition].count(by=d.year.step(10))"
        ),
        "sample head show get": '.read(8) or .read(["id"])',
        "mean median average": ".describe(d.text.words())",
        "filter where query loc": "d[condition]",
        "save tag annotate": 'd.name = condition or d.label("name", {id: value})',
        "to_list tolist iterrows id": '.values("id", "year") or .read(8)',
        "bin bins bucket every decade decades floor round": "d.year.step(10) for decades",
    }.items()
    for name in names.split()
}


class Phrase(str):
    """Text that is already rendered. Its repr is itself, so literals and phrases mix."""

    __repr__ = str.__str__


def say(value: Any, quotes: str = "“”") -> str:
    """A literal in English. Rendered phrases pass through."""
    if isinstance(value, Phrase):
        return value
    if isinstance(value, (int, float)):
        return str(value).lower()
    text = json.dumps(value, ensure_ascii=False)[1:-1].replace(quotes[1], "\\" + quotes[1])
    text = text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    edge = " and ".join(side for side, c in [("start", text[:1]), ("end", text[-1:])] if c == " ")
    return quotes[0] + text + quotes[1] + (f" (space at {edge})" if edge else "")


def term(text: str) -> str:
    phrase = len(text.split()) > 1
    unit = "phrase" if phrase else "word"
    if "*" not in text:
        return f"the {unit} {say(text)}"
    if phrase or "*" in text.removeprefix("*").removesuffix("*"):
        return f"the {unit} {say(text)}"
    where = "starting with"
    if text.startswith("*"):
        where = "containing" if text.endswith("*") else "ending with"
    return f"a word {where} {say(text.strip('*'))}"


def mention(x: str, terms: tuple[str, ...], negative: bool = False) -> str:
    said = [term(t) for t in terms]
    note = " (* is any further letters)" if any("*" in t for t in said) else ""
    if len(said) == 1:
        return f"{x} {'does not have' if negative else 'has'} {said[0]}{note}"
    which = "none" if negative else "at least one"
    return f"{x} has {which} of: {'; '.join(said)}{note}"


@lru_cache(256)
def words(*terms: str) -> re.Pattern[str]:
    """Whole words or adjacent phrases, any case. A star stands for zero or more word characters."""
    parts = []
    for item in terms:
        pieces = [
            re.escape(p).replace(r"\*", r"\w*").replace("'", "['’]")
            for p in item.replace("’", "'").split()
        ]
        parts.append(r"\s+".join(pieces))
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE)


@lru_cache(256)
def pattern(source: str) -> re.Pattern[str]:
    try:
        return re.compile(source, re.IGNORECASE)
    except re.error as error:
        raise QuailError(f"Not a valid pattern: {source!r} ({error})") from None


@dataclass(frozen=True)
class Op:
    run: Callable[..., Any]
    english: Callable[..., str]
    opposite: Callable[..., str] | None  # None for operations that give a value, not a condition
    code: Callable[..., str]


def _both(test: Callable[[Any, Any], Any], otherwise: Any) -> Callable[[Any, Any], Any]:
    """Apply only to two present values of the same kind."""

    def run(a: Any, b: Any) -> Any:
        if a is None or b is None or isinstance(a, str) != isinstance(b, str):
            return otherwise
        try:
            return test(a, b)
        except (ZeroDivisionError, TypeError):
            return otherwise

    return run


def _comparison(sign: str, test: Callable[[Any, Any], bool], tail: str) -> Op:
    return Op(
        _both(test, False),
        lambda a, b: f"{a} is {tail.format(say(b))}",
        lambda a, b: f"{a} is not {tail.format(say(b))}",
        lambda a, b: f"({a!r} {sign} {b!r})",
    )


def _arithmetic(sign: str, test: Callable[[Any, Any], Any], word: str) -> Op:
    return Op(
        _both(test, None),
        lambda a, b: f"{say(a)} {word} {say(b)}",
        None,
        lambda a, b: f"({a!r} {sign} {b!r})",
    )


def _call(name: str) -> Callable[..., str]:
    return lambda x, *rest: f"{x!r}.{name}({', '.join(map(repr, rest))})"


def _value(name: str, run: Callable[..., Any], render: Callable[..., str]) -> Op:
    return Op(lambda x, *a: None if x is None else run(x, *a), render, None, _call(name))


def _first(*pairs: Any) -> Any:
    return next((pairs[i - 1] for i in range(1, len(pairs), 2) if pairs[i] is True), None)


OPS: dict[str, Op] = {
    "has": Op(
        lambda x, *t: x is not None and words(*t).search(str(x)) is not None,
        lambda x, *t: mention(x, t),
        lambda x, *t: mention(x, t, True),
        _call("has"),
    ),
    "matches": Op(
        lambda x, p: x is not None and pattern(p).search(str(x)) is not None,
        lambda x, p: f"{x} matches the pattern {say(p)} (any case)",
        lambda x, p: f"{x} does not match the pattern {say(p)} (any case)",
        _call("matches"),
    ),
    "blank": Op(
        lambda x: x is None,
        lambda x: f"{x} is blank",
        lambda x: f"{x} is not blank",
        _call("blank"),
    ),
    "isin": Op(
        lambda x, *v: x is not None and x in v,
        lambda x, *v: f"{x} is one of: {', '.join(map(say, v))}",
        lambda x, *v: f"{x} is not one of: {', '.join(map(say, v))}",
        lambda x, *v: f"{x!r}.isin({list(v)!r})",
    ),
    "eq": _comparison("==", lambda a, b: a == b, "{}"),
    "lt": _comparison("<", lambda a, b: a < b, "less than {}"),
    "le": _comparison("<=", lambda a, b: a <= b, "at most {}"),
    "gt": _comparison(">", lambda a, b: a > b, "more than {}"),
    "ge": _comparison(">=", lambda a, b: a >= b, "at least {}"),
    "hits": _value(
        "hits",
        lambda x, *t: len(words(*t).findall(str(x))),
        lambda x, *t: f"the number of times {mention(x, t)}",
    ),
    "words": _value("words", lambda x: len(str(x).split()), "the number of words in {}".format),
    "find": _value(
        "find",
        lambda x, p: m.group(0) if (m := pattern(p).search(str(x))) else None,
        lambda x, p: f"the first match of the pattern {say(p)} (any case) in {x}",
    ),
    "lower": _value(
        "lower", lambda x: str(x).strip().lower(), "{}, trimmed and in lower case".format
    ),
    "step": _value(
        "step",
        lambda x, size: x // size * size if isinstance(x, (int, float)) else None,
        "{}, rounded down to a multiple of {}".format,
    ),
    "add": _arithmetic("+", lambda a, b: a + b, "plus"),
    "sub": _arithmetic("-", lambda a, b: a - b, "minus"),
    "mul": _arithmetic("*", lambda a, b: a * b, "times"),
    "div": _arithmetic("/", lambda a, b: a / b, "divided by"),
    # Used where a condition sits inside a value. Whole conditions read as an outline instead.
    "and": Op(
        lambda *a: all(x is True for x in a),
        lambda *a: f"all of: {'; '.join(a)}",
        lambda *a: f"at least one is not true: {'; '.join(a)}",
        lambda *a: "(" + " & ".join(map(repr, a)) + ")",
    ),
    "or": Op(
        lambda *a: any(x is True for x in a),
        lambda *a: f"at least one of: {'; '.join(a)}",
        lambda *a: f"none of: {'; '.join(a)}",
        lambda *a: "(" + " | ".join(map(repr, a)) + ")",
    ),
    "not": Op(
        lambda a: a is not True,
        lambda a: f"this is not true: {a}",
        lambda a: f"this is true: {a}",
        lambda a: f"~{a!r}",
    ),
    "pick": Op(
        _first,
        lambda *a: (
            "; otherwise ".join(f"{say(n)} if {c}" for n, c in zip(a[::2], a[1::2], strict=True))
            + "; otherwise blank"
        ),
        None,
        lambda *a: (
            "{" + ", ".join(f"{n!r}: {c!r}" for n, c in zip(a[::2], a[1::2], strict=True)) + "}"
        ),
    ),
}


def english(e: list[Any]) -> Phrase:
    """An expression in words, on one line."""
    if e[0] == "col":
        name = e[1]
        plain = name.isidentifier() and name not in ("true", "false", "blank")
        return Phrase(name if plain else say(name, "‘’"))
    if e[0] == "not" and e[1][0] == "col":
        return Phrase(f"{english(e[1])} is not true")
    negative = e[0] == "not" and e[1][0] != "not"
    node = e[1] if negative else e
    op = OPS[node[0]]
    render = op.opposite if negative else op.english
    assert render

    def operand(part: list[Any]) -> Phrase:
        if part[0] != "col":
            return Phrase(f"({english(part)})")
        suffix = " is true" if node[0] in ("and", "or", "pick") else ""
        return Phrase(english(part) + suffix)

    return Phrase(render(*_parts(node, operand)))


def code(e: list[Any]) -> Phrase:
    """An expression as the Python that builds it."""
    op, *args = e
    if op == "col":
        from quail.table import Table

        name = args[0]
        plain = name.isidentifier() and not keyword.iskeyword(name) and not hasattr(Table, name)
        return Phrase(f"d.{name}" if plain else f"d[{name!r}]")
    return Phrase(OPS[op].code(*_parts(e, code)))


def _parts(e: list[Any], render: Callable[[list[Any]], Phrase]) -> list[Any]:
    return [render(a) if isinstance(a, list) else a for a in e[1:]]


HEADS = {
    ("and", False): "all of these are true",
    ("or", False): "at least one of these is true",
    ("and", True): "at least one of these is not true",
    ("or", True): "none of these is true",
}


def outline(e: list[Any]) -> dict[str, Any]:
    """A condition as nested parts: {"say", "expr", "parts"}. Brackets become indentation."""
    negated = e[0] == "not"
    inner = e[1] if negated else e
    if inner[0] in ("and", "or"):
        text, parts = HEADS[inner[0], negated], inner[1:]
    elif negated and inner[0] == "not":
        text, parts = "this is not true", [inner]
    else:
        text, parts = english(e) + (" is true" if e[0] == "col" else ""), []
    return {"say": text, "expr": e, "parts": [outline(p) for p in parts]}


def walk(e: list[Any]) -> Iterator[list[Any]]:
    yield e
    for part in e[1:]:
        if isinstance(part, list):
            yield from walk(part)


def columns(e: list[Any]) -> Iterator[str]:
    return (part[1] for part in walk(e) if part[0] == "col")


def is_condition(e: list[Any]) -> bool:
    return e[0] == "col" or OPS[e[0]].opposite is not None


def join(op: str, *parts: list[Any]) -> list[Any]:
    """Canonicalize before storing, so the outline preserves the exact stored tree."""
    if op == "or" and all(p[0] == "has" and p[1] == parts[0][1] for p in parts):
        return ["has", parts[0][1], *(term for p in parts for term in p[2:])]
    return [op, *(x for p in parts for x in (p[1:] if p[0] == op else [p]))]


def _binary(op: str) -> Callable[[Expression, Any], Expression]:
    return lambda self, other: self._make(op, other)


class Expression:
    """What d.year or d.text gives you. Building one computes nothing."""

    __slots__ = ("_e",)

    def __init__(self, e: list[Any]) -> None:
        self._e = e

    def __repr__(self) -> str:
        return code(self._e)

    def __getattr__(self, name: str) -> Any:
        if name in HABITS:
            raise QuailError(HABITS[name])
        raise AttributeError(name)

    def __floordiv__(self, other: Any) -> Expression:
        raise QuailError(HABITS["floor"])

    __mod__ = __floordiv__

    def _make(self, op: str, *args: Any) -> Expression:
        plain: list[Any] = []
        for arg in args:
            if hasattr(arg, "item"):  # a numpy or pandas scalar
                arg = arg.item()
            if isinstance(arg, bool):
                raise QuailError("Use the condition directly for True or ~condition for False")
            if isinstance(arg, Expression):
                plain.append(arg._e)
            elif isinstance(arg, (str, int, float)):
                plain.append(arg)
            else:
                raise QuailError(f"Expected text or a number, not {type(arg).__name__}")
        return Expression([op, self._e, *plain])

    # Conditions
    def has(self, *terms: str) -> Expression:
        """Any of these whole words or phrases, in any case. terror* also finds terrorists."""
        for item in terms:
            if isinstance(item, list):
                raise QuailError('Unpack the list with .has(*terms) or use .has("tax", "taxes")')
            if isinstance(item, str) and re.search(r"\\|\||\[|\?|\.[*+]|^\^|\$$|\{\d", item):
                raise QuailError(f"Use .matches({item!r}) for regex or .has('a', 'b*') for words")
        if not terms or not all(isinstance(t, str) and re.search(r"\w", t) for t in terms):
            raise QuailError('Use .has("tax*", "health care") for words or .matches(r"...")')
        return self._make("has", *terms)

    def matches(self, regular_expression: str) -> Expression:
        pattern(regular_expression)
        return self._make("matches", regular_expression)

    def isin(self, values: Any) -> Expression:
        values = [values] if isinstance(values, (str, int, float)) else list(values)
        if not values:
            raise QuailError(".isin() needs at least one value")
        return self == values[0] if len(values) == 1 else self._make("isin", *values)

    def blank(self) -> Expression:
        return self._make("blank")

    def __eq__(self, other: object) -> Expression:  # type: ignore[override]
        return self.blank() if other is None else self._make("eq", other)

    def __ne__(self, other: object) -> Expression:  # type: ignore[override]
        return ~(self == other)

    __lt__ = _binary("lt")
    __le__ = _binary("le")
    __gt__ = _binary("gt")
    __ge__ = _binary("ge")

    def _join(self, op: str, other: Any) -> Expression:
        if not isinstance(other, Expression) or not (
            is_condition(self._e) and is_condition(other._e)
        ):
            raise QuailError(
                "& and | join conditions. Bracket comparisons: (d.year > 2000) & d.text.has(...)"
            )
        return Expression(join(op, self._e, other._e))

    def __and__(self, other: Any) -> Expression:
        return self._join("and", other)

    def __or__(self, other: Any) -> Expression:
        return self._join("or", other)

    __rand__ = __and__
    __ror__ = __or__

    def __invert__(self) -> Expression:
        if not is_condition(self._e):
            raise QuailError("~ reverses a condition, not a value")
        return Expression(["not", self._e])

    def __bool__(self) -> bool:
        raise QuailError(
            "Use (d.year > 0) & (d.year < 10) for chains, & | ~ for and/or/not, .isin([...]) for in"
        )

    def __hash__(self) -> int:
        raise QuailError("Use .isin([...]) to test membership")

    def __iter__(self) -> Iterator[Any]:
        raise QuailError('Use d.text.has("word"), d.year.isin([...]) or d.values("year")')

    # Values
    def hits(self, *terms: str) -> Expression:
        """How many times these words or phrases occur."""
        self.has(*terms)
        return self._make("hits", *terms)

    def words(self) -> Expression:
        return self._make("words")

    def find(self, regular_expression: str) -> Expression:
        pattern(regular_expression)
        return self._make("find", regular_expression)

    def lower(self) -> Expression:
        return self._make("lower")

    def step(self, size: int) -> Expression:
        """Round down: d.year.step(10) gives decades."""
        if type(size) is not int or size <= 0:
            raise QuailError("Use a positive integer for step size, as in d.year.step(10)")
        return self._make("step", size)

    __add__ = _binary("add")
    __sub__ = _binary("sub")
    __mul__ = _binary("mul")
    __truediv__ = _binary("div")
