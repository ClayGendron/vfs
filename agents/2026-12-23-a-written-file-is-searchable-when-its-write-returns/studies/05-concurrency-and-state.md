# The entry row names the one place that holds its index rows, and every other copy is garbage

Study 05 of seven, on correctness: which state an entry carries, how a compaction knows what it folded, and what a reader reads. Read against `dev` at `87160619`. Spike code and its README are under `spikes/05-concurrency/`.

READ means read in the file cited; paths without a directory are under `src/vfs/storage/backends/database/`. EXECUTED means a script ran here and the claim reports its output. INFERRED means reasoned from the two.

## The answer

The entry row should name the one place where its current index rows live. That name is the entry's *home*. A home is a segment, the fresh tier, or neither, which is the scan side. Index rows found anywhere else are stale by definition, and a reader skips them.

Two facts then follow, and the whole design rests on them. First, nothing has to be deleted for an answer to be right, so every reclaim is cleaning and can run at any time. Second, a compaction moves an entry by changing its home, in one guarded update of the entry row, and it can lose that race safely.

The strawman fails in many ways, all found by a model that enumerates interleavings. Seventeen single mistakes were tried and all seventeen break it. The corrected design held over every interleaving of twelve small configurations, and over the random schedules and the real-engine runs of section 9.

One piece of today's code should change whatever else is decided. The rebuild's publish updates the row of every indexed entry in one transaction. Edits of existing files wait behind it until it commits. With homes, that publish becomes a few hundred registry rows.

## Terms

- A *segment* is one epoch number's rows in the epoch tables: postings, BM25 blocks, statistics. It is never changed once written.
- The *base* is the segment a rebuild writes. A *delta* is any other segment. A *fold* writes one segment out of several.
- The *registry* is the list of segments. It is `vfs_gram_epochs` with two changed columns.
- The *fresh tier* is the tables a write fills in its own transaction.
- The *scan side* is every entry whose body is read at query time.
- A *stamp* is a number minted anew each time an entry's searchable text changes.
- A *flip* is the update that moves an entry's home into a segment.

## 1. What the tree does that this design leans on, and one correction

**Readers on Postgres do not run at read committed.** `op_isolation` is `REPEATABLE READ` (READ `dialects.py:543`), and the read runner stamps it on every read's connection (READ `backend.py:2107`). A SQLite read is one deferred transaction in WAL mode, which is also one snapshot (READ `core.py:119`, `dialects.py:493`). So on both supported engines a grep or a search sees one committed state for the whole call. The generation re-read protects only the untuned generic floor. The task text for this study assumed read committed for readers, and that is not so.

**Writers do run at read committed**, and so do the leased maintenance commits (READ `dialects.py:544`, `545`, `backend.py:2174`). The index build runs at repeatable read (READ `backend.py:2165`).

**A text change does not always bump `version`.** A landed rendering resets the index flags and leaves the version alone (READ `render.py:361` to `381`). A move and a `chmod` do the opposite: they bump the version and change no text (READ `topology.py:824`, `modes.py`). So `version` is not an identity of the text in either direction. `body_version` is not one either, since a rendering does not move it.

**The present stamp's safety argument is ended by this request.** `publish_delta` writes `indexed_epoch` on every posted entry without a guard (READ `indexing.py:649`). The refresh spec proves that safe from one premise: only a chunk pass, under the lease, replaces an entry's chunk rows (READ `context/specifications/archive/2026-10-31-refresh-the-incremental-index-verb.md`, decision 26). Once a write replaces its own chunk rows, the premise is false, and the unguarded stamp becomes a defect.

**The reclaim's safety argument is ended too.** `reclaim_epochs` drops every epoch below the pointer, because epochs are minted past every built number by the one lease holder (READ `indexing.py:664`). A segment written by a writer breaks that.

## 2. The state an entry carries

The smallest change is one new column and one new meaning. The new column is `index_stamp`. The new meaning is that `indexed_epoch = 0` names the fresh tier.

| State | `encoded` | `indexed_epoch` | Who serves it |
|---|---|---|---|
| segment | true | the segment's number, 1 or more | that segment, or what it was folded into |
| fresh | false | 0 | the fresh rows whose stamp equals the entry's |
| scan side | false | null | its body, read at query time |
| nothing to index | true | null | nothing: a directory, or a body kept under `/tmp` |

