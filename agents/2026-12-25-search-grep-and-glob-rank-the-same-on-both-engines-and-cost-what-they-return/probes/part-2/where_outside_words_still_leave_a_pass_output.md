# Where outside words still leave a pass

Output of this probe at `0b0dbfda`, on SQLite files.

## A first touch that fails inside the pass

- answered, success=False
- vfs.unavailable error message='Unavailable: First touch failed: file is not a database' data={'vfs.engine_error': {'dialect': 'sqlite', 'code': 26, 'name': 'SQLITE_NOTADB'}}

## A commit in doubt

- answered, success=False
- vfs.unavailable.in_doubt error message='Outcome unknown: rebuild failed at its commit: driver text' data=None

## The reclaim of kept answers, its statement refused by the driver

- answered, success=True
- vfs.unavailable warning message='Unavailable: the retention pass ran, and the expired answers were not all removed: Unavailable: rebuild failed: no such table: no_such_table' data=None

## A provider whose estimate_tokens raises

- RAISED ValueError: disallowed special token in 'ZEBRA salary 90000'
- coroutines never awaited: 0

## The same after 300 other texts, in requests of 100

- RAISED ValueError: disallowed special token in 'ZEBRA salary 90000'
- coroutines never awaited: 2

## A deleted file under a hidden folder

- rungs_at as written: {'/hr/pay.md': 'none', '/.vfs/trash/hr/pay.md': 'read_write'}
- address_of(path).stored: ['/hr/pay.md', '/hr/pay.md']
- rungs_at there: {'/hr/pay.md': 'none'}
