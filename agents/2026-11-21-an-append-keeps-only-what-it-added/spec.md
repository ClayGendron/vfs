# An append keeps only what it added

A draft, written on 2026-11-21 from what the review of `write`'s preconditions and the append left, and checked against `dev` at `bd9bc4d1` on 2026-12-04. It is reviewed, [Not yet](reviews/2026-12-04-spec-review.md), on one finding: it is two landings. Decisions 2 and 3 can be built on `dev` now. Decision 1 waits for the history reader of 180-2, specified and not built. Nothing is built.

## The outcome wanted

An append keeps in history what it added, and a whole body only every tenth version, not a whole body every time. A caller who holds `add` and not `contribute` on another caller's file cannot change it from a text file to a bytes file. An `edit` of one file under contention keeps every edit on both engines.

## Builds on

- [Write takes preconditions and an append](../2026-11-20-write-takes-preconditions-and-an-append/spec.md), built as pull request 22, and its review, [findings M2 and M3](../../context/reviews/2026-11-20-write-takes-preconditions-and-an-append-code-review.md). The append locks its row, then reads its body in a later statement, under the topology runner at `READ COMMITTED` on Postgres (`src/vfs/storage/backends/database/writes.py:365-366`, `src/vfs/storage/backends/database/backend.py:1501-1508`, `src/vfs/storage/backends/database/dialects.py:424-425`). Decision 3 reuses that shape.
- [The archived draft](../../context/specifications/archive/174-write-preconditions-and-the-guarded-append/spec.md), marked replaced. Its notes for the shell, the WASI host and the adapters were carried by [the backlog conversion](../2026-11-25-the-backlog-converted/units.md) into units 174-1 to 174-4 and their consumers.
- [180-2, the verified historical read](../2026-11-25-any-prior-version-of-a-file-is-read-back-whole-and-verified-by-its-hash/spec.md), specified on `dev` and not built. Its decision 6 decodes a forward chain from the nearest whole row, seeking at most `SNAPSHOT_INTERVAL` rows, and refuses a longer chain as an integrity fault. Decision 1 here is built after that reader lands, as an extension of it.
- [The rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), specified on `dev` and not built. Its decision 5 reader answers `not_found` for a row with `is_snapshot` false (`:300`), and says the first spec to write such a row extends that reader (`:72`). [The interrupted-line spec](../2026-11-22-an-interrupted-line-replays-its-replies/spec.md), not built, turns that answer into a refused resume by its decision 15 (`:57`). Decision 1 extends the reader they share.
- [180-1, the attributed version pages](../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md), specified on `dev` and not built. Its decision 5 rewrites the mint into a live head row completed when replaced. If it lands first, decision 1's tail is the completion of that row.
- Build order: decisions 2 and 3 on `dev` as they stand; decision 1 after 180-2's reader.

## What the code does today

- An append reads the whole stored body, writes the joined body, and the mint keeps the whole replaced body as a version (`writes.py:356-360`, `src/vfs/storage/backends/database/versions.py:1-15`). Run on `bd9bc4d1`: 200 appends of 10 bytes to a 10,001-byte file keep 200 version rows holding 2,199,200 bytes.
- No code reads `vfs_versions`. The only statements naming it are the mint's inserts and the trash sweep's delete (`versions.py:153-156`, `src/vfs/storage/backends/database/trash.py:675`). Run: a grep of `src/`.
- The `Version` class refuses a bytes version that is not a snapshot (`src/vfs/models/version.py:138-140`), and the schema says the same (`src/vfs/models/rows.py:548`).
- An append's joined body turns a text row into a bytes row when the tail is not UTF-8 (`src/vfs/storage/editing.py:51-69`). The append is judged at `add` on an occupied row (`src/vfs/ops.py:190`). Run: `bob` at `add` appends `b"\xff"` to `carol`'s text file, the call succeeds, and `carol`'s read returns `content` `None`.
- `edit` takes no row lock and runs at the op snapshot, `REPEATABLE READ` on Postgres (`backend.py:787-818`, `dialects.py:424`). A losing edit's guarded update fails, its transaction runs again, and after the last attempt it is refused retryable `vfs.conflict`.

## The problem

