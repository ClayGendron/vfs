# Every entry a session changes is recorded on the mount in the change's own transaction, with what it was before

A draft, written on 2026-12-13 against `dev` at `63e83d8d`, and reworked the same day against [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) as amended at `cfe2baa1`, which names a session on a mount by its `life`. It is not reviewed, and nothing is built. It is part 9 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the rewind's spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), decisions 1 to 4, under the plan's rulings 1, 4, 12, 14 and 30. Its statements were run on SQLite and on Postgres 16 by [this probe](probes/part_9_what_the_change_record_statements_do_on_each_engine.py), which printed [this page](probes/part_9_what_the_change_record_statements_do_on_each_engine_output.md), and what each changing verb does to an entry on `dev` was run by [a second probe](probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev.py), which printed [this page](probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev_output.md). It rests on part 2, on the turn and the label of [part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md), and on the call id that spec 2's part 5 adds to a version's row. Part 10 reads what this part writes, and owns everything that undoes a change.

## The outcome wanted

- Every change made through a session leaves, on the mount it changed, one row for each entry it changed. The row says which session, by the session's life, which turn, what was done, and what the entry was before.
- The row is written in the transaction that makes the change. A change that commits has its rows, and a change that does not commit has none. No change of a session is missing from its record, whatever fails after it.
- A change made through no session writes no row and sends no statement for this record.
- A batch of 10,000 files through a session writes its 10,000 rows in six bounded pages.
- One indexed read answers "every entry this session changed in turns numbered N and later, newest first", a page at a time, at a cost that follows the page and not the session.
- When a session is removed, or expires, its record is removed from every mount after its name is freed and before its marker is deleted. A change in flight at that moment either commits before the ending reaches its mount, and is removed by it, or is refused and leaves nothing.

How it is seen: after `session.write(path="/w/a.md", content="two\n")` over a file at version 1, in turn 3, the mount's `vfs_session_changes` holds one new row with the session's life as the store holds it, `turn_number` 3, `what` `written`, the entry's id, `version_before` 1 and `version_after` 2; the same write through `fs.write` leaves no row; a write whose transaction fails leaves neither the file changed nor a row; and after `fs.remove_session(owner, id)` returns `True` the table holds no row of that life.

## Builds on

