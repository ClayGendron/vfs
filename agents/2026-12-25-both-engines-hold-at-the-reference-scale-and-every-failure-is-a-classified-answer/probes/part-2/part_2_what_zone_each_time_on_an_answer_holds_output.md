# What part_2_what_zone_each_time_on_an_answer_holds.py printed

Run on 2026-12-25 against `dev` at `0b0dbfda`, SQLite in memory and Postgres 16.16, by [the probe beside this page](part_2_what_zone_each_time_on_an_answer_holds.py). The warning that names the default authority was left out.

```text
## today
sqlite: one grant's time, as grant and as grants answer it, equal: False
sqlite: the grants table ends its first row with '446605'
sqlite: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, grant.granted_at
sqlite: no zone: glob.created_at, glob.updated_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, read of a deleted path.vfs.deleted_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
asyncpg: one grant's time, as grant and as grants answer it, equal: True
asyncpg: the grants table ends its first row with '+00:00'
asyncpg: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, glob.created_at, glob.updated_at, grant.granted_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, read of a deleted path.vfs.deleted_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
psycopg: one grant's time, as grant and as grants answer it, equal: True
psycopg: the grants table ends its first row with '+05:30'
psycopg: Asia/Kolkata: glob.created_at, glob.updated_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
psycopg: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, grant.granted_at
psycopg: UTC+05:30: read of a deleted path.vfs.deleted_at
## typed
sqlite: one grant's time, as grant and as grants answer it, equal: True
sqlite: the grants table ends its first row with '+00:00'
sqlite: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, glob.created_at, glob.updated_at, grant.granted_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, read of a deleted path.vfs.deleted_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
asyncpg: one grant's time, as grant and as grants answer it, equal: True
asyncpg: the grants table ends its first row with '+00:00'
asyncpg: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, glob.created_at, glob.updated_at, grant.granted_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, read of a deleted path.vfs.deleted_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
psycopg: one grant's time, as grant and as grants answer it, equal: True
psycopg: the grants table ends its first row with '+00:00'
psycopg: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, glob.created_at, glob.updated_at, grant.granted_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, read of a deleted path.vfs.deleted_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
## typed, and the writer's cast of an empty column not told of the type
asyncpg: one grant's time, as grant and as grants answer it, equal: True
asyncpg: the grants table ends its first row with '+00:00'
asyncpg: UTC: a keyed grant sent again.granted_at, add_member.granted_at, delete.deleted_at, glob.created_at, glob.updated_at, grant.granted_at, grants.granted_at, ls.created_at, ls.updated_at, ls of the trash.created_at, ls of the trash.deleted_at, ls of the trash.updated_at, read.created_at, read.updated_at, read of a deleted path.vfs.deleted_at, stat.created_at, stat.updated_at, tree.created_at, tree.updated_at, versions.created_at
## the tables
the CREATE TABLE statements of both engines are the same: True (20551 characters)
tables with a time that Postgres takes with no conversion in Python: ['vfs_gram_epochs', 'vfs_grants', 'vfs_memberships', 'vfs_meta', 'vfs_signal_epochs'] today, [] typed
```