- **Each append keeps a full copy of the old body as a version.** N appends keep N copies, and only the trash sweep removes a live row's versions. 200 appends of 10 bytes to a 10 KB file keep about 2.2 MB of history. A caller who holds `add` can grow another caller's file history this way. At the reference deployment a shared log of 1 MB appended 1,000 times a day keeps about 1 GB of history a day.
- **A caller who holds `add` may turn another's text file into a bytes file by appending bytes that are not text.** A read of it then returns no text. The old body is kept as a version. `documentation/reference/access-levels.md:41` says so.
- **`edit` takes no row lock, and so behaves differently on each engine.** On SQLite every writer holds the one writer lock, and 20 concurrent edits of one file keep 20. On Postgres 19, run on `bd9bc4d1`, 20 concurrent one-line edits of one file keep 9 and refuse 11 with retryable `vfs.conflict`. No edit is lost in silence.

## Decisions

1. **An append's replaced body is kept as a tail row when the row below it proves the prefix.** The mint reads the metadata of the version rows below the replaced version, newest first, at most `SNAPSHOT_INTERVAL` of them, in one statement. When a row stands below, the replaced body's first `size_bytes` bytes of that row hash to its `content_hash`, and fewer than `SNAPSHOT_INTERVAL - 1` tail rows stand above the nearest whole row, the version row is a tail row: `is_snapshot` false, `version_diff` null, and the bytes after that prefix in `content` for text or `data` for bytes. Its offset is the size of the row below it, so no column is added. Otherwise the row is whole, as today. The reader of 180-2 decision 6 joins a tail onto the body below it and checks the result against the row's `content_hash`. Reason: the prefix proof needs no record of how a version was made, and the bound on tail rows is the bound that reader already seeks by. This departs from "a bytes version is always a snapshot" (`version.py:138-140`, `rows.py:548`); both change with it. Only an append mints a tail row; an overwrite or an edit keeps the whole body. The row an append mints holds what the write before it added.
2. **An append whose joined body would change the row's source is judged at the rung of a `write` over that row, and is refused `permission_denied` below it.** The rung is `contribute`, with the owner floor (`ops.py:139-142`, `:160`). The refusal comes before any statement changes a row. A caller who may replace the body by a `write` may make the same change by an append. Reason: a change of source replaces the file's text view, which is what `contribute` guards; the ladder already judges that, so no second rule is added. This departs from the draft's `invalid`, which named no rung and would have refused a `contribute` holder who could write the same bytes.
3. **An `edit` of one target takes the row lock an append takes, and an edit of more than one target keeps the version guard.** An edit of one target runs under the append's runner, at `READ COMMITTED` on Postgres, and locks its row with `locked_lookup` before its snapshot read, so a losing edit waits and then applies to the body the winner left. Reason: at the op snapshot, `REPEATABLE READ`, taken before the wait, a locking read of a row a rival committed fails instead of reading the winner's body; and a lock taken first by an edit of many targets would be held through its matching of every target, a batch's body. This changes Article 5's conflict mode of a one-target `edit` from revision-guarded to serialized on its row.

## Who waits behind the edit's lock

- On Postgres, from the edit's locking read to its commit: only the calls that update or lock the same entry row, a `write`, `edit`, append, `delete`, `move` or `copy` onto that file. No `read`, `ls`, `stat`, `glob`, `grep` or `search` waits: a plain `SELECT` takes no row lock. A call on any other file does not wait.
- On SQLite nothing changes. `FOR UPDATE` renders as nothing, every writer already waits for the one writer lock, and readers in WAL never wait on it.
- The lock is held for one file's read, match and write. At the reference deployment's peak of about 20 verb calls a second, a second writer of the same file in that window is rare; the one that comes waits for that commit instead of failing it.

## Cost

| Multiplier | Work and bound |
|---|---|
| Per append (decision 1) | One metadata seek of at most `SNAPSHOT_INTERVAL` version rows by primary key, and a hash of a prefix of the body already in hand. No body is read that the append does not already read. |
| History per append (decision 1) | The bytes the write before it added, and a whole body every tenth version. The measured series of 200 appends of 10 bytes to a 10 KB file keeps about 222 KB, a tenth of today's 2.2 MB. History still grows by the file's size divided by ten per append; a chain bounded in bytes rather than rows is the direction past it, and it changes 180-2 decision 6 with it. |
| Per read of an old version (decision 1) | 180-2's cost: one seek of at most `SNAPSHOT_INTERVAL` rows, one whole body and at most nine tails. |
| Per append (decision 2) | No statement: the rung is judged by the gate the append already runs. |
| Per one-target edit (decision 3) | One locking read of one key. |
| Per edit of many targets (decision 3) | Unchanged: chunked statements by the declared membership budget, no lock taken first. |

