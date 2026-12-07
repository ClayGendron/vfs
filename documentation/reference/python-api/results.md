# Results

Every call returns an `Outcome` or a subclass of it. The `Outcome` is the envelope every answer shares: the `ops` that produced it and its `errors`, each a `ResultError`. What the verb found is on the subclass: a `Result` holds rows, and a `Run` holds what a program printed.

An answer has no truth of its own. `bool()` of one raises `TypeError`, so `if answer:` cannot be written by mistake: `answer.success` says whether the call failed, and `len(answer)` says what an answer of rows found.

```python
from vfs import Outcome, Result, ResultError
```

::: vfs.Outcome

::: vfs.Result

::: vfs.ResultError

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
