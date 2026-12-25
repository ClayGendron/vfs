# The bytes an entry takes in each index of the amended schema

The output of [what_the_amended_indexes_weigh.py](what_the_amended_indexes_weigh.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. 20,000 files with paths of 71 bytes, laid down in path order by folder.

| index | bytes a live row |
|---|---|
| ix_vfs_entries_everyone_path | 173 |
| ix_vfs_entries_live_children | 59 |
| ix_vfs_entries_live_depth_path | 106 |
| ix_vfs_entries_live_everyone_path | 173 |
| ix_vfs_entries_live_name | 174 |
| ix_vfs_entries_live_owner_path | 173 |
| ix_vfs_entries_live_path | 97 |
| ix_vfs_entries_owner_id | 173 |
