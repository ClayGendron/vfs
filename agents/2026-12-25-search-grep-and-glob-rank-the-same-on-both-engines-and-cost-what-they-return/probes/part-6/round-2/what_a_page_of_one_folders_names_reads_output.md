Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`what_a_page_of_one_folders_names_reads.py`](what_a_page_of_one_folders_names_reads.py).

# What a page of one folder's names reads

## SQLite

- the glob of dev, `/src/compa*`, 500 names, first page: [3] hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- the glob of dev, `compa*`, 500 names, first page: [83] hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- the glob of dev, `/src/compb*`, 4,000 names, first page: [3] hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- the glob of dev, `compb*`, 4,000 names, first page: [643] hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- the glob of dev, `/src/compb*`, 4,000 names, a late page: [276] hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- the glob of dev, `compb*`, 4,000 names, a late page: [294] hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- one folder, LIKE (dev), 500 names, first page: 11 rows, 1 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- one folder, folder and name range, 500 names, first page: 11 rows, 5 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?); SCALAR SUBQUERY 1; SEARCH p USING INDEX ix_vfs_entries_live_path (path=?)
- one folder, span of the head, 500 names, first page: 11 rows, 4 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- floating, LIKE (dev), 500 names, first page: 11 rows, 80 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- floating, name range, 500 names, first page: 11 rows, 102 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- one folder, LIKE (dev), 4,000 names, first page: 11 rows, 1 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- one folder, folder and name range, 4,000 names, first page: 11 rows, 5 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?); SCALAR SUBQUERY 1; SEARCH p USING INDEX ix_vfs_entries_live_path (path=?)
- one folder, span of the head, 4,000 names, first page: 11 rows, 4 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- floating, LIKE (dev), 4,000 names, first page: 11 rows, 640 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- floating, name range, 4,000 names, first page: 11 rows, 802 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- one folder, LIKE (dev), 4,000 names, a late page: 11 rows, 197 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- one folder, folder and name range, 4,000 names, a late page: 11 rows, 202 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?); SCALAR SUBQUERY 1; SEARCH p USING INDEX ix_vfs_entries_live_path (path=?)
- one folder, span of the head, 4,000 names, a late page: 11 rows, 357 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- floating, LIKE (dev), 4,000 names, a late page: 11 rows, 213 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY
- floating, name range, 4,000 names, a late page: 11 rows, 375 hundred steps; SEARCH vfs_entries USING INDEX ix_vfs_entries_live_name (name>? AND name<?); USE TEMP B-TREE FOR ORDER BY

## Postgres 16


### 14,563 rows

- one folder, LIKE (dev), 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,074
- one folder, folder and name range, 500 names, first page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 500
- one folder, folder and name range, 500 names, first page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 500
- one folder, span of the head, 500 names, first page [auto]: a sort, Bitmap Heap Scan  visits 500
- one folder, span of the head, 500 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 500
- floating, LIKE (dev), 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,074
- floating, LIKE (dev), 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,074
- floating, name range, 500 names, first page [auto]: a sort, Bitmap Heap Scan  visits 500
- floating, name range, 500 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 500
- one folder, LIKE (dev), 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,574
- one folder, folder and name range, 4,000 names, first page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, folder and name range, 4,000 names, first page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, span of the head, 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 4,000 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 4,000
- floating, LIKE (dev), 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, LIKE (dev), 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, name range, 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, name range, 4,000 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 4,000
- one folder, LIKE (dev), 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, folder and name range, 4,000 names, a late page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, folder and name range, 4,000 names, a late page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, span of the head, 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 4,000 names, a late page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 99
- floating, LIKE (dev), 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- floating, LIKE (dev), 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- floating, name range, 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- floating, name range, 4,000 names, a late page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 99

### 99,403 rows

- one folder, LIKE (dev), 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,074
- one folder, folder and name range, 500 names, first page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 500
- one folder, folder and name range, 500 names, first page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 500
- one folder, span of the head, 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 500 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 500
- floating, LIKE (dev), 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,074
- floating, LIKE (dev), 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,074
- floating, name range, 500 names, first page [auto]: a sort, Bitmap Heap Scan  visits 500
- floating, name range, 500 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 500
- one folder, LIKE (dev), 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,574
- one folder, folder and name range, 4,000 names, first page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, folder and name range, 4,000 names, first page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, span of the head, 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 4,000 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 4,000
- floating, LIKE (dev), 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, LIKE (dev), 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, name range, 4,000 names, first page [auto]: a sort, Bitmap Heap Scan  visits 4,000
- floating, name range, 4,000 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 4,000
- one folder, LIKE (dev), 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, folder and name range, 4,000 names, a late page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, folder and name range, 4,000 names, a late page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, span of the head, 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 4,000 names, a late page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 99
- floating, LIKE (dev), 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- floating, LIKE (dev), 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- floating, name range, 4,000 names, a late page [auto]: a sort, Bitmap Heap Scan  visits 99
- floating, name range, 4,000 names, a late page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 99

### 402,403 rows

- one folder, LIKE (dev), 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,074
- one folder, folder and name range, 500 names, first page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 500
- one folder, folder and name range, 500 names, first page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 500
- one folder, span of the head, 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- floating, LIKE (dev), 500 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,074
- floating, LIKE (dev), 500 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,074
- floating, name range, 500 names, first page [auto]: a sort, Bitmap Heap Scan  visits 500
- floating, name range, 500 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 500
- one folder, LIKE (dev), 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,574
- one folder, folder and name range, 4,000 names, first page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, folder and name range, 4,000 names, first page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, span of the head, 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- floating, LIKE (dev), 4,000 names, first page [auto]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, LIKE (dev), 4,000 names, first page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 6,574
- floating, name range, 4,000 names, first page [auto]: a sort, Bitmap Heap Scan  visits 4,000
- floating, name range, 4,000 names, first page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 4,000
- one folder, LIKE (dev), 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, LIKE (dev), 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, folder and name range, 4,000 names, a late page [auto]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, folder and name range, 4,000 names, a late page [force_generic_plan]: a sort, Index Scan ix_vfs_entries_live_children visits 4,000
- one folder, span of the head, 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- one folder, span of the head, 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- floating, LIKE (dev), 4,000 names, a late page [auto]: Index Scan ix_vfs_entries_live_path visits 11
- floating, LIKE (dev), 4,000 names, a late page [force_generic_plan]: Index Scan ix_vfs_entries_live_path visits 11
- floating, name range, 4,000 names, a late page [auto]: a sort, Bitmap Heap Scan  visits 99
- floating, name range, 4,000 names, a late page [force_generic_plan]: a sort, Bitmap Heap Scan  visits 99
