# Every entry a session changes is recorded on the mount in the change's own transaction, with what it was before

A draft, written on 2026-12-13 against `dev` at `63e83d8d`, and reworked the same day against [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) as amended at `cfe2baa1`, which names a session on a mount by its `life`. It was reviewed once, on `fe7ecc92`, and [the review](reviews/2026-12-13-part-9-spec-review.md) found it not yet fit to build; it was amended the same day to answer each finding, against part 2 as it stands at `c4764840`, and the review's Disposition says where each answer lands. Nothing is built. It is part 9 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the rewind's spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), decisions 1 to 4, under the plan's rulings 1, 4, 12, 14 and 30. Its statements were run on SQLite and on Postgres 16 by [this probe](probes/part_9_what_the_change_record_statements_do_on_each_engine.py), which printed [this page](probes/part_9_what_the_change_record_statements_do_on_each_engine_output.md), and what each changing verb does to an entry on `dev` was run by [a second probe](probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev.py), which printed [this page](probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev_output.md). It rests on part 2, on the turn and the label of [part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md), and on the call id that spec 2's part 5 adds to a version's row. Part 10 reads what this part writes, and owns everything that undoes a change.

## The outcome wanted

- Every change made through a session leaves, on the mount it changed, one row for each entry it changed. The row says which session, by the session's life, which turn, what was done, and what the entry was before.
- The row is written in the transaction that makes the change. A change that commits has its rows, and a change that does not commit has none. No change of a session is missing from its record, whatever fails after it.
- A change made through no session writes no row and sends no statement for this record.
- A batch of 10,000 files through a session writes its 10,000 rows in six bounded pages.
- One indexed read answers "every entry this session changed in turns numbered N and later, newest first", a page at a time, at a cost that follows the page and not the session.
- When a session is removed, or expires, its record is removed from every mount after its name is freed and before its marker is deleted. A change in flight at that moment either commits before the ending reaches its mount, and is removed by it, or is refused and leaves nothing.

How it is seen: after `session.write(path="/w/a.md", content="two\n")` over a file at version 1, in turn 3, the mount's `vfs_session_changes` holds one new row with the session's life as the store holds it, `turn_number` 3, `what` `written`, the entry's id, `version_before` 1 and `version_after` 2; the same write through `fs.write` leaves no row; a write whose transaction fails leaves neither the file changed nor a row; and after `fs.remove_session(owner, id)` returns `True` the table holds no row of that life.

## Builds on

