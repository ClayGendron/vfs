# What the grouped reads visit

Output of `what_the_grouped_reads_visit.py`, run on 2026-12-25 against `0b0dbfda`, Postgres 16.16. The figures on Postgres are planner rows, an average a loop rounded, so 2,001 rows show as 2,000.

### SQLite

The sizes, the rows and the groups are those of the store. 2,001 rows are not everyone's, in 3 groups of [981, 1000, 20].

| Statement | steps, 100 directories | steps, 200 | read by |
|---|---|---|---|
| the sizes | 50,680 | 101,280 | SEARCH vfs_entries USING COVERING INDEX ix_vfs_entries_live_path (path>? AND path<?); USE TEMP B-TREE FOR GROUP BY |
| the sizes, as a plain join | 50,680 | 101,280 | SEARCH vfs_entries USING COVERING INDEX ix_vfs_entries_live_path (path>? AND path<?); USE TEMP B-TREE FOR GROUP BY |
| a copy's rows | 18,270 | 36,470 | SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path=?); SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?) |
| the gate's count | 29,910 | 54,710 | SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level=? AND path>? AND path<?); USE TEMP B-TREE FOR GROUP BY |
| the gate's groups, together | | 30,350 | SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level=? AND path>? AND path<?) |
| the ordered pages, 3 of them | | 94,800 | SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?); USE TEMP B-TREE FOR ORDER BY |

### Postgres

The sizes, the rows and the groups are those of the store. 2,001 rows are not everyone's, in 3 groups of [981, 1000, 20].

| Statement | rows visited, 100 directories | rows visited, 200 | read by |
|---|---|---|---|
| the sizes | 2,000 | 4,000 | Index Only Scan ix_vfs_entries_live_path |
| the sizes, as a plain join | 8,404 | 8,404 | Bitmap Heap Scan, ix_vfs_entries_live_path |
| a copy's rows | 2,100 | 4,200 | Index Scan ix_vfs_entries_live_path |
| the gate's count | 2,000 | 4,000 | Index Scan ix_vfs_entries_live_path |
| the gate's groups, together | | 2,000 | Index Scan ix_vfs_entries_live_path |
| the ordered pages, 3 of them | | 8,406 | Index Scan ix_vfs_entries_live_path |