`index_stamp` is a 63-bit integer the writing process mints, with the time in the high bits and a random part in the low bits. It is only ever compared together with the entry id. It needs no counter and no shared row. It is set by every change of searchable text, whichever state the entry lands in. Section 9 shows why "whichever state" matters.

`chunked` and `indexable` keep their meanings. A write now sets them itself. `encoded` stays because three indexes lead with it, and it separates segment rows from the rest in one seek.

The registry row is `vfs_gram_epochs` with three facts: `state` (`building`, `open`, `sealed`, `folded`), `is_base`, and `folded_into`. `base_epoch` goes. A segment is live from its registration until something folds it, whatever the base is.

**Sealed** means no flip can enter the segment any more. It gives the design its main lemma. The set of entries whose home is a sealed segment only shrinks. A fold can therefore read that set in slices, at different moments, on snapshots of its own, and still hold every entry that is a member when it publishes.

**The resolve rule.** A reader reads the registry once. An entry's home *h* means segment *h* if it is live. If *h* was folded, it means what `folded_into` leads to. If the registry has no row for *h*, it means the base.

## 3. The fresh tier's keys

Each fresh document carries `(entry, stamp)`. The store shape belongs to other studies, and three rules bind any shape.

- A fresh row counts only while its entry has `indexed_epoch = 0` and the same stamp. BM25 must check this. Grep need not, because it verifies each candidate against the live body.
- Fresh rows know nothing of epochs or bases. A rebuild neither reads nor touches them, so there is nothing to re-home when the base changes.
- The rows carry the options digest they were made under, or the entry's `chunk_generation` does. An entry whose fresh rows were made under other options is read as scan side. This matters while two versions of vfs write to one database. INFERRED.

BM25 rows also carry the chunk id. Chunk ids are never reused (READ `models/rows.py`, `chunks`, `sqlite_autoincrement`), so a replaced chunk's id can never name new text.

The vector leg needs no home. A chunk row is replaced in the write's own transaction, so a vector exists in one place. A late vector lands with `WHERE id = :id AND embedding IS NULL` (READ `embed.py:389`) and misses if the chunk was replaced. An entry whose vector has not arrived is served by BM25 alone.

## 4. The transition table

Every line is one transaction, the caller's own. "Drops fresh rows" means `DELETE … WHERE entry = :e`, sent after the entry row is updated. The entry row is always locked first and its derived rows after it.

| Call | Home after | Stamp | Fresh rows | Today, for contrast |
|---|---|---|---|---|
| create, text the index takes | fresh | new | inserted | scan side |
| overwrite, edit, append | fresh | new | old dropped, new inserted | scan side |
| the same content written again, proven equal by the store | unchanged | unchanged | none touched | unchanged |
| the same declared hash, body rewritten as a repair | fresh | new | replaced | `chunked` false, then "kept" |
| rewind, version restore | fresh | new | replaced; it is a write | scan side |
| text over 2 MiB, over 20,000 grams, or under 3 bytes | scan side | new | dropped | scan side |
| bytes, no text yet | scan side, reported as pending | new | dropped | the same |
| a rendering lands | fresh, or scan side if the gates refuse it | new, though `version` stays | replaced | scan side |
| delete, root and descendants | scan side, hidden by `deleted_at` | unchanged | left for the sweep | `encoded` demoted |
| restore | scan side, or fresh for a small set | new only if derived | inserted if derived | scan side |
| permanent delete | the row is gone | | dropped with the other rows | |
| move, rename, `chmod`, rights change | unchanged | unchanged | none touched | unchanged |
| move across `/tmp`, with session folders kept | fresh when leaving, nothing to index when entering | new | replaced or dropped | reset for the next pass |
| copy | fresh, under the new entry's id | new | inserted | scan side |
| a write under `/tmp` with session folders kept | nothing to index, stamped by the write | new | none | stamped by the next pass |
| a batch at or over the threshold | the batch's own segment | new | old dropped | scan side |
| a write whose derivation fails | scan side | new | dropped | |