- **A session's row, its life and its removal, specified in [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) as it stands at `c4764840`, and not built.** Relied on: its decision 3, an owner id is a principal's id, `audience:` and a number, or `system`, of at most 255 characters; its decision 4, `vfs_sessions.life` is 26 lower-case characters from 128 random bits, made with the row and kept on the marker, in no index; its decision 5, `open_session` answers an `OpenedSession(ref, life)` and "the handle holds no life"; its decision 8, `life_of(store, transaction, scope: SessionScope) -> str | None`, with `SessionScope` the pair of an owner id and an id, is "the same read with no lock, `SELECT life FROM vfs_sessions WHERE owner_id = :o AND id = :id AND removed_at IS NULL`, safe inside a `query`", "it takes a `SessionScope` and not a `SessionRef`, because where it is called the kernel holds a call's label and not a handle", "part 9 files a change under what this read returns", and a later part "refuses a call that must store something with `vfs.not_found`, 'the session is not stored: it was removed or it expired; make it again with fs.session'"; its decision 12, a removal closes the row, runs the endings by name, frees the name, and at its step 4 reclaims the marker's children under `reclaim_markers`, runs each function of `_endings_by_life` with the marker's life outside any transaction of the store, keeps the marker for the pass "when an ending answers the life as not ended" and raises `VFSError` with "the session is removed and its rows are not yet reclaimed; fs.destroy() reclaims them", and otherwise deletes the marker; its decision 13, the destroy pass's `_end_sessions` closes what expired and reclaims every marker in the same order, "a life any ending answers as not ended keeps its marker for a later pass", and "each life is ended once a pass, and always before its marker is deleted"; its decision 14, `EndingByLife = Callable[[Sequence[str]], Awaitable[frozenset[str]]]`, which "answers the lives not ended" and "raises `VFSError` only when it could end none of what it was handed", "what is a row on a mount is written under the session's life, and is ended after the free, from the marker. It is never written under the session's name or its key", and of the change in flight, "part 9's decision 8 closes it on SQLite and on Postgres, and states what is left on the generic floor". This part changes nothing of part 2. This part is built after part 2.
- **The turn and the label, specified in [part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md) and not built.** Relied on: its decision 7, a call takes the handle's turn when the call begins, read once into the label; its decision 8, `NO_TURN: Final = 0`, the number of a handle that started no turn; its decision 15, `src/vfs/call_ids.py` gains `SessionLabel`, a `NamedTuple` of `owner_id`, `id`, `turn_id` and `turn_number`, `session_scope` takes a `SessionLabel`, `current_session(kernel)` returns it, the handle binds it around each call it forwards, and "a verb run by a line carries its line's label". Its decision 15 as committed at `c4764840` also says this part "binds a scope of its own, `filing_scope`"; this part binds none (decision 6), and that sentence of part 6 is superseded. This part is built after part 6.
- **The call id on a version's row, specified in spec 2's part 5 and built on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`, which is not on `dev`.** The spec text was read at `1b4c1a87` and the code at `5cb56242`. Relied on: its decision 10, a call has an id that is a ULID, read by `current_call_id()` of `src/vfs/call_ids.py`; its decision 11, the session is bound for one kernel, `session_scope(session_id, *, kernel)` and `current_session_id(kernel)`, which answers `None` to any other kernel (`src/vfs/call_ids.py:152-167` at `5cb56242`), and which part 6 turns into the label; its decision 12, `vfs_versions` gains a nullable `call_id ULIDKey` that the storage reads once where it reads the change's time, and null means no call. This part's row carries the same `call_id`. This part is built after that part lands on `dev` (the plan's order).
- **A session's folder and a session's stamps, specified in [part 3](part-3-a-sessions-folder-under-tmp-is-reached-only-through-that-session-is-in-no-index-and-ends-with-its-session.md) and [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md), not built.** Nothing of them is relied on. Read for agreement: part 3's decision 4 carries the folder on the authority as a right and names no record; its decision 18 answers a keyed resend only inside its session, and decision 4 here says what a resend does before and after that is built. Part 5's decision 6 reads `find` in a `query` before a change through a guarded handle; its decision 15 refuses nothing for a session that is not stored and leaves that refusal to the part that must store something, which is this one.
- **One runner for every mutation, built.** Every changing method of `DatabaseStorage` hands its body to `_mutate`, which opens one transaction, runs the body, and commits when the result succeeded (`src/vfs/storage/backends/database/backend.py:1870`). A body is wrapped `fenced(self._replays.kept(fn, keyed), self._host)` by its runner (`backend.py:1759`, `:1779`, `:1861`), so the kept answer and the fence are the transaction's last statements. A refusal is built `refused(op, error, answer=answer)` (`backend.py:1899`).
- **Every storage in the tree is that class, built.** `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage`, which is a `SQLiteStorage` (`src/vfs/storage/backends/sqlite.py`, `postgres.py`, `memory.py`). An unknown dialect is the same class on the generic floor.
- **A writer's serialization point, built.** `EngineCore.serialization_point(connection, key)` takes `pg_advisory_xact_lock` on Postgres, held until the transaction ends, and sends nothing on SQLite, whose writer began with `BEGIN IMMEDIATE` (`src/vfs/storage/backends/database/core.py:266-275`). `advisory_key(text)` makes a signed 64-bit key from a text (`src/vfs/storage/backends/database/engine.py:146`).
- **The mount's lock row, built.** `serialize(session, lock)` takes the mount's one lock row `FOR UPDATE`, "always the verb's first statement", so rival serialized verbs queue on it (`src/vfs/storage/backends/database/serialized.py:128-138`); a move, a copy, a delete, a restore and a destroy take it (`trash.py:220`, `:553`, `:660`, `:713`, `topology.py:350`). On SQLite it is inert, since the writer is the lock.
- **Three isolation pins on Postgres, built.** The Postgres profile pins `op_isolation="REPEATABLE READ"`, `write_isolation="READ COMMITTED"` and `topology_isolation="READ COMMITTED"` (`src/vfs/storage/backends/database/dialects.py:537-539`). `op_execution_options` stamps the first (`dialects.py:613`), and `_execute_write` and `_execute_maintenance` run under it (`backend.py:1754`, `:1772`); `write_execution_options` (`dialects.py:629`) is `_execute_file_write`'s; `topology_execution_options` (`dialects.py:637`) is the level of `_execute_topology`, of `accept_body`'s commit and of `_execute_leased` (`backend.py:1865`, `:1094`, `:1777`). So every runner a changing verb of a session goes through is at READ COMMITTED on Postgres.
- **The kernel store's reads, built.** `KernelStore.query(fn)` runs one transaction that writes nothing, through the store's `with_retry`, which tries again with a jittered, doubling wait (`src/vfs/kernel_store/store.py:231`, `:584-620`, `src/vfs/storage/backends/database/core.py:181-218`). `_transact` already makes one try with no retry for a flush at close, and `_options` then caps SQLite's busy wait at half of what is left of its `Deadline`, by `BUSY_TIMEOUT_CAP` (`store.py:614-615`, `:641-649`, `core.py:88`). `Deadline.after(seconds)` is an instant on the monotonic clock (`src/vfs/deadline.py:68-90`). On SQLite an attempt whose caller is cancelled ends its statement in flight first and sends no other (`src/vfs/storage/backends/database/attempts.py:1-40`).
- **Facts kept for one attempt on its SQLAlchemy session, built.** `session.info[ATTEMPT_KEY]` (`src/vfs/storage/backends/database/authorized.py:82`, `:162`) and `session.info[_CLAIM_KEY]` (`replays.py:106`). Each retry opens a new session, so what one attempt kept is gone with it.
- **A bulk insert paged under the live parameter budget, built.** `bulk_insert(session, table, rows)` (`src/vfs/storage/backends/database/bulk.py:87`), `rows_per_statement` (`dialects.py:729`), `membership_budget` (`dialects.py:686`), `chunked` (`dialects.py:722`).
- **A keyword only some storages take, gated by a trait, built.** `request_key` is not in `SupportsMutation` (`src/vfs/storage/protocol.py:312`); a storage that declares the trait `replay` as `keyed` takes it, and the kernel refuses a keyed call at any other storage with `vfs.unsupported` (`src/vfs/mounts.py:723`, `src/vfs/storage/request_keys.py:50`).
- **The format refusal, built.** A mount whose stored format is not the build's is refused at first touch with `vfs.unavailable.schema` (`src/vfs/storage/backends/database/engine.py:651-659`).

## Terms

- **Record.** The rows of `vfs_session_changes` on a mount: what sessions changed there.
- **Name.** A session's owner id and its id together, as in part 2.
- **Life.** Part 2's `life` of a session's row: 26 characters that name one life of a name and are never given to another. The record names a session by its life alone.
- **Filing.** What a change is recorded under: the session's life, the turn's number, and the confirm.
- **Confirm.** The read of `life_of` that a change makes at the start of its own transaction, under the life's point and before its body, in one try bounded by `CONFIRM_DEADLINE`. It passes when the read returns the life the change is filed under.
- **Life's point.** On Postgres, the advisory lock keyed `advisory_key("vfs.session_life:" + life)`. A change takes it shared as its transaction's first statement after a keyed claim, and holds it to its commit; an ending takes it whole. On SQLite the mount's one writer is the point.
- **Note.** One entry a builder changed in one attempt, with what it was before, kept in memory until the attempt writes its rows.
- **Root.** The entry a move, a delete, a restore or a destroy names. The entries beneath it are its descendants.
- **Before.** What a row records of the entry as it stood when the change began: its version, and where the change alters them, its path, its type, its executable bit, or an edge's measures and context.
- **Ending.** The removal of every row of one life from a mount.

## What the code does today

- **Nothing on a mount names a session or a turn.** `vfs_versions` holds `actor`, `provenance`, `source_identity`, `grant_revision` and `created_at` (`src/vfs/models/rows.py:558-587`), and no table of a mount holds a session's id. A handle has three slots and forwards each verb to the file system with its authority (`src/vfs/session.py:66`).
- **A storage is told nothing of a session.** `_call_storage` hands a storage the op, the caller and the verb's own arguments (`src/vfs/base.py:3762`).
- **Six kinds of change keep no version row.** "Every file created, copied or replaced" gets a version row, and "metadata-only updates, moves, `chmod`, deletes, restores and unchanged writes" get none (`src/vfs/storage/backends/database/versions.py:1-30`). Run: a first write, a write over, an edit and an append each added one version row. A `chmod` and a move added none and each moved the entry's version by one. A delete and then a restore added none and took a file from version 1 to version 3.
- **A directory has an entry version and no version row.** Run: `versions` of a directory answers `vfs.wrong_kind`; a directory made is at version 1; it moves by one each time a child is made, moved in, moved out or deleted, and when it is itself moved, deleted or restored. `chmod` of a directory answers `vfs.wrong_kind`.
- **An edge has neither.** `vfs_edges` holds `source_id`, `target_id`, `edge_type`, `weight`, `distance`, `provenance` and `context` (`rows.py:643-672`). Run: a `mkedge` and an `rmedge` left the versions of both files as they were; the same `mkedge` sent again answered `updated`. `context` is null on an authored edge and holds the referring line on an extracted `links` edge, which the index pass writes into the same table (`src/vfs/models/links.py:1-13`, `rows.py:653-655`). `rmedge` deletes whatever row holds the triple, and `mkedge` touches it, refreshing `weight`, `distance` and `provenance` by row id and leaving `context` (`src/vfs/storage/backends/database/edges.py:140-265`); both find the row by `_existing_triples`, which selects the id and the triple alone (`edges.py:446-476`).
- **The entries beneath a moved, deleted or restored directory keep their versions.** Run: after a directory at version 4 was moved, deleted and restored, it stood at version 7 and a file beneath it stood at version 1 throughout. A copy makes a new entry at version 1 for the directory and for each file beneath it.
- **A deleted row holds no path.** "A deleted row holds no name", and "a write or a mkdir there stages a create" (`src/vfs/storage/backends/database/staging.py:17-23`). Run: a write at a path a delete left answered `created` at version 1, with one version row.
- **A verb's answer leaves out entries it changed.** Run: a write with `parents=True` that made a directory answered one row, the file's; a move over a live file answered one row, at the destination, and no row for the file it replaced; a move answered the destination's path and not the source's; a delete of a directory answered one row.
- **A builder holds what an entry was.** A staged update carries a `PreImage` with the version it replaces (`staging.py:68`, `:87`), and the snapshot it is built from holds the row's `mime_type` and `executable` (`staging.py:585-586`). A move's plan holds the source row and the file it replaces (`src/vfs/storage/backends/database/topology.py:247`). A delete claims each root at the version it judged (`src/vfs/storage/backends/database/serialized.py:97`).
- **A destroy removes an entry's version rows.** `_purge` deletes the entry, its content, blobs, versions, chunks, segments and edges (`src/vfs/storage/backends/database/trash.py:1360`).
- **A storage object is mounted once in one file system** (`src/vfs/mounts.py:588`). Nothing stops a second file system, with a kernel store of its own, from mounting the same database through another storage object.

## The problem

- **A rewind that puts files back needs a certain record.** **Decided 2026-12-12** (the plan's ruling 4): "the record of what a session changed in a turn is written with the change, in the change's own transaction on the mount", because "a row lost between a change and its record is a file the rewind silently leaves". The source wrote the record to the kernel store after the change committed, a second transaction in another database.
- **A version's row cannot be the record.** Six kinds of change keep no version row, a directory and an edge never have one, and a destroy removes the rows an entry has. A record that lived only there would miss most of what a rewind must undo.
- **A verb's answer cannot be the record.** It leaves out the parents a write made and the file a move replaced.
- **The source's shape no longer fits the tree.** Its fact was named `Change`, which is now the row every changing verb answers with (`src/vfs/models/entry.py:701-713`). Its kind `revived` described a write landing on a tombstone that held its path, which no longer happens. Its row was keyed by a session's key in the kernel store, which a mount does not hold.
- **A mount and the kernel store are two databases.** No transaction spans them. A change reads its session in the store and commits on the mount; a removal closes the row in the store and ends the record on each mount. Part 2's decision 14 leaves to this part the change that read its life before the close and commits after the ending.
- **A read of the store inside a mount's transaction can hold what others wait for.** Every caller shares a mount's lock row, and on SQLite its one writer; a read of another database made while either is held holds it for as long as that read takes, and the store's `query` retries. AGENTS.md: "A lock other callers need is held for the length of a commit."
- **Scale.** About 37,500 changing calls a day go through sessions, one call in four of 150,000. About 1,050,000 file writes a day do not, and must pay nothing. A batch of 10,000 files through a session must stay under the engines' bind caps.

## Decisions

### 1. The record is one table of the mount, `vfs_session_changes`, and no column on a version's row

**Decided 2026-12-12** (the plan's ruling 4) that the record is on the mount, in the change's transaction. The plan left open whether it is a column on a version's row, a table, or both. It is a table, and `vfs_versions` gains no column from this part.

- A row of the table names its entry and the entry's version before and after. `(entry_id, version_number)` is the primary key of `vfs_versions`, so the body an entry held before a change is found from the row with no column added there.
- The row carries the `call_id` that spec 2's part 5 puts on the version's row, so the two are joined by the call as well.

Reason: a column on a version's row covers a write, an edit, an append and a copy, and nothing else. A move, a delete, a restore, a `chmod`, a `mkdir` and an edge change would need a table anyway, and "both" would make the read two reads merged. One table gives one indexed read, and a row that outlives the version it names.

### 2. The table, its key and its one index

| Column | Type | Holds |
|---|---|---|
| `id` | `BigInteger`, `Integer` on SQLite, identity, primary key | the order of the record on this mount |
| `life` | `BytewiseString(26)`, not null | the session's life, as `life_of` returned it |
| `turn_number` | `BigInteger`, not null | the turn's number; 0 for a handle that started no turn |
| `call_id` | `ULIDKey`, null | the call, as spec 2 names it; null where no call is current |
| `what` | `String(16)`, not null | one of the ten words of decision 3 |
| `kind` | `String(32)`, not null | `file` or `directory`: the entry's kind, and for an edge its source's |
| `entry_id` | `ULIDKey`, not null | the entry, and for an edge its source |
| `path` | `BytewiseString(MAX_PATH_LENGTH)`, not null | the entry's path after the change, as the storage holds it; for a delete or a destroy, the path it held |
| `path_before` | `BytewiseString(MAX_PATH_LENGTH)`, null | the path before a move |
| `version_before` | `BigInteger`, null | the entry's version before; null for an entry the change made and for an edge |
| `version_after` | `BigInteger`, null | the entry's version after; null for a destroy and for an edge |
| `mime_before` | `String(MAX_SEGMENT_LENGTH)`, null | the type a `written` entry had |
| `executable_before` | `Boolean`, null | the bit a `written` or a `mode` entry had |
| `target_id` | `ULIDKey`, null | an edge's target |
| `edge_type` | `String(MAX_SEGMENT_LENGTH)`, null | an edge's type |
| `weight_before` | `Float`, null | an edge's weight before a change or a removal |
| `distance_before` | `Float`, null | its distance before |
| `provenance_before` | `String(16)`, null | its provenance before |
| `context_before` | `String(MAX_LINK_CONTEXT_LENGTH)`, null | its context before, the referring line of an extracted edge; null for an authored edge |

- **The key** is `id`, an identity the engine gives, with `sqlite_autoincrement=True` as `vfs_edges` has (`rows.py:643-672`). It is a counter and never a clock.
- **The one index** is `ix_vfs_session_changes_life (life, turn_number, id)`. It serves the read of decision 9 and the ending of decision 10.
- **No foreign key,** as no table of the mount has one. A row may name an entry or a version that was since destroyed (decision 12).
- **The table joins `VFSTables`** as `session_changes` (`rows.py:325-354`) and is built by `build_vfs_tables`.
- **The session is written by its life, and by nothing else.** No owner id, no session id and no key is written. Reason: part 2's decision 14. A key is unique in one kernel store, and one database may be mounted by two file systems; a name passes to the next session made under it; a life does neither, so a row that outlives its session is read by nothing and passes to no later session. `life` is a `BytewiseString`, which pins `COLLATE "C"` on Postgres (`rows.py:175`), so the index compares bytes on both engines.
- **Paths are stored as the storage holds them,** relative to the mount's root, as `vfs_entries.path` is.

One table was weighed against two, the layout spec 2's part 4 gives the trash history: the life, the turn and the call written once a change, and a short row an entry. Run on Postgres with the row named by its life and holding `context_before`: a batch of 10,000 rows took 222 bytes a row in the table and 94 in its indexes, against 174 and 58 in the split layout; a change of one entry, the common case, took 327 bytes with its indexes in the one table and 427 as a head and an entry in the split layout; a standing row among 1,210,000 took 221 and 138. One table is taken. Reason: almost every change through a session is one entry, where the one table is now the smaller as well as one row in one statement, while the split layout writes two rows in two statements and the second waits for the first's identity; the read of decision 9 is one range of one index with a keyset of two columns, where the split layout's read is a join that sorts each change's entries, 10,000 of them for one batch; and the 84 bytes the split layout saves are on batches, which sessions rarely send. The row named by its life is 52 bytes narrower in the table and 58 narrower in the index than the row named by an owner id and an id of 36 characters each; that does not change the choice, and moves the one-entry case from a draw to the one table's side.

### 3. A row is written for each entry whose version the change set or ended, and for each edge it made, changed or removed

| `what` | Written for | `version_before` | `version_after` | Also kept |
|---|---|---|---|---|
| `made` | a file's first write; a write or a `mkdir` at a path a delete left; a `mkdir`; each parent that `parents=True` made; each entry a copy made, the directory and every entry beneath it; each parent a restore made | null | 1 | |
| `written` | a write over a file; an edit; an append; the file a copy with `replace=True` wrote over; `accept_body` | the version before | the version the change wrote | `mime_before`, `executable_before` |
| `moved` | the root of a move | the version before | the version the move wrote | `path_before` |
| `deleted` | each root a delete claimed; the file a move with `replace=True` replaced | the version before | the version the delete wrote | |
| `restored` | the root of a restore | the deleted row's version | the version the restore wrote | |
| `mode` | each file whose executable bit a `chmod` changed | the version before | the version the `chmod` wrote | `executable_before` |
| `destroyed` | each entry a `destroy` at a trash path removed, the root and every entry beneath it | the version it had | null | |
| `edge_made` | an edge `mkedge` made | null | null | `target_id`, `edge_type` |
| `edge_changed` | an edge `mkedge` found and wrote over | null | null | the same, and the three measures and the context before |
| `edge_removed` | an edge `rmedge` removed | null | null | the same, and the three measures and the context before |

- **What it was before, for a body,** is not copied into the row. The version row at `(entry_id, n)`, with `n` the greatest `version_number` at or below `version_before`, holds the body the entry had: a replace completes that row in place with the replaced body (`versions.py:1-30`). Reason: a body is megabytes, and the mount already keeps it once.
- **An entry with no version row is recorded by its entry version.** A directory made, moved, deleted or restored has a row like a file's, with its `entry_id` and its versions. Reason: a directory has an entry version though it has no version row, and the row needs nothing else.
- **An edge is recorded by its triple, its measures and its context.** `entry_id` is the source, `target_id` the target, `edge_type` the type, and `path` and `kind` are the source's. `weight_before`, `distance_before`, `provenance_before` and `context_before` hold what the row held before an `mkedge` wrote over it or an `rmedge` removed it, authored or extracted alike: `rmedge` deletes whatever row holds the triple, an extracted `links` edge among them, whose `context` is the line it was read from (`rows.py:653-655`, `src/vfs/models/links.py:1-13`). Reason: an edge has no version, so its before is its row, and `rmedge` leaves nothing else to read it from. A record that dropped `context` would leave a removed extracted edge that could not be put back as it was, and an `edge_changed` row whose provenance before is `extracted` with no line. The column costs a row nothing when it is null, which it is on every row but an extracted edge's: the probe's bytes a row are unchanged by it (222 and 94 for a batch, 327 for a one-entry change, 221 and 138 standing), and it moves the binds a row to 18 (decision 4).
- **An entry beneath a moved, deleted or restored root has no row.** Its version does not change, its path follows from the root's, and the root's row is enough to undo the change. A delete of a directory of 10,000 files writes one row.
- **Nothing is written** for a write that leaves the body as it was, a `chmod` to the bit a file already has, a row the write builder adopted and answers `unchanged` (`src/vfs/storage/backends/database/writes.py:560`), or the version a parent directory gains when a child beneath it is made, moved or deleted. Reason for the last: it follows from the child's row, and a directory that many sessions write beneath would gain a row a write.
- **The retention pass at a trash's head writes nothing,** whoever runs it. It destroys what expired, in many transactions, and is no change of the session that asked for it.
- **A grant, a revoke, a posture and a membership write nothing here.** Spec 2's rights history names their call.
- **The source's `revived` and `bumped` are dropped.** A deleted row holds no path, so nothing is revived, and a parent's version is not recorded.

Reason for the rule: the entries whose version a change set or ended are exactly the entries a rewind must put back or check, and the builders already hold each of them.

### 4. The attempt takes the life's point and confirms its life before its body, a builder notes each entry it changed, and the notes are the attempt's last rows before the kept answer and the fence

```python
# src/vfs/storage/backends/database/session_changes.py
NOTES_KEY: Final = "vfs_session_changes"

