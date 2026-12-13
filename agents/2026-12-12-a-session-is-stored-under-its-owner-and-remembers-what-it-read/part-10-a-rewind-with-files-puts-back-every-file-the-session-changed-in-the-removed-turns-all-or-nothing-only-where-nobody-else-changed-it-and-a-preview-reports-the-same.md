# `rewind(before_turn=, files=True)` puts back every file the session changed in the removed turns, all or nothing, only where nobody else changed it since, and `preview=True` reports the same and changes nothing

A draft, written on 2026-12-13 against `dev` at `63e83d8d`; no file under `src/`, `tests/`, `crates/` or `documentation/` differs between that commit and `91200d6f`, the checkout it was written on. It is not reviewed, and nothing is built. It is part 10 of [the plan for spec 4](plan.md), of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), decisions 5 to 18, under the plan's rulings 4 and 7 and the plan's ruling that a rewind that puts files back is all or nothing. It holds no open choice. One probe was run for it: [its output](probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine_output.md), by [this probe](probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py), on SQLite and Postgres 16. It rests on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) as amended at `c22d288a`, [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md) and [part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md) as amended at `e5452672`, [part 7](part-7-a-rewind-removes-the-named-turn-and-every-later-one-with-what-they-were-shown-puts-the-shell-where-the-last-kept-turn-left-it-and-changes-no-file.md) at `b0fc460d`, [part 8](part-8-a-fork-copies-the-turns-before-the-cut-shares-every-file-and-carries-what-was-shown-and-the-shells-state-only-to-people-who-were-all-in-the-session.md) at `b21a75ef`, and [part 9](part-9-every-entry-a-session-changes-is-recorded-on-the-mount-in-the-changes-own-transaction-with-what-it-was-before.md) at `36366b21`, all drafts, and on the verbs of `dev`, which are built.

## The outcome wanted

- A host whose user edits message 5 and asks for the files back calls `await session.rewind(before_turn="msg_5", files=True)`. Every file the session wrote, made, moved, deleted, restored or changed the mode of in `msg_5` and later turns is as it was before `msg_5`, and the session then remembers what it remembered before `msg_5`, as part 7 has it.
- It is all or nothing. When any one entry cannot be put back, because somebody else changed it since the session's last change, because something else stands where it must go, because it was destroyed, or because the session's authority may not change it, nothing is put back, the memory is not rewound, and `rewind` raises with a report that names every such entry and why.
- `preview=True` with `files=True` returns the same report, every entry with the status it would end with, and changes nothing anywhere.
- Each body put back is a new version of the file; nothing is destroyed, and the trash keeps what the rewind took away.
- A policy sees one `RewindStep` for the whole rewind, and the storage judges every step as the session's authority.
- Edges, rights, anything outside vfs, and changes made without a session are not put back; the answer counts the edge changes left.

How it is seen: a session that wrote `/notes/a.md` in `msg_5`, made `/notes/b.md` in `msg_6` and moved `/src/x.py` to `/src/y.py` in `msg_7` calls `rewind(before_turn="msg_5", files=True)` and gets `Rewind(before_turn="msg_5", turns=3, stamps=4, files=<3 rows>, edges=0)`. `files.rows` holds `/src/x.py` `created`, `/notes/b.md` `deleted` and `/notes/a.md` `updated`; `/notes/a.md` reads what it read before `msg_5`; `/notes/b.md` is in the trash; and the session's next edit of `/notes/a.md` is held to the version it now has.

## Builds on

- **Part 9, a draft, "Fit to build" at its fourth round.** Its decision 2, the table `vfs_session_changes` on the mount, its eighteen columns from `id` to `context_before`, and its one index `ix_vfs_session_changes_life (life, turn_number, id)`; its decision 3, a row for each entry whose version a change set or ended, with the ten words of `what`, and "An entry beneath a moved, deleted or restored root has no row" and "Nothing is written ... for a write that leaves the body as it was" or for "the version a parent directory gains"; its decision 4, `recorded`, `ChangeNote`, `notes_of`, and "Every row of an insert carries the same 18 keys"; its decision 5, the keyword `filing`, the trait `session_changes`, and `Filing(life, turn_number, stands)`; its decision 6, the kernel files a change under part 6's label, read in `_call_storage`, and "No second carrier is bound"; its decision 7, a change through a session is refused where the storage keeps no record; its decision 8, the life's point and the confirm; its decision 9, `SupportsSessionChanges.session_changes(*, life, from_turn, after, limit)` in `src/vfs/storage/protocol.py`, by turn newest first and inside a turn by `id` newest first, `CHANGES_PAGE` 500 and `CHANGES_PAGE_MAX` 5,000, a keyset of `(turn_number, id)`, and "The read is of one mount. ... How a reader walks several mounts is part 10's"; its decision 12, a destroy removes none of the record, and "What a rewind answers for such a row is part 10's"; its decision 13, the schema format moves by one. Its Scope gives this part "Everything that undoes a change" and "What a rewind's own changes are filed as, and any column that marks them. Part 10 adds what its walk needs."
- **Part 7, a draft, not reviewed.** Its decision 1, `rewind(*, before_turn)` on `AsyncSession` and its twin, "Every argument is a keyword, so part 10 adds `files: bool = False` and `preview: bool = False`"; its decision 2, the frozen keyword dataclass `Rewind(before_turn, turns, stamps)` in `src/vfs/session_records.py`, to which "Part 10 adds `files`"; its decision 3, the one `commit` of `rewind_turns(store, transaction, ref, before_turn)`: the hold `FOR UPDATE`, the cut by turn id, the delete of stamps and of turns at `n` or more; its decision 5, "Part 9's records stay for part 10, which reads them by `turn_number >= n`"; its decision 7, `live_numbers`, and "Part 9's records and the call log are not tested"; its decision 8, a change through a handle whose turn was removed is refused `vfs.not_found`; its decision 9, a rewind to a turn the session does not have is refused `vfs.not_found`; its decision 13, a call that manages a record returns a plain value and raises.
- **Part 6, a draft amended to answer its first review.** Its decision 3, `turn_counter`, never lowered, so a removed number is dead for good; its decision 7, the label `SessionLabel(owner_id, id, turn_id, turn_number)` bound by `session_scope` around each call a handle forwards; its decision 8, `NO_TURN`, 0.
- **Part 5, a draft amended to answer its first review.** Its decision 4, `write_stamps(store, transaction, rows)`, which resolves, drops a row of a dead number, deletes the path's stamps of a higher number and upserts; its decision 5, `Stamp(vid, request_key, held)` and `current_stamps(store, transaction, session_key, paths)`, the stamp stored last, read by one statement a chunk of paths.
- **Part 2, a draft, "Fit to build" at its seventh round, as amended at `c22d288a`.** Its decision 8, `life_of(store, transaction, scope)`, "`find` for a row's `life`", which returns `None` for a session that is not stored, the words "the session is not stored: it was removed or it expired; make it again with fs.session", and a row "closing (decision 12), or forming (part 8)" read as not stored by a read that asks `removed_at IS NULL`; its decision 16, how a call that manages a record raises.
- **Part 8, a draft, "Fit to build" at its second round.** Its decision 15, "A rewind of the fork reads the record by the fork's life ... so it puts back only what the fork changed and never what its parent changed", and its review's L6: "Part 10's landing writes the rewind test", `tests/base/test_session_fork.py::test_a_rewind_of_the_fork_puts_back_only_what_the_fork_changed`.
- **Part 3, a draft.** A handle's calls carry the handle's authority, which holds the right on the session's folder.
- **The verbs of `dev`, built.** `write`, `delete`, `restore` and `move` take `if_vid` and `if_vids` (`src/vfs/base.py:1193`, `:1403`, `:1469`, `:1813`); `delete` takes `cascade`, true by default (`base.py:1408`); `restore` brings back "the newest deleted entry at a path" (`base.py:1481`); `chmod` takes no precondition (`base.py:1949`); `read(version=)` reads one path (`base.py:961`). A vid is a keyed digest of an entry and a version, minted by the storage and never taken apart (`src/vfs/vid.py:1-20`). `Change`, the row every changing verb answers with, has a `status` of `created`, `updated`, `unchanged`, `deleted` or `destroyed` (`src/vfs/models/entry.py:695-713`); `Rows` is the generic answer (`src/vfs/results/envelope.py:566`), and an `Outcome`'s `ops` is a tuple of words (`envelope.py:176`).
- **The kernel's policy seam, built.** `STEPS` maps each op to its step class (`src/vfs/steps.py:787`); `Step` carries `verb: ClassVar[Op]` (`steps.py:255`); `Mutation` is the base of every write-gated step (`steps.py:290`). A policy's covered classes are derived from `STEPS.values()` (`src/vfs/decisions.py:340`), checked against `_ALL_STEP_TYPES` (`decisions.py:35`, `:296`), and found by `PolicySet.for_op` (`decisions.py:209`). `decisions.within(fs)` marks inner calls (`decisions.py:268`), for which `_admit` skips the policies and the rights proof and the storage still judges (`base.py:2583-2584`); `consulting(fs)` marks a policy being asked (`decisions.py:279`); `judging.judge(step, policies)` and `judging.policy_refusal(op, step, verdict, answer=)` (`src/vfs/judging.py:43`, `:103`); `admits_refusal(mount, op, who, arguments)` proves one mount's part of a call without running it (`src/vfs/mounts.py:420`). The system authority is asked no policy (`base.py:2588-2590`).
- **The storage's version read, built and private.** `DatabaseStorage._read_versions(targets, authority)` takes `VersionReadTarget(path, version, columns, verify)` and answers the newest stored body at or below each version, judged at `read` (`src/vfs/storage/backends/database/backend.py:397`, `src/vfs/storage/backends/database/version_reads.py:44-51`), in pages of `BLOB_PAGE_BYTES`, 8 MiB (`src/vfs/storage/backends/database/dialects.py:86`).