A delete must clear the home. If it did not, a fold that leaves deleted entries out, followed by a restore, would point a live entry at a base that never held it (section 9, counterexample 8). Today's code already demotes `encoded` on delete, for a like reason (READ `trash.py:866`).

A restored entry is found at once by the scan side. A restore of a small set can derive its rows and land fresh. A large one can wait: the next refresh derives them, and until then each grep reads those bodies, as it does today.

## 5. One file edited K times between two refreshes

The writer drops its entry's older fresh rows itself. After K edits, one set of rows stands.

This adds no lock conflict. A writer updates the entry row before it touches derived rows, so it already holds the one lock that every rival writer of that file needs. The second writer waits on that row, as today. When the first commits, the second's version guard misses and the call runs again or answers `conflict`, as today. INFERRED from READ `writes.py:932` to `1005`.

The delete needs a key that starts with the entry id. A shape keyed by `(entry, stamp)` has it for free. A shape keyed by `(gram, entry)` needs a second index and about a thousand deletes an edit. This favours a fresh shape with few rows a file.

Leaving the old rows for a later sweep is also correct, because the stamp tells them apart. EXECUTED: the model with `append_only` set held over 258,456 states and 20,000 random schedules. The cost is that K sets are read by every BM25 query until the sweep. Dropping them in the write is recommended, and the stamp check stays as the second defence.

## 6. The compactions, and what a write beside one does

### Refresh

1. Claim the refresh lease. Then, in a commit of its own, seal any segment a dead refresh left open.
2. Derive the scan-side entries the index would take, a slice a transaction: lock the entry rows, read the bodies, insert the fresh rows, set the home and a new stamp. In a steady state this finds only restored entries.
3. On one snapshot, read the fresh rows that are their entry's own, with their `(entry, stamp)` pairs.
4. Write the segment, then register it `open`. It is live at once and serves nothing, since no home names it.
5. Flip, a slice of at most 256 entries a transaction: `SET encoded = true, indexed_epoch = :n WHERE indexed_epoch = 0 AND index_stamp = :stamp`. On Postgres the slice picks its rows `FOR UPDATE SKIP LOCKED`.
6. Seal the segment.
7. Sweep: delete by exact `(entry, stamp)` the fresh rows that are no longer their entry's own. Release the lease.

Steps 1, 2, 5 and 6 end with the lease's heartbeat, as `lease_fenced` does today. There is no single publish. Each flip is right on its own, so a refresh that stops halfway has done half its work and harmed nothing.

### Rebuild

1. Claim the rebuild lease, and seal what a dead rebuild left open.
2. Read the registry once. The sealed segments in it are the *fold set*. It does not change after this.
3. In slices, read the entries whose home resolves into the fold set, and copy those entries' postings out of those segments. Everything else in them is stale and is left behind.
4. Write the base in short transactions, under a registry row in state `building`.
5. Publish, one short transaction: mark each folded segment `folded_into` the base, each guarded on still being sealed, and make the base live. No entry row is touched.
6. Drop the folded segments' rows. A registry row is dropped only once what it was folded into is the base, because a home may still carry its number.

A *partial fold* merges several deltas into one delta and leaves the base alone. It follows the same steps, and it is the reason `folded_into` exists. The model runs it too.

A change of index options needs the bodies read again. That rebuild publishes the same way, and then *adopts* the entries that had no segment home, by the refresh's flip guarded on the stamp. Its base stays `open` until the adoption is done.

Two leases replace one. A refresh only adds segments and a rebuild only folds sealed ones, so they may run together. This matters because a rebuild takes minutes or more, and a refresh every 1 to 10 minutes would otherwise be refused for all of it. The model ran them together throughout.

### What a write sees, by when it commits

For a write beside a refresh that is folding entry E at stamp 5 into segment 9:

| The write commits | A new file | A rewrite of E, now stamp 6 | A delete of E |
|---|---|---|---|
| before step 3 | folded in this refresh | stamp 6 is folded | not read |
| between 3 and 5 | stays fresh; the next refresh folds it | the flip asks for stamp 5 and misses; E is served from its fresh rows; segment 9 holds a stale copy no home names | home is null, the flip misses |
| after 5 | stays fresh | home goes from 9 to fresh, 9's copy is stale | home goes from 9 to null |

