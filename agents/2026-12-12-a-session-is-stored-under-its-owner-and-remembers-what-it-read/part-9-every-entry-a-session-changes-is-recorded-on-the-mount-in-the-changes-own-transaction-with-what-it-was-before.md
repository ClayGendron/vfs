# Every entry a session changes is recorded on the mount in the change's own transaction, with what it was before

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It is not reviewed, and nothing is built. It is part 9 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the rewind's spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), decisions 1 to 4, under the plan's rulings 1, 4, 12, 14 and 30. Its statements were run on SQLite and on Postgres 16 by [this probe](probes/part_9_what_the_change_record_statements_do_on_each_engine.py), which printed [this page](probes/part_9_what_the_change_record_statements_do_on_each_engine_output.md), and what each changing verb does to an entry on `dev` was run by [a second probe](probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev.py), which printed [this page](probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev_output.md). It rests on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), on the turn of part 6, and on the call id that spec 2's part 5 adds to a version's row. Part 10 reads what this part writes, and owns everything that undoes a change.

## The outcome wanted

- Every change made through a session leaves, on the mount it changed, one row for each entry it changed. The row says which session, which turn, what was done, and what the entry was before.
- The row is written in the transaction that makes the change. A change that commits has its rows, and a change that does not commit has none. No change of a session is missing from its record, whatever fails after it.
- A change made through no session writes no row and sends no statement for this record.
- A batch of 10,000 files through a session writes its 10,000 rows in six bounded pages.
- One indexed read answers "every entry this session changed in turns numbered N and later, newest first", a page at a time, at a cost that follows the page and not the session.
- When a session is removed, or expires, its record is removed from every mount before the session's row is marked.

How it is seen: after `session.write(path="/w/a.md", content="two\n")` over a file at version 1, in turn 3, the mount's `vfs_session_changes` holds one new row with the session's owner id and id, `turn_number` 3, `what` `written`, the entry's id, `version_before` 1 and `version_after` 2; the same write through `fs.write` leaves no row; a write whose transaction fails leaves neither the file changed nor a row; and after `fs.remove_session(owner, id)` the table holds no row of that name.

## Builds on