class ChangeNote(NamedTuple):   # the fifteen columns from `what` to `context_before`, each null by default but `what`, `kind`, `entry_id` and `path`
    ...

def notes_of(session: AsyncSession) -> list[ChangeNote] | None: ...
def recorded(fn: Body[A], filing: Filing | None, *, op: str, answer: type[A], host: EngineHost) -> Body[A]: ...
```

- **`recorded(fn, filing, ...)`** returns `fn` itself when `filing` is `None`. Otherwise it returns a body that, in this order: takes the life's point shared, `host.shared_point(connection, advisory_key(LIFE_POINT + filing.life))` (decision 8); awaits `filing.stands()`, the confirm; when the confirm answers an error, returns `refused(op, error, answer=answer)` with no statement of the body sent, so `_mutate` commits nothing; otherwise puts an empty list in `session.info[NOTES_KEY]` and awaits `fn`; and when the result succeeded and the list is not empty, makes one row for each note with `filing.life`, `filing.turn_number` and `current_call_id()`, and hands them to `bulk_insert(session, host.tables.session_changes, rows)`.
- **The order of one attempt's transaction** is therefore: the keyed claim, when the call is keyed (`backend.py:1910`); the life's point; the confirm, a read of the kernel store on a connection of its own; the body, whose first statement is the mount's lock row for a move, a copy, a delete, a restore and a destroy; the rows; the kept answer; the fence; the commit. `serialize` stays the body's first statement, and its docstring says "the verb's body's first statement" in place of "the verb's first statement". Reason it may: every runner `recorded` wraps is at READ COMMITTED on Postgres ("Builds on"), where each statement reads its own snapshot, so a statement sent before the lock row fixes nothing the body reads; on SQLite the writer's `BEGIN IMMEDIATE` comes first whatever follows.
- **Every change through a session takes the point and confirms, whether or not it comes to note anything.** A write of the body a file already held, a `chmod` to the bit it had, and a refusal the builder reaches write no row, and have still taken the point and sent the confirm. Reason: the point must be held from the confirm to the commit, and a builder knows what it changed only at its end; the place before the body is the one place where the confirm holds no lock another caller needs (decision 8).
- **A builder asks `notes_of(session)` once** and appends a note for each entry of decision 3 when the answer is a list. With no filing the answer is `None` and nothing is built.
- **`recorded` is the innermost wrapper of every changing verb's body.** The three runners that build one take the filing and wrap `fenced(self._replays.kept(recorded(fn, filing, op=op, answer=answer, host=self._host), keyed), self._host)`: `_execute_file_write`, `_execute_transfer` and `_execute_topology` (`backend.py:1759`, `:1779`, `:1861`). The commit of `accept_body` hands `_mutate` `recorded(fn, filing, ...)` (`backend.py:1099`). The retention pass's slices pass no filing (`backend.py:1075`).
- **The notes are of one attempt.** A retry opens a new session, whose `info` is empty, so a failed attempt's notes are dropped with its transaction, and the retry takes the point and confirms again.
- **A keyed call sent again through the same session writes nothing.** It answers from the kept answer before its body runs (`backend.py:1870`); the first sending wrote the rows in the transaction that kept the answer. **Sent again through another session of the same people,** it is answered from the kept answer and writes nothing until part 3's decision 18 is built; from then its body runs and what it changes is filed under that session's life. Either way no change is left unrecorded: an answer from the kept answer changes nothing, and the change it answers for was recorded when it was made.
- **Every row of an insert carries the same 18 keys,** null where a kind has no value, because `bulk_insert` takes one key set (`bulk.py:87`).
- **Where each note is made:** the write builder's `_apply` and `_finish`, from `plan.pending` and `plan.staged` (`writes.py:525`, `:570`); `transfer_rows`, from each plan and its ledger (`topology.py:315`); `delete_rows`, `restore_rows` and `destroy_rows` (`trash.py:177`, `:536`, `:692`), a restore's parents among `restore_rows`'s; `chmod_rows` (`src/vfs/storage/backends/database/modes.py:60`); `mkedge_rows` and `rmedge_rows` (`src/vfs/storage/backends/database/edges.py:140`, `:214`); `accept_body`'s row.
- **`PreImage` gains `mime_type` and `executable`,** filled from the snapshot row it is already built from (`staging.py:466`). No statement is added.
- **`_existing_triples` also selects `weight`, `distance`, `provenance` and `context`** (`edges.py:468`), and answers them beside the row id, so `mkedge_rows` and `rmedge_rows` note the edge's before from the probe they already send. No statement is added.

Reason: `_mutate` is the one place a mutation commits on every engine, so one wrapper there gives every verb the same guarantee. The point and the confirm come first, so the confirm runs before the body takes the mount's lock row or any row lock, and a change refused by it sends no statement of its body; the rows come after the builder's last statement, so a refusal the builder reaches late costs no insert, and before the kept answer and the fence, which stay the transaction's last statements.

### 5. A storage is told the filing by a keyword, `filing`, and says it keeps the record by the trait `session_changes`

```python
# src/vfs/storage/session_changes.py
LIFE_POINT: Final = "vfs.session_life:"
CONFIRM_DEADLINE: Final = 0.1   # seconds: the one try of a confirm's read of the kernel store

