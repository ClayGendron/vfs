# What the drawn page sees of a change

Run on 2026-12-25 against `0b0dbfda`, Python 3.13.

Each case edits a copy of `src/vfs`, which is both read and imported.

```text
the page drawn twice from one source is the same: True

a field of a row removed: 1 removed, 0 added
    -EntryRow.range_verified: bool | None = None

an error kind's word changed: 1 removed, 1 added
    -ErrorKind.read_only = 'vfs.read_only'
    +ErrorKind.read_only = 'vfs.readonly'

an argument renamed on every face, mkdir's parents: 4 removed, 4 added
    +VirtualFileSystem.add_mount(*, ancestors: bool = False)
    -VirtualFileSystem.add_mount(*, parents: bool = False)
    +VirtualFileSystem.mkdir(*, ancestors: bool = False)
    -VirtualFileSystem.mkdir(*, parents: bool = False)
    +VirtualFileSystem.restore(*, ancestors: bool = False)
    -VirtualFileSystem.restore(*, parents: bool = False)

a name taken out of vfs.storage alone: 1 removed, 0 added
    -TRAIT_VALUES: Final[dict[str, frozenset[str]]] = {'grep_tier': frozenset({'indexed', 'scan'}), 'grep_staleness': frozenset({'none', 'overlay'}), 'sea

a column renamed: 1 removed, 1 added
    -vfs_rights_history.previous_level
    +vfs_rights_history.previous_level_renamed

the value of a constant that is a default: 9 removed, 9 added
    -AsyncSession.traverse(*, limit: int | None = 128)
    +AsyncSession.traverse(*, limit: int | None = 64)
    -AsyncToolContext.traverse(*, limit: int | None = 128)
    +AsyncToolContext.traverse(*, limit: int | None = 64)
    -AsyncVirtualFileSystem.traverse(*, limit: int | None = 128)
    +AsyncVirtualFileSystem.traverse(*, limit: int | None = 64)

the running package beside the source: {'functions': 499, 'constructors': 109}, 0 differ
```
