# A topology write keeps its stale record through the seal

A draft, written on 2026-12-23 on the branch `perf/arch-3-path-ordered-search`. It is not reviewed, and nothing is built. Every `path:line` below was read at `a3123d26`, relative to `src/vfs/storage/backends/database/` unless it says otherwise. The race it describes was found by reading and was not run on any engine. The choice between the remedies waits for a ruling; "Choices to confirm" names the side this spec takes.

## The outcome wanted

On PostgreSQL, as on SQLite, a file that a move or a restore puts into a caller's folder while a full rebuild starts is found by that caller's search after the rebuild, whether or not the file had been at the same path earlier in the day. No read waits on the rebuild or on a topology write to get this.

## Builds on

- The path-ordered index on this branch: `vfs_lex_drift`, `vfs_lex_entry_ranges` and the reach of a partial caller. Built, not on `dev`.
- [A directory move or trash is one stale row for its whole subtree](../2026-12-19-a-directory-move-or-trash-is-one-stale-row-for-its-whole-subtree/spec.md): a draft, not built. It changes what a move records, not when; a prefix row meets the same race, so whichever is built second carries the test below over to the other's rows.

## Terms

- **Stale row.** A row of `vfs_lex_drift`, keyed `(path, epoch, entry_id)`, saying that a file's base numbers do not describe it at that path. Written below as `(path, epoch, file)`.
- **Unsealed.** At epoch 0. Every recorder writes there.
- **Seal.** The statement a rebuild runs before it builds, which moves every unsealed row onto the epoch about to be replaced.
- **Topology write.** A move, delete, restore or destroy. Each takes the mount's one lock row as its first statement (`serialize`, `serialized.py:129`) and holds it to its commit, so only one runs at a time on a mount.
- **Partial caller.** A caller who may read only part of the store, whose lexical search scores only the numbers its reach holds.

## What the code does today

- The recorders insert with `ON CONFLICT DO NOTHING`: `record_stale` at `lexical.py:247`, `record_trashed_beneath` at `lexical.py:274`, `record_indexed` at `lexical.py:295`. On PostgreSQL that clause takes no lock on the row it finds already there.
- A move and a restore elsewhere record through `move_postings` (`segments.py:121`), called at `topology.py:847`, `topology.py:943` and `trash.py:1196`. A delete, and the file a replacing move lands on, record at `trash.py:895`; a deleted directory's descendants at `trash.py:1296`. All of these run under the lock row (`topology.py:370`, `trash.py:234`, `trash.py:584`, `trash.py:796`) at READ COMMITTED (`dialects.py:558`).
- `record_indexed` runs in a partial pass's publish, under the index lease that a rebuild also holds, so it never runs beside a seal that commits.
- The last slice of the rebuild's chunk pass seals (`indexing.py:335`, `indexing.py:397`), in the slice's own transaction, at READ COMMITTED (`backend.py:2182`). On PostgreSQL the seal is one statement that deletes the unsealed rows it sees and inserts them under the old base (`lexical.py:326-329`).
- The build is the next transaction (`maintenance.py:572`), at REPEATABLE READ (`dialects.py:556`). Its first statement (`indexing.py:452`) opens the snapshot that every file is numbered from.
- The publish relabels the rows still unsealed onto the new epoch (`indexing.py:630`), and the reclaim deletes the rows of older epochs (`indexing.py:686`). A search reads the rows at epoch 0 and at the base (`lexical.py:1007`).

## The problem

The interleaving, for a file F and two folders `/b` and `/c`, on PostgreSQL:

1. Since the last rebuild F was moved from `/b` to `/c`. The rows `(/b/F, 0, F)` and `(/c/F, 0, F)` are committed.
2. A topology write W moves F back to `/b`. Its inserts of both rows find the committed ones and do nothing (`lexical.py:247`), and lock nothing. W is still open.
3. The rebuild's last slice seals: both rows go from epoch 0 to the old base. The statement does not see W and does not wait for it, since W holds no lock on either row.
4. The build opens its snapshot (`indexing.py:452`). W has not committed, so F is still at `/c` there, and the new base numbers F in the interval of `/c`.
5. W commits. F lives at `/b`. No unsealed row says so, so the publish has nothing to relabel for F, and the reclaim deletes the sealed rows with the old epoch.

