# What a step run under first touch's lock does

The prototype is in the probe. Postgres is 16.16.

## SQLite, a file

- a storage that was already serving writes on after the number moved beneath it: True
- a step whose second statement fails, 'table vfs_lock already exists'; after it: number +0 from the start, column False, index False, note None
- two at once ran: [0, 2] steps
- after: number +2 from the start, column True, index True, note '100% :of %s {x}'
- run again: 0 steps, 0 DDL
- first touch then adopts and serves: True, content 'a'

## Postgres, asyncpg

- a storage that was already serving writes on after the number moved beneath it: True
- a step whose second statement fails, 'or\'>: relation "vfs_lock" already exists'; after it: number +0 from the start, column False, index False, note None
- while the step that adds a column to vfs_lock is held, a read of vfs_lock: waited
- while the step that adds a column to vfs_lock is held, a read of vfs_entries: returned
- a first touch beside the held step: waited
- steps run once let go: 2
- the first touch that waited: success=False [{'found': 44, 'expected': 45}]
- after: number +2 from the start, column True, index True, note '100% :of %s {x}'
- run again: 0 steps, 0 DDL
- first touch then adopts and serves: True, content 'a'
- two at once ran 2 steps between them; after: number +2 from the start, column True, index True, note '100% :of %s {x}'
- a role that serves and owns no table: SQLSTATE 42501: nsufficientPrivilegeError'>: must be owner of table vfs_lock

## Postgres, psycopg

- a storage that was already serving writes on after the number moved beneath it: True
- a step whose second statement fails, 'relation "vfs_lock" already exists'; after it: number +0 from the start, column False, index False, note None
- while the step that adds a column to vfs_lock is held, a read of vfs_lock: waited
- while the step that adds a column to vfs_lock is held, a read of vfs_entries: returned
- a first touch beside the held step: waited
- steps run once let go: 2
- the first touch that waited: success=False [{'found': 44, 'expected': 45}]
- after: number +2 from the start, column True, index True, note '100% :of %s {x}'
- run again: 0 steps, 0 DDL
- first touch then adopts and serves: True, content 'a'
- two at once ran 2 steps between them; after: number +2 from the start, column True, index True, note '100% :of %s {x}'
- a role that serves and owns no table: SQLSTATE 42501: must be owner of table vfs_lock