For a write beside a rebuild that folds segments 1, 7 and 8 into base 20:

| The write commits | A new file | A rewrite of a file in 7 | A delete of a file in 7 |
|---|---|---|---|
| before the slice that reads it | not in the fold set, untouched | left out of 20 | left out of 20 |
| after that slice, before the publish | untouched | 20 holds a stale copy, the home is fresh | 20 holds a stale copy, the home is null |
| after the publish | untouched | the same | the same |

A file whose home is still 7 when base 20 is published resolves to 20. The fold took it, because it was a member at the publish and so was a member at every earlier moment after the seal.

### Rows that wait for a clean-up, and why cleaning is safe

An `(entry, stamp)` pair that stops being current never becomes current again, because stamps are not reused. A folded segment never becomes live again. So a deletion decided from an old read is still right when it runs. No watermark is needed and no lock on the entry is needed. INFERRED, and held in every model run.

## 7. How a batch publishes its own segment

A batch writes its segment in its own transaction and holds no lease.

1. Take a segment number from an identity column or a sequence. That never waits.
2. Insert or update the entry rows with `encoded = true, indexed_epoch = :n` and a new stamp.
3. Write the content, the chunk rows and the segment's rows. The row ids the postings need come back from step 2.
4. Insert the registry row, `sealed`.

The files and the segment become visible in the same commit, because they are the same transaction. A file the gates refuse is given a null home in step 2.

**The registry is inserted into, never updated, by a writer.** No writer touches `vfs_index_state`. Updating it would not block readers on either engine. It would block writers: the row lock would be held from the update to the commit, and every other batch and every maintenance commit would queue on it.

**The number must not be `max + 1`.** Two batches that both take `max + 1` meet on the primary key, and the second waits for the whole of the first. EXECUTED, `hazards_pg.py` case 5: with `max + 1` the second insert waited and then failed with a unique violation; with an identity column it did not wait. Today's `max(built) + 1` (READ `indexing.py:454`, `498`) is safe only because one lease holder mints.

**Nights.** One hundred batches of 10,000 files make one hundred sealed segments and no flips. They are independent of a rebuild's fold set, so a rebuild may run throughout. A rebuild takes in those sealed before it started. The rest stay live and are folded next time.

**One rule for BM25.** A batch's segment can outlive the base whose mean document length it was weighted under. Its stored block bounds may then be too low, and a too-low bound can drop a true result. EXECUTED, `costs.py` case 5: the stored bound was too low in 500,270 of 1,000,000 random draws of term count, length and the two means. Multiplied by `max(1, mean now / mean built)` it was never exceeded. So a segment stores the mean it was built under, and the reader lifts its bounds by that factor. The term weights should likewise come from the reader's statistics, not from the segment's.

**The alternative, rejected.** A batch could always write loose fresh rows and trigger a refresh. That is correct too, and it is the fallback. It costs a million flips a night that the segment avoids.

## 8. The read protocol

A grep on Postgres or SQLite, in one snapshot:

1. Read the registry: live segments, the base, `folded_into`.
2. Nominate from the live segments' postings, and from the fresh tier.
3. Read the scan side: `NOT encoded AND indexed_epoch IS NULL`.
4. Fetch the candidates' entry rows, live and readable by the caller. Verify each against its body.

Grep never checks a home. A stale posting costs one verification. A missing posting cannot happen, because the entry's own home is always among what was read. The filter on `encoded` in `_entries_for_docs` (READ `grep.py:727`) must go, or a file whose only nomination came from the fresh tier is dropped.

A search does the same with one more check. Each ranked chunk is joined to its entry, as today, and is kept only when the entry's home resolves to the segment the chunk came from, or for a fresh chunk when the stamps match. The home is one more column on a row that is already fetched. No statement is added. This replaces the deletion of superseded `lex_docs` rows as the thing that prevents double counting; the deletion may stay as cleaning.

Rights are judged where they are today, on the entry row, after nomination and before any body is read. The fresh tier must also join the visible lexicon that scores a partial caller, or its counts would leak hidden rows. INFERRED.

