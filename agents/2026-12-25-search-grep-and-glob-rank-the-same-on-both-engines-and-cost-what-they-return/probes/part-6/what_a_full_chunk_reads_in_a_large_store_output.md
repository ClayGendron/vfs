Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`what_a_full_chunk_reads_in_a_large_store.py`](what_a_full_chunk_reads_in_a_large_store.py).

# What a full chunk reads in a store of 400,000 rows

## SQLite

- keys, one full chunk: 32668 rows, 5553 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path=?)
- keys, one full chunk, the rows awaiting the index: 327 rows, 4256 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path=?)
- one page of ids, a range beside it: 8951 rows, 10219 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- one page of ids, a fenced range beside it: 8951 rows, 5705 hundred steps; SEARCH vfs_entries USING INTEGER PRIMARY KEY (rowid=?)
- ids of 200 folders, limit 100,001: 100001 rows, 10119 hundred steps; SEARCH vfs_entries USING COVERING INDEX ix_vfs_entries_live_path (path>? AND path<?)

## Postgres 16

- keys, one full chunk [auto]: Seq Scan on vfs_entries (actual rows=32668 loops=1); Rows Removed by Filter: 368334; Buffers: shared hit=2042 read=10109; Buffers: shared hit=4
- keys, one full chunk [force_generic_plan]: Index Scan using ix_vfs_entries_live_path on vfs_entries (actual rows=32668 loops=1); Buffers: shared hit=127639 read=3036 written=1549; Buffers: shared hit=4
- keys, one full chunk, the rows awaiting the index [auto]: Buffers: shared hit=4037; Buffers: shared hit=4037; -> Index Scan using ix_vfs_entries_encoded_kind on vfs_entries (actual rows=327 loops=1); Rows Removed by Filter: 4673; Buffers: shared hit=4037
- keys, one full chunk, the rows awaiting the index [force_generic_plan]: Buffers: shared hit=98337; Buffers: shared hit=98337; -> Bitmap Heap Scan on vfs_entries (actual rows=327 loops=1); Buffers: shared hit=98337; Buffers: shared hit=98010
- one page of ids, a range beside it [auto]: Buffers: shared hit=5528 read=6629; -> Parallel Seq Scan on vfs_entries (actual rows=2975 loops=3); Rows Removed by Filter: 130692; Buffers: shared hit=5528 read=6629; Buffers: shared hit=9
- one page of ids, a range beside it [force_generic_plan]: Index Scan using vfs_entries_pkey on vfs_entries (actual rows=8926 loops=1); Rows Removed by Filter: 23740; Buffers: shared hit=101492 read=7398 written=6439; Buffers: shared hit=4
- one page of ids, a fenced range beside it [auto]: Buffers: shared hit=12118 read=39; -> Parallel Seq Scan on vfs_entries (actual rows=2975 loops=3); Rows Removed by Filter: 130692; Buffers: shared hit=12118 read=39; Buffers: shared hit=4
- one page of ids, a fenced range beside it [force_generic_plan]: Index Scan using vfs_entries_pkey on vfs_entries (actual rows=8926 loops=1); Rows Removed by Filter: 23740; Buffers: shared hit=108878 read=9; Buffers: shared hit=4
- ids of 200 folders, limit 100,001 [auto]: Buffers: shared hit=101054; Buffers: shared hit=101054; Buffers: shared hit=1009; Buffers: shared hit=1009; -> Index Scan using ix_vfs_entries_live_path on vfs_entries (actual rows=1000 loops=1)
- ids of 200 folders, limit 100,001 [force_generic_plan]: Buffers: shared hit=101652 read=279; Buffers: shared hit=101652 read=279; Buffers: shared hit=1009; Buffers: shared hit=1009; Buffers: shared hit=1009
