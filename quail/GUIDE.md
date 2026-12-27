# Quail in one page

```python
import quail
d = quail.open("notes.csv", title="Is parking difficult?")  # reopen to continue
print(d)                    # fields, rules, findings
print(d.read(4, "year"))    # row IDs, year, main text
```

Quail reads `text` or the only field besides `id`. For other CSVs choose
`text="comment"` on first open and use `d.comment` or `d["comment"]`.

## Test a rule against passages

```python
first = d.text.has("park*", "car lot")  # any word or phrase, any case
d.parking = first
print(d[d.parking].read(4))            # previews
d.parking = (first & ~d.text.has("park bench")) | d.text.has("garage*")
print(d[d.parking & ~first].read(4))   # additions
case = d.read(["b"], around=1, full=True)  # include nearby rows
print(case)
```

`before = d.parking` follows later edits. Compare with `first` above, built on source fields.
Use `.matches(r"...")` for regex, `.hits("park*")` for mentions. Reads prefer
unseen rows. Add `top=d.year` for newest first or `full=True` for long texts.

## Separate matches from judgments

```python
d.label("access", {"b": ("hard", "circled twice"), "c": "easy"},
        means={"hard": "describes difficulty", "easy": "reports no trouble"})
print(d[d.parking & d.access.blank()].read(4, full=True))   # uncoded
print(d[d.parking][~d.access.blank()].count(by="access"))   # coded
recent = d.year >= 2020
r = d[recent][d.parking].count(by="site")
print(r)                   # matches within recent rows, including each site's rate
print(d[recent][d.parking].terms())  # words vs other recent rows
```

`d[scope][test]` measures the test inside the scope. `d.access != "hard"`
includes uncoded rows. Use `d.access == "easy"` for explicit counterexamples.

## Leave evidence

```python
d.finding(f"{r.n} recent replies matched the rule {r.cite}. One person circled twice {case.cite}.",
          quotes={"b": "circled twice"})
d.steps()                  # recent steps
print(d.step(7))           # recall the original answer
print(d.report())          # verify and save standalone HTML with excerpts
```

Use real IDs and cite the read or label containing each quote. To continue
from the report in a fresh folder, open the identical CSV with `resume="report.html"` once.

## More

- `d.topic = {"cars": d.parking, "food": d.text.has("lunch")}` takes the first match.
- `d.count(by=[d.year.step(10), "topic"])` groups by decade and topic. Use `r.items()` for groups.
- `d.describe(d.text.words(), by="site")` gives means, medians and ranges.
- `d.agree("access", "second")` compares two sets of labels on paired rows.
- `d.values("id", "year")` records an export. Further Python work stays outside the journal.