**On the generic floor**, where each statement reads its own moment, three more rules hold. EXECUTED in the model as the read-committed reader.

- Read the segments first. Writes only ever move an entry out of a segment, so the later statement sees it.
- Read the fresh tier and the scan side in one statement. A write can move an entry from the scan side to the fresh tier, or back, so no order of two statements is safe.
- Read the registry and the generation again last. If either moved, run the call again. Every flip slice bumps the generation in the heartbeat's own update, which costs no extra statement.

On the two supported engines these three cost nothing and are not needed.

## 9. What was run, and what broke

### The model

`model.py` holds the entry rows, the fresh rows, the segments, the registry and the leases as immutable values. Each call is a list of steps, and one step is one commit, or one statement of a read-committed reader. After every step the whole state is judged as a snapshot reader would see it: each live entry's current body must be served exactly once, and a deleted one never. A read-committed reader is judged when it answers.

| Model step | Statement it stands for |
|---|---|
| `write` 0, 1 | the snapshot read; then the guarded update, the fresh delete and insert, and the commit |
| `batch` 0, 1 | the number and the snapshot read; then section 7's steps 2 to 4 and the commit |
| `refresh` 0, 9, 1, 2, 3, 4, 5, 6 | claim; seal what was left; derive; scan; register; flip; seal; sweep |
| `rebuild` 0, 9, 1, 2, 3, 4, 5 | claim; seal; choose the fold set; read a slice; publish; adopt; drop. `merge` folds all, `tier` the deltas alone, `rescan` reads every body |
| `reader` 0, 1, 2, 4 | registry; segments; fresh and scan; the re-read |
| `render`, `touch`, `delete`, `restore`, `steal` | one commit each; `steal` is a lease that lapses while its holder lives |

The model does not model waiting. Lock waits are read from the statements in section 11 and checked on Postgres.

EXECUTED, `explore.py exhaustive`, every interleaving:

| Configuration | States | Result |
|---|---|---|
| 2 writers of 2 files, refresh, merge, reader | 208,446 | holds |
| 2 writers of 1 of 2 files, refresh, merge, reader | 287,900 | holds |
| 2 writers of 1 file, refresh, rescan, reader | 410,754 | holds |
| the same from the scan side | 2,033,161 | holds |
| write, batch over it, refresh, merge, reader | 1,444,973 | holds |
| write, delete, restore, 2 refreshes, merge | 66,445 | holds |
| write, render, move, refresh, rescan | 147,107 | holds |
| write to big and back, refresh, merge, reader | 146,054 | holds |
| a kill anywhere, 2 refreshes, 2 merges, write | 175,912 | holds |
| a kill anywhere, refresh, 2 rescans, write | 118,204 | holds |
| two batches, a tier fold, a merge, a write | 356,823 | holds |
| lapsed leases, their holders alive | 170,915 | holds |

EXECUTED, `explore.py random 300000`: 300,000 schedules, 9,520,348 steps, no violation. They held 63,982 kills, 247,915 redrives and 187,196 missed guards. In each schedule one to three files met 6 to 16 calls, up to five open at once, with kills and lapsed leases. Each ended with a quiet refresh and a merge, after which no fresh row and one segment had to remain.

One counterexample was found against an earlier form of this design, by the random runs at seed 2293. The rescan's adoption was guarded on `version` for scan-side entries. A rendering changed the text and not the version, and the entry was adopted with its old text. The rule that came out of it: the stamp is minted by every text change, even one that lands on the scan side.

### The counterexamples

Each row turns one rule of the design off and leaves the rest on. All are the shortest schedule that breaks it. EXECUTED, `explore.py mutants`. The full schedules are printed by the script.