- **A session's name and its ref, specified in [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) and not built.** Relied on: its decision 3, an owner id is a principal's id, `audience:` and a number, or `system`, of at most 255 characters; its decision 8, a handle holds a `SessionRef` and never a key, `find(store, transaction, ref)` reads a session's key with no lock inside a `query`, and a later part "refuses a call that must store something with `vfs.not_found`, 'the session is not stored: it was removed or it expired; make it again with fs.session'"; its decision 12, `fs.remove_session` marks and then reclaims, and "what is outside the store is ended before the mark"; its decision 13, the destroyers; its decision 14, what a session keeps outside the store "is ended before the mark, and never by a marker". This part is built after part 2.
- **A turn, specified in part 6, which was being written beside this part and was not read.** The shape relied on, and nothing more: a session has turns; a turn has an id the host gave, a string of one path segment, and a number from a counter of its session that orders it; a handle files what it does under one turn; a handle that started no turn files under turn number 0. This part needs only the number, as an integer the handle can give. It is built after part 6.
- **The call id on a version's row, specified in spec 2's part 5 and built on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`, which is not on `dev`.** The spec text was read at `1b4c1a87`; the branch's head has since moved one commit, to `5cb56242`, which changes a test and no spec. Relied on: its decision 10, a call has an id that is a ULID, read by `current_call_id()` of `src/vfs/call_ids.py`; its decision 11, "a session's handle names its session around each forwarded call" through a context variable of that module, and a verb run by a line a session called carries the session too; its decision 12, `vfs_versions` gains a nullable `call_id ULIDKey` that the storage reads once where it reads the change's time, and null means no call. This part's row carries the same `call_id`. This part is built after that part lands on `dev` (the plan's order).
- **One runner for every mutation, built.** Every changing method of `DatabaseStorage` hands its body to `_mutate`, which opens one transaction, runs the body, and commits when the result succeeded (`src/vfs/storage/backends/database/backend.py:1870`). A body is wrapped `fenced(self._replays.kept(fn, keyed), self._host)` by its runner (`backend.py:1759`, `:1779`, `:1861`), so the kept answer and the fence are the transaction's last statements.
- **Every storage in the tree is that class, built.** `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage`, which is a `SQLiteStorage` (`src/vfs/storage/backends/sqlite.py`, `postgres.py`, `memory.py`). An unknown dialect is the same class on the generic floor.
- **Facts kept for one attempt on its SQLAlchemy session, built.** `session.info[ATTEMPT_KEY]` (`src/vfs/storage/backends/database/authorized.py:82`, `:162`) and `session.info[_CLAIM_KEY]` (`replays.py:106`). Each retry opens a new session, so what one attempt kept is gone with it.
- **A bulk insert paged under the live parameter budget, built.** `bulk_insert(session, table, rows)` (`src/vfs/storage/backends/database/bulk.py:87`), `rows_per_statement` (`dialects.py:729`), `membership_budget` (`dialects.py:686`), `chunked` (`dialects.py:722`).
- **A keyword only some storages take, gated by a trait, built.** `request_key` is not in `SupportsMutation` (`src/vfs/storage/protocol.py:312`); a storage that declares the trait `replay` as `keyed` takes it, and the kernel refuses a keyed call at any other storage with `vfs.unsupported` (`src/vfs/mounts.py:723`, `src/vfs/storage/request_keys.py:50`).
- **The format refusal, built.** A mount whose stored format is not the build's is refused at first touch with `vfs.unavailable.schema` (`src/vfs/storage/backends/database/engine.py:651-659`).

## Terms

- **Record.** The rows of `vfs_session_changes` on a mount: what sessions changed there.
- **Name.** A session's owner id and its id together, as in part 2.
- **Filing.** The three facts a change is recorded under: the owner id, the session's id and the turn's number.
- **Note.** One entry a builder changed in one attempt, with what it was before, kept in memory until the attempt writes its rows.
- **Root.** The entry a move, a delete, a restore or a destroy names. The entries beneath it are its descendants.
- **Before.** What a row records of the entry as it stood when the change began: its version, and where the change alters them, its path, its type, its executable bit or an edge's measures.
- **Ending.** The removal of every row of one name from a mount.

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
| `owner_id` | `BytewiseString(255)`, not null | the session's owner id |
| `session_id` | `BytewiseString(255)`, not null | the session's id |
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
- **The one index** is `ix_vfs_session_changes_session (owner_id, session_id, turn_number, id)`. It serves the read of decision 9 and the ending of decision 10.
- **No foreign key,** as no table of the mount has one. A row may name an entry or a version that was since destroyed (decision 12).
- **The table joins `VFSTables`** as `session_changes` (`rows.py:325-354`) and is built by `build_vfs_tables`.
- **The session is written by its name.** A session's key is not written. Reason: part 2's decision 8 allows a row under a key only in a transaction of the kernel store that read the key there, and a mount is another database; and a key is unique only in its own kernel store, while one database may be mounted by two file systems.
- **Paths are stored as the storage holds them,** relative to the mount's root, as `vfs_entries.path` is.

One table was weighed against two, the layout spec 2's part 4 gives the trash history: the session, the turn and the call written once a change, and a short row an entry. Run on Postgres: a batch of 10,000 rows took 274 bytes a row in the table and 152 in its indexes, against 174 and 58 in the split layout; a standing row among 1,210,000 took 273 and 210. One table is taken. Reason: almost every change through a session is one entry, where the split layout writes two rows in two statements and the second waits for the first's identity; the read of decision 9 is then one range of one index with a keyset of two columns, where the split layout's read is a join that sorts each change's entries, 10,000 of them for one batch; and the bytes saved are on batches, which sessions rarely send.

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

### 4. A builder notes each entry it changed, and the attempt writes its notes as its last rows before the kept answer and the fence

```python
# src/vfs/storage/backends/database/session_changes.py
NOTES_KEY: Final = "vfs_session_changes"

class ChangeNote(NamedTuple):   # the fourteen columns from `what` to `provenance_before`, each null by default but `what`, `kind`, `entry_id` and `path`
    ...

def notes_of(session: AsyncSession) -> list[ChangeNote] | None: ...
def recorded(fn: Body[A], filing: Filing | None, tables: VFSTables) -> Body[A]: ...
```

- **`recorded(fn, filing, tables)`** returns `fn` itself when `filing` is `None`. Otherwise it returns a body that puts an empty list in `session.info[NOTES_KEY]`, awaits `fn`, and, when the result succeeded and the list is not empty, makes one row for each note with the filing and `current_call_id()` and hands them to `bulk_insert(session, tables.session_changes, rows)`.
- **A builder asks `notes_of(session)` once** and appends a note for each entry of decision 3 when the answer is a list. With no filing the answer is `None` and nothing is built.
- **`recorded` is the innermost wrapper of every changing verb's body.** The three runners that build one take the filing and wrap `fenced(self._replays.kept(recorded(fn, filing, tables), keyed), self._host)`: `_execute_file_write`, `_execute_transfer` and `_execute_topology` (`backend.py:1759`, `:1779`, `:1861`). The commit of `accept_body` hands `_mutate` `recorded(fn, filing, tables)` (`backend.py:1099`). The retention pass's slices pass no filing (`backend.py:1075`).
- **The notes are of one attempt.** A retry opens a new session, whose `info` is empty, so a failed attempt's notes are dropped with its transaction.
- **A keyed call sent again writes nothing.** It answers from the kept answer before its body runs (`backend.py:1870`); the first sending wrote the rows in the transaction that kept the answer.
- **Every row of an insert carries the same 18 keys,** null where a kind has no value, because `bulk_insert` takes one key set (`bulk.py:87`).
- **Where each note is made:** the write builder's `_apply` and `_finish`, from `plan.pending` and `plan.staged` (`writes.py:525`, `:570`); `transfer_rows`, from each plan and its ledger (`topology.py:315`); `delete_rows`, `restore_rows` and `destroy_rows` (`trash.py:177`, `:536`, `:692`); `chmod_rows` (`src/vfs/storage/backends/database/modes.py:60`); `mkedge_rows` and `rmedge_rows` (`src/vfs/storage/backends/database/edges.py:140`, `:214`); `accept_body`'s row.
- **`PreImage` gains `mime_type` and `executable`,** filled from the snapshot row it is already built from (`staging.py:466`). No statement is added.

Reason: `_mutate` is the one place a mutation commits on every engine, so one wrapper there gives every verb the same guarantee. The rows are written after the builder's last statement, so a refusal the builder reaches late costs no insert, and before the kept answer and the fence, which stay the transaction's last statements.

### 5. A storage is told the filing by a keyword, `filing`, and says it keeps the record by the trait `session_changes`

```python
# src/vfs/storage/session_changes.py
class Filing(NamedTuple):
    owner_id: str
    session_id: str
    turn_number: int

