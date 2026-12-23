<p align="center">
  <img src="quail.png" alt="Quail">
</p>

# Quail

## **Best Poster, US-RSE ’26:** [Introducing Quail: An Environment for Agentic Qualitative Analysis](https://doi.org/10.5281/zenodo.23465689)

Quail is an environment for agentic qualitative analysis. Agents use a
Python kernel to explore a collection of texts.

Agents should read [`USING_QUAIL.md`](USING_QUAIL.md) in full. It covers the
analysis language, the CLI, how to share your work, and how to start or
resume a study.

Here are a few terms you'll see throughout Quail.

- A **dataset** is an immutable grid of entries (rows) and fields (columns)
  imported from a CSV. Every entry has an `id` field. You can supply the
  IDs yourself or let Quail assign them.
- A **session** is a persistent workspace for one **dataset**. It keeps
  your **tags** and a record of your analysis. Tags are values you assign
  to entries within that session. The session's Python kernel holds your
  variables, functions, and classes.
- A **cell** is a block of code you submit to the kernel. Variables persist
  across cells while the kernel runs. **Tags** persist across kernel runs
  in the same **session**. Quail commits all of a cell's tag changes together
  or none at all.
- **Cells** use ordinary Python plus the **analysis language**: `Field`,
  reusable expressions and predicates, and four core verbs (`count`,
  `retrieve`, `values`, `tag`). Expressions are lightweight recipes you
  can combine and reuse in Python. The verbs run inside the kernel and
  compile expressions into SQLite queries. The source data stays read-only.
  `tag` writes annotations for the current session.
- A **study** keeps your work together in a directory of text files. It
  contains a short configuration file (`quail.toml`), datasets, session logs,
  and optional shared embedding vectors. Each kernel run gets its own log
  of code, output, and committed tag changes. You can share the whole study
  through Git.

## Installation

Quail runs on Linux and macOS with Python 3.12 or later. Once you have
Git and [uv](https://docs.astral.sh/uv/getting-started/installation/)
installed, run the following commands to install Quail.

```sh
git clone --depth 1 https://github.com/dcoyier/Quail.git
cd Quail && uv sync --locked --no-dev --python 3.12 && . .venv/bin/activate
```

To use semantic search in the **analysis language**, you'll also need to
set up Ollama locally or use an OpenAI-compatible endpoint. Configure
semantic search for each study and dataset.

You're ready to read [`USING_QUAIL.md`](USING_QUAIL.md).

Quail is built to help you *explore* datasets, especially those with lots of text.

Apache-2.0 · Python 3.12+
