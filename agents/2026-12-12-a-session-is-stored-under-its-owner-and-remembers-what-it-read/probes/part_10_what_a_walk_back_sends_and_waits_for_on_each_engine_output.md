# What a walk back sends and waits for, on SQLite and on Postgres 16

The output of [the probe](part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py), run again on 2026-12-13 for part 10's first amendment, with sections 5 to 10 added, and again the same day for its second, with sections 11 and 12 added, against `dev` at `63e83d8d` (no file under `src/` differs at `8c3c9c00`, the checkout this run was on); sections 13 and 14, added for its third, were run on their own the same day by the same functions on a fresh database of each engine, at `430f22d2`, and their output is placed after section 12 of each engine; section 15, added for the fourth round, was run the same way at `ce9ccbc5` and is placed after section 14; section 16, added for the fifth round, was run by the same functions with `16` as the argument, on each engine at once, at `1fe68df1`, in a file and a schema of its own, `part_10_index`, which the run dropped, and is placed after section 15 with `uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py`, on SQLite 3.53.1 in a file and on PostgreSQL 16.16 over a local socket through `psycopg`, in the schema `part_10_walk`, which the run dropped. Every call is the system authority's. Times are of one machine, research only, and no test reads one.

What it shows, read for part 10:

- **A move back onto a path a delete left is served** on both engines, held to its vid: a deleted row holds no name. A walk needs no holding name to move an entry back onto a path where it deleted a made entry.
- **A restore by path brings back the newest deleted entry at the path,** and a restore held to an older deleted entry's vid there is refused `vfs.conflict`. A made entry deleted where it stands therefore hides an older deleted entry at the same path from a later restore; deleted under a holding name beside it, it does not, and the older entry comes back held to its own vid.
- **A write of the same body with the executable bit of before, held to the vid a `chmod` left,** puts the bit back as a new version; sent again it answers `unchanged`. A delete with `cascade=False` of a directory that holds only deleted rows is served; with a live file in it, it is refused `vfs.not_empty`.
- **A walk of 10,000 entries through the public verbs:** a batch write of 1,000 bodies held to vids is 9 statements on both engines; a batch delete 4; a batch restore 6; a batch move about 12 for each moved file, 12,005 for 1,000 and 305 for 25. The body read of 10,000 earlier versions is 3 statements. The one read of 10,000 entries by id is one statement; on a table where those ids are most of the rows both engines scan it, and 100 ids are read by `ix_vfs_entries_entry_id`.
- **What waits on one batch:** while a batch of 10,000 deletes ran, a read and a `stat` of other files answered on both engines before it ended, and so did a plain read on another SQLite connection, in about a millisecond. On SQLite a write and a move of other files waited for the batch, and a writer allowed 200 ms was refused `database is locked`. On Postgres a write of another file answered before the batch ended, and a move waited on the mount's lock row (`transactionid ShareLock` behind `SELECT vfs_lock.id`) until the batch committed.
- **The stand-ins of section 4.** The record stand-in carries a column `undoes`, null on every row, which the read does not use. Its paged read of 8,333 rows of one life among 110,000 is 2 statements. The stamp stand-in shows that one `UPDATE ... FROM (VALUES ...)` of 10,000 paths, which Postgres ran in about 0.9 s by the primary key, took about 18 s on SQLite, whose planner, with no statistics, put the stamps of the session outside the values and scanned the values once a stamp; a read of the current stamps by path followed by one keyed `UPDATE` sent with many parameter sets took about 0.2 s on SQLite and 0.3 s on Postgres, by the primary key on both.
- **Section 5, the order of one delete batch.** A `delete(cascade=False)` that names a made directory before its files is refused `vfs.not_empty` on both engines; the files first and the directory last is served, with the directory held to the vid read before the batch or not held.
- **Section 6, a directory the session restored.** Its members, read by the set's root in one statement on `ix_vfs_entries_trash_root`, keep the versions they had through the restore, which moves the directory's version alone. Another caller's file two levels beneath it moves no version of the directory, and the range read of its live subtree on `ix_vfs_entries_live_path`, one statement, finds it among seven entries, the one that is no member. One `delete(cascade=True)` that names the directory and every live entry beneath it, each held to the vid read, is served when nothing changed and leaves one set that a restore brings back whole; it is refused `vfs.conflict` when another caller made a file in a subdirectory, or wrote a member, after the read. A directory with 1,010 entries beneath it is named in one such delete of 7 statements.
- **Section 7.** A restore held to a deleted row and a move back held to its vid, each into a directory another caller deleted, are refused `vfs.not_found` at that directory on both engines.
- **Section 8, an entry made and then removed.** Deleted alone, it is the root of its own trash set; its restore is refused `vfs.exists` while another caller's file stands at its path and `vfs.conflict` once that file is deleted; destroyed at its trash path, it leaves no row; made in a directory that is then deleted whole, it is a member of the directory's set and comes back live with the directory's restore.
- **Section 9, a batch undone.** A batch refused by one stale vid changes nothing; the batch sent before it is written back to the session's bodies held to the vids it answered. When another caller writes one of its files first, the undo as one batch is refused whole, and sent one step a call it returns the other two. A delete answers the entry at the version it had and leaves its row one version later, so the restore that undoes it is served held to the trash view's vid and refused held to the delete's answered vid; a delete held to a restore's answered vid, and a move held to a move's, are served.
- **Section 10, the declared sizes.** Four batches each: a write of 250 is 9 statements, a delete of 250 4, a restore of 250 6, and a move of 10 125, each about a tenth of a second on both engines, a write of 250 on Postgres up to 478 ms of row locks on its own files.
- **Section 11, a restore with `to` and a restore of a member directory.** A restore with `to` brings the directory back at its new path one version later, with the rows of its set beneath it at their new paths and their versions unmoved, and leaves no row at the path it was deleted at; read by the set's root, before the restore, those rows are exactly the live entries beneath the new path after it. A delete at the new path leaves the entry in the trash there, and a restore by the path it was deleted at is then refused `vfs.not_found`; a move back to that path, held to its vid, moves no version beneath it, and a delete there naming it and every entry beneath, each held, is served and leaves one set that a restore by that path brings back whole. A directory restored with `to` with 1,010 entries beneath it is moved back by one held move of 19 statements. A member directory restored from a set whose root's path a new directory now holds brings back exactly the rows of the set beneath it, which a read by the root and its path range finds and a read by the root alone does not tell from the rest; deleted again with what came back, each held, it stands as the root of a set of its own.
- **Section 12.** Where a walk deleted a made file M and moved A back to M's path, and another caller then edited A, the undo's move of A is refused `vfs.conflict` and the undo's restore of M, which nobody changed, is refused `vfs.exists` at the path A still holds. A restored directory's delete naming the entries listed before another caller wrote beneath a subdirectory is refused `vfs.conflict` when held to the vids read with the list, and served, taking that caller's file to the trash, when held to vids read after the write.
- **Section 13, an entry the walk stepped twice.** A made file moved to its holding name and deleted there, a directory restored with `to` moved back and deleted there, and a file moved and then written: undone newest first, the second undo step on each, held to the vid its own walk step answered, is refused `vfs.conflict` on both engines with no other caller, and held to the vid the undo's step before it on the same entry answered, it is served.
- **Section 14, the reads of a restore's notes.** A set read by its root holds the root's own row. A member directory's entries, read by the set's root and the directory's path range, are a range of a trashed-path index on both engines once the table holds other deleted sets and after `ANALYZE`; on the fresh table each engine at times chose another index.
- **Section 15, the notes of many member directories.** For 200 member directories of two sets beside 10,000 other deleted rows after `ANALYZE`, one read a directory is 200 statements; one join of `(root, low, high)` values, a root in each row, returns the same 5,000 rows in one statement, planned on SQLite as constant rows with an index range of a trashed-path index for each; on Postgres the plain join is a hash join over a sequential scan of the table, as was the same values joined `LATERAL` with no fence in an earlier run of the section, which Postgres flattens into the plain join, and the values joined `LATERAL` to a select fenced by an `OFFSET` bound to 0 are a nested loop with an index range on `ix_vfs_entries_trashed_path` for each value row. The `LIKE` form of the generic floor returns the same rows. The restore of the 200 then brings back exactly the rows read, in 11 statements.
- **Section 16, the index a member directory's read needs.** On `vfs_entries` as the models build it, filled through the verbs with one deleted set of 224,401 rows, 20,400 member directories of 10 files, beside 4,000 small sets of 5 rows and 50,000 live files, after `ANALYZE`: on `ix_vfs_entries_trash_root (trash_root_id)` each value row of the join seeks the set's whole range, on SQLite by `trash_root_id=?` alone and on Postgres by a `BitmapAnd` of that index and a trashed-path index, and the notes read of 200 member directories took 5,991 ms on SQLite and 883 ms on Postgres, and of 10,000 245,316 ms and 40,432 ms; `dev`'s own `restore(paths=)` of 200 and of 10,000 member directories took 5,613 ms and 226,130 ms on SQLite and 345 ms and 21,628 ms on Postgres. On an index on `(trash_root_id, path)` partial on `trash_root_id IS NOT NULL` in its place, each value row is one range of it on both engines, and the same reads took 9 ms and 969 ms on SQLite and 10 ms and 688 ms on Postgres, and the restores 231 ms and 15,173 ms on SQLite and 271 ms and 21,741 ms on Postgres. Every shape of read of a set by its root plans that index on SQLite; on Postgres a small set by its root, by a list of roots, by the join of members to their roots and beneath a path does, and the large set, 38% of the table, by `=` or in a list with a small one is a sequential scan. On Postgres the index took 15.5 MB whole and 7.5 MB partial, on a table of 131.6 MB.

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

