# What a walk back sends and waits for, on SQLite and on Postgres 16

The output of [the probe](part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py), run on 2026-12-13 against `dev` at `63e83d8d` (no file under `src/` differs at `91200d6f`, the checkout it was run on) with `uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py`, on SQLite 3.53.1 in a file and on PostgreSQL 16.16 over a local socket through `psycopg`, in the schema `part_10_walk`, which the run dropped. Every call is the system authority's. Times are of one machine, research only, and no test reads one.

What it shows, read for part 10:

- **A move back onto a path a delete left is served** on both engines, held to its vid: a deleted row holds no name. A walk needs no holding name to move an entry back onto a path where it deleted a made entry.
- **A restore by path brings back the newest deleted entry at the path,** and a restore held to an older deleted entry's vid there is refused `vfs.conflict`. A made entry deleted where it stands therefore hides an older deleted entry at the same path from a later restore; deleted under a holding name beside it, it does not, and the older entry comes back held to its own vid.
- **A write of the same body with the executable bit of before, held to the vid a `chmod` left,** puts the bit back as a new version; sent again it answers `unchanged`. A delete with `cascade=False` of a directory that holds only deleted rows is served; with a live file in it, it is refused `vfs.not_empty`.
- **A walk of 10,000 entries through the public verbs:** a batch write of 1,000 bodies held to vids is 9 statements on both engines; a batch delete 4; a batch restore 6; a batch move about 12 for each moved file, 12,005 for 1,000 and 305 for 25. The body read of 10,000 earlier versions is 3 statements. The one read of 10,000 entries by id is one statement; on a table where those ids are most of the rows both engines scan it, and 100 ids are read by `ix_vfs_entries_entry_id`.
- **What waits on one batch:** while a batch of 10,000 deletes ran, a read and a `stat` of other files answered on both engines before it ended, and so did a plain read on another SQLite connection, in under a millisecond. On SQLite a write and a move of other files waited for the batch, and a writer allowed 200 ms was refused `database is locked`. On Postgres a write of another file answered before the batch ended, and a move waited on the mount's lock row (`transactionid ShareLock` behind `SELECT vfs_lock.id`) until the batch committed.
- **The stand-ins of section 4.** The record stand-in carries a column `undoes`, null on every row, which the read does not use. Its paged read of 8,333 rows of one life among 110,000 is 2 statements. The stamp stand-in shows that one `UPDATE ... FROM (VALUES ...)` of 10,000 paths, which Postgres ran in about 0.7 s by the primary key, took about 18 s on SQLite, whose planner, with no statistics, put the stamps of the session outside the values and scanned the values once a stamp; a read of the current stamps by path followed by one keyed `UPDATE` sent with many parameter sets took about 0.2 s on SQLite and 0.3 s on Postgres, by the primary key on both.


## SQLite file


### 1. What the verbs do with the moves a walk back needs

- **the session moves `/a/doc.md` to `/a/doc.bak`:** `/a/doc.bak` created v2
- **then writes a new `/a/doc.md`:** `/a/doc.md` created v1
- **the walk deletes the new file where it stands, held to its vid:** `/a/doc.md` deleted v1
- **then moves the first back onto the path the delete left, held to its vid:** `/a/doc.md` created v3
- **`/a/doc.md` then reads:** 'first body\n'

- **the session deletes `/b/f.md` (entry E1):** `/b/f.md` deleted v1
- **the trash view shows E1's deleted row at:** v2
- **then writes `/b/f.md` again (entry E2):** `/b/f.md` created v1
- **the walk deletes E2 where it stands:** `/b/f.md` deleted v1
- **then restores `/b/f.md` held to E1's deleted vid:** refused: vfs.conflict at /b/f.md
- **restored with no vid, it brings back:** `/b/f.md` created v3
- **and reads:** 'E2 body\n'

- **the same, with E2 first moved to a holding name beside it:** `/c/f.md.vfs-rewound-7` created v2
- **and deleted there:** `/c/f.md.vfs-rewound-7` deleted v2
- **then `/b/f.md`'s twin restored held to E1's vid:** `/c/f.md` created v3
- **and reads:** 'E1 body\n'

- **a write of the same body with the bit cleared, held to the vid after a `chmod`:** `/d/run.sh` updated v3; the file is then at v3, executable False
- **the same write sent again:** `/d/run.sh` unchanged v3

