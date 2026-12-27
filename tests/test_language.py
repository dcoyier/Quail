"""Exercise the public language and recover expressions from the words a reader sees."""

import csv
import json
import random
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

import quail
from quail.expr import english, outline


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "sample.csv"
    path.write_text(
        "id,text,year,count,first name,amount,code\n"
        'a,"Tax, ""CAFÉ""\nand car\tlots",1999,007,Åsa,1.25,007\n'
        'a,"Anti-tax policy, CAR\nlot, don\'t",2001,7,Lee,-1,7\n'
        "a~2,taxation and don’t,2011,4,Åsa,0,4\n"
        "4,stax biotax déjà,2012,bad,,,1\n"
        "5,,,,Lee,8,\n"
    )
    return quail.open(path)


def test_csv_and_selection(sample):
    d = sample
    assert d.values("count") == ["007", "7", "4", "bad", None]
    assert d.values("code") == ["007", "7", "4", "1", None]
    assert d.values("amount") == [1.25, -1, 0, None, 8]
    assert d.values(d.year.step(10)) == [1990, 2000, 2010, 2010, None]
    assert d.values(d.amount.step(2)) == [0, -2, 0, None, 8]
    with d._path.open() as f:
        text = [r["text"].lower() for r in csv.DictReader(f)]
    for term, regex in [("*tax*", r"\w*tax\w*"), ("car lot*", r"car\s+lot\w*"), ("tax", "tax")]:
        hits = [len(re.findall(r"\b" + regex + r"\b", t)) if t else None for t in text]
        assert d.values(d.text.hits(term)) == hits
        assert d.values(d.text.has(term)) == list(map(bool, hits))
    assert d[d.text.has("café", "car lot*")].values("year") == [1999, 2001]
    assert d[d.text.has("don’t")].values("year") == [2001, 2011]
    assert d[~d.text.has("tax*")].values("year") == [2012, None]
    assert d[d.year != 2001].count().n == 4
    assert d[d["first name"] == "Åsa"].count().n == 2
    assert d.read(["a", "a~3", "a~2"]).ids == ["a", "a~3", "a~2"]
    assert "d['count']" in repr(d["count"])
    scoped = d[d.year >= 2000][d.text.has("tax*")]
    decades = scoped.count(d.year.step(10))
    assert dict(decades) == {2000: (1, 1), 2010: (1, 2)}
    assert decades[2010].share == 0.5
    assert d.describe("amount", by="first name")["Lee"].mean == 3.5
    assert scoped[d.year > 2005].count().step["result"]["of"] == 2
    assert d[d.year < 0][d.text.has("tax")].count().step["result"]["of"] == 0


def test_live_rules_and_reopen(sample):
    d = sample
    d.base = d.text.has("café")
    d.both = d.base & (d.year < 2010)
    d.topic = {"first": d.both, "other": d.text.has("tax*")}
    assert d.values("topic") == ["first", "other", "other", None, None]
    d.base = d.base | d.text.has("car lot")
    assert d.values("topic") == ["first", "first", "other", None, None]
    assert d._columns["base"].rule == ["has", ["col", "text"], "café", "car lot"]
    with pytest.raises(quail.QuailError, match=r"base -> both -> base"):
        d.base = d.both
    d.label("vote", {"a": "yes"})
    d.yes = d.vote == "yes"
    assert d[d.yes].count().n == 1
    d.label("vote", {"a~2": "yes"})
    script = """
import sys, quail
d = quail.open(sys.argv[1])
assert d[d.both].count().n == d[d.yes].count().n == 2
assert d.values('topic')[:3] == ['first', 'first', 'other']
d.base = d.text.has("taxation")
"""
    subprocess.run([sys.executable, "-c", script, d._path], check=True)
    assert d[d.both].count().n == 0
    view = d[d.text.has("tax")]
    assert view.read(1).ids != view.read(1).ids
    assert len(set(view.read(10).ids)) == 2


def test_sotu(tmp_path):
    src = Path(__file__).resolve().parents[2] / "bench/data/sotu.csv"
    if not src.exists():
        pytest.skip("Local benchmark CSV unavailable")
    with src.open() as f:
        rows = list(csv.DictReader(f))
    d = quail.open(shutil.copy(src, tmp_path))
    assert len(set(d._ids)) == len(rows)
    assert d.read(["23087", "23087~2"]).ids == ["23087", "23087~2"]
    with pytest.raises(quail.QuailError, match="Write 23087"):
        d[d.id == "23087"]
    scope = [r for r in rows if int(r["year"]) >= 2000]
    base = Counter(r["speaker"] for r in scope)
    hits = Counter(r["speaker"] for r in scope if re.search(r"\btax\w*\b", r["text"], re.I))
    actual = d[d.year >= 2000][d.text.has("tax*")].count(by="speaker")
    assert dict(actual) == {k: (hits[k], n) for k, n in base.items()}
    assert d[~(d.majortopic == 1)].count().n == sum(r["majortopic"] != "1" for r in rows)


def test_errors(sample):
    for expr, fix in [
        ("1990 < d.year < 2000", "&"),
        ("d.text and d.year", "&"),
        ("'x' in d.text", ".has"),
        ("d.year in [1, 2]", ".isin"),
        ("d[d.year == '2001']", "Write 2001"),
        ("d.text == True", "~condition"),
        ("d.text.has(['a'])", "*terms"),
        ("d.text.has('x|y')", ".matches"),
        ("d.yer", "year"),
        ("d.year // 10", ".step"),
        ("d.year % 10", ".step"),
        ("d.count(d.count)", "['count']"),
        ("d.text.str", ".has"),
        ("d.groupby", ".count"),
        ("d[d.year > 0].text", ".describe"),
        ("list(d[d.year > 0])", ".values"),
        ("d.label('kind', 7, 'x', quote='a')", "d.label("),
        ("d.year.step(0)", "positive"),
    ]:
        with pytest.raises(quail.QuailError) as err:
            eval(expr, {"d": sample})
        assert fix in str(err.value) and "\n" not in str(err.value)


