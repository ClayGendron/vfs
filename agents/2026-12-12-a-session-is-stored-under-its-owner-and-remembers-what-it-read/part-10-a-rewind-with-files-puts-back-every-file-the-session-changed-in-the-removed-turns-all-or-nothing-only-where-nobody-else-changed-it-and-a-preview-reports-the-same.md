# `rewind(before_turn=, files=True)` puts back every file the session changed in the removed turns, all or nothing, only where nobody else changed it since, and `preview=True` reports the same and changes nothing

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It was reviewed once, and [the review](reviews/2026-12-13-part-10-spec-review.md) found it not yet fit to build; it was amended the same day on the branch at `c71e8037` to answer every finding, and the review's disposition says where each answer lands. The amendment keeps the plan's ruling that a rewind that puts files back is all or nothing whole: a walk stopped by a race after the plan undoes the batches it sent before it answers (decisions 7, 11 and 16); a directory the session restored is put back only when nothing beneath it changed, checked against rows that a restore through a session now keeps of what came back with it (decision 5); an entry the session made and then removed needs nothing (decision 4); the plan checks the parent of every path it puts an entry at (decision 6); each batch is shown to the policies as its own verb's step, all before the first change, and no step type is added (decision 10); and [part 9](part-9-every-entry-a-session-changes-is-recorded-on-the-mount-in-the-changes-own-transaction-with-what-it-was-before.md)'s decision 4 now says in what order one call's notes are written, which the walk rests on. No file under `src/`, `tests/`, `crates/` or `documentation/` differs between `63e83d8d` and `c71e8037`. The review's second round, of the amendment as committed at `3bfac599`, found it not yet fit to build again, and it was amended a second time the same day on the branch after `8c3c9c00`: a restore with `to` is undone by a move back to the path its deleted row stood at and then the usual step there (decision 5); a restore through a session notes as `restored_with` exactly what each restore builder brings back, and that row, with the `restored` row's `path_before` for a restore with `to`, is now written into part 9's decisions 2 to 4, its Cost and its Tests; and the round's six Lows are taken as the review words them (decisions 2, 5, 7, 9 and 11, and Tests). No file under `src/`, `tests/`, `crates/` or `documentation/` differs between `63e83d8d` and `8c3c9c00`. The review's third round, of the second amendment as committed at `30fd2f7c`, found the undo refused on every entry the walk stepped twice, and it was amended a third time the same day on the branch after `430f22d2`: each step of the undo on an entry is held to the vid the undo's step before it on that entry answered, and only its first to what the walk last left (the outcome, decisions 7 and 11); and the read a restore with `to`'s notes come from gains two columns and no statement (decision 5). Part 9's write-in was reviewed at its fifth round and found fit to build, and its three Lows are taken in part 9. No file under `src/`, `tests/`, `crates/` or `documentation/` differs between `63e83d8d` and `430f22d2`. The review's fourth round, at `102dd4d7`, found that a restore of many member directories through a session read their notes one statement a directory; part 9's decision 4, Cost and Tests and this part's Cost now read them in one join of their values a chunk. The review's fifth round, at `fb282979`, found that join seeking a large set's whole range for each directory, since no index of `vfs_entries` holds the set's root and the path together; part 9's decision 2 now replaces `ix_vfs_entries_trash_root` with `ix_vfs_entries_trash_root_path (trash_root_id, path)`, partial on `trash_root_id IS NOT NULL`, and its decision 4, Cost and Tests and this part's Cost read each directory as one range of it. No file under `src/`, `tests/`, `crates/` or `documentation/` differs between `63e83d8d` and `1fe68df1`. Its sixth round found it fit to build, at `df9f4e96`. After [the cross-part review](reviews/2026-12-13-cross-part-review.md) of 2026-12-13: decision 9 says part 9's decisions 2 to 5 (its M2); the rewind of a fork is written by whichever of parts 8 and 10 lands second (its M4); decisions 5 and 6 name `ix_vfs_entries_trash_root_path` (its L4); Builds on counts part 9's nineteen columns and cites part 7's decision 5 in its own words (its L5 and L6); and decision 4 says a file part 4 saved in a removed turn is a `made` entry the walk deletes (its L7). Nothing is built. It is part 10 of [the plan for spec 4](plan.md), of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), decisions 5 to 18, under the plan's rulings 4 and 7 and the plan's ruling that a rewind that puts files back is all or nothing. It holds no open choice. One probe was run for it, again with six more sections for the first amendment, again with two more for the second, its two sections for the third were run on their own, and so were its one section for the fourth and its one for the fifth: [its output](probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine_output.md), by [this probe](probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py), on SQLite and Postgres 16. It rests on parts 2 to 9 as each stands at `c71e8037`, every one fit to build ("Builds on" names the round of each), and on the verbs of `dev`, which are built.

## The outcome wanted

- A host whose user edits message 5 and asks for the files back calls `await session.rewind(before_turn="msg_5", files=True)`. Every file the session wrote, made, moved, deleted, restored or changed the mode of in `msg_5` and later turns is as it was before `msg_5`, and the session then remembers what it remembered before `msg_5`, as part 7 has it.
- It is all or nothing. When any one entry cannot be put back, because somebody else changed it since the session's last change, because something else stands where it must go, because it was destroyed, or because the session's authority may not change it, nothing is put back, the memory is not rewound, and `rewind` raises with a report that names every such entry and why.
- It stays all or nothing after the plan. When another caller changes an entry between the plan and its step, so that the step is refused, the walk undoes every batch it already sent, each step held to the vid the entry was last left at, by the walk or by the undo's own step before it, and then raises; the files stand as the session left them, and the memory is not rewound. In the one case where another caller also changes an entry the walk is undoing, that entry is left as the rewind put it, and the answer names it.
- `preview=True` with `files=True` returns the same report, every entry with the status it would end with, and changes nothing anywhere.
- Each body put back is a new version of the file; nothing is destroyed, and the trash keeps what the rewind took away.
- A policy is shown each batch the walk will send as the step of that batch's own verb, a `WriteStep`, a `DeleteStep`, a `RestoreStep` or a `MoveStep`, all before the first change, and the storage judges every step as the session's authority.
- Edges, rights, anything outside vfs, and changes made without a session are not put back; the answer counts the edge changes left.

How it is seen: a session that wrote `/notes/a.md` in `msg_5`, made `/notes/b.md` in `msg_6` and moved `/src/x.py` to `/src/y.py` in `msg_7` calls `rewind(before_turn="msg_5", files=True)` and gets `Rewind(before_turn="msg_5", turns=3, stamps=4, files=<3 rows>, edges=0)`. `files.rows` holds `/src/x.py` `created`, `/notes/b.md` `deleted` and `/notes/a.md` `updated`; `/notes/a.md` reads what it read before `msg_5`; `/notes/b.md` is in the trash; and the session's next edit of `/notes/a.md` is held to the version it now has.

## Builds on

