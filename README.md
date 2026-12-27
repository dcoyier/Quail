<p align="center">
  <img src="quail.png" alt="Quail">
</p>

# Quail

## **Best Poster, US-RSE ’26:** [Introducing Quail: An Environment for Agentic Qualitative Analysis](https://doi.org/10.5281/zenodo.23465689)

Quail is a small Python language for analysing collections of texts. An AI agent
writes it. Anyone can read what it did.

```python
import quail
d = quail.open("sotu.csv", title="Security in State of the Union addresses")

security = d.text.has("terror*", "national security")
print(d[security & (d.year >= 2001) & (d.speaker != "George W. Bush")].count(by="speaker"))
```

The agent gets a short table back. The researcher gets a page beside the CSV that
says, for the same step:

> **Count rows by speaker** · 83 of 26,067
>
> Rows where all of these are true:
> 1. text has at least one of: a word starting with “terror”; the phrase “national security” · 331 left
> 2. year is at least 2001 · 239 left
> 3. speaker is not “George W. Bush” · 83 left

## Watching an analysis

Open `sotu.quail/watch.html` in a browser. There is nothing to install or start,
and it works offline. The page follows the analysis as it happens. For each step
it shows the condition in English with a count beside each part, the answer, and
the evidence: the exact words a wildcard matched, passages that were kept, and
near misses that failed on one condition only.

Give the study a title when you first open the CSV. If you leave it out, the
viewer uses the file name. Each call to `d.finding()` adds one bullet to Findings.
Click a citation to read the step behind it. Open a name in the Codebook to see
its current definition and the step that saved it.

```python
d.finding("Excluding George W. Bush leaves 83 matching statements. [#2]")
```

The viewer flags several cases worth a second look.

- labels given to rows the agent was never shown, or never defined
- numbers in a finding that are not in the steps it cites
- steps that used a rule which has changed since
- values that were taken out into ordinary Python

The English is generated from the expression that ran, not written by the agent.
Every operation is defined together with its wording, so none can run without
one. Writing the page costs the agent nothing: its evidence stays out of the
agent's context, apart from the matched wording and short warnings.

## Using it with an agent

Quail needs Python 3.11 or later and has no other dependencies.

```sh
git clone --depth 1 https://github.com/dcoyier/Quail.git
pip install ./Quail
python -m quail guide      # the whole language on one page
```

Add this to the agent's instructions:

> Analyse the texts with Quail. Run `python -m quail guide` first. Every number
> you report must cite its step, as in [#12].

The second rule does the work. The agent may use any Python it likes, but a number
that Quail did not produce is flagged when it is cited.

## How it works

Each step is one line in `sotu.quail/journal.js`: the instruction, its result and
the evidence. That file is the record, the saved state and the page's data. A new
process, or another agent, opens the same CSV and carries on with the same rules
and labels. Set `QUAIL_AGENT` to a different name for each agent to tell them apart.

A study belongs to one exact version of its CSV. If the file changes, Quail
refuses to continue, so that labels can never end up on the wrong passages.

```sh
python -m quail verify sotu.csv    # re-run every step and compare
```

`verify` needs only the CSV and the journal, not the agent or its scripts.

## What it does not do

- It records what goes through Quail. An agent that opens the CSV some other way
  leaves no trace.
- Looking up a finding's numbers does not check its meaning. A right number about
  the wrong group will pass.
- “Shown to the agent” means that `read()` returned the row. It does not mean the
  agent took it in.
- It finds words, not ideas. A rule misses whatever its words miss.
- Someone who can edit the journal could forge it. `verify` catches a changed
  result, not a determined forger.

Apache-2.0
