# What the readable ids of a wide scope read

Output of [what_the_readable_ids_read.py](what_the_readable_ids_read.py) at `0b0dbfda`, run on 2026-12-25.

## SQLite

- bob in /big: 10 rows, rung narrow, 22 statements
- the readable ids: 2116 hundred steps; the visible corpus of the same call: [2402]
- plan: ['MATERIALIZE visible', 'COMPOUND QUERY', 'LEFT-MOST SUBQUERY', 'SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level>?)', 'CORRELATED SCALAR SUBQUERY 1', 'SCAN pts VIRTUAL TABLE INDEX 1:', 'CORRELATED SCALAR SUBQUERY 2', 'SCAN rng VIRTUAL TABLE INDEX 1:', 'UNION ALL', 'SCAN pts VIRTUAL TABLE INDEX 1:', 'SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path=?)', 'UNION ALL', 'SCAN rng VIRTUAL TABLE INDEX 1:', 'SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>? AND path<?)', 'UNION ALL', 'SCAN pts VIRTUAL TABLE INDEX 1:', 'SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=? AND path=?)', 'UNION ALL', 'SCAN rng VIRTUAL TABLE INDEX 1:', 'SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=? AND path>? AND path<?)', 'SCAN visible', 'SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)']

## Postgres 16

- bob in /big: 10 rows, rung narrow, 21 statements
- readable ids, before ANALYZE: 12849 pages
  - Index Scan uq_vfs_entries_path_generation: 3 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_everyone_path: 0 rows kept, 0 dropped
  - Seq Scan vfs_entries: 40005 rows kept, 0 dropped
  - Seq Scan vfs_entries: 30201 rows kept, 9804 dropped
- visible corpus, before ANALYZE: 7942 pages
  - Index Scan uq_vfs_entries_path_generation: 3 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_everyone_path: 0 rows kept, 0 dropped
  - Seq Scan vfs_entries: 40005 rows kept, 0 dropped
  - Bitmap Heap Scan vfs_lex_docs: 120000 rows kept, 0 dropped
- readable ids, after ANALYZE: 12849 pages
  - Index Scan uq_vfs_entries_path_generation: 3 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_everyone_path: 0 rows kept, 0 dropped
  - Seq Scan vfs_entries: 40005 rows kept, 0 dropped
  - Seq Scan vfs_entries: 30201 rows kept, 9804 dropped
- visible corpus, after ANALYZE: 7577 pages
  - Index Scan uq_vfs_entries_path_generation: 3 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_owner_id: 0 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_everyone_path: 0 rows kept, 0 dropped
  - Seq Scan vfs_entries: 40005 rows kept, 0 dropped
  - Seq Scan vfs_lex_docs: 120000 rows kept, 0 dropped