ChangeWhat = Literal["made", "written", "moved", "deleted", "restored", "mode", "destroyed", "edge_made", "edge_changed", "edge_removed"]

def records_changes(storage: object) -> bool: ...
```

- **Each method of `DatabaseStorage` for an op of `MUTATING_OPS`** (`src/vfs/ops.py:71-86`) gains a keyword-only `filing: Filing | None = None`: `write`, `edit`, `delete`, `restore`, `destroy`, `accept_body`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy` and `chmod` (`backend.py:785` to `:1211`). `SupportsMutation` does not gain it, as it does not hold `request_key`.
- **The trait** `session_changes` joins `TraitKey`, with the one value `recorded` in `TRAIT_VALUES` (`protocol.py:108-145`). `declared_traits` declares it for every `DatabaseStorage` (`src/vfs/storage/backends/database/drivers.py:394-414`). `records_changes(storage)` is true for a storage that declares it, as `keeps_answers` is for `replay`.
- **The module** `src/vfs/storage/session_changes.py` sits in `vfs.storage`, on its rung (`tests/lint/test_code_shape.py:66-92`), beside `vfs.storage.request_keys`. It imports no module above it, so a backend may import it.

Reason: the precedent is `request_key`. A storage that was not written for the record must not be handed a keyword it does not take, and must not be left to change files for a session with no record kept.

### 6. A session's handle binds the filing around each call it forwards, and the kernel hands it to each storage a changing op reaches

```python
# src/vfs/session_records.py
@dataclass
class FilingScope:
    ref: SessionRef
    turn_number: int
    stored: bool = False   # set once the kernel has read that the session is stored

def filing_scope(ref: SessionRef, turn_number: int, *, kernel: object) -> AbstractContextManager[FilingScope]: ...
def current_filing(kernel: object) -> FilingScope | None: ...
```

- **The handle** enters `filing_scope(self._ref, <its turn's number>, kernel=self._fs)` around every op and every front method it forwards, in the wrapper where spec 2's decision 11 names the session. The number is the one part 6 gives the handle, and 0 where it started no turn.
- **The scope is a context variable,** as `_hop_budget` is (`base.py:171`). A verb run by a shell line the session called is inside it. `current_filing(kernel)` answers `None` to any other file system's kernel, so a handle of one file system files nothing in another.
- **The synchronous handle needs nothing more.** It runs the async handle's coroutine on the facade's loop (`src/vfs/sync_session.py:34-50`), so the scope is entered inside the task that runs the verb.
- **In `_call_storage`** (`base.py:3762`), for an op in `MUTATING_OPS` with a scope current, the kernel asks decision 7's two questions, then sets `kwargs["filing"] = Filing(scope.ref.owner_id, scope.ref.id, scope.turn_number)`. Every call on a storage comes there, so no route is missed: a batch, a transfer across two mounts, and each verb of a line.
- **A call through no handle has no scope,** and its storage is called exactly as today.

Reason: twelve verbs, their batches, and every verb a line runs would each need an argument threaded through the routes; the context variable is how spec 2 carries the session's id for the call's row, and one mechanism carries both. The scope lives in part 2's module because it holds a `SessionRef`, and the kernel and the handle both import that module.

### 7. A change through a session is refused where the session is not stored, and where the storage keeps no record

Both are asked in `_call_storage`, before the storage is called, in this order.