# Hide quoted text and bracketed subexpressions first. The parser never sees expr metadata.
def parse(text):
    refs = {}

    def save(value):
        key = f"@{len(refs)}"
        refs[key] = value
        return key

    def literal(m):
        s = m[0]
        x = json.loads('"' + s[1:-1].replace("\\" + s[-1], s[-1]) + '"')
        return save(["col", x] if s.startswith("‘") else x)

    def atom(s):
        if s.startswith("@"):
            return refs[s]
        return ["col", s] if s.isidentifier() else json.loads(s)

    def clause(s):
        if s.endswith("; otherwise blank"):
            cases = s.split("; otherwise ")[:-1]
            return ["pick", *(clause(p) for case in cases for p in case.split(" if "))]
        if s.startswith("this is not true: "):
            return ["not", atom(s.split(": ")[1])]
        if s.startswith(("all of:", "at least one of:", "none of:", "at least one is not true:")):
            head, rest = s.split(": ", 1)
            op = "and" if head in ("all of", "at least one is not true") else "or"
            value = [op, *map(clause, rest.split("; "))]
            return ["not", value] if head in ("none of", "at least one is not true") else value
        if s.startswith("the number of times "):
            return ["hits", *clause(s.removeprefix("the number of times "))[1:]]
        if s.startswith("the number of words in "):
            return ["words", atom(s.split()[-1])]
        if s.startswith("the first match of the pattern "):
            return ["find", atom(s.split()[-1]), atom(s.split()[-3])]
        key, _, tail = s.partition(" ")
        x = atom(key.removesuffix(","))
        if tail in ("", "is true"):
            return x
        if tail.startswith("is not "):
            return ["not", clause(s.replace("is not ", "is ", 1))]
        if tail == "is blank":
            return ["blank", x]
        if tail.startswith("is one of: "):
            return ["isin", x, *map(atom, tail.split(": ")[1].split(", "))]
        if tail.startswith("trimmed"):
            return ["lower", x]
        if tail.startswith("rounded"):
            return ["step", x, int(tail.split()[-1])]
        if tail.startswith(("has ", "does not have ")):
            terms = []
            for part in tail.split(": ")[-1].split("; "):
                term = atom(part.split()[-1])
                if "ending with" in part or "containing" in part:
                    term = "*" + term
                if "starting with" in part or "containing" in part:
                    term += "*"
                terms.append(term)
            value = ["has", x, *terms]
            return ["not", value] if tail.startswith(("does not", "has none")) else value
        if tail.startswith(("matches ", "does not match ")):
            value = ["matches", x, atom(tail.split()[-1])]
            return ["not", value] if tail.startswith("does not") else value
        operator, _, rhs = tail.rpartition(" ")
        ops = {
            "is": "eq",
            "is at least": "ge",
            "is at most": "le",
            "is more than": "gt",
            "is less than": "lt",
            "plus": "add",
            "minus": "sub",
            "times": "mul",
            "divided by": "div",
        }
        return [ops[operator], x, atom(rhs)]

    text = re.sub(r"“(?:\\.|[^\\”])*”|‘(?:\\.|[^\\’])*’", literal, text)
    text = re.sub(r" \((?:space at [a-z ]+|any case|\* is any further letters)\)", "", text)
    while "(" in text:
        text, n = re.subn(r"\(([^()]*)\)", lambda m: save(clause(m[1])), text)
        assert n, text
    return clause(text)


def parse_outline(node):
    head = node["say"]
    if not node["parts"]:
        return parse(head)
    parts = list(map(parse_outline, node["parts"]))
    if head == "this is not true":
        return ["not", *parts]
    op = "and" if head in ("all of these are true", "at least one of these is not true") else "or"
    value = [op, *parts]
    return ["not", value] if "not" in head or "none" in head else value


def test_english_is_reversible():
    rng = random.Random(4)
    choice = rng.choice
    literals = [
        "text",
        "matches",
        "true",
        "false",
        "a\u2028b",
        "blank",
        "5",
        "a’\nb",
        r"c\”",
        "x) if (; otherwise blank",
        " x\t y ",
        "élève",
        "a” or “b",
        "car  lot*",
        "*car",
        "c*r",
        "*car*",
        "tax*",
    ]

    def tree(depth, condition):
        if not depth or rng.random() < 0.15:
            return ["col", choice(literals)]

        def child(cond=False):
            return tree(depth - 1, cond)

        if condition:
            op = choice("and or not has matches eq lt gt ge le isin blank".split())
            if op in ("and", "or", "not"):
                return [op, child(True)] if op == "not" else [op, child(True), child(True)]
            if op in ("has", "isin"):
                return [op, child(), *rng.sample(literals, rng.randint(1, 3))]
            if op == "blank":
                return [op, child()]
            if op == "matches":
                return [op, child(), choice(literals)]
            return [
                op,
                child(choice([True, False])),
                choice([child(True), choice(literals), 5, -2.5]),
            ]
        op = choice("hits lower words find step add sub mul div pick".split())
        if op == "pick":
            return [op, choice(literals), child(True), choice(literals), child(True)]
        if op in ("lower", "words"):
            return [op, child()]
        rhs = choice(literals) if op in ("find", "hits") else 10 if op == "step" else child()
        return [op, child(), rhs]

    for _ in range(5000):
        e = tree(4, True)
        assert parse(english(e)) == e
        assert parse_outline(outline(e)) == e
