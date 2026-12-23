# Using Quail

If you haven't read [`README.md`](README.md) yet, start there.

Quail gives you the freedom to *explore*. If you're an agent, make the
most of that freedom unless instructed otherwise.
You work in a persistent Python kernel, one cell at a time, much as you
would in a notebook. With the analysis language, you can count, read,
search, and compare data, then save your results as tags.

A session can span an entire study. Here's how you might work through one.

1. Look at the fields and a few rows.
2. Search for a theme by keyword and by meaning. See where the results
   differ.
3. Apply a coding scheme to the entries, check it against a random sample,
   and revise it.
4. Cross-tabulate a tag against a source field. Compute a number for each
   entry and pass the column to `statistics` or `numpy`.
5. Fork the session to try a different scheme without disturbing the first.
   Export the result or leave the session for another agent to pick up
   where you left off.

That's just **one** possible workflow. You're free to *explore* the data
wherever your questions take you.

## Studies, datasets, and sessions

Here are the key terms from [`README.md`](README.md) in a bit more detail.

- A **dataset** is an immutable grid of entries (rows) by fields (columns),
  imported once from a CSV. Every entry has a durable `id`, and nothing you do
  changes the source.
- A **session** is your persistent workspace for one dataset. It keeps
  your tags and a record of your analysis. Sessions are named, and a
  dataset can have many. Each local copy of a session has at most one live
  Python kernel at a time. Resetting the session or closing and reopening
  it starts a new kernel run.
- A **cell** is one block of code submitted to the kernel. Variables, functions,
  classes, and imports persist from cell to cell while the kernel runs.
- A **tag** is a value you assign to entries in a field you name. Quail
  records tags in the session log before you see the cell's result. They
  survive kernel restarts and travel with the study through Git. The log
  also preserves the code you submit and the output Quail captures.

A study is a directory of text files. You can use Git to share it across
machines and with other agents.

Here's what a study might look like on disk.

```text
my-study/
  quail.toml
  notes.csv
  sessions/first-pass/session.toml
  sessions/first-pass/log/20260901T210000Z-<uuid>.jsonl
  exports/first-pass.csv                                       # from quail export (command explained later)
  warm/notes/<source-version>/<plan>/part-0001-of-0004.jsonl   # optional shared vectors
  .quail/                                                      # derived index and locks, gitignored
```

## Working locally

