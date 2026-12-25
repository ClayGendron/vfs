# Output of `what_each_column_of_the_engine_table_reads.py`

Run on 2026-12-25 at `0b0dbfda`. No storage was connected.

```
vfs does not support the 'vfsfloor' SQL dialect: it is served the generic floor, without search, and is fit for testing only. vfs supports SQLite and Postgres.
SQLite {'class': 'SQLiteStorage', 'exported by vfs': True, 'dialect': 'sqlite', 'profile': 'sqlite', 'declared list budget': 32766, 'paths in one statement': 32668, 'withheld': []}
PostgreSQL {'class': 'PostgresStorage', 'exported by vfs': True, 'dialect': 'postgresql', 'profile': 'postgresql', 'declared list budget': 65535, 'paths in one statement': 32668, 'withheld': []}
Any other database {'class': 'DatabaseStorage', 'exported by vfs': True, 'dialect': 'vfsfloor', 'profile': 'generic', 'declared list budget': 1000, 'paths in one statement': 1000, 'withheld': ['accept_body', 'search']}
```
