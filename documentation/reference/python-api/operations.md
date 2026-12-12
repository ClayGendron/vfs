# Operations

The types that name an operation and carry the arguments of one.

```python
from vfs import CaseMode, EditOperation, GrepOutputMode, Op
from vfs import AuthoredProvenance, ByteRange, TwoPathOperation
```

## Operation Names

An `Op` is the name of one operation, such as `read` or `write`. `deny_ops` and `capabilities()` use these names.

::: vfs.Op

## Arguments

`edit` takes an `EditOperation` for each change, and `move` and `copy` take a `TwoPathOperation` for each pair of paths. `grep` takes a `CaseMode` and a `GrepOutputMode`, and `mkedge` an `AuthoredProvenance`. `read` takes a `ByteRange` to read only the bytes `[offset, offset + length)` of each body; each row it serves then says in `range_start` and `range_length` which bytes it holds.

::: vfs.EditOperation

::: vfs.TwoPathOperation

::: vfs.ByteRange

::: vfs.CaseMode

::: vfs.GrepOutputMode

::: vfs.AuthoredProvenance