- **the files as they were before the turn, one batch write:** 5130 ms
- **the plan's read of the 10,000 entries by id, one statement of 10,000 binds:** 10,000 rows in 107 ms
- **its plan:** SCAN vfs_entries
- **the same read of 100 ids, its plan:** SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)
- **the read of 10,000 earlier bodies through the storage's version seam, one call:** 10,000 rows, success True, 3 statements in 1274 ms: 1 x `SELECT vfs_entries.entry_id, vfs_entries.body_version,`; 1 x `WITH req(eid, target_v)`; 1 x `SELECT vfs_versions.entry_id, vfs_versions.version_number,`
- **its first row:** `/w/f00000.md` v1 'before 0\n'
- **a body put back: `write(entries=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 9 to 9; ms a batch 230 to 423, 2821 in all
- **a body put back: `write(entries=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 1 x `UPDATE vfs_entries SET`; 1 x `SELECT vfs_meta.grant_revision`; 1 x `SELECT vfs_entries.entry_id, CAST(vfs_content.content`; 1 x `UPDATE vfs_versions SET`; 1 x `INSERT INTO vfs_versions`; 1 x `DELETE FROM vfs_content`; 1 x `DELETE FROM vfs_blobs`; 1 x `INSERT INTO vfs_content`
- **the first file's versions after it:** 3 rows; it reads 'before 0\n'
- **a made file deleted: `delete(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 4 to 4; ms a batch 88 to 114, 993 in all
- **a made file deleted: `delete(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 2 x `UPDATE vfs_entries SET`
- **the trash view's vids of the deleted rows, one batch stat:** 10,000 rows
- **a deleted file restored: `restore(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 6 to 6; ms a batch 144 to 356, 1768 in all
- **a deleted file restored: `restore(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 1 x `WITH targets(p) AS`; 2 x `UPDATE vfs_entries SET`; 1 x `SELECT vfs_entries.entry_id, vfs_entries.path,`
- **a moved file moved back: `move(moves=, if_vids=)`:** 1 batches of 1000, 0 refused; statements a batch 12005 to 12005; ms a batch 10338 to 10338, 10338 in all
- **a moved file moved back: `move(moves=, if_vids=)`, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 3001 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 2001 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 2 x `SELECT vfs_principal_revisions.revision`; 2000 x `SELECT vfs_grants.path_prefix, vfs_grants.level`; 3000 x `UPDATE vfs_entries SET`; 1000 x `UPDATE vfs_edges SET`; 1000 x `UPDATE vfs_segments SET`
- **the rest moved back in small batches:** 360 batches of 25, 0 refused; statements a batch 305 to 305; ms a batch 220 to 718, 101425 in all
- **the rest moved back in small batches, the statements of the last batch:** 1 x `SELECT vfs_lock.id`; 76 x `SELECT vfs_entries.entry_id, vfs_entries.parent_id,`; 51 x `SELECT vfs_entries.entry_id, vfs_entries.path,`; 2 x `SELECT vfs_principal_revisions.revision`; 50 x `SELECT vfs_grants.path_prefix, vfs_grants.level`; 75 x `UPDATE vfs_entries SET`; 25 x `UPDATE vfs_edges SET`; 25 x `UPDATE vfs_segments SET`

### 3. What waits while one batch of 10,000 deletes runs

- **on another connection while the batch ran:** a plain read on another connection returned 10,000 live rows in 0.8 ms; a writer that waits 200 ms was refused: database is locked
- **the batch:** success True, ended at 1175 ms
- **read of another file:** answered at 419 ms, before the batch ended
- **stat of another file:** answered at 440 ms, before the batch ended
- **write of another file:** answered at 1193 ms, after the batch ended
- **move of another file:** answered at 1288 ms, after the batch ended

### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid

- **the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000:** 8,333 rows in 2 statements, 22 ms
- **a later page's plan:** SEARCH p10_changes USING INDEX ix_p10_life (life=? AND turn_number>? AND turn_number<?)
- **one statement of 30,001 binds moves the kept stamps of 10,000 put-back paths:** the driver reports no row count in 18041 ms; another session's rows changed 0; a path whose stamp held another vid kept `other`
- **its plan:** MATERIALIZE v / SCAN 10000 CONSTANT ROWS / SEARCH s USING PRIMARY KEY (session_key=?) / CORRELATED SCALAR SUBQUERY 10001 / SEARCH m USING PRIMARY KEY (session_key=? AND path=?) / SCAN v
- **the current stamps of 10,000 paths read in chunks of 8,000, then one keyed update sent with 9,999 parameter sets:** 10,000 rows read in 2 statements, 154 ms; 9,999 stamps moved in 42 ms; a path whose stamp held another vid kept `other`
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
- **one delete naming `/big/d` and its 1010 live entries, each held:** `/big/d` deleted v3, `/big/d/s0` deleted v1, `/big/d/s0/f0000.txt` deleted v1 and 1008 more; the range read 1 statement, the delete 7 statements, 107 ms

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

- **`write` of 250 bodies held to vids:** 9 to 9 statements, 72 to 83 ms, 0 refused
- **`delete` of 250 held:** 4 to 4 statements, 30 to 34 ms, 0 refused
- **`restore` of 250 held:** 6 to 6 statements, 47 to 57 ms, 0 refused
- **`move` of 10 held:** 125 to 125 statements, 100 to 109 ms, 0 refused

### 11. A restore with `to` and a restore of a member directory: what each brings back, and the walk's step for each

- **`/k/e` deleted whole; its set's rows by its root:** ['/k/e', '/k/e/g1', '/k/e/s', '/k/e/s/g2']
- **the session restores it with `to="/k/e2"`:** `/k/e2` created v3
- **rows then:** `/k/e2` e0 v3 live; `/k/e2/g1` e1 v1 live; `/k/e2/s` e2 v1 live; `/k/e2/s/g2` e3 v1 live
- **the members read before it, at their paths after it, equal the live entries beneath `/k/e2`:** True
- **the same done at `/k/f`; a step that deletes at the restored path `/k/f2`:** `/k/f2` deleted v3; trash at `/k/f2`: True, at `/k/f`: False
- **a restore by `/k/f`, where it was deleted, then:** refused: vfs.not_found at /k/f
- **the walk's step for `/k/e2`: first a move from `/k/e2` back to the path the deleted row stood at, held to its vid:** `/k/e` created v4
- **rows then:** `/k/e` e0 v4 live; `/k/e/g1` e1 v1 live; `/k/e/s` e2 v1 live; `/k/e/s/g2` e3 v1 live
- **then the delete at `/k/e` naming it and every entry beneath, each held:** `/k/e` deleted v4, `/k/e/g1` deleted v1, `/k/e/s` deleted v1 and 1 more
- **a restore by `/k/e` then brings back:** `/k/e` created v6; `/k/e/s/g2` live: True
- **`/k/d` deleted whole and a new `/k/d` made; the set's rows by its root alone:** ['/k/d', '/k/d/g', '/k/d/s', '/k/d/s/f1', '/k/d/s/f2']
- **by its root and the range of `/k/d/s`:** ['/k/d/s', '/k/d/s/f1', '/k/d/s/f2']
- **the session restores the member directory `/k/d/s`:** `/k/d/s` created v2
- **rows then:** `/k/d` e0 v2 deleted in the set of e0; `/k/d` e1 v2 live; `/k/d/g` e2 v1 deleted in the set of e0; `/k/d/s` e3 v2 live; `/k/d/s/f1` e4 v1 live; `/k/d/s/f2` e5 v1 live
- **the walk's step for it, a delete naming `/k/d/s` and what came back beneath it, each held:** `/k/d/s` deleted v2, `/k/d/s/f1` deleted v1, `/k/d/s/f2` deleted v1
- **rows then:** `/k/d` e0 v2 deleted in the set of e0; `/k/d` e1 v3 live; `/k/d/g` e2 v1 deleted in the set of e0; `/k/d/s` e3 v3 deleted in the set of e3; `/k/d/s/f1` e4 v1 deleted in the set of e3; `/k/d/s/f2` e5 v1 deleted in the set of e3
- **a directory of 1,010 entries restored with `to`, moved back in one held move:** `/bm/d` created v4; 19 statements, 78 ms

### 12. An undo step blocked by an entry left before it, and the vids that hold a restored directory's delete

- **the session moved A from `/y/p.txt` to `/y/q.txt` and made M at `/y/p.txt`; the walk deletes M and moves A back:** `/y/p.txt` deleted v1 | `/y/p.txt` created v3
- **another caller edits A; the undo's move of A, held to the vid the walk's move answered:** refused: vfs.conflict at /y/p.txt
- **the undo's restore of M, held to its trash row's vid, though nobody changed M:** refused: vfs.exists at /y/p.txt
- **the list of `/w/d`'s entries read, another caller writes `/w/d/s/t/new.txt`, and the delete names the list held to vids read with the list, before the write:** refused: vfs.conflict at /w/d/s/t; `new.txt` live: True
- **the list of `/w/d`'s entries read, another caller writes `/w/d/s/t/new.txt`, and the delete names the list held to vids read after the write:** `/w/d` deleted v3, `/w/d/a.txt` deleted v1, `/w/d/s` deleted v1 and 3 more; `new.txt` live: False

### 13. The undo of an entry the walk stepped twice: each step held to the walk's answer, or to the undo's step before it

- **a holding name: the walk's move aside and delete there:** `/u13/m.txt.vfs-rewound-7` created v2 | `/u13/m.txt.vfs-rewound-7` deleted v2
- **the undo's restore, held to the trash row's vid:** `/u13/m.txt.vfs-rewound-7` created v4
- **the undo's move back, held to the vid the walk's move answered:** refused: vfs.conflict at /u13/m.txt.vfs-rewound-7
- **the same, held to the vid the undo's restore answered:** `/u13/m.txt` created v5
- **a restore with `to`: the walk's move back and delete there:** `/u13/e` created v4 | `/u13/e` deleted v4, `/u13/e/g1` deleted v1, `/u13/e/s` deleted v1 and 1 more
- **the undo's restore, held to the trash row's vid:** `/u13/e` created v6
- **the undo's move to `/u13/e2`, held to the vid the walk's move answered:** refused: vfs.conflict at /u13/e
- **the same, held to the vid the undo's restore answered:** `/u13/e2` created v7; `/u13/e2/s/g2` live: True
- **a file moved and then written: the walk's write and move back:** `/u13/y.txt` updated v4 | `/u13/x.txt` created v5
- **the undo's move, held to the vid the walk's move answered:** `/u13/y.txt` created v6
- **the undo's write, held to the vid the walk's write answered:** refused: vfs.conflict at /u13/y.txt
- **the same, held to the vid the undo's move answered:** `/u13/y.txt` updated v7; reads "the session's\n"

### 14. The reads a restore's notes rest on: a member directory's entries, and the root in its own set

- **`/n14/d` deleted whole with 1,010 entries; rows read by its set's root:** 1011, of which the root itself 1
- **a member directory's read, by the root and the range of `/n14/d/s3`:** 100 rows
- **its plan on this mount's table as it stands:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trashed_path (path>? AND path<?)
- **its plan with 10,000 more deleted rows in five other sets:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trashed_path (path>? AND path<?)
- **and after `ANALYZE`:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trashed_path (path>? AND path<?)

### 15. The notes of 200 member directories of two sets: one read a directory, and one join of their values a chunk

- **one read a directory:** 5000 rows, 200 statements, 92 ms
- **one join of `(root, low, high)` values, a root in each row:** 5000 rows, 1 statements, 15 ms
- **the same join on `LIKE` patterns, the generic floor's form:** 5000 rows, 1 statements, 128 ms
- **every form returns the same rows:** True
- **the join's plan:** CO-ROUTINE v / SCAN 200 CONSTANT ROWS / SCAN v / SEARCH e USING INDEX ix_vfs_entries_trashed_owner_path (path>? AND path<?)
- **the `LIKE` join's plan:** CO-ROUTINE v / SCAN 200 CONSTANT ROWS / SCAN v / SEARCH e USING INDEX ix_vfs_entries_trash_root (trash_root_id=?)
- **`restore(paths=)` of the 200 member directories:** served in 11 statements; the files it brought back equal the rows read: True

### 16. The index a member directory's read needs, on `vfs_entries` itself, at one large set beside many small ones

- **the table, built through the verbs:** 294,455 rows, 244,401 deleted; the large set 224,401 rows, 20,400 member directories of 10 files; 4,000 small sets of 5 rows; 249 s to build

**With `ix_vfs_entries_trash_root (trash_root_id)`, as the models declare it:**

- **the notes read of 200 member directories:** 2,000 rows, 5,991 ms
- **its plan:** CO-ROUTINE v / SCAN 3 CONSTANT ROWS / SCAN v / SEARCH e USING INDEX ix_vfs_entries_trash_root (trash_root_id=?)
- **the notes read of 10,000 member directories:** 100,000 rows, 245,316 ms
- **its plan:** CO-ROUTINE v / SCAN 3 CONSTANT ROWS / SCAN v / SEARCH e USING INDEX ix_vfs_entries_trash_root (trash_root_id=?)
- **`restore(paths=)` of 200 member directories:** served, 11 statements, 5,613 ms
- **`restore(paths=)` of 10,000 more:** served, 61 statements, 226,130 ms

**With `ix_vfs_entries_trash_root_path (trash_root_id, path) WHERE trash_root_id IS NOT NULL` in its place; the large set now 112,201 rows:**

- **the notes read of 200 member directories:** 2,000 rows, 9 ms
- **its plan:** CO-ROUTINE v / SCAN 3 CONSTANT ROWS / SCAN v / SEARCH e USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)
- **the notes read of 10,000 member directories:** 100,000 rows, 969 ms
- **its plan:** CO-ROUTINE v / SCAN 3 CONSTANT ROWS / SCAN v / SEARCH e USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)
- **plan of the large set by its root (`destroy_plan`, `destroy_rows`):** SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=?)
- **plan of a small set by its root:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=?)
- **plan of sets by a list of roots (`_restore_sets`, `destroy_expired_roots`), the large and a small:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=?)
- **plan of sets by a list of roots, a small one twice:** SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=?)
- **plan of members joined to their roots (`destroy_plan`):** SEARCH r USING INDEX ix_vfs_entries_trashed_path (path=? AND deleted_at>?) / SEARCH e USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=?)
- **plan of a set's rows beneath a path (`_plan_moved_restore`, `_restore_member_subtrees`, `subtrees`):** SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)
- **`restore(paths=)` of 200 member directories:** served, 11 statements, 231 ms
- **`restore(paths=)` of 10,000 more:** served, 61 statements, 15,173 ms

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

