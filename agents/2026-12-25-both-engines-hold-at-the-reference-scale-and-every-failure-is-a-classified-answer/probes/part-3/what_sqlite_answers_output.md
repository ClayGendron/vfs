# What SQLite answers

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, on SQLite 3.55.0, by [the probe](what_sqlite_answers.py).

## The run

```text
## a mount in an attached schema, today
first touch served
main {'page_size': 16384, 'journal_mode': 'wal', 'synchronous': 2, 'cache_size': -262144, 'mmap_size': 2147418112}
tenant {'page_size': 4096, 'journal_mode': 'wal', 'synchronous': 2, 'cache_size': -2000, 'mmap_size': 2147418112}
## a mount in an attached schema, settings sent with the schema
first touch served
main {'page_size': 16384, 'journal_mode': 'wal', 'synchronous': 2, 'cache_size': -262144, 'mmap_size': 2147418112}
tenant {'page_size': 16384, 'journal_mode': 'wal', 'synchronous': 2, 'cache_size': -262144, 'mmap_size': 2147418112}
settings sent to tenant over the calls Counter({'PRAGMA "tenant".synchronous = FULL': 2, 'PRAGMA "tenant".mmap_size = 8589934592': 2, 'PRAGMA "tenant".cache_size = -262144': 2})
## a schema nobody attached
today [('vfs.unavailable', True, 'Unavailable: First touch failed: unknown database "tenant"')]
## two storages on sqlite+aiosqlite:///file::memory:?cache=shared&uri=true
first touch of the first served
first touch of the second served
first Counter({'vfs.unavailable': 4})
second Counter({'served': 4})
one file seen by the other [('vfs.not_found', False, 'Not found')]
the second once the first is closed served
## two storages on sqlite+aiosqlite:///file:held?mode=memory&cache=shared&uri=true
first touch of the first served
first touch of the second served
first Counter({'served': 4})
second Counter({'vfs.unavailable': 4})
one file seen by the other served
the second once the first is closed served
## two storages on sqlite+aiosqlite:///file:/memx?vfs=memdb&uri=true
first touch of the first served
first touch of the second served
first Counter({'served': 4})
second Counter({'served': 4})
one file seen by the other served
the second once the first is closed served
## two storages on sqlite+aiosqlite:///file::memory:?uri=true
first touch of the first served
first touch of the second served
first Counter({'served': 4})
second Counter({'served': 4})
one file seen by the other [('vfs.not_found', False, 'Not found')]
the second once the first is closed served
## a write while another process's writer never lets go, the wait cut to nothing
[('vfs.conflict', True, ': write kept losing to concurrent changes: a retryable engine conflict outlived 4 attempts')] attempts 4
a read beside it served
## the driver's connection closed under a write, in memory
the write [('vfs.unavailable.backend', True, 'Backend unavailable: write failed: no active connection')] attempts 1
the next call finds the file written before [('vfs.unavailable', True, 'Unavailable: stat failed: no such table: vfs_entries')]
## the driver's connection closed under a write, in a file
the write [('vfs.unavailable.backend', True, 'Backend unavailable: write failed: no active connection')] attempts 1
the next call finds the file written before served
# under the prototype
## the driver's connection closed under a write, in memory
the write [('vfs.unavailable.backend', True, 'Backend unavailable: write failed: no active connection')] attempts 1
the next call finds the file written before [('vfs.unavailable', True, 'Unavailable: stat failed: no such table: vfs_entries')]
## the driver's connection closed under a write, in a file
the write served attempts 2
the next call finds the file written before served
```

