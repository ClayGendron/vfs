# Output of `what_a_cancelled_pass_and_a_queued_call_leave.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16.

```
## sqlite
writer commits of the pass: 16
cancelled at mutate:before-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 2: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 15: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 16: | cancelled | lease held | next: vfs.conflict
cancelled at mutate:after-commit 1: | cancelled | lease held | next: vfs.conflict
cancelled at mutate:after-commit 2: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 15: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 16: | cancelled | lease free | next: ran
queue today:            queued=True back while the connection is held=False checked out after=0 next read=True
queue left with caller: queued=True back while the connection is held=True checked out after=0 next read=True
## asyncpg
writer commits of the pass: 16
cancelled at mutate:before-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 2: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 15: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 16: | cancelled | lease held | next: vfs.conflict
cancelled at mutate:after-commit 1: | cancelled | lease held | next: vfs.conflict
cancelled at mutate:after-commit 2: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 15: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 16: | cancelled | lease free | next: ran
queue today:            queued=True back while the connection is held=True checked out after=0 next read=True
queue left with caller: queued=True back while the connection is held=True checked out after=0 next read=True
## psycopg
writer commits of the pass: 16
cancelled at mutate:before-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 2: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 15: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 16: | cancelled | lease held | next: vfs.conflict
cancelled at mutate:after-commit 1: | cancelled | lease held | next: vfs.conflict
cancelled at mutate:after-commit 2: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 15: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 16: | cancelled | lease free | next: ran
queue today:            queued=True back while the connection is held=True checked out after=0 next read=True
queue left with caller: queued=True back while the connection is held=True checked out after=0 next read=True
## sqlite, the lease as the spec decides it
cancelled at mutate:before-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 16: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 16: | cancelled | lease free | next: ran
## asyncpg, the lease as the spec decides it
cancelled at mutate:before-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 16: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 16: | cancelled | lease free | next: ran
## psycopg, the lease as the spec decides it
cancelled at mutate:before-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 1: | cancelled | lease free | next: ran
cancelled at mutate:before-commit 16: | cancelled | lease free | next: ran
cancelled at mutate:after-commit 16: | cancelled | lease free | next: ran
```
