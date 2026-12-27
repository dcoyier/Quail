"""Run from the checkout with python -m examples.demo US-Exec_SOTU_2025.csv."""

import csv
import sys
from pathlib import Path

import quail


def prepare(source: Path) -> Path:
    """Reproduce the original Quail study's UTF-8 CSV from the Policy Agendas Project file."""
    target = source.with_name("sotu.csv")
    with (
        source.open(encoding="latin-1", newline="") as raw,
        target.open("x", encoding="utf-8", newline="") as out,
    ):
        write = csv.writer(out).writerow
        write(["id", "text", "year", "speaker", "oral", "majortopic"])
        for row in csv.DictReader(raw):
            if text := row["description"].strip():
                oral = "yes" if row["oral_delivery"] == "1" else "no"
                topic = row["majortopic"] if int(row["majortopic"] or 0) > 0 else ""
                write([row["id"], text, row["year"], row["president"].strip(), oral, topic])
    return target


def study(csv_path: Path) -> Path:
    d = quail.open(csv_path, title="How did Obama make the case for child care?")
    d.childcare = d.text.has("childcare")
    d.childcare = d.childcare | d.text.has("child care", "child-care")

    priority = d[d.childcare][d.text.has("priority", "priorities")]
    years = priority.count(by="year")
    print(years)
    passage = priority.read(5, "year", "speaker", around=1)
    print(passage)

    # The question for each match is what the speaker calls a priority.
    then = "having women like my grandmother in the workforce was a national security priority"
    now = "national economic priority"
    d.label(
        "priority",
        {"22121": ("Wartime work", then), "22124": ("Child care", now)},
        means={
            "Wartime work": "Women’s employment during World War II.",
            "Child care": "Access to child care for working families in 2015.",
        },
    )
    d.finding(
        "In his 2015 State of the Union address, Barack Obama called child care a "
        f"national economic priority. {passage.cite} [#6]",
        quotes={"22124": now},
    )
    d.finding(
        "He called women’s work during World War II a national security priority. "
        "In the next sentence, he described having both parents in the workforce as "
        f"an economic necessity for many families in 2015. {passage.cite}",
        quotes={"22121": then, "22122": "an economic necessity for many families"},
    )
    d.finding(
        "Searching for “childcare” found 15 statements. Including “child care” and "
        "“child-care” raised the count to 56. [#2] [#3] "
        f"Only {years.n} also used “priority” or “priorities”. Both were from 2015. {years.cite}"
    )
    return d.report()


if __name__ == "__main__":
    print(study(prepare(Path(sys.argv[1]))))