## Terms

- **The cut.** The turn named by `before_turn`, numbered `n`. A removed turn is numbered `n` or more.
- **The record.** Part 9's rows of the session's life on every mount.
- **A group.** The rows of one entry on one mount, oldest first by `id`.
- **A rewind's row.** A row a step of a rewind wrote, which carries `undoes` (decision 9).
- **A segment.** A rewind's row and every row of its group from the row it undoes to itself: changes already undone, which need nothing.
- **The chain.** A group with its segments taken out: the rows still to undo, each segment standing as one link from its oldest row's `version_before` to its newest row's `version_after`.
- **Continuous.** A chain in which each link starts where the one before it ended: for a file, a `version_before` equal to the earlier `version_after`; for a directory, the same path and the same liveness.
- **The plan.** Every step the rewind would send, in order, with the reads that check them, made before any step is sent.
- **A step.** One undo of one entry by one verb. **A batch** is one call of that verb with several steps.
- **Put back.** An entry is put back when it stands where, and as, it stood before its chain's oldest row: at that path, live or deleted as it was, and for a file with the body, the type and the bit it had.
- **A block.** A reason one entry cannot be put back, found by the plan; one block stops the whole rewind.
- **A holding name.** `<name>.vfs-rewound-<id>` beside a made entry, where `<id>` is its `made` row's `id`.

## What the code does today

Checked at `63e83d8d`, and by [the probe](probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine_output.md) on both engines.

- **No rewind exists,** and no file is put back by anything. Part 9's record and part 7's `rewind` are drafts.
- **A move back onto a path a delete left is served.** A deleted row holds no name (`src/vfs/storage/backends/database/staging.py:17-22`; the name keys at `src/vfs/models/rows.py:476-483`). Run on both engines: `/a/doc.md` moved to `/a/doc.bak`, a new `/a/doc.md` written, deleted held to its vid, and `/a/doc.bak` moved back held to its vid: `/a/doc.md` was created at v3 and read its first body.
- **A restore by path takes the newest deleted entry there.** Run on both engines: with E1 deleted at `/b/f.md`, then E2 written there and deleted, a restore held to E1's vid was refused `vfs.conflict`, and one with no vid brought back E2. With E2 first moved to a holding name beside it and deleted there, the restore held to E1's vid brought back E1's body.
- **A `chmod` has no precondition, and a write does.** Run on both engines: a write of the same body with the bit cleared, held to the vid a `chmod` left, answered `updated` at a new version with the bit cleared, and sent again answered `unchanged`.
- **A made directory can be deleted with `cascade=False` once what was made in it is deleted.** Run on both engines: a directory holding only a deleted row was deleted; one holding a live file was refused `vfs.not_empty`.
- **What a walk of 10,000 entries sends through the public verbs,** run on both engines, every call the system authority's:

| Step | Statements a batch of 1,000 | SQLite, ms a batch | Postgres 16, ms a batch |
|---|---|---|---|
| `write(entries=, if_vids=)`, a body put back | 9 | 235 to 561 | 940 to 1,443 |
| `delete(paths=, if_vids=)`, a made file | 4 | 88 to 109 | 186 to 511 |
| `restore(paths=, if_vids=)`, a deleted file | 6 | 138 to 413 | 299 to 481 |
| `move(moves=, if_vids=)`, a moved file | 12,005 | 12,133 | 12,763 |
| `move`, batches of 25 | 305 | 186 to 553 | 210 to 679 |

- **The move builder sends about twelve statements for each moved file:** for 1,000 moves, 3,001 reads of entries, 2,001 more, 2,000 reads of grants, 3,000 updates of entries, 1,000 of edges and 1,000 of segments, besides the mount's lock row. The write, the delete and the restore send a fixed number a batch.
- **The body read.** `_read_versions` of 10,000 small earlier bodies was 3 statements on both engines, 1,374 ms on SQLite and 2,549 ms on Postgres.
- **What waits on a batch.** While one batch of 10,000 deletes ran, 1,059 ms on SQLite and 1,723 ms on Postgres: a read and a `stat` of other files answered before it ended on both; a plain read on another SQLite connection answered in 0.9 ms; on SQLite a write and a move of other files waited for it, and a writer allowed 200 ms was refused `database is locked`; on Postgres a write of another file answered at 460 ms, and a move waited on the mount's lock row, `transactionid ShareLock` behind `SELECT vfs_lock.id`, until the batch committed.
- **The planned page describes the source's design** (`documentation/reference/planned-api/sessions-and-turns.md:103-141`): `rewind(*, before, files=False, preview=False)`, a rollback that puts back what it can and warns of the rest, the reasons `changed`, `not_there`, `gone`, `path_taken`, `not_empty`, `no_version` and `partly`, "`Rewind.files` is a result", and "A rewind with files is one step, `RewindStep`, to your policies, and one job if it is interrupted".

## The problem

A user who throws a message away wants the files back as well as the conversation: the agent's edits, the files it made, the files it moved and deleted. Part 7 rewinds the memory and changes no file; part 9 records every entry a session changes, with what it was before, in the change's own transaction. Nothing reads that record back into the files.

The plan rules that a rewind that puts files back is all or nothing, and that it puts an entry back only where nobody else changed it since. It leaves three questions to this part: how a made entry that stands where an older step needs the path is moved aside; whether a rollback is one step to a policy; and what a destroyed version costs a rollback. Part 9 leaves two more: how a reader walks several mounts, and what a rewind's own changes are filed as. And this part must say how the walk and the memory are ordered and committed, what a walk of 10,000 entries costs, and what a crash or a cancel part way leaves.

## Decisions

### 1. `rewind` takes `files` and `preview`, and a rewind with files plans, proves, asks once, walks, and then rewinds the memory