| # | The mistake | The schedule | What a reader gets | The rule |
|---|---|---|---|---|
| 1 | reclaim fresh rows up to a watermark | writer A takes sequence 1; writer B takes 2 and commits; refresh reads 2; A commits; refresh deletes up to 2 | A's file is missing | delete exact `(entry, stamp)` pairs |
| 2 | reclaim every fresh row of a folded entry | refresh reads x; the file is rewritten to y; refresh deletes the entry's rows | y is missing | the same |
| 3 | flip without a guard, as `indexed_epoch` is stamped today | refresh reads x; rewritten to y; refresh flips | x is served for y | guard on the stamp |
| 4 | flip guarded on `version` | refresh reads x; a rendering lands at the same version; refresh flips | stale text | the stamp, not the version |
| 5 | adoption guarded on `version` | the same, for a scan-side entry | stale text | mint a stamp on every text change |
| 6 | the reader trusts a flag, and old rows remain | two edits, or one refresh over an indexed file | scored twice | the home names one place |
| 7 | a segment belongs to its base, and a rebuild drops every number below its own | a rebuild chooses its fold set; a batch commits segment 2; the rebuild publishes base 3 | the batch's files are missing, for good | live until folded; drop the folded set by name |
| 8 | a delete keeps the home | delete; a rebuild leaves the file out; restore | missing | a delete clears the home |
| 9 | a rebuild folds a segment still being flipped into | refresh registers 3; the rebuild reads the file as fresh and leaves it out; refresh flips it to 3; the rebuild publishes | missing | fold sealed segments only |
| 10 | a dead run's open segment is never sealed | a rescan dies during its adoption; the next one skips its base, then replaces it | missing | a new holder seals first |
| 11 | flips are not fenced by the lease | a refresh's lease lapses; the next holder seals its segment and it is folded; the first flips into it | missing | the heartbeat ends every such commit |
| 12 | the fresh table is truncated | a write commits after the scan; the table is truncated | missing | section 10 |
| 13 | a retired table is truncated, after everything in it was folded | a reader opens its snapshot; the flips and the truncate commit; the reader reads the table | missing, on repeatable read | section 10 |
| 14 | the fresh tier and the scan side are read by two read-committed statements | a scan-side file becomes fresh between them | missing | one statement |
| 15 | no re-read at the end, at read committed | a flip lands between the segments and the fresh tier | missing | re-read the token |

Rows 6 and 7 each stand for two mutants, which makes seventeen. Rows 1, 2, 3, 6, 7, 8, 9, 12 and 13 are open to the strawman on the supported engines. Its clause 3, "removed what it folded", does not say how, and every plain way of doing it is one of these. Rows 14 and 15 reach the generic floor alone.

### The same on real engines

EXECUTED on Postgres 19 with `hazards_pg.py`, two or three connections, waits read from `pg_blocking_pids`:

- **A guard that is not on the entry row does not guard.** A flip written `WHERE EXISTS (SELECT … FROM fresh …)`, or as a join to the fresh row, waited for a rival's rewrite of the entry and then landed anyway. The row came out holding the new body and segment 9, which holds the old one. The reason is that Postgres, after a wait, checks the updated row again and does not read the other table again. The same flip guarded on `index_stamp` waited and updated nothing. **This is the most dangerous finding here, because the wrong form reads as correct.**
- **A truncate reaches into an open snapshot.** A repeatable-read reader saw two entries homed in the fresh tier. Another connection deleted the fresh rows, and the reader still read two. With `TRUNCATE` in place of `DELETE`, it read none and no error was raised. With `DROP TABLE` it got error 42P01.
- **A truncate queues every reader.** It waited for one open reader, and a new reader then waited behind it.
- **A flip with `SKIP LOCKED` does not wait** for an open write. It flipped the other entry in its slice and left the held one fresh.
- **A watermark loses an open write.** The delete removed the row `slow`, which the fold had never read.
- **A batch's segment appears whole.** A read during the batch did not wait and saw neither the segment nor the entries. After the commit a new snapshot saw both.

EXECUTED with `stress.py`: the protocol in SQL, eight threads, 24 files, prototype tables. Five seeds of 6,000 calls on each engine held, with 10,330 checked reads on Postgres and 10,243 on SQLite. In those runs 1,231 flips on Postgres and 331 on SQLite met a rewritten entry and missed. The mutant with an unguarded flip was caught on both engines, so the harness can see the fault it looks for. An earlier form of the script deadlocked once on Postgres. The claim locked the lease row and then the registry, while a seal locked them the other way round. The rule: the lease row is locked last, and a claim does nothing else.

## 10. Reclaim: bounded deletes, not a rotated table

