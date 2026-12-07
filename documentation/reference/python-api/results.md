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
| `grep`, `search`, `traverse` | `Rows[Observation]` | an entry row and what the verb found |

```python
from vfs import Change, ChangeStatus, EdgeChange, EntryRow
```

```python
wrote = fs.write(path="/docs/a.md", content="alpha\n")
print([row.status for row in wrote.rows])
```

```text
['created']
```

Two answers of one row type join with `&` and `|`, by path: two rows of one path become one row that holds what either fetched. Between two row types `&` and `|` raise `TypeError`, since the joined row would be the row of neither verb. `-` reads the paths of its right side alone, so it takes an answer of any row type and keeps the left side's rows whole.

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
