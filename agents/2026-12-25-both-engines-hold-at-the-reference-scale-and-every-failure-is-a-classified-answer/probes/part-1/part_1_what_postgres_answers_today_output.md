# What part_1_what_postgres_answers_today.py printed

Run on 2026-12-25 against `dev` at `0b0dbfda`, by [the probe beside this page](part_1_what_postgres_answers_today.py), on Postgres 16.16 with pgvector 0.8.0, asyncpg and psycopg.

```text
## a connect the server refuses, at first touch and later
postgresql+asyncpg wrong password RAISED asyncpg.exceptions.InvalidPasswordError
postgresql+asyncpg missing database RAISED asyncpg.exceptions.InvalidCatalogNameError
postgresql+asyncpg connection limit RAISED asyncpg.exceptions.TooManyConnectionsError
postgresql+asyncpg no such host port answered [('vfs.unavailable', True)] [None]
postgresql+psycopg wrong password answered [('vfs.unavailable', True)] [None]
postgresql+psycopg missing database answered [('vfs.unavailable', True)] [None]
postgresql+psycopg connection limit answered [('vfs.unavailable', True)] [None]
postgresql+psycopg no such host port answered [('vfs.unavailable', True)] [None]
postgresql+asyncpg first write answered [] []
postgresql+asyncpg read 0 after the login is withdrawn answered [('vfs.unavailable.backend', True)] [None]
postgresql+asyncpg read 1 after the login is withdrawn RAISED asyncpg.exceptions.InvalidAuthorizationSpecificationError
postgresql+asyncpg read 2 after the login is withdrawn RAISED asyncpg.exceptions.InvalidAuthorizationSpecificationError
postgresql+psycopg first write answered [] []
postgresql+psycopg read 0 after the login is withdrawn answered [('vfs.unavailable.backend', True)] [{'dialect': 'postgresql', 'sqlstate': '57P01'}]
postgresql+psycopg read 1 after the login is withdrawn answered [('vfs.unavailable', True)] [None]
postgresql+psycopg read 2 after the login is withdrawn answered [('vfs.unavailable', True)] [None]
## what waits while a batch delete is held after its reads
{'delete': 'waits', 'restore': 'waits', 'move': 'waits', 'copy': 'waits', 'write': 'returned', 'edit': 'returned', 'chmod': 'returned', 'read': 'returned', 'tree': 'returned', 'grep': 'returned'}
{'delete': 'answered [] []', 'restore': 'answered [] []', 'move': 'answered [] []', 'copy': 'answered [] []', 'write': 'answered [] []', 'edit': 'answered [] []', 'chmod': 'answered [] []', 'read': 'answered [] []', 'tree': 'answered [] []', 'grep': "answered [('vfs.invalid.unindexable_pattern', False)] [None]"}
## eight batches of creates under the same 500 directories, each in an order of its own
trial 0 Counter({'answered [] []': 8}) engine errors so far {}
trial 1 Counter({'answered [] []': 8}) engine errors so far {}
trial 2 Counter({'answered [] []': 8}) engine errors so far {}
trial 3 Counter({'answered [] []': 8}) engine errors so far {}
postgresql+asyncpg idle cut, read answered [] []
postgresql+asyncpg cut at write:before-apply answered [('vfs.unavailable.backend', True)] [None] tries 1
postgresql+asyncpg cut at mutate:before-commit answered [('vfs.unavailable.in_doubt', False)] [None] tries 1
postgresql+asyncpg cut at mutate:after-commit answered [] [] tries 1
postgresql+psycopg idle cut, read answered [] []
postgresql+psycopg cut at write:before-apply answered [('vfs.unavailable.backend', True)] [{'dialect': 'postgresql', 'sqlstate': '57P01'}] tries 1
postgresql+psycopg cut at mutate:before-commit answered [('vfs.unavailable.in_doubt', False)] [None] tries 1
postgresql+psycopg cut at mutate:after-commit answered [] [] tries 1
## a database made with SQL_ASCII
write answered [] []
read answered [] []
grep answered [('vfs.invalid.unindexable_pattern', False)] [None]
read (0, 3) answered [('vfs.unavailable', True)] [{'dialect': 'postgresql', 'sqlstate': '22021'}]
read (1, 3) answered [('vfs.unavailable', True)] [{'dialect': 'postgresql', 'sqlstate': '22021'}]
read (0, 4) answered [('vfs.unavailable', True)] [{'dialect': 'postgresql', 'sqlstate': '22021'}]
```