- **the files as they were before the turn, one batch write:** 9225 ms
- **the plan's read of the 10,000 entries by id, one statement of 10,000 binds:** 10,000 rows in 139 ms
- **its plan:** Seq Scan on vfs_entries (actual rows=10000 loops=1) / Filter: (entry_id = ANY ('{01a26fc2-a468-ebf8-d742-f2920cf4320d,01a26fc2-a468-ebf8-d742-f2920cf4320e,01a26fc2-a468-ebf8-d742-f2920cf4320f,01a26fc2-a468-ebf8-d74 / Rows Removed by Filter: 19 / Buffers: shared hit=589
- **the same read of 100 ids, its plan:** Bitmap Heap Scan on vfs_entries (actual rows=100 loops=1) / Recheck Cond: (entry_id = ANY ('{01a26fc2-a468-ebf8-d742-f2920cf4320d,01a26fc2-a468-ebf8-d742-f2920cf4320e,01a26fc2-a468-ebf8-d742-f2920cf4320f,01a26fc2-a468-eb / Heap Blocks: exact=8 / Buffers: shared hit=208
- **the read of 10,000 earlier bodies through the storage's version seam, one call:** 10,000 rows, success True, 3 statements in 1950 ms: 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.body_version,`; 1 x `WITH req(eid, target_v)`; 1 x `SELECT part_10_walk.vfs_versions.entry_id, part_10_walk.vfs_versions.version_number,`
- **its first row:** `/w/f00000.md` v1 'before 0\n'
- **a body put back: `write(entries=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 9 to 9; ms a batch 718 to 1011, 8946 in all
- **a body put back: `write(entries=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 1 x `UPDATE part_10_walk.vfs_entries SET`; 1 x `SELECT part_10_walk.vfs_meta.grant_revision`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_content.content,`; 1 x `UPDATE part_10_walk.vfs_versions SET`; 1 x `INSERT INTO part_10_walk.vfs_versions`; 1 x `DELETE FROM part_10_walk.vfs_content`; 1 x `DELETE FROM part_10_walk.vfs_blobs`; 1 x `INSERT INTO part_10_walk.vfs_content`
- **the first file's versions after it:** 3 rows; it reads 'before 0\n'
- **a made file deleted: `delete(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 4 to 4; ms a batch 159 to 353, 1858 in all
- **a made file deleted: `delete(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 2 x `UPDATE part_10_walk.vfs_entries SET`
- **the trash view's vids of the deleted rows, one batch stat:** 10,000 rows
- **a deleted file restored: `restore(paths=, if_vids=)`:** 10 batches of 1000, 0 refused; statements a batch 6 to 6; ms a batch 233 to 453, 2737 in all
- **a deleted file restored: `restore(paths=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 1 x `WITH targets(p) AS`; 2 x `UPDATE part_10_walk.vfs_entries SET`; 1 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`
- **a moved file moved back: `move(moves=, if_vids=)`:** 1 batches of 1000, 0 refused; statements a batch 12005 to 12005; ms a batch 10286 to 10286, 10286 in all
- **a moved file moved back: `move(moves=, if_vids=)`, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 3001 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 2001 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 2 x `SELECT part_10_walk.vfs_principal_revisions.revision`; 2000 x `SELECT part_10_walk.vfs_grants.path_prefix, part_10_walk.vfs_grants.level`; 3000 x `UPDATE part_10_walk.vfs_entries SET`; 1000 x `UPDATE part_10_walk.vfs_edges SET`; 1000 x `UPDATE part_10_walk.vfs_segments SET`
- **the rest moved back in small batches:** 360 batches of 25, 0 refused; statements a batch 305 to 305; ms a batch 212 to 346, 95165 in all
- **the rest moved back in small batches, the statements of the last batch:** 1 x `SELECT part_10_walk.vfs_lock.id`; 76 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.parent_id,`; 51 x `SELECT part_10_walk.vfs_entries.entry_id, part_10_walk.vfs_entries.path,`; 2 x `SELECT part_10_walk.vfs_principal_revisions.revision`; 50 x `SELECT part_10_walk.vfs_grants.path_prefix, part_10_walk.vfs_grants.level`; 75 x `UPDATE part_10_walk.vfs_entries SET`; 25 x `UPDATE part_10_walk.vfs_edges SET`; 25 x `UPDATE part_10_walk.vfs_segments SET`

### 3. What waits while one batch of 10,000 deletes runs

- **the batch:** success True, ended at 1610 ms
- **read of another file:** answered at 251 ms, before the batch ended
- **stat of another file:** answered at 241 ms, before the batch ended
- **write of another file:** answered at 263 ms, before the batch ended
- **move of another file:** answered at 1631 ms, after the batch ended
- **locks not granted, sampled every 50 ms from 150 ms:** transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock` | transactionid ShareLock by `SELECT part_10_walk.vfs_lock.id 
FROM part_10_walk.vfs_lock`

### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid

- **the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000:** 8,333 rows in 2 statements, 23 ms
- **a later page's plan:** Limit (actual rows=5001 loops=1) / Buffers: shared hit=139 / ->  Sort (actual rows=5001 loops=1) / Sort Key: turn_number DESC, id DESC / Sort Method: quicksort  Memory: 1078kB / Buffers: shared hit=139
- **one statement of 30,001 binds moves the kept stamps of 10,000 put-back paths:** 9,999 rows changed in 858 ms; another session's rows changed 0; a path whose stamp held another vid kept `other`
- **its plan:** Update on p10_stamps s / ->  Nested Loop / ->  Values Scan on "*VALUES*" / ->  Index Scan using p10_stamps_pkey on p10_stamps s / Index Cond: ((session_key = '1'::smallint) AND ((path)::text = ("*VALUES*".column1)::text)) / Filter: (("*VALUES*".column2 = (vid)::text) AND (turn_number = (SubPlan 2))) / SubPlan 2 / ->  Result
- **the current stamps of 10,000 paths read in chunks of 8,000, then one keyed update sent with 9,999 parameter sets:** 10,000 rows read in 2 statements, 167 ms; 9,999 stamps moved in 150 ms; a path whose stamp held another vid kept `other`
- **the read's plan for 100 paths:** Index Scan using p10_stamps_pkey on p10_stamps s / Index Cond: ((session_key = '1'::smallint) AND ((path)::text = ANY ('{/w/f00000.md,/w/f00001.md,/w/f00002.md,/w/f00003.md,/w/f00004.md,/w/f00005.md,/w/f00006.md / Filter: (turn_number = (SubPlan 2)) / SubPlan 2

### 5. The order inside one delete batch, and a made directory held to its vid

- **`delete(cascade=False)` of the files, then the directory, the directory held to the vid read before the batch:** `/p1/b` deleted v1, `/p1/a` deleted v1, `/p1` deleted v1
- **`delete(cascade=False)` of the directory, then the files, the directory held to the vid read before the batch:** refused: vfs.not_empty at /p2
- **`delete(cascade=False)` of the files, then the directory, the directory not held:** `/p3/b` deleted v1, `/p3/a` deleted v1, `/p3` deleted v1

### 6. A directory the session restored, another caller's entry beneath it, and one delete held to every vid beneath

- **the members of `/r/d`'s trash set, read before the restore by the set's root:** 6 rows in 1 statement
- **its plan:** Index Scan using ix_vfs_entries_trash_root on vfs_entries  (cost=0.29..8.30 rows=1 width=42) / Index Cond: (trash_root_id = '01a26fc5-2b49-651d-e8e2-64c824526dd1'::uuid)
- **the session restores `/r/d`:** `/r/d` created v3
- **the members' versions after the restore:** `/r/d/g.txt` v1, `/r/d/sub` v1, `/r/d/sub/deep` v1, `/r/d/sub/deep/f3.txt` v1, `/r/d/sub/f1.txt` v1, `/r/d/sub/f2.txt` v1
- **another caller writes `/r/d/sub/deep/other.txt`; `/r/d`'s version then:** 3
- **the range read of `/r/d`'s live subtree:** 7 entries in 1 statement; not among the restore's members: ['/r/d/sub/deep/other.txt']
- **its plan:** Index Scan using ix_vfs_entries_live_path on vfs_entries  (cost=0.29..8.31 rows=1 width=29) / Index Cond: (((path)::text > '/r/d/'::text) AND ((path)::text < '/r/d0'::text))
- **one `delete(cascade=True)` naming `/s/d` and its 6 live entries, each held to the vid read, nothing changed since:** `/s/d` deleted v3, `/s/d/g.txt` deleted v1, `/s/d/sub` deleted v1 and 4 more; 7 statements
- **a restore of `/s/d` then brings back:** `/s/d` created v5; `/s/d/sub/deep/f3.txt` live: True
- **the vids read, then another caller makes `/s/d/sub/deep/late.txt`; the same delete:** refused: vfs.conflict at /s/d/sub/deep; `/s/d` live: True
- **the vids read, then another caller writes the member `/s/d/sub/f1.txt`; the same delete:** refused: vfs.conflict at /s/d/sub/f1.txt; `/s/d` live: True
- **one delete naming `/big/d` and its 1010 live entries, each held:** `/big/d` deleted v3, `/big/d/s0` deleted v1, `/big/d/s0/f0000.txt` deleted v1 and 1008 more; the range read 1 statement, the delete 7 statements, 251 ms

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

- **`write` of 250 bodies held to vids:** 9 to 9 statements, 200 to 478 ms, 0 refused
- **`delete` of 250 held:** 4 to 4 statements, 48 to 51 ms, 0 refused
- **`restore` of 250 held:** 6 to 6 statements, 79 to 83 ms, 0 refused
- **`move` of 10 held:** 125 to 125 statements, 123 to 146 ms, 0 refused

### 11. A restore with `to` and a restore of a member directory: what each brings back, and the walk's step for each

- **`/k/e` deleted whole; its set's rows by its root:** ['/k/e', '/k/e/g1', '/k/e/s', '/k/e/s/g2']
- **the session restores it with `to="/k/e2"`:** `/k/e2` created v3
- **rows then:** `/k/e2` e0 v3 live; `/k/e2/g1` e1 v1 live; `/k/e2/s` e2 v1 live; `/k/e2/s/g2` e3 v1 live
- **the members read before it, at their paths after it, equal the live entries beneath `/k/e2`:** True
- **the same done at `/k/f`; a step that deletes at the restored path `/k/f2`:** `/k/f2` deleted v3; trash at `/k/f2`: True, at `/k/f`: False
- **a restore by `/k/f`, where it was deleted, then:** refused: vfs.not_found at /k/f
- **the walk's step for `/k/e2`: first a move from `/k/e2` back to the path the deleted row stood at, held to its vid:** `/k/e` created v4
- **rows then:** `/k/e` e0 v4 live; `/k/e/g1` e1 v1 live; `/k/e/s` e2 v1 live; `/k/e/s/g2` e3 v1 live
- **then the delete at `/k/e` naming it and every entry beneath, each held:** `/k/e` deleted v4, `/k/e/g1` deleted v1, `/k/e/s` deleted v1 and 1 more
- **a restore by `/k/e` then brings back:** `/k/e` created v6; `/k/e/s/g2` live: True
- **`/k/d` deleted whole and a new `/k/d` made; the set's rows by its root alone:** ['/k/d', '/k/d/g', '/k/d/s', '/k/d/s/f1', '/k/d/s/f2']
- **by its root and the range of `/k/d/s`:** ['/k/d/s', '/k/d/s/f1', '/k/d/s/f2']
- **the session restores the member directory `/k/d/s`:** `/k/d/s` created v2
- **rows then:** `/k/d` e0 v2 deleted in the set of e0; `/k/d` e1 v2 live; `/k/d/g` e2 v1 deleted in the set of e0; `/k/d/s` e3 v2 live; `/k/d/s/f1` e4 v1 live; `/k/d/s/f2` e5 v1 live
- **the walk's step for it, a delete naming `/k/d/s` and what came back beneath it, each held:** `/k/d/s` deleted v2, `/k/d/s/f1` deleted v1, `/k/d/s/f2` deleted v1
- **rows then:** `/k/d` e0 v2 deleted in the set of e0; `/k/d` e1 v3 live; `/k/d/g` e2 v1 deleted in the set of e0; `/k/d/s` e3 v3 deleted in the set of e3; `/k/d/s/f1` e4 v1 deleted in the set of e3; `/k/d/s/f2` e5 v1 deleted in the set of e3
- **a directory of 1,010 entries restored with `to`, moved back in one held move:** `/bm/d` created v4; 19 statements, 129 ms

### 12. An undo step blocked by an entry left before it, and the vids that hold a restored directory's delete

- **the session moved A from `/y/p.txt` to `/y/q.txt` and made M at `/y/p.txt`; the walk deletes M and moves A back:** `/y/p.txt` deleted v1 | `/y/p.txt` created v3
- **another caller edits A; the undo's move of A, held to the vid the walk's move answered:** refused: vfs.conflict at /y/p.txt
- **the undo's restore of M, held to its trash row's vid, though nobody changed M:** refused: vfs.exists at /y/p.txt
- **the list of `/w/d`'s entries read, another caller writes `/w/d/s/t/new.txt`, and the delete names the list held to vids read with the list, before the write:** refused: vfs.conflict at /w/d/s/t; `new.txt` live: True
- **the list of `/w/d`'s entries read, another caller writes `/w/d/s/t/new.txt`, and the delete names the list held to vids read after the write:** `/w/d` deleted v3, `/w/d/a.txt` deleted v1, `/w/d/s` deleted v1 and 3 more; `new.txt` live: False

### 13. The undo of an entry the walk stepped twice: each step held to the walk's answer, or to the undo's step before it

- **a holding name: the walk's move aside and delete there:** `/u13/m.txt.vfs-rewound-7` created v2 | `/u13/m.txt.vfs-rewound-7` deleted v2
- **the undo's restore, held to the trash row's vid:** `/u13/m.txt.vfs-rewound-7` created v4
- **the undo's move back, held to the vid the walk's move answered:** refused: vfs.conflict at /u13/m.txt.vfs-rewound-7
- **the same, held to the vid the undo's restore answered:** `/u13/m.txt` created v5
- **a restore with `to`: the walk's move back and delete there:** `/u13/e` created v4 | `/u13/e` deleted v4, `/u13/e/g1` deleted v1, `/u13/e/s` deleted v1 and 1 more
- **the undo's restore, held to the trash row's vid:** `/u13/e` created v6
- **the undo's move to `/u13/e2`, held to the vid the walk's move answered:** refused: vfs.conflict at /u13/e
- **the same, held to the vid the undo's restore answered:** `/u13/e2` created v7; `/u13/e2/s/g2` live: True
- **a file moved and then written: the walk's write and move back:** `/u13/y.txt` updated v4 | `/u13/x.txt` created v5
- **the undo's move, held to the vid the walk's move answered:** `/u13/y.txt` created v6
- **the undo's write, held to the vid the walk's write answered:** refused: vfs.conflict at /u13/y.txt
- **the same, held to the vid the undo's move answered:** `/u13/y.txt` updated v7; reads "the session's\n"

### 14. The reads a restore's notes rest on: a member directory's entries, and the root in its own set

- **`/n14/d` deleted whole with 1,010 entries; rows read by its set's root:** 1011, of which the root itself 1
- **a member directory's read, by the root and the range of `/n14/d/s3`:** 100 rows
- **its plan on this mount's table as it stands:** Index Scan using ix_vfs_entries_trash_root on vfs_entries  (cost=0.27..8.29 rows=1 width=622) / Index Cond: (trash_root_id = '01a26fcb-b4c6-d034-109f-712b434d8d2c'::uuid) / Filter: ((deleted_at IS NOT NULL) AND ((path)::text > '/n14/d/s3/'::text) AND ((path)::text < '/n14/d/s30'::text))
- **its plan with 10,000 more deleted rows in five other sets:** Bitmap Heap Scan on vfs_entries  (cost=8.86..12.88 rows=1 width=622) / Recheck Cond: (((path)::text > '/n14/d/s3/'::text) AND ((path)::text < '/n14/d/s30'::text) AND (deleted_at IS NOT NULL)  / ->  BitmapAnd  (cost=8.86..8.86 rows=1 width=0)
- **and after `ANALYZE`:** Index Scan using ix_vfs_entries_trashed_owner_path on vfs_entries  (cost=0.29..8.31 rows=1 width=46) / Index Cond: (((path)::text > '/n14/d/s3/'::text) AND ((path)::text < '/n14/d/s30'::text)) / Filter: (trash_root_id = '01a26fcb-b4c6-d034-109f-712b434d8d2c'::uuid)

### 15. The notes of 200 member directories of two sets: one read a directory, and one join of their values a chunk

- **one read a directory:** 5000 rows, 200 statements, 157 ms
- **one join of `(root, low, high)` values, a root in each row:** 5000 rows, 1 statements, 70 ms
- **the same join on `LIKE` patterns, the generic floor's form:** 5000 rows, 1 statements, 81 ms
- **the same values joined `LATERAL` to a select fenced by an `OFFSET` bound to 0:** 5000 rows, 1 statements, 32 ms
- **every form returns the same rows:** True
- **the join's plan:** Hash Join  (cost=5.00..1437.18 rows=1689 width=47) / Hash Cond: (e.trash_root_id = "*VALUES*".column1) / Join Filter: (((e.path)::text > "*VALUES*".column2) AND ((e.path)::text < "*VALUES*".column3)) / ->  Seq Scan on vfs_entries e  (cost=0.00..1147.11 rows=15207 width=63) / Filter: (deleted_at IS NOT NULL) / ->  Hash  (cost=2.50..2.50 rows=200 width=80) / ->  Values Scan on "*VALUES*"  (cost=0.00..2.50 rows=200 width=80)
- **the `LIKE` join's plan:** Hash Join  (cost=5.00..1437.18 rows=76 width=47) / Hash Cond: (e.trash_root_id = "*VALUES*".column1) / Join Filter: ((e.path)::text ~~ like_escape("*VALUES*".column2, '\'::text)) / ->  Seq Scan on vfs_entries e  (cost=0.00..1147.11 rows=15207 width=63) / Filter: (deleted_at IS NOT NULL) / ->  Hash  (cost=2.50..2.50 rows=200 width=48) / ->  Values Scan on "*VALUES*"  (cost=0.00..2.50 rows=200 width=48)
- **the `LATERAL` join's plan:** Nested Loop  (cost=41.88..16544.15 rows=2200 width=47) / ->  Values Scan on "*VALUES*"  (cost=0.00..2.50 rows=200 width=80) / ->  Bitmap Heap Scan on vfs_entries e  (cost=41.88..82.60 rows=11 width=47) / Recheck Cond: (((path)::text > "*VALUES*".column2) AND ((path)::text < "*VALUES*".column3) AND (deleted_at IS  / ->  BitmapAnd  (cost=41.88..41.88 rows=11 width=0) / ->  Bitmap Index Scan on ix_vfs_entries_trashed_path  (cost=0.00..5.04 rows=76 width=0) / Index Cond: (((path)::text > "*VALUES*".column2) AND ((path)::text < "*VALUES*".column3)) / ->  Bitmap Index Scan on ix_vfs_entries_trash_root  (cost=0.00..36.57 rows=2172 width=0) / Index Cond: (trash_root_id = "*VALUES*".column1)
- **`restore(paths=)` of the 200 member directories:** served in 11 statements; the files it brought back equal the rows read: True

### 16. The index a member directory's read needs, on `vfs_entries` itself, at one large set beside many small ones

- **the table, built through the verbs:** 294,455 rows, 244,401 deleted; the large set 224,401 rows, 20,400 member directories of 10 files; 4,000 small sets of 5 rows; 354 s to build

**With `ix_vfs_entries_trash_root (trash_root_id)`, as the models declare it:**

- **the notes read of 200 member directories:** 2,000 rows, 883 ms
- **its plan:** Nested Loop  (cost=78.37..247.24 rows=3 width=45) / ->  Values Scan on "*VALUES*"  (cost=0.00..0.04 rows=3 width=80) / ->  Bitmap Heap Scan on vfs_entries e  (cost=78.37..82.39 rows=1 width=45) / Recheck Cond: ((trash_root_id = "*VALUES*".column1) AND ((path)::text > "*VALUES*".column2) AND ((path)::text  / ->  BitmapAnd  (cost=78.37..78.37 rows=1 width=0) / ->  Bitmap Index Scan on ix_vfs_entries_trash_root  (cost=0.00..5.47 rows=140 width=0) / Index Cond: (trash_root_id = "*VALUES*".column1) / ->  Bitmap Index Scan on ix_vfs_entries_trashed_path  (cost=0.00..72.65 rows=1223 width=0) / Index Cond: (((path)::text > "*VALUES*".column2) AND ((path)::text < "*VALUES*".column3))
- **the notes read of 10,000 member directories:** 100,000 rows, 40,432 ms
- **its plan:** Nested Loop  (cost=78.37..247.24 rows=3 width=45) / ->  Values Scan on "*VALUES*"  (cost=0.00..0.04 rows=3 width=80) / ->  Bitmap Heap Scan on vfs_entries e  (cost=78.37..82.39 rows=1 width=45) / Recheck Cond: ((trash_root_id = "*VALUES*".column1) AND ((path)::text > "*VALUES*".column2) AND ((path)::text  / ->  BitmapAnd  (cost=78.37..78.37 rows=1 width=0) / ->  Bitmap Index Scan on ix_vfs_entries_trash_root  (cost=0.00..5.47 rows=140 width=0) / Index Cond: (trash_root_id = "*VALUES*".column1) / ->  Bitmap Index Scan on ix_vfs_entries_trashed_path  (cost=0.00..72.65 rows=1223 width=0) / Index Cond: (((path)::text > "*VALUES*".column2) AND ((path)::text < "*VALUES*".column3))
- **`restore(paths=)` of 200 member directories:** served, 11 statements, 345 ms
- **`restore(paths=)` of 10,000 more:** served, 60 statements, 21,628 ms
- **the index's size on Postgres:** whole 15.5 MB, partial on `trash_root_id IS NOT NULL` 7.5 MB, the table 131.6 MB

**With `ix_vfs_entries_trash_root_path (trash_root_id, path) WHERE trash_root_id IS NOT NULL` in its place; the large set now 112,201 rows:**

- **the notes read of 200 member directories:** 2,000 rows, 10 ms
- **its plan:** Nested Loop  (cost=0.42..25.39 rows=3 width=45) / ->  Values Scan on "*VALUES*"  (cost=0.00..0.04 rows=3 width=80) / ->  Index Scan using ix_vfs_entries_trash_root_path on vfs_entries e  (cost=0.42..8.44 rows=1 width=45) / Index Cond: ((trash_root_id = "*VALUES*".column1) AND ((path)::text > "*VALUES*".column2) AND ((path)::text <  / Filter: (deleted_at IS NOT NULL)
- **the notes read of 10,000 member directories:** 100,000 rows, 688 ms
- **its plan:** Nested Loop  (cost=0.42..25.39 rows=3 width=45) / ->  Values Scan on "*VALUES*"  (cost=0.00..0.04 rows=3 width=80) / ->  Index Scan using ix_vfs_entries_trash_root_path on vfs_entries e  (cost=0.42..8.44 rows=1 width=45) / Index Cond: ((trash_root_id = "*VALUES*".column1) AND ((path)::text > "*VALUES*".column2) AND ((path)::text <  / Filter: (deleted_at IS NOT NULL)
- **plan of the large set by its root (`destroy_plan`, `destroy_rows`):** Seq Scan on vfs_entries  (cost=0.00..19749.69 rows=114376 width=16) / Filter: (trash_root_id = '01a26fef-d845-949d-34c9-af0fcdc4d61c'::uuid)
- **plan of a small set by its root:** Index Scan using ix_vfs_entries_trash_root_path on vfs_entries  (cost=0.42..46.41 rows=11 width=16) / Index Cond: (trash_root_id = '01a26ff3-516b-1b6d-5a57-a430fd4394f4'::uuid)
- **plan of sets by a list of roots (`_restore_sets`, `destroy_expired_roots`), the large and a small:** Seq Scan on vfs_entries  (cost=0.00..19749.69 rows=114387 width=16) / Filter: (trash_root_id = ANY ('{01a26fef-d845-949d-34c9-af0fcdc4d61c,01a26ff3-516b-1b6d-5a57-a430fd4394f4}'::u
- **plan of sets by a list of roots, a small one twice:** Index Scan using ix_vfs_entries_trash_root_path on vfs_entries  (cost=0.42..92.65 rows=22 width=16) / Index Cond: (trash_root_id = ANY ('{01a26ff3-516b-1b6d-5a57-a430fd4394f4,01a26ff3-516b-1b6d-5a57-a430fd4394f4}
- **plan of members joined to their roots (`destroy_plan`):** Nested Loop  (cost=0.84..291.21 rows=1 width=16) / ->  Index Scan using ix_vfs_entries_trashed_owner_path on vfs_entries r  (cost=0.42..8.44 rows=1 width=16) / Index Cond: ((path)::text = '/L'::text) / ->  Index Scan using ix_vfs_entries_trash_root_path on vfs_entries e  (cost=0.42..282.05 rows=73 width=32) / Index Cond: (trash_root_id = r.entry_id)
- **plan of a set's rows beneath a path (`_plan_moved_restore`, `_restore_member_subtrees`, `subtrees`):** Index Scan using ix_vfs_entries_trash_root_path on vfs_entries  (cost=0.42..8.44 rows=1 width=16) / Index Cond: ((trash_root_id = '01a26fef-d845-949d-34c9-af0fcdc4d61c'::uuid) AND ((path)::text > '/L/d10200/':: / Filter: (deleted_at IS NOT NULL)
- **`restore(paths=)` of 200 member directories:** served, 11 statements, 271 ms
- **`restore(paths=)` of 10,000 more:** served, 60 statements, 21,741 ms
