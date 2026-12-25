# Where the gate's count may stop

Output of `where_the_gates_count_may_stop.py`, run on 2026-12-25 against `0b0dbfda`, Postgres 16.16. A page of `[20, 20]` is two statements, one before the delete and one after it.

### SQLite

| The count | answers | steps, no limit | steps, with the limit | read by, with the limit |
|---|---|---|---|---|
| 200 directories, limit 6 | the lesser of [0, 20] and 6 | 21,020 | 16,220 | SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level=? AND path>? AND path<?) |
| 100 deleted sets, limit 6 | the lesser of [20] and 6 | 25,210 | 14,010 | SEARCH root USING COVERING INDEX ix_vfs_entries_entry_id (entry_id=?); SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=?) |
| one directory of 3,000, limit 1,001 | the lesser of [3000] and 1,001 | 18,060 | 12,060 | SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level=? AND path>? AND path<?) |

One directory of 3,000 rows that everyone holds, today's page: 21,170 steps, by SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?).

One directory of 3,000 rows that everyone holds, the count, limit 1,001: 70 steps, by SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level=? AND path>? AND path<?).

| One directory, a named caller, today | answer | rows of each page the gate reads |
|---|---|---|
| move, 20 files of its own | ok | [20] |
| delete, 20 files of its own | ok | [20, 20] |
| move, 3,000, the first another caller's | vfs.permission_denied | [1000] |
| delete, 3,000, the first another caller's | vfs.permission_denied | [1000] |

### Postgres

| The count | answers | rows visited, no limit | rows visited, with the limit | read by, with the limit |
|---|---|---|---|---|
| 200 directories, limit 6 | the lesser of [0, 20] and 6 | 4,000 | 2,600 | ix_vfs_entries_live_path |
| 100 deleted sets, limit 6 | the lesser of [20] and 6 | 2,100 | 700 | ix_vfs_entries_entry_id, ix_vfs_entries_everyone_path, ix_vfs_entries_trash_root_path |
| one directory of 3,000, limit 1,001 | the lesser of [3000] and 1,001 | 3,000 | 1,001 | ix_vfs_entries_live_path |

One directory of 3,000 rows that everyone holds, today's page: 3,000 rows visited, by ix_vfs_entries_live_path.

One directory of 3,000 rows that everyone holds, the count, limit 1,001: 3,000 rows visited, by ix_vfs_entries_live_path.

| One directory, a named caller, today | answer | rows of each page the gate reads |
|---|---|---|
| move, 20 files of its own | ok | [20] |
| delete, 20 files of its own | ok | [20, 20] |
| move, 3,000, the first another caller's | vfs.permission_denied | [1000] |
| delete, 3,000, the first another caller's | vfs.permission_denied | [1000] |
