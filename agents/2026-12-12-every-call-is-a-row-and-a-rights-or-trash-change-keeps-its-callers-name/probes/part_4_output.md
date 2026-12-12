# Part 4 probes: output

Run on 2026-12-12 at `dev` `e1a5c77f` with Python 3.13.18, SQLite 3.53.1 and PostgreSQL 16.16 with pgvector 0.8.1 on one four-core machine. The times are one machine's and are not a benchmark.

## What a trash change leaves today (`part_4_what_a_trash_change_leaves_today.py`, SQLite)

```
four files written by alice:
   /w directory owner=alice v3 deleted=False own_root=-
   /w/a.md file owner=alice v1 deleted=False own_root=-
   /w/b.md file owner=alice v1 deleted=False own_root=-
   /w/dir directory owner=alice v2 deleted=False own_root=-
   /w/dir/c.md file owner=alice v1 deleted=False own_root=-
   /w/dir/d.md file owner=alice v1 deleted=False own_root=-
dora deletes /w/a.md: success=True errors=[] rows=['/w/a.md']
   /w directory owner=alice v4 deleted=False own_root=-
   /w/a.md file owner=alice v2 deleted=True own_root=True
   /w/b.md file owner=alice v1 deleted=False own_root=-
   /w/dir directory owner=alice v2 deleted=False own_root=-
   /w/dir/c.md file owner=alice v1 deleted=False own_root=-
   /w/dir/d.md file owner=alice v1 deleted=False own_root=-
dora restores /w/a.md: success=True errors=[] rows=['/w/a.md']
   /w directory owner=alice v5 deleted=False own_root=-
   /w/a.md file owner=alice v3 deleted=False own_root=-
   /w/b.md file owner=alice v1 deleted=False own_root=-
   /w/dir directory owner=alice v2 deleted=False own_root=-
   /w/dir/c.md file owner=alice v1 deleted=False own_root=-
   /w/dir/d.md file owner=alice v1 deleted=False own_root=-
dora deletes /w/a.md again: success=True errors=[] rows=['/w/a.md']
   /w directory owner=alice v6 deleted=False own_root=-
   /w/a.md file owner=alice v4 deleted=True own_root=True
   /w/b.md file owner=alice v1 deleted=False own_root=-
   /w/dir directory owner=alice v2 deleted=False own_root=-
   /w/dir/c.md file owner=alice v1 deleted=False own_root=-
   /w/dir/d.md file owner=alice v1 deleted=False own_root=-
dora deletes /w/dir with what is beneath it: success=True errors=[] rows=['/w/dir']
   /w directory owner=alice v7 deleted=False own_root=-
   /w/a.md file owner=alice v4 deleted=True own_root=True
   /w/b.md file owner=alice v1 deleted=False own_root=-
   /w/dir directory owner=alice v3 deleted=True own_root=True
   /w/dir/c.md file owner=alice v1 deleted=True own_root=False
   /w/dir/d.md file owner=alice v1 deleted=True own_root=False
dora moves /w/b.md onto nothing, then alice writes /w/b.md again: success=True errors=[] rows=['/w/moved.md']
   /w directory owner=alice v9 deleted=False own_root=-
   /w/a.md file owner=alice v4 deleted=True own_root=True
   /w/dir directory owner=alice v3 deleted=True own_root=True
   /w/dir/c.md file owner=alice v1 deleted=True own_root=False
   /w/dir/d.md file owner=alice v1 deleted=True own_root=False
   /w/moved.md file owner=alice v2 deleted=False own_root=-
dora moves /w/moved.md onto the live /w/b.md, replacing it: success=True errors=[] rows=['/w/b.md']
   /w directory owner=alice v12 deleted=False own_root=-
   /w/a.md file owner=alice v4 deleted=True own_root=True
   /w/b.md file owner=alice v3 deleted=False own_root=-
   /w/b.md file owner=alice v2 deleted=True own_root=True
   /w/dir directory owner=alice v3 deleted=True own_root=True
   /w/dir/c.md file owner=alice v1 deleted=True own_root=False
   /w/dir/d.md file owner=alice v1 deleted=True own_root=False
dora destroys /.vfs/trash/w/a.md: success=True errors=[] rows=['/.vfs/trash/w/a.md']
   /w directory owner=alice v12 deleted=False own_root=-
   /w/b.md file owner=alice v3 deleted=False own_root=-
   /w/b.md file owner=alice v2 deleted=True own_root=True
   /w/dir directory owner=alice v3 deleted=True own_root=True
   /w/dir/c.md file owner=alice v1 deleted=True own_root=False
   /w/dir/d.md file owner=alice v1 deleted=True own_root=False
dora destroys at the trash's head (retention): success=True errors=[] rows=[]
   /w directory owner=alice v12 deleted=False own_root=-
   /w/b.md file owner=alice v3 deleted=False own_root=-
   /w/b.md file owner=alice v2 deleted=True own_root=True
   /w/dir directory owner=alice v3 deleted=True own_root=True
   /w/dir/c.md file owner=alice v1 deleted=True own_root=False
   /w/dir/d.md file owner=alice v1 deleted=True own_root=False
tables and columns that hold the name 'dora-the-deleter': []
tables and columns that hold the name 'alice': ['vfs_entries.owner_id', 'vfs_versions.actor', 'vfs_version_subjects.principal_id']
```

## What each layout adds to a 10,000-file delete (`part_4_what_each_layout_costs_a_batch.py`)

On Postgres the tree's `bulk_insert` streams rows by `COPY`, which the statement counter does not see, so its count reads 0.

```

== SQLite ==
  write 10000 files in one call (alice): 6635 ms, 207 statements
  delete 10000 files in one call (dora): 1740 ms, 20 statements
  one wide row a file, keys only:  20000 rows   4 insert statements    241.5 ms     2784 KiB
  one wide row a file, with its lookup indexes:  20000 rows   4 insert statements    299.6 ms     4304 KiB
  one row a change, one row a file, keys only:  10002 rows   3 insert statements    128.0 ms     1456 KiB
  one row a change, one row a file, with its lookup indexes:  10002 rows   3 insert statements    132.7 ms     2432 KiB
  (the delete itself took 1740 ms)

== Postgres ==
  write 10000 files in one call (alice): 8779 ms, 157 statements
  delete 10000 files in one call (dora): 2536 ms, 14 statements
  one wide row a file, keys only:  20000 rows   0 insert statements    257.0 ms     3792 KiB
  one wide row a file, with its lookup indexes:  20000 rows   0 insert statements    271.9 ms     5048 KiB
  one row a change, one row a file, keys only:  10002 rows   0 insert statements    132.3 ms     2064 KiB
  one row a change, one row a file, with its lookup indexes:  10002 rows   0 insert statements    167.3 ms     3192 KiB
  (the delete itself took 2536 ms)
```
