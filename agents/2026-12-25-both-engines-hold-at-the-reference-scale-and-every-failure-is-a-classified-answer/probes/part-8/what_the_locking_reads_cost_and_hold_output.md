# Output of `what_the_locking_reads_cost_and_hold.py`

Run on 2026-12-25 against `0b0dbfda`. Postgres 16.16 where the probe names it.

## plans

### roots: 10,000 live paths FOR UPDATE

    LockRows (actual rows=10000 loops=1)
      ->  Sort (actual rows=10000 loops=1)
            Sort Key: path COLLATE "C"
            Sort Method: quicksort  Memory: 1010kB
            ->  Seq Scan on vfs_entries (actual rows=10000 loops=1)
                  Filter: ((deleted_at IS NULL) AND ((path)::text = ANY ('{/d0/f0.txt,/d1/f1.txt,/d2/f2.txt,/d3/f3.txt,/d4/f4.txt,/d5/f5.txt,/d6/f6.txt,/d ...
                  Rows Removed by Filter: 11004

### anchors: their 1,001 directories FOR KEY SHARE

    LockRows (actual rows=1001 loops=1)
      ->  Sort (actual rows=1001 loops=1)
            Sort Key: path COLLATE "C"
            Sort Method: quicksort  Memory: 79kB
            ->  Seq Scan on vfs_entries (actual rows=1001 loops=1)
                  Filter: ((deleted_at IS NULL) AND ((path)::text = ANY ('{/,/d0,/d1,/d2,/d3,/d4,/d5,/d6,/d7,/d8,/d9,/d10,/d11,/d12,/d13,/d14,/d15,/d16,/d ...
                  Rows Removed by Filter: 20003

### the newest deleted row at each path, FOR UPDATE inside the driven seek

    Nested Loop (actual rows=1 loops=1)
      ->  Values Scan on "*VALUES*" (actual rows=2 loops=1)
      ->  Subquery Scan on reached (actual rows=0 loops=2)
            ->  Limit (actual rows=0 loops=2)
                  ->  LockRows (actual rows=0 loops=2)
                        ->  Index Scan Backward using ix_vfs_entries_trashed_path on vfs_entries (actual rows=0 loops=2)
                              Index Cond: (((path)::text = "*VALUES*".column1) AND (deleted_at IS NOT NULL))

### today's parent bump: VALUES join over 1,000 parents

    Update on vfs_entries (actual rows=1000 loops=1)
      ->  Hash Join (actual rows=1000 loops=1)
            Hash Cond: ((vfs_entries.entry_id = "*VALUES*".column1) AND ((vfs_entries.path)::text = ("*VALUES*".column2)::text))
            ->  Seq Scan on vfs_entries (actual rows=21001 loops=1)
                  Filter: (deleted_at IS NULL)
                  Rows Removed by Filter: 3
            ->  Hash (actual rows=1000 loops=1)
                  Buckets: 1024  Batches: 1  Memory Usage: 103kB
                  ->  Values Scan on "*VALUES*" (actual rows=1000 loops=1)

rows came back in path order: False; the first four: ['/d116', '/d117', '/d118', '/d119']

## which held lock stops which statement

| Held | bump | relabel | delete's stamp | move's rewrite | anchor | plain read |
|---|---|---|---|---|---|---|
| anchor: FOR KEY SHARE on /d1 | passes | passes | waits | waits | passes | passes |
| the source's edge lock: FOR SHARE on /d1 | waits | waits | waits | waits | passes | passes |
| root: FOR UPDATE on /d1 | waits | waits | waits | waits | waits | passes |

## a queue at one directory: /d1 is held FOR KEY SHARE, a second call waits for it FOR UPDATE, and a third arrives

the second call returned: False
the third call, anchor -> passes
the third call, bump -> passes
the third call, plain read -> passes
the holder bumps /d1 itself -> passes

## the newest deleted row is restored while a second call waits for it

the second call returned while the first held the row: False
the second call then holds: 1 other row, the next newest at the path

## three calls: an anchor, an open create in the same directory, and a root that waits for both

the root's lock -> waits
the anchor holder's own bump -> waits
once the create ends: the anchor holder's own bump -> granted
