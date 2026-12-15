# A session keeps the version of each file it was shown, sends each change with that version, and a change to a file that moved on is refused as `vfs.conflict.changed`

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It was reviewed once, and [the review](reviews/2026-12-13-part-5-spec-review.md) found it not yet fit to build; it was amended the same day to answer every finding, together with part 6, whose review found the same defect in which of a path's stamps is current. Decision 5 now decides that rule for both parts, with its statements run on both engines, and what a stamp of a removed turn means. A second round of the review found it not yet fit again, and it was amended once more the same day: a keyed `move` keeps its source's filled vid (decision 9), a keyed stamp names the caller with the key (decisions 1 and 7), the trim takes its eight by the order of put and puts the rest behind again (decision 12), the direction of import between the stamps and the turns is fixed (decision 18), and decision 5 states what two flushes that overlap on Postgres leave. A third round found the guard's step 4 sent a null stamp as written before it compared the request id, and it was amended that day: step 4 compares the request id first (decision 6), part 3's session folder is named in the owner of a request id, the whole set of functions that moves with `request_id_of` is named (decision 7), and a close and a drain are stated for the trim (decision 12). Nothing is built. It is part 5 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [what a session remembers](../2026-11-22-the-session-remembers-what-it-read/spec.md) under the plan's rulings 1, 3, 12, 20, 27 and 32 and its rulings in force. It rests on the session's handle, the kernel store and the preconditions of the changing verbs, all built, and on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), which is fit to build and not built. Three probes were run for it: what a read and a change report on `dev` ([the probe](probes/part_5_what_a_read_and_a_change_report_on_dev.py), [its output](probes/part_5_what_a_read_and_a_change_report_on_dev_output.md)); the statements on the new table on SQLite and on Postgres 16 ([the probe](probes/part_5_what_the_stamp_statements_do_on_each_engine.py), [its output](probes/part_5_what_the_stamp_statements_do_on_each_engine_output.md)); and, for the two amendments, which stamp is current across turns, a stamp of a removed turn, two flushes that overlap, a keyed change of each verb sent twice, one key sent by two callers and the order of the trim ([the probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine.py), [its output](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)).

## The outcome wanted

- An agent reads a file through its session and later changes it through the same session. When another caller changed the file in between, the change is refused, nothing is written, and the agent is told to read the file again.
- The host carries no version from the read to the change. The read may be served by one process and the change by another.
- The refusal is one kind, `vfs.conflict.changed`, with words an agent can act on. One read of the path clears it.
- A session never refuses a change because the file was not shown to it. A file the session holds no version of is changed as written.
- A read through a session costs what a read with no session costs. It sends no statement of its own and waits for none.
- A line run with `session.cli` is held the same way: a `cat` in one line and a redirect, an `mv` or an `rm` in the next are one read and one guarded change. A `sed -i` asks for a read of its own before its write, so it is held to what that read showed (decision 14).
- `write_guard=False` on `fs.session` turns the refusal off for that handle.

How it is seen:

```python
session = await fs.session("thread-7", principal="ann", actor="assistant")
await session.read("/notes/plan.md")                           # the session is shown version 3
await fs.write(path="/notes/plan.md", content="theirs\n", authority=bob)   # another caller makes version 4
result = await session.edit("/notes/plan.md", "draft", "final")
result.errors[0].kind      # vfs.conflict.changed, at /notes/plan.md; the file is as bob left it
await session.read("/notes/plan.md")                           # shown version 4
await session.edit("/notes/plan.md", "theirs", "ours")         # lands
```

## Builds on

- **The handle, built.** Its changing verbs take no `if_vid`: `write`, `edit`, `delete`, `move` and `copy` forward to the file system with the handle's authority and nothing else (`src/vfs/session.py:156-180`, `:182-195`, `:197-205`, `:271-282`, `:284-295`). `cli` forwards a line the same way (`session.py:435-438`). The synchronous face has its twin (`src/vfs/sync_session.py:34`).
- **A vid and its precondition, built.** `write`, `edit`, `delete` and `restore` take `if_vid` and `if_vids` (`src/vfs/base.py:1200-1201`, `:1335-1336`, `:1409-1410`, `:1476-1477`); `move` and `copy` also take `if_dest_vid` and `if_dest_vids`, lawful with `replace=True` (`base.py:1820-1823`, `:1843`, `:1887-1890`). A stale vid is answered by one builder, `stale_vid`, as `vfs.conflict` with `retryable=False` (`src/vfs/results/envelope.py:111-121`). A vid is 20 characters and is compared, never taken apart (`src/vfs/vid.py:27`).
- **The kernel store, built.** `query`, `record_after`, `upsert_rows`, `key_chunks`, `delete_where`, `register_behind`, `put_behind`, `waiting_behind`, `discard_behind` and `drain` (`src/vfs/kernel_store/store.py:231`, `:253`, `:298`, `:336`, `:353`, `:396`, `:404`, `:418`, `:433`, `:446`). A kind written behind is a `BehindKind` of a name, a write function and a key (`src/vfs/kernel_store/behind.py:65-77`). A flush takes at most `FLUSH_ROWS`, 1,024, and the buffer holds `BEHIND_CAPACITY`, 16,384 (`behind.py:44`, `:47`). The rules for code that keeps a record are at `documentation/maintainers/kernel-store.md:158-167`.
- **The error kinds, built.** `ErrorKind` and `KIND_CONTRACTS` (`src/vfs/result_errors.py:45`, `:219`); `conflict` is `vfs.conflict` with the retry class `refresh` (`result_errors.py:140`, `:305-310`); `classified` builds every error (`result_errors.py:609`); `conflict` raises `WriteConflictError` (`src/vfs/exceptions.py:77`).
- **The replay record of a keyed call, built.** The storage names a kept answer by `request_id_of(authority, request_key)`, the SHA-256 hex of the caller's owner form (its actor, its sorted subjects and its narrowing, each principal as its `sub`, kind and sorted scopes, and from part 3's landing the session folder when the authority carries one) and the key, 64 characters (`src/vfs/storage/backends/database/replays.py:191-202`); it is defined in the database adapter, which no module outside the adapter imports but the five that `ADAPTER_IMPORTERS` names (`tests/lint/test_code_shape.py:49-60`, `:171-173`). A key is at most `MAX_REQUEST_KEY_LENGTH`, 255 characters (`src/vfs/storage/request_keys.py:17`), and `src/vfs/storage/request_keys.py` holds the rule of a key "beneath both" the file system and the storage (its docstring, lines 1-8).
- **A line's router, built.** `run_line` and `run_cli` take the router a line's verbs are asked of as their first argument (`src/vfs/shell/host.py:214`, `:304`), and `Router` is the protocol of those verbs (`src/vfs/shell/invocation.py:90`). `fs.cli` passes the file system itself (`src/vfs/base.py:2323`).
- **[Part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), a unit of this conversion, fit to build at its seventh round (`1dbc4714`), not built.** This part is built after it lands. Relied on as committed at `1dbc4714`, by its decision numbers:
  - Decision 2: `fs.session(id, *, authority, principal, audience, actor)` is awaited and makes or finds the row. This part adds one keyword to it.
  - Decision 4: `vfs_sessions.session_key` is `BigInteger().with_variant(Integer, "sqlite")`, and `KERNEL_FORMAT_VERSION` moves by one for a change of tables.
  - Decision 8: `SessionRef(owner_id, id, audience_key, members, actor)` with `.scope`, the pair of owner id and id; `resolve(store, transaction, refs) -> dict[SessionScope, int]`, which reads the keys of live rows, `removed_at IS NULL`, in a writer transaction and ends `FOR KEY SHARE` on Postgres; `find(store, transaction, ref) -> int | None`, the same read with no lock; the rule that a row is written under a session's key only in a transaction that took the key from `resolve`; "a later part whose ref has no key drops a record that was written behind"; and that the free waits for a transaction that holds the row `FOR KEY SHARE` while the close does not; and that a row written behind in another process and flushed there after the name was freed and made again is stored under the new session, a departure it names itself and leaves the cost of to this part (decision 16). The handle gains the slot `_ref`.
  - Decision 12: a removal closes the row (step 1), runs `store.discard_behind(SESSION_TOUCH, scope=(owner, id))` and the endings by name (step 2), frees the name (step 3) and reclaims (step 4); "each later part adds the discard of the rows it writes behind beside the discard of step 2".
  - Decision 13: the expiry closes a row and frees it with no discard of its own.
  - Decision 14: `SessionChild = Callable[[KernelStore, Transaction, int, int], Awaitable[int]]` and `SESSION_CHILDREN`, a module-level tuple of `src/vfs/kernel_store/sessions.py`, to which this part adds `remove_stamps`; its functions are defined in `src/vfs/kernel_store/session_children.py`, which this part's landing makes.
  - Decision 7: a member added to an audience reaches what every session of that audience was shown.
