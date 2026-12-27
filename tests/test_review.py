"""Mistakes found by reviewers trying to mislead a researcher. Each was real once."""

from pathlib import Path
from typing import Any

import pytest

import quail


def study(folder: Path, text: str) -> Any:
    path = folder / "notes.csv"
    path.write_text(text, encoding="utf-8")
    return quail.open(path)


def test_a_changed_file_never_inherits_labels(tmp_path: Path) -> None:
    study(tmp_path, "text\nfirst\nsecond\n").label("tone", {1: "warm"})
    with pytest.raises(quail.QuailError, match="changed"):
        study(tmp_path, "text\nsecond\nfirst\n")


def test_exported_ids_return_to_the_same_rows(tmp_path: Path) -> None:
    d = study(tmp_path, "id,text,year\n7,a,2017\n7,b,2018\n")
    d.label("when", dict(d.values("id", "year")))
    assert d.values("text", "when") == [("a", 2017), ("b", 2018)]


def test_generated_ids_return_to_the_same_rows(tmp_path: Path) -> None:
    d = study(tmp_path, "text,year\na,2017\nb,2018\n")
    d.label("when", dict(d.values("id", "year")))
    assert d.read([1, 2]).ids == d.values("id") == ["1", "2"]
    assert d.values("text", "when") == [("a", 2017), ("b", 2018)]


def test_missing_markers_do_not_turn_a_year_into_text(tmp_path: Path) -> None:
    d = study(tmp_path, "id,text,year,era\na,x,2020,c. 1950\nb,y,NA,1960\nc,z,2021,1970\n")
    assert d[d.year >= 2020].count().n == 2
    with pytest.raises(quail.QuailError, match="holds text, such as 'c. 1950'"):
        d[d.era > 1955]


def test_a_column_called_text_is_the_text(tmp_path: Path) -> None:
    d = study(tmp_path, "id,text,dept\na,yes,engineering\nb,no,accounting\n")
    assert "a | yes" in str(d.read(["a"]))
    d.label("said", {"a": ("agreed", "yes")})


def test_a_group_with_no_matches_keeps_the_rates(tmp_path: Path) -> None:
    d = study(tmp_path, "id,text,year,dept\n1,tree,2020,A\n2,tree,2020,B\n3,rock,2020,C\n")
    r = d[d.text.has("tree")].count(by=["year", "dept"])
    assert [n / of for _, (n, of) in r.items()] == [1, 1, 0]


def test_a_rule_keeps_its_kind_while_others_rely_on_it(tmp_path: Path) -> None:
    d = study(tmp_path, "id,text\n1,tree\n2,rock\n")
    d.hit = d.text.has("tree")
    d.other = ~d.hit
    with pytest.raises(quail.QuailError, match="another kind"):
        d.hit = {"x": d.text.has("tree")}


def test_years_in_a_finding_are_looked_up_too(tmp_path: Path) -> None:
    d = study(tmp_path, "id,text,year\n1,tree,1994\n2,rock,2001\n")
    r = d[d.text.has("tree")].count(by="year")
    n = r.step["n"]
    d.finding(f"Trees appeared once, in 1994 and 1971 [#{n}]")
    assert d.step(n + 1).step["result"]["loose"] == ["1971"]