## Tests

- `tests/storage/database/test_ladder.py::test_add_cannot_turn_anothers_text_file_into_bytes`: `bob` at `add` appends `b"\xff"` to `carol`'s text file and is refused `permission_denied`; `carol`'s read returns the text unchanged; `bob` at `contribute`, and `carol` herself, append the same bytes and the file becomes a bytes file. Mutation: the source check removed.
- `tests/support/storage_contract.py`, a row on both legs: an append of UTF-8 bytes to a text file at `add` stays text and succeeds.
- `tests/storage/database/test_races.py::test_concurrent_edits_of_one_file_all_land`, on SQLite and on the Postgres leg: 20 concurrent one-line edits of one file all succeed and the body holds all 20. Mutation: the locking read removed, on the Postgres leg.
- `tests/storage/database/test_races.py::test_reads_and_other_writes_return_while_an_edit_holds_its_lock`, on the Postgres leg, beside the append's test at `:520-551`: a `read` of the file, an `ls`, a `grep` and a `write` of another file return while an edit holds its row, as the system actor, a named caller and anonymous.
- `tests/storage/database/test_writes.py::test_an_edit_of_many_targets_takes_no_lock_first`: a 10,000-target edit issues no locking read, counted by statement.
- Decision 1, built after 180-2: `tests/storage/database/test_versions.py::test_appends_keep_their_tails`: 200 appends of 10 bytes to a 10,001-byte file keep 20 whole rows and 180 tail rows, and the bytes kept, counted, equal the whole rows' sizes plus 1,800; each version reads back whole through 180-2's reader and matches its hash. A row whose prefix does not prove is kept whole. Mutation: the prefix proof removed.

## Scope

In: `src/vfs/storage/backends/database/writes.py` or a module beside it with room under `tests/lint/allowlist.py`, the `edit` runner in `backend.py` within its entry, `src/vfs/storage/backends/database/versions.py`, `src/vfs/models/version.py`, the tests above. Out: the trash sweep; a chain bounded in bytes; the mint of 180-1.

## What the docs must say

- `documentation/reference/access-levels.md:41`: "An append at `add` keeps every byte the file held. An append that would turn a text file into a bytes file needs `contribute`, as a write does."
- The `append_rows` docstring (`writes.py:356-360`): the history an append keeps, once decision 1 lands.
- The `edit` docstrings: a one-target edit waits on its row.

## Not checked

- Decision 3's lock was not run on Postgres; the shape is the append's, which is run there.
- Decision 1's prefix proof was not run.

## Choices to confirm

1. **Decision 1: keep only what an append added.** Decided 2026-12-04, as recommended. Not taken: a full copy per append, as today, at about 2.2 MB for the measured series and 1 GB a day for a 1 MB log appended 1,000 times.
2. **Decision 2: refuse a caller below `contribute` whose append changes another's source.** Decided 2026-12-04, as recommended, at `contribute` and with `permission_denied`. Not taken: the change stands as documented today, which costs every reader of the file its text.
3. **Decision 3: `edit` takes the row lock.** Decided 2026-12-04, as recommended, for an edit of one target. Not taken: every edit takes the row lock first, which holds up to 10,000 row locks through a batch's matching and makes a single-file writer of any of them on Postgres wait for that batch's body, as it already waits on SQLite. Side taken: an edit of many targets keeps its version guard, so under contention on Postgres it can still be refused retryable `vfs.conflict` after its last attempt; the lock can be added to it later without changing a one-target edit.
4. **The cut.** Proposed: decisions 2 and 3 as this unit's pull request now, decision 1 as a spec of its own built with or after 180-2's reader. The build waits for this ruling.

## One line

An append keeps only what it added and a whole body every tenth version, cannot turn another's text file into bytes below `contribute`, and a one-file `edit` waits on its row as an append does.
