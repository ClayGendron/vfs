# What a count of names after the insert refuses

The prototype is in the probe. Postgres is 16.16.

## SQLite, a file

- a new store sends 161 statements with the count, and is served
- the meta row gone, with the other single rows and the root: refused by the count; after it a meta table True, its rows 0, names ['/kept.txt']
- the meta table gone, with the other single rows and the root: refused by the count; after it a meta table False, its rows 0, names ['/kept.txt']
- the meta table gone alone: refused by the unique violation: vfs.unavailable; after it a meta table True, its rows 0, names ['/', '/kept.txt']
- the meta table gone, with every name: served; after it a meta table True, its rows 1, names ['/']

## Postgres, asyncpg

- a new store sends 129 statements with the count, and is served
- the meta row gone, with the other single rows and the root: refused by the count; after it a meta table True, its rows 0, names ['/kept.txt']
- the meta table gone, with the other single rows and the root: refused by the count; after it a meta table False, its rows 0, names ['/kept.txt']
- the meta table gone alone: refused by the unique violation: vfs.unavailable; after it a meta table True, its rows 0, names ['/', '/kept.txt']
- the meta table gone, with every name: served; after it a meta table True, its rows 1, names ['/']

## An older store mounted, on SQLite

- posture='read': MountError, vfs.unavailable.schema
- posture=None: mounted; its first read answers vfs.unavailable.schema
