# Results

Every call returns an `Outcome` or a subclass of it. The `Outcome` is the envelope every answer shares: the `ops` that produced it and its `errors`, each a `ResultError`. What the verb found is on the subclass: a `Rows` holds rows, and a `Run` holds what a program printed.

An answer has no truth of its own. `bool()` of one raises `TypeError`, so `if answer:` cannot be written by mistake: `answer.success` says whether the call failed, and `len(answer)` says what an answer of rows found.

```python
from vfs import Outcome, ResultError, Row, Rows
```

::: vfs.Outcome

## An Answer of Rows

A verb that finds or changes entries answers with `Rows`, named with the row it holds: `Rows[EntryRow]`. Its `rows` is a tuple, so `sorted`, a slice and a comprehension order, cut and choose among them, and `filter` keeps the rows a function accepts.

```python
found = fs.glob("/docs/**/*.md")
newest = sorted(found.rows, key=lambda row: row.path)[:3]
files = found.filter(lambda row: row.kind == "file")
```

A payload is read back by the verb's own type, since that type names the row. A payload of the shape before this one, which held its rows under `observations`, is refused by name.

::: vfs.Rows

::: vfs.ResultError

## The Row of Each Verb

Each verb names the row its answer holds, and a row holds the facts of that verb and no other. Every row is a `Row`: it has a `path`.

| Verbs | Answer | What a row holds |
|---|---|---|
| `read`, `stat`, `ls`, `tree`, `glob` | `Rows[EntryRow]` | what is stored about an entry |
| `write`, `edit`, `chmod`, `mkdir`, `move`, `copy`, `delete`, `restore`, `destroy` | `Rows[Change]` | an entry row and the `status` of the change |
| `mkedge`, `rmedge` | `Rows[EdgeChange]` | the edge, and the `status` of the change |
| `grep` | `Rows[GrepHit]` | an entry row and the lines the pattern matched, or their count |
| `search` | `Ranking`, an answer of `SearchHit` rows | an entry row, its score and the regions that earned it |
| `traverse` | `Rows[Observation]` | an entry row and what the walk found of it |

```python
from vfs import Change, ChangeStatus, EdgeChange, EntryRow
from vfs import GrepHit, GrepLine
from vfs import Ranking, SearchHit, SearchRegion
```

```python
wrote = fs.write(path="/docs/a.md", content="alpha\n")
print([row.status for row in wrote.rows])
```

```text
['created']
```

A `grep` answers one `GrepHit` for each entry it matched. What a hit holds follows the `output_mode` of the call.

- In the mode `lines`, the default, `lines` holds one `GrepLine` for each matching line. A `GrepLine` has the `number` of the matching line and its `content`. With lines of context asked for, `start` and `end` bound the line and its context, and `content` is the text of them all.
- In the mode `count`, `count` holds how many lines matched.
- In the mode `files`, a hit holds neither. The row being there is the answer.

A hit of `grep` has no score.

```python
fs.write(
    path="/docs/b.md",
    content="Refund policy\nA refund is paid within 30 days.\n",
)
found = fs.grep("refund", paths=("/docs",))
for hit in found.rows:
    for line in hit.lines or ():
        print(f"{hit.path}:{line.number}:{line.content}")
counted = fs.grep("refund", output_mode="count")
print([(str(hit.path), hit.count) for hit in counted.rows])
```

```text
/docs/b.md:2:A refund is paid within 30 days.
[('/docs/b.md', 1)]
```

A `search` answers a `Ranking`. A `Ranking` is a `Rows` whose rows are `SearchHit` rows, best first.

A hit's `score` is how well the entry answers the query, and higher is better. Its `regions` are the parts of the entry that earned the score, best first. Each is a `SearchRegion`: the `start` and `end` lines of the part, its own `score`, and a `preview`, a few lines of it with the words of the query in bold.

The `Ranking` holds two fields of its own, and both describe the one search that made it.

- `legs` says what each leg did. A leg is one way a search finds entries: the lexical leg finds them by the words of the query, and the vector leg by its meaning. After a search over several mounts, `legs` holds what the merge did under `merge` and each mount's own legs under `mounts`.
- `lexical_stats` holds the counts a storage backend's lexical leg scored against: how many documents it holds, their average length, and how many of them hold each word of the query. A file system reads them to join the rankings of its mounts, and the answer it returns holds `None`.

```python
ranked = fs.search("refund policy")
best = ranked.rows[0]
print(best.path, best.score)
region = best.regions[0]
print(region.start, region.end, region.score)
print(region.preview)
print(ranked.legs["lexical"]["hits"])
```

```text
/docs/b.md 1.0
1 2 1.0
**Refund** **policy**
A **refund** is paid within 30 days.
1
```

Two answers of one row type join with `&` and `|`, by path: two rows of one path become one row that holds what either fetched. Between two row types `&` and `|` raise `TypeError`, since the joined row would be the row of neither verb. `-` reads the paths of its right side alone, so it takes an answer of any row type and keeps the left side's rows whole. A `Ranking` joined with `&`, `|` or `-` answers a plain `Rows[SearchHit]`: `legs` and `lexical_stats` describe one search, so a join carries neither.

```python
listed = fs.ls("/docs")
gone = fs.delete("/docs/a.md")
print((listed - gone).paths)
```

```text
('/docs/b.md',)
```

::: vfs.Row

::: vfs.EntryRow

::: vfs.Change

::: vfs.ChangeStatus

::: vfs.EdgeChange

::: vfs.GrepHit

::: vfs.GrepLine

::: vfs.SearchHit

::: vfs.SearchRegion

::: vfs.Ranking

## What a Program Returns

`cli` and `exec` return a `Run`: what was printed and how it exited. Its `success` says whether the line or the thing was run as written, and `exit_code` says how it fared, so a program that ran and exited 1 is `success=True` with `exit_code=1`. A `Run` holds no rows and has no length. `statuses` and `fuel_used` are a line's, and `exec` leaves them empty and 0. [The Shell](../shell.md) says how a line runs.

```python
from vfs import Run
```

::: vfs.Run

## What an Error Says

A `ResultError` names what went wrong with an `ErrorKind`, how much to trust the rest of the result with a `Severity`, and whether trying again can help with a `RetryClass`.

```python
from vfs import ErrorKind, RetryClass, Severity
```

::: vfs.ErrorKind

::: vfs.Severity

::: vfs.RetryClass