class Filing(NamedTuple):
    life: str
    turn_number: int
    stands: Callable[[], Awaitable[ResultError | None]]   # the confirm: None while the session of this life is stored

ChangeWhat = Literal["made", "written", "moved", "deleted", "restored", "mode", "destroyed", "edge_made", "edge_changed", "edge_removed"]

def records_changes(storage: object) -> bool: ...
```

- **Each method of `DatabaseStorage` for an op of `MUTATING_OPS`** (`src/vfs/ops.py:71-86`) gains a keyword-only `filing: Filing | None = None`: `write`, `edit`, `delete`, `restore`, `destroy`, `accept_body`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy` and `chmod` (`backend.py:785` to `:1211`). `SupportsMutation` does not gain it, as it does not hold `request_key`.
- **The filing is one value.** The kernel builds it once a storage call (decision 7) and the storage reads nothing else of the session. `stands` is how the storage confirms without importing the kernel store: the kernel builds it, and the storage awaits it inside its transaction. `CONFIRM_DEADLINE` lives here, beside `Filing`, because the kernel reads it to build `stands` and decision 8 states what the storage holds while it runs.
- **The trait** `session_changes` joins `TraitKey`, with the one value `recorded` in `TRAIT_VALUES` (`protocol.py:108-145`). `declared_traits` declares it for every `DatabaseStorage` (`src/vfs/storage/backends/database/drivers.py:394-414`). `records_changes(storage)` is true for a storage that declares it, as `keeps_answers` is for `replay`.
- **The module** `src/vfs/storage/session_changes.py` sits in `vfs.storage`, on its rung (`tests/lint/test_code_shape.py:66-92`), beside `vfs.storage.request_keys`. It imports `vfs.result_errors` for `ResultError` (`src/vfs/result_errors.py:428`), which is on a lower rung, and no module above it, so a backend may import it.

Reason: the precedent is `request_key`. A storage that was not written for the record must not be handed a keyword it does not take, and must not be left to change files for a session with no record kept.

### 6. The kernel files a change under the label part 6 binds, and binds no scope of its own

- **The carrier is part 6's label.** The handle binds `SessionLabel(owner_id, id, turn_id, turn_number)` around each call it forwards (part 6's decisions 7 and 15), and the kernel reads it with `current_session(self)` in `_call_storage` (`base.py:3762`). The turn's number is `label.turn_number`, which is `NO_TURN`, 0, for a handle that started no turn (part 6's decision 8).
- **A verb run by a shell line the session called carries the line's label** (part 6's decision 15), so each changing verb of a line is filed under the line's turn.
- **A handle of one file system files nothing in another.** `current_session(kernel)` answers `None` to any kernel but the one the handle bound it for (`src/vfs/call_ids.py:161-167` at `5cb56242`).
- **The synchronous handle needs nothing more.** It runs the async handle's coroutine on the facade's loop (`src/vfs/sync_session.py:34-50`), so the label is bound inside the task that runs the verb.
- **In `_call_storage`,** for an op in `MUTATING_OPS` with a label current, the kernel asks decision 7's questions, then sets `kwargs["filing"] = Filing(life, label.turn_number, stands)`. Every call on a storage comes there, so no route is missed: a batch, a transfer across two mounts, and each verb of a line.
- **A call through no handle has no label,** and its storage is called exactly as today.
- **No second carrier is bound.** The life is read where it is used, once for each storage call, so nothing of it has to ride beside the label from one storage call to the next.

Reason: twelve verbs, their batches, and every verb a line runs would each need an argument threaded through the routes; the label already reaches every one of them with the owner id, the id and the turn's number, which are all this part takes from the handle. Two context variables bound in one wrapper from one handle could only disagree.

### 7. A change through a session is refused where the session is not stored, and where the storage keeps no record

Both are asked in `_call_storage`, before the storage is called, in this order.

