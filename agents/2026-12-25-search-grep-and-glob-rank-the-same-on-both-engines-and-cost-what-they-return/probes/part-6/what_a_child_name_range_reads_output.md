Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`what_a_child_name_range_reads.py`](what_a_child_name_range_reads.py).

# What a child name range reads

- SQLite, LIKE alone (today): 11 rows, 451 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- SQLite, range of the name: 11 rows, 1 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_children (parent_id=? AND name>? AND name<?)
- Postgres, LIKE alone (today) [auto]: Bitmap Heap Scan on vfs_entries (actual rows=11 loops=1); Recheck Cond: (deleted_at IS NULL); Rows Removed by Filter: 5000; -> Index Scan using ix_vfs_entries_live_path on vfs_entries p (actual rows=1 loops=1)
- Postgres, LIKE alone (today) [force_generic_plan]: Seq Scan on vfs_entries (actual rows=11 loops=1); Rows Removed by Filter: 45002; -> Index Scan using ix_vfs_entries_live_path on vfs_entries p (actual rows=1 loops=1); Index Cond: ((path)::text = $1)
- Postgres, range of the name [auto]: Index Scan using ix_vfs_entries_live_children on vfs_entries (actual rows=11 loops=1); Index Cond: ((parent_id = $0) AND ((name)::text >= 'comp'::text) AND ((name)::text < 'comq'::text)); -> Index Scan using ix_vfs_entries_live_path on vfs_entries p (actual rows=1 loops=1); Index Cond: ((path)::text = '/src'::text)
- Postgres, range of the name [force_generic_plan]: Index Scan using ix_vfs_entries_live_children on vfs_entries (actual rows=11 loops=1); Index Cond: ((parent_id = $0) AND ((name)::text >= $3) AND ((name)::text < $4)); -> Index Scan using ix_vfs_entries_live_path on vfs_entries p (actual rows=1 loops=1); Index Cond: ((path)::text = $1)
