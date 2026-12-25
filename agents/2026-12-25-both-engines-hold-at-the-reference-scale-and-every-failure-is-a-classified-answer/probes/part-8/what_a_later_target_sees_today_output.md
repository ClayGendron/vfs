# Output of `what_a_later_target_sees_today.py`

Run on 2026-12-25 against `0b0dbfda`. Postgres 16.16 where the probe names it.

before a delete of /a/x and then /a with cascade=False: {'/': 2, '/a': 1, '/a/x': 1}
   ok {'/': 3, '/a (deleted)': 3, '/a/x (deleted)': 2}
before /a/x -> /d/x and then /d -> /e in one move: {'/': 2, '/a': 1, '/a/x': 1, '/d': 1}
   ok {'/': 4, '/a': 2, '/e': 3, '/e/x': 2}
the same move with the vid /d had before the call: [('vfs.conflict', '/d', '38527e3ebe333f909b73')]
before two files move from /a to /d, and one renames inside /d: {'/': 2, '/a': 1, '/a/x': 1, '/a/y': 1, '/d': 1}
   ok {'/': 2, '/a': 3, '/d': 5, '/d/y': 2, '/d/z': 3}
delete of one file: ok, 25 statements, 1 of them the lock row
move of one file: ok, 38 statements, 1 of them the lock row
copy of one file: ok, 39 statements, 1 of them the lock row
restore of one file: ok, 29 statements, 1 of them the lock row
destroy of one file: ok, 36 statements, 1 of them the lock row
