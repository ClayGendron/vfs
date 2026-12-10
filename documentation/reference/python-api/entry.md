# Entry

An `Entry` is the full record of one file or directory. An `Edge` is a typed link from one entry to another.

What a call returns about an entry is a row, and the rows are on [Results](results.md). A `read` or a listing returns an [`EntryRow`](results.md#vfs.EntryRow), a `grep` a [`GrepHit`](results.md#vfs.GrepHit) and a `search` a [`SearchHit`](results.md#vfs.SearchHit). A `traverse` returns a [`Node`](results.md#vfs.Node) for each entry it reached and an [`EdgeRow`](results.md#vfs.EdgeRow) for each edge.

```python
from vfs import Edge, Entry
```

::: vfs.Entry

::: vfs.Edge

## Field Types

These are the types of some of an entry's fields. A `Vid` is on every row a call returns with a version: it names that file or directory at that version, and it changes when the version does. It is compared and never taken apart. A `write`, `edit`, `delete`, `move`, `copy`, or `restore` that passes a row's vid back as `if_vid` (or `if_dest_vid` on a replacing `move` or `copy`) lands only while the row still has that vid. `ABSENT`, given where a vid is given, requires that nothing is at the path.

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