- **A storage that does not declare the trait** answers `vfs.unsupported` at the mount, "the storage mounted here keeps no record of what a session changes, so a session cannot change anything there". A read through the session is served there as before.
- **A session that is not stored** answers `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session", which are part 2's words. The kernel reads `find(store, transaction, scope.ref)` in a `query` (`src/vfs/kernel_store/store.py:231`), once a scope: when it finds a key it sets `scope.stored`, and later storage calls of the same forwarded call do not read again.
- **A kernel store that cannot be read** answers the store's own error, which is `vfs.unavailable`, and the storage is not called.
- **Part 2's decision 8 asks each part to say which of its calls must store something.** Every changing verb through a handle must: its record is what this part exists for.

Reason: a handle outlives its session, by a removal or by a year, and a change it then made would be filed under a name that has no session and that another session may later take. The read is one probe of `uq_vfs_sessions_owner_id` with no lock, so it waits on no writer.

### 8. One window is left open, and what falls in it is removed with the name

- **A change in flight when its session is ended** read the session as stored, and may commit its rows on a mount after that mount's ending. Run on Postgres: while an ending of a name was open and had removed 500 rows, an insert under the same name by another transaction did not wait and committed, and its row stood after the ending committed.
- **Such a row is under a name with no session.** No read reaches it while the name has no session. The next ending of that name removes it. A session made again under the name before then reads it as its own.
- **A session touched between its ending and its mark by the expiry of decision 11** is not marked, and its record is gone. It had been unused for its whole lifetime. Its later changes are recorded.
- **An ending that fails on one mount after it succeeded on another** leaves the session stored with part of its record gone (decision 10 reads every mount before it removes from any, which leaves only a failure between two removals).
- **Two file systems with kernel stores of their own that mount one database** and use one name there share that name's rows.

Reason these are stated and not closed: a mount and the kernel store are two databases with no transaction across them, and a session has nothing a mount may hold that tells one life of a name from the next. Part 2 frees the name at the mark and forbids a row under a key outside the store. Each window needs a removal or an expiry to race a change or a first use of the same name; none loses a change of a session that is in use.

### 9. The read is one statement on the one index, newest first, with a keyset of two columns

```python
# src/vfs/storage/session_changes.py
class SessionChange(NamedTuple): ...   # the table's columns but owner_id and session_id, in its order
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
    async def session_changes(self, *, owner_id: str, session_id: str, from_turn: int, after: ChangeCursor | None = None, limit: int = CHANGES_PAGE) -> ChangePage: ...
    async def sessions_with_changes(self, names: Sequence[tuple[str, str]]) -> Sequence[tuple[str, str]]: ...   # decision 10
    async def end_session_changes(self, names: Sequence[tuple[str, str]]) -> int: ...                           # decision 10
