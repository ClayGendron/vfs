# What rewritten files count, and a walk staged on SQLite

Output of [what_a_store_of_rewritten_files_counts.py](what_a_store_of_rewritten_files_counts.py) at `0b0dbfda`, run on 2026-12-25, over a temporary SQLite store.

- after the first rebuild: n_docs 30 for the system, 30 for a partial caller; vector hits 30 and 30
- after five rewrites, each refreshed: n_docs 180 for the system, 30 for a partial caller; vector hits 30 and 30
- after a second rebuild: n_docs 30 for the system, 30 for a partial caller; vector hits 30 and 30
- a walk's shape sent to SQLite: [True] say a syntax error: ['kind=<ErrorKind.unavailable: \'vfs.unavailable\'> message=\'Unavailable: search failed: near "FETCH": syntax error\' severity=<Severity.error: \'error\'> path=None source=None data={\'vfs.engine_error\': {\'dialect\': \'sqlite\', \'code\': 1, \'name\': \'SQLITE_ERROR\'}} retrya']
- with the shape replaced: success True, approximate [True], rows 10
