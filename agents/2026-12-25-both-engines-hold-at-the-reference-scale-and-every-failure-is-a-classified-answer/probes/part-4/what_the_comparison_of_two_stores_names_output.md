# Which sorts of difference the comparison of two stores names

Postgres is 16.16, under asyncpg.

- kept statements that hold COLLATE: {'sqlite': 0, 'postgresql': 9, 'postgresql_native': 9}

- kept statements that hold REFERENCES: {'sqlite': 0, 'postgresql': 0, 'postgresql_native': 0}

- kept statements that hold TRIGGER: {'sqlite': 0, 'postgresql': 0, 'postgresql_native': 0}

## SQLite

| What differs from a new store | The comparison of the kept-format probe | With the added reads |
|---|---|---|
| nothing | [] | [] |
| a column's collation | [] | ['collate vfs_lock'] |
| a foreign key | [] | ['foreign vfs_lock 0 0'] |
| a check | ['check vfs_lock id < 9'] | ['check vfs_lock id < 9'] |
| a trigger | [] | ['trigger t'] |
| a table left behind | [] | ['collate old_entries', 'column old_entries.id', 'table old_entries'] |

## Postgres

| What differs from a new store | The comparison of the kept-format probe | With the added reads |
|---|---|---|
| nothing | [] | [] |
| a column's collation | ['column vfs_meta.mount_identity'] | ['column vfs_meta.mount_identity'] |
| a foreign key | ['constraint vfs_lock vfs_lock_id_fkey'] | ['constraint vfs_lock vfs_lock_id_fkey'] |
| a check | ['constraint vfs_lock vfs_lock_id_check'] | ['constraint vfs_lock vfs_lock_id_check'] |
| a trigger | [] | ['trigger vfs_lock t'] |
| a table left behind | ['column old_entries.id', 'table old_entries'] | ['column old_entries.id', 'table old_entries'] |