- **A session's row, its life and its removal, specified in [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) as amended at `cfe2baa1`, and not built.** Relied on: its decision 3, an owner id is a principal's id, `audience:` and a number, or `system`, of at most 255 characters; its decision 4, `vfs_sessions.life` is 26 lower-case characters from 128 random bits, made with the row and kept on the marker, in no index; its decision 8, `life_of(store, transaction, ref) -> str | None` is "the same read with no lock, `SELECT life FROM vfs_sessions WHERE owner_id = :o AND id = :id AND removed_at IS NULL`, safe inside a `query`", "a handle holds no life", "part 9 files a change under what this read returns", and a later part "refuses a call that must store something with `vfs.not_found`, 'the session is not stored: it was removed or it expired; make it again with fs.session'"; its decision 12, a removal closes the row, runs the endings by name, frees the name, reclaims the marker's children, runs each function of `_endings_by_life` with the marker's life, and deletes the marker; its decision 13, the destroy pass's `_end_sessions` closes what expired and reclaims every marker in the same order, and "each life is ended once a pass, and always before its marker is deleted"; its decision 14, `EndingByLife = Callable[[Sequence[str]], Awaitable[frozenset[str]]]`, which "answers the lives not ended" and "raises `VFSError` only when it could end none of what it was handed", and "what is a row on a mount is written under the session's life, and is ended after the free, from the marker. It is never written under the session's name or its key." This part changes one thing of part 2: `life_of` takes the name, a `SessionScope`, in place of a `SessionRef`, because the kernel holds part 6's label and no ref where it reads the life (decision 7); its statement reads `ref.owner_id` and `ref.id` alone, so every caller part 2 names passes `ref.scope`. This part is built after part 2.
- **The turn and the label, specified in [part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md) and not built.** Relied on: its decision 7, a call takes the handle's turn when the call begins, read once into the label; its decision 8, `NO_TURN: Final = 0`, the number of a handle that started no turn; its decision 15, `src/vfs/call_ids.py` gains `SessionLabel`, a `NamedTuple` of `owner_id`, `id`, `turn_id` and `turn_number`, `session_scope` takes a `SessionLabel`, `current_session(kernel)` returns it, the handle binds it around each call it forwards, and "a verb run by a line carries its line's label". Its decision 15 also says this part "binds a scope of its own, `filing_scope`"; this part binds none (decision 6), and that sentence of part 6 is superseded. This part is built after part 6.
- **The call id on a version's row, specified in spec 2's part 5 and built on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`, which is not on `dev`.** The spec text was read at `1b4c1a87` and the code at `5cb56242`. Relied on: its decision 10, a call has an id that is a ULID, read by `current_call_id()` of `src/vfs/call_ids.py`; its decision 11, the session is bound for one kernel, `session_scope(session_id, *, kernel)` and `current_session_id(kernel)`, which answers `None` to any other kernel (`src/vfs/call_ids.py:152-167` at `5cb56242`), and which part 6 turns into the label; its decision 12, `vfs_versions` gains a nullable `call_id ULIDKey` that the storage reads once where it reads the change's time, and null means no call. This part's row carries the same `call_id`. This part is built after that part lands on `dev` (the plan's order).
- **A session's folder and a session's stamps, specified in [part 3](part-3-a-sessions-folder-under-tmp-is-reached-only-through-that-session-is-in-no-index-and-ends-with-its-session.md) and [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md), not built.** Nothing of them is relied on. Read for agreement: part 3's decision 4 carries the folder on the authority as a right and names no record; its decision 18 answers a keyed resend only inside its session. Part 5's decision 6 reads `find` in a `query` before a change through a guarded handle; its decision 15 refuses nothing for a session that is not stored and leaves that refusal to the part that must store something, which is this one.
- **One runner for every mutation, built.** Every changing method of `DatabaseStorage` hands its body to `_mutate`, which opens one transaction, runs the body, and commits when the result succeeded (`src/vfs/storage/backends/database/backend.py:1870`). A body is wrapped `fenced(self._replays.kept(fn, keyed), self._host)` by its runner (`backend.py:1759`, `:1779`, `:1861`), so the kept answer and the fence are the transaction's last statements. A refusal is built `refused(op, error, answer=answer)` (`backend.py:1899`).
- **Every storage in the tree is that class, built.** `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage`, which is a `SQLiteStorage` (`src/vfs/storage/backends/sqlite.py`, `postgres.py`, `memory.py`). An unknown dialect is the same class on the generic floor.
- **A writer's serialization point, built.** `EngineCore.serialization_point(connection, key)` takes `pg_advisory_xact_lock` on Postgres, held until the transaction ends, and sends nothing on SQLite, whose writer began with `BEGIN IMMEDIATE` (`src/vfs/storage/backends/database/core.py:266-275`). `advisory_key(text)` makes a signed 64-bit key from a text (`src/vfs/storage/backends/database/engine.py:146`).
- **Facts kept for one attempt on its SQLAlchemy session, built.** `session.info[ATTEMPT_KEY]` (`src/vfs/storage/backends/database/authorized.py:82`, `:162`) and `session.info[_CLAIM_KEY]` (`replays.py:106`). Each retry opens a new session, so what one attempt kept is gone with it.
- **A bulk insert paged under the live parameter budget, built.** `bulk_insert(session, table, rows)` (`src/vfs/storage/backends/database/bulk.py:87`), `rows_per_statement` (`dialects.py:729`), `membership_budget` (`dialects.py:686`), `chunked` (`dialects.py:722`).
- **A keyword only some storages take, gated by a trait, built.** `request_key` is not in `SupportsMutation` (`src/vfs/storage/protocol.py:312`); a storage that declares the trait `replay` as `keyed` takes it, and the kernel refuses a keyed call at any other storage with `vfs.unsupported` (`src/vfs/mounts.py:723`, `src/vfs/storage/request_keys.py:50`).
- **The format refusal, built.** A mount whose stored format is not the build's is refused at first touch with `vfs.unavailable.schema` (`src/vfs/storage/backends/database/engine.py:651-659`).

## Terms

- **Record.** The rows of `vfs_session_changes` on a mount: what sessions changed there.
- **Name.** A session's owner id and its id together, as in part 2.
- **Life.** Part 2's `life` of a session's row: 26 characters that name one life of a name and are never given to another. The record names a session by its life alone.
- **Filing.** What a change is recorded under: the session's life, the turn's number, and the confirm.
- **Confirm.** The read of `life_of` that a change makes inside its own transaction, under the life's point, before it writes its rows. It passes when the read returns the life the change is filed under.
- **Life's point.** On Postgres, the advisory lock keyed `advisory_key("vfs.session_life:" + life)`. A change takes it shared for its confirm, and an ending takes it whole. On SQLite the mount's one writer is the point.
- **Note.** One entry a builder changed in one attempt, with what it was before, kept in memory until the attempt writes its rows.
- **Root.** The entry a move, a delete, a restore or a destroy names. The entries beneath it are its descendants.
- **Before.** What a row records of the entry as it stood when the change began: its version, and where the change alters them, its path, its type, its executable bit or an edge's measures.
- **Ending.** The removal of every row of one life from a mount.

## What the code does today

- **Nothing on a mount names a session or a turn.** `vfs_versions` holds `actor`, `provenance`, `source_identity`, `grant_revision` and `created_at` (`src/vfs/models/rows.py:558-587`), and no table of a mount holds a session's id. A handle has three slots and forwards each verb to the file system with its authority (`src/vfs/session.py:66`).
- **A storage is told nothing of a session.** `_call_storage` hands a storage the op, the caller and the verb's own arguments (`src/vfs/base.py:3762`).
- **Six kinds of change keep no version row.** "Every file created, copied or replaced" gets a version row, and "metadata-only updates, moves, `chmod`, deletes, restores and unchanged writes" get none (`src/vfs/storage/backends/database/versions.py:1-30`). Run: a first write, a write over, an edit and an append each added one version row. A `chmod` and a move added none and each moved the entry's version by one. A delete and then a restore added none and took a file from version 1 to version 3.
- **A directory has an entry version and no version row.** Run: `versions` of a directory answers `vfs.wrong_kind`; a directory made is at version 1; it moves by one each time a child is made, moved in, moved out or deleted, and when it is itself moved, deleted or restored. `chmod` of a directory answers `vfs.wrong_kind`.
- **An edge has neither.** `vfs_edges` holds `source_id`, `target_id`, `edge_type`, `weight`, `distance`, `provenance` and `context` (`rows.py:643-672`). Run: a `mkedge` and an `rmedge` left the versions of both files as they were; the same `mkedge` sent again answered `updated`.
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

- **The key** is `id`, an identity the engine gives, with `sqlite_autoincrement=True` as `vfs_edges` has (`rows.py:643-672`). It is a counter and never a clock.
- **The one index** is `ix_vfs_session_changes_life (life, turn_number, id)`. It serves the read of decision 9 and the ending of decision 10.
- **No foreign key,** as no table of the mount has one. A row may name an entry or a version that was since destroyed (decision 12).
- **The table joins `VFSTables`** as `session_changes` (`rows.py:325-354`) and is built by `build_vfs_tables`.
- **The session is written by its life, and by nothing else.** No owner id, no session id and no key is written. Reason: part 2's decision 14. A key is unique in one kernel store, and one database may be mounted by two file systems; a name passes to the next session made under it; a life does neither, so a row that outlives its session is read by nothing and passes to no later session. `life` is a `BytewiseString`, which pins `COLLATE "C"` on Postgres (`rows.py:175`), so the index compares bytes on both engines.
- **Paths are stored as the storage holds them,** relative to the mount's root, as `vfs_entries.path` is.

One table was weighed against two, the layout spec 2's part 4 gives the trash history: the life, the turn and the call written once a change, and a short row an entry. Run on Postgres with the row named by its life: a batch of 10,000 rows took 222 bytes a row in the table and 94 in its indexes, against 174 and 58 in the split layout; a change of one entry, the common case, took 327 bytes with its indexes in the one table and 427 as a head and an entry in the split layout; a standing row among 1,210,000 took 221 and 138. One table is taken. Reason: almost every change through a session is one entry, where the one table is now the smaller as well as one row in one statement, while the split layout writes two rows in two statements and the second waits for the first's identity; the read of decision 9 is one range of one index with a keyset of two columns, where the split layout's read is a join that sorts each change's entries, 10,000 of them for one batch; and the 84 bytes the split layout saves are on batches, which sessions rarely send. The row named by its life is 52 bytes narrower in the table and 58 narrower in the index than the row named by an owner id and an id of 36 characters each; that does not change the choice, and moves the one-entry case from a draw to the one table's side.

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
| `edge_changed` | an edge `mkedge` found and wrote over | null | null | the same, and the three measures before |
| `edge_removed` | an edge `rmedge` removed | null | null | the same, and the three measures before |

- **What it was before, for a body,** is not copied into the row. The version row at `(entry_id, n)`, with `n` the greatest `version_number` at or below `version_before`, holds the body the entry had: a replace completes that row in place with the replaced body (`versions.py:1-30`). Reason: a body is megabytes, and the mount already keeps it once.
- **An entry with no version row is recorded by its entry version.** A directory made, moved, deleted or restored has a row like a file's, with its `entry_id` and its versions. Reason: a directory has an entry version though it has no version row, and the row needs nothing else.
- **An edge is recorded by its triple and its measures.** `entry_id` is the source, `target_id` the target, `edge_type` the type, and `path` and `kind` are the source's. `context` is not kept: it is null on every authored edge (`rows.py:643-672`), and `mkedge` and `rmedge` write no other kind. Reason: an edge has no version, so its before is its measures, and `rmedge` leaves nothing else to read them from.
- **An entry beneath a moved, deleted or restored root has no row.** Its version does not change, its path follows from the root's, and the root's row is enough to undo the change. A delete of a directory of 10,000 files writes one row.
- **Nothing is written** for a write that leaves the body as it was, a `chmod` to the bit a file already has, a row the write builder adopted and answers `unchanged` (`src/vfs/storage/backends/database/writes.py:560`), or the version a parent directory gains when a child beneath it is made, moved or deleted. Reason for the last: it follows from the child's row, and a directory that many sessions write beneath would gain a row a write.
- **The retention pass at a trash's head writes nothing,** whoever runs it. It destroys what expired, in many transactions, and is no change of the session that asked for it.
- **A grant, a revoke, a posture and a membership write nothing here.** Spec 2's rights history names their call.
- **The source's `revived` and `bumped` are dropped.** A deleted row holds no path, so nothing is revived, and a parent's version is not recorded.

Reason for the rule: the entries whose version a change set or ended are exactly the entries a rewind must put back or check, and the builders already hold each of them.

### 4. A builder notes each entry it changed, and the attempt confirms its life and writes its notes as its last rows before the kept answer and the fence

```python
# src/vfs/storage/backends/database/session_changes.py
NOTES_KEY: Final = "vfs_session_changes"