```

- **The statement** is `SELECT <the columns> FROM vfs_session_changes WHERE owner_id = :o AND session_id = :s AND turn_number >= :n [AND (turn_number, id) < (:t, :i)] ORDER BY turn_number DESC, id DESC LIMIT :limit + 1`. The row past the limit is not returned; when it is there, `cursor` is the last returned row's turn number and `id`, and otherwise it is `None`.
- **The order** is by turn, newest first, and inside a turn by `id`, newest first. `id` is the order rows were written on this mount. One entry's changes also chain by `version_before` and `version_after`, so a reader can order them exactly even where two turns of a session ran at once.
- **The keyset is a row value,** `tuple_(turn_number, id) < tuple_(:t, :i)`, where the profile declares `tuple_in` (`dialects.py:423`, `:492`, `:541`), which SQLite and Postgres do. On the generic floor it is spelled out, `turn_number < :t OR (turn_number = :t AND id < :i)`.
- **It runs in the storage's read runner,** with no lock, like any read.
- **`limit` is 1 to `CHANGES_PAGE_MAX`** and `from_turn` is 0 or more; any other value raises `ValueError`. The kernel is the only caller of the three methods, none is a routed verb, and part 10 owns the public call, its rights and its refusals.
- **The read is of one mount.** `id` orders one mount's rows. How a reader walks several mounts is part 10's.

Run, on a session of 200,000 rows in 2,000 turns among 1,210,000 rows on Postgres and 410,000 on SQLite. Postgres: the plan is `Index Scan Backward using ix_vfs_session_changes_session` with all three conditions, and with the row value, in its `Index Cond`; a page of 501 rows read 36 buffers, a later page 38, and the same page with the keyset spelled out read 69 and removed 500 rows by a filter. SQLite: the plan is `SEARCH ... USING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=? AND turn_number>?)` with no temporary B-tree; a page took 7,545 steps of the virtual machine on the session of 200,000 rows and 7,532 on a session of 500; a later page took 10,701 with the row value and 5,989,802 with the keyset spelled out, which SQLite plans as two index searches and a sort.

Reason for the order: an order by `id` alone was run and rejected. Its plan sorts on both engines, because the index cannot bound a turn and order by `id` at once, and a reader that wants the turns from N on would walk every older row of the session to learn there are no more.

### 10. An ending removes a name's rows from a mount in chunks of 5,000, and `fs.remove_session` ends the name on every mount before the mark

```python
END_CHUNK: Final = 5_000   # src/vfs/storage/session_changes.py
```

- **`sessions_with_changes(names)`** reads which of the names hold a row here: `WITH asked (owner_id, session_id) AS (VALUES ...) SELECT owner_id, session_id FROM asked WHERE EXISTS (SELECT 1 FROM vfs_session_changes c WHERE c.owner_id = asked.owner_id AND c.session_id = asked.session_id)`, the names cut by `chunked(names, membership_budget(profile, parameter_budget) // 2)`. It runs in the read runner. On the generic floor the read is not sent and every name asked is answered as found.
- **`end_session_changes(names)`** sends, for each name, `DELETE FROM vfs_session_changes WHERE id IN (SELECT id FROM vfs_session_changes WHERE owner_id = :o AND session_id = :s ORDER BY turn_number, id LIMIT :END_CHUNK)`, each in a transaction of its own through `_mutate`, until one removes fewer than `END_CHUNK`. It returns the rows it removed.
- **The kernel's `_end_session_changes(names)`** takes every mount whose storage is a `SupportsSessionChanges`. It asks each `sessions_with_changes`, and only when every mount has answered does it call `end_session_changes` on each, with the names that mount found.
- **`fs.remove_session`** calls it with the one name before part 2's step 1, the mark. When it raises, the removal stops, nothing is marked, and the failure is raised to the caller, who calls again.
- **A marker is never used to find rows.** It has no name (part 2's decision 14).

Run: the inner read's `ORDER BY` matters on Postgres. Without it, the plan for the name of 200,000 rows was a sequential scan; with it, an index-only scan of `ix_vfs_session_changes_session` under the limit. An ending of a name with no row read 4 buffers. 5,000 names, 100 of which held rows, were asked in one statement of 10,000 binds, one probe of the index a name, on both engines. 200,000 rows were removed in 41 statements.

Reason: **Decided 2026-12-12** (the plan's ruling 12): `fs.remove_session` leaves nothing of the session when it returns. The chunk is the kernel store's `DESTROY_CHUNK` (`src/vfs/kernel_store/destroy.py:41`) and the slice of spec 2's part 4, so one removal holds its row locks for a commit of 5,000 rows at most.

### 11. A session that expires has its record ended before it is marked, so the expiry reads names, ends them, and then marks those rows

Part 2's decision 13 marks expired sessions with one `UPDATE` inside the destroyer `"sessions_expired"`, which has no step before the mark and reads no name. This part replaces that destroyer with a routine of the kernel, `_expire_sessions()`, run by `fs.destroy` where it runs the kernel store's pass today (`base.py:1652`), before `destroy_expired()`, and only when `session_lifetime` is not `None`.

1. `now = store.now()` (`store.py:223`) and `cutoff = now - session_lifetime`, read once for the routine.
2. A `query`: `SELECT session_key, owner_id, id FROM vfs_sessions WHERE removed_at IS NULL AND last_used_at <= :cutoff ORDER BY last_used_at LIMIT :DESTROY_CHUNK`.
3. `_end_session_changes(names)`.
4. A `commit`: `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE removed_at IS NULL AND last_used_at <= :cutoff AND session_key IN (...)`, the keys cut by `store.key_chunks`.
5. Again from step 2, until it reads fewer than `DESTROY_CHUNK` rows.

- A row touched since step 2 is not marked by step 4 and is not read again, so the routine ends.
- `"sessions_removed"` then reclaims the markers, as part 2 says.
- A failure of the store or of a mount is handled as the pass's is today: one warning on the destroy's result, and the next pass starts over.
- Where part 3 has already made the expiry read names, to end a session's folder, this step joins that routine and the read and the mark are sent once.

Reason: part 2's decision 14 says what a session keeps outside the store "is ended before the mark, and never by a marker". A destroyer that marks by its own read, at its own reading of the clock, can mark a session whose record no step ended, and that record would then pass to the next session of the name.

### 12. A destroy of an entry removes none of this record

- `_purge` does not touch `vfs_session_changes` (`trash.py:1360`), at a trash path or in the retention pass.
- A row may therefore name an entry, or a version, that the mount no longer holds. The reader finds no entry and no version row for it. What a rewind answers for such a row is part 10's.
- A row is removed only by the ending of its name.

Reason: the row says what the session did. A reader that found no row could not tell a file the session never touched from a file it changed and that was since destroyed, and the first is silently wrong.

### 13. The schema format moves by one, and a mount of an older format is refused at first touch

`SCHEMA_FORMAT_VERSION` (`rows.py:143`) becomes the value `dev` holds when this lands, plus one. It is 36 at `63e83d8d` and 39 on spec 2's branch. A mount of another format answers `vfs.unavailable.schema`, "the database schema format is {found}; this build expects {expected}; re-provision the mount", from the check that is there (`engine.py:651-659`). No migration is written. Reason: the design is not released, and AGENTS.md's project stage leaves nothing to migrate.

### 14. Where the code lives

- `src/vfs/models/rows.py`: the table, its index, `VFSTables.session_changes`, the format number.
- `src/vfs/storage/session_changes.py`, new: `Filing`, `ChangeWhat`, `SessionChange`, `ChangeCursor`, `ChangePage`, `CHANGES_PAGE`, `CHANGES_PAGE_MAX`, `END_CHUNK`, `records_changes`.
- `src/vfs/storage/protocol.py`: `SupportsSessionChanges`, the trait key and its value.
- `src/vfs/storage/backends/database/session_changes.py`, new: `NOTES_KEY`, `ChangeNote`, `notes_of`, `recorded`, and the statements of the read, of the read of names and of the ending.
- `src/vfs/storage/backends/database/backend.py`: the keyword on twelve methods, the wrapper in the runners, `session_changes`, `sessions_with_changes` and `end_session_changes`.
- `writes.py`, `staging.py`, `topology.py`, `trash.py`, `modes.py`, `edges.py`, `acceptance.py` of that package: the notes. `drivers.py`: the trait.
- `src/vfs/session_records.py`: `FilingScope`, `filing_scope`, `current_filing`.
- `src/vfs/session.py`: the scope around each forwarded call.
- `src/vfs/base.py`: the two questions and the keyword in `_call_storage`; `_end_session_changes`; the call in `remove_session`; `_expire_sessions`.

## Cost

- **Per file write with no session,** about 1,050,000 a day less the 37,500 below: no statement, no row, and no note. A builder asks `notes_of` once a call, which is one lookup in a dict.
- **Per changing call through a session,** about 37,500 a day, about 1.3 a second over the working day and about 5 at the peak hour, a quarter of AGENTS.md's 5 and 20: one read of the kernel store by `uq_vfs_sessions_owner_id` in a `query`, and one insert on the mount inside the transaction the change already holds. No round trip is added for a commit.
- **Per batch of 10,000 files through a session:** a row binds 18 values, so `rows_per_statement` gives 32,700 // 18 = 1,816 rows a page and six pages. Run through `bulk_insert`: SQLite sent six `executemany` calls of one 18-bind statement; Postgres sent six binary `COPY` pages and no `INSERT`. Run as multi-row statements, the widest the `core` mode could send: six statements, the widest with 32,688 binds, under SQLAlchemy's 32,700, SQLite's 32,766 and asyncpg's 32,767. The notes are 10,000 tuples in memory beside a batch the builder already holds. The nightly batches pass no session and pay nothing.
- **Rows standing.** At one entry a call, 37,500 rows a day; a session lives a year past its last use, so about 13,700,000 rows stand after a year. Run on Postgres: 273 bytes a row in the table and 210 in its two indexes, so about 6.6 GB, beside 100,000,000 derived rows and 3 to 7 TB of bodies. On SQLite a row of the batch took 316 bytes, table and index together. No count is capped.
- **Per lock.** The insert locks no row another caller needs and no table. Run on Postgres: a read of a name's page while a change's rows were written and not committed did not wait. An ending holds row locks on one name's rows for a commit of at most 5,000 rows; an insert under that name did not wait behind it. On SQLite each chunk of an ending is one writer transaction, so another writer waits for one chunk at most. A read never waits.
- **The read,** a page a call of part 10, which a person asks for a few times a day: 501 rows in 36 to 38 buffers on Postgres and about 7,500 steps on SQLite, the same on a session of 500 rows and on one of 200,000.
- **A removal,** a few a day: one read of names and, for a name that holds rows, one delete a 5,000 rows, on each mount.
- **The expiry,** once a day with the rebuild: sessions expire at the rate they were made a year before, 2,000 to 5,000 a day at 2 to 5 sessions a person. That is one page of names, one statement of at most 10,000 binds on each mount to read which hold rows, and the endings of those that do.
- **Per index visit:** nothing. No index pass reads or writes this table.

## Left as it is

- **`vfs_versions`.** It gains no column here. Spec 2's part 5 adds its `call_id`.
- **A verb's answer.** `Rows[Change]` and `Rows[EdgeChange]` are as they are; the record is not read from them and adds nothing to them.
- **`_purge` and the retention phases** (`src/vfs/storage/backends/database/retention.py:60`). No phase is added: a row of this record does not expire by age, because a session may rewind to any turn it has.
- **A change with no session.** Its transaction is byte for byte today's.
- **A parent's version.** It is not recorded.
- **The rights history and the trash history of spec 2.** They record every caller's changes for an audit; this record is a session's own, for a rewind, and is removed with the session.
- **`SupportsMutation`.** It does not gain `filing`.

## Tests

Each is written before the code and seen failing. The engine legs of `tests/conftest.py:251` run the storage tests on Postgres where `VFS_TEST_POSTGRES_URL` is set; the nodes named "Postgres leg" run there alone. Statements are counted by a listener on the engine, and rows are read from the table.

- `tests/models/test_rows.py::test_the_family_holds_the_session_changes_table_its_key_and_its_one_index`: the nineteen columns, their types and the index, by name. `::test_the_schema_format_is_36` (`tests/models/test_rows.py:249-251`) moves by one.
- `tests/storage/test_protocol.py::test_the_trait_session_changes_has_the_one_value_recorded`, `::test_a_database_storage_is_a_supports_session_changes`, and the traits drift test, which pins the declaration.
- `tests/storage/database/test_session_changes.py`, new, with a filing passed to the storage's methods:
  - `::test_a_first_write_is_one_made_row_at_version_one`, `::test_a_write_with_parents_records_each_directory_it_made`, `::test_a_write_at_a_path_a_delete_left_is_made_and_not_written`.
  - `::test_a_write_over_an_edit_and_an_append_are_each_written_with_the_version_type_and_bit_before`, `::test_the_version_row_at_or_below_version_before_holds_the_body_before`.
  - `::test_a_write_of_the_same_body_and_a_chmod_to_the_same_bit_record_nothing`.
  - `::test_a_move_records_its_root_with_the_path_before_and_nothing_beneath_it`, `::test_a_move_over_a_file_records_the_file_it_replaced_as_deleted`.
  - `::test_a_copy_records_every_entry_it_made`, `::test_a_copy_over_a_file_records_it_as_written`.
  - `::test_a_delete_and_a_restore_record_their_roots_alone`, `::test_a_destroy_at_a_trash_path_records_every_entry_it_removed`, `::test_the_retention_pass_records_nothing`.
  - `::test_a_chmod_records_each_file_whose_bit_changed_with_the_bit_before`, `::test_a_mkdir_records_the_directory_and_each_parent_it_made`.
  - `::test_an_edge_made_changed_and_removed_each_record_the_triple_and_the_measures_before`.
  - `::test_no_filing_writes_no_row_and_sends_no_statement_to_the_table`: every verb, statements counted.
  - `::test_a_change_that_fails_after_its_notes_leaves_no_row_and_no_change`: the body raises after the builder returned; the file and the table are as before.
  - `::test_an_attempt_that_is_retried_writes_its_rows_once`, `::test_a_keyed_call_sent_again_writes_no_second_row`.
  - `::test_the_rows_are_written_before_the_kept_answer_and_the_fence`: the order of the statements of one keyed write.
  - `::test_ten_thousand_files_are_recorded_in_the_pages_the_budget_cuts`, marked `slow`: 10,000 rows, the insert's pages counted against `rows_per_statement`, on both engines.
  - `::test_a_page_is_newest_first_by_turn_and_then_by_id_and_the_cursor_takes_up_where_it_ended`, `::test_a_read_from_turn_n_holds_no_row_of_an_older_turn`, `::test_a_bad_limit_and_a_negative_turn_raise`.
  - `::test_a_read_returns_no_row_of_another_owner_with_the_same_id_or_of_another_id_of_the_same_owner`: the leak test.
  - `::test_the_read_is_one_statement_whatever_the_session_holds`: statements counted on a session of 500 rows and on one of 50,000.
  - `::test_an_ending_removes_a_name_in_chunks_and_leaves_every_other_name`, statements counted against `END_CHUNK`; `::test_names_are_asked_in_the_statements_the_budget_cuts_and_a_name_with_no_row_is_not_answered`.
  - `::test_a_destroyed_entry_keeps_its_rows_until_its_name_is_ended`.
  - Postgres leg: `::test_the_page_read_walks_the_session_index_backward`, read from `EXPLAIN`; `::test_the_ending_reads_the_session_index_under_its_limit`, read from `EXPLAIN`; `::test_a_read_of_a_page_does_not_wait_on_a_change_that_has_not_committed`, and `::test_a_change_does_not_wait_on_an_ending_of_its_name`, each seen as no waiting lock in `pg_locks`; `::test_ten_thousand_rows_go_by_copy_and_no_insert`.
  - SQLite: `::test_the_page_read_plans_no_temporary_b_tree`, read from `EXPLAIN QUERY PLAN`.
- `tests/storage/database/test_dialects.py::test_the_generic_floor_spells_the_keyset_out_and_ends_each_name_unasked`: the statements compiled for the floor's profile.
- `tests/base/test_session_changes.py`, new:
  - `::test_each_changing_verb_through_a_handle_hands_its_storage_the_owner_id_the_id_and_the_turn`, a walk over `MUTATING_OPS`; `::test_a_handle_with_no_turn_files_under_zero`.
  - `::test_a_verb_through_no_handle_hands_no_filing`, `::test_a_handle_of_one_file_system_files_nothing_in_another`.
  - `::test_a_line_through_a_handle_records_each_verb_it_runs`, `::test_a_copy_across_two_mounts_is_recorded_on_the_mount_it_wrote`.
  - `::test_a_change_through_a_handle_whose_session_was_removed_is_not_found_and_calls_no_storage`, statements counted on the mount; `::test_one_forwarded_call_reads_the_store_once_whatever_it_changes`; `::test_a_read_through_such_a_handle_is_not_refused_by_this_part`.
  - `::test_a_storage_without_the_trait_refuses_a_change_through_a_handle_and_serves_a_read`.
  - `::test_a_store_that_cannot_be_read_refuses_the_change_and_calls_no_storage`.
  - `::test_remove_session_ends_the_record_on_every_mount_before_the_mark`: the order of the statements across the mounts and the store; `::test_a_mount_that_cannot_be_asked_stops_the_removal_before_any_row_is_removed`; `::test_only_the_names_a_mount_found_are_ended_there`, statements counted.
  - `::test_an_expiry_ends_each_name_before_it_marks_it`, `::test_a_session_touched_after_the_read_is_not_marked`, `::test_no_lifetime_runs_no_expiry`, with the store's clock set.
- `tests/test_sync.py::test_a_change_through_the_synchronous_handle_is_recorded`. `tests/test_params.py`: the keyword on the twelve methods. `tests/lint/test_code_shape.py`: `vfs.storage.session_changes` imports nothing above its rung.

No test reads a clock: statements, rows and lock states are counted.

## Scope

In: the files of decision 14, and their tests.

Out:

- **Everything that undoes a change:** the walk, the grouping by entry, the check that nobody else changed a file, what is answered for a destroyed entry, whether an edge is put back, the public call and its rights. Part 10.
- **What a rewind's own changes are filed as,** and any column that marks them. Part 10 adds what its walk needs.
- **The turn,** its id and its counter. Part 6.
- **The stamps of what a session read.** Part 5.
- **A session's folder,** and its ending. Part 3.
- **A job a session started.** Whether its later changes carry the filing is the jobs' spec's; this part binds the filing only around a handle's forwarded call.
- **A sweep of rows under a name with no session** (decision 8). It would be a spec of its own: it needs a way to tell one life of a name from the next.
- **A read of the record by entry or by call.** Spec 2's call log answers who changed a file.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md),** under "Rewind": a session's changes are recorded on the mount they were made on, in the same transaction, so a change and its record cannot part; a change is refused when the session is no longer stored.
- **[How jobs, sessions and turns fit together](../../documentation/explanation/how-jobs-sessions-and-turns-fit-together.md):** where each thing a session keeps lives, with this record on the mount.
- **[The storage reference](../../documentation/reference/python-api/storage.md):** the trait `session_changes`, the keyword `filing` on the twelve methods, and that a storage without the trait refuses a session's changes.
- **`documentation/maintainers/kernel-store.md`:** the one record of a session that is not in the store, why, and that it is ended by name before the mark.
- **Docstrings.** The module docstring of `rows.py`, for the table; `DatabaseStorage`; `fs.remove_session` and `fs.destroy`, that a session's record of changes is removed from every mount; `AsyncSession`, that its changes are recorded and are refused once the session is not stored.

## Earlier decisions this reverses

- **The rewind's spec, decisions 1, 3 and 4:** a change row was a kernel record, in `vfs_session_changes` of the kernel store under a session's key, written after the change committed. Reversed by the plan's ruling 4. The table keeps its name and moves to the mount.
- **The rewind's spec, decision 2, in part:** its fact was named `Change`, which the tree has since given to another type; its kinds `revived` and `bumped` are dropped; it reported a `vid` before and after, where this part keeps the entry's id and its two versions.
- **The rewind's spec, decision 18, in part:** it kept no record of an edge. This part records one. Whether a rewind puts an edge back stays part 10's.
- **[Part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), decision 13, in part:** the destroyer `"sessions_expired"` is replaced by the routine of decision 11. Part 2 is a draft and is not built.

## Not checked

- **Part 6, part 3, part 5 and part 10 were not read;** they were being written beside this part. The turn is relied on only in the shape stated under Builds on. Whether part 5 already reads the kernel store before a change through a session, so that decision 7's read could share its transaction, is not known.
- **Spec 2's code was read on its branch, not run.** That its wrapper in `session.py` can carry a second scope was read from the branch at `5cb56242`.
- **No statement was run through the builders.** The probes ran the table's statements as text and through `bulk_insert`, and ran the public verbs on `dev`; no note was collected, because nothing is built.
- **The version a replaced file's tombstone holds after a move with `replace=True`** was not read; the row keeps whatever the builder wrote.
- **Whether a move rewrites `mime_type`** was not read. `mime_before` is kept only for `written`.
- **The plans were read on Postgres 16 alone,** of the versions 15 to 19 the deployment names, and on SQLite 3.53.1.
- **SQLite under two writers** was not run for the ending. One writer holds the file, so an ending's chunk and a change never overlap there.
- **The generic floor's statements** were not run on any engine; no engine leg tests the floor.
- **A wire backend** that would carry `filing` to a far side does not exist in the tree.

## One line

Each entry a session changes gets one row in `vfs_session_changes` on its mount, written by the change's own transaction with the session's name, the turn and the entry's version before, read newest first through one index, and removed from every mount before the session's row is marked.
