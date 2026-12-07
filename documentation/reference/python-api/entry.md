# Entry

An `Entry` is the full record of one file or directory. An `Observation` is what a `traverse` returns about an entry: an [entry row](results.md#vfs.EntryRow) and what the walk found of it. An `Edge` is a typed link from one entry to another. What a `grep` or a `search` returns about an entry is on [Results](results.md): a [`GrepHit`](results.md#vfs.GrepHit) and a [`SearchHit`](results.md#vfs.SearchHit).

```python
from vfs import Edge, Entry, Observation
```

::: vfs.Entry

::: vfs.Observation

::: vfs.Edge

## Field Types

These are the types of some of an entry's fields. A `Vid` is on every row a call returns with a version: it names that file or directory at that version, and it changes when the version does. It is compared and never taken apart. A `write`, `edit`, `delete`, `move` or `restore` that passes a row's vid back as `if_vid` lands only while the row still has that vid. `ABSENT`, given where a vid is given, requires that nothing is at the path.

```python
from vfs import ContentHash, ObjectKind, RenderStatus, Source
from vfs import ABSENT, Vid
```

::: vfs.ObjectKind

::: vfs.Source

::: vfs.ContentHash

::: vfs.Vid

::: vfs.ABSENT

::: vfs.RenderStatus