- **A storage that does not declare the trait** answers `vfs.unsupported` at the mount, "the storage mounted here keeps no record of what a session changes, so a session cannot change anything there". A read through the session is served there as before.
- **A session that is not stored** answers `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session", which are part 2's words. The kernel reads `life_of(store, transaction, (label.owner_id, label.id))` in a `query` (`src/vfs/kernel_store/store.py:231`), with the store's retries, in place of `find`, once each time a forwarded changing call reaches a storage: once for nearly every call, and once for each mount a batch or a transfer reaches. `None` is the refusal, and the storage is not called. A life is what the change is filed under.
- **A kernel store that cannot be read** answers the store's own error, which is `vfs.unavailable`, and the storage is not called.
- **`stands`** is a coroutine the kernel builds with the life it read: it reads `life_of` for the same name again by `store.query_once(fn, deadline=Deadline.after(CONFIRM_DEADLINE))`, and answers `None` when the read returns that life; part 2's `vfs.not_found` when it returns `None` or another life; `vfs.unavailable`, retryable, "the kernel store did not answer the session's confirm in time; call again", when the deadline passes first; and the store's fact, `KernelStoreUnavailable.error`, when the store cannot be read. It is awaited by the storage inside the change's transaction (decision 4), and nowhere else.
- **`KernelStore.query_once(fn, *, deadline: Deadline) -> T`,** new in `src/vfs/kernel_store/store.py`, is one try of `query`'s transaction, with no retry. It is counted in flight and refused after a close as `query` is. Its try runs under `asyncio.timeout(deadline.remaining())`, which bounds a pool's checkout, a connect and the statement alike; on a store in a SQLite file it also caps the busy wait at half of what is left, by `BUSY_TIMEOUT_CAP`, as `_options` already does for a flush at close (`store.py:641-649`), since a try cut off there ends its statement before it returns (`attempts.py:1-40`). A try the deadline cuts off raises `KernelStoreUnavailable` with `ErrorKind.unavailable`, retryable. Reason for a method of the store: the one-try path is `_transact`'s already, for the close (`store.py:614-615`), and a caller outside the store must not reach a private method; reason for one try: a retry inside the change's transaction would hold the change for the store's whole ladder of waits, and the change's own caller can retry the whole call, which is what the error tells it.
- **Part 2's decision 8 asks each part to say which of its calls must store something.** Every changing verb through a handle must: its record is what this part exists for.
- **Part 5's guard** reads `find` in a `query` of its own before a guarded change (its decision 6), above the public verb. The two reads are not shared: the guard runs once a call before dispatch, and this read runs where the storage is called.

Reason: a handle outlives its session, by a removal or by a year, and a change it then made would be filed under a life no marker keeps. The read is one probe of `uq_vfs_sessions_owner_id` with no lock, so it waits on no writer, and it runs before the storage is called, outside every transaction of the mount, so its retries hold nothing of the mount. A store that has stopped answering is met here first, where a call waits on no lock, and only a call already past this read can meet it at the confirm. A session removed and made again under the name between the two reads is a new life, and the confirm refuses the change rather than file it under the old one.

### 8. A change takes its life's point and confirms its life before its body, in one try under `CONFIRM_DEADLINE`, and an ending takes the point whole at READ COMMITTED, so no change outlives its life's ending on SQLite or Postgres

Part 2 closes a session's row before its endings by life run, and `life_of` reads only a row whose `removed_at` is null. So a change that confirms after the close is refused, and the only change that could leave rows is one that confirmed before the close and commits after the ending's delete read the table. The point makes the ending wait for that change's commit, and the ending's delete, which takes its snapshot after the wait, reads the change's rows and removes them.

```python
# src/vfs/storage/backends/database/core.py
async def shared_point(self, connection: AsyncConnection, key: int) -> None: ...   # pg_advisory_xact_lock_shared on Postgres; nothing elsewhere
```

- **A change** takes the life's point shared, then confirms, then runs its body and writes its rows, as decision 4 orders them. The point is held to the change's commit.
- **An ending** takes the life's point whole with `serialization_point` as the first statement of each chunk's transaction, then deletes (decision 10). It waits for every change of that life that holds the point, and each of them has confirmed by then, so its rows are committed by the time the wait ends. A change that asks the point after the ending asked it waits for the chunk to commit, before its body and so holding no lock of its body, then confirms after the close, and is refused with no statement of its body sent.
- **The ending's chunk runs at READ COMMITTED, and never at the op pin.** At READ COMMITTED the delete takes its own snapshot when it starts, which is after the point's wait. At REPEATABLE READ, `op_isolation` on Postgres, the transaction's snapshot is taken by its first statement, the point's own, before the wait, and the delete does not see the rows a change committed while the ending waited. Run on Postgres 16, beside a change that had taken the point and confirmed and was running its body, with the ending's chunk asked while the body ran: at READ COMMITTED the ending waited, then removed the change's 3 rows and left none; at REPEATABLE READ it waited, then removed none and left 3 under a life whose marker would then be deleted. Decision 10 names the runner.
- **On SQLite the mount's writer is the point.** A change's transaction and an ending's chunk are each the file's one writer (`core.py:266-275`), so the ending runs wholly before or wholly after a change, and the change confirms while it holds the writer. `shared_point` sends nothing there.
- **Run on both engines.** On Postgres: a change that took the point shared and confirmed before its body made an ending that asked the point whole while the body ran wait, seen not granted in `pg_locks`; the ending then removed the 3 rows at READ COMMITTED, as above. A change that asked the point while an ending held it waited, then confirmed after the close, read no life, and rolled back before its body, leaving no row. A change of another life did not wait. A read of the life's page did not wait at any point. On SQLite: a change confirmed first inside its writer, then wrote 3 rows; an ending's writer waited while that change was not committed, then removed its rows and left none; a change whose writer began after the close confirmed no life and rolled back before its body, leaving no row; the confirm read through another connection of the same file, as the root's store is, did not wait on the change's writer. The control, the same change with no confirm after the ending, left 3 rows under a life no marker keeps on SQLite, and 1 on Postgres.
- **What it answers.** A change refused by its confirm answers part 2's `vfs.not_found`, and nothing of it is changed: no statement of its body ran. A confirm whose deadline passed answers `vfs.unavailable`, retryable, "the kernel store did not answer the session's confirm in time; call again", and a store that cannot be read at the confirm answers its own `vfs.unavailable`; in both nothing is changed.

What the confirm is held inside, on each engine, and for how long:

- **On Postgres, nothing another caller needs.** While the confirm runs, the change's transaction holds the life's point shared, which only an ending of that one life asks for; the keyed claim's row, when the call is keyed, which only the same key sent again waits for; and one connection of the mount's pool. It holds no lock row, no row lock of its body and no table lock, because its body has not begun. Run: a change that waited for its life's point while an ending held it whole, with the point asked before its body, left another caller's move free to take the mount's lock row at once; the same change with its body's lock row taken first, the order this decision replaces, made that move wait past half a second.
- **On SQLite, the mount's one writer.** The change's transaction began `BEGIN IMMEDIATE`, so the confirm runs inside the writer, and every writer of that file waits for it: another change, an ending's chunk, an index pass's write, and, where the kernel store is that same file, the store's own writers. The confirm cannot leave the writer on SQLite: a confirm sent before `BEGIN IMMEDIATE` could pass, the close and the whole ending could then run, and the change would take the writer and write under a dead life. So on SQLite the deadline is what bounds it.
- **No read waits on either engine.** The confirm and the page read take no lock; the inserts and the ending's deletes are row writes that a reader reads beside, under MVCC on Postgres and WAL on SQLite. Run: a read of the life's page did not wait while a change held the point or an ending waited for it, and the confirm read the same SQLite file beside the change's writer.
- **`CONFIRM_DEADLINE` is 0.1 seconds, one try.** Run through SQLAlchemy's async session, as the store sends it, among 100,000 sessions under a unique index: a healthy confirm took a median of 685 µs, 1,494 µs at the 99th percentile and at most 4,879 µs over 1,000 reads on aiosqlite, and 628 µs, 2,115 µs and at most 9,252 µs on asyncpg over the local socket. 100 ms is about ten times the slowest healthy read seen and a hundred and fifty times the median, so a healthy store is never refused for time. And it bounds the stall: at the reference deployment's peak of about 20 calls a second, about 5 are changes through a session; a store that stalls can then hold a SQLite mount's writer at most 5 × 0.1 = 0.5 seconds of each second, under the 5-second busy wait every other writer keeps (`dialects.py:476`), so no other writer is refused for its wait. A deadline of one second would hold the writer 5 seconds of each second, more than the writer has, and other writers would be refused. On Postgres the deadline bounds only the change's own wait, its life's point and its pool connection, about half a connection a second at the same rate. Run: a confirm under a 100 ms deadline, while another transaction held the store's sessions table, was cut off after 109 ms, and no statement of it was left waiting on the server half a second later.
- **Healthy, the hold costs almost nothing.** At 5 changes a second through sessions and about 0.7 ms a confirm, a SQLite mount's writer spends about 3.5 ms of each second on confirms, about a third of one percent; on Postgres the confirm holds nothing another caller waits for.
- **Through a 10,000-file batch,** one point and one confirm come before the batch's body. On Postgres they hold nothing another caller needs; on SQLite the confirm is one read, about 0.7 ms healthy and at most 100 ms, inside a writer the batch holds for its whole body anyway. The point is then held through the batch's body. Only an ending of the batch's own life waits for it, and that ending holds nothing while it waits, since the point is its chunk's first statement; so a removal of a session whose batch is running returns once the batch commits, and no other caller waits on it.
- **Under a heavier share of writes through sessions** (Cost), about 48 confirms a second at the peak hour: on Postgres a stalled store holds about five pool connections and no lock; on SQLite it could hold the writer 4.8 seconds of each second. SQLite serves local and demo use, where that share is not reached, and a store that stalls is met first by decision 7's read, outside every lock, which slows the calls that reach the confirm.

What is left, exactly:

- **On SQLite and Postgres, no row of a call in flight at a removal is left under a dead life.** One call can leave none.
- **On the generic floor,** `shared_point` and `serialization_point` send nothing, so a change and an ending may interleave. The confirm still refuses every change that begins after the close, so the window is a change that confirmed before the close and commits after an ending's delete: its body and its commit. What one call can leave there is the rows of one storage call: one row for each entry it changed on that mount, which is at most the entries of its batch, 10,000 for a batch of 10,000 files, and the entries beneath a copied directory. Nothing removes them; a life is never given again, so they are read by nothing and pass to no session. Reason: the floor is fit for testing only (AGENTS.md, "Production posture"), and it declares no point to wait on.
- **A database that is not mounted when a life is ended** keeps that life's rows. The ending reaches only the mounts of the file system's table at the time it runs. The rows are read by nothing, pass to no session, and are bounded by what sessions changed there before the database was unmounted. Nothing removes them; a mount names no list of lives it was not asked about, and a sweep would need to ask the kernel store for every life the table holds.
- **An ending that fails on one mount** answers that life as not ended, and part 2 keeps its marker for a later pass, which runs the ending again on every mount (part 2's decision 13). An ending is idempotent: a mount it already emptied answers in one probe of the index.
- **Two file systems with kernel stores of their own that mount one database** each write their sessions' rows under their own lives. A life is 128 random bits, so the two never share one: a session of one file system reads none of the other's rows, and a removal in one ends none of the other's. Each file system's endings run on the shared database under the same points, so each is exact for its own lives. A file system that stops mounting the database, or loses its kernel store, leaves its rows there, as the case above.

Reason: the point and the confirm close the window part 2's decision 14 names on both engines vfs serves, for one shared advisory lock and one indexed read of the store on each change through a session, and no read waits on either. The confirm comes before the body, and not after it as this part's first draft had it, because after the body it ran inside the mount's lock row and every row lock the body took, so a store that was slow stalled every serialized verb of every caller on the mount; before the body it holds nothing another caller needs on Postgres, and the one lock it cannot leave, SQLite's writer, it holds for one try under `CONFIRM_DEADLINE`. What the move costs is a point and a confirm for the few changes that come to write nothing, and a point held through the body, which only an ending of the same life waits for. The cases left need a database that is not mounted or an engine with no point, and none of them loses a change of a session that is in use or shows a row to a session that did not make it.

### 9. The read is one statement on the one index, newest first, with a keyset of two columns

```python
# src/vfs/storage/session_changes.py
class SessionChange(NamedTuple): ...   # the table's columns but life, in its order
class ChangeCursor(NamedTuple):
    turn_number: int
    id: int
class ChangePage(NamedTuple):
    rows: tuple[SessionChange, ...]
    cursor: ChangeCursor | None   # where the next page begins, or None at the end

CHANGES_PAGE: Final = 500
CHANGES_PAGE_MAX: Final = 5_000

# src/vfs/storage/protocol.py
@runtime_checkable
class SupportsSessionChanges(Protocol):
    async def session_changes(self, *, life: str, from_turn: int, after: ChangeCursor | None = None, limit: int = CHANGES_PAGE) -> ChangePage: ...
    async def end_session_changes(self, lives: Sequence[str]) -> frozenset[str]: ...   # decision 10
```

- **The statement** is `SELECT <the columns> FROM vfs_session_changes WHERE life = :l AND turn_number >= :n [AND (turn_number, id) < (:t, :i)] ORDER BY turn_number DESC, id DESC LIMIT :limit + 1`. The row past the limit is not returned; when it is there, `cursor` is the last returned row's turn number and `id`, and otherwise it is `None`.
- **The life is the caller's to read.** The kernel reads it with `life_of` for the session asked about, and a session that is not stored has no page. The record is never searched by a name.
- **The order** is by turn, newest first, and inside a turn by `id`, newest first. `id` is the order rows were written on this mount. One entry's changes also chain by `version_before` and `version_after`, so a reader can order them exactly even where two turns of a session ran at once.
- **The keyset is a row value,** `tuple_(turn_number, id) < tuple_(:t, :i)`, where the profile declares `tuple_in` (`dialects.py:423`, `:492`, `:541`), which SQLite and Postgres do. On the generic floor it is spelled out, `turn_number < :t OR (turn_number = :t AND id < :i)`.
- **It runs in the storage's read runner,** with no lock, like any read.
- **`limit` is 1 to `CHANGES_PAGE_MAX`** and `from_turn` is 0 or more; any other value raises `ValueError`. The kernel is the only caller of the two methods, neither is a routed verb, and part 10 owns the public call, its rights and its refusals.
- **The read is of one mount.** `id` orders one mount's rows. How a reader walks several mounts is part 10's.

Run, on a life of 200,000 rows in 2,000 turns among 1,210,000 rows on Postgres and 410,000 on SQLite. Postgres: the plan is `Index Scan Backward using ix_vfs_session_changes_life` with the life, the turn and the row value in its `Index Cond`; a page of 501 rows read 31 buffers, a later page 34, and the same page with the keyset spelled out read 61 and removed 500 rows by a filter; a life with no row read 3. SQLite: the plan is `SEARCH ... USING INDEX ix_vfs_session_changes_life (life=? AND turn_number>?)` with no temporary B-tree; a page took 7,535 steps of the virtual machine on the life of 200,000 rows and 7,522 on a life of 500; a later page took 10,667 with the row value and 5,590,681 with the keyset spelled out, which SQLite plans as two index searches and a sort; a life with no row took 22.

Reason for the order: an order by `id` alone was run and rejected. Its plan sorts on both engines, because the index cannot bound a turn and order by `id` at once, and a reader that wants the turns from N on would walk every older row of the life to learn there are no more.

### 10. The kernel appends one ending to part 2's `_endings_by_life`, which removes each life's rows from every mount that keeps the record, in chunks of 5,000

```python
END_CHUNK: Final = 5_000   # src/vfs/storage/session_changes.py

