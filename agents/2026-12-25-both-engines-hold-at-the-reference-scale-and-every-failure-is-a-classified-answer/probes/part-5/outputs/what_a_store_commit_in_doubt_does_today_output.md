# Output of `what_a_store_commit_in_doubt_does_today.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16.

```
## sqlite
commit, reply lost:                  commits run=1 rows added=1 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
commit, lost with a retryable code:  commits run=2 rows added=2 answer='returned'
record_after, reply lost:            commits run=1 rows added=1 answer=('vfs.unavailable', False, "Unavailable: the change is committed, and the kernel's record of it was not written: Backend un")
claim, lost with a retryable code:   commits run=1 rows added=0 answer=ClaimConflictError("call id '01J00000000000000000000001' is already claimed")
flush of 3 keyless and 3 keyed rows, code None: commits run=2 keyless rows=6 keyed rows=3 dropped=0
flush of 3 keyless and 3 keyed rows, code 40001: commits run=2 keyless rows=6 keyed rows=3 dropped=0
## asyncpg
commit, reply lost:                  commits run=1 rows added=1 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
commit, lost with a retryable code:  commits run=1 rows added=1 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
record_after, reply lost:            commits run=1 rows added=1 answer=('vfs.unavailable', False, "Unavailable: the change is committed, and the kernel's record of it was not written: Backend un")
claim, lost with a retryable code:   commits run=1 rows added=0 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
flush of 3 keyless and 3 keyed rows, code None: commits run=2 keyless rows=6 keyed rows=3 dropped=0
flush of 3 keyless and 3 keyed rows, code 40001: commits run=2 keyless rows=6 keyed rows=3 dropped=0
## psycopg
commit, reply lost:                  commits run=1 rows added=1 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
commit, lost with a retryable code:  commits run=1 rows added=1 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
record_after, reply lost:            commits run=1 rows added=1 answer=('vfs.unavailable', False, "Unavailable: the change is committed, and the kernel's record of it was not written: Backend un")
claim, lost with a retryable code:   commits run=1 rows added=0 answer=('vfs.unavailable.backend', True, 'Backend unavailable: kernel store failed: the connection was lost')
flush of 3 keyless and 3 keyed rows, code None: commits run=2 keyless rows=6 keyed rows=3 dropped=0
flush of 3 keyless and 3 keyed rows, code 40001: commits run=2 keyless rows=6 keyed rows=3 dropped=0
```