The new base then holds F under `/c`, and nothing sends a search to its numbers from `/b`.

It cannot happen on SQLite. The store has one writer, whose transaction opens with `BEGIN IMMEDIATE` (`core.py:119`), so W and the seal never overlap: W commits before the seal, and the snapshot sees F at `/b`, or it starts after the seal, and its inserts find no unsealed row and land.

**Who is affected.** A partial caller who may read `/b` and not `/c`. Its lexical search does not find F. The system caller sends no reach and finds F, and so does a caller who may read both folders, since F's numbers lie in the interval of `/c`. Nothing leaks: a caller who may read only `/c` is sent F's numbers, and the hit is refused when it is judged against its live row. A delete in step 2 loses the same record, and there the harm is less: a trashed file's old numbers can take room in a caller's window, and no row is missing.

**When it starts and how long it lasts.** A file beneath a moved directory is missing from the publish on, since its row keeps its version and its flags. A file moved by itself changes version, so the publish leaves it to be read from its body, and it goes missing at the next partial pass, which marks it indexed again. It lasts until the file's text changes and a pass posts it, until the file moves again, or until another full rebuild runs, which is a day at the reference deployment.

**How likely it is.** W has to be open from its insert until the build's snapshot, and has to use a path already recorded for the same file since the last rebuild. A large folder renamed away and back, or swapped with a staging folder, does both, since it records its rows and then holds them for the rest of its transaction. It is rare, once a rebuild at most, and silent when it happens.

## Decisions

1. **The record of a topology write that is open when the rebuild seals is kept or made unnecessary before the epoch is published.** Reason: the stale row is what lets a partial caller find the file, and no later step can tell that one is missing.
2. **No remedy makes a read or a file write wait, and none takes a table lock.** Reason: the "Per lock" rules of [the working agreement](../../AGENTS.md).
3. **The raced test is written first and is the same for every remedy.** Reason: it states the outcome and not the mechanism.

The three remedies, each complete by itself:

### Remedy A: the recorders lock the row they find

Three edits that go together.

- On PostgreSQL the recorders write `ON CONFLICT (path, epoch, entry_id) DO UPDATE SET epoch = excluded.epoch WHERE false`. It changes nothing and locks the row found, so the seal's delete waits for W, and the snapshot opens after W commits.
- The seal runs in a transaction of its own after the chunk pass. Today it shares the last slice's transaction, which already holds entry rows; a topology write that wants one of those rows while the seal waits for that write would be a deadlock.
- The publish no longer relabels (`indexing.py:630`). The relabel would wait for the same row locks while it holds every covered entry row. Without it the rows stay at epoch 0, where a search reads them, and the next seal moves them.

One hazard stays. A topology write records its rows in more than one statement (a moved root, then its descendants, each chunked). A seal that has deleted one row and waits for a second can meet a write that holds the second and wants the first. PostgreSQL then ends one of the two with a deadlock error, which the runner takes as retryable (`dialects.py:437`) and runs again whole.

### Remedy B: the rebuild repairs what the seal lost

No lock is added. After the publish, one statement joins the new epoch's range rows to the entries and records, at epoch 0, each live file whose path is not the one it was numbered under, under both paths. The publish stamps every covered entry row, the ones whose flags it leaves alone included (`indexing.py:617-620`, `_flip_flags`), so it has already waited for any write that moved a covered file, and the repair sees that write's result.

Between the publish and the repair the file is missing for the length of the statement, unless both share the publish's transaction, which then holds every covered entry row for longer.

### Remedy C: the rebuild waits once at the topology lock before it opens its snapshot

One transaction is added between the chunk pass and the build. It takes the mount's lock row with `serialize` and commits. Every write that found a row before the seal removed it already held that lock, so the wait ends after that write has committed, and the snapshot opened next sees the file where it now is. A write that starts later finds no row from before the seal, and its insert lands at epoch 0.