- **Part 9, "Fit to build" at its fourth round (`91200d6f`), with one Low written in after it and two write-ins from this part's review, which its fifth round found fit to build (`30fd2f7c`).** Its decision 2, the table `vfs_session_changes` on the mount, its nineteen columns from `id` to `context_before`, and its one index `ix_vfs_session_changes_life (life, turn_number, id)`; its decision 3, a row for each entry whose version a change set or ended, with the eleven words of `what`, "An entry beneath a moved or deleted root has no row", and, written in from this part's review's second round, the `restored` row's `path_before` for a restore with `to` and a `restored_with` row for each entry a restore of a directory brought back beneath it, exactly what that restore's builder selects, and "Nothing is written ... for a write that leaves the body as it was" or for "the version a parent directory gains"; its decision 4, `recorded`, `ChangeNote`, `notes_of`, "Every row of an insert carries the same 18 keys", and, written in from this part's review, "A builder appends its notes in the order its changes take effect: a parent before anything made beneath it, a copied directory before every entry beneath it, a restore's parents before its root, a restored root before the entries it brought back, and the file a move or a copy replaces before the move or the copy. Part 10's walk rests on this order"; its decision 5, the keyword `filing`, the trait `session_changes`, and `Filing(life, turn_number, stands)`; its decision 6, the kernel files a change under part 6's label, read in `_call_storage`, and "No second carrier is bound"; its decision 7, a change through a session is refused where the storage keeps no record; its decision 8, the life's point and the confirm; its decision 9, `SupportsSessionChanges.session_changes(*, life, from_turn, after, limit)` in `src/vfs/storage/protocol.py`, by turn newest first and inside a turn by `id` newest first, `CHANGES_PAGE` 500 and `CHANGES_PAGE_MAX` 5,000, a keyset of `(turn_number, id)`, and "The read is of one mount. ... How a reader walks several mounts is part 10's"; its decision 12, a destroy removes none of the record, and "What a rewind answers for such a row is part 10's"; its decision 13, the schema format moves by one. Its Scope gives this part "Everything that undoes a change" and "What a rewind's own changes are filed as, and any column that marks them. Part 10 adds what its walk needs."
- **Part 7, "Fit to build" at its second round (`b156c7ce`, the review's verdict at `deaf207f`).** Its decision 1, `rewind(*, before_turn)` on `AsyncSession` and its twin, "Every argument is a keyword, so part 10 adds `files: bool = False` and `preview: bool = False`"; its decision 2, the frozen keyword dataclass `Rewind(before_turn, turns, stamps)` in `src/vfs/session_records.py`, "`turns` is at least 1", and "Part 10 adds `files`"; its decision 3, the one `commit` of `rewind_turns(store, transaction, ref, before_turn)` in `src/vfs/kernel_store/rewinds.py`, new, lettered (a) the hold `FOR UPDATE`, (b) the cut by turn id, (c) the jobs, sent by the job spec and none here, (d) the delete of stamps at `n` or more by `remove_stamps_from`, and (e) the delete of turns at `n` or more by `remove_turns_from`; its decision 5, part 9's records of changes on the mount are "kept, with their numbers, and no statement is sent to a mount", for this part to read by `turn_number >= n`; its decision 7, `live_numbers`, and "Part 9's records and the call log are not tested"; its decision 8, a change through a handle whose turn was removed is refused `vfs.not_found`; its decision 9, a rewind to a turn the session does not have is refused `vfs.not_found`; its decision 13, a call that manages a record returns a plain value and raises; its decision 14, `rewinds` sits above `stamps` and `turns` and imports both.
- **Part 6, "Fit to build" at its third round (`c725a835`).** Its decision 3, `turn_counter`, never lowered, so a removed number is dead for good; its decision 7, the label `SessionLabel(owner_id, id, turn_id, turn_number)` bound by `session_scope` around each call a handle forwards; its decision 8, `NO_TURN`, 0.
- **Part 5, "Fit to build" at its fourth round (`33bb6d2e`), with part 7's new module named in it at `6b156a7e`.** Its decision 4, `write_stamps(store, transaction, rows)`, which resolves, drops a row of a dead number, deletes the path's stamps of a higher number and upserts; its decision 5, `Stamp(vid, request_key, held)` and `current_stamps(store, transaction, session_key, paths)`, the stamp stored last, read by one statement a chunk of paths; its decision 6, the guard, whose step 4 compares the request id first and fills a keyed change from the stamp that holds it; its decision 18, that `stamps` imports `turns` and a function that sends statements on both lives in a module above them.
- **Part 2, "Fit to build" at its seventh round (`1dbc4714`).** Its decision 8, `life_of(store, transaction, scope)`, "`find` for a row's `life`", which returns `None` for a session that is not stored, the words "the session is not stored: it was removed or it expired; make it again with fs.session", and a row being made or removed read as not stored by a read that asks `removed_at IS NULL`; its decision 16, how a call that manages a record raises.
- **Part 8, "Fit to build" at its second round, with its write-ins made through `82c2ede7`.** Its decision 15, "A rewind of the fork reads the record by the fork's life ... so it puts back only what the fork changed and never what its parent changed", and its review's L6, which named the rewind test `tests/base/test_session_fork.py::test_a_rewind_of_the_fork_puts_back_only_what_the_fork_changed`; by the plan's rule that a test needing two parts is written by whichever lands second, it is written by this landing when part 8 is on `dev`, and by part 8's landing when it is not.
- **Part 3, "Fit to build", with its three Lows written in at `e55bb68f`.** Its decision 4, a handle's calls carry the handle's authority, which holds the right on the session's folder; and its retention bullet, the system's retention pass destroys a session's deleted entries beneath `/tmp` like any other.
- **The verbs of `dev`, built.** `write`, `delete`, `restore` and `move` take `if_vid` and `if_vids` (`src/vfs/base.py:1193`, `:1403`, `:1469`, `:1813`); `delete` takes `cascade`, true by default (`base.py:1408`), and a batch delete holds each target beneath another target that carries a vid at the version it was judged, so a change to it refuses the whole batch (`src/vfs/storage/backends/database/trash.py:203-212`, `:1052-1082`); `restore` brings back "the newest deleted entry at a path" (`base.py:1481`); `chmod` takes no precondition (`base.py:1949`); `read(version=)` reads one path (`base.py:961`). A vid is a keyed digest of an entry and a version, minted by the storage and never taken apart (`src/vfs/vid.py:1-20`). `Change`, the row every changing verb answers with, has a `status` of `created`, `updated`, `unchanged`, `deleted` or `destroyed` (`src/vfs/models/entry.py:695-713`); `Rows` is the generic answer (`src/vfs/results/envelope.py:566`), and an `Outcome`'s `ops` is a tuple of words (`envelope.py:176`). A restore of a directory in place clears the tombstone of every member of its trash set with no version bump and bumps the root's version alone (`trash.py:1155-1187`); members are found by `ix_vfs_entries_trash_root` (`src/vfs/models/rows.py:516`). A restore in place of a directory that is a member of another root's set clears only the rows of that set beneath it (`trash.py:1257-1276`); a restore with `to` brings the root back at its new path one version later and the rows of its set beneath it at their new paths with no version moved, read before by the set's root and the root's path range (`trash.py:910-942`, `:1279-1325`).
- **The kernel's policy seam, built.** `STEPS` maps each op to its step class (`src/vfs/steps.py:787`); `steps.build(op, call, authority=, via=, mount_of=)` makes the step a call is shown as (`steps.py:839`), and `_admit` builds it so and asks `judging.judge(step, matched)` inside `decisions.consulting(fs)` (`base.py:2645-2647`), with `matched` from `PolicySet.for_op(op)` (`src/vfs/decisions.py:209`); `judging.policy_refusal(op, step, verdict, answer=)` makes the refusal (`src/vfs/judging.py:103`). `decisions.within(fs)` marks inner calls (`decisions.py:268`), for which `_admit` skips the policies and the rights proof and the storage still judges (`base.py:2583-2584`); `admits_refusal(mount, op, who, arguments)` proves one mount's part of a call without running it (`src/vfs/mounts.py:420`). The system authority is asked no policy (`base.py:2588-2590`).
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
- **Put back.** An entry is put back when it stands where, and as, it stood before its chain's oldest row: at that path, live or deleted as it was, and for a file with the body, the type and the bit it had. An entry the session restored from inside another root's trash set is put back deleted as the root of a set of its own: no verb deletes an entry into another root's set, so a later restore of the first root no longer brings it back, and a restore by its own path does. Run on both engines: `/k/d/s`, restored from `/k/d`'s set and deleted again with its two files, each held, stood deleted as the root of a set of its own, its files in it, and `/k/d/g` alone stayed in `/k/d`'s set.
- **A block.** A reason one entry cannot be put back, found by the plan; one block stops the whole rewind.
- **A holding name.** `<name>.vfs-rewound-<id>` beside a made entry, where `<id>` is its `made` row's `id`.
- **A member.** An entry that came back beneath a directory a restore brought back, exactly as that restore's builder selects it: for a directory restored in place as the root of its own trash set, every entry of the set; for a directory restored in place from inside another root's set, the entries of that set beneath it; for a restore with `to`, the entries of its set beneath it, at their new paths. A restore through a session keeps a `restored_with` row for each (part 9, decision 3; decision 5).
- **The undo.** What a walk stopped by a race sends before it answers: the batches it sent, reversed, newest first (decision 11).

## What the code does today

Checked at `63e83d8d`, which neither `c71e8037` nor `8c3c9c00` changes under `src/`, and by [the probe](probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine_output.md) on both engines.

- **No rewind exists,** and no file is put back by anything. Part 9's record and part 7's `rewind` are fit to build and not built.
- **A move back onto a path a delete left is served.** A deleted row holds no name (`src/vfs/storage/backends/database/staging.py:17-22`; the name keys at `src/vfs/models/rows.py:476-483`). Run on both engines: `/a/doc.md` moved to `/a/doc.bak`, a new `/a/doc.md` written, deleted held to its vid, and `/a/doc.bak` moved back held to its vid: `/a/doc.md` was created at v3 and read its first body.
- **A restore by path takes the newest deleted entry there.** Run on both engines: with E1 deleted at `/b/f.md`, then E2 written there and deleted, a restore held to E1's vid was refused `vfs.conflict`, and one with no vid brought back E2. With E2 first moved to a holding name beside it and deleted there, the restore held to E1's vid brought back E1's body.
- **A `chmod` has no precondition, and a write does.** Run on both engines: a write of the same body with the bit cleared, held to the vid a `chmod` left, answered `updated` at a new version with the bit cleared, and sent again answered `unchanged`.
- **A made directory can be deleted with `cascade=False` once what was made in it is deleted.** Run on both engines: a directory holding only a deleted row was deleted; one holding a live file was refused `vfs.not_empty`.
- **What a walk of 10,000 entries sends through the public verbs,** run on both engines, every call the system authority's:

| Step | Statements a batch of 1,000 | SQLite, ms a batch | Postgres 16, ms a batch |
|---|---|---|---|
| `write(entries=, if_vids=)`, a body put back | 9 | 230 to 423 | 718 to 1,011 |
| `delete(paths=, if_vids=)`, a made file | 4 | 88 to 114 | 159 to 353 |
| `restore(paths=, if_vids=)`, a deleted file | 6 | 144 to 356 | 233 to 453 |
| `move(moves=, if_vids=)`, a moved file | 12,005 | 10,338 | 10,286 |
| `move`, batches of 25 | 305 | 220 to 718 | 212 to 346 |

| At the declared sizes, four batches each | Statements a batch | SQLite, ms a batch | Postgres 16, ms a batch |
|---|---|---|---|
| `write` of 250 bodies held to vids | 9 | 72 to 83 | 200 to 478 |
| `delete` of 250 held | 4 | 30 to 34 | 48 to 51 |
| `restore` of 250 held | 6 | 47 to 57 | 79 to 83 |
| `move` of 10 held | 125 | 100 to 109 | 123 to 146 |

- **The move builder sends about twelve statements for each moved file:** for 1,000 moves, 3,001 reads of entries, 2,001 more, 2,000 reads of grants, 3,000 updates of entries, 1,000 of edges and 1,000 of segments, besides the mount's lock row. The write, the delete and the restore send a fixed number a batch.
- **The body read.** `_read_versions` of 10,000 small earlier bodies was 3 statements on both engines, 1,274 ms on SQLite and 1,950 ms on Postgres.
- **What waits on a batch.** While one batch of 10,000 deletes ran, 1,175 ms on SQLite and 1,610 ms on Postgres: a read and a `stat` of other files answered before it ended on both; a plain read on another SQLite connection answered in 0.8 ms; on SQLite a write and a move of other files waited for it, and a writer allowed 200 ms was refused `database is locked`; on Postgres a write of another file answered at 263 ms, and a move waited on the mount's lock row, `transactionid ShareLock` behind `SELECT vfs_lock.id`, until the batch committed.
- **The planned page describes the source's design** (`documentation/reference/planned-api/sessions-and-turns.md:103-141`): `rewind(*, before, files=False, preview=False)`, a rollback that puts back what it can and warns of the rest, beside a bullet that already says it is all or nothing, the reasons `changed`, `not_there`, `gone`, `path_taken`, `not_empty`, `no_version` and `partly`, "`Rewind.files` is a result", and "A rewind with files is one step, `RewindStep`, to your policies, and one job if it is interrupted".
- **A delete answers the version an entry had, and the row it leaves is one version later.** Run on both engines: a delete answered `deleted v1`, the trash view showed the row at v2, and a restore held to the delete's answered vid was refused `vfs.conflict` while one held to the trash view's vid was served; a delete held to the vid a restore answered was served, and so was a move held to the vid a move answered.
- **One delete batch is judged in its order.** Run on both engines: a `delete(cascade=False)` that names a made directory before its two files was refused `vfs.not_empty`; the files first and then the directory, held to the vid read before the batch or not held, was served.
- **A restore of a directory in place moves no member's version and stamps no time.** Run on both engines: the six members of a deleted directory, read by the set's root in one statement on `ix_vfs_entries_trash_root`, stood at v1 after the restore, which brought the directory to v3; another caller's file written two levels beneath it then left the directory at v3, and a range read of the directory's live subtree on `ix_vfs_entries_live_path`, one statement, held seven entries, one of them not a member. In-place restores set no `updated_at` (`trash.py:1155-1187`).
- **A batch delete holds every target it names at the vid given, covered or not.** Run on both engines: a `delete(cascade=True)` that names a restored directory and its six live entries, each held to the vid read, was served in 7 statements and a restore of the directory then brought all six back as one set; with another caller's file made in a subdirectory after the vids were read, the same call was refused `vfs.conflict` at the subdirectory, and with a member written after the read, `vfs.conflict` at the member; one naming a directory and its 1,010 live entries was 7 statements, 107 ms on SQLite and 251 ms on Postgres.
- **A restore or a move back into a directory another caller deleted is refused.** Run on both engines: each was refused `vfs.not_found` at that directory.
- **An entry made and then removed.** Run on both engines: a file made and deleted stands deleted as the root of its own set; its restore held to its deleted vid was refused `vfs.exists` while another caller's file was live at its path and `vfs.conflict` once that file was deleted; one made, deleted and destroyed at its trash path left no row; a file made in a directory that was then deleted whole stood deleted as a member of the directory's set and was live again after the directory's restore.
- **A sent batch undone.** Run on both engines: a write of three bodies held to vids, then another caller's write of a file of the next batch, which that batch's call refused whole with no file of it changed; the first batch was then written back to the session's bodies held to the vids it answered, and was served. With another caller's write of one of its three files first, the undo as one batch was refused, and sent one step a call it returned the other two.
- **A restore with `to`, and a restore of a member directory.** Run on both engines: `/k/e`, deleted whole with `g1` and `s/g2` beneath it, read by its set's root held its four rows; restored with `to="/k/e2"` it came back at v3 with its three entries at their new paths, each at v1 as before, and no row stood at `/k/e`; a delete at `/k/e2` held to its vid left the entry in the trash at `/k/e2`, and a restore by `/k/e` was then refused `vfs.not_found`. A move of `/k/e2` back to `/k/e` held to its vid was served at v4 with every entry beneath it still at v1, and a delete there naming it and every entry beneath, each held, was served, after which a restore by `/k/e` brought all four back. A directory restored with `to` with 1,010 entries beneath it was moved back by one held move of 19 statements, 78 ms on SQLite and 129 ms on Postgres. With `/k/d` deleted whole holding `s/f1`, `s/f2` and `g`, and a new `/k/d` made, `/k/d`'s set read by its root held all five rows, and by its root and the range of `/k/d/s` held `/k/d/s` and its two files; a restore of `/k/d/s` brought back exactly those three and left `/k/d/g` in the set; a delete of the three, each held, left them deleted as a set of their own rooted at `/k/d/s`.
- **An undo step in the way of another, and the vids a restored directory's delete carries.** Run on both engines: with A moved from `/y/p.txt` to `/y/q.txt` and M made at `/y/p.txt`, a walk's delete of M and move of A back were served; after another caller edited A, the undo's move of A was refused `vfs.conflict`, and the undo's restore of M, held to its trash row's vid, was refused `vfs.exists` though nobody changed M. A restored `/w/d`'s entries were listed, another caller wrote `/w/d/s/t/new.txt`, and a delete naming the list held to vids read with the list was refused `vfs.conflict` at `/w/d/s/t`, `new.txt` live; held to vids read after the write, it was served and took `new.txt` to the trash.
- **An entry the walk stepped twice, undone.** Run on both engines with no other caller: a made file moved to its holding name (answered v2) and deleted there, a directory restored with `to` moved back (answered v4) and deleted there, and a file the session moved and then wrote, whose body the walk wrote (answered v4) before moving it back (answered v5). Undone newest first, the second step on each entry held to the vid its own walk step answered was refused `vfs.conflict`: the move back from the holding name, the move to `/u13/e2`, and the write of the session's body. Each held to the vid the undo's step before it on the same entry answered was served: the made file back at its path at v5, the directory at `/u13/e2` at v7 with every entry beneath it, and the file reading the session's body at v7.
- **The read of a member directory's entries.** Run on both engines: a set of 1,010 entries read by its root gave 1,011 rows, the root itself among them, since a deleted root carries its own id as its set's root; by the root and the range of one subdirectory, 100 rows. With 10,000 more deleted rows in five other sets, and after `ANALYZE`, SQLite planned a range on `ix_vfs_entries_trashed_path` and Postgres a range on a trashed-path index; on the fresh table each engine at times chose another index.

## The problem

A user who throws a message away wants the files back as well as the conversation: the agent's edits, the files it made, the files it moved and deleted. Part 7 rewinds the memory and changes no file; part 9 records every entry a session changes, with what it was before, in the change's own transaction. Nothing reads that record back into the files.

The plan rules that a rewind that puts files back is all or nothing, and that it puts an entry back only where nobody else changed it since. It leaves three questions to this part: how a made entry that stands where an older step needs the path is moved aside; whether a rollback is one step to a policy; and what a destroyed version costs a rollback. Part 9 leaves two more: how a reader walks several mounts, and what a rewind's own changes are filed as. And this part must say how the walk and the memory are ordered and committed, what a walk of 10,000 entries costs, and what a crash or a cancel part way leaves.

## Decisions

### 1. `rewind` takes `files` and `preview`, and a rewind with files plans, proves, asks the policies, walks, and then rewinds the memory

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
  6. The policies, for a caller that is not the system authority: each batch of the plan shown as its own verb's step to the policies typed for it, every question asked before any step (decision 10). A denial raises.
  7. The walk (decision 11), batch after batch, each in its own transaction on its own mount; when a step is refused by a race, the undo of the batches sent, and the rewind raises.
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
| `changed` | `vfs.conflict` | `It changed after this session's last change in these turns, by another caller or by an earlier rewind with files of this session that did not finish, so nothing was put back.` |
| `not_there` | `vfs.not_found` | `Nothing is where this session left it, so nothing was put back.` |
| `gone` | `vfs.not_found` | `It was destroyed, or this caller may no longer list it, so it cannot be brought back and nothing was put back.` |
| `path_taken` | `vfs.exists` | `Its earlier path holds something this session did not put there, live or in the trash, so nothing was put back.` |
| `no_parent` | `vfs.not_found` | `The directory it goes back into is gone, so nothing was put back.` |
| `name_too_long` | `vfs.invalid` | `Its holding name would be too long, so nothing was put back.` |
| `not_empty` | `vfs.not_empty` | `This session made or brought back the directory, and it now holds entries the session did not put there, so nothing was put back.` |
| a missing right | as `admits` gives it | as `admits` gives it |

- **When the walk was stopped by a race and undone** (decision 11), the report has no row for an entry the undo returned, the refusal that stopped the walk as its first error, and one more error for each entry the undo could not return, at the path where it stands, with `reason` `left`, kind `vfs.conflict`, and the words `The rewind, or an earlier try of it, stopped part way, and this entry is not where this session left it; it stands as the rewind put it.` A row for each such entry gives its path, version and vid as it stands.

- **The source's `no_version` and `partly` are dropped.** `partly` named an entry put back as far as another caller's change, which all or nothing does not do; that entry is `changed`. `no_version` named a body no longer kept, which on `dev` happens only to an entry that was destroyed, which is `gone` (decision 14).
- **`edges`** counts the `edge_made`, `edge_changed` and `edge_removed` rows of the removed turns on every mount (decision 15). It is 0 when `files` is false, since no record is read.
- **An entry that goes with its root,** a member of a directory the walk deletes or restores, has no row of its own, as a verb's own answer has none.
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
- **Where it stands.** The plan reads each entry once (decision 6). A file must stand at the path and the version its chain's newest link ended at, live or deleted as that link left it; a directory at that path and liveness. A file at another version is `changed`; an entry at another path, or at none, is `not_there`; an entry the mount no longer holds is `gone`, but for an entry the session made, as the next bullets say.
- **A chain whose rows are all in segments needs nothing,** and is reported `unchanged` with the entry as it stands.
- **A chain of an entry the session made and then removed needs nothing.** When the chain's oldest link is `made`, and the entry now stands deleted as the root of its own trash set, or the mount no longer holds it (a `destroyed` row of the session's own, or the retention pass beneath `/tmp`, part 3), it needs no step and is no block, whatever links lie between: it was absent before the cut and is absent from the namespace now. It is reported `unchanged`, at the path of its newest row, with no vid when it is no longer held. Two cases are walked step by step all the same. When a step of the walk restores an older entry at the same path, the made entry's deleted row would stand in front of it (`base.py:1481`), so it is restored, moved to its holding name and deleted there (decision 6), and its restore is checked as any other. When it stands deleted as a member of another root's trash set, a restore of that root by the walk brings it back live, so its `made` row is undone after that restore as any made entry's is; when the walk restores no such root, it needs nothing. Reason: run on both engines, the restore of such an entry was refused `vfs.exists` once another caller wrote at its path and `vfs.conflict` once that caller's file was deleted there, and one destroyed at its trash path left no row, so a walk step by step blocks a rewind on an entry that needs nothing, and an agent's scratch file beneath `/tmp`, which the retention pass destroys, would block every rewind across its turns; and a file made in a directory that is then deleted whole is a member of the directory's set and came back live with the directory's restore, as run.
- **A file that [part 4](part-4-a-stream-a-call-through-a-session-prints-past-its-reply-is-saved-whole-in-the-sessions-folder-and-the-reply-names-its-whole-path.md) saved in a removed turn is a `made` entry like any other.** The save of cut output is one ordinary `write` by the call's own authority, inside the call the handle forwarded (part 4, decisions 4 and 8), so part 9 files it as `made` under the line's turn (part 9, decisions 3 and 6), and the walk deletes it to the trash by decision 5's step for a `made` row, as it does any file the session made in those turns; a chain of such a file the session already deleted needs nothing, by the bullet above. Part 4's decision 13, that a saved file stands until its session deletes it or the session ends, holds: a rewind with files is the session deleting it, and the trash keeps it as part 4 says of a file the session deleted. A rewind without files (part 7) leaves it. Reason: the reply that named the file belongs to a removed turn, and what the removed turns made goes with them.
- **A chain whose rows in no segment are all `restored_with` needs no step and no check of its own.** A member goes where its root goes; its row is read only by the check of the directory it came back with (decision 5), and once that directory's `restored` row is in a segment, by no check at all. A member the session changed later has those rows after its `restored_with` row in the same chain, continuous from the version the restore left, which a restore does not move (`trash.py:1177-1187`, `:1257-1276`, `:1311-1325`).