- **[Part 3](part-3-a-sessions-folder-under-tmp-is-reached-only-through-that-session-is-in-no-index-and-ends-with-its-session.md), a unit of this conversion, specified, reviewed and fit to build, landing before this part.** Its decision 4 gives the handle the authority `in_session` made, with `session_folder` set, so every handle of one session carries one folder. Its decision 18 adds `"session_folder": authority.session_folder` to the owner `request_id_of` hashes, and, as decided for part 3 on 2026-12-13 and written in that decision, leaves the key out of the owner when the field is `None`, so every digest of a call through no session, the pinned ones of `tests/storage/database/test_replays.py` included, is unchanged; this part relies on that. The guard's request id is therefore of the session's folder too, and a stamp's request id reaches only a change of the same caller through a session of the same folder.
- **[Part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md), a unit of this conversion, reviewed in three rounds beside this part and fit to build, not built.** It files a stamp under the number its call's label began with (its decision 17), files under 0 a handle that started no turn (its decision 8), gives `turn_is_live` (its decision 9), and cites decision 5 of this part for which stamp is current and what a stamp of a removed turn means. Until it lands every stamp is filed under turn number 0 (the plan, "The order").
- **[Part 7](part-7-a-rewind-removes-the-named-turn-and-every-later-one-with-what-they-were-shown-puts-the-shell-where-the-last-kept-turn-left-it-and-changes-no-file.md), a unit of this conversion, fit to build at its second round (`b156c7ce`, the review's verdict at `deaf207f`), not built.** It is the first landing in which a turn's number can stop being live. Its decision 3 removes a turn's stamps with `remove_stamps_from`; its decision 4 holds the session's row `FOR UPDATE` for the rewind's one commit, so a flush that resolved the session is ordered against it; its decision 7 builds the test of a live number that decision 5 of this part rules, `live_numbers` in `write_stamps` and `turn_is_live` in `forget_beneath`; its decision 8 adds to the guard's one `query` the test of the handle's own turn and of the numbers of the waiting rows it would use; its decision 12 names the window the kind's coarse key leaves.
- **[Part 4](part-4-a-stream-a-call-through-a-session-prints-past-its-reply-is-saved-whole-in-the-sessions-folder-and-the-reply-names-its-whole-path.md), a unit of this conversion, reviewed in two rounds and fit to build, not built.** Its decision 4 cuts the reply of a line and saves its streams with the kernel's private `_with_saved_output`, called by the kernel's `cli` today and by this part's `_session_cli` once both are built (part 4, decision 4, "Where, beside parts 5 and 6"). If this part lands after part 4, it moves part 4's `_with_saved_output` call for `session.cli` from the kernel's `cli` into `_session_cli`, on the `Run` that `_session_cli` returns. If it lands before, part 4 makes that call in `_session_cli` (decision 14).
- **Spec 2's part 5, built on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name` and not on `dev`.** Its call log writes a call's row behind into the same buffer (`src/vfs/call_log.py:1345` on that branch), which "Cost" counts.

## Terms

- **Stamp.** One row that says which version of a file a session holds at one path: the session, the path, a turn number and a vid, and for a stamp a keyed change left, the request id of its caller and key and the vid the path was filled with. A stamp whose vid is null says the session holds no version of the path.
- **Current stamp.** Of a session and a path: the stamp stored last. Writing a stamp deletes the same session's and path's stamps of a higher turn number (decision 5), so the stamp stored last is also the one of the highest turn number. It is what the guard reads.
- **Live number.** A turn number that is 0 or that a row of the session's turns holds (part 6, decision 9). A number whose turn a rewind removed is not live.
- **Keyed change.** A change sent with `request_key`, which the storage answers from its replay record when the same caller sends the same key again with the same arguments.
- **Request id.** The storage's name for a keyed call: `request_id_of(authority, request_key)`, the SHA-256 hex of the caller's owner form and the key. Two callers who send one key make two request ids.
- **Shown.** A session is shown a file when a `read` through it returns the file's row.
- **Held.** A change is held to a vid when it is sent with that vid as its precondition, so the storage refuses it unless the file is still that version.
- **Moved on.** A file moved on when its live row no longer has the vid of the session's current stamp: it was changed, replaced or deleted by a call that did not go through the session.
- **Guard.** The object every verb of a handle goes through. It leaves stamps for what a read shows, holds a change to the current stamps, and words the refusal.
- **Forget.** To write a null stamp over a path, or to delete its stamps. A forgotten path is as one never shown.

## What the code does today

Read at `63e83d8d`, and run where a line says so ([the output of the first probe](probes/part_5_what_a_read_and_a_change_report_on_dev_output.md)).

- Nothing of a session is stored, and a handle fills in nothing. A change through a handle is sent with no precondition (`src/vfs/session.py:169-180`).
- Every row a read verb returns carries a vid. Run: `read`, `stat`, `ls`, `tree`, `glob` and `grep` each returned a 20-character vid on every row. A `read` with `columns=` or `range=` returned the same vid as a whole read. A `read` with `version=1` of a file at version 2 returned a vid that is not the live row's.
- A `read` of a path that holds nothing answers `vfs.not_found` at the path. A read of a file beneath a directory that is not there answers `vfs.not_found` at the directory and names the file in `data["vfs.target"]`. A read of a directory answers `vfs.wrong_kind`. All three were run.
- A stale `if_vid` is refused and writes nothing. Run: `write`, `edit`, `delete` and `move` each answered `vfs.conflict` at the path, not retryable, with the data keys `version` and `vid`, and the other caller's body stood. `move` and `copy` with `replace=True` and a stale `if_dest_vid` answered the same at the destination. A batch `write` of three entries with one stale vid wrote none of the three.
- A `write` or an `edit` held to the vid of a file that another caller deleted answers `vfs.not_found`, not `vfs.conflict` (run).
- A change reports the vid it left. Run: a `write` that made a file reported the vid a read then showed; an `edit`, an `append` and a `chmod` each reported a new vid; a `write` of the body the file already held reported `unchanged` and the same vid.
- A change reports nothing of the row it replaced. `Change` holds the row after the change and a `status` (`src/vfs/models/entry.py:697-713`). No field holds the vid before.
- A directory's vid moves when a child is made in it (run: version 2 before, 3 after). A `delete` or a `move` of a directory returns the directory's row alone, and a file beneath a moved directory keeps its vid at its new path (run).
- An append held to the vid from before another append is refused as `vfs.conflict` (run).
- The buffer takes one put of 10,000 rows whole. Run: 10,000 waited and none was dropped, and a drain wrote them in 10 flushes of at most 1,024. Two puts of 10,000 rows with no await between them dropped the 3,616 oldest.
- A line asks its router for a `read` when it shows a file and for a `stat` or an `ls` when it only looks. Run: `cat f` asked `stat`, `read`; `sed -i` asked `stat`, `read`, `write`; `echo one > g; echo two >> g; echo three > g` asked `write`, `write` with `append`, `write`; `ls` and `grep -r` asked no `read`.
- A line prints `Invalid argument` for a `vfs.conflict`, and keeps the classified fact on its result. `_HOST_ERROR_TABLE` has no row for `conflict` (`src/vfs/shell/invocation.py:56-68`), so the wire code is `invalid` (`invocation.py:370-373`). Run: `echo mine > f`, `sed -i`, `mv` and `rm`, each held to a vid the file had moved on from, printed `Invalid argument`, exited 1, 4, 1 and 1, left the file as it was, and kept one warning of kind `vfs.conflict` at the path.
- The pages state the design of before the plan's ruling 3: two refusals, and a stamp for every listing ([the planned API page](../../documentation/reference/planned-api/sessions-and-turns.md), lines 50-81; [the glossary](../../documentation/reference/glossary.md), "Session" and "Stamp").

## The problem

vfs is one store with many writers. An agent that read a file a minute ago and now writes it back erases whatever another agent, a person or the nightly batch wrote in between. The verbs already carry the cure, `if_vid`, but a host must carry a vid from the read to the write for every file, through its own state, across requests. The plan's ruling 1 says vfs keeps every piece of a session's state. So the session keeps the vid.

The source spec designed this with two refusals, a stamp for every row of every listing, a directory held to its vid, a change's stamps written in a transaction beside the change, and a line with no session as a strict session of its own. The plan's ruling 3 removed the refusal for a file that was not shown. Part 2 changed how a session's key is read. `move` and `copy` gained `replace` and `if_dest_vid` since the source was written. What is left to decide is the plan's list for this part: whether a listing still leaves stamps, how many rows a read leaves, what a lost or forgotten stamp means, whether an append is held, the size of the bound, the words of the one refusal, and which session a shell line belongs to.

At the reference deployment the multipliers are the verb call and the row. About 150,000 verb calls a day go through handles, three reads to one change, so anything a read does synchronously is paid 112,000 times a day by a caller that is waiting. A stamp for every row of every listing would store hundreds of rows a session for a refusal that no longer exists.

## Decisions

### 1. A stamp is one row of `vfs_session_stamps`, keyed by the session, the path and the turn

**Decided 2026-12-12** (the plan's ruling 1: vfs keeps every piece of a session's state).

| Column | Type | Holds |
|---|---|---|
| `session_key` | `BigInteger().with_variant(Integer, "sqlite")`, not null | The session, by the key of part 2's `vfs_sessions`. |
| `path` | `BytewiseString(MAX_PATH_LENGTH)`, not null | The path as the row or the error named it, at most 1,024 bytes (`src/vfs/paths.py:41`). |
| `turn_number` | `BigInteger().with_variant(Integer, "sqlite")`, not null | The turn the stamp is filed under. 0 in this part. |
| `vid` | `String(VID_LENGTH)`, null | The version the session holds, or null: the session holds none. |
| `request_key` | `String(64)`, null | The request id of the keyed change that left this stamp, `request_id_of` of the handle's authority and the key, or null (decision 7). 64 is the length of a SHA-256 hex. |
| `held` | `String(VID_LENGTH)`, null | For a stamp a keyed change left, the vid the guard filled that change's precondition at this path with, or null when it filled none. Null on every other stamp. |

- **The primary key is `(session_key, path, turn_number)`,** and there is no other index. Every statement of this part searched the primary key on both engines (run, [the output of the second probe](probes/part_5_what_the_stamp_statements_do_on_each_engine_output.md) and [of the third](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)).
- **`sqlite_with_rowid=False`,** as `src/vfs/models/rows.py:792` writes a table whose key is its content. Run at 100,000 rows of a 61-byte path: 93 bytes a row without a rowid and 171 with one, with the first four columns; with all six, 96 bytes a row when the last two are null and 186 when every row holds a 64-byte request id and its held vid. On Postgres, after `VACUUM FULL` at 460,020 rows, the table alone was 134 bytes a row with the two columns null, as it was with four, and 221 in a fresh table whose every row is keyed, 327 with its key's index (run, the third probe).
- **`BytewiseString`** (`rows.py:175`) pins `COLLATE "C"` on Postgres, so a range of paths is a range of bytes on both engines.
- **No foreign key, no time and no expiry.** No table in the tree has a foreign key. A stamp is ordered by its turn number and never by a clock (the plan, "Rulings in force"). A stamp ends with its session, by decision 16, and not by an expiry of its own.
- **The table joins `build_kernel_tables`** (`src/vfs/models/kernel_rows.py:54`), and `KernelTables` gains the field `stamps`. Its name begins with `vfs_session`, a prefix already allowed (`kernel_rows.py:30`).
- **`KERNEL_FORMAT_VERSION` becomes the value on `dev` plus one** when this part lands, as part 2's decision 4 rules for each change of tables.
- **A stamp adds no primitive.** It is a record the kernel keeps about calls. No storage, no mount and no verb learns of it.

Reason: the source's decisions 1 and 4, kept. The key holds the turn so that part 7 can remove a turn's stamps and leave the earlier ones. The two last columns are decision 7's, so that a keyed change sent again carries the arguments it was first sent with. The column holds the request id and not the key, because the storage keeps one answer for each caller and key, and two handles of one session may carry two callers (part 2, decision 2).

### 2. A `read` and the session's own changes leave stamps; a listing, a `stat`, a glob, a grep and a search leave none

| Call through a handle | Leaves |
|---|---|
| `read`, with no `version=` | a stamp for each file row it returns (decision 3) |
| `read` with `version=` | nothing |
| `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`, `versions` | nothing |
| a change | stamps from the rows it returns (decision 9) |

- **Only a file's vid is kept.** A directory's never is, and a `delete` or a `move` of a directory is sent with no precondition. Reason: a directory's vid moves when the session itself makes a child in it (run), so a directory held to its vid would be refused for the session's own work.
- **A `read` with `version=` shows an earlier version.** Its row carries a vid that is not the live row's (run). A stamp of it would refuse the next change of a file that nobody changed.

Reason, for the plan's question on listings:

1. The source stamped listings so that the refusal "not shown" could tell a file an agent had seen from one it had not. The plan's ruling 3 removed that refusal, and nothing else read those stamps.
2. A stamp left by a listing would still hold a change. An agent that ran `ls` an hour ago and now overwrites a file it never opened would be told "this file changed after it was last read", of a file it never read. One more read would then let the overwrite through. The guard protects what the agent based its change on, and a name in a listing is not that.
3. [The study of eight agent harnesses](research/2026-12-12-what-eight-agent-harnesses-do-with-a-file-the-agent-has-not-read.md) found that what matters in a store with many writers is "changed since it was shown" (its finding 4). The harnesses it read that track a file at all track a read of it.
4. A session then stores one row for each file a read returns and each file a change leaves, and none for a name a listing shows, where the source assumed 320 rows a session ("Cost").

### 3. A `read` leaves a stamp for every file row, however many, and a null stamp where it was shown that no file is there

- **Every row.** Each row of kind `file` that carries a vid leaves a stamp of that vid at the row's path. There is no cap for one call: a read of 10,000 paths leaves 10,000 stamps (run: one put of 10,000 rows, none dropped, 10 flushes).
- **A partial read is a read.** A `read` with `columns=` or `range=` leaves the same stamp, since the row carries the same vid (run). A stamp records which version the session saw, not how much of it.
- **A null stamp for "nothing is there".** An error of kind `vfs.not_found` or `vfs.wrong_kind` leaves a null stamp at the path the read named: the path in `data["vfs.target"]` when the error carries one, else the error's own path. Reason: without it a session that holds version 3 of a file, and is then shown that the file is gone, would have its next write refused as changed for ever, because the read it is told to make could never move the stamp.
- **Any other error leaves nothing.** A read refused as `vfs.permission_denied` or for a store that cannot be reached showed the session nothing.
- **A read masked for rights leaves a null stamp. Found in the build.** A caller with no right to see a path is answered exactly as for a path under a missing directory: `vfs.not_found` at the nearest ancestor, with the asked path in `data["vfs.target"]`. The guard reads the same answer the caller does and cannot tell the two apart, so it leaves a null stamp, as the line above rules for a file that is not there. The cost is one narrow case: a session holds version 3 of a file, the right to read it is taken away, the session reads the file and is told it is not there, another caller changes the file, the right is given back, and the session's next write is sent with no vid required and lands over the other caller's change. Telling the guard which answer is a mask would need a signal the caller must never see, carried beside the result through every layer between the storage and the guard; it is not built. `tests/base/test_session_guard.py::test_a_read_refused_for_rights_leaves_a_stamp_that_holds_no_vid` pins the null stamp.
- **A row with no vid leaves nothing.** A mount whose storage does not declare the vid trait fills no vid, and its rows carry a version alone (`src/vfs/storage/protocol.py:811-822`, `src/vfs/models/entry.py:559`), so a change there is not held.
- **Past the buffer's bound the oldest rows are dropped.** A read never waits for a flush, so one read of more rows than the buffer has room for first drops the oldest rows waiting of every kind, then the stamps of its own earliest rows, each counted in `store.dropped`. Decision 4 says what a lost stamp costs, and "Cost" what a lost row of another kind costs.

Reason: a read of 10,000 paths is a supported call, and a session that read 10,000 files should be held on each. The source's cap of 1,024 rows was a cap on listings, which no longer leave stamps.

### 4. A stamp is written behind by the kind `stamps`, and a stamp that is lost costs the guard for one path or one refusal that a read clears

```python
STAMPS: Final = BehindKind(name="stamps", write=write_stamps, key=("owner_id", "id", "path"))
```

- **The row put behind** holds `owner_id`, `id`, `path`, `turn_number`, `vid`, `request_key`, `held` and `ref`, the handle's `SessionRef`. It is put with `store.put_behind(STAMPS, rows, scope=ref.scope)`. The kernel's constructor registers the kind.
- **A read's whole dealing with the store is that one call,** which sends nothing and awaits nothing (`store.py:404-416`). This is rule 3 of the kernel store's rules.
- **A change's stamps are written the same way** (decision 9).
- **`write_stamps(store, transaction, rows)`** runs, in the flush's own transaction: (1) part 2's `resolve` for the refs of the flush, and drops each row whose session has no key, as part 2's decision 8 rules; (2) from part 7's landing, the read of live numbers of decision 5 (part 7's `live_numbers`), and drops each row whose number is not live, before any delete; (3) the delete of decision 5, one statement for each turn number among the rows left, sent in ascending order of turn number; (4), after the last delete, `store.upsert_rows(transaction, stamps, rows, key=("session_key", "path", "turn_number"), update=("vid", "request_key", "held"))`. A flush of 1,024 rows of one turn number is one read, one delete and one upsert of six binds a row.
- **The last to arrive wins.** The upsert takes no `newest`, and the delete of decision 5 makes the row it writes the current one. Reason: every stamp is a version the session was really shown or itself left, and vids never repeat for one storage (`src/vfs/storage/protocol.py:811-815`). A stamp that holds a vid and lands late can only be older than the file, and so can only refuse. A null stamp that lands late costs the guard on its path, as a dropped stamp does.
- **The kind's key is coarser than the statement's, and stays so,** as rule 7 allows: a later stamp of a path replaces a waiting one whatever its turn, which is the table's own rule of decision 5, the stamp stored last is current. Reason: the guard's step 2 reads waiting rows by the key of the paths a change names (decision 6), and a key that held the turn would make it name every number that might wait for a path, which no caller knows. What the coarse key gives up is the row of the lower turn when two turns stamp one path inside one flush interval: that row would never be current while the higher turn's row stands, so it matters only to a rewind of part 7 before the higher turn. Such a rewind leaves the path what it held before both turns, or nothing, and its next change is refused once, which a read clears, or sent as written (part 7, decision 12). No dead row is stored either way.
- **Within one process the order of puts is the order of writes.** The store has one task, flushes are one after another, and a row put while its key is in the flush in flight waits in the buffer for the next flush (`behind.py:291-297`).
- **Across processes the order of two flushes is the engine's.** Two flushes of one session's path in two processes leave the stamp of the one that commits last when they do not overlap, and decision 5 states what two that overlap on Postgres leave; on Postgres two such flushes that each hold a row the other's delete or upsert names can meet in a deadlock: run, the engine ended one with `40P01` ([the third probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)). `40P01` is a code the engine core retries (`src/vfs/storage/backends/database/dialects.py:419`, `src/vfs/storage/backends/database/core.py:181-211`), and the store runs that flush again from its first statement.

What a lost or late stamp costs:

| What happened | What the session then holds | What it costs |
|---|---|---|
| a read's stamp was dropped, and no stamp of the path is stored | nothing | the next change of that path is sent as written: no guard |
| a stamp was dropped, and an older stamp of the path is stored | a version older than the file | the next change is refused as changed, once; the read it asks for clears it |
| a read was served by one process and the change by another before the first one's flush landed | nothing, or an older version | one of the two rows above |
| a null stamp of another process lands after the session's later stamp | nothing | the next change of that path is sent as written: no guard, as for a dropped stamp (run, the third probe) |
| a stamp that holds a vid lands from another process after the session's later stamp | a version older than the file | one refusal, which a read clears once its own flush has landed |

A lost or late stamp costs the guard on its own path or one refusal there, and nothing else: no other path is touched. Within one process no path is refused twice. Across processes a read clears a refusal once its flush has landed in the store the next change's process reads; until then the change is refused again. A caller that must have every change of a batch held states `if_vids` on the file system's own verbs, which the plan's ruling 27 keeps.

Reason: the plan's rule that a read adds no synchronous statement for any record, and `kernel-store.md:105`: a record that may be dropped is written behind.

### 5. The current stamp of a path is the one stored last: a stamp deletes the path's stamps of a higher turn number, and no stamp of a turn that is not live is stored

This decision rules for parts 5, 6 and 7 which of a path's stamps is current. Part 6's decision 17 files a stamp under the number its call began with, which may be below a number already stored, and its decision 8 files under 0 a handle in no turn; part 7 removes turns by number.

```python
STAMP_TURN: Final = 0

class Stamp(NamedTuple):
    vid: Vid | None
    request_key: str | None
    held: Vid | None

async def current_stamps(store: KernelStore, transaction: Transaction, session_key: int, paths: Sequence[str]) -> dict[str, Stamp]: ...
```

- **The rule.** The current stamp of a session and a path is the stamp stored last. Each write of a stamp under number `n` first deletes the session's stamps of that path numbered above `n`, so the row of the highest number left is always the one stored last, and a read of the highest row reads it.
- **Two flushes that overlap.** Two flushes of one path whose transactions overlap on Postgres do not see each other's rows; the stamp of the higher number then stays current whichever commits last, at a cost of at most one refusal that a read clears, or, when that stamp is null, the guard on that path, as a late null stamp costs (decision 4). Run on Postgres 16.16 ([the third probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)): a flush of turn 5 stored `v1` and stayed open; a flush of turn 0 then deleted above 0, removed no row, since at READ COMMITTED it does not see the uncommitted row, and stored `v2`; turn 5's committed and then turn 0's; both rows stood and the path read `v1`. Both versions were shown to the session, so the guard refuses at most once, and the read it asks for stores a stamp that is then current, deleting turn 5's row when its own number is lower. On SQLite the root file's one writer orders the two flushes (`documentation/maintainers/kernel-store.md:30`), so the case does not arise. It needs two processes flushing one session's path at once, as the deadlock of decision 4 does.
- **The delete in `write_stamps`,** step 3 of decision 4: `DELETE FROM vfs_session_stamps WHERE turn_number > :n AND (session_key, path) IN ((:k1, :p1), …)`, one statement for each turn number among the flush's rows, sent in ascending order of turn number and then the upsert, the pairs of each cut by `store.key_chunks(pairs, width=2)`. A flush of rows of one number is one delete. A flush binds at most `FLUSH_ROWS`, 1,024, pairs in one delete, under the row values Postgres's parser takes in one `IN` list, about 7,274 (`src/vfs/storage/backends/database/membership.py:94-96`; run, the third probe: 7,000 pairs ran and 8,000 were refused "stack depth limit exceeded"), so a flush's delete is never cut. Run on both engines ([the third probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)): SQLite searched the primary key by `session_key`, `path` and a range of `turn_number` for each pair; Postgres read 1,024 pairs by one bitmap scan of the primary key, one probe a pair, and removed the 341 rows above. A flush of four rows in turns 2, 3 and 9 sent three deletes, which removed 1, 1 and 0 rows, and one upsert of four rows, and each path then read the stamp it was last given.
- **The delete in `forget_beneath`,** before its insert of decision 9, in the same transaction: `DELETE FROM vfs_session_stamps WHERE session_key = :k AND turn_number > :n AND (<its ranges>)`. Its insert then reads the highest row left of each path, which is at or below `:n`. Run on both engines: with `/d/a.md` stamped in turns 2 and 5, at `v7` last, and `/d/b.md` under 0, a forgetting beneath `/d` under 0 removed the 2 rows above 0 and wrote 1 null row; `/d/a.md` was left with no row, which the guard reads as it reads a null stamp, `/d/b.md` read a null stamp, and `/e.md` beside the directory kept `v9`. Sent again, it removed and wrote nothing.
- **`current_stamps` keeps one statement:** `SELECT s.path, s.vid, s.request_key, s.held FROM vfs_session_stamps s WHERE s.session_key = :k AND s.path IN (...) AND s.turn_number = (SELECT max(m.turn_number) FROM vfs_session_stamps m WHERE m.session_key = s.session_key AND m.path = s.path)`, the paths cut by `store.key_chunks`. A path with no row is left out of the answer; a path whose current row has a null vid is in it, with a `Stamp` whose `vid` is `None`. Run on both engines: on Postgres at 460,018 rows, 1,000 paths were read by an index scan of the primary key and 10,000 paths by one statement through a bitmap scan of it.
- **What the rule changes, run on both engines,** where the reviewed draft's rule read the highest number whatever was stored after it:

| Stamps stored, in this order | Current as reviewed | Current now |
|---|---|---|
| turn 5 at `v1`, then turn 4 at `v2` | `v1` | `v2`; turn 5's row is gone |
| then, through a handle under 0, `v3` | `v1` | `v3`; only the row under 0 is left |
| then, under 0, a null stamp | `v1` | none: the next change is sent as written |
| then turn 6 at `v4` | `v4` | `v4` |
| a forgetting under 0 beside turn 5's `v7` | `v7` | none |

- **What a rewind of part 7 finds.** Every row the delete removed had a row of a lower number stored after it, so a rewind, which removes the rows at or above its cut, finds below the cut what the kept turns stored last. Run on both engines, with turn 1 at `v11`, turn 3 at `v13` and then turn 2 at `v16`: after a rewind before turn 4, 3 or 2 the current stamp is `v16`, `v16` and `v11`; as reviewed it was `v13`, `v16` and `v11`, so a rewind that removed nothing the session had read last brought back a version turn 2 had replaced.
- **No stamp of a number that is not live is stored, and none is current.** A rewind removes a turn's number for good (part 7, decisions 3 and 7). Were a stamp of a removed turn stored after the rewind, its delete would remove the path's stamps of later live turns and it would be read as current. Run on both engines: with turns 1 to 4 and 6 live and turn 6's `v21` stored, a late stamp of the removed turn 5 at `v20` deleted turn 6's row and read as current. So, from part 7's landing, `write_stamps` drops each row whose number is not live after `resolve` and before its delete (step 2 of decision 4), by part 7's `live_numbers`, which on that run returned turn 6 alone of turns 5 and 6, and the path kept `v21`; and `forget_beneath` carries part 7's `turn_is_live(tables, :k, :n)` in the `WHERE` of both its delete and its insert. Number 0 is always live and is never tested. `current_stamps` carries no test, because no dead row is stored (part 7, decision 7). The review's fix text, "a row of a turn that is not live is current like any other", is not taken: a late stamp of a turn the user threw away would decide a change on the line that replaced it.
- **`STAMP_TURN` is the number every stamp is filed under until part 6 lands.** Part 6 removes it and passes its own `NO_TURN` or the handle's turn (its decisions 8 and 17). Until then every row is of turn 0, and each delete above matches nothing.
- **This part reads no table of turns.** The guard is handed a turn number. Parts 7 and 8 add their own statements on this table to `vfs.kernel_store.stamps`.

Reason: a handle in an earlier turn, or in none, must be remembered at its own read, so that one read through any handle clears a refusal; and a rewind must find what the kept turns were last shown. The source's decision 5 deleted later turns' rows for the same reason, and the reviewed draft had dropped that step without naming it; it is restored here, with the test of a live number that the source did not need.

### 6. A change through a handle is held to the session's current stamps, and finding them costs a change at most one `query` and a read nothing

The guard runs these steps for a changing verb of decision 7 when the handle's `write_guard` is true.

1. **Name the paths.** Each path the call names is made absolute by `normalize_path` (`src/vfs/paths.py:533`), as a row's path is. A path the gate will refuse is passed on as written.
2. **Read what waits.** `store.waiting_behind(STAMPS, keys=...)` for those paths, which sends nothing (`store.py:418-431`). The rows come in the order they were put (`behind.py:341-347`), so the last row of a key is the latest. A path found here needs no statement.
3. **Read the rest in one `query`.** `find(store, transaction, ref)`, then `current_stamps` for the paths step 2 did not find. When step 2 found every path, this part sends no statement; part 7's decision 8 adds to this step the test of the handle's own turn, sent for every change through a handle in a turn, and of the numbers of the waiting rows step 2 would use.
4. **Fill.** When the change carries a `request_key` and the path's current stamp holds the change's request id, `request_id_of` of the handle's authority and that key, the path is filled with the stamp's `held`, or with nothing when `held` is null, whether the stamp's `vid` is null or not (decision 7). Otherwise a path whose stamp holds a vid is sent with that vid, by the table of decision 7, and a path with a null stamp or with no stamp is sent as written. The request id is compared first because a keyed `delete` leaves a null stamp at each path it deleted and a keyed `move` one at each source, each holding in `held` the vid the first send was filled with (decision 9).
5. **Dispatch** through the file system's public verb, with the handle's authority, as today.
6. **Word the refusal** (decision 8), and **leave the stamps** of what the change did (decision 9).

- **A store that cannot be reached refuses the change.** When step 3 raises `KernelStoreUnavailable`, the guard returns a failed result that carries the store's fact, `failure.error`, and dispatches nothing. Reason: a change that the session cannot check is the change the guard exists to stop, and `fs.session` already refuses when the store is down (part 2, decision 16).
- **A read is never touched by this.** Steps 2 and 3 run for a change alone.
- **Nothing is held in the handle.** The handle keeps its ref and its setting. Each lookup takes the session's key from `find` in the transaction that uses it, as part 2's decision 8 requires.
- **A handle with `write_guard=False` runs steps 5 and the stamps of step 6 alone,** and sends no statement of this part; part 7's decision 8 sends its test of the handle's turn there too.

Reason: one indexed read on the caller's path, on the one call in four that changes something, and none where the session's own read or change is still waiting in the same process.

### 7. Which precondition is filled for which verb

| Verb through a handle | Filled from the current stamp |
|---|---|
| `write` of one path, and each entry of `write(entries)` | `if_vid`, or the path's entry in `if_vids` |
| `write` with `append=True` | nothing (decision 10) |
| `write` with `if_absent=True` | nothing: the caller's own precondition stands |
| `edit` of one path or of `paths` | `if_vid`, or `if_vids` |
| `delete` of a file, one or many | `if_vid`, or `if_vids` |
| `move`: each source | `if_vid`, or `if_vids` |
| `move` and `copy` with `replace=True`: each destination | `if_dest_vid`, or `if_dest_vids` |
| `copy`: each source | nothing: a copy does not change its source |
| `restore`, `chmod`, `mkdir`, `accept_body`, `destroy`, `mkedge`, `rmedge`, the grant verbs | nothing |

- **`"absent"` is never sent.** A null stamp fills nothing. Reason: a session that was shown "nothing is there" and now writes the path would be refused when another caller made a file there, and ruling 3 says a session never refuses a change to a file it was not shown.
- **A directory fills nothing,** because none is stamped (decision 2).
- **`chmod` cannot be held:** the verb takes no precondition (`base.py:1949`). It still leaves its stamp (decision 9).
- **A batch is one call.** `if_vids` holds only the paths that have a stamp with a vid. The storage refuses the whole batch when one is stale and writes none of it (run).
- **The handle still takes no `if_vid`.** A caller that wants to state a vid uses the file system's own verb.
- **A keyed change is sent again through a handle of the same `write_guard`. Found in the review of the build.** A change sent with `request_key` through a handle whose `write_guard` is true is recorded by the storage with the vid the guard filled. The same key sent again through a handle of the same session whose `write_guard` is false fills no vid, so the storage compares different arguments under one request id and answers `vfs.invalid`, as it does for any key reused with other arguments. The setting is the handle's and is stored nowhere (decision 11), so the guard cannot know what an earlier handle filled without a read of the store on every keyed change of an unguarded handle. A caller that retries a keyed change retries it through a handle made the same way.
- **A keyed change sent again carries what it was first sent with.** The handle's changes take `request_key` (`src/vfs/session.py:156-180`), and the storage's record of a keyed call holds its preconditions among its arguments (`src/vfs/storage/backends/database/backend.py:1933-1945`, compared at `src/vfs/storage/backends/database/replays.py:338-339`), so a second send filled with the vid the first send left would be refused `vfs.invalid`. Each stamp a keyed change leaves (decision 9) holds the change's request id and, in `held`, the vid the guard filled that path with, or null. A change through any handle of the session whose request id is the one a path's current stamp holds is filled there with `held`, whether the stamp's `vid` is null or not, before any other rule of this table. Run on SQLite and on Postgres 16.16 with a miniature of step 4, step 6 and decision 9, each keyed verb in its batch form sent twice and one path of each batch read first ([the third probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)): with a null stamp sent as written before the request id was compared, `write(entries)`, `edit(paths=…)` and `copy(copies=…, replace=True)` sent again were answered `vfs.replayed` and `delete(paths=…)` and `move(moves=…)` were refused `vfs.invalid`; with the request id compared first, all five were answered `vfs.replayed` on both engines. Run on `dev` ([the third probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)): a `write` keyed `req-1` and held to the vid shown landed; sent again held to the vid it left it was refused `vfs.invalid`, and held to the first send's vid it was answered `vfs.replayed`; another key held to the stamp's vid landed; an `edit` keyed `req-3` that was filled with nothing, sent again with nothing, was answered `vfs.replayed`. For the other verbs, run the same way: a `move` keyed `mv-1` returned the destination's row alone, and sent again with nothing at the source was refused `vfs.invalid` and held to the source's first vid was answered `vfs.replayed`, which is why decision 9 keeps that vid in the source's null stamp; a `delete` keyed `rm-1` returned the deleted row, and sent again held to its first vid was answered `vfs.replayed`; a `copy` with `replace=True` keyed `cp-1`, sent again held to the vid it left at the destination, was refused `vfs.invalid`, and held to the destination's first vid was answered `vfs.replayed`.
- **A stamp's request id reaches only a change of the same caller with the same key.** The storage keeps one answer for each caller and key (`replays.py:191-202`), and two handles of one session may carry two callers (part 2, decision 2), so the stamp holds the storage's own name for the call and not the key. Any other change at that path, another key or the same key from another caller, is filled with the stamp's `vid`, as any stamp. Run on `dev`: `request_id_of` gave 64 characters for `ann` and for `bob` with one key, and the two differed; `ann`'s `write` keyed `k-1` landed; `bob`'s `write` with the same key, held to `ann`'s first vid, was answered `vfs.conflict`, and held to the stamp's vid it landed. A read's stamp carries no request id, so a read between the two sends makes the second one a new change held to what the read showed, which the storage answers `vfs.invalid` as it would with no session: the key names one call.
- **Where the guard takes the request id from.** The guard may not import the database adapter (`tests/lint/test_code_shape.py:49-60`), so the whole closure of `request_id_of` moves, as part 3 leaves it, to `src/vfs/storage/request_keys.py`, which already holds the rule of a key beneath the file system and the storage: `request_id_of`, `_REPLAY_TAG` and `_principal` (`replays.py:191-202`, `:91`, `:544-545`); the canonical JSON text and digest, made public there as `canonical_json`, today `_json` (`replays.py:514-516`), and `digest`, today `_digest` with its private `_feed` (`replays.py:519-541`); and the exact-`str` step `plain` (`src/vfs/storage/backends/database/failures.py:98-103`). `replays.py` imports `request_id_of`, and `canonical_json` and `digest` for `fingerprint_of` and the record it encodes (`replays.py:211`, `:245`), which stay in the adapter; `failures.py`, which uses `plain` itself (`failures.py:121`), `backend.py` and `rights.py` import `plain` (`backend.py:77`, `rights.py:99`). No digest changes in the move, so every replay record stored under part 3's owner keeps its name. The guard computes the request id once a change, from the handle's authority, the one it dispatches with (decision 6, step 5).

Reason: each row is a verb's own precondition, filled where the session holds a version and left empty where it does not. `move` and `copy` are filled at the destination because an overwrite by `replace=True` erases a file exactly as a `write` does.

### 8. A change to a file that moved on is refused as `vfs.conflict.changed`, with words that say what to do

**Decided 2026-12-12** (the plan's ruling 3: `vfs.conflict.changed` stands, and `vfs.conflict.unread` is not made).

```python
class ErrorKind(StrEnum):
    changed = "vfs.conflict.changed"

KIND_CONTRACTS[ErrorKind.changed] = KindContract(
    "Changed since it was read",
    RetryClass.refresh,
    "This file changed after it was last read in this conversation, so nothing was changed. Read it again, then make the change.",
    "the file that is no longer the version the session holds",
)

def changed_since_read(path: Path) -> ResultError: ...   # classified(ErrorKind.changed, path)
```

- **The error** has the kind, the path, the phrase as its message, no detail, no `data` and `retryable=False`. `changed_since_read` lives beside `stale_vid` in `src/vfs/results/envelope.py`.
- **No version is carried.** Reason: an agent handed the file's current vid would send it straight back and write over a file it has not read. The source's decision 12 gave this reason, and it holds.
- **The hint says "nothing was changed".** [The guide](../../documentation/how-to/keep-a-session-for-each-conversation.md) on `dev` says "nothing was written" (its line 79). A `delete` and a `move` are refused by the same kind, and neither writes.
- **It raises `WriteConflictError`.** `ErrorKind.changed` joins the table at `src/vfs/exceptions.py:77` beside `conflict`. A program that does not know the kind reads its parent, `vfs.conflict`, by `kind_family` (`result_errors.py:405`).
- **Which answers of the storage are turned into it.** Only at a path the guard filled:

| The storage answered, at a filled path | The handle returns |
|---|---|
| `vfs.conflict` that is not retryable | `vfs.conflict.changed` at that path |
| `vfs.not_found`, for the path of a `write` or a destination of a `move` or a `copy` | `vfs.conflict.changed` at that path |
| `vfs.not_found`, for an `edit`, a `delete` or a source of a `move` | as answered: the call would be answered so with no session |
| anything else | as answered |

- **Every other field of the result is as the storage answered it.** In a refused batch, each such answer the storage gave at a filled path is turned, and no error is added.
- **A refusal moves no stamp.** The session still holds the version it was shown, until a read shows it another.
- **One read clears it.** After a `read` of the path the current stamp is the vid the read showed, or null (decision 3), and the change is sent with that or as written.

Reason: the ruling. A `not_found` is turned for a `write` and for a destination because, with no vid required, those calls would have made the file; the refusal is the guard's doing and is worded as the guard's.

### 9. A change leaves the stamps of what it did, written behind, and a `delete` or a `move` of a directory forgets what is beneath it

After a change returns, whatever `write_guard` is, the guard reads the rows of the result.

| Row of the result | Stamp left |
|---|---|
| kind `file`, status `created`, `updated` or `unchanged`, with a vid | the row's vid at the row's path |
| kind `file`, status `deleted` | null at the row's path |
| any other row | none |

And from the call's own arguments:

| Call that succeeded | Stamp left |
|---|---|
| `move` of a file | null at the source |
| `delete` or `move` of a directory | null over every path beneath the directory that holds a vid |
| `write` with `append=True` | by decision 10 |

- **A keyed change's stamps carry its request id.** Each stamp left from the rows of a change sent with `request_key` holds the change's request id and, in `held`, the vid step 4 of decision 6 filled that path with, or null; for a destination of `move` or `copy`, the vid filled as `if_dest_vid`, or its entry in `if_dest_vids`. Every other stamp holds null in both. A stamp from the call's own arguments, by the second table, carries the request id too. The null stamp at the source of a moved file holds in `held` the vid step 4 of decision 6 filled as that source's `if_vid`, or its entry in `if_vids`, or null when it filled none; every other such stamp holds `held` null. Reason: a `move` returns the destination's row alone (run: `[('/mb.md', 'file', 'created')]`), so the source's stamp comes from the arguments, and a second send must be filled at the source with what the first was (decision 7). A forgetting beneath a directory writes null in both, since a directory is never filled.
- **File stamps are put behind,** as a read's are, in one `put_behind` after the result's rows are read. Reason: within a process a put lands after every earlier put of the same key (decision 4), so a read's stamp can never overwrite the stamp of the change that followed it. A stamp written in a transaction of its own could be passed by a flush already in flight, which is the common case of `sed -i`: one `read` and one `write` a few microseconds apart.
- **The form of a file's stamp is "written behind".** It may be dropped, so it is not a record written beside its change in the sense of rule 6 of the kernel store's rules.
- **A session's own change never refuses its next one.** A `chmod` moves a file's vid (run), so its stamp is left like any other.
- **A directory is forgotten by two statements,** in one `record_after`: the delete of decision 5, `DELETE FROM vfs_session_stamps WHERE session_key = :k AND turn_number > :n AND (<the ranges>)`, then `INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid, request_key, held) SELECT s.session_key, s.path, :n, NULL, NULL, NULL FROM vfs_session_stamps s WHERE s.session_key = :k AND ((s.path >= :lower AND s.path < :upper) OR ...) AND s.vid IS NOT NULL AND s.turn_number = (<the highest turn of that path>) ON CONFLICT (session_key, path, turn_number) DO UPDATE SET vid = NULL, request_key = NULL, held = NULL`. For a directory `/d` the bounds are `/d/` and `/d0`, the byte after `/`. Run on both engines with the paths `/d`, `/d.md`, `/d0`, `/d-other/c.md` and `/da/e.md` beside it: the insert wrote `/d/a.md` and `/d/é.md` and no other, left the rows of earlier turns as they were, and wrote nothing when sent again; the two together are run in decision 5.
- **Its signature:** `async def forget_beneath(store: KernelStore, transaction: Transaction, ref: SessionRef, directories: Sequence[str], turn_number: int) -> None`. It runs `resolve` for the ref and sends nothing when the session has no key. From part 7's landing both statements carry `turn_is_live` (decision 5).
- **At most 200 ranges a statement:** `STAMP_FORGET_RANGES: Final = 200`. Run: 200 ranges ran on both engines, and SQLite refused 1,200 with "Expression tree is too large (maximum depth 1000)". The figure is the tree's own ceiling for a fan of `OR` arms (`src/vfs/storage/backends/database/dialects.py:698`).
- **Its form is record after.** The guard first awaits `store.drain(ref.scope)`, so that no stamp of the session waits or is in flight; then `store.record_after` runs `forget_beneath`: `resolve` and the two statements. This departs from the letter of rule 7, which reads `waiting_behind` and calls `discard_behind` for the keys it writes: the keys here are a range of paths and not a list, and a discard cannot reach a row of the flush in flight. After the drain no such row is the session's, which is what the rule asks to be stated. The drain flushes from the head of the buffer, so it may wait on the caller's path for the flushes of every row put before it, of every session and kind: at most `BEHIND_CAPACITY / FLUSH_ROWS`, 16 flushes ("Cost"). Only a `delete` or a `move` of a directory waits so. A drain that fails is passed over. A warning from `record_after` is added to the change's result, and the change stands.
- **What a failed forgetting costs:** a later change of a path beneath the directory is refused as changed once, and a read clears it.
- **A file beneath a moved directory holds no stamp at its new path** until it is read there.

Reason: the source's decision 13, that a session's own change refreshes its stamps, with part 2's `resolve` in place of the source's own statement.

### 10. An append is never held to a stamp, and an append to a file that was there forgets the stamp

- **Not held.** `write` with `append=True` is sent with no precondition, whatever the session holds.
- **An append that made the file** (`status` is `created`) leaves the vid the result reports.
- **An append to a file that was there** (`status` is `updated`) leaves a null stamp.

Reason:

1. An append does not erase what another caller wrote. It adds to it.
2. A shell line appends as it goes. Run: `echo one > g; echo two >> g; echo three > g` is a `write`, a `write` with `append` and a `write`. A redirect of a large body is one `write` and then appends (the source, "What the code does today"). An append held to a stamp would be refused whenever two writers share a log.
3. The append's result does not say which version it landed on (`entry.py:697-713`). Had another caller written in between, the vid the append reports covers bytes the session never saw. A stamp of that vid would let the session's next `write` erase them. A null stamp does not: the next overwrite is sent as written, which is what the session would do for any file it holds no version of.

What this leaves open, stated plainly: after an append, the session's next overwrite of that file is not held until the file is read again.

### 11. `write_guard` is one argument of `fs.session`, true by default, kept on the handle and stored nowhere

**Decided 2026-12-05** (the source's "Choices for the owner", carried by the overview's ruling 16 and the plan's "Rulings in force": only a session is guarded, by one argument) **and 2026-12-12** (the plan's ruling 3 leaves the guard one refusal).

```python
async def session(self, id: str | None = None, *, authority=None, principal=None, audience=None, actor=None, write_guard: bool = True) -> AsyncSession: ...
```

- **`True`** fills preconditions by decision 7 and words the refusal by decision 8.
- **`False`** fills nothing and refuses nothing as changed. The handle still leaves every stamp of decisions 3 and 9, so a later handle of the same session with the guard on is held to what this one was shown and did.
- **It is the handle's.** The handle gains the slot `_write_guard` and the read-only property `session.write_guard`. It is not a column: a host passes it on each call of `fs.session`, and two handles of one session may differ.
- **The system authority's session is guarded by default,** as any session is, and passes `write_guard=False` for none (the same ruling of 2026-12-05).
- **A value that is not a `bool` raises `TypeError`,** "write_guard is True or False", before any statement.
- **The synchronous face** takes the same argument and has the same property.

Reason: the rulings. The setting is not stored because it says how one program wants to be answered, not what the session is.

### 12. A session remembers at most 16 MiB of stamps, charged by the byte, and the earliest turns are forgotten first

```python
SESSION_STAMP_BYTES: Final = 16 * 1024 * 1024
STAMP_ROW_BYTES: Final = 256
STAMP_TRIM_BYTES: Final = 1024 * 1024
STAMP_TRIM_ROWS: Final = 5_000
STAMP_COUNTED_SESSIONS: Final = 4_096
STAMP_TRIMS_A_FLUSH: Final = 8

STAMP_TRIMS: Final = BehindKind(name="stamp_trims", write=write_trims, key=("owner_id", "id"))   # a row: owner_id, id, ref, seq

class StampMeter:
    def charge(self, scope: SessionScope, rows: Sequence[Mapping[str, object]]) -> bool: ...   # true when a trim is due
    def forget(self, scope: SessionScope) -> None: ...
```

- **The charge.** A row is charged the UTF-8 bytes of its path and of its `request_key`, 64 when it holds a request id and 0 when it holds none, plus `STAMP_ROW_BYTES`. Run at a 61-byte path: a row cost 93 bytes on SQLite, and 303 bytes on Postgres with its key's index, which is 242 beside the path. 256 is set above both. The source's 128 was set before Postgres was measured. With the two columns of decision 7, run after `VACUUM FULL`: 240 bytes a row on Postgres with the index when they are null and 327 when every row holds a 64-byte request id and its held vid, 96 and 186 on SQLite, each under its charge of 317 and 381 (the third probe).
- **The size.** At the 57-byte mean path the source measured, 16 MiB is about 53,600 stamps. At a path of 1,024 bytes it is about 13,100.
- **In bytes and never in entries,** as the overview rules, because a path is up to 1,024 bytes and a count of entries would bound nothing.
- **When a trim runs.** The kernel keeps one table in memory, a `StampMeter`, from a session's scope to the bytes of stamps this process has put behind for it since its last trim. The guard charges it after each put. A trim is put behind, one row of `owner_id`, `id`, `ref` and `seq` put with `store.put_behind(STAMP_TRIMS, ..., scope=ref.scope)`, where `seq` is the next value of a counter the meter keeps for the process, so it is the order of put, when a session enters the table and each time its count passes `STAMP_TRIM_BYTES`. The table holds at most `STAMP_COUNTED_SESSIONS` sessions; past that the one charged longest ago gives way, and is trimmed again when it comes back. `charge` adds the rows' bytes and says whether a trim is due; `forget` takes a removed session out of the table.
- **`STAMP_TRIMS` is registered after `STAMPS`,** so in one flush the stamps land before they are measured (`store.py:396-401`).
- **At most `STAMP_TRIMS_A_FLUSH` sessions are trimmed in one flush.** The store hands a keyed kind its rows sorted by the kind's key (`src/vfs/kernel_store/store.py:702-709`), so `write_trims` orders them by `seq`, trims the eight of the lowest `seq` and puts each other row behind again unchanged, `seq` and all, with `store.put_behind(STAMP_TRIMS, [row], scope=(row["owner_id"], row["id"]))`. A row put again while its key is in the flush in flight waits for the next flush (`behind.py:291-297`); a flush retried runs `write_trims` again, and its second put replaces the first by key; a flush held puts its rows back and keeps the row put again since (`behind.py:512-527`). So no trim is lost by the cap while the store is open, and the trims waiting are taken oldest first, eight a flush. At a close the rows put back are dropped and counted in `store.dropped`, as any row put after the close is (`behind.py:172-177`, `:249-265`), and the meter puts them again in the next process at the session's first mebibyte. A `drain` waits only for rows put before it was called (`behind.py:214-222`), so it returns before a row put back by its own flush lands, and the test drains twice. Run on a kernel store in memory ([the third probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)): twelve rows put in the order `s11`, `s03`, `s07`, `s01`, …, were handed to the write sorted `s01` to `s12`; the first flush trimmed the eight put first and the second the four put again, with none dropped; one drain left 4 rows waiting and a second 0; the same twelve put and the store closed at once trimmed eight and dropped 4. A session's trim waits behind at most the trims put before it, so with at most `STAMP_COUNTED_SESSIONS` sessions in the meter it is written within 512 flushes. A later trim of a session whose trim still waits keeps the waiting row's `seq`, which the meter reads with `store.waiting_behind(STAMP_TRIMS, keys=[(owner_id, id)])`, a read that sends nothing, so a session that keeps growing keeps its place; what it puts while its trim waits is the most the bound is passed by. A trim dropped by the buffer's bound is put again at the session's next mebibyte (decision 3). Reason: a trim measures every row of a session, up to about 53,600 at the bound, and a flush may carry up to 1,024 trim rows, so with no cap one flush's commit could visit tens of millions of rows while, on SQLite, the mount's own writes wait for it ("Cost").
- **What a trim does,** for each session of the flush that `resolve` gives a key:
  1. Measure: `SELECT turn_number, count(*), sum(<bytes of path> + coalesce(<bytes of request_key>, 0) + 256) FROM vfs_session_stamps WHERE session_key = :k GROUP BY turn_number`. The bytes of a path are `octet_length(path)` on Postgres and `length(CAST(path AS BLOB))` on SQLite, chosen from the transaction's dialect. Run: a path of 8 characters and 10 bytes measured 10 on both.
  2. At or under the bound: nothing more.
  3. Over it: remove whole turns, the lowest number first, while more than one turn is left and the total is over three quarters of the bound: `DELETE FROM vfs_session_stamps WHERE session_key = :k AND turn_number <= :cut`. The cut is worked out from the measure, so this is one statement.
  4. When one turn is left and it is still over three quarters: remove from it in path order with `store.delete_where(..., limit=min(STAMP_TRIM_ROWS, left), order_by=stamps.c.path)`, where the rows to remove are the bytes over three quarters divided by the turn's mean charge, rounded up.
- **Down to three quarters and not to the bound,** so that the next mebibyte does not trim again. A trim that finds a session one mebibyte over the bound removes about 5 MiB, about 16,700 rows at the mean path, in one measure and four deletes.
- **Inside one turn the trim cannot tell an early stamp from a late one.** A stamp holds no order but its turn, by the rule that an order is a counter and never a clock. Until part 6 lands every stamp is of turn 0, so a session past the bound loses the first quarter of its paths in byte order. Under part 6 the rows under 0 go first, though a handle in no turn may have stored them last; a trimmed stamp costs the guard on its path and nothing else (decision 13).
- **Every statement searched the primary key by the session** on both engines (run).

Reason, for the plan's question on the size: the figure is the source's, kept. It is far above the files a conversation reads, and it stops one session that reads a million files from storing a million rows.

### 13. A stamp that is forgotten, lost or never made means the file was not shown, and the change is sent as written

A path has no current stamp with a vid when the session never read it, when a trim removed its stamp, when the buffer dropped it, when decision 9 or 10 forgot it, or when a rewind of part 7 removes it. In every case the guard fills nothing for that path and the change is sent exactly as the caller wrote it. Forgetting never causes a refusal.

Reason, for the plan's question: **Decided 2026-12-12** (the plan's ruling 3). A session never refuses a change because the file was not shown to it, and a forgotten stamp is a file not shown. The source refused such a change as unread, which made the bound a source of refusals; now the bound costs only the guard on the paths it forgot.

### 14. A line run with `session.cli` is one of the session's calls, and a bare `fs.cli` line is no session

**Decided 2026-12-05** (the source's "Choices for the owner", item 5, carried by the plan's "Rulings in force": a bare `fs.cli` line is not guarded).

- **`session.cli(line)` runs the line with the session's guard as its router.** The kernel's `cli` is split: a private coroutine holds its body and takes the router, `fs.cli` passes the file system as today (`base.py:2323`), and a handle passes its guard. The guard has the shape of `Router` (`invocation.py:90`).
- **So a line is held like any call.** A `cat` leaves a stamp, and a redirect, an `mv` or an `rm` in the same line or a later one is held to it. A `sed -i` is not held to an earlier `cat`: it asks its router for `stat`, `read` and `write`, its own `read` goes through the guard and leaves the stamp of the version it read, and its `write` is held to that. Run when the guard was built: after a `cat` and another caller's write, `sed -i s/first/mine/` in the next line exited 0 and substituted in the other caller's body, where `echo mine >`, `mv` and `rm` each exited non-zero with one warning of kind `vfs.conflict.changed`. No write is lost by it, since the substitution is applied to the body the line read; the guard cannot tell the read of a `sed -i` from the read of a `cat`, and telling them apart is a change to the shell's host. A `>>` is an append and is not held. An `ls` and a `grep -r` leave nothing, because the host asks `stat`, `ls` and `grep` for them and never `read` (run).
- **Part 4's save follows the line.** If this part lands after part 4, it moves part 4's `_with_saved_output` call for `session.cli` from the kernel's `cli` into `_session_cli`, on the `Run` that `_session_cli` returns. If it lands before, part 4 puts the call there (part 4, decision 4). Either way the kernel's `cli` keeps its own call for a bare `fs.cli`, and part 4's first test of `tests/base/test_saved_output.py`, which drives `session.cli`, fails a landing that moves `session.cli` off the call.
- **One router is enough.** The source sent a line's probes around the guard, because a `stat` left a stamp. Here a `stat` leaves none, so every verb of a line goes through the guard.
- **A bare `fs.cli` line** leaves no stamp and is not held. It has no session to remember for it.
- **What a refused line prints is left as it is.** The line prints `Invalid argument` and exits non-zero, as it does today for any `vfs.conflict` (run). Its result keeps one warning of kind `vfs.conflict.changed` at the path, and the text of a `Run` prints its facts after the streams (`src/vfs/results/execution.py:147`), so a reply shows the phrase and the hint. A wire code of its own for a stale file is a change to the shell's crate and is out of scope.
- **`session.exec` is forwarded as today.** What the thing it runs reads or changes is not a call of the handle.

Reason: the ruling, and the plan's "the session of a line run through a handle": it is the handle's own.

### 15. A session that is not stored holds no stamp, and no call of this part is refused for it

Part 2's decision 8 asks each part which of its calls must store something. None of this part's must.

- **A read** is served, and its stamps are dropped by the flush, because `resolve` gives no key.
- **A change** whose `find` gives no key is sent as written, and its stamps are dropped the same way.
- **Nothing is refused as `vfs.not_found`** by this part.

Reason: every record of this part may be dropped, and a refusal that fired only when a lookup happened to reach the store would depend on what a buffer held. A handle whose session was removed is told so by the part that must store something for it.

### 16. A session's stamps end with it: `remove_stamps` joins `SESSION_CHILDREN`, and what waits is discarded in step 2 of a removal

**Decided 2026-12-12** (the plan's ruling 12: a removal leaves nothing of the session).

```python
async def remove_stamps(store: KernelStore, transaction: Transaction, session_key: int, limit: int) -> int: ...
```

- **It is `store.delete_where`** on the three key columns, where `session_key = :k`, with the limit. Run: 12,000 rows of one session went in chunks of 5,000, 5,000, 2,000 and 0 on SQLite, 60,000 in chunks of 25,000 on Postgres, and the other sessions' rows stood.
- **It is defined in `src/vfs/kernel_store/session_children.py`, new,** which imports the store and the kernel's tables and nothing of `vfs.kernel_store.sessions`. `sessions.py` imports it for `SESSION_CHILDREN`, and `stamps.py`, which imports `sessions.py` for `resolve`, holds every other statement of this part. Reason: `SESSION_CHILDREN` is a module-level tuple of `sessions.py` (part 2, decision 14), so `remove_stamps` defined in `stamps.py` would make the two modules import each other. Part 6 adds its `remove_turns` to the same module.
- **It joins `SESSION_CHILDREN`** in this part's landing, as part 2's decision 14 provides.
- **In step 2 of a removal, after the close and before the endings by name,** `fs.remove_session` calls `store.discard_behind(STAMPS, scope=(owner, id))` and `store.discard_behind(STAMP_TRIMS, scope=(owner, id))`, and the meter's `forget`, as part 2's decision 12 asks of each part ("each later part adds the discard of the rows it writes behind beside the discard of step 2").
- **A row of the flush in flight, or of another process's buffer,** is dropped by `resolve` once the close has committed, because `resolve` reads live rows alone. The expiry of part 2's decision 13 closes a row and needs no discard for the same reason.
- **Where the name was freed and made again before such a row lands,** the row is stored under the new session. This is the departure from "holds nothing of the old" that part 2's decision 8 names, citing this decision for its cost: a row written behind in another process cannot be reached by a discard in this one. It costs the new session at most one refusal that a read clears, since the stamp holds a version its predecessor was shown, or the guard on one path for a late null stamp.
- **A member added to an audience** reaches the session's stamps with no code of this part: a stamp is found by the session's key, and the call of the new people finds the same session (part 2, decision 7; the plan's ruling 20). A stamp holds a path and a vid, and no caller can read one.

Reason: the ruling, and the dead-key rule of part 2.

### 17. What each call returns and raises

| Call through a handle | Returns | What this part adds |
|---|---|---|
| `read` | as today | nothing a caller can see |
| a change, held, the file is as shown | as today | nothing a caller can see |
| a change, held, the file moved on | a failed `Rows[Change]` | one error of kind `vfs.conflict.changed` for each stale path; nothing was changed |
| a change, and the store cannot be reached for the lookup | a failed `Rows[Change]` | the store's fact; nothing was dispatched |
| a `delete` or a `move` of a directory whose forgetting failed | the change's own result | one warning of kind `vfs.unavailable`; the change stands |
| a keyed change sent again with the same arguments | the storage's replay, `vfs.replayed` | nothing: the guard fills the first send's vids (decision 7) |
| `fs.session(..., write_guard=1)` | | `TypeError` |

One error kind is added, `vfs.conflict.changed`. No verb's arguments change.

### 18. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/models/kernel_rows.py` | the table, the field `stamps`, the format number |
| `src/vfs/kernel_store/stamps.py`, new | `STAMPS`, `STAMP_TRIMS`, `Stamp`, `write_stamps`, `write_trims`, `current_stamps`, `forget_beneath`, `StampMeter`, the constants of decisions 5, 9 and 12 |
| `src/vfs/kernel_store/session_children.py`, new | `remove_stamps` (decision 16) |
| `src/vfs/kernel_store/sessions.py` (part 2) | `remove_stamps` in `SESSION_CHILDREN` |
| `src/vfs/result_errors.py` | `ErrorKind.changed` and its contract |
| `src/vfs/results/envelope.py` | `changed_since_read` |
| `src/vfs/exceptions.py` | `ErrorKind.changed` raises `WriteConflictError` |
| `src/vfs/session_guard.py`, new | `GuardedVerbs`; `SessionGuard`: the verbs of a handle, each with the steps of decisions 3, 6 and 9 |
| `src/vfs/base.py` | `write_guard` on `session`; the two kinds registered and the meter made when the kernel is built; `_guarded(ref, *, write_guard, turn_number=STAMP_TURN)`; the private body of `cli` and `_session_cli`, with part 4's `_with_saved_output` call for `session.cli` in `_session_cli` when part 4 has landed (decision 14); the two discards and the meter's `forget` in step 2 of `remove_session` |
| `src/vfs/storage/request_keys.py` | `request_id_of`, `_REPLAY_TAG` and `_principal`, as part 3 leaves them; `canonical_json` and `digest`, public, from `_json`, and from `_digest` with `_feed`; and `plain` (decision 7) |
| `src/vfs/storage/backends/database/replays.py`, `failures.py`, `backend.py` and `rights.py` | `replays.py` imports `request_id_of`, `canonical_json` and `digest` from `vfs.storage.request_keys`, and the four import `plain` from there |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | the slot `_write_guard`, the property, and the verbs of `GuardedVerbs` sent through `_guarded` |
| `src/vfs/sync.py` | `write_guard` on `session` |
| `tests/lint/test_code_shape.py` | the rung of `vfs.session_guard` |
| `tests/results/test_execution.py` | the count of `ErrorKind` members at `:57` becomes 30; `vfs.conflict.changed` exits 126, as its parent does, so `_EXPECTED` gains no row |

- **`SessionGuard` is built for one call** by the kernel's private `_guarded`, from the store, the file system, the ref and the meter. The handle keeps none of them, so no public member of a session reaches the store (`tests/base/test_kernel_store.py:378-387`).
- **What the guard holds the file system as.** `vfs.session_guard` declares `class GuardedVerbs(Router, Protocol)`, which redeclares `read`, `write`, `edit`, `delete`, `move` and `copy` with every keyword the file system's own verbs take today (`src/vfs/base.py:961`, `:1193`, `:1326`, `:1403`, `:1813`, `:1880`), `if_vid`, `if_vids`, `if_dest_vid`, `if_dest_vids` and `request_key` among them, and adds `chmod`, `restore` and `accept_body` (`base.py:1949`, `:1469`, `:1660`), which `Router` does not declare (`src/vfs/shell/invocation.py:90-216`). `AsyncVirtualFileSystem` is its one implementation. `SessionGuard` holds the file system as a `GuardedVerbs`, and is itself a `Router`, so `session.cli` passes it to a line. Reason: `Router` declares the narrow signatures a line uses (`src/vfs/shell/invocation.py:186-216`), and the guard sits below `vfs.base` and may not name its class.
- **Which verbs of a handle go through the guard:** `read`, the changes `GuardedVerbs` declares, and `cli`. A handle forwards every other verb to the file system as today; the guard forwards to the file system every other verb of `Router` that a line asks of it.
- **`vfs.session_guard` sits on a rung of its own, between `vfs.caller_rights` and `vfs.base`** (`tests/lint/test_code_shape.py:90-91`). It imports the kernel store, part 2's `vfs.session_records`, `vfs.paths`, `vfs.results`, `vfs.storage.request_keys` and the `Router` protocol, and nothing above it, and nothing of the database adapter. It imports no SQLAlchemy.
- **Every statement is in `vfs.kernel_store.stamps`,** by rule 2, but for `remove_stamps`, in `vfs.kernel_store.session_children` for the reason of decision 16.
- **The direction of import between the stamps and the turns, for every part that adds to them.** `vfs.kernel_store.stamps` imports `vfs.kernel_store.turns` for `live_numbers` and `turn_is_live` from part 7's landing, and `turns` imports nothing of `stamps`. A function that sends statements on both tables lives in a module above both, as part 8's `vfs.kernel_store.forks` does, so part 7's `rewind_turns`, which calls `remove_stamps_from` of `stamps` and `remove_turns_from` of `turns`, lives in `vfs.kernel_store.rewinds`. Reason: part 7's map as first drafted put `rewind_turns` in `turns`, and with this part's rule of decision 5 the two modules would import each other; part 7's decision 14 now puts it in `rewinds`, which AGENTS.md forbids to break with a deferred import.
- **None of the new names is exported from `vfs`.**

## Cost

Agent verb calls are about 150,000 a day, three reads, lists, globs and greps to one change, so about 37,500 changes; sessions are about 3,500 a day, about 43 calls each (the plan, "Cost"; AGENTS.md's table). The share of those calls that are a `read` of a file, and how many files each returns, are not measured.

- **Per verb call that reads, about 112,500 a day: no statement.** One `put_behind`, which builds one mapping for each row the read returned and awaits nothing. The work is in proportion to what the read returns.
- **Per change, about 37,500 a day: at most one `query` of two indexed statements** on the caller's path, `find` and `current_stamps`, and none of this part when the paths still wait in the process's buffer or when `write_guard` is `False`; part 7's decision 8 adds its test of the handle's turn to that `query` for every change through a handle in a turn. That is at most 75,000 plain reads a day of this part, under one a second on average and under four at the 4× peak. Then one `put_behind`.
- **Behind the calls: one stamp for each file a read returns and each file a change leaves,** which the plan's figures do not measure; the bound on what stands is 16 MiB a session (decision 12). They are written in flushes of at most 1,024 rows, each one `resolve`, one delete for each turn number among its rows (one until part 6 lands, and few after it, since a flush holds what a few calls just did), and one upsert of six binds a row. One upsert carries 5,450 rows under the 32,700 parameter budget, and a flush's delete binds at most `FLUSH_ROWS`, 1,024, pairs, under the about 7,274 row values Postgres's parser takes in one `IN` list (`src/vfs/storage/backends/database/membership.py:94-96`; run: 7,000 ran and 8,000 was refused), so a flush is never cut. From part 7's landing a flush also reads its live numbers in one statement (part 7, "Cost").
- **Per trim:** one measure of one session's rows through the primary key, put behind when a session enters a process's meter and at each mebibyte. Where a process serves one request, that is one measure a request, about 14,000 a day (part 2, "Cost").
- **The worst flush,** which on SQLite holds the root's writer for its one commit: 1,024 rows of the kinds it carries, so at most 1,024 stamp upserts and their deletes, or at most `STAMP_TRIMS_A_FLUSH` trims, each one measure of at most about 53,600 rows at the mean path and one delete of whole turns or up to four of 5,000 rows. Eight trims of sessions at the bound visit about 430,000 rows; a flush with no cap on trims could visit 1,024 times one session's rows.
- **Per batch of 10,000 through a session.** A read puts 10,000 rows, written in 10 flushes, 30 statements, none on the caller's path. A `write` of 10,000 entries reads the waiting rows in memory and the rest in one statement, since one `IN` list holds 32,668 paths on either engine; then it puts 10,000 rows. A batch stores about 3 MiB of stamps and puts them twice, once for the read and once for the write, so a pipeline that runs a night's 100 batches through one session is trimmed about 600 times and ends holding at most 16 MiB. A pipeline has no conversation and is expected to call the file system's own verbs (the plan's ruling 27), where none of this runs.
- **Rows standing.** The bound is per session: at most 16 MiB of charge, about 53,600 stamps at the mean path. What stands across sessions is one stamp for each file a session's reads returned and its changes left, less what the trim and the deletes of decision 5 removed, until the session is removed. Were every call one file, about 150,000 rows a day would be stored, 55,000,000 at a year's lifetime, about 17 GB on Postgres at the measured 303 bytes a row and about 5 GB on SQLite at 93; a read of many files raises that in proportion, up to each session's bound. The source assumed 320 rows a session with listings stamped.
- **Per corpus, the destroy pass.** It removes each passed session's stamps in chunks of `DESTROY_CHUNK`, each a `commit` of its own, so its cost is in proportion to the stamps those sessions held.
- **What a large read drops of other kinds.** The buffer's 16,384 rows are shared by every kind written behind (`behind.py:47`, `store.py:404-416`). A read that puts more rows than the room left first drops the oldest waiting rows: part 2's touches, `SESSION_TOUCH`, whose loss leaves a session's `last_used_at` at its previous stored use so that its lifetime is counted from there; this part's trims, `stamp_trims`, which the meter puts again at the next mebibyte; and, once spec 2's call log lands, call rows, each lost from the log. Each dropped row is counted in `store.dropped`; none is refused or retried.
- **Per lock.** No table is locked, and no read verb issues a statement.
  - A flush's deletes and upsert lock their stamp rows for one commit. Run on Postgres: a second upsert of the same row waited for the first; a plain read of that row did not wait, and read the committed value; an upsert of another path of the same session did not wait. `upsert_rows` sorts its rows by key (`store.py:317`), but the deletes go by turn number before it, so two flushes of other processes that hold rows of one session's paths can lock them in two orders: run, the engine ended one with `40P01`, which the store retries from the flush's first statement (decision 4). A deadlock needs two processes flushing one session's paths at once, and costs one retry of one flush.
  - `resolve` holds the flush's session rows `FOR KEY SHARE` until the flush commits. Only the free of one of those sessions waits for it; the close does not (part 2, decision 8). A rewind's hold of part 7 waits for it too, and a flush begun during a rewind waits at `resolve` for that one commit (part 7, decision 4).
  - A chunk of the reclaim waited for an uncommitted upsert of one of its rows (run), for that one commit.
  - A change's lookup is a plain read and waits on no writer on Postgres. On SQLite it is a `query`, which WAL serves beside the writer (`kernel-store.md:30`).
  - On SQLite a flush is a writer of the root's file for one commit, at most the worst flush above, and takes its turn with the mount's own writes (`kernel-store.md:30`). A read's stamp therefore costs the file's writer one short commit a little after the read. No read waits for it.
  - The forgetting beneath a directory is the one write of this part on a caller's path: two statements in one commit. It is a person's or an agent's `rm -r` or `mv` of a directory, and holds row locks on one session's stamps for that commit. Before it the caller waits for `store.drain(ref.scope)`, which flushes from the head of the buffer: at most `BEHIND_CAPACITY / FLUSH_ROWS`, 16 flushes, of every session and kind put before it (`behind.py:44`, `:47`). No other call waits on that drain.
- **Memory.** The store's buffer, at most 16,384 rows for every kind together. The meter, at most 4,096 entries of a scope and a count.

## Left as it is

- **The verbs of the file system.** Their preconditions, their answers and `stale_vid` do not change. A call with no session is never held by this part.
- **`vfs.conflict` itself.** A stale `if_vid` stated by a caller on the file system's own verb is still answered `vfs.conflict` with `version` and `vid`.
- **The handle's signatures,** but for `write_guard` on the call that makes it.
- **A writer that spans chunks.** A redirect of a large body is a `write` and then appends. The `write` is held and the appends are not. The source kept a vid from chunk to chunk in the shell's host; that is not built, because decision 10 already keeps a session's own appends from being refused.
- **The words a line prints for a conflict,** and the shell's crate.
- **What `exec` runs.**
- **A directory.** No stamp, no precondition.
- **`upsert_rows`.** It gains no argument.

## Tests

Each is written before the code and seen failing. `tests/kernel_store/` runs on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; the nodes named "Postgres leg" run there alone. Statements are counted on the store's engine, and no test reads a clock.

- `tests/models/test_kernel_rows.py::test_the_family_holds_the_stamps_table_keyed_by_session_path_and_turn`: the six columns, the key, no other index, no rowid on SQLite. The pinned format number moves by one.
- `tests/results/test_result_laws.py::test_changed_is_a_child_of_conflict_with_its_own_words`: the kind's value, phrase, retry class and hint, word for word; `kind_family` of an unknown child of it gives it; `exception_for_kind` gives `WriteConflictError`.
- `tests/storage/database/test_replays.py::test_a_request_id_is_the_digest_of_its_owner_and_key` (`:244`) imports `request_id_of` from `vfs.storage.request_keys`, and its pinned digests, as part 3 sets them, stand unchanged: the move of decision 7 renames no kept answer, and since part 3 leaves the session folder out of the owner when it is `None`, a call through no session keeps the digest it has on `dev`. `tests/lint/test_code_shape.py` passes with `vfs.session_guard` importing nothing of the adapter.
- `tests/kernel_store/test_stamps.py::test_a_flush_of_stamps_of_one_turn_is_one_read_of_keys_one_delete_and_one_upsert`, statements counted; `::test_a_flush_sends_one_delete_for_each_turn_number_among_its_rows`, statements and rows deleted counted, the deletes in ascending order of turn number and the upsert last; `::test_a_stamp_of_a_session_that_is_not_stored_is_dropped_and_writes_no_row`; `::test_the_stamp_that_arrives_last_is_the_one_stored`; `::test_two_stamps_of_one_path_put_before_a_flush_store_the_later`.
- `::test_a_stamp_of_a_lower_turn_written_after_a_higher_one_is_current`, rows left counted; `::test_a_stamp_under_zero_written_after_a_turns_is_current`; `::test_forgetting_under_a_lower_turn_deletes_the_rows_above_it_and_nulls_the_rest`, rows deleted and written counted; `::test_a_keyed_stamp_is_returned_with_its_key_and_held_vid`; `::test_a_null_stamp_is_current_and_reads_as_none`, `::test_a_path_never_stamped_is_left_out`. Each store and forgetting runs with rows of turn numbers above 0, which the store takes before part 6 hands a handle any.
- `::test_two_stores_on_one_database_hold_a_change_to_the_stamp_the_other_stored`: a read through one store, flushed, and a change through a second store on the same database, held to it; and a null stamp of the first store landing after the second's later stamp leaves the path with no guard, as decision 4's table says.
- `::test_ten_thousand_paths_are_read_in_the_statements_the_budget_cuts`, marked `slow`: one statement, counted against `key_chunks`.
- `::test_forgetting_beneath_a_directory_nulls_what_is_beneath_and_nothing_beside_it`: the paths of the probe, `/d.md`, `/d0`, `/d-other/c.md` and a path of two-byte characters among them. `::test_forgetting_twice_writes_nothing_the_second_time`. `::test_forgetting_is_cut_at_two_hundred_ranges_a_statement`: 450 directories, three deletes and three inserts counted.
- `::test_the_trim_removes_the_lowest_turns_first`: the bound patched to 4 KiB, rows in three turns; after it the total is at or under 3 KiB and every row left is of the highest turns; one measure and one delete counted. `::test_the_trim_inside_one_turn_goes_in_path_order`. `::test_a_session_under_the_bound_is_measured_and_nothing_is_deleted`. `::test_a_path_is_charged_by_its_bytes_and_not_its_characters`, on both engines.
- `::test_a_session_is_trimmed_on_entry_and_each_mebibyte`: the `stamp_trims` rows put behind are counted, and one more when a session gives way from the meter and comes back. `::test_a_flush_trims_the_eight_put_first_and_puts_the_rest_behind_again`: twelve trim rows put in an order other than their names' order; the first flush measures the eight put first and the next the four left, none dropped, measures counted by session, with two drains, since the first returns with the four put back still waiting. `::test_a_later_trim_of_a_waiting_session_keeps_its_place`. `::test_trims_put_back_at_a_close_are_dropped_and_counted`: twelve waiting at a close, eight measured and four counted in `store.dropped`. `::test_a_request_id_is_charged_sixty_four_bytes`.
- `::test_remove_stamps_takes_one_sessions_rows_a_chunk_at_a_time_and_no_others`.
- Postgres leg: `::test_a_plain_read_of_a_stamp_does_not_wait_for_an_upsert_of_it`; `::test_two_flushes_of_one_stamp_leave_the_one_that_committed_last`; `::test_two_flushes_that_overlap_leave_the_higher_number_current_and_one_read_clears_it`, the case of decision 5; `::test_the_free_of_a_session_waits_for_a_flush_that_resolved_it_and_its_stamps_are_then_reclaimed`; `::test_two_flushes_that_deadlock_on_one_sessions_paths_are_retried_and_both_land`, the retry counted.
- `tests/base/test_session_guard.py::test_a_change_to_a_file_another_caller_changed_is_refused_as_changed_and_nothing_is_written`, for `write`, `edit`, `delete` and `move`, each a parameter: the other caller's body stands, the error has no `data`.
- `::test_one_read_clears_the_refusal`; `::test_a_refusal_moves_no_stamp`; `::test_a_read_through_a_handle_in_an_earlier_turn_clears_its_refusal`: guards made by `_guarded` with turn numbers 5 and then 4, a drain between them.
- `::test_a_keyed_change_sent_twice_through_a_session_is_replayed`, for `write`, `edit`, `delete`, `move`, and `copy` with `replace=True`, each a parameter, in its single form and its batch form, one path of the batch read first and one never read: one change written and one `vfs.replayed` counted for each, the second send's preconditions counted on `RecorderStorage` equal to the first's; `::test_one_key_sent_through_a_session_by_two_callers_holds_the_second_to_the_stamps_vid`: two handles of one session with the actors `ann` and `bob`, one key, the second sent with the stamp's `vid` and counted on `RecorderStorage`; `::test_a_keyed_change_that_filled_nothing_is_sent_again_with_nothing`; `::test_another_key_at_a_keyed_stamp_is_held_to_its_vid`.
- `::test_a_change_whose_stamps_wait_sends_no_statement`, statements counted at 0 (part 7's decision 8 changes this count for a handle in a turn, and pins its own).
- `::test_a_rival_between_the_lookup_and_the_dispatch_is_refused_as_changed`, through a seam between step 3 and step 5: the rival's body stands.
- `::test_the_system_authoritys_session_is_held`.
- `::test_a_move_of_a_directory_forgets_beneath_its_source`: files read beneath it are sent as written at their source paths after the move, and hold no stamp at the destination; one drain and one `record_after` counted.
- `::test_a_failed_forgetting_is_one_warning_and_the_change_stands`: the store patched to refuse the `record_after`; one warning of kind `vfs.unavailable`, and the directory is gone.
- `::test_if_absent_and_a_row_with_no_vid_fill_nothing`: a `write` with `if_absent=True` over a stamped path, and a change on a mount that issues no vid, each sent with no `if_vid`, counted on `RecorderStorage`.
- `::test_a_file_the_session_was_not_shown_is_changed_as_written`: a `write` over a file another caller made lands, and the storage is sent no `if_vid` (counted on `RecorderStorage`, `tests/support/base_doubles.py:108`).
- `::test_a_read_through_a_session_sends_no_statement_to_the_store`: statements counted before any drain, over `read` of one path, of 100 paths, with `range=` and with `columns=`.
- `::test_a_listing_a_stat_a_glob_a_grep_and_a_search_leave_no_stamp`: after each, a drain, and the table is empty.
- `::test_a_read_of_an_earlier_version_leaves_no_stamp`.
- `::test_a_read_shown_that_nothing_is_there_forgets_the_stamp`: read at version 1, deleted by another caller, read again as `not_found`; the session's `write` then makes the file and is not refused. The same for a path that became a directory.
- `::test_a_write_held_to_a_file_another_caller_deleted_is_refused_as_changed`, and `::test_an_edit_of_a_file_another_caller_deleted_is_answered_not_found`.
- `::test_a_sessions_own_changes_never_refuse_its_next`: `write`, `edit`, `chmod`, `move` and `write` again, with no read between.
- `::test_an_append_is_never_held_and_forgets_the_stamp_of_a_file_that_was_there`: an append after another caller's write lands; the session's next `write` is sent with no `if_vid`. `::test_an_append_that_makes_a_file_leaves_its_vid`.
- `::test_a_move_and_a_copy_with_replace_hold_the_destination`, and `::test_a_copy_does_not_hold_its_source`.
- `::test_a_delete_of_a_directory_forgets_what_is_beneath_it`: files read beneath it, the directory deleted and made again through the session, a file written beneath it; not refused. Counted: one drain, one `record_after`.
- `::test_a_batch_with_one_stale_file_is_refused_at_that_path_and_writes_none`.
- `::test_ten_thousand_files_read_and_then_written_through_a_session`, marked `slow`: 10,000 stamps stored after a drain, the `write` sends at most one lookup statement, and one file another caller changed refuses the batch at its path.
- `::test_write_guard_false_fills_nothing_and_still_leaves_stamps`: a stale change lands; a second handle with the guard on is then held to what the first one did.
- `::test_write_guard_is_a_bool`, and `::test_write_guard_is_not_stored`: two handles of one session differ, and no column holds it.
- `::test_a_change_is_refused_with_the_stores_fact_when_the_lookup_cannot_reach_the_store`: nothing dispatched, counted on `RecorderStorage`. `::test_a_read_is_served_while_the_store_refuses_every_flush`.
- `::test_a_dropped_stamp_costs_the_guard_and_never_a_refusal`: the buffer's capacity patched to 4, eight files read, each then changed by another caller; the session's changes of the four dropped land and the four kept are refused.
- `::test_a_change_at_a_path_the_caller_may_not_change_is_refused_for_rights_and_never_as_changed`: the leak test. A member with `read` alone, on a session that holds a stale stamp of the path, is answered `vfs.permission_denied`.
- `::test_a_removed_sessions_waiting_stamps_are_discarded_and_none_is_stored`, and `::test_a_session_removed_and_made_again_holds_no_stamp_of_the_old`.
- `::test_a_handle_of_a_session_that_is_not_stored_reads_and_changes_and_is_refused_nothing`.
- `::test_a_member_added_to_an_audience_is_held_to_what_the_session_was_shown`.
- `tests/shell/test_session_lines.py::test_a_cat_in_one_line_and_a_redirect_in_the_next_are_one_guarded_write`: another caller writes between the two lines; the second exits non-zero, the file stands, and the `Run` keeps one warning of kind `vfs.conflict.changed`. `::test_a_sed_in_a_later_line_reads_the_file_itself_and_is_held_to_that_read` pins what decision 14 says of `sed -i`, and `::test_an_mv_and_an_rm_in_a_line_are_held_to_what_a_cat_showed` the other two. `::test_a_line_of_cat_then_sed_is_not_refused_for_its_own_read`. `::test_an_ls_and_a_grep_in_a_line_leave_no_stamp`. `::test_a_redirect_then_an_append_then_a_redirect_is_never_refused`. `::test_a_bare_line_leaves_no_stamp_and_is_not_held`.
- `tests/base/test_session_handle.py::test_a_session_cannot_reach_the_guard_or_the_store`: the walk of `tests/base/test_kernel_store.py:378` extended to `SessionGuard`.
- `tests/test_sync.py`: the twin of `write_guard` and of the property, and one refusal through the synchronous handle. `tests/lint/test_code_shape.py`: the rung. `tests/results/test_execution.py::test_exit_status_reads_the_kind_and_its_parents`: the count of members becomes 30, and `vfs.conflict.changed` exits 126.

## Scope

In: the files of decision 18; the test files named above; the pages under "What the docs must say".

Out:

- The number a handle files a stamp under, the table of turns, and `start_turn`: part 6.
- Removing a turn's stamps, copying stamps to a fork, and the statements that test a live number in `write_stamps`, `forget_beneath` and the guard: parts 7 and 8, which add their statements to `vfs.kernel_store.stamps` and `vfs.kernel_store.turns`. Which stamp is current, and that no stamp of a number that is not live is stored, are this part's (decision 5).
- The record of what a session changed, written with the change on the mount: part 9. A stamp is not that record and may be dropped.
- A session made by a server from a request over MCP: [its own spec](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md). Until it is built a call over MCP uses no session and is not held.
- A wire code and words of its own for a stale file in the shell's crate.
- An order of stamps inside one turn, so that a trim could forget the earliest first. It needs a counter on a session, which is a writer's point on every read.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md), "What a Session Remembers".** The first table becomes: `read` leaves a stamp for every file it returns; a listing, a `stat`, a glob, a grep and a search leave none; a change leaves the file as it left it. The second table loses the column "Not shown" as a refusal: a file not shown is sent as written. It gains the rows for `move` and `copy` with `replace=True`. The sentence "A change's stamps are written before the change returns" becomes: every stamp is written a moment after its call returns. "The Two Refusals" becomes one, with the words of decision 8. `write_guard` reads: `True` refuses a change to a file that changed since the session was shown it; `False` does not. A paragraph says what a lost stamp costs and that a program that ends after each request closes the file system first.
- **[The index of the planned API](../../documentation/reference/planned-api/index.md),** lines 39-40: one refusal.
- **[Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md).** The refusal's words at its line 79, with "nothing was changed". The unread refusal goes from its line 97. Its line 100 says that listing a directory is enough; it becomes: only a read of the file is. Its line 247 says forgetting can only cause a "Not read yet" refusal; it becomes: a forgotten file is changed as written. A line run with `session.cli` is held and a bare `fs.cli` line is not; an append is not held.
- **[The glossary](../../documentation/reference/glossary.md).** "Session": it refuses to change a file that changed since the agent last read it, and nothing else. "Stamp": one is written when a read shows a file and when the session changes one; a listing writes none; losing one never causes a refusal for a file the agent did not read.
- **`documentation/maintainers/kernel-store.md`.** "Not built yet" loses the stamps. A paragraph names the two kinds, that a stamp's upsert takes no `newest` and why, the delete above that makes the stamp stored last the current one, and the drain before the one synchronous write.
- **Docstrings.** `fs.session`, for `write_guard`; `AsyncSession` and `Session`, that a read is remembered and a change is held; `session.cli`; `ErrorKind.changed`.

## Earlier decisions this reverses

- **The overview's ruling 16 and the source's decisions 9 and 12:** `write_guard` as two refusals, and the kind `vfs.conflict.unread`. The plan's ruling 3.
- **The source's decisions 2 and 3:** every row a listing shows is stamped, up to 1,024 a call. Decision 2: a listing leaves none, and a read leaves every row.
- **The source's decisions 6 and 7:** a store statement and a lookup that read the session's key themselves. Decisions 4 and 6, with part 2's `resolve` and `find`.
- **The source's decision 8:** a change writes its stamps with the change, in a transaction. Decision 9: behind, as a read's.
- **The source's decision 10:** an append moves a stamp when it landed directly on it. Decision 10: an append to a file that was there forgets the stamp, because `dev` reports nothing of the row before.
- **The source's decision 11:** a directory is held to its vid. Decision 2.
- **The source's decision 15, in part:** a charge of 128 bytes a row, and a table in memory for a line. Decision 12 charges 256, and a line through a handle is the session's.
- **The source's decision 16:** a bare line is a strict session of its own. The ruling of 2026-12-05, carried by the plan.
- **The source's decisions 17 and 18:** two routers for a line, and a writer that carries a vid from chunk to chunk. Decision 14, and "Left as it is".
- **The guide on `dev`:** "nothing was written". Decision 8.
- **Part 2's decision 8 is not reversed here.** At `1dbc4714` it names the one departure from "holds nothing of the old" itself: a stamp written behind in another process that lands after the free and the new make is stored under the new session. Decision 16 states what it costs.
- **The source's decision 5 is kept, not reversed:** a stamp deletes the path's stamps of later turns. The draft this amends had dropped it; decision 5 restores it and adds that no stamp of a number that is not live is stored.

## Not checked

- Nothing of `src/` was changed. The guard was not run as one object: a held change was run through a router that adds `if_vid` for one path, and the statements were sent as text through `sqlite3` and `psycopg`, not through the kernel store's members.
- The second and third probes ran on Postgres 16 alone.
- `write_stamps`, `forget_beneath` and `write_trims` were not run as functions. Each of their statements was, and the third probe sent a flush's deletes and its upsert in their order, each as its own statement and not inside one flush's transaction.
- The deadlock of two flushes was made once, by ordering four statements on two connections, and the overlap of decision 5 once, by ordering four statements and two commits. How often two processes flush one session's paths at once at the reference deployment's load is not measured.
- A `move` and a `copy` with `replace=True` held to the vid of a destination another caller deleted answer `vfs.not_found` at the destination (run by the review). Decision 8 turns it into the refusal.
- That the kernel refuses a caller for rights before a storage compares a vid was not read. The leak test of "Tests" pins it.
- That `waiting_behind` returns a row of the flush in flight before a buffered row of the same key was read from `behind.py:338-347` and not run.
- How `exec` reaches what it runs was not read.
- That a mount which issues no vid returns rows with none was read from the vid trait's promise, `src/vfs/storage/protocol.py:811-822`, and not run.
- The share of verb calls that are a `read` of a file, and how many files each returns, are not measured. "Cost" states the per-session bound instead of a figure a day.
- Part 6 and part 7 are fit to build and not built. The turn number is an argument of the guard so that part 6 can pass its own, and the tests of a live number are part 7's to build.
- That the kernel hands a storage the caller's authority unchanged, so that the guard's request id is the very one the storage keeps, was not read. The guard needs only that one caller and one key give one request id and two callers two, which `request_id_of` of the handle's authority gives; `::test_a_keyed_change_sent_twice_through_a_session_is_replayed` and the test of two callers pin the outcome.
- The move of `request_id_of` and its closure to `vfs.storage.request_keys` was not prototyped here. The review lifted the six functions of decision 7 into a namespace with the standard library and `vfs.authority` alone and got the four pinned digests; the pins are the test that the move changes nothing.
- The guard's step 4 was run as a miniature that keeps one session's stamps in a dict and fills each keyed batch by them, not as `SessionGuard`; the storages it sent to were those of `dev`, on SQLite in memory and on Postgres 16.16.
- The trim's order was run on a kernel store in memory with a write function that recorded its rows, ordered them by `seq` and put the rest behind again, and not with `write_trims`'s statements. The 512 flushes a waiting trim may take is worked out from `STAMP_COUNTED_SESSIONS` and the cap, not run.
- The source was read whole for its decisions and its facts. Its run 5, the 101 bytes a row on SQLite at a 57-byte path, was not run again at that path.

## One line

A `read` through a session writes behind the version of each file it showed, a change through the session is sent with that version, and a change to a file that moved on is refused as `vfs.conflict.changed`, while a file the session holds no version of is changed as written.
