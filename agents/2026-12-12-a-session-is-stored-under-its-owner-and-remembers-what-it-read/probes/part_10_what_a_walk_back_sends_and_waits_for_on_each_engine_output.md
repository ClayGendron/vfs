# What a walk back sends and waits for, on SQLite and on Postgres 16

The output of [the probe](part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py), run again on 2026-12-13 for part 10's amendment, with sections 5 to 10 added, against `dev` at `63e83d8d` (no file under `src/` differs at `c71e8037`, the checkout it was run on) with `uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py`, on SQLite 3.53.1 in a file and on PostgreSQL 16.16 over a local socket through `psycopg`, in the schema `part_10_walk`, which the run dropped. Every call is the system authority's. Times are of one machine, research only, and no test reads one.

What it shows, read for part 10:

- **A move back onto a path a delete left is served** on both engines, held to its vid: a deleted row holds no name. A walk needs no holding name to move an entry back onto a path where it deleted a made entry.
- **A restore by path brings back the newest deleted entry at the path,** and a restore held to an older deleted entry's vid there is refused `vfs.conflict`. A made entry deleted where it stands therefore hides an older deleted entry at the same path from a later restore; deleted under a holding name beside it, it does not, and the older entry comes back held to its own vid.
- **A write of the same body with the executable bit of before, held to the vid a `chmod` left,** puts the bit back as a new version; sent again it answers `unchanged`. A delete with `cascade=False` of a directory that holds only deleted rows is served; with a live file in it, it is refused `vfs.not_empty`.
- **A walk of 10,000 entries through the public verbs:** a batch write of 1,000 bodies held to vids is 9 statements on both engines; a batch delete 4; a batch restore 6; a batch move about 12 for each moved file, 12,005 for 1,000 and 305 for 25. The body read of 10,000 earlier versions is 3 statements. The one read of 10,000 entries by id is one statement; on a table where those ids are most of the rows both engines scan it, and 100 ids are read by `ix_vfs_entries_entry_id`.
- **What waits on one batch:** while a batch of 10,000 deletes ran, a read and a `stat` of other files answered on both engines before it ended, and so did a plain read on another SQLite connection, in about a millisecond. On SQLite a write and a move of other files waited for the batch, and a writer allowed 200 ms was refused `database is locked`. On Postgres a write of another file answered before the batch ended, and a move waited on the mount's lock row (`transactionid ShareLock` behind `SELECT vfs_lock.id`) until the batch committed.
- **The stand-ins of section 4.** The record stand-in carries a column `undoes`, null on every row, which the read does not use. Its paged read of 8,333 rows of one life among 110,000 is 2 statements. The stamp stand-in shows that one `UPDATE ... FROM (VALUES ...)` of 10,000 paths, which Postgres ran in about 0.7 s by the primary key, took about 23 s on SQLite, whose planner, with no statistics, put the stamps of the session outside the values and scanned the values once a stamp; a read of the current stamps by path followed by one keyed `UPDATE` sent with many parameter sets took about 0.2 s on SQLite and 0.4 s on Postgres, by the primary key on both.
- **Section 5, the order of one delete batch.** A `delete(cascade=False)` that names a made directory before its files is refused `vfs.not_empty` on both engines; the files first and the directory last is served, with the directory held to the vid read before the batch or not held.
- **Section 6, a directory the session restored.** Its members, read by the set's root in one statement on `ix_vfs_entries_trash_root`, keep the versions they had through the restore, which moves the directory's version alone. Another caller's file two levels beneath it moves no version of the directory, and the range read of its live subtree on `ix_vfs_entries_live_path`, one statement, finds it among seven entries, the one that is no member. One `delete(cascade=True)` that names the directory and every live entry beneath it, each held to the vid read, is served when nothing changed and leaves one set that a restore brings back whole; it is refused `vfs.conflict` when another caller made a file in a subdirectory, or wrote a member, after the read. A directory with 1,010 entries beneath it is named in one such delete of 7 statements.
- **Section 7.** A restore held to a deleted row and a move back held to its vid, each into a directory another caller deleted, are refused `vfs.not_found` at that directory on both engines.
- **Section 8, an entry made and then removed.** Deleted alone, it is the root of its own trash set; its restore is refused `vfs.exists` while another caller's file stands at its path and `vfs.conflict` once that file is deleted; destroyed at its trash path, it leaves no row; made in a directory that is then deleted whole, it is a member of the directory's set and comes back live with the directory's restore.
- **Section 9, a batch undone.** A batch refused by one stale vid changes nothing; the batch sent before it is written back to the session's bodies held to the vids it answered. When another caller writes one of its files first, the undo as one batch is refused whole, and sent one step a call it returns the other two. A delete answers the entry at the version it had and leaves its row one version later, so the restore that undoes it is served held to the trash view's vid and refused held to the delete's answered vid; a delete held to a restore's answered vid, and a move held to a move's, are served.
- **Section 10, the declared sizes.** Four batches each: a write of 250 is 9 statements, a delete of 250 4, a restore of 250 6, and a move of 10 125, each about a tenth of a second on both engines, a write of 250 on Postgres up to 570 ms of row locks on its own files.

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