| How a link is judged | Verdict |
|---|---|
| By the body's hash | Rejected. Another caller who wrote the same body changed the file, and the session's guard is the version, never the body. |
| By the version, for every entry | Rejected for a directory. A directory's version moves with every child anyone makes, and the record holds no row for it. |
| By the version for a file and by the path and the liveness for a directory | Chosen. |

Reason: a vid names one entry at one version, versions only go up, and so a version that matches means nobody has changed the entry since.

### 5. The walk undoes the rows of every chain together, newest first, puts a file's body back once, and deletes a restored directory only with every entry beneath it named and held

| `what` | The step |
|---|---|
| `made` | `delete` at the path, held to the entry's vid; a directory with `cascade=False`, held to the vid the batch `stat` read just before the batch; under a holding name when decision 6 says so; none when decision 4's chain of a made and removed entry needs nothing |
| `written` | nothing of its own; the body is put back once, below |
| `mode` | nothing of its own; the body is put back once, below |
| `moved` | `move` from `path` to `path_before`, held to the vid |
| `deleted` | `restore` at `path`, held to the vid of the deleted row |
| `restored` | a file: `delete` at `path`, held to the vid; a directory: one `delete(cascade=True)` that names it and every live entry beneath it, each held to the vid the read that listed it answered, below; a restore with `to`, whose row keeps `path_before`: first a `move` from `path` to `path_before`, held to the vid, then the same step at `path_before`, held to the vid the move answered |
| `restored_with` | none of its own: the member goes with its root |
| `destroyed` | none: a block, `gone` (decision 14), but for decision 4's chain of a made and removed entry |