class ChangeNote(NamedTuple):   # the fourteen columns from `what` to `provenance_before`, each null by default but `what`, `kind`, `entry_id` and `path`
    ...

def notes_of(session: AsyncSession) -> list[ChangeNote] | None: ...
def recorded(fn: Body[A], filing: Filing | None, *, op: str, answer: type[A], host: EngineHost) -> Body[A]: ...
```

- **`recorded(fn, filing, ...)`** returns `fn` itself when `filing` is `None`. Otherwise it returns a body that puts an empty list in `session.info[NOTES_KEY]` and awaits `fn`. When the result succeeded and the list is not empty, it then, in this order: takes the life's point shared, `host.shared_point(connection, advisory_key(LIFE_POINT + filing.life))` (decision 8); awaits `filing.stands()`, the confirm; when the confirm answers an error, returns `refused(op, error, answer=answer)`, so `_mutate` commits nothing and the change and its notes roll back together; otherwise makes one row for each note with `filing.life`, `filing.turn_number` and `current_call_id()`, and hands them to `bulk_insert(session, host.tables.session_changes, rows)`.
- **A change that noted nothing takes no point and sends no confirm.** A write of the body a file already held, a `chmod` to the bit it had, and a refusal cost nothing here.
- **A builder asks `notes_of(session)` once** and appends a note for each entry of decision 3 when the answer is a list. With no filing the answer is `None` and nothing is built.
- **`recorded` is the innermost wrapper of every changing verb's body.** The three runners that build one take the filing and wrap `fenced(self._replays.kept(recorded(fn, filing, op=op, answer=answer, host=self._host), keyed), self._host)`: `_execute_file_write`, `_execute_transfer` and `_execute_topology` (`backend.py:1759`, `:1779`, `:1861`). The commit of `accept_body` hands `_mutate` `recorded(fn, filing, ...)` (`backend.py:1099`). The retention pass's slices pass no filing (`backend.py:1075`).
- **The notes are of one attempt.** A retry opens a new session, whose `info` is empty, so a failed attempt's notes are dropped with its transaction, and the retry confirms again.
- **A keyed call sent again through the same session writes nothing.** It answers from the kept answer before its body runs (`backend.py:1870`); the first sending wrote the rows in the transaction that kept the answer. Sent through another session it is another call, by part 3's decision 18: its body runs and what it changes is filed under that session's life.
- **Every row of an insert carries the same 17 keys,** null where a kind has no value, because `bulk_insert` takes one key set (`bulk.py:87`).
- **Where each note is made:** the write builder's `_apply` and `_finish`, from `plan.pending` and `plan.staged` (`writes.py:525`, `:570`); `transfer_rows`, from each plan and its ledger (`topology.py:315`); `delete_rows`, `restore_rows` and `destroy_rows` (`trash.py:177`, `:536`, `:692`); `chmod_rows` (`src/vfs/storage/backends/database/modes.py:60`); `mkedge_rows` and `rmedge_rows` (`src/vfs/storage/backends/database/edges.py:140`, `:214`); `accept_body`'s row.
- **`PreImage` gains `mime_type` and `executable`,** filled from the snapshot row it is already built from (`staging.py:466`). No statement is added.

Reason: `_mutate` is the one place a mutation commits on every engine, so one wrapper there gives every verb the same guarantee. The rows, the point and the confirm come after the builder's last statement, so a refusal the builder reaches late costs no insert and holds no point, and before the kept answer and the fence, which stay the transaction's last statements.

### 5. A storage is told the filing by a keyword, `filing`, and says it keeps the record by the trait `session_changes`

```python
# src/vfs/storage/session_changes.py
LIFE_POINT: Final = "vfs.session_life:"

