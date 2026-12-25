# What the kept statements of a format make again

Postgres is 16.16, under asyncpg.

- a file of the three lists is 44268 bytes of JSON
- statements that hold a semicolon inside, so that a file cut at semicolons would break: [0, 1, 1]
- statements that hold a percent sign: [0, 0, 0]

## SQLite

- a new store holds, by sort: {'table': 34, 'autoincrement': 34, 'column': 237, 'index': 37, 'unique': 5, 'check': 7}
- the kept meta row holds this build's number: True
- 72 kept statements ran one at a time; what differs from a new store: []
- with one index dropped, and so after a step of no statements: ['index ix_vfs_entries_live_name']
- after a step that makes it again: []
- with a column no new store has: ['column vfs_lock.note']
- with it dropped again: []

## Postgres

- a new store holds, by sort: {'table': 34, 'column': 237, 'constraint': 46, 'index': 76, 'range': 1}
- the kept meta row holds this build's number: True
- 75 kept statements ran one at a time; what differs from a new store: []
- with one index dropped, and so after a step of no statements: ['index ix_vfs_entries_live_name']
- after a step that makes it again: []
- with a column no new store has: ['column vfs_lock.note']
- with it dropped again: []

## Postgres, a native vector column

- a new store holds, by sort: {'table': 34, 'column': 237, 'constraint': 46, 'index': 77, 'range': 1}
- the kept meta row holds this build's number: True
- 76 kept statements ran one at a time; what differs from a new store: []
- with one index dropped, and so after a step of no statements: ['index ix_vfs_entries_live_name']
- after a step that makes it again: []
- with a column no new store has: ['column vfs_lock.note']
- with it dropped again: []
