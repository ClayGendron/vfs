# What a key costs beside ids

12,000 files, 5,000 candidate ids.

## SQLite

- `path`, no key, limit None: 5000 rows, 1127 hundred steps; SCAN vfs_entries
- `path`, no key, limit 101: 101 rows, 170 hundred steps; SCAN vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1
- `path`, a key at a tenth, limit None: 4400 rows, 1133 hundred steps; SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>?)
- `path`, a key at a tenth, limit 101: 101 rows, 170 hundred steps; SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>?)
- `path`, a key at nine tenths, limit None: 0 rows, 234 hundred steps; SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>?)
- `path`, a key at nine tenths, limit 101: 0 rows, 234 hundred steps; SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>?)
- `path || ''`, no key, limit None: 5000 rows, 1127 hundred steps; SCAN vfs_entries
- `path || ''`, no key, limit 101: 101 rows, 1187 hundred steps; SCAN vfs_entries; USE TEMP B-TREE FOR ORDER BY
- `path || ''`, a key at a tenth, limit None: 4400 rows, 1247 hundred steps; SCAN vfs_entries
- `path || ''`, a key at a tenth, limit 101: 101 rows, 1301 hundred steps; SCAN vfs_entries; USE TEMP B-TREE FOR ORDER BY
- `path || ''`, a key at nine tenths, limit None: 0 rows, 1027 hundred steps; SCAN vfs_entries
- `path || ''`, a key at nine tenths, limit 101: 0 rows, 1027 hundred steps; SCAN vfs_entries; USE TEMP B-TREE FOR ORDER BY

## Postgres 16

- `path`, no key, limit None: Seq Scan  (actual rows=5000 loops=1); Buffers: shared hit=356
- `path`, no key, limit 101: Limit  (actual rows=101 loops=1) < Index Scan using uq_vfs_entries_path_generation  (actual rows=101 loops=1); Buffers: shared hit=18
- `path`, a key at a tenth, limit None: Seq Scan  (actual rows=4400 loops=1); Buffers: shared hit=356
- `path`, a key at a tenth, limit 101: Limit  (actual rows=101 loops=1) < Index Scan using uq_vfs_entries_path_generation  (actual rows=101 loops=1); Buffers: shared hit=14
- `path`, a key at nine tenths, limit None: Bitmap Heap Scan  (actual rows=0 loops=1) < Bitmap Index Scan on uq_vfs_entries_path_generation  (actual rows=1211 loops=1); Buffers: shared hit=46
- `path`, a key at nine tenths, limit 101: Limit  (actual rows=0 loops=1) < Index Scan using uq_vfs_entries_path_generation  (actual rows=0 loops=1); Buffers: shared hit=67
- `path || ''`, no key, limit None: Seq Scan  (actual rows=5000 loops=1); Buffers: shared hit=356
- `path || ''`, no key, limit 101: Limit  (actual rows=101 loops=1) < Sort  (actual rows=101 loops=1) < Seq Scan  (actual rows=5000 loops=1); Buffers: shared hit=356
- `path || ''`, a key at a tenth, limit None: Seq Scan  (actual rows=4400 loops=1); Buffers: shared hit=356
- `path || ''`, a key at a tenth, limit 101: Limit  (actual rows=101 loops=1) < Sort  (actual rows=101 loops=1) < Seq Scan  (actual rows=4400 loops=1); Buffers: shared hit=356
- `path || ''`, a key at nine tenths, limit None: Seq Scan  (actual rows=0 loops=1); Buffers: shared hit=356
- `path || ''`, a key at nine tenths, limit 101: Limit  (actual rows=0 loops=1) < Sort  (actual rows=0 loops=1) < Seq Scan  (actual rows=0 loops=1); Buffers: shared hit=356