- **Which vid.** An entry's first step is held to the vid `find_entries` read for it; each later step on the same entry to the vid the step before answered, with one exception: a restore that follows the walk's own delete of the same entry is held to the vid of the row the delete left, read by the batch `stat` of the trash paths just before the batch, and that row must be the entry at the version the delete answered plus one. Reason: run on both engines, a delete answers the entry at the version it had, and the row it leaves stands one version later, so a restore held to the delete's answered vid was refused `vfs.conflict`, and one held to the trash view's vid was served.
- **The order.** The rows of every chain of a mount that are in no segment, taken together, are walked from the newest `id` to the oldest. Reason: the session's changes happened in an order in which each was possible, and at each row the namespace is as that change left it, so its paths are true; the reverse is an order in which each undo is possible, as far as the session's own entries go. A directory moved after its files were edited is moved back first, and each file is then at the path its row names; a swap of two files through a third path is undone through the same path.
- **Inside one call** the rows are in the order part 9's decision 4 now gives a builder's notes, the order its changes take effect: a parent before anything made beneath it, a copied directory before every entry beneath it, a restore's parents before its root, a restored root before its members, and the file a move or a copy replaces before the move or the copy. The rows of one call share one transaction and are inserted in the order of the notes, so `id` is that order, which part 9's new test reads back, and newest first undoes a call's own changes in reverse. Reason: a write with `parents=True` noted child first would be walked with the directory deleted before its file, and run on both engines, a `delete(cascade=False)` batch that names a made directory before its files was refused `vfs.not_empty`, and the same batch with the files first was served.
- **The body.** Take the oldest `written` or `mode` row of a file's chain in no segment. The body wanted is the one the file held at that row's `version_before`, with that row's `mime_before` and `executable_before`. It is one `write` held to the vid, placed in the walk at that row: after the undo of every newer row of the entry. When the chain's oldest row is `made`, no body is written. Reason: a file written 1,000 times in the removed turns is put back by one write, and a `mode` row is put back by the same write, since `chmod` takes no precondition and a write of the same body with the bit of before does, as run.
- **A body read.** Before a batch of writes, the bodies are read by part 9's protocol's `read_versions` (decision 6) at the path each file is at then, at its `version_before`. A batch of writes is cut where the bodies read reach `BLOB_PAGE_BYTES`, or at one body when it is larger.
- **A batch** is a run of steps next to each other in the walk that use the same verb with the same keywords and touch different entries: `write(entries=, if_vids=)`, `delete(paths=, if_vids=, cascade=)`, `restore(paths=, if_vids=)`, `move(moves=, if_vids=)`. It is cut at `REWIND_BATCH`, 250 entries, and a batch of moves at `REWIND_MOVE_BATCH`, 10 (Cost says why). A restored directory's delete is a call of its own, whatever it names, held to the vids the same `entries_beneath` read answered with its list and never to a vid read after it. Reason: a vid read after the list holds an entry beneath that another caller wrote after the list, and the delete then takes it; as the review ran and the probe again on both engines, a delete naming the entries listed before another caller wrote `/w/d/s/t/new.txt`, each held to a vid read after that write, was served and took the caller's file to the trash, and the same delete held to the vids read with the list was refused `vfs.conflict` at `/w/d/s/t`.
- **A directory's step carries the vid read just before it.** The walk's own earlier steps inside a directory move its version, so before a batch that moves, deletes or restores a directory the walk reads each such directory's vid by one batch `stat` of their paths, judged at `list`, and checks that it stands at the path and the liveness the plan expects. A made directory is deleted with `cascade=False`, held to the vid that `stat` read; run on both engines, a batch that deletes the made files and then the made directory held so was served. Reason: with no vid, an empty directory another caller made at the path after deleting the session's would be deleted.
- **A directory the session restored** is undone by one `delete(cascade=True)` call of its own, whatever its size, that names the directory and every live entry beneath it at any depth, each held to its vid. Just before the call the walk reads the entries beneath it by `entries_beneath` (decision 6), which answers each with its vid, and every one must be an entry the plan expected there: a member, by its `restored_with` row of that restore, at the version its chain ends at after the walk's own earlier steps, or an entry of the session's own that an earlier step of the walk put there. An entry beneath it that is neither, at any depth, is a block on the directory, `not_empty`, at the plan, and stops the walk as a race when it is first found just before the call. A directory the session restored with `to` is first moved back to `path_before`, and the read, the check and the delete are then made where it stood deleted: a move moves no version beneath the directory, so each member is still checked at the version its chain ends at. Run on both engines: `/k/e`, restored with `to="/k/e2"` and moved back held to its vid, stood at v4 with every entry beneath it at v1 as before, and a delete there naming it and every entry beneath, each held, was served, after which a restore by `/k/e` brought all four back. Reason: a grandchild moves no directory's version but its parent's, so a vid on the directory alone did not hold it (run on both engines: the directory stayed at v3), and, as the review ran on both engines, a `delete(cascade=True)` held to the directory's vid took another caller's file two levels down to the trash; named and held, every entry beneath is guarded by the delete's own hold of a covered target at the version it was judged (`trash.py:1052-1082`). Run on both engines: a delete naming a restored directory and its six live entries, nothing changed since, was served in 7 statements, and a restore of the directory then brought them all back as one set; with another caller's file made in a subdirectory after the read, the same delete was refused `vfs.conflict` at the subdirectory, and with a member written after the read, `vfs.conflict` at the member, the directory live both times; a directory with 1,010 entries beneath it was named in one delete of 7 statements on both engines, 107 ms on SQLite and 251 ms on Postgres.
- **A directory moved back carries what is beneath it,** as any move does, another caller's entries included. Reason: a move takes nothing out of the namespace and changes no entry beneath the directory, which keeps its body, its version and its place inside the directory it was put in; holding it would need a row for every entry beneath every directory a session moves, which part 9 does not keep, for a change that loses nothing.
- **How the plan knows the members.** A restore through a session of a directory also notes, after its root's `restored` row, each entry it brought back beneath it, `what` `restored_with`, with the path it came back at, its kind, its entry id and `version_before` and `version_after` both its version, which the restore does not move (part 9, decision 3, written in from this part's review). Each is exactly what that restore's builder selects: for a root of its own set restored in place, every member of the set, read by the set's root on `ix_vfs_entries_trash_root_path` (part 9, decision 2), one statement for each chunk of roots, after the roots' claims and before the members' tombstones are cleared, so the root is not among them; for a member directory restored in place, the rows of its root's set beneath its path, read by the comparison `_restore_member_subtrees` sends (`trash.py:1257-1276`), a range of the trashed rows beneath the directory's path; for a restore with `to`, the rows `_plan_moved_restore` already reads, by the set's root and the root's path range, at their new paths (`trash.py:918-929`), a read that gains `kind` and `version`, two columns and no statement. Reason: run on both engines, with `/k/d` deleted whole and a new `/k/d` made, `/k/d`'s set read by its root alone held `/k/d/g`, which a restore of `/k/d/s` left in the trash, and read by its root and the range of `/k/d/s` held exactly the three entries that came back; and the rows of `/k/e`'s set, at the paths a restore with `to="/k/e2"` gave them, were exactly the live entries beneath `/k/e2`. A row for an entry that did not come back would make the check expect an entry that is not there, and one missing would make a member a stranger. Without these rows a member and an entry another caller put beneath the directory after the restore cannot be told apart: an in-place restore stamps no time on any row (`trash.py:1155-1187`), clears `trash_root_id`, and moves no member's version.
- **A member restored alone goes back into its set.** A `restored` row whose `target_id` names another entry is of a member the session took out of that entry's delete set. Where the walk also undoes that root's delete, the member is deleted where it stands and brought back by a step laid right after the root's restore, so it is live again beneath the root. One restored with `to` is left where it is and moved in by that step. Where the root is a directory the session made and deleted, a member the session also made is deleted and needs nothing more. Where the root's delete stood before the cut, the member is deleted as a set of its own. Added after the correctness review of the whole branch, which ran `delete /d`, `mkdir /d`, `restore /d/c.md` and a rewind that answered success with `/d/c.md` left in the trash.
- **A restored entry is set aside where an older row is restored at its path.** The undo of a restore deletes the entry. Where the walk later restores another entry's older deleted row at the same path, the entry is first moved to its holding name, as a made entry is, so its deleted row does not lie in front. Added after the same review, which showed a preview with no block followed by a rewind refused each time as a race.

| How a restored directory is undone | Verdict |
|---|---|
| `delete(cascade=True)` held to the directory's vid alone | Rejected. As the review ran on both engines, it took another caller's file beneath a subdirectory. |
| Undone only when nothing beneath it changed after the restore committed, judged by a time | Rejected. An in-place restore stamps no time on the directory or a member, and a member keeps its old `updated_at`. |
| Blocked whenever anything is beneath it | Rejected. It blocks every rewind across a restore of a directory that held anything, though nobody else changed it. |
| A restore with `to` undone by a delete at its new path | Rejected. As the review ran and the probe again on both engines, the entry then stands in the trash at a path it was never deleted from, and a restore by the path it was deleted at is refused `vfs.not_found`. |
| A `restored_with` row for each entry the restore brought back, a move back to where a restore with `to` found it, a check of every entry beneath, and one delete that names them all, each held to the vid of the read that listed it | Chosen. |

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
- **A holding name that cannot be used blocks.** A holding path that holds anything live, other than the made entry itself left there by an earlier try, is `path_taken` on the made entry; a holding name longer than `MAX_SEGMENT_LENGTH`, or a holding path longer than `MAX_PATH_LENGTH`, is `name_too_long` on it. A made entry found live at its own holding path is moved back to its path, held to its vid, and its two steps start over (decision 9).
- **A path held by an entry the session did not make is never cleared.** The entry that needed it is `path_taken`.
- **A deleted row in front that an earlier rewind of the session left is lifted.** When the deleted row next in front of an entry a step restores is an entry the session made and an earlier rewind deleted, standing as the root of its own trash set, a file at the version that rewind left, the walk first restores it, moves it to its holding name and deletes it there, each step filed as undoing its `made` row. A row in front that is anything else, one another caller brought back and deleted again, or one in another entry's trash set, is `path_taken` on the entry to restore. Reason: two rewinds of one session, the later of an earlier turn, otherwise block on the session's own rows, as a review's run showed.
- **A lift an earlier try left half done is finished first.** A made entry the record holds nothing more to undo of, found live after a lift's `restored` or `moved` row filed under `n`, is moved to its holding name where it is not there yet, and deleted. One another caller moved since is `not_there`, a file changed since `changed`, a directory filled since `not_empty`. A made entry an earlier try deleted and another caller brought back is left as it stands.
- **The plan's reads,** for each mount, through three methods added to part 9's `SupportsSessionChanges`:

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
    newest_at_path: bool    # a deleted row: whether no later deleted row stands at its path, whoever may list it
    set_root: str | None    # a deleted row: the entry id of the root of its trash set
    live_children: int      # a live directory: how many live entries are directly beneath it

class PathNow(NamedTuple):
    path: str
    entry_id: str | None    # the live entry at the path, or None
    vid: Vid | None

class Beneath(NamedTuple):
    entry_id: str
    path: str
    kind: str
    version: int
    vid: Vid

