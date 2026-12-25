Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`what_a_segment_filter_probes_beside_a_page_of_ids.py`](what_a_segment_filter_probes_beside_a_page_of_ids.py).

# What a segment filter probes beside a page of ids

## Postgres 16: 8,000 ids, a posting of 121,001

- one arm, plain [auto]: answers 8,000, 64,259 pages; Seq Scan rows 121,000 loops 2; Index Only Scan rows 8,000 loops 8,000
- one arm, plain [force_generic_plan]: answers 8,000, 64,259 pages; Seq Scan rows 121,000 loops 2; Index Only Scan rows 8,000 loops 8,000
- one arm, fenced [auto]: answers 8,000, 67,330 pages; Index Only Scan rows 8,000 loops 8,000; Index Only Scan rows 8,000 loops 8,000
- one arm, fenced [force_generic_plan]: answers 8,000, 67,330 pages; Index Only Scan rows 8,000 loops 8,000; Index Only Scan rows 8,000 loops 8,000
- two arms, plain [auto]: answers 8,000, 22,415 pages; Seq Scan rows 121,001 loops 1; Index Only Scan rows 0 loops 1; Seq Scan rows 121,000 loops 1
- two arms, plain [force_generic_plan]: answers 8,000, 22,415 pages; Seq Scan rows 121,001 loops 1; Index Only Scan rows 0 loops 1; Seq Scan rows 121,000 loops 1
- two arms, fenced [auto]: answers 8,000, 91,330 pages; Index Only Scan rows 8,000 loops 8,000; Index Only Scan rows 0 loops 8,000; Index Only Scan rows 8,000 loops 8,000
- two arms, fenced [force_generic_plan]: answers 8,000, 91,330 pages; Index Only Scan rows 8,000 loops 8,000; Index Only Scan rows 0 loops 8,000; Index Only Scan rows 8,000 loops 8,000
- two arms and a span, plain [auto]: answers 8,000, 22,415 pages; Index Only Scan rows 0 loops 1; Seq Scan rows 0 loops 0; Seq Scan rows 121,001 loops 1; Seq Scan rows 121,000 loops 1
- two arms and a span, plain [force_generic_plan]: answers 8,000, 22,415 pages; Index Only Scan rows 0 loops 1; Seq Scan rows 0 loops 0; Seq Scan rows 121,001 loops 1; Seq Scan rows 121,000 loops 1
- two arms and a span, fenced [auto]: answers 8,000, 91,330 pages; Index Only Scan rows 0 loops 8,000; Index Only Scan rows 0 loops 0; Index Only Scan rows 8,000 loops 8,000; Index Only Scan rows 8,000 loops 8,000
- two arms and a span, fenced [force_generic_plan]: answers 8,000, 91,330 pages; Index Only Scan rows 0 loops 8,000; Index Only Scan rows 0 loops 0; Index Only Scan rows 8,000 loops 8,000; Index Only Scan rows 8,000 loops 8,000

## The spelling

- Postgres: `SELECT vfs_entries.id FROM vfs_entries WHERE EXISTS (SELECT 1 FROM vfs_segments WHERE vfs_segments.segment = %(segment_1)s AND vfs_segments.entry_id = vfs_entries.entry_id LIMIT 1 OFFSET 0)`, 1 bind
- SQLite: `SELECT vfs_entries.id FROM vfs_entries WHERE EXISTS (SELECT 1 FROM vfs_segments WHERE vfs_segments.segment = ? AND vfs_segments.entry_id = vfs_entries.entry_id LIMIT 1 OFFSET 0)`, 1 bind
- SQLite's plan: SEARCH vfs_entries USING INTEGER PRIMARY KEY (rowid=?); CORRELATED SCALAR SUBQUERY 1; SEARCH vfs_segments USING COVERING INDEX sqlite_autoindex_vfs_segments_1 (segment=? AND entry_id=?)
- SQLite answers 1 rows
