<p align="center">
  <img src="quail.png" width="96" alt="">
</p>

# Quail

Quail is a small Python language for coding agents doing qualitative research.
Give an agent a question and a CSV. Get back a report where you can follow a
claim to the exact words, see how the agent chose those passages and check
what changed its mind.

**[Download Quail](https://github.com/dcoyier/Quail/archive/refs/heads/feature/quail-live-viewer.zip)**
· **[Example report](examples/viewer-demo.html)**

On GitHub, choose **Download raw file** on the report page. Open the saved
HTML in your browser. It works offline.

## Try it without writing code

Use an assistant that can unpack a ZIP, run Python 3.11 or later and return
files. These capabilities vary by app and workspace. Quail needs no external
packages, API keys or network connection.

Attach the project ZIP and try this with the six fictional replies inside.

> Unpack Quail and read quail/SKILL.md. Use examples/notes.csv to find out
> whether parking caused trouble. Read the replies, look for a counterexample
> and check what a search for “parking” missed. Give me a short answer with
> its limits and return the Quail HTML report.

Open **Findings** to see the answer. Follow a step number to inspect a
calculation, or use the link under a quote to read the source passage.
**Codebook** explains the search rules and the labels the agent applied.
**Steps** shows the work in order, including earlier attempts.

For your own study, give the agent a UTF-8, comma-separated CSV and tell it
what one row represents. Use only data you can share with that assistant.
Remove identifying details first, including from row IDs and free text.
**Review the report before sharing it.** It contains the history, including
uncited excerpts, labels and any full passages requested.

## How a study works

From an unpacked checkout, an agent can import Quail directly. A rule finds
candidates. A label records a judgment. A result keeps the evidence for one
step, even if the rule changes later.

```python
import quail

d = quail.open("examples/notes.csv", title="Does parking cause trouble?")
d.parking = d.text.has("parking")
r = d[d.parking].read(4)
print(r)
```

Two replies use the word. One says parking was easy. Another reply describes
a full garage without using the word at all.

```python
other = d[~d.parking & d.text.has("garage*")].read(4)
print(other)
d.finding(
    f"Of {r.n} replies mentioning parking, one described an easy experience {r.cite}. "
    f"The search missed someone who found the garage full {other.cite}.",
    quotes={"c": "Parking was easy.", "e": "The garage was full."},
)
print(d.report())
```

See the [agent instructions](quail/SKILL.md) and [one-page guide](quail/GUIDE.md)
for coding, comparisons and reading surrounding rows. Run `python -m quail guide`
from the checkout. For other working directories, install this checkout with
`python -m pip install .`. The package called `quail` on PyPI is unrelated.

## Watch, share or continue

- **Watch locally.** Open `examples/notes.quail/watch.html` beside the CSV
  while the agent works. Keep it with its trusted `journal.js`. No server is needed.
- **Share a snapshot.** `d.report()` replays the study and saves a standalone
  `report.html`. A reader needs only that file. Open HTML from trusted sources.
- **Continue.** Reopen the CSV in the same folder. In a fresh folder, give the
  agent the unchanged CSV, the report and the same version of Quail. Use
  `quail.open("notes.csv", resume="report.html")` once. Quail checks the file
  fingerprint and replays the steps before accepting the study.
- **Verify.** Run `python -m quail verify examples/notes.csv` against the
  original CSV and its study folder. Set `QUAIL_AGENT` to distinguish writers.
  On Windows use one writer at a time.

Only operations run through Quail appear in the journal. A recorded read
establishes which text Quail returned. Word searches miss other ways of saying
the same thing. The report flags changed definitions, missing labels and figures it
cannot find in cited steps. A figure can still refer to the wrong group.
Replay checks reproducibility. Someone with write access can alter the record.

<details>
<summary>Package the agent skill or reproduce the example report</summary>

From a clean Git checkout, this makes one folder containing the skill,
the Python package and the viewer. It works with tools that accept
[Agent Skills](https://agentskills.io/specification) and can run Python.

```sh
git archive -o quail.zip --prefix=quail/ --add-file=LICENSE --prefix= HEAD quail
```

To reproduce the speech study, save the [source CSV](https://minio.la.utexas.edu/compagendas/datasetfiles/US-Exec_SOTU_2025.csv)
in a fresh directory and pass its path to [the script](examples/demo.py).

```sh
python -m examples.demo path/to/US-Exec_SOTU_2025.csv
```

The script creates `sotu.csv` and `sotu.quail/report.html` beside the download.
It repeats the original study’s Latin-1 conversion, including punctuation
artifacts, and keeps 26,067 nonempty statements. A statement can be part of
a sentence. Compare the cited passage with the [archived 2015 address](https://obamawhitehouse.archives.gov/the-press-office/2015/01/20/remarks-president-state-union-address-january-20-2015).

Data from Bryan D. Jones, Frank R. Baumgartner, Sean M. Theriault, Derek A. Epp,
Rebecca Eissler, Shruti Khandekar and Daniel Little (2025).
[Policy Agendas Project, State of the Union Speeches](https://www.comparativeagendas.net/datasets_codebooks).

</details>

[Best Poster, US-RSE ’26 · Introducing Quail](https://doi.org/10.5281/zenodo.23465689)
· [Cite Quail](CITATION.cff) · [Apache-2.0](LICENSE)