# src/vfs/storage/protocol.py, on SupportsSessionChanges
async def find_entries(self, *, entries: Sequence[tuple[str, int]], paths: Sequence[str], authority: Authority | None = None) -> tuple[dict[str, EntryNow], dict[str, PathNow]]: ...
async def read_versions(self, *, targets: Sequence[VersionReadTarget], authority: Authority | None = None) -> Rows[EntryRow]: ...
async def entries_beneath(self, *, entry_id: str, after: str | None = None, limit: int = CHANGES_PAGE_MAX) -> tuple[tuple[Beneath, ...], str | None]: ...
```

- **`find_entries`** answers each entry named by its id and a version, the `version_before` of its chain's oldest row, or its version now when that row is `made`, live or deleted, with the vid it has now and the vid it had at the version named; and each path named with the live entry there. It is four statements for each membership chunk, `membership_budget(profile, parameter_budget)` keys, each on an index the table has: the entries by `entry_id`, with each deleted one's `trash_root_id`; for each deleted one, whether a later deleted row stands at its path, by `ix_vfs_entries_trashed_path` (`rows.py:507`), counting every deleted row there whoever may list it, since the restore's own check of the newest deleted row does; the live entry at each path, by `LIVE_PATH_INDEX`; and the live children of each live directory, one grouped count by `LIVE_CHILDREN_INDEX (parent_id, name)` (`rows.py:503`). An entry or a path the caller may not see at `list` is answered as absent, as `stat` answers it, judged as the handle's authority. No body is read. The entry id is the storage's and part 9's, and crosses no public seam.
- **`read_versions`** is `_read_versions` made a method of the protocol, unchanged, judged as the handle's authority.
- **`entries_beneath`** answers the entries that go with a directory when it is deleted, named by its entry id: its live entries at any depth when it is live, by one range read of `LIVE_PATH_INDEX` over its path, or the members of its trash set when it is deleted, by `ix_vfs_entries_trash_root_path` (part 9, decision 2); one statement a page, keyset by path, which is that index's order after the set's root, `CHANGES_PAGE_MAX` a page. It answers every entry whoever may list it, since the delete that follows takes every one; the block it leads to names the directory alone. Run on both engines, the range read was one statement on `ix_vfs_entries_live_path`.
- **The paths named** are every path a step would put an entry at, and the parent of each: each `path_before` of a `moved` row, each `path_before` of a `restored` row that has one, each holding path, and each path a `restore` brings an entry back to.
- **What the reads check before any step:** decision 4's continuity and place for every chain; that each path a step puts an entry at holds nothing live, or holds an entry an earlier step of the walk takes away; that each entry a step restores is the newest deleted row at its path, or is made so by an earlier step of the walk taking away the deleted rows in front of it; that the parent of each path a `move` or a `restore` puts an entry at is a live directory, or is made one by an earlier step of the walk, else `no_parent` on the entry; that each made directory's live children are all entries an earlier step of the walk takes out of it; and that every entry beneath a directory the session restored is one decision 5 expects there. A check that fails is a block. Reason for the parent: run on both engines, a restore held to the session's deleted row and a move back held to its vid, each into a directory another caller had deleted, were refused `vfs.not_found` at that directory, a stop the plan can foresee.

Reason: the source's decision 8, kept where `dev` needs it and dropped where it does not; and decision 7's all or nothing needs every block found before any step.

### 7. All or nothing: a block found by the plan stops the whole rewind, and a walk stopped by a race after the plan is undone before it answers

**Decided 2026-12-12** (the plan's ruling that a rewind that puts files back is all or nothing, line 90 of the plan and its row for this part); the undo **decided 2026-12-13**, keeping the ruling whole.

- **One block on any mount stops everything.** No step is sent on any mount, no policy is asked, the memory is not rewound, and `rewind` raises with the report: every block the plan found, on every mount, and no rows.
- **A race after the plan stops everything as well.** Between the plan and a step another caller can still change an entry, and the step's vid then refuses it. The walk sends no later batch, undoes every batch it sent, newest first, each step held to the vid the undo's step before it on the same entry answered, and the first on an entry to the vid the entry's last walk step answered (decision 11), does not rewind the memory, and raises the refusal's kind. The files then stand as the session left them, every entry at a later version where the walk wrote it twice.
- **The one state the ruling cannot reach.** When another caller also changes an entry the undo is returning, after its step put it back and before the undo's step, that step is refused and the entry stays as the rewind put it. The answer names each such entry, `left` (decision 2), and does not say that a later call can finish it. It needs two changes by other callers to entries of one rewind inside one walk; a lock that ruled it out would be held across the walk, which the next row rejects. An entry whose undo such an entry stands in the way of, at its path or its parent, is left with it and named the same way (decision 11).
- **An earlier try that stopped part way.** When the plan holds a block and the record holds a rewind's rows filed under `n` that no later row closes, an earlier try of this rewind stopped part way; each entry such a row put back is named in the report as well, `left`, at the path it stands at, so the host sees what stands put back.
- **The undo moves no stamp.** Each entry the walk and its undo changed stands at a later version than the one the session was shown, so the session's next change of it is refused as changed until it reads it again.
- **The host's way on** is named in the words of the error the rewind raises: a `path_taken`, `no_parent`, `not_empty` or missing right is cleared by moving, making or granting what it names, and the rewind asked again; a `changed` or `gone` is not cleared by any call, since a version only goes up and a destroyed entry does not come back, so the host rewinds the memory alone with `files=False`, which leaves every file as it stands, or puts back by hand what the report names.

| | Verdict |
|---|---|
| Put back what can be, report the rest (the source's decision 10) | Rejected by the plan's ruling: a turn half put back is a state the user did not ask for and the agent never saw. |
| Check at the plan, and let a walk stopped by a race stand, finished by the same call (this part's first draft) | Rejected by the same ruling. A race leaves its entry `changed` on every later call, so the same call never finishes it, and `files=False` then makes the half put back state for good. |
| Check at the plan, hold every step to a vid, and undo a walk stopped by a race before answering | Chosen. |
| Hold every entry of the plan locked from the plan to the last step | Rejected. A lock other callers need is held for a commit, never for a walk of many batches; and no transaction spans two mounts. |

Reason: the ruling, read as written: one entry that cannot go back stops every entry and the memory. The plan is the one place where vfs can know every entry at once; after it, the undo is the one way back, and it meets a race only where another caller changes the same entry twice within one walk.

### 8. Every batch of the plan is proven by `admits` before any step, and a refusal is a block

- **The proof.** Before the policy and before any step, the plan proves each batch it will send by `admits_refusal(mount, op, who, arguments)` (`mounts.py:420`), with `who` the handle's authority and the arguments the batch will send. A refusal is a block, with the refusal's own kind and words.
- **Each step is still judged by its storage** when it runs.
- **A preview runs the proof,** so it foresees a missing right.
- **The undo is not proven again.** Its steps return entries to where the walk found them, on the paths the proof covered; a step of it refused because a right was revoked meanwhile leaves its entry `left`, as a race does.

Reason: under all or nothing a missing right on one file must stop the rewind before anything is changed, and the steps run inside `within(fs)`, where `_admit` runs no proof of its own (`base.py:2583-2584`).

### 9. A rewind's own changes are recorded like any change, filed under the cut's turn, and each closes what it undid with `undoes`

**Decided 2026-12-13** (part 9's Scope: "What a rewind's own changes are filed as, and any column that marks them. Part 10 adds what its walk needs.").

- **Filed under the cut.** The walk binds part 6's label `SessionLabel(owner_id, id, turn_id=before_turn, turn_number=n)` with `session_scope` around its steps, so part 9 files every row a step writes under the session's life and the number `n`. The turn is still live while the walk runs, since the memory is rewound after it. After the memory commit `n` is dead, and its rows are read only by a later rewind to before `n` or earlier, which folds them.
- **The column.** Part 9's table gains `undoes`, `BigInteger` (`Integer` on SQLite), null: the `id` of the oldest row of the entry's group that the step undid. Every row of an insert then carries 19 keys, and a page of `bulk_insert` holds 1,721 rows at SQLAlchemy's 32,700 binds; a batch of 10,000 notes is still 6 statements.
- **What carries it to the storage.** `Filing` gains `undoes: Mapping[str, int]`, `MappingProxyType({})` by default, the `undoes` of each entry id of one call. The kernel fills it in `_call_storage` from a context variable, `REWIND_UNDOES: ContextVar[Mapping[str, int]]` in `src/vfs/storage/session_changes.py`, whose default is the same empty mapping. The walk sets it with a token around each batch call and resets it with that token in a `finally`, and nothing else sets it. `recorded` writes `filing.undoes.get(note.entry_id)` into each row it makes. A task started inside a batch call copies the variable: the storage's statistics task is one (`src/vfs/storage/backends/database/engine.py:402`) and makes no storage call; the write-behind task starts with an empty context (`src/vfs/kernel_store/behind.py:407`).
- **Which step carries a mark.** A step that undoes a row carries that row's `id`: a structural step, the row it undoes; the body write, the oldest `written` or `mode` row it puts back; the delete under a holding name, the `made` row; a step of the undo (decision 11), the rewind's own row it reverses. The move to a holding name carries none, nor does the move back of a restore with `to`, and neither does a member's `restored_with` row, which no step undoes; a run again after a stop between the move back and the delete finds the walk's `moved` row open after the `restored` row, moves the entry to `path` again and starts its two steps over, as for a holding name. The walk learns its own rows' ids by reading the record again from `n` and matching each step it sent to the row of the same entry, filed under `n`, whose `version_after` is the version the step left, the version it answered or for a delete one more; a version is given once, so no other change writes that row. Reason: a fold makes a segment only of what is wholly undone; a made entry moved aside and not yet deleted is not, and a run again then moves it back and starts over.
- **A step that changes nothing writes nothing,** as part 9 has it, and so closes nothing. The chain then still holds the rows it would have closed, and a run again plans the same step and finds it `unchanged` again.
- **How a fold reads an undone walk.** An undo's row closes the rewind's row it reverses, so its segment holds the rewind's row and the undo's, and the session's rows the rewind's row had closed stand open again, as before the rewind: the chain then runs from the session's rows to one link from the version the session left to the version the undo wrote, continuous, and a later call plans them again.
- **A member's row.** A restore through a session of a directory notes a `restored_with` row for each entry it brought back beneath it (decision 5), the eleventh word of `what`, which fits part 9's `String(16)` and is written into part 9's decisions 2 to 5 from this part's review, `ChangeWhat` of decision 5 among them.
- **No call undoes a rewind,** and none is added. Each body a rewind replaced is a version row, and each entry it took away is in the trash.
- **The schema format moves by one,** and a mount of the format part 9 sets is refused at first touch, as part 9's decision 13 does. The tree is pre-release and holds no database to migrate.

| How a rewind's own changes are marked | Verdict |
|---|---|
| Not recorded | Rejected. A file put back would stand at a version its chain does not end at, so a run again after a stop, and every later rewind to an earlier turn, would read it as changed by somebody else. |
| Recorded, with no mark | Rejected. A run again would undo the rewind's own steps and then the session's, twice the steps, and a step that re-made what the rewind took away can meet a path a later turn took and block a rewind that needs no such step. |
| Recorded, with `undoes` | Chosen: a later plan folds what is undone and does nothing for it. |
| The mark carried on part 6's label | Rejected. The label names a turn for every call of a handle; a mark is of one batch of one rewind. |

Reason: the source's decision 15, carried to part 9's record. The context variable is a second carrier beside part 6's label, which part 9's decision 6 does not bind for the life; it carries no part of the life, it is set only around a rewind's batch calls, and the storage reads it only through the one `Filing` part 9 already builds.

### 10. Each batch is shown to the policies as its own verb's step, every one before the first change, and no step type is added

**Decided 2026-12-13** (the plan's second question to this part, and the review's M1).

- **The questions.** After the plan and the proof, when the plan has at least one step and the caller is not the system authority, the rewind builds, for each batch of the plan in the walk's order, the step `_admit` would build for that batch's call, `steps.build(op, call, authority=who, via=ctx.via, mount_of=fs._mount_path_of)` (`steps.py:839`, `base.py:2645`), with the batch's own keywords and full paths; and for each one some policy is typed for, by `PolicySet.for_op(op)`, it asks `judging.judge(step, matched)` inside `decisions.consulting(fs)`. Every question is asked before the first step of the walk.
- **What a policy sees** is what it would see had the session sent the same batch itself: a `WriteStep` with the entries and the bodies put back, a `DeleteStep` with the paths and `cascade`, a `RestoreStep`, a `MoveStep` with its pairs. A policy typed `DeleteStep | MoveStep` that refuses `step.touches("/contracts")`, the shipped policies page's own example, is asked about a rewind that deletes or moves beneath `/contracts`, and refuses it. A policy typed `Mutation` is asked once a batch.
- **The bodies of a question.** A `WriteStep` carries its bodies, so when some policy is typed for `write`, the bodies of each write batch are read for its question by `read_versions`, a page of `BLOB_PAGE_BYTES` at a time, and dropped once it is answered; the walk reads them again for the write. When no policy is typed for `write`, no body is read for a question.
- **Denied.** One denial stops everything: nothing is put back, the memory is not rewound, and `rewind` raises `vfs.permission_denied.policy` with a report whose error is `judging.policy_refusal(op, step, verdict, answer=Rows[Change])` of the batch denied.
- **Allowed.** The walk runs inside `decisions.within(fs)`: its steps are not shown to the policies again, and the storage judges the caller's rights on each (`base.py:2583-2584`).
- **The undo is not shown to the policies** (decision 11). It returns each entry to where the walk found it, a state the policies' answers began from.
- **A preview is not shown to the policies.** It changes nothing, and a policy may pause for a person; a preview does not foresee a policy's answer.
- **Interrupted.** No job exists on `dev`, and a policy answers allow or deny. The spec that builds the job says what a rewind's questions wait for; nothing in this part assumes one.

| | Verdict |
|---|---|
| Each step shown to the policies as its own write, delete or move, asked as the walk reaches it | Rejected. A policy that denied the tenth batch would stop the walk with nine put back, which the ruling forbids, and a review policy would be asked with the files half put back between answers. |
| One `RewindStep` for the whole rewind, with every path it changes (this part's first draft) | Rejected. A policy typed for one verb, the shipped page's example among them, is not asked about deletes and moves it is written to refuse; a policy typed `Mutation` sees paths with no verb and no body; and the seam would need a second map of steps that are not ops. |
| Each batch shown as its own verb's step, every question asked before the first step | Chosen. Every policy sees what it is typed for, and a denial changes nothing. |

Reason: a policy guards what an agent does, and a rewind puts files back by the same verbs an agent sends, so a policy is asked as it would be had the session sent them, and asked before anything changes so that all or nothing holds. The cost is one question a batch, 40 for 10,000 writes, deletes or restores and 1,000 for 10,000 moves (Cost), each a call of the host's own function.

### 11. The walk sends each batch through the kernel's verbs as the handle's authority, each in its own transaction, and a walk stopped by a race undoes what it sent before it raises

**Decided 2026-12-13** (the plan's ruling that a rewind that puts files back is all or nothing, kept whole after the plan).

- **Through the kernel's public verbs,** `fs.write`, `fs.delete`, `fs.restore` and `fs.move`, with full paths, as the handle's authority, inside `decisions.within(fs)`, with part 6's label bound to the cut (decision 9). Not through the handle: a step is not held to the session's stamps, makes no stamp, and is not refused by part 7's decision 8, since the cut's turn is still live.
- **Each batch is its verb's own transaction** on its own mount, with what that verb holds: part 9's life's point, shared, and its confirm (part 9, decision 8); on SQLite the mount's one writer for the batch's body; on Postgres the mount's lock row for a delete, a restore and a move, from its first statement to its commit. Nothing is held between batches.
- **Every step is held to a vid,** and a step therefore never lands on an entry that changed after the vid it carries was read: a file's step on the vid the plan read or the step before answered; a directory's on the vid read by the `stat` just before its batch, which stands for the plan's check of its path and liveness; and a restored directory's delete on a vid for every entry beneath it, read just before the call (decision 5).
- **A step refused by a race stops the walk.** A refusal of a vid, a path, a parent, a right or a check made just before a call means another caller changed something after the plan. The batch refused changed nothing, by its verb's own all or nothing on one mount, which the probe ran on both engines. No later batch is sent on any mount.
- **The undo.** The walk then reads the record again from `n` to learn its own rows' ids (decision 9), and reverses each batch it sent, newest first across every mount, by decision 5's table applied to its own rows: a body it wrote is written back to the body the session left, read by `read_versions` at the version the session's last row left; an entry it deleted is restored, held to the vid of the row the delete left, read by a batch `stat` of the trash paths; an entry it restored is deleted, a directory with every entry beneath it named and held as decision 5 says, its members known by the `restored_with` rows its own restore wrote; an entry it moved is moved back. Each step of the undo on an entry is held to the vid the undo's step before it on the same entry answered; the first is held to the vid the entry's last walk step answered, or, where that step was a delete, to the vid of the row the delete left, read by the batch `stat` of the trash paths just before the batch. Reason: newest first, an entry's later walk step is undone before its earlier one, and that undo moves the entry past the version the earlier walk step answered; run on both engines with no other caller, an undo held to its own walk step's answer was refused `vfs.conflict` at its second step on a made file moved to its holding name and deleted there, on a directory restored with `to` and moved back and deleted, and on a file moved and then written, and each second step held to the vid the undo's step before it answered was served. Once a step of the undo on an entry is refused, no earlier step on that entry is sent, and the entry is `left`. Each step carries in `undoes` the `id` of the walk's row it reverses. A batch of the undo is cut as the walk's are.
- **A step of the undo refused by a further race.** Its batch changed nothing, so the undo sends the steps of that batch again one a call, and goes on with the rest. Only the entries another caller changed are left, and the entries whose undo an entry left before them stands in the way of, at their path or their parent. Each is named in the report as `left` (decision 2), at the path it stands at, and the rewind raises the kind of the refusal that stopped the walk. Run on both engines, a batch of three bodies put back, of which another caller then wrote one, was refused whole as one batch of the undo and, sent one step a call, returned the other two. And where the walk deleted the made file M at `/y/p.txt` and moved A back there, and another caller then edited A, the undo's move of A was refused `vfs.conflict`, and the undo's restore of M, which nobody changed, was refused `vfs.exists` at the path A still holds; both are `left`.
- **The answer.** The memory is not rewound. The report has the refusal that stopped the walk, and a `left` error and a row for each entry the undo could not return; it has no row for an entry the undo returned.
- **What a second call does.** It plans as any call does. An entry the undo returned is folded back to the session's rows (decision 9) and planned again; the entry whose race stopped the walk has a gap in its chain and is `changed`, a block, so the second call changes nothing and raises with it, until the host decides as decision 7 says. An entry left as the rewind put it is folded as put back and needs no step; the first answer named it, and the second call does not claim to have finished it.
- **The walk does not wait between batches and is not cancelled by this part.** A cancel of the task that runs it, or a crash, ends whichever batch is in flight, which its transaction rolls back, and sends no undo, since nothing races: the same call then reads the record, folds the batches done (decision 9) and finishes the walk.

| A walk stopped after the plan | Verdict |
|---|---|
| Left standing for the same call to finish | Rejected. After a race the raced entry is `changed` on every later call, so nothing finishes it, and the files stay half put back. |
| Undone, newest first, each step held to the vid the walk's step on the same entry answered | Rejected. An entry the walk stepped twice is moved past that vid by the undo of its later step, so the undo is refused on it with no other caller, as run on both engines. |
| Undone, newest first, each step held to the vid the entry was last left at, by the undo's step before it or, for its first, by the walk | Chosen. All or nothing holds but where another caller also changes an entry inside the undo, and that entry is named. |
| Undone with no vid, so that it cannot be refused | Rejected. It would overwrite or take away another caller's change to an entry the walk had put back, which is the one thing this part must never do. |

Reason: a step is an ordinary change in everything but who asked for it. Rights, the version mint, the index's dirty marks and the chunked builders come with the verbs and are not built twice; and the undo is the same table run over the walk's own rows, so it needs no step of its own.

### 12. A preview returns the same report and changes nothing

- **`rewind(before_turn=, files=True, preview=True)`** runs decision 1's steps 1 to 4: the plan, the reads and the proof. It returns `Rewind(before_turn=before_turn, turns=0, stamps=0, files=report, edges=count)`.
- **The report** has a row for each entry the rewind would put back, with the `status` it would end with and the path it would end at; its `version` and `vid` are the ones it has now. It has an error for each block, as the rewind would raise.
- **It changes nothing:** no `INSERT`, `UPDATE` or `DELETE` on any mount or on the kernel store, and no policy is asked.
- **It foresees everything the rewind checks before its first step:** every reason of decision 2's table, a missing right included, but not a policy's answer (decision 10). It does not foresee another caller's change between it and a later rewind; the rewind's own plan reads everything again.
- **A preview does not raise for a block;** it returns the blocks in its report. It raises only where a rewind with files would raise before its plan: an id that is not a turn of the session, or a session that is not stored.

Reason: a person asked to approve a rewind must be shown what it would do, and a host must be able to ask before it acts.

### 13. The memory is rewound after the files, in part 7's one commit, which also moves each put-back file's kept stamp

- **The order.** After the last batch, part 7's `rewind_turns` runs its one `commit`. Its four statements are unchanged.
- **Two steps are added to the same commit,** after part 7's (e), the delete of turns: (f) `current_stamps(store, transaction, key, paths)` of part 5 for the full path of every file the report shows live, by this call or by an earlier try of it whose memory commit did not run; (g) `write_stamps(store, transaction, rows)` of part 5 with one row for each path whose current stamp's `vid` equals the entry's `before_vid` of decision 6: the path, the entry's vid now, no `request_key`, no `held`, and the turn number of the highest live turn below `n`, or 0 when none is. This part writes no statement of its own against `vfs_session_stamps`.
- **Why the stamp moves.** A file put back is the same entry at a later version, so a kept stamp names its earlier vid, and the session would refuse its next change as changed though the file holds exactly what it was shown. The stamp moves only where the kept memory holds exactly the state put back; a session that last saw another state keeps its stamp, and its next change is refused until it reads the file.
- **In the same commit,** so that no reader sees the memory rewound and the stamps not moved, and the session's row is held `FOR UPDATE` by the commit's first statement as part 7 has it, which orders every writer of the session's records and no reader.
- **A rewind whose plan holds no step** runs this commit at once.
- **A turn started while the walk runs** has a number above `n`, and the commit removes it with its changes left in the files. A host runs one rewind of a conversation at a time and starts no turn while it runs, as it runs one turn at a time.

| How the stamps are moved | Verdict |
|---|---|
| One `UPDATE ... FROM (VALUES ...)` joining the paths | Rejected. Run on SQLite with no statistics, its planner put the session's stamps outside the values and scanned the values once a stamp: about 18 s for 10,000 paths, where Postgres took 0.9 s. |
| Part 5's `current_stamps` and `write_stamps`, in part 7's commit | Chosen. By the primary key on both engines: the read of 10,000 current stamps took 154 ms on SQLite and 167 ms on Postgres in two statements. |
| In a commit of their own after the memory | Rejected. A stop between the two leaves a stamp that refuses the session's next change of that file once. |

Reason: the source's decision 14, carried into part 7's commit.

### 14. A destroyed entry blocks, as `gone`, unless the session made it, and no version a rewind needs is held back from a destroy

**Decided 2026-12-13** (the plan's third question to this part).

- **An entry the mount no longer holds is `gone`:** a `destroyed` row in the session's own chain, or an entry `find_entries` does not find. It is a block, and with it nothing is put back, but for an entry the session made: one made and then destroyed, by the session or by the retention pass, was absent before the cut and is absent now, and needs nothing (decision 4).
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
| a block found by the plan | nothing changed | raises again until the block is cleared, or for good on `changed` and `gone` (decision 7) |
| a policy's denial | nothing changed | asks again |
| a step refused by a race after the plan | the batches sent undone, newest first; the files as the session left them | plans again; the raced entry is `changed`, and it raises with that block and changes nothing |
| a step of the undo refused by a further race | every other entry returned; that entry, and any whose undo it stands in the way of, as the rewind put it, named `left` in the answer | folds it as put back and does not claim to finish it; the raced entry still blocks as `changed` |
| a crash or a cancel inside a batch | the batches before it put back; that batch's transaction rolled back; no undo | plans what is left and finishes the walk |
| a crash or a cancel inside the undo | the undo's batches before it done, that batch rolled back | plans every entry from where it stands: what the undo returned is open again, what it did not is folded as put back, and the raced entry blocks |
| a crash, a cancel or a race between the move to a holding name and the delete there | the made entry live at `<name>.vfs-rewound-<id>`, seen by every caller of its directory | moves it back to its path and starts its two steps over (decisions 6 and 9) |
| a crash or a cancel between the move back of a restore with `to` and the delete there | the entry live at `path_before`, where it stood deleted before the session's restore | moves it to `path` again and starts its two steps over (decisions 5 and 9) |
| a crash between the last batch and the memory's commit | every file put back, the memory not rewound | finds every chain folded, sends no step, and commits the memory |
| a crash inside the memory's commit | as before the commit | as the row above |
| the session ended while the walk runs | a batch refused by part 9's confirm, `vfs.not_found`; no undo is sent, since each of its steps would be refused by the same confirm; every entry the walk put back is named `left` | refused: the session is not stored |
| two rewinds of one session at once | each entry put back once, by whichever step's vid holds; a walk whose step is refused reads the cut again, and where the other rewind removed the turn it undoes nothing and is `vfs.not_found` | the second is refused at a step, or at its memory commit by part 7's decision 9 when the first removed its cut |
| a turn started during the walk | its changes left in the files, its turn removed | as decision 13 says |

### 17. Where the code lives

- `src/vfs/rewind.py`, new: the plan, the fold, the questions to the policies, the walk, the undo, the report, `REWIND_BATCH`, `REWIND_MOVE_BATCH`, `HOLDING_SUFFIX = ".vfs-rewound-"`. The handle's `rewind` calls it when `files` is true.
- `src/vfs/session_records.py`: `Rewind` gains `files` and `edges`.
- `src/vfs/session.py` and `src/vfs/sync_session.py`: `rewind` takes `files` and `preview`.
- `src/vfs/storage/session_changes.py` (part 9's): `Filing.undoes`, `REWIND_UNDOES`, `EntryNow`, `PathNow` and `Beneath`.
- `src/vfs/storage/protocol.py`: `find_entries`, `read_versions` and `entries_beneath` on part 9's `SupportsSessionChanges`.
- `src/vfs/storage/backends/database/session_changes.py` (part 9's): `recorded` writes `undoes`; `find_entries`'s four statements; `entries_beneath`'s one.
- `src/vfs/storage/backends/database/backend.py`: `find_entries` and `entries_beneath`, and `read_versions` in place of `_read_versions`.
- `src/vfs/models/rows.py`: the column `undoes`; the schema format.
- `src/vfs/base.py`: `_call_storage` fills `Filing.undoes` from `REWIND_UNDOES`.
- `src/vfs/kernel_store/rewinds.py` (part 7's): `rewind_turns` takes the put-back files and runs decision 13's two steps, (f) and (g).
- The `restored_with` notes and the `restored` row's `path_before` are part 9's, built with its record in `src/vfs/storage/backends/database/trash.py`, as part 9's decision 4 now says.
- No module of the policy seam changes: `steps.py`, `decisions.py` and `judging.py` are used as they are.

## Cost

Costed against the reference deployment of `AGENTS.md`. A rewind with files is a person's act: a user who edits or regenerates a message and asks for the files back. No public measurement of how often that happens exists; as an *assumption*, one in ten prompts is edited or regenerated and one in four of those asks for the files, about 1,000 rewinds with files a day across 150,000 verb calls, most of them over a few entries. The figures below are for the ceiling, a session whose removed turns changed 10,000 entries, as a batch through a session can.

- **Per rewind, before any step.** One `query` of the kernel store for the life and the cut. On each mount: part 9's read, 2 statements for 10,000 rows (8,333 rows in 2 statements, 22 to 23 ms, on a stand-in among 110,000); `find_entries`, 4 statements a membership chunk, one chunk for 10,000; for each directory the session restored, `entries_beneath`, one statement a page of 5,000; one proof by `admits` for each batch, a read transaction each: 40 for 10,000 writes, deletes or restores at 250, and 1,000 for 10,000 moves at 10. No statement grows with the number of entries: each is cut at the membership budget, the record's page or the batch.
- **Per rewind, the questions.** Only for a caller that is not the system authority, and only for a verb some policy is typed for: one call of the host's function a batch, the same 40 or 1,000; for a policy typed for `write`, the bodies are read twice, once for the questions and once for the walk, 3 statements a page of `BLOB_PAGE_BYTES` each time. Nothing is held while a policy answers.
- **Per rewind, the walk.** Each batch is a change through a session, so it also pays part 9's read of the life before its storage call and its confirm inside it, one shared advisory lock on Postgres. A batch of writes is 9 statements and 3 more to read its bodies; a delete 4; a restore 6; a move 125 for 10, about 12 a moved file. 10,000 bodies are 40 batches, about 480 statements; 10,000 deletes 160; 10,000 restores 240. These figures count the statements that read or write a row of a table. As built and counted at the engine, with each call's transaction control, its reads of rights and SQLite's statistics step, a batch of writes sends about 40 statements: 23 for the write, 6 for the read of its bodies and 6 for a read of their sizes before it, which cuts a group at `REWIND_BODY_BYTES` and reads each body twice. 10,000 bodies sent 1,617 statements on SQLite and 1,330 on Postgres, a preview of them 166, and 300 moves 4,543, as the part's code review measured; the test of 10,000 bodies holds the count under 45 a batch. 10,000 moves are about 125,000 statements and, as run at 25 a batch, about 100 s on either engine. A restored directory is one delete of its own, one more range read just before it, and a delete that names every entry beneath it: 7 statements for 1,010 entries on both engines. A directory restored with `to` is first moved back, one move of its own whatever is beneath it: 19 statements for 1,010 entries, as run. A walk that alternates verbs cuts its batches short, down to one step a call; 10,000 alternating steps are 10,000 calls.
- **Per rewind, the undo, only after a race.** One more read of the record, and at most the walk's own batches again, reversed; a batch of the undo refused by a further race is sent again one step a call, at most `REWIND_BATCH` calls for each such batch.
- **Per rewind, after the walk.** Part 7's four statements and part 5's read and write of stamps, by the primary key: 10,000 paths read in 2 statements, 154 ms on SQLite and 167 ms on Postgres.
- **Per rewind, the rows it writes.** One row of part 9's record for each step, about 220 bytes with its index on Postgres by part 9's measure; 10,000 for a rewind of 10,000 entries, and as many again for an undo. They are removed with the session (part 9, decision 10).
- **Per restore of a directory through a session,** costed in part 9's Cost, where it is now written, with an assumed rate: one read of its members by the set's root in place, one statement for each chunk of roots on `ix_vfs_entries_trash_root_path`, which part 9's decision 2 puts in place of `ix_vfs_entries_trash_root`; one read for each chunk of member directories, a join of their `(root, low, high)` values with one range of that index for each, the set's root and the directory's path bounds, never one read a directory: beside a deleted set of 224,401 rows, the read of 10,000 of its member directories took 969 ms on SQLite and 688 ms on Postgres on that index, where on `ix_vfs_entries_trash_root` it took 245,316 ms and 40,432 ms, and `dev`'s own `restore(paths=)` of them 226,130 ms on SQLite, which the index brings to 15,173 ms; none more for a restore with `to`; and one `restored_with` row for each entry it brought back: a directory of 10,000 entries writes 10,001 rows in part 9's insert of 6 statements, about 2.2 MB with its index on Postgres, held by the session's record until it ends. Restores are a share of the 5,000 deletes a day of the reference deployment, and the restore already updates every member's row, so the read and the rows are of the same order as the work it does; the notes are held in memory until the insert, about 200 bytes a member, 200 MB for a restore of a million entries, which is the profile of this design and not a limit; the direction, as part 9's Cost names it, is an `INSERT ... SELECT` of the members once the root's note is written.
- **Per verb call, per file write, per index visit.** Nothing but the restore above. The column `undoes` is null on every other row and costs a row nothing when null, as part 9 measured of `context_before`; it adds one bind a row to part 9's insert, which keeps 10,000 notes at 6 statements. `_call_storage` reads one context variable a storage call.
- **Locks, and who waits.** No lock is held between batches, and the kernel store is touched only by the first `query` and the last `commit`.

| What is held | For how long | Who waits |
|---|---|---|
| SQLite's one writer, by each batch | the batch's body, as run four times at the declared sizes: a write of 250 72 to 83 ms, a delete of 250 30 to 34 ms, a restore of 250 47 to 57 ms, a move of 10 100 to 109 ms; a restored directory's delete of 1,010 entries 107 ms; a move back of a directory restored with `to`, 1,010 entries, 78 ms | every writer of that mount's file; no reader: a plain read answered in 0.8 ms, and `read` and `stat` before a batch of 10,000 ended |
| Postgres' mount lock row, by a batch of deletes, restores or moves | from its first statement to its commit: a delete of 250 48 to 51 ms, a restore of 250 79 to 83 ms, a move of 10 123 to 146 ms; a restored directory's delete of 1,010 entries 251 ms; a move back of a directory restored with `to`, 1,010 entries, 129 ms | every delete, restore, move, copy and destroy on that mount, as run; no read, and no write of another file, which answered at 263 ms beside a batch of 10,000 |
| Postgres' row locks, by a batch of writes | to its commit: 200 to 478 ms for 250 | a change of the same files only |
| part 9's life's point, shared, by each batch | to its commit | the ending of this session alone |
| the session's row `FOR UPDATE`, by the memory's commit | that commit | every writer of this session's records; no reader (part 7, decision 4) |

- **The batch sizes come from the hold.** At the peak about 20 calls a second arrive, three in four of them reads, which wait on nothing here. `REWIND_BATCH`, 250, keeps a batch's hold of a lock other writers need near a tenth of a second on both engines, and `REWIND_MOVE_BATCH`, 10, does the same for moves, whose builder sends a dozen statements a file; both were run at those sizes. A restored directory's delete holds its lock for as long as its subtree takes, which is what the session's own restore of it held.
- **Memory.** The plan holds about 500 bytes a row, 5 MB for 10,000; the walk holds at most one page of bodies, `BLOB_PAGE_BYTES`, or one body when it is larger; the report holds one row an entry.
- **What the move builder costs is `dev`'s.** A rewind of 10,000 moves costs what 10,000 moves through the batch verb cost today; a move builder that sent a fixed number of statements a batch would bring it near the cost of a delete, and nothing in this part would change with it.

## Left as it is

- **Part 7's rewind without files,** its four statements, its answer and its refusals.
- **Part 9's record,** but for the column `undoes` and `Filing.undoes`; its read, its ending, its confirm, and the `restored_with` rows now written into it.
- **Every verb's builder, its precondition and its locks,** as part 9 leaves them. The rewind sends ordinary calls.
- **The policy seam.** No step type, map or method is added; a rewind's questions are the steps the verbs already have.
- **The trash, the retention pass and `destroy`.** No hold is added.
- **`chmod`,** which keeps no precondition; a rewind puts a bit back by a write.
- **The planned job.** Its spec registers the rewind's kind when it is built.

## Tests

Written first, each seen failing before the code that passes it, at the layer the behaviour lives.

- **`tests/storage/database/test_session_changes.py`** (part 9's file), on SQLite and on the Postgres leg:
  - `::test_a_row_written_under_rewind_undoes_carries_its_mark_and_others_carry_null`
  - `::test_rewind_undoes_is_reset_after_a_batch_call_that_raises`
  - `::test_find_entries_answers_a_live_and_a_deleted_entry_with_its_vid_now_and_its_vid_at_the_version_asked`
  - `::test_find_entries_says_whether_a_deleted_row_is_the_newest_at_its_path_counting_rows_the_caller_may_not_list`
  - `::test_find_entries_answers_a_deleted_rows_set_root`
  - `::test_find_entries_counts_a_directorys_live_children_and_answers_a_path_with_its_live_entry`
  - `::test_find_entries_sends_four_statements_for_10000_entries`, counted
  - `::test_find_entries_answers_an_entry_the_caller_may_not_list_as_absent`
  - `::test_entries_beneath_answers_a_live_directorys_subtree_and_a_deleted_ones_set_one_statement_a_page`, counted, with an entry the caller may not list among them
- **`tests/base/test_session_rewind_files.py`**, new, on SQLite, through `fs.session` and a real mount:
  - `::test_a_write_an_edit_and_an_append_are_put_back_by_one_write_of_the_body_before`
  - `::test_a_made_file_and_a_made_directory_go_to_the_trash`
  - `::test_a_write_with_parents_and_a_copy_of_a_tree_are_put_back_with_each_directory_after_what_is_beneath_it`
  - `::test_a_move_over_a_file_is_put_back_with_the_replaced_file_restored`
  - `::test_a_deleted_file_is_restored_and_a_moved_file_is_moved_back`
  - `::test_a_file_moved_away_and_replaced_by_a_new_file_comes_back_to_its_path`
  - `::test_a_made_file_where_the_session_deleted_another_is_deleted_under_a_holding_name`
  - `::test_a_made_entry_left_at_its_holding_path_is_moved_back_and_its_steps_start_over`
  - `::test_a_holding_name_that_would_be_too_long_blocks_as_name_too_long`
  - `::test_a_chmod_is_put_back_by_a_write_with_the_bit_before`
  - `::test_a_swap_of_two_files_through_a_third_path_is_undone`
  - `::test_a_directory_moved_after_its_files_were_edited_is_moved_back_with_them`
  - `::test_a_restored_directory_goes_back_to_the_trash_with_its_members_as_one_set`
  - `::test_a_restored_directory_with_another_callers_file_at_any_depth_blocks_as_not_empty`
  - `::test_a_restored_directory_whose_member_another_caller_wrote_blocks_as_not_empty`
  - `::test_a_directory_restored_with_to_is_moved_back_to_where_it_was_deleted_and_deleted_there_with_every_member`
  - `::test_a_file_restored_with_to_is_moved_back_and_deleted_at_the_path_it_was_deleted_at`
  - `::test_a_restore_with_to_whose_earlier_path_another_caller_took_blocks_as_path_taken`
  - `::test_a_member_directory_restored_by_the_session_goes_back_to_the_trash_as_a_set_of_its_own_with_what_it_brought_back`
  - `::test_a_file_made_and_deleted_or_destroyed_in_the_removed_turns_needs_nothing_and_is_unchanged`
  - `::test_a_file_made_in_a_directory_the_session_then_deleted_is_deleted_again_after_the_directorys_restore`
  - `::test_a_made_and_deleted_file_in_front_of_an_older_deleted_file_is_restored_and_deleted_under_a_holding_name`
  - `::test_a_made_directory_is_deleted_held_to_its_vid_and_another_callers_directory_at_its_path_blocks`
  - `::test_a_file_changed_by_another_caller_blocks_and_nothing_is_put_back`
  - `::test_a_change_of_another_caller_between_two_of_the_sessions_blocks_as_changed`
  - `::test_a_path_taken_by_another_caller_blocks_as_path_taken`
  - `::test_a_restore_or_a_move_back_into_a_directory_another_caller_deleted_blocks_as_no_parent`
  - `::test_a_made_directory_holding_another_callers_file_blocks_as_not_empty`
  - `::test_a_destroyed_entry_blocks_as_gone`
  - `::test_a_missing_right_found_by_admits_blocks_before_any_step`
  - `::test_a_block_on_one_mount_stops_every_mount`
  - `::test_a_block_raises_with_every_block_and_leaves_the_memory_and_the_files`
  - `::test_a_policy_typed_delete_step_is_asked_about_a_rewind_that_deletes_beneath_its_path_and_its_denial_changes_nothing`
  - `::test_every_batch_is_asked_before_the_first_step_and_no_step_is_shown_again`, the questions and the statements counted in order
  - `::test_a_write_step_question_carries_the_bodies_put_back_and_none_are_read_when_no_policy_is_typed_for_write`
  - `::test_the_system_authority_is_asked_no_policy`
  - `::test_a_step_refused_by_a_race_undoes_every_batch_sent_and_leaves_the_files_as_the_session_left_them`
  - `::test_an_undo_step_refused_by_a_further_race_is_sent_one_a_call_and_its_entry_is_named_left`
  - `::test_an_undo_step_blocked_by_an_entry_left_before_it_is_named_left_too`
  - `::test_an_undo_of_an_entry_the_walk_stepped_twice_returns_it`, for a made file under a holding name, a directory restored with `to`, and a file moved and then written, the walk stopped by a race on another entry
  - `::test_a_block_after_an_earlier_try_stopped_part_way_names_each_entry_that_try_put_back_as_left`
  - `::test_an_undone_walk_moves_no_stamp_and_the_next_edit_of_an_entry_it_changed_is_refused`
  - `::test_a_second_call_after_an_undone_walk_blocks_as_changed_and_changes_nothing`
  - `::test_an_undone_walk_folds_so_that_a_later_rewind_plans_the_sessions_rows_again`
  - `::test_a_rewind_stopped_by_a_cancel_inside_a_batch_is_finished_by_the_same_call`
  - `::test_a_rewind_stopped_between_the_files_and_the_memory_is_finished_by_the_same_call_with_no_step`
  - `::test_a_later_rewind_to_an_earlier_turn_folds_what_an_earlier_rewind_put_back`
  - `::test_a_rewind_without_files_then_one_with_files_puts_back_the_removed_turns_too`
  - `::test_a_preview_returns_the_report_and_sends_no_insert_update_or_delete`, counted on both stores
  - `::test_a_preview_returns_its_blocks_and_does_not_raise`
  - `::test_a_preview_answers_turns_and_stamps_as_zero`
  - `::test_preview_without_files_is_refused_invalid`
  - `::test_a_put_back_files_kept_stamp_moves_to_its_new_vid_and_its_next_edit_goes_through`
  - `::test_a_stamp_of_another_state_is_kept_and_the_next_edit_is_refused`
  - `::test_edges_are_not_put_back_and_are_counted`
  - `::test_a_rewind_of_10000_written_files_sends_a_bounded_number_of_statements`, counted by batches and the statements of each, marked `slow`
- **`tests/base/test_session_fork.py::test_a_rewind_of_the_fork_puts_back_only_what_the_fork_changed`,** named by part 8's review L6, needs part 8's `fork`. A test that needs two parts is written by whichever of them lands second (the plan, "The order"): it is written by this landing when part 8 is on `dev`, and by part 8's landing when it is not. It holds a file changed by the parent and another by the fork after the fork, and a rewind of the fork with files that puts back the fork's file and leaves the parent's.
- **The Postgres leg** of `tests/base/test_session_rewind_files.py`: `::test_a_read_and_a_write_of_another_file_answer_while_a_batch_holds_the_mount_lock_row`, counted by the calls that answered before the batch committed; `::test_a_walk_sends_its_batches_at_the_declared_sizes`; and `::test_a_restored_directorys_delete_is_refused_when_another_caller_writes_beneath_it_after_the_read`, the write sent between the read and the call by a hook, and the vids the delete carries those of that read.
- **`tests/test_sync.py`:** the twin `Session.rewind` takes `files` and `preview`.
- **Part 9's `tests/storage/database/test_session_changes.py::test_the_notes_of_one_call_are_in_the_order_its_changes_take_effect`,** written in to part 9's Tests from this part's review, pins the order the walk rests on; its restore tests, written in from the review's second round, pin the `restored_with` rows of each restore builder and the `path_before` of a restore with `to`.

## Scope

- **In:** `files=` and `preview=` on `rewind`; the plan, the fold, the questions to the policies, the walk, the undo, the report, the preview; `find_entries`, `read_versions` and `entries_beneath` on part 9's protocol; `undoes` and `Filing.undoes`; the move of kept stamps in part 7's commit.
- **Out:** the job and a rewind's questions to a policy that waits (the job spec); a call that undoes a rewind; putting back edges, rights, mounts or anything outside vfs; a cheaper move builder; a diff of what would change; a plan streamed per mount.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md),** "Rewind": `session.rewind(*, before_turn, files=False, preview=False)`; that with files it is all or nothing, raises with every block when any entry cannot be put back, and changes nothing then; that a rewind stopped by another caller's change after its plan undoes what it put back before it raises, and that an entry another caller also changed inside the undo is named `left` and stands as the rewind put it; the reasons `changed`, `not_there`, `gone`, `path_taken`, `no_parent`, `name_too_long`, `not_empty`, `left` and a missing right, with `no_version` and `partly` removed; `Rewind.files` is a `Rows[Change]` and `Rewind.edges` a count; the statuses; that a rewind stopped by a crash or a cancel is finished by the same call, and that no job holds a rewind; and, in place of "one step, `RewindStep`", that each batch is shown to the policies as its own verb's step before anything changes.
- **[The how-to](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md)** the planned page links to: a preview first, then the rewind, and what to do with a block and with a `left` entry.
- **`documentation/reference/python-api/policies.md`:** beside "VFS shows it each step it is typed for", that a rewind with files shows each policy every batch it will send, as that verb's step, all before the first change, so the page's own `DeleteStep | MoveStep` example refuses a rewind that deletes or moves beneath `/contracts`; that the walk's steps are then not shown again, and an undo after a race is not shown; and that "all 16 write-gated verbs" stands, since a rewind adds none.
- **`documentation/reference/python-api/steps.md`:** no change, since no step type is added; a sentence that a rewind's batches are shown as the ordinary steps of their verbs.
- **`documentation/maintainers/kernel-store.md`:** that part 7's rewind commit also moves the kept stamps of put-back files through part 5's functions, as its steps (f) and (g).
- **The glossary:** "rewind" gains putting files back, the undo after a race, and that its batches are shown to policies as ordinary steps.

## Earlier decisions this reverses

- **The rewind spec's decision 10,** "A rollback puts back what it can and reports the rest". Reversed by the plan's ruling that a rewind with files is all or nothing, which this part keeps after the plan by the undo. Its `partly` is dropped.
- **The rewind spec's decision 8, in part:** it rested on a tombstone holding its path. On `dev` a deleted row holds no name; the holding name is kept only for a restore at the same path.
- **The rewind spec's decision 13:** a rollback as one `RewindStep`. Each batch is shown to the policies as its own verb's step instead, every one before the first change, and the planned page's "one step, `RewindStep`" is rewritten.
- **The rewind spec's decision 15, in part:** its marker of a rollback's id and its `settled` rows. A step's row carries `undoes` alone, and an entry needing no step writes nothing.
- **The rewind spec's decisions 5 and 11, in part:** `find_entries` names an entry by its id inside the storage, not by a vid at a path, since part 9's record holds the id; `Rewind.files` is a `Rows[Change]`, not a `Result`; `no_version` is `gone`.
- **The rewind spec's decision 18, in part:** part 9 records edges, and this part still puts none back.
- **Part 7's decision 1, in part:** "No right is judged and no policy sees a step" holds for a rewind without files; with files, the storage judges every step and a policy is asked about every batch.
- **Part 7's decision 2, in part:** the field `files: Result | None` is `files: Rows[Change] | None`; and `turns` is 0 in a preview, which removes no turn, where part 7 says "`turns` is at least 1".
- **Part 9's decision 3 as it stood at `91200d6f`:** "An entry beneath a moved, deleted or restored root has no row". Written into part 9 from this part's review: it holds for a move and a delete, and a restore through a session of a directory notes each entry it brought back as `restored_with`, the eleventh word of `what`, and a restore with `to` keeps `path_before` on its `restored` row, so that a rewind can tell a member from an entry another caller put beneath the directory and send a restore with `to` back to where it was deleted. Part 9's decisions 2 to 5, its Cost and its Tests now say so.
- **Part 9's decision 6, in part:** a context variable carries the rewind's marks to `Filing` beside part 6's label, for a rewind's batch calls only.

## Not checked

- **Nothing of this part is written.** `find_entries`, `entries_beneath`, the fold, the holding name, the questions, the walk and the undo were not run as code; the probe ran the verbs a walk and an undo would send, as the system authority, the reads they rest on as plain statements, and two stand-in tables.
- **A restore's member notes** were not built; the reads they rest on were run as plain statements on both engines: a set's members by its root, one statement on `ix_vfs_entries_trash_root`; a member directory's by its root and its path range; and a restore with `to`'s at their new paths.
- **That the ids of one call's rows follow its notes' order** was read from how part 9 inserts them, not run; part 9's new test reads them back by `id`.
- **`find_entries` on a table of millions of rows.** Its id read was run only on a table where the ids asked were most of its rows, where both engines scanned it, and 100 ids were read by `ix_vfs_entries_entry_id`; the trashed-path, live-path and children reads were not run at that size.
- **A walk and its questions as a named caller,** whose every step the storage judges against grants and whose batches a policy is asked about, were not run; the probe's calls were the system authority's.
- **A rewind across several mounts, and a mount whose storage is not the database storage,** were not run.
- **How often a rewind with files is asked, and how often one meets a race,** are assumptions; no public measurement was found.
- **Parts 2 to 9 were read at `c71e8037`:** part 7's decisions 1 to 3 and 14, beside its whole text read for the draft, part 9's decisions 2 to 9 and its Tests, part 5's decisions 4 to 6 and 18, and parts 2, 3, 6 and 8 where they meet this part.

## One line

A rewind with files reads the session's record of every mount, folds what earlier rewinds undid and what the session made and removed, puts nothing back unless every entry stands exactly as the session left it and every path it needs is free with its parent there, asks each policy about every batch before the first change, then undoes the removed turns newest first through the ordinary verbs held to vids, writing each body once, moving what a restore with `to` brought elsewhere back to where it was deleted, and deleting a restored directory only with every entry beneath it named and held to the read that listed it, undoes what it sent when another caller races it, and rewinds the memory and the kept stamps in one commit at the end.
