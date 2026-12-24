# The pass splits text outside SQLite's writer transaction

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It serves no roadmap story. It records a fault found by [study 02 of the grammar worker](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/studies/02-a-worker-process-contains-every-fault-found-with-no-patch-and-costs-ten-milliseconds-a-death.md), section 1, which [that work's spec](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spec.md) leaves as it is.

## The outcome wanted

On SQLite, a write never waits while a pass splits text. It waits behind the pass for the pass's own statements and no more, and the ruling that a write waits at most half a second holds whatever files the corpus has.

## Builds on

- The sliced chunk pass, built on `dev`: `chunk_dirty` in `src/vfs/storage/backends/database/indexing.py`, and `_chunk_pass` in `maintenance.py`.
- The index lease and its fence, built on `dev`: `maintenance.py`, `lease_fenced`.
- The grammar worker, which is specified and not built. Neither waits for the other in principle, but both rewrite `chunk_dirty` and `_chunk_pass`, so the second to land takes the first's shape. The worker's deadline is what bounds a split.

## Terms

- **Slice**: the entries one transaction of the pass takes, at most 256 and 1 MiB of text, or one larger entry.
- **Split**: cutting a slice's bodies into chunks and reading their links. It is CPU work and touches no database.
- **Flip**: the update that marks an entry `chunked`, guarded on the version read and on the entry being live.
- **Writer**: SQLite's one write lock. `BEGIN IMMEDIATE` takes it at the start of a transaction.

## What the code does today

- `chunk_dirty` reads a slice's rows, splits them in a hop on the offload pool, and writes the flips, the chunk rows and the links, all in one transaction (`indexing.py:356` to `:401`).
- That transaction runs under `execute_leased`, whose options name it a writer (`dialects.py:643` to `:655`), so on SQLite it begins with `BEGIN IMMEDIATE` (`core.py:123`). The writer is held for the split.
- On Postgres the slice takes no row lock before the flips, so nobody waits on a split.

## The facts

- EXECUTED: with one stalling 255 KB Lua file in a rebuild, a write to another path begun during the split waited 9.7 s for a split of 9.5 s. An earlier run gave 13.5 s for 13.4 s (`spikes/04/writer.py` of the grammar work).
- EXECUTED: an ordinary slice splits in 65 to 110 ms.
- INFERRED: under the worker's bounds one stalling file holds the writer for 10 seconds, and a slice of 64 stalling files of 16 KB for about 160.
- READ: SQLite's `busy_timeout` is 5,000 ms (`dialects.py:482`). A write that outwaits it and its retries is answered `conflict`. That answer was not seen in a run.

## The direction the evidence supports

Three steps for each slice.

1. **Read.** A transaction that is no writer picks the slice and reads its bodies, then ends.
2. **Split.** No transaction is open.
3. **Write.** The leased, fenced transaction writes the flips, the chunk rows and the links, as now.

The flips already carry the guard this needs. An entry whose version moved, or that was deleted, between the read and the write keeps `chunked` false, and the next pass takes it.

## The races it must answer

Each exists on Postgres today, where the split already runs with no lock. On SQLite the writer hides them.

- **An edit between the read and the write.** The flip misses. Today the statements after it still replace that entry's chunk rows and links with those of the old text, by entry id and with no guard. The entry stays pending, so the next pass repairs it. Whether a search or a walk over links can see those rows until then is to be answered.
- **A delete, or a restore, in between.** It changes `deleted_at` with no version. The flip guards on it, and the chunk rows and links do not.
- **A purge in between.** The entry row is gone, and chunk rows or edges written for its id would belong to nothing.
- **A move or a rename in between.** The links of a document resolve against its path, which the slice read earlier.
- **A lease lost in between.** The fence is the write's last statement, so the write rolls back. The split was wasted.
- **A retry.** A redrive today re-reads and splits again. With the split outside, a retry of the write alone should keep the chunks it has, if the guards still hold.
- **The cursor.** `chunk_dirty` writes the `next_*` values that a commit adopts. With two transactions, only the second one's commit may move them.
- **The read's snapshot.** An open read transaction on SQLite holds back the checkpoint of its log, so it must end before the split.

## Choices this leaves

- **Whether the writes after the flips take a guard.** The flip can answer which entries it reached, and the chunk rows and links are then written for those alone. That needs the flips to return ids on both engines, or a read after them.
- **One form for both engines, or SQLite alone.** One form is less to hold, and Postgres then also ends a transaction that is idle for the length of a split.
- **The other long holds.** The build of an epoch also runs CPU work inside a writer transaction on SQLite, by the words of the beat's docstring (`maintenance.py:339`). Whether that breaks the half second is a question of its own.

## Tests

States and counts, never clocks.

- `tests/storage/database/test_indexing.py`, on SQLite: the split is held at a gate, and a write to another path returns while the gate is shut. It fails today, so it runs in a child process with a backstop.
- The same gate, with an edit, a delete, a purge and a move of a file in the slice, one case each. After the pass and one more, the chunks, the links and the index are those of the last text, and no row names an entry that is gone.
- The number of transactions and statements of a slice, before and after.
- `tests/support/storage_contract.py`, on every server leg: the same four races.

## Not checked

- Whether chunk rows of an old text are visible to `search` between two passes, on either engine.
- The build of an epoch, and the embed step.
- The cost of a second transaction a slice, at about 4,100 slices a day and about 40,000 for a corpus split again.
- Any code. No spike of this was built.

## One line

On SQLite a pass holds the one writer while it cuts text, so a file that is slow to cut makes every write wait as long, and the cutting needs no transaction at all.
