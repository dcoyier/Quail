"""The recorded evidence, agent brief and fresh-process replay must tell the same story."""

import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import quail
from quail.journal import Journal
from quail.steps import history, passage


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "notes.csv"
    path.write_text(
        "id,text,year,party,topic\n"
        "a,Climate climate change,2024,A,yes\n"
        "b,Climate policy,2024,B,\n"
        "c,Bioclimate research,2024,A,no\n"
        "d,New taxes,2020,A,yes\n"
        "e,Tax relief,2020,A,\n"
        "f,Climate,2024,A,no\n"
    )
    return path


def verify(path: Path, ok: bool = True) -> str:
    p = subprocess.run(
        [sys.executable, "-m", "quail", "verify", str(path)],
        text=True,
        capture_output=True,
    )
    assert (p.returncode == 0) == ok, p.stdout + p.stderr
    assert "Traceback" not in p.stderr
    return p.stdout + p.stderr


def test_evidence(source: Path) -> None:
    d = quail.open(source)
    c = d.text.has("clim*") & (d.party == "A")
    r = d[c].count()
    p = r.step["page"]
    assert p["where"]["n"] == r.n == 2
    assert [(x["n"], x["left"]) for x in p["where"]["parts"]] == [(3, 3), (5, 2)]
    assert p["found"] == [["climate", 3]]
    assert "uses:" in str(r) and "uses:" not in str(d[c].count())
    assert [(x["fails"], x["n"], x["passage"]["id"]) for x in p["near"]] == [
        (0, 3, "c"),
        (1, 1, "b"),
    ]
    assert d[c & d.text.has("climate")].count().step["page"]["found"] == [["climate", 3]]
    empty = d[d.year < 1900][c].count().step["page"]
    assert empty["where"]["n"] == 0 and not empty["near"] and not empty["passages"]
    assert not d[d.party.has("A")].count().step["page"]["found"]
    r = d[(d.topic != "yes") & (d.topic != "no")].count()
    assert str(r).count("2 rows have no topic") == 1
    assert "this line is false" in str(d[~((d.topic == "yes") | (d.year < 2000))].count())
    d.kind = {"one": d.year == 2024}
    assert "2 rows have no kind" in str(d[d.kind != "one"].count())
    assert "0 differ" in verify(source)


def test_hostile_text(source: Path) -> None:
    text = '“yes”\nnext </script>\u2028"a"'
    with source.open("w", newline="") as f:
        csv.writer(f).writerows(
            [("id", "text"), ("a", text), ("b", "y" * 150000 + "abcde"), ("c", "")]
        )
    d = quail.open(source)
    d.label("tone", {"a": ("ok", '"yes" next')})
    assert "".join(d.read(["a"]).step["page"]["passages"][0]["text"]) == text
    assert d[d.text.matches("x*")].count().n == 2
    assert d[d.text.matches("x*")].count().step["page"]["found"] == [
        ["(empty match)", len(text) + 150006],
        ["x", 1],
    ]
    marks = [re.compile("abc"), re.compile("bcde")]
    p = passage(d, 1, marks)
    assert "".join(p["text"][1::2]) == "abcde"
    assert len("".join(p["text"])) < 610
    assert len(passage(d, 1, [re.compile(".+")])["text"][1]) == 600
    assert passage(d, 2, [re.compile("blank")])["text"] == ["(blank)"]
    raw = d._journal.path.read_text()
    assert "</script>" not in raw and "\u2028" not in raw
    assert (
        list(Journal(d._journal.folder).new())[1]["page"]["passages"][0]["text"][1] == "“yes”\nnext"
    )
    verify(source)


def test_denominators_and_findings(source: Path) -> None:
    d = quail.open(source)
    c = d.text.has("clim*")
    one = d[c].count(by="party")
    assert "A 2 | 66.7% | 40.0% of 5" in str(one)
    assert "share of" not in str(d.count(by="party"))
    two = d[c].count(by=["year", "party"])
    assert "2024 | 2/3 66.7% | 1/1 100.0%\nnone in 1 more: 2020" in str(two)
    assert two.step["result"]["share_of"] == "group"
    labeled = d[~d.topic.blank()]
    share = labeled.count(by=["party", "topic"])
    assert share.step["result"]["share_of"] == "first"
    assert share["A", "yes"] == (2, 4)
    only = labeled.count(by="topic")
    assert only.step["result"]["share_of"] == "all" and "rate in" not in str(only)
    d.finding("4 hits, 66.7% of matches, 40% within A, not 4% [#2]")
    assert d.step(d._journal.last).step["result"]["loose"] == ["4%"]
    verify(source)