# src/vfs/base.py, a method of the kernel
async def _end_session_changes(self, lives: Sequence[str]) -> frozenset[str]: ...   # an EndingByLife of part 2
```

- **The kernel's constructor appends `self._end_session_changes` to `self._endings_by_life`** (part 2's decision 14). This part adds nothing to `_endings_by_name`, no discard before the close and no step of its own to a removal or to the destroy pass: nothing of it runs before the free. Part 2's decisions 12 and 13 give the order, for `fs.remove_session` and for the reclaim of `_end_sessions` alike: the close, the endings by name, the free, the marker's children, the endings by life, and the marker's delete.
- **`_end_session_changes(lives)`** calls `end_session_changes(lives)` on the storage of every mount in the file system's table that declares the trait, one mount after another, and answers the union of what they answer. A mount whose call raises `VFSError` answers every life it was handed. When every life handed is answered by some mount, it raises `VFSError` with the first failure's fact, as part 2's decision 14 asks of an ending that ended none. It raises nothing else, and a cancellation passes through.
- **A mount that refuses every ending is named, and loses nothing.** A mount whose stored format is not the build's answers every call `vfs.unavailable.schema` (`engine.py:651-659`), and a database that is gone answers its own `vfs.unavailable`; its ending answers every life it was handed, so part 2 keeps every marker of the file system, and every removal and every destroy pass runs those endings again, until the mount is repaired or unmounted. `_end_session_changes` logs one `WARNING` a call on the logger `vfs.base`, which `src/vfs/base.py` gains as `_log: Final = logging.getLogger(__name__)` as `src/vfs/authority.py:53` has it, for each mount whose ending failed, with the mount's path, the fact's code and the count of lives it answered, in the words "the record of what sessions changed could not be ended on the mount at <path> (<code>); <n> sessions keep their markers until it can". No life and no name is written: a life names a session's record, and the log is read by more people than the store. Reason: part 2's warning of decision 13 names rows left closing by an ending by name, and nothing names a marker kept by an ending by life; an operator who sees markers stand must be told which mount holds them.
- **`end_session_changes(lives)`** runs each life in turn. For one life it sends transactions through `_mutate` with `topology_execution_options(self._host.profile)`, as `_execute_leased` does (`backend.py:1774-1777`): a writer, at READ COMMITTED on Postgres, and never with `op_execution_options`, whose REPEATABLE READ takes the snapshot at the point's own statement, before its wait, so the delete would miss the rows a change committed while the ending waited (decision 8; run: 3 rows left). Each transaction is two statements: `serialization_point(connection, advisory_key(LIFE_POINT + life))`, then `DELETE FROM vfs_session_changes WHERE id IN (SELECT id FROM vfs_session_changes WHERE life = :l ORDER BY turn_number, id LIMIT :END_CHUNK)`. The loop stops after a chunk that removed fewer than `END_CHUNK` rows, read from the delete's `rowcount` where the dialect declares `supports_sane_rowcount`, as SQLite and Postgres do and as `claim` reads it (`serialized.py:159`); elsewhere the chunk's transaction sends a third statement after its delete, `SELECT 1 FROM vfs_session_changes WHERE life = :l LIMIT 1`, and the loop stops when it returns no row. It answers the lives whose transaction failed. A life with no row on the mount is one transaction of the two statements, which removes nothing.
- **Every life handed is ended on every mount, whether or not it holds a row there.** No read of which lives hold rows comes first. Reason: a change that has confirmed and not committed holds rows no read can see, and only the point makes the ending wait for them (decision 8).
- **A marker is never used to find rows by a name.** It has no name; it keeps the life, which part 2 hands to the ending.

Run: the inner read's `ORDER BY` matters on Postgres. Without it, the plan for the life of 200,000 rows was a sequential scan; with it, an index-only scan of `ix_vfs_session_changes_life` under the limit. An ending of a life with no row read 3 buffers. 200,000 rows were removed in 41 statements on both engines, and 100 lives of 500 rows in 100.

Reason: **Decided 2026-12-12** (the plan's ruling 12): `fs.remove_session` leaves nothing of the session when it returns; and part 2's decision 14: a row on a mount is ended after the free, from the marker. The chunk is the kernel store's `DESTROY_CHUNK` (`src/vfs/kernel_store/destroy.py:41`) and the slice of spec 2's part 4, so one chunk holds its row locks and the life's point for a commit of 5,000 rows at most. One point a transaction means no two holders wait on each other in a ring. The runner is named because the level is what makes the ending exact on Postgres, and the natural runner for an internal commit, `_execute_maintenance`, is at the op pin.

### 11. A session that expires has its record ended by part 2's reclaim, and this part adds no routine

An expired session is closed by the expiry of part 2's `_end_sessions`, freed, and reclaimed from its marker, where `_endings_by_life` runs this part's ending once a pass and before the marker is deleted (part 2's decision 13). This part reads no name, marks no row and registers no destroyer.

Reason: part 2's decision 14 ends what a session keeps on a mount from the marker, by its life, after the free. An ending by life needs nothing a name would give, and a routine of this part's own would run the same order twice.

### 12. A destroy of an entry removes none of this record

- `_purge` does not touch `vfs_session_changes` (`trash.py:1360`), at a trash path or in the retention pass.
- A row may therefore name an entry, or a version, that the mount no longer holds. The reader finds no entry and no version row for it. What a rewind answers for such a row is part 10's.
- A row is removed only by the ending of its life.

Reason: the row says what the session did. A reader that found no row could not tell a file the session never touched from a file it changed and that was since destroyed, and the first is silently wrong.

### 13. The schema format moves by one, and a mount of an older format is refused at first touch

`SCHEMA_FORMAT_VERSION` (`rows.py:143`) becomes the value `dev` holds when this lands, plus one. It is 36 at `63e83d8d` and 39 on spec 2's branch. A mount of another format answers `vfs.unavailable.schema`, "the database schema format is {found}; this build expects {expected}; re-provision the mount", from the check that is there (`engine.py:651-659`). No migration is written. Reason: the design is not released, and AGENTS.md's project stage leaves nothing to migrate.

### 14. Where the code lives

- `src/vfs/models/rows.py`: the table, its index, `VFSTables.session_changes`, the format number.
- `src/vfs/storage/session_changes.py`, new: `LIFE_POINT`, `CONFIRM_DEADLINE`, `Filing`, `ChangeWhat`, `SessionChange`, `ChangeCursor`, `ChangePage`, `CHANGES_PAGE`, `CHANGES_PAGE_MAX`, `END_CHUNK`, `records_changes`.
- `src/vfs/storage/protocol.py`: `SupportsSessionChanges`, the trait key and its value.
- `src/vfs/storage/backends/database/session_changes.py`, new: `NOTES_KEY`, `ChangeNote`, `notes_of`, `recorded`, and the statements of the read and of the ending.
- `src/vfs/storage/backends/database/core.py`: `shared_point`.
- `src/vfs/storage/backends/database/backend.py`: the keyword on twelve methods, the wrapper in the runners, `session_changes` and `end_session_changes`.
- `writes.py`, `staging.py`, `topology.py`, `trash.py`, `modes.py`, `edges.py`, `acceptance.py` of that package: the notes; in `edges.py`, the four columns `_existing_triples` adds. `serialized.py`: the docstring of `serialize`. `drivers.py`: the trait.
- `src/vfs/kernel_store/store.py`: `query_once`.
- `src/vfs/base.py`: the two questions, the filing and its `stands` in `_call_storage`; `_end_session_changes`, its warning and its place in `_endings_by_life`.

`src/vfs/session.py`, `src/vfs/session_records.py` and `src/vfs/call_ids.py` gain nothing from this part: the label is part 6's.

## Cost

- **Per file write with no session,** about 1,050,000 a day less the 37,500 below: no statement, no row, no point and no note. A builder asks `notes_of` once a call, which is one lookup in a dict.
- **Per changing call through a session,** about 37,500 a day, about 1.3 a second over the working day and about 5 at the peak hour, a quarter of AGENTS.md's 5 and 20. Before the storage: one read of the kernel store by `uq_vfs_sessions_owner_id` in a `query`, with no lock. Inside the change's transaction, before its body: one `pg_advisory_xact_lock_shared` on Postgres and one more read of the store, in one try; after its body, when it noted anything, one insert. No round trip is added for a commit. With part 5's guard, a guarded change reads the store three times, each one index probe with no lock.
- **The confirm holds no lock another caller needs on Postgres, and SQLite's writer for at most `CONFIRM_DEADLINE`.** It runs before the body, so on Postgres the change holds only its life's point shared, a keyed claim's row and a pool connection while it runs; on SQLite it holds the mount's writer. Healthy it took a median of about 0.7 ms over 1,000 reads on each engine, and at most 4.9 ms on SQLite and 9.3 ms on Postgres, which at 5 changes a second is about 3.5 ms of SQLite's writer a second; a store that stalls holds it at most 100 ms a change, 0.5 seconds a second at the peak, under the 5-second busy wait of the other writers. Decision 8 lists each lock and costs it.
- **Per batch of 10,000 files through a session:** a row binds 18 values, so `rows_per_statement` gives 32,700 // 18 = 1,816 rows a page and six pages. Run through `bulk_insert`: SQLite sent six `executemany` calls of one 18-bind statement of at most 1,816 rows; Postgres sent six binary `COPY` pages and no `INSERT`. Run as multi-row statements, the widest the `core` mode could send: six statements, the widest with 32,688 binds, under SQLAlchemy's 32,700, SQLite's 32,766 and asyncpg's 32,767. The notes are 10,000 tuples in memory beside a batch the builder already holds. A batch takes one point and sends one confirm, whatever its size, before its body. The nightly batches pass no session and pay nothing.
- **Rows standing.** At one entry a call, 37,500 rows a day; a session lives a year past its last use, so about 13,700,000 rows stand after a year. Run on Postgres: 221 bytes a row in the table and 138 in its two indexes, so about 4.9 GB, beside 100,000,000 derived rows and 3 to 7 TB of bodies. On SQLite a standing row took 219 bytes, table and index together. `context_before` changed none of these figures: it is null on every row but an extracted edge's.
- **Under a heavier share.** The figures above rest on 37,500 calls of one entry each. If a third of the day's million writes went through sessions, about 350,000 a day, the record costs about 700,000 store reads a day, two a change, about 48 confirms a second at the peak hour, and about 128,000,000 rows, about 46 GB on Postgres, after a year. A pipeline that sends its nightly batches through one session, as plan ruling 30 allows a job to, adds 1,000,000 rows a night under one life, which stand while the session is used, and each night's rows take 200 chunks of 5,000 to end when it is removed. Each is affordable at the reference deployment, and decision 8 costs the confirm at that rate. No count is capped. If a session's record must ever be bounded, the direction is a rewind horizon, a turn before which a session cannot be rewound and whose rows are ended, which is part 10's to rule.
- **Per lock.** The insert locks no row another caller needs and no table. The life's point is taken shared before the change's body and is held to its commit; only an ending of that one life waits for it, and the ending holds nothing while it waits. An ending holds the point whole and row locks on one life's rows for a commit of at most 5,000 rows; only a change of that life waits for it, before its body, holding nothing another caller needs, and that change is then refused, since its session was closed before any ending ran. Two lives whose keys meet in 64 bits make an ending wait for an unrelated change's commit at worst. A read never waits: run on Postgres, a read of a life's page did not wait while a change's rows were written and not committed, nor while the point was held either way; on SQLite a reader in WAL did not wait on a writer. On SQLite each chunk of an ending is one writer transaction, so another writer waits for one chunk at most.
- **The read,** a page a call of part 10, which a person asks for a few times a day: 501 rows in 31 to 34 buffers on Postgres and about 7,500 steps on SQLite, the same on a life of 500 rows and on one of 200,000.
- **An ending,** run by a removal, a few a day, and by the reclaim of the destroy pass, once a day: on each mount that keeps the record, one transaction of two statements for each life that holds no row there, and one for each 5,000 rows otherwise. At a steady state about 3,500 lives a day pass their lifetime, so the pass sends about 3,500 such transactions to each mount, each with no write when the life holds no row there.
- **Per index visit:** nothing. No index pass reads or writes this table.

## Left as it is

- **`vfs_versions`.** It gains no column here. Spec 2's part 5 adds its `call_id`.
- **A verb's answer.** `Rows[Change]` and `Rows[EdgeChange]` are as they are; the record is not read from them and adds nothing to them.
- **`_purge` and the retention phases** (`src/vfs/storage/backends/database/retention.py:60`). No phase is added: a row of this record does not expire by age, because a session may rewind to any turn it has.
- **A change with no session.** Its transaction is byte for byte today's.
- **A parent's version.** It is not recorded.
- **The rights history and the trash history of spec 2.** They record every caller's changes for an audit; this record is a session's own, for a rewind, and is removed with the session.
- **`SupportsMutation`.** It does not gain `filing`.
- **Part 2's order of a removal and of the destroy pass.** This part adds one ending to its list and no step.

## Tests

Each is written before the code and seen failing. The engine legs of `tests/conftest.py:251` run the storage tests on Postgres where `VFS_TEST_POSTGRES_URL` is set; the nodes named "Postgres leg" run there alone. Statements are counted by a listener on the engine, rows are read from the table, and a wait is seen in `pg_locks` or as SQLite's busy answer, never by a clock.

- `tests/models/test_rows.py::test_the_family_holds_the_session_changes_table_its_key_and_its_one_index`: the nineteen columns, `context_before` among them, their types and the index on `(life, turn_number, id)`, by name; no column names an owner or a session id. `::test_the_schema_format_is_36` (`tests/models/test_rows.py:249-251`) moves by one.
- `tests/storage/test_protocol.py::test_the_trait_session_changes_has_the_one_value_recorded`, `::test_a_database_storage_is_a_supports_session_changes`, and the traits drift test, which pins the declaration.
- `tests/storage/database/test_session_changes.py`, new, with a filing passed to the storage's methods and a `stands` the test controls:
  - `::test_a_first_write_is_one_made_row_at_version_one`, `::test_a_write_with_parents_records_each_directory_it_made`, `::test_a_write_at_a_path_a_delete_left_is_made_and_not_written`.
  - `::test_a_write_over_an_edit_and_an_append_are_each_written_with_the_version_type_and_bit_before`, `::test_the_version_row_at_or_below_version_before_holds_the_body_before`.
  - `::test_a_write_of_the_same_body_and_a_chmod_to_the_same_bit_record_nothing_after_one_confirm`: `stands` is awaited once and no row is written.
  - `::test_accept_body_records_the_body_it_replaced_as_written`: the row of a commit that goes through `_mutate` directly, with its version, type and bit before.
  - `::test_a_restore_with_parents_records_each_directory_it_made`: a `made` row for each parent and a `restored` row for the root.
  - `::test_a_move_records_its_root_with_the_path_before_and_nothing_beneath_it`, `::test_a_move_over_a_file_records_the_file_it_replaced_as_deleted`.
  - `::test_a_copy_records_every_entry_it_made`, `::test_a_copy_over_a_file_records_it_as_written`.
  - `::test_a_delete_and_a_restore_record_their_roots_alone`, `::test_a_destroy_at_a_trash_path_records_every_entry_it_removed`, `::test_the_retention_pass_records_nothing`.
  - `::test_a_chmod_records_each_file_whose_bit_changed_with_the_bit_before`, `::test_a_mkdir_records_the_directory_and_each_parent_it_made`.
  - `::test_an_edge_made_changed_and_removed_each_record_the_triple_and_the_measures_before`, `::test_an_rmedge_of_an_extracted_edge_records_its_context_and_provenance_before`: an extracted `links` edge written by the index pass, removed by `rmedge`, whose row holds its `context` and `extracted`; `::test_the_edge_probe_sends_no_more_statements_than_today`, statements counted for one `mkedge` and one `rmedge` with and without a filing.
  - `::test_every_row_names_the_life_and_the_turn_of_its_filing`.
  - `::test_no_filing_writes_no_row_and_sends_no_statement_to_the_table`: every verb, statements counted.
  - `::test_a_change_whose_confirm_answers_not_found_leaves_no_row_and_no_change_and_answers_not_found`, `::test_a_change_whose_confirm_answers_unavailable_leaves_no_row_and_no_change`.
  - `::test_a_change_that_fails_after_its_notes_leaves_no_row_and_no_change`: the body raises after the builder returned; the file and the table are as before.
  - `::test_an_attempt_that_is_retried_confirms_again_and_writes_its_rows_once`, `::test_a_keyed_call_sent_again_writes_no_second_row`.
  - `::test_the_point_and_the_confirm_come_before_the_body_and_the_rows_before_the_kept_answer_and_the_fence`: the order of the statements and of the await of one keyed move: the claim, the point, the await of `stands`, the lock row, the body, the rows, the kept answer, the fence.
  - `::test_a_change_refused_by_its_confirm_sends_no_statement_of_its_body`, statements counted.
  - `::test_ten_thousand_files_are_recorded_in_the_pages_the_budget_cuts_with_one_point_and_one_confirm`, marked `slow`: 10,000 rows, the insert's pages counted against `rows_per_statement`, on both engines.
  - `::test_a_page_is_newest_first_by_turn_and_then_by_id_and_the_cursor_takes_up_where_it_ended`, `::test_a_read_from_turn_n_holds_no_row_of_an_older_turn`, `::test_a_bad_limit_and_a_negative_turn_raise`.
  - `::test_a_read_returns_no_row_of_another_life`: the leak test, with two lives of one name, the old and the new.
  - `::test_the_read_is_one_statement_whatever_the_life_holds`: statements counted on a life of 500 rows and on one of 50,000.
  - `::test_an_ending_removes_each_life_in_chunks_and_leaves_every_other_life`, statements counted against `END_CHUNK`; `::test_an_ending_of_a_life_with_no_row_is_one_transaction_of_two_statements`; `::test_an_ending_answers_the_lives_whose_transaction_failed`; `::test_an_ending_chunk_runs_with_the_topology_options_and_never_the_op_pin`, the execution options of each chunk's connection read by a listener; `::test_an_ending_stops_on_the_rowcount_where_it_is_sane_and_on_a_probe_for_a_row_elsewhere`, statements counted with `supports_sane_rowcount` true and false.
  - `::test_a_destroyed_entry_keeps_its_rows_until_its_life_is_ended`.
  - SQLite: `::test_the_page_read_plans_no_temporary_b_tree`, read from `EXPLAIN QUERY PLAN`; `::test_an_ending_after_a_confirmed_change_removes_its_rows_and_a_change_after_the_ending_is_refused`, with the store's row closed between the two.
  - Postgres leg: `::test_the_page_read_walks_the_life_index_backward`, read from `EXPLAIN`; `::test_the_ending_reads_the_life_index_under_its_limit`, read from `EXPLAIN`; `::test_an_ending_waits_for_a_change_that_holds_the_lifes_point_and_then_removes_its_rows`, which calls `end_session_changes` on the storage itself while a change's body is held open after its confirm, so the level of the ending's runner is what it pins, and reads that no row of the life stands after the change commits; `::test_a_change_that_asks_the_point_while_an_ending_holds_it_waits_and_is_then_refused`; `::test_a_change_of_another_life_does_not_wait_on_an_ending`; `::test_a_change_waiting_for_its_lifes_point_holds_no_lock_row`, another caller's move taking the mount's lock row while the change waits; `::test_a_read_of_a_page_waits_on_no_change_and_no_ending`, each wait seen in `pg_locks`; `::test_ten_thousand_rows_go_by_copy_and_no_insert`.
- `tests/storage/database/test_dialects.py::test_the_generic_floor_spells_the_keyset_out_and_takes_no_point`: the statements compiled for the floor's profile.
- `tests/kernel_store/test_store.py::test_query_once_makes_one_try_and_raises_unavailable_when_its_deadline_passes`: a store whose read the test holds open, the tries counted, the error's kind and its retryable flag read; `::test_query_once_is_refused_after_a_close_as_query_is`.
- `tests/base/test_session_changes.py`, new:
  - `::test_each_changing_verb_through_a_handle_hands_its_storage_the_life_and_the_turn`, a walk over `MUTATING_OPS`; `::test_a_handle_with_no_turn_files_under_zero`.
  - `::test_a_verb_through_no_handle_hands_no_filing`, `::test_a_handle_of_one_file_system_files_nothing_in_another`.
  - `::test_a_line_through_a_handle_records_each_verb_it_runs_under_the_lines_turn`, `::test_a_copy_across_two_mounts_is_recorded_on_the_mount_it_wrote`.
  - `::test_a_change_through_a_handle_whose_session_was_removed_is_not_found_and_calls_no_storage`, statements counted on the mount; `::test_a_change_reads_the_life_once_for_each_storage_it_reaches`; `::test_a_read_through_such_a_handle_is_not_refused_by_this_part`.
  - `::test_a_session_removed_and_made_again_during_a_call_is_refused_at_the_confirm_and_leaves_nothing`.
  - `::test_a_storage_without_the_trait_refuses_a_change_through_a_handle_and_serves_a_read`.
  - `::test_a_store_that_cannot_be_read_refuses_the_change_and_calls_no_storage`.
  - `::test_a_confirm_that_outlives_its_deadline_refuses_the_change_after_one_try`: the store's read held open by the test past `CONFIRM_DEADLINE`, the tries counted, the change answered `vfs.unavailable` and retryable, and the file and the table as before.
  - `::test_a_mount_that_refuses_every_ending_keeps_every_marker_and_is_named_in_one_warning`: a mount of another format beside a mount that ends; the markers counted, the warning read from the log with no life in it.
  - `::test_remove_session_ends_the_record_on_every_mount_after_the_free_and_before_the_marker_is_deleted`: the order of the statements across the mounts and the store; `::test_a_mount_whose_ending_fails_is_answered_and_the_other_mounts_are_ended`; `::test_an_ending_that_fails_on_every_mount_raises`.
  - `::test_the_destroy_pass_ends_an_expired_sessions_record_from_its_marker`, with the store's clock set.
- `tests/test_sync.py::test_a_change_through_the_synchronous_handle_is_recorded`. `tests/test_params.py`: the keyword on the twelve methods. `tests/lint/test_code_shape.py`: `vfs.storage.session_changes` imports nothing above its rung.

No test reads a clock: statements, rows and lock states are counted.

## Scope

In: the files of decision 14, and their tests.

Out:

- **Everything that undoes a change:** the walk, the grouping by entry, the check that nobody else changed a file, what is answered for a destroyed entry, whether an edge is put back, the public call and its rights. Part 10.
- **What a rewind's own changes are filed as,** and any column that marks them. Part 10 adds what its walk needs.
- **The turn,** its id, its counter and the label. Part 6.
- **The stamps of what a session read.** Part 5.
- **A session's folder,** and its ending. Part 3.
- **The order of a removal and of the destroy pass.** Part 2.
- **A job a session started.** Whether its later changes carry a label is the jobs' spec's; this part files what reaches `_call_storage` with one.
- **A sweep of rows under a life no marker keeps,** on a database that was not mounted when its life was ended, or on the generic floor (decision 8). It would be a spec of its own: it needs a walk of every life a table holds against the kernel store.
- **A read of the record by entry or by call.** Spec 2's call log answers who changed a file.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md),** under "Rewind": a session's changes are recorded on the mount they were made on, in the same transaction, so a change and its record cannot part; a change is refused when the session is no longer stored, including when it was removed while the change ran.
- **[How jobs, sessions and turns fit together](../../documentation/explanation/how-jobs-sessions-and-turns-fit-together.md):** where each thing a session keeps lives, with this record on the mount, under the session's life.
- **[The storage reference](../../documentation/reference/python-api/storage.md):** the trait `session_changes`, the keyword `filing` on the twelve methods, and that a storage without the trait refuses a session's changes.
- **`documentation/maintainers/kernel-store.md`:** the one record of a session that is not in the store, why it is named by the session's life, that it is ended from the marker after the free at READ COMMITTED, the point and the confirm that keep a change in flight from outliving its ending, why the confirm comes before the body and what it holds on each engine, `query_once` and `CONFIRM_DEADLINE`, and the warning that names a mount that refuses every ending.
- **Docstrings.** The module docstring of `rows.py`, for the table; `DatabaseStorage`; `EngineCore.shared_point`; `fs.remove_session` and `fs.destroy`, that a session's record of changes is removed from every mount; `AsyncSession`, that its changes are recorded, are refused once the session is not stored, and are refused as retryable when the kernel store does not answer the confirm in time; `KernelStore.query_once`; `serialize`, that it is the body's first statement.

## Earlier decisions this reverses

- **The rewind's spec, decisions 1, 3 and 4:** a change row was a kernel record, in `vfs_session_changes` of the kernel store under a session's key, written after the change committed. Reversed by the plan's ruling 4. The table keeps its name and moves to the mount.
- **The rewind's spec, decision 2, in part:** its fact was named `Change`, which the tree has since given to another type; its kinds `revived` and `bumped` are dropped; it reported a `vid` before and after, where this part keeps the entry's id and its two versions.
- **The rewind's spec, decision 18, in part:** it kept no record of an edge. This part records one. Whether a rewind puts an edge back stays part 10's.
- **[Part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), decision 14, the first of its two cases left, in part:** "a change that read its life before the close and commits on a mount after the endings by life ran leaves its rows under a life no marker keeps". By decision 8 such a change leaves no row on SQLite or Postgres; it can leave rows only on the generic floor and on a database not mounted when the life is ended. Part 2's sentence already says decision 8 closes it on both engines and names the floor; the database not mounted is the case it does not name. Part 2 is a draft and is not built.
- **[Part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md), decision 15, in part:** this part "binds a scope of its own, `filing_scope`". It binds none, and reads the label. Part 6 is a draft and is not built.
- **This part's draft of the same day:** a row named its session by `owner_id` and `session_id`, and its index was on `(owner_id, session_id, turn_number, id)`; a handle bound a `FilingScope`; the ending was by name, before the mark, after a read of every mount; and a routine of this part read expired names and ended them before it marked them. Decisions 2, 6, 10 and 11, after part 2's amendment.
- **This part as first reviewed, at `fe7ecc92`:** the point and the confirm came after the body, as its last statements before the rows, so the confirm ran inside the mount's lock row and every row lock the body took, and a change that noted nothing took no point; the confirm was a `query` with the store's retries and no deadline; the ending's runner and level were not named; an edge's `context` was not kept, on the claim that `mkedge` and `rmedge` touch only authored edges; and `life_of` was changed here to take a `SessionScope`, which part 2 now does itself. Decisions 2 to 5, 7, 8 and 10, after [the review](reviews/2026-12-13-part-9-spec-review.md).

## Not checked

- **Parts 3, 5 and 6 were read where they meet this part,** not whole: part 3 at its decisions 4 and 18, part 5 at its decisions 6, 9, 15 and 16, part 6 at its decisions 7, 8, 15 and 16. Part 10 was not read.
- **Spec 2's code was read on its branch, not run.** That `current_session_id(kernel)` answers `None` to another kernel was read at `5cb56242` (`src/vfs/call_ids.py:161-167`); part 6's `current_session` is relied on to keep that.
- **No statement was run through the builders.** The probes ran the table's statements as text and through `bulk_insert`, ran the point and the confirm with a stand-in table for the store's `vfs_sessions` and a stand-in for the mount's lock row, timed a confirm through SQLAlchemy's async session and not through `KernelStore`, and ran the public verbs on `dev`; no note was collected and no `stands` was awaited by a storage, because nothing is built.
- **`shared_point` is not written.** That `pg_advisory_xact_lock_shared` and `pg_advisory_xact_lock` on one key behave as decision 8 says was run through `psycopg`, not through `EngineCore`.
- **The confirm's times were read on one machine,** with the store on aiosqlite in a local file and on asyncpg over a local socket. A store across a network adds its round trips; `CONFIRM_DEADLINE` leaves about ten times the slowest local read for them.
- **How long a store in a SQLite file takes to hand a cut-off try a pooled connection** was not read. `query_once` caps the busy wait and runs under `asyncio.timeout`, and a try cut off while it waits for a checkout is refused when it gets one (`attempts.py:1-40`); a store whose pool is exhausted could hold the confirm to the pool's timeout.
- **The version a replaced file's tombstone holds after a move with `replace=True`** was not read; the row keeps whatever the builder wrote.
- **Whether a move rewrites `mime_type`** was not read. `mime_before` is kept only for `written`.
- **The plans were read on Postgres 16 alone,** of the versions 15 to 19 the deployment names, and on SQLite 3.53.1. Advisory locks and their shared mode are in every version vfs serves.
- **The chance that two lives' advisory keys meet** was reasoned, from a 64-bit key, and not measured.
- **The generic floor's statements** were not run on any engine; no engine leg tests the floor.
- **A wire backend** that would carry `filing` to a far side does not exist in the tree.

## One line

Each entry a session changes gets one row in `vfs_session_changes` on its mount, written by the change's own transaction under the session's life and the turn, after the change has taken the life's point and confirmed its life before its body, in one try of at most 100 ms; it is read newest first through one index, and removed from every mount from the marker, after the session's name is freed, by an ending at READ COMMITTED that waits for every change of that life still in flight.