This rests on every recorder but the partial pass's holding the lock row, which is true today by the lines cited above and would need saying in the docstring of `record_stale`.

## Cost

| | A: lock the row found | B: repair after the publish | C: wait once at the topology lock |
|---|---|---|---|
| Per verb call | none | none | none |
| Per topology write | each row found is locked, where today it is only read; a folder of 100,000 files moved back locks 200,000 rows | none | none |
| Per corpus, once a rebuild | one more transaction | one statement over 10,000,000 range rows and their entries, beside the ten million the rebuild already visits; it holds no list in the process | one more transaction of one statement |
| Wait added to the rebuild | the open topology write's remaining length: tens of milliseconds, or seconds for a large folder | none | the same |
| Lock added | the seal's deleted rows, held while it waits for the write | none, or the publish's rows held for the statement | the mount's lock row, held for a commit |
| Who queues behind it | the next topology write that records a path the seal has deleted; it waits holding the mount's lock row, so every other delete, move and restore queues behind it for the rest of the seal | none | topology writes alone, for one commit: about 5,000 deletes a day and a few moves meet it once a day at most |
| Reads, searches and file writes | never wait: none takes the lock row or a stale row's lock | never wait | never wait |
| A deadlock it makes possible | the seal against a write recording in several statements; one is run again | none | none: the transaction holds nothing else |

No remedy binds a value that grows with the batch.

## Tests

Written first, in `tests/storage/database/test_races.py`, on the PostgreSQL leg, and seen failing on the branch.

- `test_a_move_open_across_a_rebuilds_seal_is_found_after_it`. The root's posture is `none`, and bob is granted `/b`. A file and a folder holding a file lie in `/b`; the store is rebuilt; both are moved to `/c`; an unrelated file is written, so the next rebuild has work. A second storage on the same schema moves both back in one batch whose last pair is an unrelated file, and is held at the seam `transfer:post-collect` on that last pair, when the first two have recorded and nothing is committed. A rebuild starts and runs until it arrives at the seam `rebuild:before-lexical`, which is past its snapshot, or is seen waiting for a lock in `pg_locks`; the poll carries a deadline of its own. The move is then released, and both finish. bob's search returns both files after the rebuild, and again after a partial pass.
- The same with a restore into `/b` in place of the move, held at a seam after its record. No seam lies there today; the test adds `restore:post-apply`.
- A counted test that the remedy adds no wait for a reader: while the topology write is held and the rebuild waits, a search, a read and an edit of an existing file by the system caller, bob and an anonymous caller each return.
- `test_files_moved_in_while_a_rebuild_runs_are_reached_after_it` in `test_search.py` passes unchanged on both engines. It states what a caller finds, so it holds with or without the relabel.
- For remedy A alone: a seal and a write that take two rows in opposite orders both succeed, one of them after a retry.

## Scope

In: `lexical.py` (the recorders and the seal), `maintenance.py` (the rebuild's phases), `indexing.py` (the publish, for remedies A and B), and the tests above.

Out: how long the seal's one statement runs after the nightly batch, and the number of stale rows a directory move writes, which the spec under "Builds on" owns.

## Not checked

- The race itself, and every remedy: nothing was run on PostgreSQL.
- How long the seal takes over a million rows, and so how long a write queues behind it under remedy A.
- The plan and block count of the statement in remedy B.
- A second process whose lease lapsed during its own publish while a rebuild claims it. The publish is refused by its compare-and-set on the lease, by reading.

## Choices to confirm

- Which remedy is built. The side taken is **C**. It adds one short transaction a rebuild and no lock on any row but the one topology writes already queue on; it adds no statement to a write and no work that grows with the corpus; it can be taken out again without a change of schema. A gives the same result, but touches three places, makes a deadlock possible and lengthens a queue. B adds no wait at all, at the price of one more pass over the corpus a day and a short time in which the file is still missing. B is the side to take if a second reason to repair stale records after a build appears.

## One line

A rebuild lets the topology write in flight commit before it numbers the files, so the record that write relied on is never the one the seal took away.