- **the files as they were before the turn, one batch write:** 6061 ms
- **the plan's read of the 10,000 entries by id, one statement of 10,000 binds:** 10,000 rows in 123 ms
- **its plan:** SCAN vfs_entries
- **the same read of 100 ids, its plan:** SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)
- **the read of 10,000 earlier bodies through the storage's version seam, one call:** 10,000 rows, success True, 3 statements in 1302 ms: 1 x `SELECT vfs_entries.entry_id, vfs_entries.body_version,`; 1 x `WITH req(eid, target_v)`; 1 x `SELECT vfs_versions.entry_id, vfs_versions.version_number,`
- **its first row:** `/w/f00000.md` v1 'before 0\n'
- **a body put back: `write(entries=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 9 to 9; ms a batch 252 to 478, 3186 in all
- **a body put back: `write(entries=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 1 x `UPDATE vfs_entries SET`; 1 x `SELECT vfs_meta.grant_revision`; 1 x `SELECT vfs_entries.entry_id, CAST(vfs_content.content`; 1 x `UPDATE vfs_versions SET`; 1 x `INSERT INTO vfs_versions`; 1 x `DELETE FROM vfs_content`; 1 x `DELETE FROM vfs_blobs`; 1 x `INSERT INTO vfs_content`
- **the first file's versions after it:** 3 rows; it reads 'before 0\n'
- **a made file deleted: `delete(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 4 to 4; ms a batch 90 to 119, 1024 in all
- **a made file deleted: `delete(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 2 x `UPDATE vfs_entries SET`
- **the trash view's vids of the deleted rows, one batch stat:** 10,000 rows
- **a deleted file restored: `restore(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 6 to 6; ms a batch 145 to 487, 2037 in all
- **a deleted file restored: `restore(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 1 x `WITH targets(p) AS`; 2 x `UPDATE vfs_entries SET`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.path,`
- **a moved file moved back: `move(moves=, if_vids=)`:** 1 batches of 1000, 0 refused; statements a batch 12005 to 12005; ms a batch 13115 to 13115, 13115 in all
- **a moved file moved back: `move(moves=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 3001 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 2001 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 2 x `SELECT vfs_principal_revisions.revision`; 2000 x `SELECT vfs_grants.path_prefix, vfs_grants.level`; 3000 x `UPDATE vfs_entries SET`; 1000 x `UPDATE vfs_edges SET`; 1000 x `UPDATE vfs_segments SET`
- **the rest moved back in small batches:** 360 batches of 25, 0 refused; statements a batch 305 to 305; ms a batch 227 to 546, 111080 in all
- **the rest moved back in small batches, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 76 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 51 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 2 x `SELECT vfs_principal_revisions.revision`; 50 x `SELECT vfs_grants.path_prefix, vfs_grants.level`; 75 x `UPDATE vfs_entries SET`; 25 x `UPDATE vfs_edges SET`; 25 x `UPDATE vfs_segments SET`

### 3. What waits while one batch of 10,000 deletes runs

- **on another connection while the batch ran:** a plain read on another connection returned 10,000 live rows in 1.1 ms; a writer that waits 200 ms began
- **the batch:** success True, ended at 993 ms
- **read of another file:** answered at 271 ms, before the batch ended
- **stat of another file:** answered at 283 ms, before the batch ended
- **write of another file:** answered at 1028 ms, after the batch ended
- **move of another file:** answered at 1134 ms, after the batch ended

### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid

- **the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000:** 8,333 rows in 2 statements, 30 ms
- **a later page's plan:** SEARCH p10_changes USING INDEX ix_p10_life (life=? AND turn_number>? AND turn_number<?)
- **one statement of 30,001 binds moves the kept stamps of 10,000 put-back paths:** the driver reports no row count in 22955 ms; another session's rows changed 0; a path whose stamp held another vid kept `other`
- **its plan:** MATERIALIZE v / SCAN 10000 CONSTANT ROWS / SEARCH s USING PRIMARY KEY (session_key=?) / CORRELATED SCALAR SUBQUERY 10001 / SEARCH m USING PRIMARY KEY (session_key=? AND path=?) / SCAN v
- **the current stamps of 10,000 paths read in chunks of 8,000, then one keyed update sent with 9,999 parameter sets:** 10,000 rows read in 2 statements, 165 ms; 9,999 stamps moved in 52 ms; a path whose stamp held another vid kept `other`
- **the read's plan for 100 paths:** SEARCH s USING PRIMARY KEY (session_key=? AND path=?) / CORRELATED SCALAR SUBQUERY 1 / SEARCH m USING PRIMARY KEY (session_key=? AND path=?)

### 5. The order inside one delete batch, and a made directory held to its vid

- **`delete(cascade=False)` of the files, then the directory, the directory held to the vid read before the batch:** `/p1/b` deleted v1, `/p1/a` deleted v1, `/p1` deleted v1
- **`delete(cascade=False)` of the directory, then the files, the directory held to the vid read before the batch:** refused: vfs.not_empty at /p2
- **`delete(cascade=False)` of the files, then the directory, the directory not held:** `/p3/b` deleted v1, `/p3/a` deleted v1, `/p3` deleted v1

### 6. A directory the session restored, another caller's entry beneath it, and one delete held to every vid beneath

- **the members of `/r/d`'s trash set, read before the restore by the set's root:** 6 rows in 1 statement
- **its plan:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root (trash_root_id=?)
- **the session restores `/r/d`:** `/r/d` created v3
- **the members' versions after the restore:** `/r/d/g.txt` v1, `/r/d/sub` v1, `/r/d/sub/deep` v1, `/r/d/sub/f1.txt` v1, `/r/d/sub/f2.txt` v1, `/r/d/sub/deep/f3.txt` v1
- **another caller writes `/r/d/sub/deep/other.txt`; `/r/d`'s version then:** 3
- **the range read of `/r/d`'s live subtree:** 7 entries in 1 statement; not among the restore's members: ['/r/d/sub/deep/other.txt']
- **its plan:** SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)
- **one `delete(cascade=True)` naming `/s/d` and its 6 live entries, each held to the vid read, nothing changed since:** `/s/d` deleted v3, `/s/d/g.txt` deleted v1, `/s/d/sub` deleted v1 and 4 more; 7 statements
- **a restore of `/s/d` then brings back:** `/s/d` created v5; `/s/d/sub/deep/f3.txt` live: True
- **the vids read, then another caller makes `/s/d/sub/deep/late.txt`; the same delete:** refused: vfs.conflict at /s/d/sub/deep; `/s/d` live: True
- **the vids read, then another caller writes the member `/s/d/sub/f1.txt`; the same delete:** refused: vfs.conflict at /s/d/sub/f1.txt; `/s/d` live: True
- **one delete naming `/big/d` and its 1010 live entries, each held:** `/big/d` deleted v3, `/big/d/s0` deleted v1, `/big/d/s0/f0000.txt` deleted v1 and 1008 more; the range read 1 statement, the delete 7 statements, 112 ms

### 7. A restore and a move back into a directory another caller deleted

- **the session deleted `/a7/x.txt`, another caller then `/a7`; a restore held to the session's deleted row:** refused: vfs.not_found at /a7
- **the session moved `/b7/y.txt` to `/c7/y.txt`, another caller deleted `/b7`; the move back held to its vid:** refused: vfs.not_found at /b7
- **`/b7` as a stat of its path answers:** not found

### 8. An entry the session made and then removed

- **made, then deleted:** `/m8/tmp.txt` deleted, root of its own set
- **a step-by-step undo's restore of it, held to its deleted vid, while another caller's file is live there:** refused: vfs.exists at /m8/tmp.txt
- **the same after another caller deleted its file there:** refused: vfs.conflict at /m8/tmp.txt
- **made, deleted, then destroyed at its trash path, as the retention pass destroys beneath /tmp:** `/.vfs/trash/m8/s2.txt` destroyed v2
- **its rows then:** no row
- **a file made in a directory that is then deleted whole:** `/n8/made.txt` deleted, a member of another root's set
- **after a restore of the directory, the made file is live again:** True

### 9. A walk stopped by a race, and its sent batches undone held to the vids they answered

- **the walk's first batch puts three bodies back:** `/c9/f0.txt` updated v3, `/c9/f1.txt` updated v3, `/c9/f2.txt` updated v3
- **another caller writes `/c9/f4.txt`; the second batch:** refused: vfs.conflict at /c9/f4.txt; `/c9/f3.txt` reads 'session /c9/f3.txt\n'
- **the first batch undone, the session's bodies held to the vids it answered:** `/c9/f0.txt` updated v4, `/c9/f1.txt` updated v4, `/c9/f2.txt` updated v4; `/c9/f0.txt` reads 'session /c9/f0.txt\n'
- **a batch put back, then another caller writes `/c9/f1.txt`, then its undo as one batch:** refused: vfs.conflict at /c9/f1.txt
- **the same undo sent one step a call:** `/c9/f0.txt` updated v6 | refused: vfs.conflict at /c9/f1.txt | `/c9/f2.txt` updated v6
- **the walk's delete answers:** `/c9/m0.txt` deleted v1, `/c9/m1.txt` deleted v1
- **the trash view of the rows it left:** `/.vfs/trash/c9/m0.txt` v2, `/.vfs/trash/c9/m1.txt` v2
- **the delete's answered vids equal the trash view's:** False
- **its undo, a restore held to the vids the delete answered:** refused: vfs.conflict at /c9/m0.txt; vfs.conflict at /c9/m1.txt
- **its undo, a restore held to the trash view's vids, read by one stat of the trash paths:** `/c9/m0.txt` created v3, `/c9/m1.txt` created v3
- **a restore's undo, a delete held to the vids the restore answered:** `/c9/m0.txt` deleted v3, `/c9/m1.txt` deleted v3
- **a move back:** `/c9/y.txt` created v2
- **undone by a move held to the vid it answered:** `/c9/x.txt` created v3

### 10. Batches at the declared sizes, 250 entries and 10 moves, four of each

- **`write` of 250 bodies held to vids:** 9 to 9 statements, 77 to 102 ms, 0 refused
- **`delete` of 250 held:** 4 to 4 statements, 31 to 46 ms, 0 refused
- **`restore` of 250 held:** 6 to 6 statements, 59 to 71 ms, 0 refused
- **`move` of 10 held:** 125 to 125 statements, 102 to 153 ms, 0 refused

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

- **the files as they were before the turn, one batch write:** 10544 ms
- **the plan's read of the 10,000 entries by id, one statement of 10,000 binds:** 10,000 rows in 236 ms
- **its plan:** Seq Scan on vfs_entries (actual rows=10000 loops=1) / Filter: (entry_id = ANY ('{01a26faa-cc87-db07-ada1-80ac9aefd7ca,01a26faa-cc87-db07-ada1-80ac9aefd7cb,01a26faa-cc87-db07-ada1-80ac9aefd7cc,01a26faa-cc87-db07-ada / Rows Removed by Filter: 19 / Buffers: shared hit=589
- **the same read of 100 ids, its plan:** Bitmap Heap Scan on vfs_entries (actual rows=100 loops=1) / Recheck Cond: (entry_id = ANY ('{01a26faa-cc87-db07-ada1-80ac9aefd7ca,01a26faa-cc87-db07-ada1-80ac9aefd7cb,01a26faa-cc87-db07-ada1-80ac9aefd7cc,01a26faa-cc87-db / Heap Blocks: exact=8 / Buffers: shared hit=208
- **the read of 10,000 earlier bodies through the storage's version seam, one call:** 10,000 rows, success True, 3 statements in 3098 ms: 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.body_version,`; 1 x `WITH req(eid, target_v)`; 1 x `SELECT part_10_walk.vfs_versions.entry_id, part_10_walk.vfs_versions.version_number,`
- **its first row:** `/w/f00000.md` v1 'before 0\n'
- **a body put back: `write(entries=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 9 to 9; ms a batch 913 to 1437, 11555 in all
- **a body put back: `write(entries=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 1 x `UPDATE part_10_walk.vfs_entries SET`; 1 x `SELECT part_10_walk.vfs_meta.grant_revision`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_content.content,`; 1 x `UPDATE part_10_walk.vfs_versions SET`; 1 x `INSERT INTO part_10_walk.vfs_versions`; 1 x `DELETE FROM part_10_walk.vfs_content`; 1 x `DELETE FROM part_10_walk.vfs_blobs`; 1 x `INSERT INTO part_10_walk.vfs_content`
- **the first file's versions after it:** 3 rows; it reads 'before 0\n'
- **a made file deleted: `delete(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 4 to 4; ms a batch 193 to 446, 2360 in all
- **a made file deleted: `delete(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 2 x `UPDATE part_10_walk.vfs_entries SET`
- **the trash view's vids of the deleted rows, one batch stat:** 10,000 rows
- **a deleted file restored: `restore(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 6 to 6; ms a batch 244 to 517, 2997 in all
- **a deleted file restored: `restore(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 1 x `WITH targets(p) AS`; 2 x `UPDATE part_10_walk.vfs_entries SET`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`
- **a moved file moved back: `move(moves=, if_vids=)`:** 1 batches of 1000, 0 refused; statements a batch 12005 to 12005; ms a batch 11229 to 11229, 11229 in all
- **a moved file moved back: `move(moves=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 3001 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 2001 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 2 x `SELECT part_10_walk.vfs_principal_revisions.revision`; 2000 x `SELECT part_10_walk.vfs_grants.path_prefix, part_10_walk.vfs_grants.level`; 3000 x `UPDATE part_10_walk.vfs_entries SET`; 1000 x `UPDATE part_10_walk.vfs_edges SET`; 1000 x `UPDATE part_10_walk.vfs_segments SET`
- **the rest moved back in small batches:** 360 batches of 25, 0 refused; statements a batch 305 to 305; ms a batch 225 to 413, 109604 in all
- **the rest moved back in small batches, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 76 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 51 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 2 x `SELECT part_10_walk.vfs_principal_revisions.revision`; 50 x `SELECT part_10_walk.vfs_grants.path_prefix, part_10_walk.vfs_grants.level`; 75 x `UPDATE part_10_walk.vfs_entries SET`; 25 x `UPDATE part_10_walk.vfs_edges SET`; 25 x `UPDATE part_10_walk.vfs_segments SET`

### 3. What waits while one batch of 10,000 deletes runs

- **the batch:** success True, ended at 1785 ms
- **read of another file:** answered at 265 ms, before the batch ended
- **stat of another file:** answered at 266 ms, before the batch ended
- **write of another file:** answered at 277 ms, before the batch ended
- **move of another file:** answered at 1809 ms, after the batch ended
- **locks not granted, sampled every 50 ms from 150 ms:** transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock`

### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid

- **the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000:** 8,333 rows in 2 statements, 18 ms
- **a later page's plan:** Limit (actual rows=5001 loops=1) / Buffers: shared hit=139 / ->  Sort (actual rows=5001 loops=1) / Sort Key: turn_number DESC, id DESC / Sort Method: quicksort  Memory: 1078kB / Buffers: shared hit=139
- **one statement of 30,001 binds moves the kept stamps of 10,000 put-back paths:** 9,999 rows changed in 716 ms; another session's rows changed 0; a path whose stamp held another vid kept `other`
- **its plan:** Update on p10_stamps s / ->  Nested Loop / ->  Values Scan on "*VALUES*" / ->  Index Scan using p10_stamps_pkey on p10_stamps s / Index Cond: ((session_key = '1'::smallint) AND ((path)::text = ("*VALUES*".column1)::text)) / Filter: (("*VALUES*".column2 = (vid)::text) AND (turn_number = (SubPlan 2))) / SubPlan 2 / ->  Result
- **the current stamps of 10,000 paths read in chunks of 8,000, then one keyed update sent with 9,999 parameter sets:** 10,000 rows read in 2 statements, 206 ms; 9,999 stamps moved in 188 ms; a path whose stamp held another vid kept `other`
- **the read's plan for 100 paths:** Index Scan using p10_stamps_pkey on p10_stamps s / Index Cond: ((session_key = '1'::smallint) AND ((path)::text = ANY ('{/w/f00000.md,/w/f00001.md,/w/f00002.md,/w/f00003.md,/w/f00004.md,/w/f00005.md,/w/f00006.md / Filter: (turn_number = (SubPlan 2)) / SubPlan 2

### 5. The order inside one delete batch, and a made directory held to its vid

- **`delete(cascade=False)` of the files, then the directory, the directory held to the vid read before the batch:** `/p1/b` deleted v1, `/p1/a` deleted v1, `/p1` deleted v1
- **`delete(cascade=False)` of the directory, then the files, the directory held to the vid read before the batch:** refused: vfs.not_empty at /p2
- **`delete(cascade=False)` of the files, then the directory, the directory not held:** `/p3/b` deleted v1, `/p3/a` deleted v1, `/p3` deleted v1

### 6. A directory the session restored, another caller's entry beneath it, and one delete held to every vid beneath

- **the members of `/r/d`'s trash set, read before the restore by the set's root:** 6 rows in 1 statement
- **its plan:** Index Scan using ix_vfs_entries_trash_root on vfs_entries  (cost=0.29..8.30 rows=1 width=43) / Index Cond: (trash_root_id = '01a26fad-bab3-73b5-de20-9a0623870518'::uuid)
- **the session restores `/r/d`:** `/r/d` created v3
- **the members' versions after the restore:** `/r/d/g.txt` v1, `/r/d/sub` v1, `/r/d/sub/deep` v1, `/r/d/sub/deep/f3.txt` v1, `/r/d/sub/f1.txt` v1, `/r/d/sub/f2.txt` v1
- **another caller writes `/r/d/sub/deep/other.txt`; `/r/d`'s version then:** 3
- **the range read of `/r/d`'s live subtree:** 7 entries in 1 statement; not among the restore's members: ['/r/d/sub/deep/other.txt']
- **its plan:** Index Scan using ix_vfs_entries_live_path on vfs_entries  (cost=0.29..8.31 rows=1 width=30) / Index Cond: (((path)::text > '/r/d/'::text) AND ((path)::text < '/r/d0'::text))
- **one `delete(cascade=True)` naming `/s/d` and its 6 live entries, each held to the vid read, nothing changed since:** `/s/d` deleted v3, `/s/d/g.txt` deleted v1, `/s/d/sub` deleted v1 and 4 more; 7 statements
- **a restore of `/s/d` then brings back:** `/s/d` created v5; `/s/d/sub/deep/f3.txt` live: True
- **the vids read, then another caller makes `/s/d/sub/deep/late.txt`; the same delete:** refused: vfs.conflict at /s/d/sub/deep; `/s/d` live: True
- **the vids read, then another caller writes the member `/s/d/sub/f1.txt`; the same delete:** refused: vfs.conflict at /s/d/sub/f1.txt; `/s/d` live: True
- **one delete naming `/big/d` and its 1010 live entries, each held:** `/big/d` deleted v3, `/big/d/s0` deleted v1, `/big/d/s0/f0000.txt` deleted v1 and 1008 more; the range read 1 statement, the delete 7 statements, 257 ms

### 7. A restore and a move back into a directory another caller deleted

- **the session deleted `/a7/x.txt`, another caller then `/a7`; a restore held to the session's deleted row:** refused: vfs.not_found at /a7
- **the session moved `/b7/y.txt` to `/c7/y.txt`, another caller deleted `/b7`; the move back held to its vid:** refused: vfs.not_found at /b7
- **`/b7` as a stat of its path answers:** not found

### 8. An entry the session made and then removed

- **made, then deleted:** `/m8/tmp.txt` deleted, root of its own set
- **a step-by-step undo's restore of it, held to its deleted vid, while another caller's file is live there:** refused: vfs.exists at /m8/tmp.txt
- **the same after another caller deleted its file there:** refused: vfs.conflict at /m8/tmp.txt
- **made, deleted, then destroyed at its trash path, as the retention pass destroys beneath /tmp:** `/.vfs/trash/m8/s2.txt` destroyed v2
- **its rows then:** no row
- **a file made in a directory that is then deleted whole:** `/n8/made.txt` deleted, a member of another root's set
- **after a restore of the directory, the made file is live again:** True

### 9. A walk stopped by a race, and its sent batches undone held to the vids they answered

- **the walk's first batch puts three bodies back:** `/c9/f0.txt` updated v3, `/c9/f1.txt` updated v3, `/c9/f2.txt` updated v3
- **another caller writes `/c9/f4.txt`; the second batch:** refused: vfs.conflict at /c9/f4.txt; `/c9/f3.txt` reads 'session /c9/f3.txt\n'
- **the first batch undone, the session's bodies held to the vids it answered:** `/c9/f0.txt` updated v4, `/c9/f1.txt` updated v4, `/c9/f2.txt` updated v4; `/c9/f0.txt` reads 'session /c9/f0.txt\n'
- **a batch put back, then another caller writes `/c9/f1.txt`, then its undo as one batch:** refused: vfs.conflict at /c9/f1.txt
- **the same undo sent one step a call:** `/c9/f0.txt` updated v6 | refused: vfs.conflict at /c9/f1.txt | `/c9/f2.txt` updated v6
- **the walk's delete answers:** `/c9/m0.txt` deleted v1, `/c9/m1.txt` deleted v1
- **the trash view of the rows it left:** `/.vfs/trash/c9/m0.txt` v2, `/.vfs/trash/c9/m1.txt` v2
- **the delete's answered vids equal the trash view's:** False
- **its undo, a restore held to the vids the delete answered:** refused: vfs.conflict at /c9/m0.txt; vfs.conflict at /c9/m1.txt
- **its undo, a restore held to the trash view's vids, read by one stat of the trash paths:** `/c9/m0.txt` created v3, `/c9/m1.txt` created v3
- **a restore's undo, a delete held to the vids the restore answered:** `/c9/m0.txt` deleted v3, `/c9/m1.txt` deleted v3
- **a move back:** `/c9/y.txt` created v2
- **undone by a move held to the vid it answered:** `/c9/x.txt` created v3

### 10. Batches at the declared sizes, 250 entries and 10 moves, four of each

- **`write` of 250 bodies held to vids:** 9 to 9 statements, 232 to 570 ms, 0 refused
- **`delete` of 250 held:** 4 to 4 statements, 62 to 90 ms, 0 refused
- **`restore` of 250 held:** 6 to 6 statements, 98 to 113 ms, 0 refused
- **`move` of 10 held:** 125 to 125 statements, 123 to 158 ms, 0 refused
