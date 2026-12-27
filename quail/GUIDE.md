# Quail in one page

```python
import quail
d = quail.open("notes.csv", title="Does parking cause trouble?")  # reopen to continue
print(d)                    # fields, rules and findings
print(d.read(4, "year"))    # row IDs, year, main text
```

Quail quotes `text` or the only field besides `id`. To choose another field,
pass `text="comment"` on first open and use `d.comment` or `d["comment"]`.

## Test a rule against passages

```python
first = d.text.has("park*", "car lot")  # any word or phrase, any case
d.parking = first
print(d[d.parking].read(4))
d.parking = d.text.has("parking", "garage*")    # avoid the public park
print(d[d.parking & ~first].read(4))          # additions
recent = d.year >= 2020
sample = d[recent & d.parking].read(4, "site", full=True)
print(sample)
```

`before = d.parking` follows edits. Compare against the original expression
on source fields, here `first`. Use `.matches(r"...")` for regex or `.hits("park*")` for mentions.

Reads prefer unseen rows, then shuffle or rank by `top=d.year` (highest first).
Use `full=True` for long texts. For transcripts, `d.read(sample.ids, around=1, full=True)`
adds adjacent rows in file order. The returned IDs include those rows.

## Separate matches from judgments

```python
# Use the IDs and words you just read.
d.label("access", {"b": ("hard", "circled twice"), "c": "easy"},
        means={"hard": "describes difficulty", "easy": "reports no trouble"})
print(d[d.parking & d.access.blank()].read(4, full=True))  # uncoded
d.label("access", {"e": ("hard", "garage was full")})
print(d[recent][d.parking].count(by="site"))
r = d[recent & d.parking][~d.access.blank()].count(by="access")
print(r)
```

`d[scope][test]` measures the test inside the scope. `d.access != "hard"`
includes uncoded rows. Use `d.access == "easy"` to find cases of easy parking.

## Leave evidence

```python
d.finding(f"{r['hard'].n} of {r.n} coded replies described difficulty {r.cite}. "
          f"One person circled twice. Another parked easily {sample.cite}.",
          quotes={"b": "circled twice", "c": "Parking was easy"})
d.steps()
print(d.step(7))           # recall a step without rerunning it
print(d.report())          # verify and save HTML, including uncited passages
```

Cite a read or label containing each quote. To resume in a fresh folder,
open the identical CSV with `resume="report.html"` once.

## More

- `d.topic = {"cars": d.parking, "food": d.text.has("lunch")}` takes the first match.
- `d.count(by=[d.year.step(10), "topic"])` groups by decade and topic.
- `d[recent][d.parking].terms()` contrasts word presence with other recent rows.
  Use it to find passages. Long replies give words more chances to appear.
- `d.describe(d.text.words(), by="site")` gives means, medians and ranges.
- `d.agree("access", "second")` compares paired ratings, omitting missing inputs.
- `d.values("id", "year")` records an export. Further Python work stays outside the journal.