| | Delete by `(entry, stamp)` | Rotate two tables, then truncate or drop |
|---|---|---|
| An open snapshot | still sees its rows | truncate: silently sees none. Drop: error 42P01 |
| Lock on Postgres | row locks on dead fresh rows | `ACCESS EXCLUSIVE` on the retired table |
| Who queues | a writer of the same entry, for one slice | the truncate behind every reader of that table, then every later reader and writer that names it |
| A write in flight | not affected | a writer that chose the old table before the swap commits into it after the scan |
| Left behind | dead rows for vacuum, in proportion to writes | nothing |

`ACCESS EXCLUSIVE` conflicts with a plain read. AGENTS.md allows a table lock only in a mode that leaves plain reads running, so rotation is refused by rule before cost is considered.

The dead rows are in proportion to what was written. At the design ceiling of 100,000 single-file writes a day, a shape with one fresh row a file leaves 100,000 dead rows a day. A shape with 800 leaves 80,000,000. The second would need the rotation this section refuses. That is a second reason for few rows a file.

A folded segment is different. Nothing new ever writes to it. Dropping it as a table, as `agents/2026-11-21-an-old-index-epoch-is-dropped-as-a-table/` drafts, needs one addition: a reader on an older snapshot may still name it. A drop raises 42P01 there, and the call can be run again. A truncate would silently lose results. **So a segment's table may be dropped and never truncated,** and 42P01 on a segment table must be classed as a redrive.

A long snapshot stops vacuum from removing any dead row in the database. A rebuild that reads on one snapshot for an hour would let the fresh tier's dead rows pile up for that hour. The seal lemma allows a snapshot a slice, and the model's rebuild reads that way.

## 11. Locks

| Lock | Held for | Who waits |
|---|---|---|
| Entry row, by its writer | the write's transaction, now longer by the derived rows' inserts | a rival writer of the same file, as today |
| Entry rows, by a flip slice | one short transaction of at most 256 rows | a writer of one of those files |
| Entry rows, by the derive step | one slice, bodies included, as today's chunk pass | a writer of one of those files |
| Fresh rows, by the sweep | one slice | a writer replacing the same entry's rows |
| `vfs_index_state`, by maintenance | the last statement of a commit | the other lease's commits. No writer and no reader |
| Registry rows, by a rebuild's publish | one statement | nobody: no reader locks, and a batch only inserts |
| SQLite's one writer | every write transaction | every other writer |

**Rule 1, no read waits.** Every read is a plain read under a snapshot. No step takes a table lock.

**Rule 2, needed locks last a commit.** The single long hold is removed. EXECUTED, `costs.py`, on the real `vfs_entries` table with its 19 indexes and 100,000 rows: today's publish updated 100,000 rows, wrote 520,099,616 bytes of WAL and held the locks for 31.6 s on a loaded machine. An edit of one file waited behind it. At 10,000,000 rows that is about 52 GB of WAL and most of an hour, INFERRED by multiplying by 100. The registry publish in its place wrote 301 rows and 947,208 bytes and took 21 ms.

**Rule 3, no table lock.** None is taken.

**Rule 4, the engine's reader locks.** Neither engine makes a plain read wait on these writes.

A flip slice of 256 rows took 87 to 166 ms on the same loaded machine and wrote 4 to 7 MB of WAL. A refresh of 2,500 files is ten slices. If a writer's wait of a tenth of a second is too long, the slice shrinks; nothing depends on its size. `SKIP LOCKED` is not only a courtesy. Without it a flip could hold 255 rows while it waits for the one a 10,000-file batch has held for a minute, and the writers of those 255 files would wait too.

### SQLite

The one writer is the whole question there. EXECUTED, `costs.py`, prototype tables, `synchronous = FULL`, a 4 KB file a transaction:

| Fresh rows a file | WAL bytes a write | Writer held, median |
|---|---|---|
| none | 18,993 | 0.33 ms |
| one of 1,600 bytes | 36,235 | 0.37 ms |
| 800, one a gram | 1,199,373 | 7.08 ms |

