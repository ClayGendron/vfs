# What one bad row and a full pool answer

Output of `what_one_bad_row_and_a_full_pool_answer.py`, run on 2026-12-25 against `0b0dbfda`, Postgres 16.16.

| Engine | 60 good rows and | errors | commits | every table |
|---|---|---|---|---|
| SQLite | write, a path under a file | [('vfs.wrong_kind', '/s/f0.txt')] | 0 | equal |
| SQLite | write if_absent, a path that exists | [('vfs.exists', '/s/f0.txt')] | 0 | equal |
| SQLite | write, a file over a directory | [('vfs.wrong_kind', '/s')] | 0 | equal |
| SQLite | edit, a file without the text | [('vfs.invalid', '/t/f0.txt')] | 0 | equal |
| SQLite | chmod, an absent path | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| SQLite | delete, an absent path | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| SQLite | restore, over a live path | [('vfs.exists', '/s/f0.txt')] | 0 | equal |
| SQLite | move, an absent source | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| SQLite | copy, an occupied destination | [('vfs.exists', '/t/f0.txt')] | 0 | equal |
| SQLite | mkedge, an absent target | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| Postgres | write, a path under a file | [('vfs.wrong_kind', '/s/f0.txt')] | 0 | equal |
| Postgres | write if_absent, a path that exists | [('vfs.exists', '/s/f0.txt')] | 0 | equal |
| Postgres | write, a file over a directory | [('vfs.wrong_kind', '/s')] | 0 | equal |
| Postgres | edit, a file without the text | [('vfs.invalid', '/t/f0.txt')] | 0 | equal |
| Postgres | chmod, an absent path | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| Postgres | delete, an absent path | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| Postgres | restore, over a live path | [('vfs.exists', '/s/f0.txt')] | 0 | equal |
| Postgres | move, an absent source | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |
| Postgres | copy, an occupied destination | [('vfs.exists', '/t/f0.txt')] | 0 | equal |
| Postgres | mkedge, an absent target | [('vfs.not_found', '/s/gone.txt')] | 0 | equal |

The pool PostgresStorage builds with no engine arguments: size 5, overflow 10, wait 30 s.
With size 2, overflow 1 and a wait of 1 s, three connections held, the next call is answered:
[('vfs.unavailable', True, 'Unavailable: stat failed: QueuePool limit of size 2 overflow 1 reached, connection timed out, timeout 1.00 (Background on this error at: https://sqlalche.me/e/20/3o7r)', {})]
After the three are returned: success True.