**Decided 2026-12-12** (the plan's ruling 7, and its ruling that a rewind with files is all or nothing).

```python
async def rewind(self, *, before_turn: str, files: bool = False, preview: bool = False) -> Rewind: ...
```

- **On `AsyncSession`, and `Session.rewind` takes the same keywords,** as part 7's decision 1 has it. A call that passes neither new keyword is part 7's rewind, unchanged.
- **`preview=True` with `files=False` is refused** `vfs.invalid` and raises `ValidationError`, "preview=True shows what files=True would put back; pass both", before any statement.
- **The order of a rewind with files:**
  1. `check_turn_id(before_turn, op="rewind")`, as part 7 has it.
  2. One `query` of the kernel store: part 2's `find` and `life_of` for the handle's ref, and the cut's number `n` by `uq_vfs_session_turns_id`, as part 7's step (b) reads it. No row is part 2's `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session"; no turn is part 7's `vfs.not_found`. Nothing is locked.
  3. The plan (decisions 3 to 6), from the record of every mount and one read of each mount's entries.
  4. The rights proof of every batch (decision 8). A refusal is a block.
  5. When `preview` is true: return the report (decision 12). When the plan holds a block: raise with the report (decision 7).
  6. One `RewindStep` to the policies, for a caller that is not the system authority and when some policy covers it (decision 10). A denial raises.
  7. The walk (decision 11), batch after batch, each in its own transaction on its own mount.
  8. Part 7's one `commit` of the memory, with the move of the kept stamps added to it (decision 13).
- **Who may call it** is whoever holds the handle, as part 7 has it, and every step is judged by its storage as the handle's authority (decision 11), so a rewind changes only what that authority may change.
- **It is not routed and leaves no row in the call log,** as part 7 has it. Its steps are ordinary calls of the kernel's verbs and are logged as they are.

Reason: the plan's rulings, and the order that makes all or nothing true wherever vfs can know it. The files go first and the memory last: were the memory rewound first, a walk that then stopped would leave a session whose cut can no longer be named, since the cut's turn id is removed with it, and the files could not be asked for again.

### 2. `Rewind` gains `files`, a `Rows[Change]`, and `edges`, and the report has one row for each entry put back and one error for each block

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class Rewind:
    before_turn: str
    turns: int
    stamps: int
    files: Rows[Change] | None = None   # None when files=False
    edges: int = 0                      # edge changes in the removed turns, which are not put back
```

- **`files` is a `Rows[Change]`,** with `ops=("rewind",)`. Part 7's decision 2 names the field `Result`; `dev` has no type of that name, and every changing verb answers with `Rows[Change]` (`envelope.py:566`, `entry.py:701`), so the report is read as a batch write's answer is.
- **One row for each entry put back,** in the order of the walk, with the entry's `path`, `kind`, `version` and `vid` as they are after the rewind, and a `status`:

| The entry ends | `status` |
|---|---|
| in the trash | `deleted` |
| live at a path it was not live at before the rewind: brought back, or moved back | `created` |
| live where it was, with its earlier body, type and bit | `updated` |
| as it already was | `unchanged` |

- **One error for each block,** at the entry's path where the plan found it, `severity` error, `retryable` false, `data["vfs.rewind"]` holding `reason` and the `what` of the chain's rows:

| `reason` | Kind | Words |
|---|---|---|
| `changed` | `vfs.conflict` | `It changed after this session's last change in these turns, so nothing was put back.` |
| `not_there` | `vfs.not_found` | `Nothing is where this session left it, so nothing was put back.` |
| `gone` | `vfs.not_found` | `It was destroyed, so it cannot be brought back and nothing was put back.` |
| `path_taken` | `vfs.exists` | `Its earlier path holds something this session did not put there, live or in the trash, so nothing was put back.` |
| `not_empty` | `vfs.not_empty` | `This session made the directory, and it now holds entries the session did not make, so nothing was put back.` |
| a missing right | as `admits` gives it | as `admits` gives it |

- **The source's `no_version` and `partly` are dropped.** `partly` named an entry put back as far as another caller's change, which all or nothing does not do; that entry is `changed`. `no_version` named a body no longer kept, which on `dev` happens only to an entry that was destroyed, which is `gone` (decision 14).
- **`edges`** counts the `edge_made`, `edge_changed` and `edge_removed` rows of the removed turns on every mount (decision 15). It is 0 when `files` is false, since no record is read.
- **No kind is new.** A policy's denial is `vfs.permission_denied.policy` (`result_errors.py:126`).
- **A rewind that is refused raises** `exception_for_kind` of its first error's kind (`src/vfs/exceptions.py:90`) with the report as its `result`, and returns nothing, as part 7's decision 13 has it.

Reason: a list of rows and errors already has a type, and a host already reads it after a batch write. The plan's ruling makes every block a reason to stop, so each is an error and not a warning.

### 3. The plan reads the record of every mount that keeps one, by the session's life, from the cut's number, all of it, before any step

- **Which mounts.** Every mount of the file system whose storage declares part 9's trait `session_changes`, in the order of their paths. A mount that does not declare it has no row of the session, since part 9's decision 7 refuses a change through a session there.
- **The read.** For each mount, `session_changes(life=life, from_turn=n, after=cursor, limit=CHANGES_PAGE_MAX)` until a page has no cursor: one statement of one index range a page, newest first (part 9, decision 9). 10,000 rows are 2 pages.
- **Removed turns are read with the rest.** A turn a rewind without files removed still has its rows, and a number is never given twice (part 6, decision 3), so a row of a dead number at or above `n` can belong to no other turn. A later rewind with files to before it puts those changes back with the rest. Reason: the files are to be as they were before the cut, and those changes came after it.
- **Each mount is planned alone.** An entry and every path it held belong to one mount, so no step on one mount waits on a step on another. The plan of every mount is made before the first step on any.
- **The record is the life's alone.** A fork reads its own life (part 8, decision 15) and never its parent's, and the parent never the fork's.
- **The plan holds every row in memory,** about 500 bytes a row with its paths. A session whose removed turns changed 10,000 entries plans in about 5 MB; one that changed a million plans in about 500 MB. This is the profile of this design and not a limit: the direction for a session of that size is a plan made and walked per mount, with each group read from part 9's index by entry, and nothing in this part depends on holding every mount at once.

Reason: all or nothing can only be judged from the whole plan, and part 9's read is one index range of the life, in pages bounded by its cap.

### 4. Rows are grouped by entry, a rewind's rows fold what they undid, and the chain must be continuous and end where the entry stands

- **Group** the rows of one mount by `entry_id`, oldest first by `id`, whatever order the pages came in: `id` is the order the rows were written on the mount, and a handle left in an earlier live turn can change a file after a later turn did. Edge rows are counted and set aside (decision 15).
- **Fold.** Walking a group from its newest row, a row whose `undoes` is `j` makes a segment of itself and every row of the group with an `id` from `j` to its own. What is left, with each segment standing as one link, is the chain. Reason: a rewind's step closes the rows it undid (decision 9), so a rewind run again after a stop, or a later rewind to an earlier turn, does nothing for what is already undone.
- **Continuous.** For a file, each link's `version_before` equals the `version_after` of the link before it. For a directory, each link starts at the path and the liveness the link before ended at; its version is not compared, because a child changed by anyone moves it and part 9 records no parent's version. A gap is a change between two of the session's own that the record does not hold: another caller's, or the session's own made without a session. The entry is `changed`.
- **Where it stands.** The plan reads each entry once (decision 6). A file must stand at the path and the version its chain's newest link ended at, live or deleted as that link left it; a directory at that path and liveness. A file at another version is `changed`; an entry at another path, or at none, is `not_there`; an entry the mount no longer holds is `gone`.
- **A chain whose rows are all in segments needs nothing,** and is reported `unchanged` with the entry as it stands.

| How a link is judged | Verdict |
|---|---|
| By the body's hash | Rejected. Another caller who wrote the same body changed the file, and the session's guard is the version, never the body. |
| By the version, for every entry | Rejected for a directory. A directory's version moves with every child anyone makes, and the record holds no row for it. |
| By the version for a file and by the path and the liveness for a directory | Chosen. |

Reason: a vid names one entry at one version, versions only go up, and so a version that matches means nobody has changed the entry since.

### 5. The walk undoes the rows of every chain together, newest first, and puts a file's body back once

| `what` | The step |
|---|---|
| `made` | `delete` at the path, held to the entry's vid; a directory with `cascade=False` and no vid; under a holding name when decision 6 says so |
| `written` | nothing of its own; the body is put back once, below |
| `mode` | nothing of its own; the body is put back once, below |
| `moved` | `move` from `path` to `path_before`, held to the vid |
| `deleted` | `restore` at `path`, held to the vid of the deleted row |
| `restored` | `delete` at `path`, held to the vid; a directory with `cascade=True` |
| `destroyed` | none: a block, `gone` (decision 14) |

- **Which vid.** An entry's first step is held to the vid `find_entries` read for it; each later step on the same entry to the vid the step before answered.
- **The order.** The rows of every chain of a mount that are in no segment, taken together, are walked from the newest `id` to the oldest. Reason: the session's changes happened in an order in which each was possible, and at each row the namespace is as that change left it, so its paths are true; the reverse is an order in which each undo is possible, as far as the session's own entries go. A directory moved after its files were edited is moved back first, and each file is then at the path its row names; a swap of two files through a third path is undone through the same path.
- **The body.** Take the oldest `written` or `mode` row of a file's chain in no segment. The body wanted is the one the file held at that row's `version_before`, with that row's `mime_before` and `executable_before`. It is one `write` held to the vid, placed in the walk at that row: after the undo of every newer row of the entry. When the chain's oldest row is `made`, no body is written. Reason: a file written 1,000 times in the removed turns is put back by one write, and a `mode` row is put back by the same write, since `chmod` takes no precondition and a write of the same body with the bit of before does, as run.
- **A body read.** Before a batch of writes, the bodies are read by part 9's protocol's `read_versions` (decision 6) at the path each file is at then, at its `version_before`. A batch of writes is cut where the bodies read reach `BLOB_PAGE_BYTES`, or at one body when it is larger.
- **A batch** is a run of steps next to each other in the walk that use the same verb with the same keywords and touch different entries: `write(entries=, if_vids=)`, `delete(paths=, if_vids=, cascade=)`, `restore(paths=, if_vids=)`, `move(moves=, if_vids=)`. It is cut at `REWIND_BATCH`, 250 entries, and a batch of moves at `REWIND_MOVE_BATCH`, 10 (Cost says why).
- **A directory's step carries the vid read just before it.** The walk's own earlier steps inside a directory move its version, so before a batch that moves, deletes or restores a directory the walk reads each such directory's vid by one batch `stat` of their paths, judged at `list`, and checks that it stands at the path and the liveness the plan expects. A made directory is deleted with `cascade=False` and no vid, as an emptied directory is; `not_empty` guards it.

| How to order | Verdict |
|---|---|
| Work out each entry's net change and sort the entries | Rejected. A row's paths are true only at the moment of its change: a directory moved later makes every earlier path beneath it false, and a swap of two files is a cycle. |
| Undo every row, newest first, a body write for each | Rejected for bodies: 1,000 appends would be 1,000 writes, each keeping a whole body. |
| Undo every row that moved, made or removed something, newest first, and put each body back once | Chosen. |

Reason: the source's decision 6, which this part keeps whole.

### 6. A made entry is deleted under a holding name only where a later step restores another entry at the same path, and the plan's reads check every step before any is sent

**Decided 2026-12-13** (the plan's first question to this part).

- **A made entry is deleted where it stands,** and the trash shows it at its own path, with one exception.
- **The exception.** When the undo of a `made` row at path `p` would leave its deleted row at `p`, and a later step of the walk, an older row, restores another entry at `p`, the step is two: move the made entry from `p` to its holding name beside it, held to its vid; then delete it there, held to the vid the move answered. Reason: a restore brings back the newest deleted entry at its path (`base.py:1481`), so a made entry's deleted row at `p` would stand in front of the older entry the session deleted there, and the restore held to that entry's vid would be refused, as run; under the holding name it stands nowhere near.
- **A move back onto a path the walk's own delete left needs no holding name.** A deleted row holds no name, and the move is served, as run on both engines. The source's decision 8 rested on "A tombstone holds its path, and a move onto it is refused", which `dev` does not do.
- **A holding name that cannot be used blocks.** A holding name longer than `MAX_SEGMENT_LENGTH`, a holding path longer than `MAX_PATH_LENGTH`, or a holding path that holds anything live is `path_taken` on the made entry.
- **A path held by an entry the session did not make is never cleared.** The entry that needed it is `path_taken`.
- **The plan's reads,** for each mount, through two methods added to part 9's `SupportsSessionChanges`, judged as the handle's authority:

```python
# src/vfs/storage/session_changes.py
class EntryNow(NamedTuple):
    entry_id: str
    path: str               # the path the row stands at, as the storage holds it
    kind: str
    version: int
    vid: Vid
    before_vid: Vid         # the vid minted for this entry at the version asked
    deleted: bool
    newest_at_path: bool    # a deleted row: whether no later deleted row stands at its path
    live_children: int      # a live directory: how many live entries are directly beneath it

class PathNow(NamedTuple):
    path: str
    entry_id: str | None    # the live entry at the path, or None
    vid: Vid | None

# src/vfs/storage/protocol.py, on SupportsSessionChanges
async def find_entries(self, *, entries: Sequence[tuple[str, int]], paths: Sequence[str], authority: Authority | None = None) -> tuple[dict[str, EntryNow], dict[str, PathNow]]: ...
async def read_versions(self, *, targets: Sequence[VersionReadTarget], authority: Authority | None = None) -> Rows[EntryRow]: ...
```

- **`find_entries`** answers each entry named by its id and a version, the `version_before` of its chain's oldest row, or its version now when that row is `made`, live or deleted, with the vid it has now and the vid it had at the version named; and each path named with the live entry there. It is four statements for each membership chunk, `membership_budget(profile, parameter_budget)` keys, each on an index the table has: the entries by `entry_id`; for each deleted one, whether a later deleted row stands at its path, by `ix_vfs_entries_trashed_path` (`rows.py:507`); the live entry at each path, by `LIVE_PATH_INDEX`; and the live children of each live directory, one grouped count by `LIVE_CHILDREN_INDEX (parent_id, name)` (`rows.py:503`). An entry or a path the caller may not see at `list` is answered as absent, as `stat` answers it. No body is read. The entry id is the storage's and part 9's, and crosses no public seam.
- **`read_versions`** is `_read_versions` made a method of the protocol, unchanged.
- **The paths named** are every path a step would put an entry at: each `path_before` of a `moved` row, each holding path, and each path a `restore` brings an entry back to.
- **What the reads check before any step:** decision 4's continuity and place for every chain; that each path a step puts an entry at holds nothing live, or holds an entry an earlier step of the walk takes away; that each entry a step restores is the newest deleted row at its path, or is made so by an earlier step of the walk taking away the deleted rows in front of it; and that each made directory's live children are all entries an earlier step of the walk takes out of it. A check that fails is a block.

Reason: the source's decision 8, kept where `dev` needs it and dropped where it does not; and decision 7's all or nothing needs every block found before any step.

### 7. All or nothing: a block found by the plan stops the whole rewind, and nothing is changed

**Decided 2026-12-12** (the plan's ruling that a rewind that puts files back is all or nothing).

- **One block on any mount stops everything.** No step is sent on any mount, no policy is asked, the memory is not rewound, and `rewind` raises with the report: every block the plan found, on every mount, and no rows.
- **The host's way on** is named in the words of the error the rewind raises: put the entry right and ask again, or rewind the memory alone with `files=False`.
- **What all or nothing covers.** It holds at the plan, where every entry is read and every step is checked before any is sent. Between the plan and a step, another caller can still change an entry; each step's vid then refuses it and the walk stops, as decision 11 says.

| | Verdict |
|---|---|
| Put back what can be, report the rest (the source's decision 10) | Rejected by the plan's ruling: a turn half put back is a state the user did not ask for and the agent never saw. |
| Put back nothing unless every entry can be, checked at the plan, with every step guarded | Chosen. |
| Hold every entry of the plan locked from the plan to the last step | Rejected. A lock other callers need is held for a commit, never for a walk of many batches; and no transaction spans two mounts. |

Reason: the ruling, and the one place where vfs can know every entry at once.

### 8. Every batch of the plan is proven by `admits` before any step, and a refusal is a block

- **The proof.** Before the policy and before any step, the plan proves each batch it will send by `admits_refusal(mount, op, who, arguments)` (`mounts.py:420`), with `who` the handle's authority and the arguments the batch will send. A refusal is a block, with the refusal's own kind and words.
- **Each step is still judged by its storage** when it runs.
- **A preview runs the proof,** so it foresees a missing right.

Reason: under all or nothing a missing right on one file must stop the rewind before anything is changed, and the steps run inside `within(fs)`, where `_admit` runs no proof of its own (`base.py:2583-2584`).

### 9. A rewind's own changes are recorded like any change, filed under the cut's turn, and each closes what it undid with `undoes`

**Decided 2026-12-13** (part 9's Scope: "What a rewind's own changes are filed as, and any column that marks them. Part 10 adds what its walk needs.").

- **Filed under the cut.** The walk binds part 6's label `SessionLabel(owner_id, id, turn_id=before_turn, turn_number=n)` with `session_scope` around its steps, so part 9 files every row a step writes under the session's life and the number `n`. The turn is still live while the walk runs, since the memory is rewound after it. After the memory commit `n` is dead, and its rows are read only by a later rewind to before `n` or earlier, which folds them.
- **The column.** Part 9's table gains `undoes`, `BigInteger` (`Integer` on SQLite), null: the `id` of the oldest row of the entry's group that the step undid. Every row of an insert then carries 19 keys, and a page of `bulk_insert` holds 1,721 rows at SQLAlchemy's 32,700 binds; a batch of 10,000 notes is still 6 statements.
- **What carries it to the storage.** `Filing` gains `undoes: Mapping[str, int]`, empty by default, the `undoes` of each entry id of one call. The kernel fills it in `_call_storage` from a context variable, `REWIND_UNDOES: ContextVar[Mapping[str, int]]` in `src/vfs/storage/session_changes.py`, which the walk sets around each batch call and nothing else sets. `recorded` writes `filing.undoes.get(note.entry_id)` into each row it makes.
- **Which step carries a mark.** A step that undoes a row carries that row's `id`: a structural step, the row it undoes; the body write, the oldest `written` or `mode` row it puts back; the delete under a holding name, the `made` row. The move to a holding name carries none. Reason: a fold makes a segment only of what is wholly undone; a made entry moved aside and not yet deleted is not, and a run again then moves it back and starts over.
- **A step that changes nothing writes nothing,** as part 9 has it, and so closes nothing. The chain then still holds the rows it would have closed, and a run again plans the same step and finds it `unchanged` again.
- **No call undoes a rewind,** and none is added. Each body a rewind replaced is a version row, and each entry it took away is in the trash.
- **The schema format moves by one,** and a mount of the format part 9 sets is refused at first touch, as part 9's decision 13 does. The tree is pre-release and holds no database to migrate.

| How a rewind's own changes are marked | Verdict |
|---|---|
| Not recorded | Rejected. A file put back would stand at a version its chain does not end at, so a run again after a stop, and every later rewind to an earlier turn, would read it as changed by somebody else. |
| Recorded, with no mark | Rejected. A run again would undo the rewind's own steps and then the session's, twice the steps, and a step that re-made what the rewind took away can meet a path a later turn took and block a rewind that needs no such step. |
| Recorded, with `undoes` | Chosen: a later plan folds what is undone and does nothing for it. |
| The mark carried on part 6's label | Rejected. The label names a turn for every call of a handle; a mark is of one batch of one rewind. |

Reason: the source's decision 15, carried to part 9's record. The context variable is a second carrier beside part 6's label, which part 9's decision 6 does not bind for the life; it carries no part of the life, it is set only around a rewind's batch calls, and the storage reads it only through the one `Filing` part 9 already builds.

### 10. A rewind with files is one step to the policies, `RewindStep`, asked once, after the plan and the proof

**Decided 2026-12-13** (the plan's second question to this part).

```python
# src/vfs/steps.py
@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class RewindStep(Mutation):
    verb: ClassVar[StepVerb] = "rewind"
    before_turn: str
    paths: tuple[Path, ...]   # every path a step of the plan changes: where an entry is and where it goes back to

StepVerb = Op | Literal["rewind"]
KERNEL_STEPS: Final[dict[str, type[Step]]] = {"rewind": RewindStep}
```

- **`Step.verb` becomes `ClassVar[StepVerb]`.** `rewind` is not an op: it is not routed and has no storage call of its own.
- **Its reach** is every path of `paths`, as full paths with their mounts, and **its `subtree` is true,** since a rewind can move, delete or restore a directory with everything beneath it. A policy typed `Mutation` or `Step` sees it, and `step.touches("/contracts")` is true when any entry the rewind changes is at or beneath `/contracts`. A policy typed for one verb, such as `DeleteStep`, is not asked; a host that wants a rewind judged types its policy `Mutation` or names `RewindStep`.
- **The covered classes** are derived from `STEPS.values()` and `KERNEL_STEPS.values()` together, `_ALL_STEP_TYPES` holds both, and `PolicySet.for_step(step_type)` returns `by_step.get(step_type, ())`; `for_op` stays and calls it.
- **When.** After the plan and the proof, when the plan has at least one step and the caller is not the system authority, the rewind builds the step and, when some policy covers it, asks `judging.judge(step, matched)` inside `decisions.consulting(fs)`, once.
- **Denied.** Nothing is put back, the memory is not rewound, and `rewind` raises `vfs.permission_denied.policy` with a report whose errors are `judging.policy_errors(step, verdict)`, the errors `policy_refusal` already builds, made a function of their own.
- **Allowed.** The walk runs inside `decisions.within(fs)`: its steps are not shown to the policies again, and the storage judges the caller's rights on each (`base.py:2583-2584`).
- **Interrupted.** No job exists on `dev`, and a policy answers allow or deny. The spec that builds the job registers a kind for `RewindStep` and says what waits; nothing in this part assumes one.
- **A preview is not shown to the policies.** It changes nothing.

| | Verdict |
|---|---|
| Each step shown to the policies as its own write, delete or move | Rejected. A review policy would ask about a rewind of 300 files 300 times, with the files half put back between answers, which all or nothing forbids. |
| One step, with the whole plan's paths | Chosen. One question, asked before anything changes. |

Reason: the source's decision 13. A policy guards what an agent does; a rewind is the host's act on a user's word, and it is still a change to files, so the policies see it once.

### 11. The walk sends each batch through the kernel's verbs as the handle's authority, each in its own transaction, and a step refused part way stops it

- **Through the kernel's public verbs,** `fs.write`, `fs.delete`, `fs.restore` and `fs.move`, with full paths, as the handle's authority, inside `decisions.within(fs)`, with part 6's label bound to the cut (decision 9). Not through the handle: a step is not held to the session's stamps, makes no stamp, and is not refused by part 7's decision 8, since the cut's turn is still live.
- **Each batch is its verb's own transaction** on its own mount, with what that verb holds: part 9's life's point, shared, and its confirm (part 9, decision 8); on SQLite the mount's one writer for the batch's body; on Postgres the mount's lock row for a delete, a restore and a move, from its first statement to its commit. Nothing is held between batches.
- **Every step is held to a vid** but the delete of a made directory, which `not_empty` guards. A step therefore never lands on an entry that changed after the plan read it.
- **A step refused part way stops the walk.** The batch refused changed nothing, by its verb's own all or nothing on one mount; the batches before it stand. No later batch is sent, the memory is not rewound, and `rewind` raises the kind of the refusal with a report that holds a row for each entry put back and the refusal as its error. Reason: after the plan, the only way to change nothing would be to undo what was put back, and those undos meet the same race and can be refused too; a walk that stops is a state each step's vid made safe, entry by entry, and the same call finishes it.
- **The same call again** reads the record, folds the steps already done (decision 9), and plans what is left. An entry whose step was refused because somebody changed it is then `changed`, a block, and the rewind raises and changes nothing more; the host decides as decision 7 says.
- **The walk does not wait between batches and is not cancelled by this part.** A cancel of the task that runs it is the cancel of whichever batch is in flight, which its transaction rolls back.

Reason: a step is an ordinary change in everything but who asked for it. Rights, the version mint, the index's dirty marks and the chunked builders come with the verbs and are not built twice.

### 12. A preview returns the same report and changes nothing

- **`rewind(before_turn=, files=True, preview=True)`** runs decision 1's steps 1 to 4: the plan, the reads and the proof. It returns `Rewind(before_turn=before_turn, turns=0, stamps=0, files=report, edges=count)`.
- **The report** has a row for each entry the rewind would put back, with the `status` it would end with and the path it would end at; its `version` and `vid` are the ones it has now. It has an error for each block, as the rewind would raise.
- **It changes nothing:** no `INSERT`, `UPDATE` or `DELETE` on any mount or on the kernel store, and no policy is asked.
- **It foresees everything the rewind checks before its first step:** every reason of decision 2's table, a missing right included. It does not foresee another caller's change between it and a later rewind; the rewind's own plan reads everything again.
- **A preview does not raise for a block;** it returns the blocks in its report. It raises only where a rewind with files would raise before its plan: an id that is not a turn of the session, or a session that is not stored.

Reason: a person asked to approve a rewind must be shown what it would do, and a host must be able to ask before it acts.

### 13. The memory is rewound after the files, in part 7's one commit, which also moves each put-back file's kept stamp

- **The order.** After the last batch, part 7's `rewind_turns` runs its one `commit`. Its four statements are unchanged.
- **Two steps are added to the same commit,** after the delete of turns: (e) `current_stamps(store, transaction, key, paths)` of part 5 for the full path of every file the report shows live, by this call or by an earlier try of it whose memory commit did not run; (f) `write_stamps(store, transaction, rows)` of part 5 with one row for each path whose current stamp's `vid` equals the entry's `before_vid` of decision 6: the path, the entry's vid now, no `request_key`, no `held`, and the turn number of the highest live turn below `n`, or 0 when none is. This part writes no statement of its own against `vfs_session_stamps`.
- **Why the stamp moves.** A file put back is the same entry at a later version, so a kept stamp names its earlier vid, and the session would refuse its next change as changed though the file holds exactly what it was shown. The stamp moves only where the kept memory holds exactly the state put back; a session that last saw another state keeps its stamp, and its next change is refused until it reads the file.
- **In the same commit,** so that no reader sees the memory rewound and the stamps not moved, and the session's row is held `FOR UPDATE` by the commit's first statement as part 7 has it, which orders every writer of the session's records and no reader.
- **A rewind whose plan holds no step** runs this commit at once.
- **A turn started while the walk runs** has a number above `n`, and the commit removes it with its changes left in the files. A host runs one rewind of a conversation at a time and starts no turn while it runs, as it runs one turn at a time.

| How the stamps are moved | Verdict |
|---|---|
| One `UPDATE ... FROM (VALUES ...)` joining the paths | Rejected. Run on SQLite with no statistics, its planner put the session's stamps outside the values and scanned the values once a stamp: 18 s for 10,000 paths, where Postgres took 0.7 s. |
| Part 5's `current_stamps` and `write_stamps`, in part 7's commit | Chosen. By the primary key on both engines: the read of 10,000 current stamps took 134 ms on SQLite and 165 ms on Postgres in two statements. |
| In a commit of their own after the memory | Rejected. A stop between the two leaves a stamp that refuses the session's next change of that file once. |

Reason: the source's decision 14, carried into part 7's commit.

### 14. A destroyed entry blocks, as `gone`, and no version a rewind needs is held back from a destroy

**Decided 2026-12-13** (the plan's third question to this part).

- **An entry the mount no longer holds is `gone`:** a `destroyed` row in the session's own chain, or an entry `find_entries` does not find. It is a block, and with it nothing is put back.
- **What a destroyed version costs a rollback:** the whole rollback, until the host chooses. A destroy at a trash path removes an entry with every version it has, and nothing else removes a version row of a live entry, so the only version a rewind can lack is that of an entry destroyed whole; the rewind then cannot bring that entry back, and under all or nothing puts nothing back. The host rewinds the memory alone with `files=False`, or restores what it can by hand.
- **No hold is placed on the trash,** and a destroy and the retention pass read no session. Reason: a hold would make every destroy read every session's record, to protect a rollback that may never be asked for; a session lives a year after its last use, longer than `trash_days`, and reporting what is gone costs nothing until it happens.
- **A spec that removes or rewrites version rows of live entries must say what it does to a rewind.** None is built.

| A destroyed entry | Verdict |
|---|---|
| Left, and the rest put back | Rejected by the plan's ruling: the user would get the turn back without a file the turn deleted. |
| A block, `gone` | Chosen. |

Reason: the plan's ruling, and part 9's decision 12, which leaves the record of a destroyed entry in place for a rewind to read.

### 15. Edges, rights, sweeps and anything outside vfs are not put back

- **Edges.** An `edge_made`, `edge_changed` or `edge_removed` row is counted in `Rewind.edges` and not undone. An edge has no version and no vid, and `mkedge` and `rmedge` take no precondition, so a step could not be held to the edge the session left; an extracted edge is made again by the next index pass from the file's body, which the rewind puts back. Part 9's columns of the before stay, so a later part can put an authored edge back.
- **Rights.** A grant, a revoke, a posture and a membership write no row (part 9, decision 3).
- **A destroy and the retention pass.** What they removed is gone (decision 14).
- **Mounts** added or removed, and other sessions' stamps.
- **A change made without a session,** through the file system's own verbs with `authority=`, which part 9 does not record.
- **Outside vfs.** A request a tool sent, a message, a process.

Reason: the rule of this part is that a thing is put back only when nobody else has changed it, and that rule needs a version.

### 16. What a crash, a cancel or a race part way leaves

| What stops or races | What is left | What the same call then does |
|---|---|---|
| a block found by the plan | nothing changed | raises again until the block is cleared |
| a policy's denial | nothing changed | asks again |
| a step refused by its vid, a race after the plan | the batches before it put back, each entry whole | plans what is left; the raced entry is `changed` |
| a crash or a cancel inside a batch | the batches before it put back; that batch's transaction rolled back | plans what is left |
| a crash between the last batch and the memory's commit | every file put back, the memory not rewound | finds every chain folded, sends no step, and commits the memory |
| a crash inside the memory's commit | as before the commit | as the row above |
| the session ended while the walk runs | a batch then refused by part 9's confirm, `vfs.not_found` | refused: the session is not stored |
| two rewinds of one session at once | each entry put back once, by whichever step's vid holds | the second is refused at a step, or at its memory commit by part 7's decision 9 when the first removed its cut |
| a turn started during the walk | its changes left in the files, its turn removed | as decision 13 says |

### 17. Where the code lives

- `src/vfs/rewind.py`, new: the plan, the fold, the walk, the report, `REWIND_BATCH`, `REWIND_MOVE_BATCH`, `HOLDING_SUFFIX = ".vfs-rewound-"`. The handle's `rewind` calls it when `files` is true.
- `src/vfs/session_records.py`: `Rewind` gains `files` and `edges`.
- `src/vfs/session.py` and `src/vfs/sync_session.py`: `rewind` takes `files` and `preview`.
- `src/vfs/steps.py`: `RewindStep`, `StepVerb`, `KERNEL_STEPS`, and `_reach_of` and `_subtree_of` for it.
- `src/vfs/decisions.py`: `_ALL_STEP_TYPES` and the covered classes from both maps; `PolicySet.for_step`.
- `src/vfs/judging.py`: `policy_errors`, which `policy_refusal` calls.
- `src/vfs/storage/session_changes.py` (part 9's): `Filing.undoes`, `REWIND_UNDOES`, `EntryNow`, `PathNow`.
- `src/vfs/storage/protocol.py`: `find_entries` and `read_versions` on part 9's `SupportsSessionChanges`.
- `src/vfs/storage/backends/database/session_changes.py` (part 9's): `recorded` writes `undoes`; `find_entries`'s four statements.
- `src/vfs/storage/backends/database/backend.py`: `find_entries`, and `read_versions` in place of `_read_versions`.
- `src/vfs/models/rows.py`: the column `undoes`; the schema format.
- `src/vfs/base.py`: `_call_storage` fills `Filing.undoes` from `REWIND_UNDOES`.
- `src/vfs/kernel_store/turns.py` (part 7's): `rewind_turns` takes the put-back files and runs decision 13's two steps.

## Cost

Costed against the reference deployment of `AGENTS.md`. A rewind with files is a person's act: a user who edits or regenerates a message and asks for the files back. No public measurement of how often that happens exists; as an *assumption*, one in ten prompts is edited or regenerated and one in four of those asks for the files, about 1,000 rewinds with files a day across 150,000 verb calls, most of them over a few entries. The figures below are for the ceiling, a session whose removed turns changed 10,000 entries, as a batch through a session can.

- **Per rewind, before any step.** One `query` of the kernel store for the life and the cut. On each mount: part 9's read, 2 statements for 10,000 rows (8,333 rows in 2 statements, 15 to 22 ms, on a stand-in among 110,000); `find_entries`, 4 statements a membership chunk, one chunk for 10,000; one proof by `admits` for each batch, a read transaction each, 40 for 10,000 entries at 250; one judgement of the policies. No statement grows with the number of entries: each is cut at the membership budget, the record's page or the batch.
- **Per rewind, the walk.** Each batch is a change through a session, so it also pays part 9's read of the life before its storage call and its confirm inside it, one shared advisory lock on Postgres. A batch of writes is 9 statements and 3 more to read its bodies; a delete 4; a restore 6; a move about 12 a moved file. 10,000 bodies are about 40 batches, about 480 statements; 10,000 deletes 160; 10,000 restores 240. 10,000 moves are about 120,000 statements and, as run, about 120 s on either engine. A walk that alternates verbs cuts its batches short, down to one step a call; 10,000 alternating steps are 10,000 calls.
- **Per rewind, after the walk.** Part 7's four statements and part 5's read and write of stamps, by the primary key: 10,000 paths read in 2 statements, 134 ms on SQLite and 165 ms on Postgres.
- **Per rewind, the rows it writes.** One row of part 9's record for each step, about 220 bytes with its index on Postgres by part 9's measure; 10,000 for a rewind of 10,000 entries. They are removed with the session (part 9, decision 10).
- **Per verb call, per file write, per index visit.** Nothing. The column `undoes` is null on every other row and costs a row nothing when null, as part 9 measured of `context_before`; it adds one bind a row to part 9's insert, which keeps 10,000 notes at 6 statements. `_call_storage` reads one context variable a storage call.
- **Locks, and who waits.** No lock is held between batches, and the kernel store is touched only by the first `query` and the last `commit`.

| What is held | For how long | Who waits |
|---|---|---|
| SQLite's one writer, by each batch | the batch's body: a write of 1,000 took 235 to 561 ms, so 250 about 60 to 140 ms; a delete of 1,000 88 to 109 ms; a restore 138 to 413 ms; a move of 25 186 to 553 ms, so 10 about 75 to 220 ms | every writer of that mount's file; no reader: a plain read answered in 0.9 ms, and `read` and `stat` before a batch of 10,000 ended |
| Postgres' mount lock row, by a batch of deletes, restores or moves | from its first statement to its commit: a delete of 1,000 186 to 511 ms, so 250 about 50 to 130 ms; a restore 299 to 481 ms, so 250 about 75 to 120 ms; a move of 25 210 to 679 ms, so 10 about 85 to 270 ms | every delete, restore, move, copy and destroy on that mount, as run; no read, and no write of another file, which answered at 460 ms beside a batch of 10,000 |
| Postgres' row locks, by a batch of writes | to its commit: 940 to 1,443 ms for 1,000, so 250 about 235 to 360 ms | a change of the same files only |
| part 9's life's point, shared, by each batch | to its commit | the ending of this session alone |
| the session's row `FOR UPDATE`, by the memory's commit | that commit | every writer of this session's records; no reader (part 7, decision 4) |

- **The batch sizes come from the hold.** At the peak about 20 calls a second arrive, three in four of them reads, which wait on nothing here. `REWIND_BATCH`, 250, keeps a batch's hold of a lock other writers need near a tenth of a second on both engines; `REWIND_MOVE_BATCH`, 10, does the same for moves, whose builder sends a dozen statements a file. The holds of 250 and of 10 are read from runs of 1,000 and of 25 in proportion, since each verb's work grows with its rows; they were not run at those sizes.
- **Memory.** The plan holds about 500 bytes a row, 5 MB for 10,000; the walk holds at most one page of bodies, `BLOB_PAGE_BYTES`, or one body when it is larger; the report holds one row an entry.
- **What the move builder costs is `dev`'s.** A rewind of 10,000 moves costs what 10,000 moves through the batch verb cost today; a move builder that sent a fixed number of statements a batch would bring it near the cost of a delete, and nothing in this part would change with it.

## Left as it is

- **Part 7's rewind without files,** its four statements, its answer and its refusals.
- **Part 9's record,** but for the column `undoes` and `Filing.undoes`; its read, its ending and its confirm.
- **Every verb's builder, its precondition and its locks.** The rewind sends ordinary calls.
- **The trash, the retention pass and `destroy`.** No hold is added.
- **`chmod`,** which keeps no precondition; a rewind puts a bit back by a write.
- **The planned job.** Its spec registers the rewind's kind when it is built.

## Tests

Written first, each seen failing before the code that passes it, at the layer the behaviour lives.

- **`tests/storage/backends/database/test_session_changes.py`** (part 9's file), on SQLite and on the Postgres leg:
  - `::test_a_row_written_under_rewind_undoes_carries_its_mark_and_others_carry_null`
  - `::test_find_entries_answers_a_live_and_a_deleted_entry_with_its_vid_now_and_its_vid_at_the_version_asked`
  - `::test_find_entries_says_whether_a_deleted_row_is_the_newest_at_its_path`
  - `::test_find_entries_counts_a_directorys_live_children_and_answers_a_path_with_its_live_entry`
  - `::test_find_entries_sends_four_statements_for_10000_entries`, counted
  - `::test_find_entries_answers_an_entry_the_caller_may_not_list_as_absent`
- **`tests/steps/test_rewind_step.py`**, new:
  - `::test_a_policy_typed_mutation_covers_a_rewind_step_and_one_typed_delete_step_does_not`
  - `::test_a_rewind_steps_reach_holds_every_path_and_touches_what_is_beneath_a_directory`
- **`tests/base/test_session_rewind_files.py`**, new, on SQLite, through `fs.session` and a real mount:
  - `::test_a_write_an_edit_and_an_append_are_put_back_by_one_write_of_the_body_before`
  - `::test_a_made_file_and_a_made_directory_go_to_the_trash`
  - `::test_a_deleted_file_is_restored_and_a_moved_file_is_moved_back`
  - `::test_a_file_moved_away_and_replaced_by_a_new_file_comes_back_to_its_path`
  - `::test_a_made_file_where_the_session_deleted_another_is_deleted_under_a_holding_name`
  - `::test_a_chmod_is_put_back_by_a_write_with_the_bit_before`
  - `::test_a_swap_of_two_files_through_a_third_path_is_undone`
  - `::test_a_directory_moved_after_its_files_were_edited_is_moved_back_with_them`
  - `::test_a_file_changed_by_another_caller_blocks_and_nothing_is_put_back`
  - `::test_a_change_of_another_caller_between_two_of_the_sessions_blocks_as_changed`
  - `::test_a_path_taken_by_another_caller_blocks_as_path_taken`
  - `::test_a_made_directory_holding_another_callers_file_blocks_as_not_empty`
  - `::test_a_destroyed_entry_blocks_as_gone`
  - `::test_a_missing_right_found_by_admits_blocks_before_any_step`
  - `::test_a_block_on_one_mount_stops_every_mount`
  - `::test_a_block_raises_with_every_block_and_leaves_the_memory_and_the_files`
  - `::test_a_policy_that_denies_the_rewind_step_stops_everything`
  - `::test_a_policy_is_asked_once_and_the_steps_are_not_shown_to_it`
  - `::test_the_system_authority_is_asked_no_policy`
  - `::test_a_step_refused_part_way_stops_the_walk_and_the_same_call_finishes_after_the_conflict_is_cleared`
  - `::test_a_rewind_stopped_between_the_files_and_the_memory_is_finished_by_the_same_call_with_no_step`
  - `::test_a_later_rewind_to_an_earlier_turn_folds_what_an_earlier_rewind_put_back`
  - `::test_a_rewind_without_files_then_one_with_files_puts_back_the_removed_turns_too`
  - `::test_a_preview_returns_the_report_and_sends_no_insert_update_or_delete`, counted on both stores
  - `::test_a_preview_returns_its_blocks_and_does_not_raise`
  - `::test_preview_without_files_is_refused_invalid`
  - `::test_a_put_back_files_kept_stamp_moves_to_its_new_vid_and_its_next_edit_goes_through`
  - `::test_a_stamp_of_another_state_is_kept_and_the_next_edit_is_refused`
  - `::test_edges_are_not_put_back_and_are_counted`
  - `::test_a_rewind_of_10000_written_files_sends_a_bounded_number_of_statements`, counted by batches and the statements of each, marked `slow`
- **`tests/base/test_session_fork.py::test_a_rewind_of_the_fork_puts_back_only_what_the_fork_changed`,** named by part 8's review L6 and written by this part's landing: a file changed by the parent and another by the fork after the fork, and a rewind of the fork with files that puts back the fork's file and leaves the parent's.
- **The Postgres leg** of `tests/base/test_session_rewind_files.py`: `::test_a_read_and_a_write_of_another_file_answer_while_a_batch_holds_the_mount_lock_row`, counted by the calls that answered before the batch committed, and `::test_a_walk_sends_its_batches_at_the_declared_sizes`.
- **`tests/test_sync.py`:** the twin `Session.rewind` takes `files` and `preview`.

## Scope

- **In:** `files=` and `preview=` on `rewind`; the plan, the fold, the walk, the report, the preview; `RewindStep` and the policy seam's map of kernel steps; `find_entries` and `read_versions` on part 9's protocol; `undoes` and `Filing.undoes`; the move of kept stamps in part 7's commit.
- **Out:** the job and an interrupted rewind (the job spec); a call that undoes a rewind; putting back edges, rights, mounts or anything outside vfs; a cheaper move builder; a diff of what would change; a plan streamed per mount.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md),** "Rewind": `session.rewind(*, before_turn, files=False, preview=False)`; that with files it is all or nothing, raises with every block when any entry cannot be put back, and changes nothing then; the reasons `changed`, `not_there`, `gone`, `path_taken`, `not_empty` and a missing right, with `no_version` and `partly` removed; `Rewind.files` is a `Rows[Change]` and `Rewind.edges` a count; the statuses; that a refused step part way leaves what was put back and the same call finishes; that one `RewindStep` is shown to a policy typed `Mutation` or `RewindStep`, and that an interrupted rewind waits for the job spec.
- **[The how-to](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md)** the planned page links to: a preview first, then the rewind, and what to do with a block.
- **`documentation/maintainers/kernel-store.md`:** that part 7's rewind commit also moves the kept stamps of put-back files through part 5's functions.
- **The glossary:** "rewind" and "step" gain the rewind's one step.

## Earlier decisions this reverses

- **The rewind spec's decision 10,** "A rollback puts back what it can and reports the rest". Reversed by the plan's ruling that a rewind with files is all or nothing. Its `partly` is dropped.
- **The rewind spec's decision 8, in part:** it rested on a tombstone holding its path. On `dev` a deleted row holds no name; the holding name is kept only for a restore at the same path.
- **The rewind spec's decision 15, in part:** its marker of a rollback's id and its `settled` rows. A step's row carries `undoes` alone, and an entry needing no step writes nothing.
- **The rewind spec's decisions 5 and 11, in part:** `find_entries` names an entry by its id inside the storage, not by a vid at a path, since part 9's record holds the id; `Rewind.files` is a `Rows[Change]`, not a `Result`; `no_version` is `gone`.
- **The rewind spec's decision 18, in part:** part 9 records edges, and this part still puts none back.
- **Part 7's decision 1, in part:** "No right is judged and no policy sees a step" holds for a rewind without files; with files, the storage judges every step and a policy sees one.
- **Part 7's decision 2, in part:** the field `files: Result | None` is `files: Rows[Change] | None`.
- **Part 9's decision 6, in part:** a context variable carries the rewind's marks to `Filing` beside part 6's label, for a rewind's batch calls only.

## Not checked

- **Nothing of this part is written.** `find_entries`, the fold, the holding name, the walk and `RewindStep` were not run; the probe ran the verbs a walk would send, as the system authority, and two stand-in tables.
- **The holds at the declared batch sizes** were read in proportion from runs of 1,000 and of 25, not run at 250 and 10.
- **`find_entries` on a table of millions of rows.** Its id read was run only on a table where the ids asked were most of its rows, where both engines scanned it, and 100 ids were read by `ix_vfs_entries_entry_id`; the trashed-path, live-path and children reads were not run.
- **The policy seam with a second map of steps** was read from `decisions.py`, not run.
- **A walk as a named caller,** whose every step `_admit` and the storage judge against grants, was not run; the probe's calls were the system authority's.
- **A rewind across several mounts, and a mount whose storage is not the database storage,** were not run.
- **How often a rewind with files is asked** is an assumption; no public measurement was found.
- **Part 7 was read whole; parts 2, 5, 6 and 8 were read where they meet this part;** part 9 was read whole at `91200d6f` and its decisions 2 to 9 again at `36366b21`.

## One line

A rewind with files reads the session's record of every mount, folds what earlier rewinds undid, puts nothing back unless every entry stands exactly as the session left it, asks the policies once, then undoes the removed turns newest first through the ordinary verbs held to vids, writing each body once, and rewinds the memory and the kept stamps in one commit at the end.
