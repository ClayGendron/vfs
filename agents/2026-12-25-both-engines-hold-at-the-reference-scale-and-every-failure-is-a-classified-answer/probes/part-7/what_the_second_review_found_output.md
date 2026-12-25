# What the second review found, on the trial

## M3: which failures mark, with a timeout of 10 s

- vfs.unavailable.backend after 2 s: `ls` marked=True, checks=0, the next one sent=False; `grep` marked=True, checks=1, the next one sent=False
- vfs.unavailable.backend after 0 s: `ls` marked=False, checks=0, the next one sent=True; `grep` marked=False, checks=0, the next one sent=True
- vfs.unavailable after 2 s: `ls` marked=True, checks=0, the next one sent=False; `grep` marked=True, checks=1, the next one sent=False
- vfs.unavailable after 0 s: `ls` marked=False, checks=0, the next one sent=True; `grep` marked=False, checks=0, the next one sent=True
- vfs.timeout after 2 s: `ls` marked=True, checks=0, the next one sent=False; `grep` marked=True, checks=1, the next one sent=False
- vfs.timeout after 0 s: `ls` marked=False, checks=0, the next one sent=True; `grep` marked=False, checks=0, the next one sent=True
- vfs.permission_denied after 2 s: `ls` marked=False, checks=0, the next one sent=True; `grep` marked=False, checks=0, the next one sent=True
- an exception after 2 s: `ls` marked=False, checks=0, the next one sent=True; `grep` marked=False, checks=0, the next one sent=True
- a `grep` cut by a line, whose check then fails after 2 s: ['vfs.timeout'], marked=True
- `tree` over a root that fails after 2 s: ['vfs.unavailable.backend'], sent={'stat': 1, 'grep': 0, 'tree': 1}; the next: ['vfs.unavailable.backend'], sent={'stat': 1, 'grep': 0, 'tree': 1}

## L5: `/m` is removed and another storage mounted there while a `grep` is out; both are dead, timeout 2 s

- the old call: ['vfs.timeout']; since then the old storage was asked 0 times, checks out=0, marks=0
- `ls` over the new one: ['vfs.timeout'], marked for the new storage=True

## L6: `/late` never answers, `/late/r/n` is well; a drain at `limit=1` beside the whole listing

- `tree` whole: ['/late', '/late/r', '/late/r/n', '/late/r/n/a.md', '/late/r/n/b.md'], records=[('vfs.timeout', '/late')]
  - drained in 122 pages: the same rows, each once: True, sources named=['/late']
- `glob` whole: ['/late', '/late/r', '/late/r/n', '/late/r/n/a.md', '/late/r/n/b.md'], records=[('vfs.timeout', '/late')]
  - drained in 119 pages: the same rows, each once: True, sources named=['/late']

## M3: a Postgres mount over asyncpg whose peer goes silent; it gives up on a connect after 3 s

The mount's timeout is 6 s and each line has 4 s. Each grep is sent after the check of the one before has ended.

- grep 1: ['vfs.timeout'], connects before its answer=1, marked after the check=True
- grep 2: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- grep 3: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- grep 4: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- grep 5: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- the mark taken away, then two `ls`: ['vfs.unavailable'], marked=True; ['vfs.unavailable.backend'], connects=1
- the peer is back: rows=1, [], late calls left=0

## M3: a Postgres mount over psycopg whose peer goes silent; it gives up on a connect after 3 s

The mount's timeout is 6 s and each line has 4 s. Each grep is sent after the check of the one before has ended.

- grep 1: ['vfs.timeout'], connects before its answer=1, marked after the check=True
- grep 2: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- grep 3: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- grep 4: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- grep 5: ['vfs.unavailable.backend'], connects before its answer=0, marked after the check=True
- the mark taken away, then two `ls`: ['vfs.unavailable'], marked=True; ['vfs.unavailable.backend'], connects=1
- the peer is back: rows=1, [], late calls left=0