- **`read(version=1)` of a file now at v3:** 'v1 body\n'
- **`read(version=2)`:** 'v2 body\n'

- **a delete with `cascade=False` of a directory that holds only a deleted row:** `/made` deleted v3
- **the same of a directory that holds a live file:** refused: vfs.not_empty at /made2

### 2. A walk back of 10,000 entries through the public verbs

- **the files as they were before the turn, one batch write:** 5707 ms
- **the plan's read of the 10,000 entries by id, one statement of 10,000 binds:** 10,000 rows in 158 ms
- **its plan:** SCAN vfs_entries
- **the same read of 100 ids, its plan:** SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)
- **the read of 10,000 earlier bodies through the storage's version seam, one call:** 10,000 rows, success True, 3 statements in 1374 ms: 1 x `SELECT vfs_entries.entry_id, vfs_entries.body_version,`; 1 x `WITH req(eid, target_v)`; 1 x `SELECT vfs_versions.entry_id, vfs_versions.version_number,`
- **its first row:** `/w/f00000.md` v1 'before 0\n'
- **a body put back: `write(entries=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 9 to 9; ms a batch 235 to 561, 3099 in all
- **a body put back: `write(entries=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 1 x `UPDATE vfs_entries SET`; 1 x `SELECT vfs_meta.grant_revision`; 1 x `SELECT vfs_entries.entry_id, CAST(vfs_content.content`; 1 x `UPDATE vfs_versions SET`; 1 x `INSERT INTO vfs_versions`; 1 x `DELETE FROM vfs_content`; 1 x `DELETE FROM vfs_blobs`; 1 x `INSERT INTO vfs_content`
- **the first file's versions after it:** 3 rows; it reads 'before 0\n'
- **a made file deleted: `delete(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 4 to 4; ms a batch 88 to 109, 989 in all
- **a made file deleted: `delete(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 2 x `UPDATE vfs_entries SET`
- **the trash view's vids of the deleted rows, one batch stat:** 10,000 rows
- **a deleted file restored: `restore(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 6 to 6; ms a batch 138 to 413, 1804 in all
- **a deleted file restored: `restore(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 1 x `WITH targets(p) AS`; 2 x `UPDATE vfs_entries SET`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.path,`
- **a moved file moved back: `move(moves=, if_vids=)`:** 1 batches of 1000, 0 refused; statements a batch 12005 to 12005; ms a batch 12133 to 12133, 12133 in all
- **a moved file moved back: `move(moves=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 3001 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 2001 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 2 x `SELECT vfs_principal_revisions.revision`; 2000 x `SELECT vfs_grants.path_prefix, vfs_grants.level`; 3000 x `UPDATE vfs_entries SET`; 1000 x `UPDATE vfs_edges SET`; 1000 x `UPDATE vfs_segments SET`
- **the rest moved back in small batches:** 360 batches of 25, 0 refused; statements a batch 305 to 305; ms a batch 186 to 553, 107553 in all
- **the rest moved back in small batches, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 76 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 51 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 2 x `SELECT vfs_principal_revisions.revision`; 50 x `SELECT vfs_grants.path_prefix, vfs_grants.level`; 75 x `UPDATE vfs_entries SET`; 25 x `UPDATE vfs_edges SET`; 25 x `UPDATE vfs_segments SET`

### 3. What waits while one batch of 10,000 deletes runs

- **on another connection while the batch ran:** a plain read on another connection returned 10,000 live rows in 0.9 ms; a writer that waits 200 ms was refused: database is locked
- **the batch:** success True, ended at 1059 ms
- **read of another file:** answered at 402 ms, before the batch ended
- **stat of another file:** answered at 413 ms, before the batch ended
- **write of another file:** answered at 1156 ms, after the batch ended
- **move of another file:** answered at 1078 ms, after the batch ended

### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid

- **the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000:** 8,333 rows in 2 statements, 22 ms
- **a later page's plan:** SEARCH p10_changes USING INDEX ix_p10_life (life=? AND turn_number>? AND turn_number<?)
- **one statement of 30,001 binds moves the kept stamps of 10,000 put-back paths:** the driver reports no row count in 18095 ms; another session's rows changed 0; a path whose stamp held another vid kept `other`
- **its plan:** MATERIALIZE v / SCAN 10000 CONSTANT ROWS / SEARCH s USING PRIMARY KEY (session_key=?) / CORRELATED SCALAR SUBQUERY 10001 / SEARCH m USING PRIMARY KEY (session_key=? AND path=?) / SCAN v
- **the current stamps of 10,000 paths read in chunks of 8,000, then one keyed update sent with 9,999 parameter sets:** 10,000 rows read in 2 statements, 134 ms; 9,999 stamps moved in 40 ms; a path whose stamp held another vid kept `other`
- **the read's plan for 100 paths:** SEARCH s USING PRIMARY KEY (session_key=? AND path=?) / CORRELATED SCALAR SUBQUERY 1 / SEARCH m USING PRIMARY KEY (session_key=? AND path=?)

## Postgres 16


### 1. What the verbs do with the moves a walk back needs

- **the session moves `/a/doc.md` to `/a/doc.bak`:** `/a/doc.bak` created v2
- **then writes a new `/a/doc.md`:** `/a/doc.md` created v1
- **the walk deletes the new file where it stands, held to its vid:** `/a/doc.md` deleted v1
- **then moves the first back onto the path the delete left, held to its vid:** `/a/doc.md` created v3
- **`/a/doc.md` then reads:** 'first body\n'

- **the session deletes `/b/f.md` (entry E1):** `/b/f.md` deleted v1
- **the trash view shows E1's deleted row at:** v2
- **then writes `/b/f.md` again (entry E2):** `/b/f.md` created v1
- **the walk deletes E2 where it stands:** `/b/f.md` deleted v1
- **then restores `/b/f.md` held to E1's deleted vid:** refused: vfs.conflict at /b/f.md
- **restored with no vid, it brings back:** `/b/f.md` created v3
- **and reads:** 'E2 body\n'

- **the same, with E2 first moved to a holding name beside it:** `/c/f.md.vfs-rewound-7` created v2
- **and deleted there:** `/c/f.md.vfs-rewound-7` deleted v2
- **then `/b/f.md`'s twin restored held to E1's vid:** `/c/f.md` created v3
- **and reads:** 'E1 body\n'

- **a write of the same body with the bit cleared, held to the vid after a `chmod`:** `/d/run.sh` updated v3; the file is then at v3, executable False
- **the same write sent again:** `/d/run.sh` unchanged v3

- **`read(version=1)` of a file now at v3:** 'v1 body\n'
- **`read(version=2)`:** 'v2 body\n'

- **a delete with `cascade=False` of a directory that holds only a deleted row:** `/made` deleted v3
- **the same of a directory that holds a live file:** refused: vfs.not_empty at /made2

### 2. A walk back of 10,000 entries through the public verbs

- **the files as they were before the turn, one batch write:** 9721 ms
- **the plan's read of the 10,000 entries by id, one statement of 10,000 binds:** 10,000 rows in 201 ms
- **its plan:** Seq Scan on vfs_entries (actual rows=10000 loops=1) / Filter: (entry_id = ANY ('{01a26f80-9e60-283c-0e94-00a7f4e6b89e,01a26f80-9e60-283c-0e94-00a7f4e6b89f,01a26f80-9e60-283c-0e94-00a7f4e6b8a0,01a26f80-9e60-283c-0e9 / Rows Removed by Filter: 19 / Buffers: shared hit=589
- **the same read of 100 ids, its plan:** Bitmap Heap Scan on vfs_entries (actual rows=100 loops=1) / Recheck Cond: (entry_id = ANY ('{01a26f80-9e60-283c-0e94-00a7f4e6b89e,01a26f80-9e60-283c-0e94-00a7f4e6b89f,01a26f80-9e60-283c-0e94-00a7f4e6b8a0,01a26f80-9e60-28 / Heap Blocks: exact=8 / Buffers: shared hit=208
- **the read of 10,000 earlier bodies through the storage's version seam, one call:** 10,000 rows, success True, 3 statements in 2549 ms: 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.body_version,`; 1 x `WITH req(eid, target_v)`; 1 x `SELECT part_10_walk.vfs_versions.entry_id, part_10_walk.vfs_versions.version_number,`
- **its first row:** `/w/f00000.md` v1 'before 0\n'
- **a body put back: `write(entries=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 9 to 9; ms a batch 940 to 1443, 11869 in all
- **a body put back: `write(entries=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 1 x `UPDATE part_10_walk.vfs_entries SET`; 1 x `SELECT part_10_walk.vfs_meta.grant_revision`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_content.content,`; 1 x `UPDATE part_10_walk.vfs_versions SET`; 1 x `INSERT INTO part_10_walk.vfs_versions`; 1 x `DELETE FROM part_10_walk.vfs_content`; 1 x `DELETE FROM part_10_walk.vfs_blobs`; 1 x `INSERT INTO part_10_walk.vfs_content`
- **the first file's versions after it:** 3 rows; it reads 'before 0\n'
- **a made file deleted: `delete(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 4 to 4; ms a batch 186 to 511, 2509 in all
- **a made file deleted: `delete(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 2 x `UPDATE part_10_walk.vfs_entries SET`
- **the trash view's vids of the deleted rows, one batch stat:** 10,000 rows
- **a deleted file restored: `restore(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 6 to 6; ms a batch 299 to 481, 3396 in all
- **a deleted file restored: `restore(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 1 x `WITH targets(p) AS`; 2 x `UPDATE part_10_walk.vfs_entries SET`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`
- **a moved file moved back: `move(moves=, if_vids=)`:** 1 batches of 1000, 0 refused; statements a batch 12005 to 12005; ms a batch 12763 to 12763, 12763 in all
- **a moved file moved back: `move(moves=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 3001 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 2001 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 2 x `SELECT part_10_walk.vfs_principal_revisions.revision`; 2000 x `SELECT part_10_walk.vfs_grants.path_prefix, part_10_walk.vfs_grants.level`; 3000 x `UPDATE part_10_walk.vfs_entries SET`; 1000 x `UPDATE part_10_walk.vfs_edges SET`; 1000 x `UPDATE part_10_walk.vfs_segments SET`
- **the rest moved back in small batches:** 360 batches of 25, 0 refused; statements a batch 305 to 305; ms a batch 210 to 679, 109640 in all
- **the rest moved back in small batches, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 76 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 51 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 2 x `SELECT part_10_walk.vfs_principal_revisions.revision`; 50 x `SELECT part_10_walk.vfs_grants.path_prefix, part_10_walk.vfs_grants.level`; 75 x `UPDATE part_10_walk.vfs_entries SET`; 25 x `UPDATE part_10_walk.vfs_edges SET`; 25 x `UPDATE part_10_walk.vfs_segments SET`

### 3. What waits while one batch of 10,000 deletes runs

- **the batch:** success True, ended at 1723 ms
- **read of another file:** answered at 450 ms, before the batch ended
- **stat of another file:** answered at 442 ms, before the batch ended
- **write of another file:** answered at 460 ms, before the batch ended
- **move of another file:** answered at 1747 ms, after the batch ended
- **locks not granted, sampled every 50 ms from 150 ms:** transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock`

### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid

- **the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000:** 8,333 rows in 2 statements, 15 ms
- **a later page's plan:** Limit (actual rows=5001 loops=1) / Buffers: shared hit=139 / ->  Sort (actual rows=5001 loops=1) / Sort Key: turn_number DESC, id DESC / Sort Method: quicksort  Memory: 1078kB / Buffers: shared hit=139
- **one statement of 30,001 binds moves the kept stamps of 10,000 put-back paths:** 9,999 rows changed in 715 ms; another session's rows changed 0; a path whose stamp held another vid kept `other`
- **its plan:** Update on p10_stamps s / ->  Nested Loop / ->  Values Scan on "*VALUES*" / ->  Index Scan using p10_stamps_pkey on p10_stamps s / Index Cond: ((session_key = '1'::smallint) AND ((path)::text = ("*VALUES*".column1)::text)) / Filter: (("*VALUES*".column2 = (vid)::text) AND (turn_number = (SubPlan 2))) / SubPlan 2 / ->  Result
- **the current stamps of 10,000 paths read in chunks of 8,000, then one keyed update sent with 9,999 parameter sets:** 10,000 rows read in 2 statements, 165 ms; 9,999 stamps moved in 167 ms; a path whose stamp held another vid kept `other`
- **the read's plan for 100 paths:** Index Scan using p10_stamps_pkey on p10_stamps s / Index Cond: ((session_key = '1'::smallint) AND ((path)::text = ANY ('{/w/f00000.md,/w/f00001.md,/w/f00002.md,/w/f00003.md,/w/f00004.md,/w/f00005.md,/w/f00006.md / Filter: (turn_number = (SubPlan 2)) / SubPlan 2