def test_handoff(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUAIL_AGENT", "coder-a")
    a = quail.open(source)
    a.green = a.text.has("climate")
    a.read(["a", "b"])
    a.label("tone_a", {"a": "secret", "b": "secret", "c": "neutral"})
    monkeypatch.setenv("QUAIL_AGENT", "coder-b")
    b = quail.open(source)
    assert "3 rows labelled by coder-a" in str(b)
    assert "secret" not in str(b) and "climate" in str(b)
    b.label("tone_b", {"a": "secret", "b": "neutral"})
    assert b.step(5).step["result"]["unseen"] == ["a", "b"]
    assert "2 shown before" in str(a.read(6))
    assert "shown before" not in str(b.read(6))
    r = b.agree("tone_a", "tone_b")
    assert "tone_a | tone_b" in str(r) and "1 omitted" in str(r)
    assert "50.0%" in str(r)
    b.finding("50% agreement [#8]")
    assert b.step(9).step["result"]["loose"] == [] and "#9 50% agreement" in str(a)
    assert "#9 [coder-b] 50% agreement" in history(b, 2)
    assert b.agree("tone_b", "tone_b").n == 2
    b.label("third", {"d": "x"})
    assert b.agree("third", "tone_b").n == 0
    b.green = b.text.has("tax*")
    assert a[a.green].count().n == 2
    verify(source)


def test_replay_and_recovery(source: Path) -> None:
    d = quail.open(source)
    r = d[d.text.has("tax*")].count()
    log = d._journal.path
    with log.open("ab") as stream:
        stream.write(b"quail(" + b"x" * 100000)
    assert "incomplete" in verify(source, False)
    d.read(2)
    original = log.read_text()
    verify(source)
    for old, new in [
        ('n":2,"of":6', 'n":3,"of":6'),
        (r.step["result"]["rows"], "wrong"),
        ("Count rows", "Invented"),
    ]:
        assert old in original
        log.write_text(original.replace(old, new, 1))
        assert "differs" in verify(source, False)
    lines = original.splitlines()
    step = json.loads(lines[-1][6:-2])
    step["spec"]["rows"].reverse()
    lines[-1] = f"quail({json.dumps(step)});"
    log.write_text("\n".join(lines) + "\n")
    assert "differs" in verify(source, False)
    log.write_text(original)
    source.write_text(source.read_text().replace("relief", "credit"))
    assert "changed" in verify(source, False)


@pytest.mark.skipif(os.name == "nt", reason="Journal uses POSIX writer locks")
def test_writers(source: Path) -> None:
    d = quail.open(source)
    watcher = Journal(d._journal.folder)
    assert len(list(watcher.new())) == 1
    cmd = [
        sys.executable,
        "-c",
        "import quail,sys; d=quail.open(sys.argv[1]); d.read(2); "
        "[d.count(by='year') for _ in range(8)]",
        str(source),
    ]
    writers = [subprocess.Popen(cmd) for _ in range(3)]
    assert [p.wait(timeout=20) for p in writers] == [0, 0, 0]
    steps = list(watcher.new())
    assert [s["n"] for s in steps] == list(range(2, 29))
    assert len({i for s in steps for i in s["result"].get("ids", [])}) == 6
    assert not list(watcher.new())
    verify(source)


def test_word_shares(source: Path) -> None:
    with source.open("w", newline="") as f:
        csv.writer(f).writerows(
            [
                ("id", "text", "party"),
                ("a", "Climate’s climate", "A"),
                ("b", "pro-climate", "A"),
                ("c", "Climate's", "A"),
                ("d", "taxes", "B"),
                ("e", "taxes", "B"),
                ("f", "taxes", "B"),
            ]
        )
    d = quail.open(source)
    terms = d[d.party == "A"].terms(1)
    assert terms.step["result"]["words"] == [["climate", 3, 0]]
    assert "climate 100.0%/0.0%" in str(terms)
    assert "No comparison" in str(d.terms())
    assert "mean, median" in str(d.describe(d.text.words()))
    d.finding("100% versus 0% [#2]")
    assert not d.step(5).step["result"]["loose"]
    verify(source)


def test_group_denominators_do_not_depend_on_naming(source: Path) -> None:
    d = quail.open(source)
    d.team = d.party.lower()
    d.climate = d.text.has("clim*")
    d.just_a = d.party == "A"
    inline = d[d.text.has("clim*")].count(by=d.party.lower())
    saved = d[d.climate].count(by="team")
    assert saved.step["result"] == inline.step["result"]
    assert saved["a"] == (2, 5)
    assert (
        d[d.just_a].count(by="party").step["result"]
        == d[d.party == "A"].count(by="party").step["result"]
    )
    assert d[(d.party == "A") & ~d.text.blank()].count(by="party")["B"] == (0, 1)
    verify(source)


def test_rule_changes_and_membership(source: Path) -> None:
    d = quail.open(source)
    d.tax = d.text.has("tax*")
    d.tax = d.text.has("climate")
    record = list(Journal(d._journal.folder).new())[-1]
    moved = record["page"]["passages"]
    assert {p["id"] for p in moved if p["moved"] == "out"} == {"d", "e"}
    assert len([p for p in moved if p["moved"] == "in"]) == 2
    d.label("side", {"a": "yes", "b": "no"})
    before = d.count(by="side").step["result"]
    d.label("side", {"a": "no", "b": "yes"})
    after = d.count(by="side").step["result"]
    assert before["groups"] == after["groups"] and before["rows"] != after["rows"]
    verify(source)


def test_labels_are_shares_even_when_some_rows_have_none(source: Path) -> None:
    d = quail.open(source)
    d.label("tone", {"a": "calm", "b": "cross"}, means={"calm": "measured wording"})
    assert d.step(d._journal.last).step["result"]["undefined"] == ["cross"]
    table = d[d.text.has("clim*")].count(by=["party", "tone"])
    assert table.step["result"]["share_of"] == "first"
    assert all(n == 0 or of >= n for _, (n, of) in table.items())
    verify(source)


def test_reading_in_context(source: Path) -> None:
    d = quail.open(source)
    middle = d.read(["b"], around=1)
    assert middle.ids == ["a", "b", "c"]
    assert "context a |" in str(middle) and "context b |" not in str(middle)
    assert "1 of" in str(middle) and "1 either side" in str(middle)
    d[d.text.has("clim*")].read(1, around=2)
    verify(source)


def test_follow_up_on_a_step(source: Path) -> None:
    d = quail.open(source, title="Which party?")
    d.focus = d.text.has("climate")
    old = d[d.focus].count(by="party")
    d.focus = d.text.has("tax*")
    second = quail.open(source)
    second.label("sentiment", {"b": "mixed"}, means={"mixed": "both sides"})
    assert "Which party?" in str(d) and "mixed = both sides" in str(d)
    assert second.step(3).step == old.step
    assert "d[d.focus].count" in str(d.step(3))
    assert d.step(3)["B"] == (1, 1)
    assert d.step(5).step["spec"]["name"] == "sentiment"
    with pytest.raises(quail.QuailError, match="No step"):
        d.step(6)
    assert "5 steps reproduced" in verify(source)


def test_finding_evidence(source: Path) -> None:
    d = quail.open(source)
    d.read(["a", "b"], "year")
    d.read(["c"])
    d.label("topic_a", {"a": ("warming", "climate change"), "b": "unclear"})
    d.finding(
        "One row in 2024 mentions climate change. Another describes research. [#2] [#3] [#4]",
        quotes={"a": "climate change", "c": "Bioclimate research"},
    )
    s = list(Journal(d._journal.folder).new())[-1]
    assert s["result"] == {"loose": [], "sources": {"a": [2, 4], "c": [3]}}
    assert [p["text"][1] for p in s["page"]["passages"]] == [
        "climate change",
        "Bioclimate research",
    ]
    for quotes in ({"a": "Climate policy"}, {"b": "invented"}, {"c": "Bioclimate"}):
        with pytest.raises(quail.QuailError, match="No cited"):
            d.finding("Wrong row, wording or step [#2]", quotes=quotes)
    d.finding("Nobody said “increase” in 2009 [#2]")
    assert d.step(6).step["result"]["loose"] == ["2009"]
    verify(source)


def test_finding_matches_only_the_excerpt_the_agent_saw(source: Path) -> None:
    quote = "But that changed. " + "context " * 100 + "End"
    source.write_text("id,text\na,Yes. " + "x" * 800 + " Yes. " + quote + "\n", encoding="utf-8")
    d = quail.open(source)
    d.read(["a"])
    with pytest.raises(quail.QuailError, match="full=True"):
        d.finding("Outside the preview [#2]", quotes={"a": quote})
    with pytest.raises(quail.QuailError, match="more context"):
        d.finding("Ambiguous [#2]", quotes={"a": "Yes"})
    d.read(["a"], full=True)
    d.finding("A reversal [#2] [#3]", quotes={"a": quote})
    s = list(Journal(d._journal.folder).new())[-1]
    assert s["result"]["sources"] == {"a": [3]}
    assert s["page"]["passages"][0]["text"][1] == quote
    verify(source)


def test_report_includes_only_requested_context(source: Path) -> None:
    source.write_text("text,team,email\nLate bus,A,private@example.org\n")
    d = quail.open(source)
    d.late = d.text.has("late")
    d[d.late].count()
    d.read([1], "team")
    d.label("service", {1: ("late", "Late")})
    d.finding("Someone reported a late bus [#4]", quotes={1: "Late bus"})
    assert "private@example.org" not in d.report().read_text()
    assert "private@example.org" not in d._journal.path.read_text()
    d.read([1], "email")
    assert "private@example.org" in d.report().read_text()


def test_replay_rechecks_all_quotes_and_citations(source: Path) -> None:
    source.write_text("text\n" + "late bus\n" * 61)
    d = quail.open(source)
    d.read([1])
    d.label("issue", {i: ("delay", "late") for i in range(1, 62)})
    d.finding("About route #42 [#2]")
    assert d.step(4).step["spec"]["cites"] == [2]
    log = d._journal.path
    original = log.read_text()
    log.write_text(original.replace('"61":["delay","late"]', '"61":["delay","early"]'))
    assert "exact quote" in verify(source, False)
    log.write_text(original.replace('"cites":[2]', '"cites":[3]'))
    assert "differs" in verify(source, False)


def test_title(source: Path) -> None:
    d = quail.open(source, title="Who's worried?")
    quail.open(source, title="Another")
    quail.open(source)
    (step,) = Journal(d._journal.folder).new()
    assert step["spec"]["title"] == "Who's worried?"
    assert step["page"]["code"] == """d = quail.open('notes.csv', title="Who's worried?")"""
    assert "0 differ" in verify(source)


def test_untitled_study_is_unchanged(source: Path) -> None:
    d = quail.open(source)
    (step,) = Journal(d._journal.folder).new()
    assert set(step["spec"]) == {"file", "hash"}
    assert step["page"]["code"] == "d = quail.open('notes.csv')"
    verify(source)


def test_report_verifies_then_freezes_a_study(source: Path) -> None:
    d = quail.open(source, title="A & B")
    d.read(["b"])
    d.finding("A </script> in a finding 9876 [#2]", quotes={"b": "Climate policy"})
    report = d.report()
    html = report.read_text(encoding="utf-8")
    assert "A &amp; B" in html and "A &lt;/script&gt;" in html
    fallback = html.split('id="snapshot">', 1)[0]
    assert "<mark>Climate policy</mark>" in fallback and "Row b" in fallback
    assert "Unmatched figures · 9876" in fallback
    payload = html.split('id="snapshot">', 1)[1].split("</script>", 1)[0]
    assert json.loads(payload) == list(Journal(report.parent).new())
    d.count()
    assert report.read_text(encoding="utf-8") == html
    log = d._journal.path
    log.write_text(log.read_text().replace("Climate policy", "Altered", 1))
    with pytest.raises(quail.QuailError, match="#2 evidence differs"):
        d.report()
    assert report.read_text(encoding="utf-8") == html


def test_concurrent_first_open(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quail.open(source, title="First")
    # Simulate an opener that saw an empty folder before taking the writer lock.
    monkeypatch.setattr(quail.open, "_sync", lambda self: None)
    late = quail.open(source, title="Second")
    assert late._journal.last == 1
    assert late._journal.step(1)["spec"]["title"] == "First"


@pytest.mark.parametrize("tail", [b"", b"\r"])
def test_complete_last_line_without_newline(source: Path, tail: bytes) -> None:
    d = quail.open(source)
    d.label("tone", {"a": "critical"})
    log = d._journal.path
    log.write_bytes(log.read_bytes()[:-1] + tail)
    a, b = quail.open(source), quail.open(source)
    assert a._journal.step(2)["do"] == "label"
    assert a[a.tone == "critical"].count().n == b[b.tone == "critical"].count().n == 1
    assert a._journal.step(3)["do"] == b._journal.step(4)["do"] == "count"
    assert "4 steps reproduced" in verify(source)


def test_shortened_log(source: Path) -> None:
    d = quail.open(source)
    log = d._journal.path
    first = log.read_bytes()
    d.count()
    log.write_bytes(first)
    with pytest.raises(quail.QuailError, match="shortened"):
        d.count()
    assert log.read_bytes() == first


def test_broken_first_step_cannot_resume(source: Path) -> None:
    d = quail.open(source)
    d.label("tone", {"a": "critical"})
    log = d._journal.path
    original = log.read_bytes()
    for before, after in [
        (b'"do":"open"', b'"do":"opne"'),
        (b'"spec":', b'"spce":'),
        (b'"n":1', b'"n":true'),
    ]:
        log.write_bytes(original.replace(before, after, 1))
        with pytest.raises(quail.QuailError):
            quail.open(source)
        verify(source, False)


def test_choose_response_column_before_quoting(source: Path) -> None:
    source.write_text("id,comment,email\na,Bus late,private@example.org\n")
    with pytest.raises(quail.QuailError, match="text="):
        quail.open(source)
    assert not source.with_suffix(".quail").exists()
    d = quail.open(source, text="comment")
    assert d[d.comment.has("late")].count().n == 1
    assert "Bus late" in str(d.read(["a"]))
    d.label("issue", {"a": ("delay", "Bus late")})
    assert "private@example.org" not in d.report().read_text()
    with pytest.raises(quail.QuailError, match="quotes"):
        quail.open(source, text="email")
    assert "Bus late" in str(quail.open(source).read(["a"]))
    verify(source)


def test_unambiguous_response_excludes_id(source: Path) -> None:
    source.write_text("id,response\nvery-long-id,Hi\n")
    d = quail.open(source)
    assert "very-long-id | Hi" in str(d.read(1))
    verify(source)


def test_other_delimiters_cannot_silently_expose_extra_fields(source: Path) -> None:
    for separator in (";", "\t", "|"):
        source.write_text(
            f"id{separator}comment{separator}email\na{separator}Late{separator}private\n"
        )
        with pytest.raises(quail.QuailError, match="comma-separated"):
            quail.open(source)
    source.write_text('id,comment\na,"Missing end quote\n')
    with pytest.raises(quail.QuailError, match="line 2"):
        quail.open(source)
    assert not source.with_suffix(".quail").exists()


def test_numeric_looking_responses_are_verbatim(source: Path) -> None:
    source.write_text("id,answer,year\nNA,1.00,2001\n2,NA,NA\n3,0,2002\n")
    with pytest.raises(quail.QuailError, match="text="):
        quail.open(source)
    d = quail.open(source, text="answer")
    assert d.values("id", "answer", "year") == [
        ("NA", "1.00", 2001),
        ("2", "NA", None),
        ("3", "0", 2002),
    ]
    d.read(["NA", 2])
    d.finding("Two verbatim answers [#3]", quotes={"NA": "1.00", 2: "NA"})
    verify(source)
    source = source.with_name("ratings.csv")
    source.write_text("text\n1.00\n1.50\n")
    d = quail.open(source)
    assert d[d.text == "1.00"].count().n == 1
    with pytest.raises(quail.QuailError, match="quoted"):
        d[d.text == 1]


def test_resume_from_report_uses_a_fresh_study_and_verifies(source: Path) -> None:
    d = quail.open(source)
    d.green = d.text.has("climate")
    d.read(["b"])
    d.label("tone", {"b": ("technical", "Climate policy")})
    d.finding("A policy reference [#3]", quotes={"b": "Climate policy"})
    report = d.report()
    other = source.with_name("uploaded.csv")
    other.write_bytes(source.read_bytes())
    resumed = quail.open(other, resume=report)
    assert resumed._journal.path.read_bytes() == d._journal.path.read_bytes()
    assert resumed.step(5).step == d.step(5).step
    assert resumed[resumed.green].count().n == 3
    assert "6 steps reproduced" in verify(other)
    with pytest.raises(quail.QuailError, match="already exists"):
        quail.open(other, resume=report)
    broken = source.with_name("broken.csv")
    broken.write_bytes(other.read_bytes().replace(b"Climate", b"Trees"))
    with pytest.raises(quail.QuailError, match="changed"):
        quail.open(broken, resume=report)
    broken.write_bytes(other.read_bytes())
    report.write_text(report.read_text().replace("Save the rule", "Invented"))
    with pytest.raises(quail.QuailError, match="differs"):
        quail.open(broken, resume=report)
    with pytest.raises(quail.QuailError, match="No Quail study"):
        quail.open(broken, resume=source)
    assert not broken.with_suffix(".quail").exists()


def test_resume_selected_text(source: Path) -> None:
    source.write_text("id,comment,email\na,Bus late,private@example.org\n")
    d = quail.open(source, text="comment")
    d.read(["a"])
    d.finding("A delay [#2]", quotes={"a": "Bus late"})
    other = source.with_name("new.csv")
    other.write_bytes(source.read_bytes().replace(b"comment", b"notes"))
    with pytest.raises(quail.QuailError, match="changed"):
        quail.open(other, resume=d.report())
    other.write_bytes(source.read_bytes())
    with pytest.raises(quail.QuailError, match="quotes"):
        quail.open(other, text="email", resume=d.report())
    assert not other.with_suffix(".quail").exists()
    resumed = quail.open(other, resume=d.report())
    assert "Bus late" in str(resumed.read(["a"]))
    assert "private@example.org" not in resumed.report().read_text()
    assert "4 steps reproduced" in verify(other)


def test_full_reads_after_previews_keep_advancing(source: Path) -> None:
    source.write_text("text\n" + ("word " * 100 + "end\n") * 8)
    d = quail.open(source)
    assert "8 clipped" in str(d.read(8))
    first = d.read(2, full=True)
    assert "6 not yet returned in full" in str(first)
    d.read(first.ids)  # a later preview cannot erase the full read
    rest = [quail.open(source).read(2, full=True) for _ in range(3)]
    assert len({k for r in [first, *rest] for k in r.ids}) == 8
    assert "0 not yet returned in full" in str(rest[-1])
    for invalid in (lambda: d.read([1, "1"]), lambda: d.read(2, around=-1)):
        with pytest.raises(quail.QuailError):
            invalid()
    verify(source)


def test_older_previews_are_not_full_reads(source: Path) -> None:
    source.write_text("text\n" + ("word " * 100 + "end\n") * 4)
    d = quail.open(source)
    d._legacy = True
    d.read(4)
    log = d._journal.path
    log.write_bytes(log.read_bytes().replace(b'"v":2,', b""))
    again = quail.open(source)
    assert len({again.read(1, full=True).ids[0] for _ in range(4)}) == 4
    verify(source)


def test_short_text_with_late_match_fits_in_preview(source: Path) -> None:
    source.write_text("text\nStart " + "word " * 70 + "end\n")
    d = quail.open(source)
    assert "Start" in str(d[d.text.has("end")].read())
