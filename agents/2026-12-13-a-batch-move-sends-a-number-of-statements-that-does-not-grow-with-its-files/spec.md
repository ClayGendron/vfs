# A batch move sends a number of statements that does not grow with its files

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It is not reviewed, and nothing is built. It is work found while [part 10 of spec 4](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-10-a-rewind-with-files-puts-back-every-file-the-session-changed-in-the-removed-turns-all-or-nothing-only-where-nobody-else-changed-it-and-a-preview-reports-the-same.md) was drafted, and it is outside that spec's parts. Part 10 sizes its move batches around today's cost and does not wait for this.

## The outcome wanted

`fs.move(moves=...)` of N files sends a number of statements bounded by the chunk budget, as a batch write or delete does, not a number that grows with N.

How it is seen: a move of 1,000 files held to their vids sends a few statements a chunk on SQLite and on Postgres, counted by a statement spy, where today it sends about 12,000.

## What the code does today

Read at `63e83d8d`, measured by [part 10's probe](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine_output.md), section 2, on SQLite and Postgres 16:

- A batch move of 1,000 files held to vids sent 12,005 statements; 25 files sent 305. The last batch held 3,001 `SELECT vfs_entries.entry_id, vfs_entries.parent_id, ...` and 2,001 `SELECT vfs_entries.entry_id, vfs_entries.path, ...`: about three and two lookups a file.
- 10,000 moves took about 120 seconds on either engine. A batch write of 1,000 bodies held to vids sent 9 statements, a batch delete 4, a batch restore 6.

## The problem

AGENTS.md makes 10,000-file batches a supported contract and forbids a statement count that grows with batch size. A move of 10,000 files is about 120,000 statements and two minutes, holding the mount's writer on SQLite for its length. The per-file lookups are the cause.

## Decisions

1. **The move resolves its entries by membership chunks.** The entry and parent lookups of a batch are made as `IN` lists cut by `membership_budget(profile, parameter_budget)` through the shared `chunked()` helper, and merged, as the write and delete builders do. Reason: the same shape already bounds every other batch verb.
2. **The builder is found before it is changed.** The per-file lookups are traced in `src/vfs/storage/backends/database/topology.py` and its callers, and every caller that resolves a path to an entry one file at a time is listed.
3. **Behaviour is unchanged.** Every refusal, vid check and result row of a batch move stays as it is; only the number of statements changes.

## Tests

Written first, each seen failing on `dev`:

- A counted test on both engine legs: a move of 10,000 files sends at most a fixed number of statements a chunk, asserted by a statement spy, never by time.
- The existing move tests stand unchanged as the test that behaviour did not move.

## Scope

In: the database backend's batch move. Out: the in-memory storage, and moves across mounts.

## Not checked

- Which code issues the per-file lookups; the probe counted statements and did not trace them.
- Whether `copy` and `restore` with `to` share the same lookups.

## One line

A batch move sends about twelve statements a file today; resolve its entries in membership chunks, so 10,000 moves cost a few statements a chunk, not 120,000.
