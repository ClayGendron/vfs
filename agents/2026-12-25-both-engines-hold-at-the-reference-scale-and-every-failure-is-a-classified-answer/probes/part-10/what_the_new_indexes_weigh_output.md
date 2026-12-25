# The bytes an entry takes in each path index

The output of [what_the_new_indexes_weigh.py](what_the_new_indexes_weigh.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. 20,000 files, laid down in path order by folder.

| index | bytes a live row | a path is about |
|---|---|---|
| ix_vfs_entries_everyone_path | 173 | 71 |
| ix_vfs_entries_live_depth_path | 106 | 71 |
| ix_vfs_entries_live_everyone_path | 173 | 71 |
| ix_vfs_entries_live_owner_path | 173 | 71 |
| ix_vfs_entries_live_path | 97 | 71 |
| ix_vfs_entries_owner_id | 173 | 71 |
| ix_vfs_entries_trash_root_path | 0 | 71 |
| ix_vfs_entries_trashed_owner_path | 0 | 71 |
| ix_vfs_entries_trashed_path | 0 | 71 |