These are the added statements alone, not a whole vfs write. At the reference day's 100,000 writes over eight hours, 3.5 a second, even the last row keeps the writer busy 2.5% of the time. At 100 writes a second it is busy 71% of the time, against 4% for one row a file. One row a file keeps SQLite comfortable at tens of writes a second. INFERRED by multiplication.

Two things matter more than the write's own rows. The grams, terms and chunks must be computed before `BEGIN IMMEDIATE`, so that only inserts run under the lock. And the build must stop holding the writer. Today `build_epoch` runs whole inside one writer transaction (READ `backend.py:2165`, `indexing.py:405`), so every write waits for it. A segment under construction is invisible, so its rows can be written in many short transactions, with the bodies or postings read on a second, reading connection.

## 12. Crashes

| The process dies | What is left | Why answers stay right | What repairs it |
|---|---|---|---|
| before a write's commit | nothing | one transaction | the caller sends it again |
| before a batch's commit | a gap in the numbers | one transaction | nothing to repair |
| while a segment is being built | rows under a `building` number | no home names it and the registry does not call it live | the next holder of that lease drops it |
| after a refresh registers, before or between flips | an open segment, some entries still fresh | each entry's home is true | the next refresh seals it and folds what is still fresh |
| after the flips, before the sweep | dead fresh rows | no home and stamp match them | any later sweep |
| after a rebuild's publish, before the drop | folded segments' rows | the registry calls them folded | the next rebuild |
| during an adoption | an open base | the entries not adopted keep their old homes | the next holder seals the base |
| with its lease held | a lease with no heartbeat | nothing depends on it | it lapses after five minutes, as today |
| not dead, only stalled past its lease | a run that wakes up | its next fenced commit fails | it stops |

An entry falls back to the scan side in exactly these cases: the gates refuse its text; it has no text yet; it was deleted; it was restored and not yet derived; its derivation failed; its fresh rows were made under other options. Each is found by the predicate `NOT encoded AND indexed_epoch IS NULL`, or by the options check. Nothing is lost by a wrong guess in that direction.

## 13. Recommendation

Adopt the home rule, and build the rest on it. In order of what they protect:

1. `indexed_epoch` is the home, 0 is the fresh tier, null is the scan side. Add `index_stamp`.
2. Every move of a home into a segment is one update guarded on the entry row's own stamp. Never on `version`, and never through another table.
3. A segment is live from registration to fold. It has a `sealed` state, and a fold takes only sealed ones.
4. A batch inserts its own sealed segment in its own transaction, numbered by an identity column.
5. The rebuild publishes through the registry and updates no entry row.
6. Reclaim deletes by exact key in slices. Nothing a reader can name is ever truncated.
7. The refresh and the rebuild hold separate leases.
8. The fresh tier's shape should hold few rows a file.

**The strongest argument against it.** Correctness moves from the data to the reader. Today a reader that trusts `encoded` is nearly right, because the publish deletes the superseded document rows. Here stale rows are normal, and any future statement that reads BM25 rows and forgets the home check will count some files twice, with no error. There will be more such readers. The answer is one function that every ranked read must go through, and a test that runs an unguarded reader and sees it fail. A second, smaller cost is that stale copies use up places among the 1,000 chunks a query ranks before the check. The copies stay until a rebuild. That cost exists today as well, since a delta leaves the old postings in the base (READ `indexing.py:638` to `653`).

## Not checked

- No vfs code was changed or run against this design. The tables in the stress runs are prototypes that hold one document an entry and no postings.
- The model has one document an entry. Several chunks an entry, the vector leg and its nearest-neighbour index are argued, not modelled.
- Rights are not modelled. That the visible lexicon can take in the fresh tier is inferred.
- Waiting and deadlock are not modelled. They were staged on Postgres for the cases named and stressed with 24 files.
- Mixed vfs versions writing one database were not modelled. The options check in section 3 is reasoned.
- The largest exhaustive configuration has five calls on two files, or six on one. Larger ones were sampled.
- Postgres 15 to 18 were not run. The behaviours used are long-standing, but only 19 was run.
- The time a fold of ten million files takes by copying postings, and how many live segments a read can carry, belong to the compaction study.
- The 52 GB and the hour for today's publish are multiplied from 100,000 rows, not measured.
