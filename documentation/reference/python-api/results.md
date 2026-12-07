# Results

Every call returns a `Result`. A failure is carried on it as a `ResultError`.

```python
from vfs import Result, ResultError
```

::: vfs.Result

::: vfs.ResultError

## What a Line Returns

`cli` returns a `LineResult`: a `Result` that also carries what the line printed and how its commands fared. Its `success` says whether the line ran to its end; `exit_code` and `statuses` say how its commands exited. [The Shell](../shell.md) says how a line runs.

```python
from vfs import LineResult
```

::: vfs.LineResult

## What a Program Returns

`exec` returns an `ExecResult`: a `Result` that also carries what the thing at the path printed and its exit status. Its `success` says whether the thing was run, and `exit_code` says how it fared, so a program that ran and exited 1 is `success=True` with `exit_code=1`.

```python
from vfs import ExecResult
```

::: vfs.ExecResult

## What an Error Says

A `ResultError` names what went wrong with an `ErrorKind`, how much to trust the rest of the result with a `Severity`, and whether trying again can help with a `RetryClass`.

```python
from vfs import ErrorKind, RetryClass, Severity
```

::: vfs.ErrorKind

::: vfs.Severity

::: vfs.RetryClass