class Filing(NamedTuple):
    life: str
    turn_number: int
    stands: Callable[[], Awaitable[ResultError | None]]   # the confirm: None while the session of this life is stored

ChangeWhat = Literal["made", "written", "moved", "deleted", "restored", "mode", "destroyed", "edge_made", "edge_changed", "edge_removed"]

def records_changes(storage: object) -> bool: ...
```

- **Each method of `DatabaseStorage` for an op of `MUTATING_OPS`** (`src/vfs/ops.py:71-86`) gains a keyword-only `filing: Filing | None = None`: `write`, `edit`, `delete`, `restore`, `destroy`, `accept_body`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy` and `chmod` (`backend.py:785` to `:1211`). `SupportsMutation` does not gain it, as it does not hold `request_key`.
- **The filing is one value.** The kernel builds it once a storage call (decision 7) and the storage reads nothing else of the session. `stands` is how the storage confirms without importing the kernel store: the kernel builds it, and the storage awaits it inside its transaction.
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
- **A session that is not stored** answers `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session", which are part 2's words. The kernel reads `life_of(store, transaction, (label.owner_id, label.id))` in a `query` (`src/vfs/kernel_store/store.py:231`), in place of `find`, once each time a forwarded changing call reaches a storage: once for nearly every call, and once for each mount a batch or a transfer reaches. `None` is the refusal, and the storage is not called. A life is what the change is filed under.
- **A kernel store that cannot be read** answers the store's own error, which is `vfs.unavailable`, and the storage is not called.
- **`stands`** is a coroutine the kernel builds with the life it read: it reads `life_of` for the same name again in a `query` of its own, and answers `None` when the read returns that life; part 2's `vfs.not_found` when it returns `None` or another life; and the store's fact, `KernelStoreUnavailable.error`, when the store cannot be read. It is awaited by the storage inside the change's transaction (decision 4), and nowhere else.
- **Part 2's decision 8 asks each part to say which of its calls must store something.** Every changing verb through a handle must: its record is what this part exists for.
- **Part 5's guard** reads `find` in a `query` of its own before a guarded change (its decision 6), above the public verb. The two reads are not shared: the guard runs once a call before dispatch, and this read runs where the storage is called.

Reason: a handle outlives its session, by a removal or by a year, and a change it then made would be filed under a life no marker keeps. The read is one probe of `uq_vfs_sessions_owner_id` with no lock, so it waits on no writer. A session removed and made again under the name between the two reads is a new life, and the confirm refuses the change rather than file it under the old one.

### 8. A change confirms its life under the life's point, and an ending takes the point whole, so no change outlives its life's ending on SQLite or Postgres

Part 2 closes a session's row before its endings by life run, and `life_of` reads only a row whose `removed_at` is null. So a change that confirms after the close is refused, and the only change that could leave rows is one that confirmed before the close and commits after the ending's delete read the table. The point makes the ending wait for that change's commit, so its delete reads the change's rows and removes them.

```python
# src/vfs/storage/backends/database/core.py
async def shared_point(self, connection: AsyncConnection, key: int) -> None: ...   # pg_advisory_xact_lock_shared on Postgres; nothing elsewhere
```

- **A change** takes the life's point shared, then confirms, then writes its rows, as decision 4 orders them. The point is held to the change's commit.
- **An ending** takes the life's point whole with `serialization_point` as the first statement of each chunk's transaction, then deletes (decision 10). It waits for every change of that life that holds the point, and each of them has confirmed by then, so its rows are committed and the chunk's statement, which reads after the wait, deletes them. A change that asks the point after the ending took it waits for the chunk to commit, then confirms after the close, and is refused.
- **On SQLite the mount's writer is the point.** A change's transaction and an ending's chunk are each the file's one writer (`core.py:266-275`), so the ending runs wholly before or wholly after a change, and the change confirms while it holds the writer. `shared_point` sends nothing there.
- **Run on both engines.** On Postgres: a change that held the point shared and had confirmed made an ending that asked it whole wait, seen not granted in `pg_locks`; once the change committed, the ending removed its 3 rows and none stood. A change that asked the point while an ending held it waited, then confirmed after the close, read no life, rolled back, and left no row. A change of another life did not wait. A read of the life's page did not wait at any point. On SQLite: an ending's writer waited while a change that had confirmed was not committed, then removed its rows; a change whose writer began after the close confirmed no life, rolled back and left no row; the confirm read through another connection of the same file, as the root's store is, did not wait on the change's writer. The control, the same change with no confirm after the ending, left 3 rows under a life no marker keeps on SQLite, and 1 on Postgres.
- **What it answers.** A change refused by its confirm answers part 2's `vfs.not_found`, and nothing of it is changed. A store that cannot be read at the confirm answers `vfs.unavailable`, and nothing is changed. Its body's work is lost; the session was removed while the call ran.

What is left, exactly:

- **On SQLite and Postgres, no row of a call in flight at a removal is left under a dead life.** One call can leave none.
- **On the generic floor,** `shared_point` and `serialization_point` send nothing, so a change and an ending may interleave. The confirm still narrows the window to the time between a change's confirm and its commit. What one call can leave there is the rows of one storage call: one row for each entry it changed on that mount, which is at most the entries of its batch, 10,000 for a batch of 10,000 files, and the entries beneath a copied directory. Nothing removes them; a life is never given again, so they are read by nothing and pass to no session. Reason: the floor is fit for testing only (AGENTS.md, "Production posture"), and it declares no point to wait on.
- **A database that is not mounted when a life is ended** keeps that life's rows. The ending reaches only the mounts of the file system's table at the time it runs. The rows are read by nothing, pass to no session, and are bounded by what sessions changed there before the database was unmounted. Nothing removes them; a mount names no list of lives it was not asked about, and a sweep would need to ask the kernel store for every life the table holds.
- **An ending that fails on one mount** answers that life as not ended, and part 2 keeps its marker for a later pass, which runs the ending again on every mount (part 2's decision 13). An ending is idempotent: a mount it already emptied answers in one probe of the index.
- **Two file systems with kernel stores of their own that mount one database** each write their sessions' rows under their own lives. A life is 128 random bits, so the two never share one: a session of one file system reads none of the other's rows, and a removal in one ends none of the other's. Each file system's endings run on the shared database under the same points, so each is exact for its own lives. A file system that stops mounting the database, or loses its kernel store, leaves its rows there, as the case above.

Reason: the point and the confirm close the window part 2's decision 14 names on both engines vfs serves, for one shared advisory lock and one indexed read of the store on each change through a session, and no read waits on either. The cases left need a database that is not mounted or an engine with no point, and none of them loses a change of a session that is in use or shows a row to a session that did not make it.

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
- **`end_session_changes(lives)`** runs each life in turn. For one life it sends transactions through `_mutate` until one removes fewer than `END_CHUNK` rows, each of two statements: `serialization_point(connection, advisory_key(LIFE_POINT + life))`, then `DELETE FROM vfs_session_changes WHERE id IN (SELECT id FROM vfs_session_changes WHERE life = :l ORDER BY turn_number, id LIMIT :END_CHUNK)`. It answers the lives whose transaction failed. A life with no row on the mount is one transaction of the two statements, which removes nothing.
- **Every life handed is ended on every mount, whether or not it holds a row there.** No read of which lives hold rows comes first. Reason: a change that has confirmed and not committed holds rows no read can see, and only the point makes the ending wait for them (decision 8).
- **A marker is never used to find rows by a name.** It has no name; it keeps the life, which part 2 hands to the ending.

Run: the inner read's `ORDER BY` matters on Postgres. Without it, the plan for the life of 200,000 rows was a sequential scan; with it, an index-only scan of `ix_vfs_session_changes_life` under the limit. An ending of a life with no row read 3 buffers. 200,000 rows were removed in 41 statements on both engines, and 100 lives of 500 rows in 100.

Reason: **Decided 2026-12-12** (the plan's ruling 12): `fs.remove_session` leaves nothing of the session when it returns; and part 2's decision 14: a row on a mount is ended after the free, from the marker. The chunk is the kernel store's `DESTROY_CHUNK` (`src/vfs/kernel_store/destroy.py:41`) and the slice of spec 2's part 4, so one chunk holds its row locks and the life's point for a commit of 5,000 rows at most. One point a transaction means no two holders wait on each other in a ring.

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
- `src/vfs/storage/session_changes.py`, new: `LIFE_POINT`, `Filing`, `ChangeWhat`, `SessionChange`, `ChangeCursor`, `ChangePage`, `CHANGES_PAGE`, `CHANGES_PAGE_MAX`, `END_CHUNK`, `records_changes`.
- `src/vfs/storage/protocol.py`: `SupportsSessionChanges`, the trait key and its value.
- `src/vfs/storage/backends/database/session_changes.py`, new: `NOTES_KEY`, `ChangeNote`, `notes_of`, `recorded`, and the statements of the read and of the ending.
- `src/vfs/storage/backends/database/core.py`: `shared_point`.
- `src/vfs/storage/backends/database/backend.py`: the keyword on twelve methods, the wrapper in the runners, `session_changes` and `end_session_changes`.
- `writes.py`, `staging.py`, `topology.py`, `trash.py`, `modes.py`, `edges.py`, `acceptance.py` of that package: the notes. `drivers.py`: the trait.
- `src/vfs/kernel_store/sessions.py`: `life_of` takes a `SessionScope`.
- `src/vfs/base.py`: the two questions, the filing and its `stands` in `_call_storage`; `_end_session_changes` and its place in `_endings_by_life`.

`src/vfs/session.py`, `src/vfs/session_records.py` and `src/vfs/call_ids.py` gain nothing from this part: the label is part 6's.

## Cost

- **Per file write with no session,** about 1,050,000 a day less the 37,500 below: no statement, no row, no point and no note. A builder asks `notes_of` once a call, which is one lookup in a dict.
- **Per changing call through a session,** about 37,500 a day, about 1.3 a second over the working day and about 5 at the peak hour, a quarter of AGENTS.md's 5 and 20. Before the storage: one read of the kernel store by `uq_vfs_sessions_owner_id` in a `query`, with no lock. Inside the change's transaction, when it noted anything: one `pg_advisory_xact_lock_shared` on Postgres, one more read of the store in a `query`, and one insert. No round trip is added for a commit. With part 5's guard, a guarded change reads the store three times, each one index probe with no lock.
- **The confirm holds the change's locks for one more read of the store.** The read is a probe of one unique index; while it runs, the change holds the row locks its body took, and on SQLite the mount's writer. When the store cannot be reached, the change holds them for as long as the store's read takes to fail, and then rolls back.
- **Per batch of 10,000 files through a session:** a row binds 17 values, so `rows_per_statement` gives 32,700 // 17 = 1,923 rows a page and six pages. Run through `bulk_insert`: SQLite sent six `executemany` calls of one 17-bind statement; Postgres sent six binary `COPY` pages and no `INSERT`. Run as multi-row statements, the widest the `core` mode could send: six statements, the widest with 32,691 binds, under SQLAlchemy's 32,700, SQLite's 32,766 and asyncpg's 32,767. The notes are 10,000 tuples in memory beside a batch the builder already holds. A batch takes one point and sends one confirm, whatever its size. The nightly batches pass no session and pay nothing.
- **Rows standing.** At one entry a call, 37,500 rows a day; a session lives a year past its last use, so about 13,700,000 rows stand after a year. Run on Postgres: 221 bytes a row in the table and 138 in its two indexes, so about 4.9 GB, beside 100,000,000 derived rows and 3 to 7 TB of bodies. On SQLite a standing row took 219 bytes, table and index together. No count is capped.
- **Per lock.** The insert locks no row another caller needs and no table. The life's point is taken shared after the change's body, as one of its last statements, and is held to its commit; only an ending of that one life waits for it. An ending holds the point whole and row locks on one life's rows for a commit of at most 5,000 rows; only a change of that life waits for it, and that change is then refused, since its session was closed before any ending ran. Two lives whose keys meet in 64 bits make an ending wait for an unrelated change's commit at worst. A read never waits: run on Postgres, a read of a life's page did not wait while a change's rows were written and not committed, nor while the point was held either way; on SQLite a reader in WAL did not wait on a writer. On SQLite each chunk of an ending is one writer transaction, so another writer waits for one chunk at most.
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

- `tests/models/test_rows.py::test_the_family_holds_the_session_changes_table_its_key_and_its_one_index`: the eighteen columns, their types and the index on `(life, turn_number, id)`, by name; no column names an owner or a session id. `::test_the_schema_format_is_36` (`tests/models/test_rows.py:249-251`) moves by one.
- `tests/storage/test_protocol.py::test_the_trait_session_changes_has_the_one_value_recorded`, `::test_a_database_storage_is_a_supports_session_changes`, and the traits drift test, which pins the declaration.
- `tests/storage/database/test_session_changes.py`, new, with a filing passed to the storage's methods and a `stands` the test controls:
  - `::test_a_first_write_is_one_made_row_at_version_one`, `::test_a_write_with_parents_records_each_directory_it_made`, `::test_a_write_at_a_path_a_delete_left_is_made_and_not_written`.
  - `::test_a_write_over_an_edit_and_an_append_are_each_written_with_the_version_type_and_bit_before`, `::test_the_version_row_at_or_below_version_before_holds_the_body_before`.
  - `::test_a_write_of_the_same_body_and_a_chmod_to_the_same_bit_record_nothing_and_never_confirm`: `stands` is not awaited.
  - `::test_a_move_records_its_root_with_the_path_before_and_nothing_beneath_it`, `::test_a_move_over_a_file_records_the_file_it_replaced_as_deleted`.
  - `::test_a_copy_records_every_entry_it_made`, `::test_a_copy_over_a_file_records_it_as_written`.
  - `::test_a_delete_and_a_restore_record_their_roots_alone`, `::test_a_destroy_at_a_trash_path_records_every_entry_it_removed`, `::test_the_retention_pass_records_nothing`.
  - `::test_a_chmod_records_each_file_whose_bit_changed_with_the_bit_before`, `::test_a_mkdir_records_the_directory_and_each_parent_it_made`.
  - `::test_an_edge_made_changed_and_removed_each_record_the_triple_and_the_measures_before`.
  - `::test_every_row_names_the_life_and_the_turn_of_its_filing`.
  - `::test_no_filing_writes_no_row_and_sends_no_statement_to_the_table`: every verb, statements counted.
  - `::test_a_change_whose_confirm_answers_not_found_leaves_no_row_and_no_change_and_answers_not_found`, `::test_a_change_whose_confirm_answers_unavailable_leaves_no_row_and_no_change`.
  - `::test_a_change_that_fails_after_its_notes_leaves_no_row_and_no_change`: the body raises after the builder returned; the file and the table are as before.
  - `::test_an_attempt_that_is_retried_confirms_again_and_writes_its_rows_once`, `::test_a_keyed_call_sent_again_writes_no_second_row`.
  - `::test_the_point_and_the_confirm_and_the_rows_come_before_the_kept_answer_and_the_fence`: the order of the statements and of the await of one keyed write.
  - `::test_ten_thousand_files_are_recorded_in_the_pages_the_budget_cuts_with_one_point_and_one_confirm`, marked `slow`: 10,000 rows, the insert's pages counted against `rows_per_statement`, on both engines.
  - `::test_a_page_is_newest_first_by_turn_and_then_by_id_and_the_cursor_takes_up_where_it_ended`, `::test_a_read_from_turn_n_holds_no_row_of_an_older_turn`, `::test_a_bad_limit_and_a_negative_turn_raise`.
  - `::test_a_read_returns_no_row_of_another_life`: the leak test, with two lives of one name, the old and the new.
  - `::test_the_read_is_one_statement_whatever_the_life_holds`: statements counted on a life of 500 rows and on one of 50,000.
  - `::test_an_ending_removes_each_life_in_chunks_and_leaves_every_other_life`, statements counted against `END_CHUNK`; `::test_an_ending_of_a_life_with_no_row_is_one_transaction_of_two_statements`; `::test_an_ending_answers_the_lives_whose_transaction_failed`.
  - `::test_a_destroyed_entry_keeps_its_rows_until_its_life_is_ended`.
  - SQLite: `::test_the_page_read_plans_no_temporary_b_tree`, read from `EXPLAIN QUERY PLAN`; `::test_an_ending_after_a_confirmed_change_removes_its_rows_and_a_change_after_the_ending_is_refused`, with the store's row closed between the two.
  - Postgres leg: `::test_the_page_read_walks_the_life_index_backward`, read from `EXPLAIN`; `::test_the_ending_reads_the_life_index_under_its_limit`, read from `EXPLAIN`; `::test_an_ending_waits_for_a_change_that_holds_the_lifes_point_and_then_removes_its_rows`; `::test_a_change_that_asks_the_point_while_an_ending_holds_it_waits_and_is_then_refused`; `::test_a_change_of_another_life_does_not_wait_on_an_ending`; `::test_a_read_of_a_page_waits_on_no_change_and_no_ending`, each wait seen in `pg_locks`; `::test_ten_thousand_rows_go_by_copy_and_no_insert`.
- `tests/storage/database/test_dialects.py::test_the_generic_floor_spells_the_keyset_out_and_takes_no_point`: the statements compiled for the floor's profile.
- `tests/kernel_store/test_sessions.py::test_life_of_reads_by_the_name_alone`.
- `tests/base/test_session_changes.py`, new:
  - `::test_each_changing_verb_through_a_handle_hands_its_storage_the_life_and_the_turn`, a walk over `MUTATING_OPS`; `::test_a_handle_with_no_turn_files_under_zero`.
  - `::test_a_verb_through_no_handle_hands_no_filing`, `::test_a_handle_of_one_file_system_files_nothing_in_another`.
  - `::test_a_line_through_a_handle_records_each_verb_it_runs_under_the_lines_turn`, `::test_a_copy_across_two_mounts_is_recorded_on_the_mount_it_wrote`.
  - `::test_a_change_through_a_handle_whose_session_was_removed_is_not_found_and_calls_no_storage`, statements counted on the mount; `::test_a_change_reads_the_life_once_for_each_storage_it_reaches`; `::test_a_read_through_such_a_handle_is_not_refused_by_this_part`.
  - `::test_a_session_removed_and_made_again_during_a_call_is_refused_at_the_confirm_and_leaves_nothing`.
  - `::test_a_storage_without_the_trait_refuses_a_change_through_a_handle_and_serves_a_read`.
  - `::test_a_store_that_cannot_be_read_refuses_the_change_and_calls_no_storage`.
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
- **`documentation/maintainers/kernel-store.md`:** the one record of a session that is not in the store, why it is named by the session's life, that it is ended from the marker after the free, and the point and the confirm that keep a change in flight from outliving its ending.
- **Docstrings.** The module docstring of `rows.py`, for the table; `DatabaseStorage`; `EngineCore.shared_point`; `fs.remove_session` and `fs.destroy`, that a session's record of changes is removed from every mount; `AsyncSession`, that its changes are recorded and are refused once the session is not stored.

## Earlier decisions this reverses

- **The rewind's spec, decisions 1, 3 and 4:** a change row was a kernel record, in `vfs_session_changes` of the kernel store under a session's key, written after the change committed. Reversed by the plan's ruling 4. The table keeps its name and moves to the mount.
- **The rewind's spec, decision 2, in part:** its fact was named `Change`, which the tree has since given to another type; its kinds `revived` and `bumped` are dropped; it reported a `vid` before and after, where this part keeps the entry's id and its two versions.
- **The rewind's spec, decision 18, in part:** it kept no record of an edge. This part records one. Whether a rewind puts an edge back stays part 10's.
- **[Part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), decision 8, in part:** `life_of` takes a `SessionRef`. It takes the name, a `SessionScope`. Part 2 is a draft and is not built.
- **[Part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md), decision 15, in part:** this part "binds a scope of its own, `filing_scope`". It binds none, and reads the label. Part 6 is a draft and is not built.
- **This part's draft of the same day:** a row named its session by `owner_id` and `session_id`, and its index was on `(owner_id, session_id, turn_number, id)`; a handle bound a `FilingScope`; the ending was by name, before the mark, after a read of every mount; and a routine of this part read expired names and ended them before it marked them. Decisions 2, 6, 10 and 11, after part 2's amendment.

## Not checked

- **Parts 3, 5 and 6 were read where they meet this part,** not whole: part 3 at its decisions 4 and 18, part 5 at its decisions 6, 9, 15 and 16, part 6 at its decisions 7, 8, 15 and 16. Part 10 was not read.
- **Spec 2's code was read on its branch, not run.** That `current_session_id(kernel)` answers `None` to another kernel was read at `5cb56242` (`src/vfs/call_ids.py:161-167`); part 6's `current_session` is relied on to keep that.
- **No statement was run through the builders.** The probes ran the table's statements as text and through `bulk_insert`, ran the point and the confirm with a stand-in table for the store's `vfs_sessions`, and ran the public verbs on `dev`; no note was collected and no `stands` was awaited by a storage, because nothing is built.
- **`shared_point` is not written.** That `pg_advisory_xact_lock_shared` and `pg_advisory_xact_lock` on one key behave as decision 8 says was run through `psycopg`, not through `EngineCore`.
- **How long a `query` of a kernel store that cannot be reached takes to fail** was not read, so the time a confirm can hold a change's locks in that case is not stated as a figure.
- **The version a replaced file's tombstone holds after a move with `replace=True`** was not read; the row keeps whatever the builder wrote.
- **Whether a move rewrites `mime_type`** was not read. `mime_before` is kept only for `written`.
- **The plans were read on Postgres 16 alone,** of the versions 15 to 19 the deployment names, and on SQLite 3.53.1. Advisory locks and their shared mode are in every version vfs serves.
- **The chance that two lives' advisory keys meet** was reasoned, from a 64-bit key, and not measured.
- **The generic floor's statements** were not run on any engine; no engine leg tests the floor.
- **A wire backend** that would carry `filing` to a far side does not exist in the tree.

## One line

Each entry a session changes gets one row in `vfs_session_changes` on its mount, written by the change's own transaction under the session's life and the turn, after the change confirms its life under the life's point; it is read newest first through one index, and removed from every mount from the marker, after the session's name is freed, by an ending that waits for every change of that life still in flight.
