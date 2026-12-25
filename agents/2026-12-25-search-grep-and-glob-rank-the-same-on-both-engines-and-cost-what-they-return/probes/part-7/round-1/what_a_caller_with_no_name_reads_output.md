# What the readable ids of a wide scope read for a caller with no name

Output of [what_a_caller_with_no_name_reads.py](what_a_caller_with_no_name_reads.py) at `0b0dbfda`, run on 2026-12-25.

## SQLite

- no name in /big: 10 rows, rung exact, 22 statements
- the readable ids: 252 hundred steps; the statistics of the same call: [450]
- plan: ['SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level>?)']

## Postgres 16

- no name in /big: 10 rows, rung exact, 21 statements
- readable ids, before ANALYZE: 2654 pages
  - Bitmap Heap Scan vfs_entries: 201 rows kept, 11804 dropped
- statistics, before ANALYZE: 75744 pages
  - Bitmap Heap Scan vfs_lex_docs: 12000 rows kept, 0 dropped
  - Index Scan ix_vfs_entries_entry_id: 0 rows kept, 12000 dropped
- readable ids, after ANALYZE: 2770 pages
  - Seq Scan vfs_entries: 201 rows kept, 11804 dropped
- statistics, after ANALYZE: 2882 pages
  - Seq Scan vfs_lex_docs: 12000 rows kept, 0 dropped
  - Seq Scan vfs_entries: 3004 rows kept, 9001 dropped
