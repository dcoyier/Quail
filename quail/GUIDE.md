# Quail in one page

Count, read and label a CSV of texts. Rules, labels and results are saved beside the CSV, so each new Python process carries on where the last one stopped. People can follow every step in English on a page; that costs you nothing.

```python
import quail
# The same line every time. The title is optional and is kept from the first open
d = quail.open("notes.csv", title="Parking complaints")
print(d)                           # columns, ranges, blanks, saved rules, findings so far
d.steps()                          # what has been done, by whom, with step numbers

# Conditions use & | ~ with brackets around comparisons. Numbers are already numbers.
d.text.has("park*", "car lot")     # any of these words or phrases, any case; .matches(r"...") for a regex
(d.year >= 2020) & (d.dept != "Sales") & ~d.site.isin(["A", "B"]) & d.note.blank()

# Save a rule by name, then use the name. Saving prints its count, and what changed
d.parking = d.text.has("park*", "car lot") & ~d.text.has("park bench")
d.parking = d.parking | d.text.has("garage*")                    # extend it without retyping it
d.topic = {"parking": d.parking, "food": d.text.has("lunch")}    # first match wins

# Count. d[scope][condition] measures the condition within the scope
print(d[d.parking].count())
print(d[d.year >= 2020][d.parking].count(by="dept"))             # share of matches, and rate in each dept
print(d[d.parking].count(by=[d.year.step(10), "dept"]))          # a table: decades by dept

# Read. Random rows, unseen ones first, so call again for more. Or give ids
print(d[d.parking].read(8, "dept", "year"))
print(d.read(["n17"], around=2))                                 # with the rows before and after
print(d[~d.parking & d.text.has("car", "cars")].read(8))         # what the rule misses

# Words that set these rows apart from the rest of the scope
print(d[d.parking].terms())
print(d[d.parking][d.dept == "Sales"].terms())                   # Sales against others, on parking

# Label what you judged by reading: {id: value} or {id: (value, "exact quote")}. Define each value once
d.label("tone", {"n17": ("angry", "sick of circling"), "n42": "neutral"},
        means={"angry": "blames someone", "neutral": "states a fact"})
print(d[d.parking & d.tone.blank()].count())                     # still to label
print(d[d.parking & ~d.tone.blank()].count(by=["year", "tone"])) # tones as a share of each year
print(d[d.parking].agree("tone", "tone_2"))                      # with a second set of labels: kappa

# Conclude, one finding per call, each citing the step numbers that were printed
d.finding("Parking complaints rose from 2.1% to 6.4% of comments [#4]")
```

Numbers: `d[d.parking].describe(d.text.words(), by="dept")` gives mean, median, min, max; `d.text.hits("park*")` counts mentions. A result `r` gives `r.n`, `r["Sales"].n` and `r.items()`. For other statistics take values out with `d[d.parking].values("id", "year")` and bring results back with `d.label`.