Follow the [README](README.md#installation) to install Quail. Keep your
study in a separate directory, usually its own Git repository. The commands
below assume you've activated the environment from the installation step.
If a shell doesn't inherit that environment, use the absolute path
`<checkout>/.venv/bin/quail` instead.

### Start a study (example)

```sh
quail init ../study && cd ../study
cat > notes.csv <<'CSV'
id,body
n1,The parking permit is too expensive.
n2,The staff were helpful.
CSV
quail import notes.csv           # registers the dataset and builds its index
```

The CSV stays where it is. Quail never copies or rewrites it on import.
Submit these two cells as separate commands.

```sh
quail exec first-pass -c 'body = Field("body"); parking = body.lexical("parking") > 0; count(parking)'
quail exec first-pass -c 'tag(parking, "topic", "parking"); count(by=Field("topic"))'
```

The first command returns `1`. The second reuses `parking` and commits one tag.
Each command exits after printing its result. The kernel stays alive
between commands.
You can export the source fields and tags to `exports/first-pass.csv`, then close
the session:

```sh
quail export first-pass
quail exec first-pass --close
```

### Continue a study

To continue a study, clone it, enter its directory, and run
`quail exec EXISTING_SESSION -c 'fields()'`.
The first time you open the study, Quail rebuilds the indexes and tags
from the text files. You don't need to run `init` or re-import the CSVs.

If you want to choose a dataset or session first, run `quail info --json`.
It lists the study's datasets and sessions and gives you the exact commands
to run next. This doesn't start a kernel or create a session.

A new name starts a fresh session. To build on existing work, run
`quail exec NEW --fork-from OLD -c 'fields()'`. This starts `NEW` with a
copy of the tags and history from `OLD`. Close the original session first. Forking
leaves it unchanged.

### Executing cells

```text
quail exec SESSION -c CODE [--dataset D] [--fork-from S] [--json]
quail exec SESSION FILE.py [--dataset D] [--fork-from S] [--json]
```

**One file as one cell.** `quail exec SESSION FILE.py` reads the file as UTF-8
and submits it to the same session kernel as `-c`. Its variables and helpers
remain available to later commands.

Use an existing session's name to continue it. A new name starts a session
on the study's only dataset or the one you specify with `--dataset`.
Each command submits one cell, prints its result, and exits. Quail starts
the session's local host when needed and keeps its Python kernel alive
between commands.
Variables, functions, and classes remain available until the kernel is
reset, closed, or lost. Tags survive all three.

Wait for each command's result before submitting the next. If the harness
runs a long command in the background, use its usual wait or output tool
to read the rest of the result. While a cell runs, you can still inspect
the session, but another exec, reset, or close will fail with a busy error.

`quail exec SESSION --reset` replaces the kernel, clearing variables but
keeping tags. It requires an existing session and starts the kernel if
it's stopped.

When you're done, run `quail exec SESSION --close` to shut down the host
and kernel and release their resources. If the session has already stopped,
the command succeeds without restarting it. Idle kernels never time out.

### Results and status

Standard output mirrors what you'd see in a notebook. Everything
you print appears first, followed by the value of the last expression if
it isn't `None`, then a traceback if the cell raised an exception. The
command exits with status zero on success and a nonzero status on failure.
An ordinary cell error leaves the kernel usable. With `--json`, you get
a single result object on stdout instead.

```json
{"session":"study","run":"...","cell":1,"output":"1204","error":null,"tags_written":0,"truncated":false,"kernel_restarted":false,"warnings":[],"limits":{"cpu_seconds":30,"wall_seconds":120,"memory_mb":1024,"max_limit":1000,"output_kib":64}}
```

`output` contains that notebook text. `error` is `null` or an object with
`type`, `message`, and `hint`. `tags_written` counts the entry/field pairs
committed by the cell. Warnings and host progress appear on stderr too.

**Inspection.** `quail info --json` lists each dataset and its fields,
each session's history and last activity, and the configured `limits`.
Under `interface`, you'll find the exact commands to run next. They use
absolute paths so you can run them from any shell. Session listings also
show the local runtime state (stopped, idle, busy, or unavailable) and
explain why a session is unavailable. Live status includes the active run
and cell, the latest completed cell, and the limits in effect.

**Limits.** By default, a cell can produce up to 64 KiB of output and use
30 seconds of CPU time and 120 seconds of wall time. The kernel can use
up to 1 GiB of memory, and `retrieve` returns at most 1000 entries per call.
If output exceeds the limit, Quail cuts it short, adds a note, and sets
`truncated`. Time spent waiting for an embedding provider doesn't count
toward the wall time limit. You can configure the limits in `quail.toml`.
Execution results and live status show the current limits. These stay in
effect until you close the host.

**Warnings.** Check `warnings` in the result to see if Quail started a
fresh kernel, the source changed since the session last ran, or an earlier
run stopped in the middle of a write. Quail ignores an incomplete final
line and applies earlier complete records if the history is valid. If the
history is invalid, Quail marks that session as unavailable and explains
why. You can still use other sessions or start new ones. For help after
errors or a lost response, see
[Errors and restarts](#errors-and-restarts).

### Commands

Every command except `init` finds the nearest `quail.toml` in the working
directory or its parents.

| Command | Effect |
| --- | --- |
| `quail init [DIR]` | Create an empty study with a minimal `quail.toml`, a `sessions/` directory, and an entry for `.quail/` in the ignore file. |
| `quail import CSV [--name N] [--id COL] [--embed PROVIDER/MODEL --embed-revision R]` | Register a CSV as a dataset and build its index. |
| `quail info [--json]` | List datasets, fields, sessions, local runtime state, limits, and the commands to run next. |
| `quail exec SESSION -c CODE [--dataset D] [--fork-from S] [--json]` | Run one cell, starting the session's host if needed. |
| `quail exec SESSION FILE.py [--dataset D] [--fork-from S] [--json]` | Run a file as one cell on the same persistent kernel. |
| `quail exec SESSION --reset [--json]` | Replace an existing session's kernel and keep its tags. |
| `quail exec SESSION --close [--json]` | Stop the session's local host and kernel. |
| `quail sessions [--json]` | List sessions with their history, last activity, availability, and local runtime state. |
| `quail fork SRC DST` | Copy a closed session's tags and history into a new session. |
| `quail fields DATASET [--session S] [--json]` | List a dataset's fields. If you specify a session, include its tag fields. |
| `quail export SESSION [--out PATH] [--json]` | Write source fields and tags to `exports/SESSION.csv`. |
| `quail warm DATASET [--field F] [--shard I/N] [--json]` | Embed a field ahead of time, alone or in shards. See [Sharing work](#sharing-work). |

## Cells

Each cell's tag changes form a single transaction. If the cell succeeds,
Quail commits all the changes together and records them in the session log
before you see the result. If the cell raises an ordinary exception, Quail
discards all its tag changes. As in a notebook, Python assignments and
mutations made before the error remain in effect. Keep that in mind as you
fix the error. Completed embedding work may stay cached even if the cell
fails.

You have Python 3.12, its standard library, and `numpy`. Quail preloads
`re`, `math`, `statistics`, `json`, `itertools`, `collections`, and `Counter`.
Import other modules as usual. You can't access the network, files, or
subprocesses. Otherwise, it's ordinary Python. You can define functions
and classes, keep results in variables, build expressions in loops, and
reuse them in later cells.

Two differences from ordinary Python are worth keeping in mind.

- Expressions and predicates have no truth value. `if pred:`,
  `pred and other`, `0 < expr < 10`, and `x in Field("f")` all raise errors.
  Combine predicates with `&`, `|`, and `~`. Test membership with `.isin` and
  `.contains`. Verbs reject a plain `True` or `False` where they need a
  predicate.
- `is None` tests the Python object itself. `== None` tests each entry.
  `Field("topic") is None` is always `False` because the expression is an
  object. `Field("topic") == None` checks whether the cell is blank.
  Use the first in helpers (`if where is None:`) and the second in queries.

The code blocks below illustrate individual operations. Some reuse
expressions from earlier snippets. Adapt the example fields to your
dataset. For a walkthrough with numbered cells, see
[An example session](#an-example-session).

## Expressions

`Field(name)` represents the value of a column for each entry. It's the
simplest `Expression`, and each method below returns another.

An expression describes what to compute. Building one doesn't read
entry values or search the dataset. You can hold expressions in variables, combine
them, wrap them in functions and classes, and use them again in later cells.
A verb or an entry lookup (`entry[expr]`, explained under [Entries](#entries))
evaluates them.

Keyword search with `.lexical()` works on any dataset. To use `.semantic()`,
configure an embedding model as described under [Search](#search).

Source cells are text. Tag cells are whatever you wrote (`bool`, `int`,
`float`, `str`, `list`, `dict`).

| Method | Accepts | Produces | Notes |
| --- | --- | --- | --- |
| `Field(name)` | — | `text` (source) or `any` (tag) | An unknown name raises an error that lists the available fields. |
| `.text()` | any, text, number, list | `text` | Uses JSON formatting for numbers and booleans, joins list items with `"\n"`, and converts dictionaries to JSON. |
| `.number()` | any, text, number | `number` | Accepts numeric text and numbers. Booleans become 0 or 1. Anything else returns `None` without raising an error. |
| `.length()` | any, text, list | `number` | Counts characters in text, items in a list, or keys in a dictionary. Returns `None` for a number. |
| `.lower()` `.upper()` `.strip()` | any, text | `text` | Unicode-aware. Use these to clean up category labels before comparing them with `==`. |
| `.search(pattern, flags=0)` | any, text | `text` | First regex match, or `None`. |
| `.findall(pattern, flags=0)` | any, text | `list` | Every match. |
| `.sub(pattern, repl, flags=0)` | any, text, list | same | Applies the substitution to each list item. |
| `.slice(start, end=None)` | any, text, list | same | Python slice semantics. |
| `.isin(values)` | any, text, number | predicate | Checks each scalar in the list `values` using `==`. An empty list (`[]`) matches nothing. |
| `.contains(value)` | any, text, list | predicate | Checks for a substring in text, an item in a list, or a key in a dictionary. |
| `.lexical(query)` | a `Field` only | `number` | Keyword relevance. See [Search](#search). |
| `.semantic(query)` | a `Field` only | `number` | Closeness in meaning. See [Search](#search). |
| `Random(seed=None)` | — | `number` | A random number per entry, fixed by the seed. Use as `rank=` to sample. |

Regex patterns use RE2 syntax (no lookaround or backreferences). `flags`
accepts `re.I`, `re.M`, and `re.S` from the standard `re` module.

If a method can't accept the previous step's output, Quail raises an error
as you build the expression. The error tells you what the method expects
and what it received. You can only search stored columns. To search a
transformed value, tag it first
(`tag(None, "clean", Field("body").lower())`) and search the tag field.
That's all you need to know about kinds.

### Absence

Quail represents missing values as `None`. Value-producing methods propagate
it, and predicates always return booleans. Comparisons with missing values
are false except for `== None` (blank) and `!= None` (present). `.isin([None])`
also matches blank cells. `.contains(...)` returns false for them. Negating
a comparison can include blanks. For example,
`~(Field("topic") == "billing")` matches every entry whose topic is not
`"billing"`, including entries with no topic. `None` sorts last under
`rank`. `count(by=...)` groups it under the key `None`.

`Field("topic") != "billing"` excludes blanks, unlike the negated equality
above. So does `Field("body").length() == 0`. To find blanks, use
`Field("body") == None`.

### Comparisons and predicates

A comparison produces a `Predicate` that evaluates to true or false for
each entry.

```python
long     = Field("body").length() >= 500
mentions = Field("body").search(r"hydrange\w+", re.I) != None
billing  = Field("topic") == "billing"
recent   = Field("year").number() >= 2024
depts    = Field("dept").lower().isin(["sales", "support"])
both     = long & mentions
either   = long | mentions
other    = ~billing
```

When you compare an expression to a numeric literal, Quail compares the
values numerically. For example, `Field("age") > 30` works on a text column.
Quail treats nonnumeric cells as `None`, so they're excluded.

When you compare two expressions, Quail compares text with text and numbers
with numbers. To compare a text column numerically, call `.number()` on it
first. Ordering comparisons between different kinds of values return false
without raising an error. Tags follow Python's comparison rules. For
example, `Field("labels") == ["a", "b"]` compares lists by content.

The comparison operators are `==`, `!=`, `<`, `<=`, `>`, and `>=`. Combine
predicates with `&` (both), `|` (either), or `~` (not). Python's `and`,
`or`, and `not` raise errors here.

### Arithmetic

You can combine `number` expressions with `+`, `-`, `*`, and `/`, or negate
one with unary `-`. Literals can go on either side. The result is a
`number` expression. Missing values propagate, and division by zero
returns `None`.

```python
score = Field("body").semantic("parking is hard to find") + 0.2 * Field("title").lexical("parking")
```

You can use the same expression to filter entries (`score > 0.5`), rank them
(`rank=score`), and read an individual score (`entry[score]`). Quail reads
the current values each time it evaluates the expression. It copies literal
arguments when you build the expression.

## Verbs

Four verbs query the dataset and write session tags. The `fields()`
function describes the available fields.

### `count`

```python
count(where=None, by=None) -> int | Counter
```

Without `by`, you get the number of entries that match `where`. Omit the
filter to count all entries.

With `by`, you get a `collections.Counter` that maps each value to its count,
most common first, with ties in import order. Pass a single expression to
`by` or a list of expressions for a cross-tabulation with tuple keys.

Blank values count under `None`. A list contributes one count per item, so
an empty list contributes nothing and the total can differ from the number
of entries. The key for a dictionary or nested list is
`("json", <its canonical JSON text>)`, with sorted object keys and no extra
whitespace. Scalar keys follow Python's equality rules, so `True`, `1`, and
`1.0` share a single key.

```python
count(long)
count(by=Field("topic"))
count(where=long, by=[Field("dept"), Field("topic")])
count(by=Field("topic")).most_common(5)
```

### `retrieve`

```python
retrieve(where=None, rank=None, limit=10, offset=0) -> list[Entry]
```

Returns entries that match `where` in import order unless you specify
`rank`. Pass a `number` expression to rank entries from highest to lowest,
with ties in import order and `None` last. Negate the expression to sort
in ascending order.

`limit` defaults to 10. If you request more than the configured `max_limit`
(1000 by default), Quail caps the result and notes the change in the cell
output. Use `offset` to page through results.

```python
retrieve(long, limit=5)
retrieve(rank=score, limit=20)
retrieve(where=billing, rank=-Field("body").length(), limit=3)   # shortest
retrieve(where=billing, rank=Random(seed=7), limit=10)           # a sample
```

A fixed seed makes a sample repeatable for the same data and query. To
check a coding scheme, sample both included and excluded entries. Look
for incorrect labels in the first sample and missed matches in the second.
Use fresh samples as you revise the scheme.

### `values`

```python
values(expr, where=None, rank=None, limit=None) -> list
```

Returns one computed value per matching entry, in rank order if you supply
`rank` and in import order otherwise. With `limit=None`, you get all matching
values. You can pass the resulting column to `statistics`, `Counter`, `sorted`,
`numpy`, or your own Python code.

Blank cells come back as `None`. Exclude them with `where=expr != None` or
filter them out in Python. Prefer `values` over `entry[expr]` in a loop.

```python
lengths = values(Field("body").length(), where=long)
statistics.median(lengths)
values(Field("id"), rank=score, limit=50)
```

### `tag`

```python
tag(target, field, value) -> int
```

Writes `value` to `field` for each targeted entry and returns the number
of entries targeted, whether or not their values changed.

- `target`: `None` for every entry, a `Predicate`, an `Entry`, or a
  `list[Entry]`.
- `field`: the name of the tag field. The first write creates the field,
  and clearing its last value removes it. Quail rejects source field names
  because source fields never change.
- `value`: `bool`, `int`, `float`, `str`, `list`, or `dict` (JSON-like), or
  `None` to clear, or an `Expression`, evaluated per entry.

Each call determines its targets and values before writing anything. If a
predicate reads the field you're updating, it sees the values from before
the call. Later lines in the cell see the new values. `tag` always replaces
the value. For multi-label coding, either keep one boolean field per label
(`tag(p, "topic:billing", True)`) or read, extend, and rewrite the list.

```python
tag(billing, "topic", "billing")
tag(retrieve(rank=score, limit=40), "shortlist", True)
tag(None, "characters", Field("body").length())
tag(Field("topic") == None, "topic", "uncoded")
tag(billing, "topic", None)                       # clear
```

Tags belong to the current session. Other sessions on the same dataset
can't see them. If you lose the kernel, you lose your variables but keep
your tags. Feel free to try a provisional label, read a sample, and revise
it. You can also tag entries in a Python loop
(`for e in retrieve(...): tag(e, ...)`). All the writes share the cell's
transaction.

### `fields`

```python
fields() -> list[FieldInfo]
```

Returns `FieldInfo(name, kind, present)` for each field. The `kind` is
either `"source"` or `"tag"`. The `present` count tells you how many entries
have a non-`None` value.

## Entries

`retrieve` returns `Entry` objects. An `Entry` is a read-only view of one
row. It shows the source cells and the current session's tags, including
writes made earlier in the same cell.

```python
e = retrieve(limit=1)[0]
e.id                       # the same as e["id"]
e["body"]                  # a cell; None when blank; KeyError for an unknown name
e[Field("body").length()]  # any expression, evaluated for this entry
e.score                    # the rank value when retrieved with rank=, else None
dict(e), e.items(), "topic" in e
```

Printing an entry shows its cells with long text shortened and the full
length noted. Print `e.id` and specific cells when you want stable output.

## Search

Call either search method on a `Field` to get a `number` expression. You
can use it to filter and rank entries or combine it with other numeric
expressions. You can't search the `id` field.

### `.lexical(query)`

This method scores how well the cell matches `query` using BM25. Enter plain
words or put a phrase in double quotes to require adjacency. There are no other
operators, and a query must contain at least one word. Words are stemmed,
so `parking` matches `parked`.

Unquoted punctuation separates words, so `front-desk` searches for either
word. Both `"front-desk"` and `"front desk"` require adjacent words and
match either spelling in the source. Colons have no special meaning for
column selection. Matching ignores case and folds common Latin diacritics,
so `cafe` matches `café`.

The score is `None` for a blank cell and `0` for a nonblank cell with no
match. It's greater than `0` when any unquoted query word or complete quoted
phrase matches. Use `> 0` to find matches. Higher BM25 scores indicate
closer matches. Scores are relative to the whole field, so you can't
compare them across fields or datasets.

```python
count(Field("body").lexical("parking permit") > 0)
retrieve(rank=Field("body").lexical('"front desk"'), limit=10)
```

### `.semantic(query)`

This method uses the dataset's embedding model to compute the cosine
similarity between the whole cell and `query`. A higher score means the
two are closer in meaning. There's no built-in match threshold, so read
the results to choose one. Blank and empty cells score `None`. If a cell
is too long for the model, Quail raises an error without truncating the
text. If you're interested in individual passages, split long texts into
shorter rows before importing them.

`query` is text. To find more entries like one you've already read, pass
the cell's text directly to the method, as in
`Field("body").semantic(e["body"])`.

```python
similar = Field("body").semantic("the office closes before I finish work")
retrieve(rank=similar, limit=10)
```

The first semantic search on a field embeds every distinct value of that
field once. On a large dataset, this can take minutes. Quail reports
progress on stderr. Later searches on that field and repeated queries
reuse the work. Sharing vectors through Git can speed up the first search
too (see [Sharing work](#sharing-work)).

Lexical and semantic scores use different scales. If you add them together,
review the top results to decide how much weight to give each score.

### Configuring semantic search

Semantic search needs an embedding model. Locally, choose one at import
(`--embed ollama/embeddinggemma --embed-revision v1`) or in `quail.toml`.
For an existing dataset, edit its table and keep its source and ID settings.
Here's how the table for `notes` from the first study would look.

```toml
[datasets.notes]
source = "notes.csv"
embed = "ollama/embeddinggemma"
embed_revision = "v1"
```

Import registers new datasets, so don't re-import `notes` or add a second
`[datasets.notes]` table. This example uses Ollama at `http://127.0.0.1:11434`.
For another Ollama server, set `base_url` under `[providers.ollama]`.

For an OpenAI-compatible endpoint, set the dataset's `embed` to
`"openai/MODEL"`, replacing `MODEL` with the model name. Then add or
edit the provider settings below.

```toml
[providers.openai]
base_url = "https://your-provider.example/v1"
api_key = "env:OPENAI_API_KEY"
```

Replace the URL with the endpoint's base URL. Export `OPENAI_API_KEY` before
starting the session. Keep only the environment variable reference in the
manifest. Omit `api_key` if the endpoint needs no credentials. The provider
must have the selected model available whenever Quail needs to compute
missing embeddings.

The revision identifies the model weights and embedding behavior, including
preprocessing. Update it whenever either changes. Quail keeps vectors from
different revisions separate. After changing the configuration, close the
session with `quail exec SESSION --close`. The next exec opens it with the
new settings. Resetting a live kernel keeps its current configuration.
If you haven't configured an embedding model, `.semantic()` raises an error
with a hint. Use `quail info` to check whether a model is configured.

## Reusable Python

You can extend Quail with ordinary Python, using the libraries and
following the restrictions described in [Cells](#cells). Within the same
kernel, you can reuse code in later cells. For example, you might wrap the
verbs in a class or function, store a coding scheme in a dictionary of
predicates, or write a loop to tag entries one at a time.

```python
class Theme:
    def __init__(self, field, query):
        self.score = Field(field).lexical(query)

    def matches(self, within=None):
        matched = self.score > 0
        return matched if within is None else matched & within

    def sample(self, within=None, limit=10):
        return retrieve(self.matches(within), rank=self.score, limit=limit)

parking = Theme("body", "parking permit")
review = parking.matches(Field("body").length() >= 20)
```

```python
# a later cell
print(count(review))
tag(review, "topic:parking", True)
parking.sample(limit=3)
```

Variables last only as long as the kernel. Save any helpers you want to
keep in a script in the study, then resubmit them as a cell after a restart.

## An example session

Suppose you are exploring parking concerns in a staff survey. The following
cells assume an open session with survey responses in `body`, a `dept`
field, and [semantic search configured](#configuring-semantic-search).

Start by checking the dataset's fields, its size, and a few entries.

```python
# cell 1: look
print(fields())     # every field: name, kind ("source" or "tag"), present count
print(count())      # entries in the dataset
retrieve(limit=3)   # three entries in import order
```

Field names vary by dataset, so check them before assuming a schema. Blank cells
are `None`. Every dataset has an `id` field.

```python
# cell 2: the shape of one column
count(by=Field("dept"))
```

```python
# cell 3: find a theme two ways
kw  = Field("body").lexical("parking permit lot") > 0
sem = Field("body").semantic("no place to park near the building")
print(count(kw))
for e in retrieve(where=sem != None, rank=sem, limit=8):
    print(e.id, round(e.score, 3), e["body"][:120])
```

```python
# cell 4: code the theme, then inspect the counts
# 0.55 is illustrative; choose a cutoff for this corpus and model after inspection.
parking = kw | (sem > 0.55)
tag(parking, "topic", "parking")
count(by=Field("topic"))
```

```python
# cell 5: read the disagreements between the two signals
only_kw = kw & ~(sem > 0.55)
only_sem = (sem > 0.55) & ~kw
for e in retrieve(only_kw, limit=5):
    print("keyword only", e.id, e["body"][:200])
for e in retrieve(only_sem, limit=5):
    print("semantic only", e.id, e["body"][:200])
```

```python
# cell 6: a derived number, then statistics in plain Python
tag(None, "characters", Field("body").length())
lengths = [n for n in values(Field("characters")) if n is not None]
statistics.quantiles(lengths, n=4)
```

If cell 4 raised an ordinary exception after assigning `parking`, the tags
would revert to their state after cell 3, but `parking` would remain defined.

## IDs and source edits

`e.id` identifies an entry. It comes from the CSV's `id` column or the
column you specified with `--id` at import. Quail stores tags by ID, so
they follow their entries when you edit the CSV and resume the session.

If you remove an entry, Quail hides its tags and reports them as orphans.
If the entry returns, so do its tags. New entries start
untagged. Quail doesn't re-examine edited text for you. When you reopen
the session, Quail warns you that the source has changed so you can
review the affected work.

If the CSV has no ID column, Quail generates IDs in file order
(`row-000001`, ...). These IDs are meaningful only for that version of the
file. To continue a session across edits, write the original IDs into an
explicit `id` column before you edit or reorder the rows. Tags follow
those stable IDs. Numbering rows after reordering them won't preserve their
identity. As long as the IDs are generated, you can open an existing
session only with its original source version.

## Sharing work

Use your own Git tools to commit and share the study directory, including
the manifest, source CSVs, session logs, and any `warm/` files. Git ignores
`.quail/`, which holds disposable indexes, local locks, and runtime sockets.
Quail never runs Git.

Agents can work in parallel in separate sessions. Each agent pushes a
separate log file, so the files merge without conflict. When one agent
picks up another's session, it adds a new log file to that session. Two
agents can even continue the same session on separate machines. Git merges
their files, and Quail replays them in a fixed order, but it doesn't resolve
disagreements. Give independent coding passes their own sessions, or fork
one from the other, and compare the exports.

You can share semantic vectors the same way. Run `quail warm notes --field body`
to embed a field before anyone searches it. With `--shard 1/4` through `4/4`,
four workers can each embed a quarter and commit the resulting `warm/` files.
A fresh clone uses whichever parts are available. A regular search fills in
the rest, so warming is optional.

Before editing source CSVs or pulling changes to source, logs, or `warm/`
files, close affected sessions with `quail exec SESSION --close`.
The next exec opens the updated study. A live kernel keeps its source
snapshot and synchronized history. Quail discovers new pack paths when
you open the session. Resetting the kernel keeps the same source snapshot
and configuration. To pick up changes, close and reopen the session.
You'll lose your Python variables, so resubmit any saved helper definitions.

## Errors and restarts

Every Quail error is a `QuailError` with a message and, when there is an
obvious fix, a hint. If you make a mistake building an expression, Quail
raises the error on the line that builds it. Ordinary Python exceptions
keep their type and message. For a normal cell error, read the traceback,
fix the cell, and run it again.

If a cell runs out of CPU or wall time, it fails without committing any
tags, even if you catch the interrupt. If Quail replaces the kernel, it
reports the replacement in the diagnostics and in JSON through
`kernel_restarted` or `reset`. This can happen if the kernel runs out
of memory, ignores the interrupt, or exits unexpectedly. Resetting the
kernel also replaces it.

When Quail replaces the kernel, you lose your variables but keep every
committed tag. If the process dies abruptly, you may also lose output
still buffered in the kernel. Resubmit your helper definitions and continue.
Quail never automatically reruns a cell.

If you lose a command's response or get a host persistence error, an
accepted cell may still be running or may already have committed its
changes. Interrupting the client doesn't cancel the cell. If the client
is still running, keep reading its output until you get the result.
Otherwise, use `quail info --json` to check the local
runtime state. A live host reports the current or most recently completed
run and cell.

Look for the corresponding record under `sessions/SESSION/log/`, checking
its run, cell number, and submitted code before deciding whether to resubmit.
Completed results stay in the log even if the client disconnects.
If the host has stopped, the next exec restores tags in a fresh kernel and
reports that the Python working state is empty. A missing response doesn't
necessarily mean the cell failed. Quail never retries it automatically.

If you accidentally shadow a verb (for example, with `count = 0`), you
can still access the original functions as `quail.count`, `quail.retrieve`,
and so on. To restore the name, run `count = quail.count`.

## Always true

These facts hold everywhere in Quail:

1. The source is frozen. Only tags change, and only for the session.
2. Absence is `None`. Value methods propagate it, and predicates return
   booleans. Comparisons with it are false except for `== None` and
   `!= None`. Missing values sort last.
3. Expressions are inert. Only the verbs and `entry[...]` read data.
4. A cell commits all its tag changes together or none at all. Ordinary
   exceptions leave Python assignments, mutations, and captured output
   intact. Replacing the kernel clears working memory.
5. Expressions and predicates have no truth value. Use `&`, `|`, and `~`
   for predicates and `== None` for blank cells.
6. No network, no files, no subprocesses. Otherwise, it's ordinary Python.

Go *explore*!
