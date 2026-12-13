# `rewind(before_turn=)` removes the named turn and every later one with what they were shown, puts the shell where the last kept turn left it, and changes no file

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It is not reviewed, and nothing is built. It is part 7 of [the plan for spec 4](plan.md), of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the turns spec](../2026-11-22-a-session-works-in-turns-and-rewinds-or-forks-at-one/spec.md), decisions 12 to 15 and what its decision 8 answers a handle in a removed turn, under the plan's rulings 1 and 7, the overview's ruling 13 and the overview's "Error kinds" ([the overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md)). It holds no open choice. One probe was run for it: [its output](probes/part_7_what_a_rewind_removes_and_what_races_it_on_each_engine_output.md), by [this probe](probes/part_7_what_a_rewind_removes_and_what_races_it_on_each_engine.py), on SQLite and Postgres 16. It rests on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md) and [part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md), all drafts, and on the kernel store, which is built.

## The outcome wanted

- A host whose user edits or regenerates a message calls `await session.rewind(before_turn="msg_5")`, then `start_turn` of the new message. The session then remembers what it remembered before `msg_5`.
- Every turn from `msg_5` on is gone from `turns()`, and its id can be started again as a new turn.
- What those turns were shown is forgotten: a file read in a kept turn is remembered as that turn read it, whatever a removed turn read or changed.
- The next line of the shell starts where the last kept turn left it.
- No file changes, and everything filed under number 0, outside every turn, stays.
- A handle still in a removed turn reads as before, and its changes are refused `vfs.not_found` with words that say why.
- A rewind to a turn the session does not have is refused `vfs.not_found`, and nothing is removed.
- A rewind cannot be undone; a host that wants the old line forks first.

How it is seen: in the session of decision 6, `rewind(before_turn="msg_3")` returns `Rewind(before_turn="msg_3", turns=2, stamps=5)`; `turns()` lists `msg_1` and `msg_2`; `/notes/a.md` is remembered as turn 2 read it; and a line of a new turn starts in the directory turn 2 left.

## Builds on

- **Part 2, a draft under review.** Its decision 4, `vfs_sessions` and `uq_vfs_sessions_owner_id`; its decision 8, `SessionRef`, `resolve`, which reads a key in a writer and ends `FOR KEY SHARE` on Postgres, `find`, the same read with no lock, and the dead-key rule, "A later part writes a row under a session's key only in a transaction that took the key from `resolve` in that same transaction", with the words for a session that is not stored; its decision 2, a refusal names an argument and never its value; its decision 12, the close and the free; its decision 16, how a call that manages a record raises.
- **Part 5, a draft whose first review says "Not yet".** Its decision 1, `vfs_session_stamps` under the primary key `(session_key, path, turn_number)` and no other index; its decision 4, the kind `STAMPS`, keyed `("owner_id", "id", "path")`, coarser than its statement, and `write_stamps`, `resolve` then one upsert; its decision 5, `current_stamps`, the row of the highest turn number; its decision 6, the guard's six steps; its decision 9, `forget_beneath`; its decision 12, the bound of 16 MiB, about 53,600 stamps at the mean path. Its review's H1, on which row is current, is open; decision 6 says what holds under either answer.
- **Part 6, a draft whose first review says "Not yet".** Its decision 2, `vfs_session_turns` under the primary key `(session_key, number)` and the unique `(session_key, turn_id)`; its decision 3, `turn_counter`, never lowered; its decision 4, `check_turn_id(id, *, op=)`; its decisions 5 and 6, `start_turn`, a read in a `query`, then for a new id a `commit` that resolves the session; its decision 7, the slot `_turn`, and "A handle does not learn that its turn was removed"; its decision 8, number 0; its decision 9, `turn_is_live`; its decision 11, a line reads the nearest state at or below its number and stores by `UPDATE … WHERE number = :n`, "What that line is told is part 7's". Its review's M1, "A late stamp of a removed turn is current under part 5, and no part owns it", is closed by decision 7.
- **The kernel store, built.** `query` and `commit` (`src/vfs/kernel_store/store.py:231`, `:243`); `record_after` (`:253-268`); `key_chunks` (`:336-338`); `waiting_behind`, buffered rows and rows of the flush in flight (`:418-431`); `discard_behind`, where "A row of the flush in flight is not withdrawn" (`:433-444`); `drain` (`:446`). A `commit`'s function runs again from its first statement on a retryable failure (`:584-621`, through `with_retry`, `src/vfs/storage/backends/database/core.py:181-210`). `FLUSH_ROWS` is 1,024 (`src/vfs/kernel_store/behind.py:44`).
- **[The job spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), not built.** Its decision 35, `cancel_session_jobs(transaction, session_key, *, from_turn, reason) -> int`, one update in the caller's transaction over the waiting jobs at or above a number; its decision 5, no job is stored as waiting under a turn with no row, with "spec 4's `REWIND_CANCEL_REASON`".
- **Parts 8, 9 and 10 of the plan.** Part 8, being written beside this part, owns `fork`; its probe resolves the parent `FOR KEY SHARE` ([its probe](probes/part_8_what_a_fork_sends_and_waits_for_on_each_engine.py)). Part 9 files a change's record on the mount under the call's turn number. Part 10 adds `files=` and `preview=` to the method of decision 1.

## Terms

- **The cut.** The turn named by `before_turn`, numbered `n`. A removed turn is numbered `n` or more; a kept turn is below.
- **Dead number.** A number of 1 or more that no row of the session holds. A removed turn's number is dead for good, because the counter is never lowered (part 6, decision 3).
- **Live.** A number that is 0, or that a row of the session holds (part 6, decision 9).
- **The hold.** The rewind's first statement, which locks the session's row against every writer of the session's records.
- **Written behind.** Put with `put_behind`, and stored later by the store's one task in a flush of at most `FLUSH_ROWS` rows.

## What the code does today

Checked at `63e83d8d`. No file under `src/`, `tests/`, `crates/` or `documentation/` differs between that commit and the checkout this was written on.

- **No rewind exists.** No Python file under `src/vfs` holds the word `rewind`. No table of sessions, stamps or turns exists (parts 2, 5 and 6 add them).
- **A handle never changes.** "Nothing on a handle changes after it is made" (`src/vfs/session.py:59`). It holds three slots (`session.py:66`). The synchronous handle is `src/vfs/sync_session.py:34`, and a closed facade raises `RuntimeError` from `_await` (`src/vfs/sync.py:972`).
- **`MANAGEMENT_METHODS` names the router's coroutines** that manage the mount tree, eight of them (`src/vfs/ops.py:300-311`).
- **Every public coroutine of a handle has a synchronous twin, and one count pins them:** `SESSION_COROUTINES` is every public coroutine of `AsyncSession` (`tests/test_sync.py:342-344`), each has a twin (`:347-351`), and `assert len(SESSION_COROUTINES) == len(ALL_OPS) + 1  # cli, which is no op` (`:355`).
- **The ops a read-only mount refuses** are `WRITE_GATED_OPS`, the mutations and the grant writes (`ops.py:140`).
- **`vfs.not_found` raises `NotFoundError`** (`src/vfs/exceptions.py:72-73`), through `exception_for_kind` (`exceptions.py:90`). Its contract is "Not found", never retried, with the hint "Check the path with ls or glob, or create the entry first." (`src/vfs/result_errors.py:220-225`). `classified` composes the message as the phrase, `: ` and a detail, and a path of `None` names no entry (`result_errors.py:609-655`). In a line, the shell prints `vfs.not_found` as "No such file or directory" (`src/vfs/shell/invocation.py:56-57`).
- **Rule 7 of the kernel store's rules:** a kind also written synchronously reads `waiting_behind` before its synchronous write, calls `discard_behind` for the keys it writes, "and states what a row of the flush in flight can then do" (`documentation/maintainers/kernel-store.md:166`).
- **The planned page describes an earlier design.** `session.rewind(*, before, files=False, preview=False) -> Rewind`, "That turn and every later one are removed", a `Rewind` with `before`, `turns`, `jobs` and `files`, "It cannot be undone" (`documentation/reference/planned-api/sessions-and-turns.md:100-121`); a rewind that names a turn the session does not have is `vfs.not_found` (`:198`), and so is "A change through a handle whose turn a rewind removed" (`:200`).

## The problem

When a user edits message 5, the host throws away its answer and everything after, and the session must forget the same: what those turns were shown, where their shell went, and the jobs they left waiting. Without a rewind, a guard holds the next answer to versions a thrown-away answer read, and its shell starts where that answer left it. The plan's ruling 1 puts the rewind in 0.1.0 with a host that passes ids alone.

Parts 5 and 6 leave four things to this part: what removes the rows; what a stamp written behind for a removed turn does when it lands after the rewind (part 6's review, M1); what a handle left in a removed turn is answered; and what a rewind to a turn the session does not have is answered.

## Decisions

### 1. `rewind` is a coroutine of the handle, takes one keyword, and may be called by whoever holds the handle

**Decided 2026-12-12** (the plan's ruling 7: the argument is `before_turn`; the named turn is left out and everything earlier is kept; a cut before the first turn can be said).

```python
async def rewind(self, *, before_turn: str) -> Rewind: ...
```

- **On `AsyncSession`, with the twin `Session.rewind`** through `_await` (`tests/test_sync.py:347-351`).
- **Every argument is a keyword,** so part 10 adds `files: bool = False` and `preview: bool = False` and no call written for this part changes.
- **`before_turn` is checked** by `check_turn_id(before_turn, op="rewind")` (part 6, decision 4) before any statement. A cut before the first turn names the first turn.
- **Whoever holds the handle may call it.** No right is judged and no policy sees a step: the rewind changes the session's own records, which hold no file and no right, and the caller was judged when `fs.session` made the handle (part 2, decision 2).
- **It is not in `MANAGEMENT_METHODS`,** the router's public coroutines (`ops.py:300-311`); it is a method of the handle, as `start_turn` is (part 6, "Left as it is").
- **It leaves no row in the call log,** which records a routed op, `cli` or a change of the mount table (spec 2's part 5, decision 1), and it does not move `last_used_at` (part 2, decision 9).

Reason: the rulings, and one method on the object that already names the session.

### 2. The answer is a frozen `Rewind` of keyword fields, so that later parts add fields with defaults

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class Rewind:
    before_turn: str   # the turn id given
    turns: int         # turn rows removed
    stamps: int        # stamp rows removed
```

- **`turns` and `stamps` are the row counts of the two deletes** (decision 3). `turns` is at least 1, the named turn; `stamps` may be 0.
- **It lives in `src/vfs/session_records.py`** and is exported from `vfs`. Reason: part 10's field `files: Result | None = None` needs `vfs.results`, which `session_records` imports (part 2, decision 8) and `vfs.turns`, which imports the standard library alone (part 6, decision 21), may not.
- **Part 10 adds `files`, and the spec that builds the job adds `jobs: int = 0`,** each with a default, in either order of landing: `kw_only` lets a defaulted field follow any other. `jobs` is not added now: a field always 0 is a promise nothing keeps.

Reason: the source's `NamedTuple` (its decision 12) is unpacked by position, so a field added would move the later ones; a keyword dataclass is not.

### 3. A rewind is one `commit` of four statements, after a check that sends none

The steps, for a handle whose `SessionRef` is `ref`:

1. `check_turn_id(before_turn, op="rewind")`. A refused id sends nothing.
2. One `store.commit` whose function is `rewind_turns(store, transaction, ref, before_turn) -> Rewind`, in `src/vfs/kernel_store/turns.py`:

| Step | Statement | Binds | Plan, run on both engines |
|---|---|---|---|
| (a) the hold | `SELECT session_key FROM vfs_sessions WHERE owner_id = :o AND id = :i AND removed_at IS NULL FOR UPDATE` | 2 | one probe of `uq_vfs_sessions_owner_id`; on Postgres `LockRows` over it, 4 buffers |
| (b) the cut | `SELECT number FROM vfs_session_turns WHERE session_key = :k AND turn_id = :t` | 2 | one probe of `uq_vfs_session_turns_id` |
| (c) the jobs | no statement in this part; the place where the job spec calls `cancel_session_jobs(transaction, k, from_turn=n, reason=REWIND_CANCEL_REASON)` | | |
| (d) the stamps | `DELETE FROM vfs_session_stamps WHERE session_key = :k AND turn_number >= :n` | 2 | the primary key's prefix `session_key`: every stamp of the session is visited |
| (e) the turns | `DELETE FROM vfs_session_turns WHERE session_key = :k AND number >= :n` | 2 | a range of the primary key: only the removed rows are visited |

- **No row at (a)** raises the class of `vfs.not_found` with part 2's words, "the session is not stored: it was removed or it expired; make it again with fs.session". **No row at (b)** raises decision 9's refusal. Either way nothing is removed.
- **(d) is `remove_stamps_from(store, transaction, session_key, number) -> int`** in `src/vfs/kernel_store/stamps.py`, and (e) `remove_turns_from(...)` with the same arguments in `src/vfs/kernel_store/turns.py`. Each returns its row count. The stamps go first, the order of `SESSION_CHILDREN` (part 2, decision 14).
- **No list, no chunk.** Every statement binds two values whatever the session holds, so no engine's cap on binds or `IN` lists is reached.
- **One transaction.** Reason: no reader sees a turn without its stamps or stamps of a turn that is gone, and a rewind that fails removes nothing and can be asked again. The rows are bounded by one session; run, a session of 10,000 turns and 100,000 stamps, twice part 5's bound, was removed in one commit on both engines ("Cost").
- **`vfs_sessions` is not written,** so the counter keeps every removed number from being given again.
- **Neither a drain nor a discard is sent.** Reason: decision 7 drops at its flush every row written behind for a removed turn, in any process; a drain would reach this process alone and make the rewind wait for its buffer. This departs from the letter of rule 7 of the kernel store's rules (`kernel-store.md:166`); what the rule asks to be stated is that a row of any buffer or of the flush in flight that names a removed turn is dropped when it lands, and one that names a kept turn is stored.
- **A retried try runs from (a) again.** A commit in doubt leaves the store's fact (`core.py:181-210`); asked again, the rewind removes the rows or is refused by decision 9, which says the first one landed.

Reason: the source's decision 12, with the hold of decision 4 in place of its unlocked `find`, and without its drain.

### 4. The hold takes the session's row `FOR UPDATE`, so every writer of the session's records is ordered against the rewind, and no read waits

- **On Postgres the hold ends `FOR UPDATE`.** `resolve` takes the row `FOR KEY SHARE` (part 2, decision 8), and of the row locks only `FOR UPDATE` conflicts with `FOR KEY SHARE`; `FOR NO KEY UPDATE` does not. Every writer of a session's records resolves it in its own transaction, by part 2's dead-key rule, so every one of them is ordered against a rewind of that session: it commits before the rewind's hold returns, or it waits until the rewind commits.
- **On SQLite the hold is a plain read.** `FOR UPDATE` is not rendered there, and the `commit` began `BEGIN IMMEDIATE`, which is the root's one writer. Run: while a rewind was open, a second writer that allowed no wait was refused "database is locked", and a plain read on a third connection returned at once with the rows from before the rewind.
- **Run on Postgres, with a lock timeout of 500 ms, while a rewind was open:** `resolve` of the session (what a stamp flush, a trim, a forgetting, a stored `start_turn`, a shell store and a fork take), the take of a turn number, the touch, the close of a removal and a second rewind's hold each "waited"; a plain read of the session's row, a read of its current stamps (which returned the stamps from before the rewind), the read of a line's state, the guard's read of decision 8, and `resolve` and a stamp upsert of another session each "did not wait".
- **The lock is held for one commit of four statements.** Reason: AGENTS.md, "A read never waits on a writer" and "A lock other callers need is held for the length of a commit": only writers of the one session wait, and only for that commit.
- **No ring.** The rewind takes no lock before the hold, so it holds nothing while it waits; a flush that resolved many sessions and waits at this one holds no row the rewind needs.
- **On the generic floor** the hold renders no lock, and its order against a flush is not proved ("Not checked").

### 5. What a rewind removes, and what it keeps

| Record | After `rewind(before_turn=t)` with `t` numbered `n` |
|---|---|
| a turn numbered `n` or more | removed, with the shell state it held |
| a turn numbered below `n` | kept, with its state |
| the ground row, number 0 | kept |
| a stamp of a number `n` or more | removed |
| a stamp of a number below `n`, 0 included | kept |
| `turn_counter` | kept: the next turn takes a number above every removed one |
| a waiting job of a number `n` or more | cancelled, by the job spec (decision 10) |
| a running job | not touched |
| the call log's rows of removed turns | kept, with their turn ids and numbers |
| part 9's records of changes on the mount | kept, with their numbers, and no statement is sent to a mount |
| every file | as it is |

- **Number 0 is never touched.** Part 6's decision 8 puts 0 below every turn, and `n` is at least 1. Run: after a rewind before `msg_3`, the ground row's state and the two stamps under 0 were left.
- **The shell needs no statement.** A line reads the nearest stored state at or below its number (part 6, decision 11), so a line of a new turn reads the highest kept state, or the ground row's, or `START_STATE`. Run on both engines: turn 2 stored `/two`, turn 4 `/four`; after a rewind before `msg_3`, a line of turn 5 read `/two`.
- **The call log is not rewritten:** it records what was asked, not what a session remembers. **Part 9's records stay** for part 10, which reads them by `turn_number >= n`.

Reason: the overview's ruling 13, kept in force by the plan ("Rulings in force"): "A rewind restores what earlier turns saw". Removing the rows of the removed turns leaves each path's earlier stamp and each earlier state, and nothing is rebuilt.

### 6. After a rewind, a path's current stamp is the one the kept turns left

Part 5's `current_stamps` takes the row of the highest turn number among the rows that remain. Run on both engines, in a session of four turns and stamps under 0, before and after a rewind before `msg_3`:

| Path, and what it was shown | Current before | Current after |
|---|---|---|
| `a.md`: turn 2 at `v2a`, turn 4 at `v4a` | `v4a` | `v2a` |
| `b.md`: turn 4 alone | `v4b` | no stamp: the next change is sent as written |
| `c.md`: under 0 alone | `v0c` | `v0c` |
| `d.md`: under 0 at `v0d`, turn 3 at `v3d` | `v3d` | `v0d` |
| `e.md`: turn 1 at `v1e`, forgotten (null) in turn 3 | null | `v1e` |
| `f.md`: turn 3 alone | `v3f` | no stamp |

- **A forgetting in a removed turn goes with it** (`e.md`), and a file a removed turn changed is refused `vfs.conflict.changed` at its next change until it is read again (`sessions-and-turns.md:115`).
- **The table holds under either answer to part 5's open H1.** Its proposed fix deletes a path's rows above the number it writes, so the highest row is the last written; a rewind removes rows by number and writes none, so what it leaves is what the kept turns left in either design.
- **It holds only because no stamp of a removed turn is ever stored** (decision 7). Run: had a flush stored one after the rewind, the current stamp of `a.md` would have been it, `v3a-late` on SQLite and `v4a-late` on Postgres.

### 7. No record is stored under a dead number: the test is applied where each record is written, and nowhere else

**Decided 2026-12-12** (the plan's ruling 1: vfs keeps every piece of a session's state, and a host passes ids and nothing else). Part 6's decision 9 gives the test; this part puts it in each statement that writes under a turn's number.

| Where | What is added | What it does for a dead number |
|---|---|---|
| part 5's `write_stamps`, the flush of `STAMPS` | after `resolve`, one read of the live numbers among the rows' `(session_key, turn_number)` pairs above 0, `live_numbers(store, transaction, pairs)` | the row is dropped, as a row with no key is |
| part 5's `forget_beneath` | `turn_is_live(tables, :k, :n)` in its `WHERE` | nothing is written |
| part 6's shell store | nothing: `UPDATE … WHERE number = :n` matches no row | nothing is stored, and the line is warned (decision 8) |
| part 5's guard, a change through a handle in a turn | the handle's number and the numbers of the waiting rows it would use are tested in its one `query` (decision 8) | the change is refused; a waiting row of a dead number is passed over |
| the job spec's insert and each update into `interrupted` | its decision 5's predicate, in a transaction that resolved the session | the job is not stored as waiting |

- **`live_numbers`** is `SELECT session_key, number FROM vfs_session_turns WHERE (session_key, number) IN ((:k1, :n1), …)`, in `src/vfs/kernel_store/turns.py`, the pairs cut by `store.key_chunks(pairs, width=2)`. A flush holds at most `FLUSH_ROWS` rows, so it is one statement. Number 0 is never sent: it is live with or without a ground row. Run: on SQLite one probe of the primary key's covering index for each pair; on Postgres, 1,024 pairs of one session read 1,024 rows by a bitmap scan of the primary key, 2,099 buffers.
- **The flush cannot be passed by a rewind.** It reads the live numbers after `resolve`, in the same transaction. Run on Postgres, both orders: a flush that resolved first and stored a stamp of turn 4 made the rewind wait, and the rewind then removed that stamp; a flush that began while a rewind was open waited at `resolve`, then read `(2005, 2)` alone as live, stored its rows of turn 2 and of 0, and dropped its row of turn 4. In both, no stamp of number 3 or more was left.
- **The forgetting's test, run:** on SQLite it wrote 0 rows under the removed number 3 and 4 under the live number 2; on Postgres its `EXISTS` was one index-only probe.
- **`current_stamps` gains no test, and no read does.** No dead row is ever stored, so a read need not look for one. Reason: about three calls in four are reads, and a test on each would be a second probe on every lookup to find rows that cannot be there.
- **The trim is not changed.** It deletes and writes nothing.
- **Part 9's records and the call log are not tested.** A change's record is written in its own transaction on its mount, which cannot read the kernel store (part 6, decision 8's reason), and part 10 selects it by number, which belongs to nothing else; a call's row is history.
- **The job spec must resolve the session in the transaction that stores a waiting job,** as part 2's dead-key rule already requires of every write under a session's key. Reason: its predicate alone reads at READ COMMITTED and could pass a rewind that has not committed; with `resolve`, the store waits for the rewind as a flush does.

Reason: the source's decision 8, and part 6's review M1, which asks the part that owns it to name the statement. A record stored under a dead number would come back as the current one wherever no later turn wrote that path, which is what ruling 13 rules out.

### 8. A handle in a removed turn reads as before, and every change through it is refused `vfs.not_found`

Part 6's decision 7: the handle's turn does not change when its turn is removed. Its holder learns at its next change.

- **A read is served.** It sends no statement for this part, as part 5 has it. Its stamps name a dead number and are dropped at the flush (decision 7).
- **A change is checked in the guard's one `query`.** For a handle whose number is above 0, step 3 of part 5's guard (its decision 6) replaces `find` with `find_in_turn(store, transaction, ref, number) -> tuple[int | None, bool]`, in `src/vfs/kernel_store/turns.py`:

```sql
SELECT s.session_key,
       EXISTS (SELECT 1 FROM vfs_session_turns t WHERE t.session_key = s.session_key AND t.number = :n)
FROM vfs_sessions s
WHERE s.owner_id = :o AND s.id = :i AND s.removed_at IS NULL
```

- **Run on both engines:** one probe of `uq_vfs_sessions_owner_id` and one index-only probe of the turns' primary key. On SQLite a handle left in turn 3 read `(1, 0)`, one in turn 2 `(1, 1)`.
- **It is sent for every change through a handle whose number is above 0,** also when step 2 found every path waiting and when `write_guard` is `False`. A handle under 0 sends what part 5 sends. Reason: a change through a removed turn is refused whatever the buffer holds, and a handle under 0 has no turn to lose.
- **Waiting rows of other numbers.** When step 2 would use a waiting row whose number is above 0 and is not the handle's own, the same query sends `live_numbers` for those pairs. A path whose latest waiting row names a dead number is read by `current_stamps` in the same query, as if nothing waited. Reason: a row written behind for a removed turn must not decide a change any more than it may be stored.
- **The refusal.** When the turn is not live, the change returns a failed result with one error, and nothing is dispatched:

```python
classified(ErrorKind.not_found, None, detail="the turn this handle is in was removed by a rewind; nothing was changed; start the turn of the message being answered")
```

  It carries no path, because no entry is missing.
- **No error kind is added,** by the overview's "Error kinds": a turn that does not exist is `vfs.not_found`, "with no new kind". The kind's hint speaks of paths, so the detail says what to do. Reason: parts 2 and 6 answer every missing record of a session the same way, and a child kind with its own hint can be added later without changing the parent a program reads.
- **A batch is one call** and is refused whole.
- **A line of a removed turn runs.** Its reads are served and each change in it is refused as above; the shell prints "No such file or directory" for it (`invocation.py:56-57`), and the `Run`'s facts carry the detail. When the line ends having changed its directory or a variable, part 6's store matches no row, nothing is stored, and the `Run` gains one warning, `classified(ErrorKind.not_found, None, detail="the shell's directory and variables were not kept: a rewind removed this turn")`. Its next line starts from the nearest kept state.
- **`session.turn` is left as it is on every handle, the rewinding one included.** Reason: set to `None`, the handle would file its next work under 0, where no rewind reaches it, and its changes would go through silently on a line the user threw away; the refusal tells the host to start the turn it is answering.
- **A change checked live in the instant before a rewind commits** goes through (decision 12).

Reason: the source's decision 8. Without the refusal such a change is sent as written and leaves stamps that are dropped again, and the caller is told nothing.

### 9. A rewind to a turn the session does not have is refused `vfs.not_found`, and nothing is removed

- **The turn is not there at (b)** of decision 3: the call raises `NotFoundError` through `exception_for_kind`, with one error `classified(ErrorKind.not_found, None, detail="this session has no turn of that id: it was never started, or a rewind removed it; nothing was rewound")`. The transaction ends with no write, and the hold is released at its end.
- **The id is not repeated,** by part 2's decision 2: an argument is named, never its value.
- **A turn an earlier rewind removed is one the session does not have** (run on Postgres, decision 12). Another owner's session of the same id is another session, so the caller is answered about its own session: this refusal, or part 2's words when it is not stored.
- **An id that breaks the rule** is refused `vfs.invalid` before any statement, and one that is no `str` raises `TypeError` (part 6, decision 4).

Reason: the source's decision 14. A mistyped id must never pass as a rewind that did nothing, or the host believes the session forgot what it still remembers.

### 10. A rewind cancels the session's waiting jobs of the removed turns, and the spec that builds the job carries it out

The job is not built (the plan, part 7's row and its "Scope"). This part states the rule and leaves the code to the job spec.

- **In the rewind's one transaction, at step (c),** every job of the session waiting at a number `n` or more is cancelled by `cancel_session_jobs(transaction, k, from_turn=n, reason=REWIND_CANCEL_REASON)` (the job spec, decision 35). The answer gains its count as `jobs`.
- **`REWIND_CANCEL_REASON: Final = "the session was rewound to before the turn this job was made in"`,** in `src/vfs/turns.py`, added by the job spec with its first caller. Reason: the job spec names it as this spec's constant, and a constant with no caller is dead code.
- **A job of a kept turn, or under 0, stays waiting.** A running job is not touched; if it stops again, the job spec's decision 5 ends it cancelled with the same reason.
- **A job stored as waiting in the instant around the rewind** resolved the session first, so the rewind waits and cancels it, or resolves after and is not stored (decision 7).

Reason: the plan gives this part "what it does to waiting jobs", and the job spec's decision 35 gives the call. A question put for a message the user threw away must not be answered later on the line that replaced it.

### 11. A rewind cannot be undone

- **The rows are deleted, not hidden,** and the counter is not lowered. A removed turn's id may be started again as a new turn with a new number (part 6, decision 6).
- **To keep the old line, fork first** (part 8): the fork holds its own copies of the turns, stamps and states.
- **No undo is offered.** Reason: an undo would keep the removed rows under a mark that every read of a stamp, a turn or a state filters on, for a rewind rarely taken back; the source cites a stored revert state at 78% of one coding agent's database (its decision 13). A fork costs one call, made only when the line is wanted.

Reason: the plan gives this part "that it cannot be undone", and the source's decision 13.

### 12. What a call racing a rewind sees

"Run" marks a case the probe ran on Postgres, the two calls on two connections. On SQLite every case is ordered by the one writer.

| Racing call | Order | What happens |
|---|---|---|
| `start_turn` of a new id | commits before the hold | its turn is in the range and is removed. Run: a rewind before `msg_3` behind a committed start of `msg_5` removed 3 turns |
| `start_turn` of a new id | begins while the rewind is open | waits at `resolve`, then takes a number above the old counter and is kept. Run: `msg_5` stored as number 5 beside 0, 1 and 2 |
| `start_turn` that carries on a turn the rewind removes | its read runs first | the handle is put in that turn with no write, and its changes are refused (decision 8) until a `start_turn` stores the id again |
| a flush of stamps of a removed turn | resolved before the hold | the rewind waits, then removes what it stored. Run |
| a flush of stamps of a removed turn | after the rewind | rows of dead numbers dropped, the rest stored. Run |
| a forgetting beneath a directory | either order | before, its rows are removed; after, `turn_is_live` writes nothing (run on SQLite) |
| a line of a removed turn storing its state | resolved before the hold | the rewind waits, then removes the row with the state |
| a line of a removed turn storing its state | after the rewind | 0 rows matched (run on both engines); the line is warned |
| a change through a removed turn | its guard reads after the commit | refused, nothing dispatched |
| a change through a removed turn | its guard read the turn live before the commit | dispatched; its stamps are dropped; its record on the mount names the dead number. A rewind cannot wait for every process, and vfs keeps no record that a call is running |
| a read of any kind | any | served, never waiting (run) |
| a second rewind | while the first is open | waits, then reads the cut afresh. Run: before `msg_3` behind before `msg_2` was refused by decision 9; before `msg_2` behind before `msg_3` removed 1 more turn and its stamp |
| a removal | the close first | the hold waits, then finds no live row: part 2's words. Run |
| a removal | the rewind first | the close waits, then closes; the reclaim removes the rest. Run |
| a fork | resolved its source first | the rewind waits. Run: the fork read 4 turns, then 7 stamps of turns, all from before; the rewind then removed 5 stamps and 2 turns |
| a fork | after the rewind | copies the kept turns, by part 8, which takes its source through `resolve` |
| a touch of `last_used_at` | while the rewind is open | waits for the commit on the store's task. Run |
| any call of another session | any | not ordered. Run |

- **Two windows remain, and each is named.** The change of the tenth row; and part 5's coarse key: when two turns stamp one path inside one flush interval the buffer keeps the later turn's row alone (part 5, decision 4), so after a rewind of the later turn the path holds the stamp before both, or none, and its next change is sent as written or refused once. Neither stores a dead row.
- **The source's two-rewind rule is kept:** the turns left are those below the earlier cut.

Reason: the source's decision 15, with a hold in place of "takes no lock before it reads". A rewind waits only for a writer of its own session, for one commit, and makes only writers of its own session wait.

### 13. What each call returns and raises

| Call | Returns | Raises |
|---|---|---|
| `session.rewind(before_turn=t)` | `Rewind` | `TypeError` for a `before_turn` that is missing or no `str`; `ValidationError`, `vfs.invalid`, for an unlawful id; `NotFoundError`, `vfs.not_found`, for a session that is not stored and for a turn it does not have; `VFSError` with the store's fact |
| a change through a handle in a removed turn | a failed result | nothing: one error `vfs.not_found`, nothing dispatched |
| `session.cli(line)` in a removed turn | `Run` | nothing new; changes refused, one warning when its state is not kept |

Each kind is raised as the class `exception_for_kind` maps it to (`exceptions.py:90`), carrying a result with the one fact, as part 2's decision 16 has it. The store's fact is `KernelStoreUnavailable.error`. A closed synchronous facade raises `RuntimeError` from `_await`, as today. No error kind is added.

### 14. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/session_records.py` | `Rewind` |
| `src/vfs/kernel_store/turns.py` | `rewind_turns`, `remove_turns_from`, `live_numbers`, `find_in_turn` |
| `src/vfs/kernel_store/stamps.py` | `remove_stamps_from`; `write_stamps` drops rows of dead numbers; `forget_beneath` takes `turn_is_live` |
| `src/vfs/session_guard.py` | step 3 sends `find_in_turn` for a handle in a turn, and `live_numbers` for waiting rows of other numbers; the refusal of decision 8 |
| `src/vfs/shell/host.py` | the warning of decision 8 when part 6's store matches no row |
| `src/vfs/base.py` | the private coroutine `_rewind(ref, before_turn)`, which checks the id and calls `store.commit`; no statement |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | `rewind` |
| `src/vfs/__init__.py` | `Rewind` exported |

No statement of this part is in `vfs.base` or `vfs.session`, by rule 2 of the kernel store's rules. `vfs.kernel_store.turns` imports `vfs.session_records` for `Rewind`, which sits below the kernel store (part 2, decision 8). No table changes, so `KERNEL_FORMAT_VERSION` does not move.

## Cost

Against the reference deployment: about 3,500 sessions and 14,000 turns a day, about 43 calls a session, and about 37,500 changes among 150,000 verb calls (part 6 and part 5, "Cost").

- **The rate of rewinds is an assumption.** No public measurement of how often a chat user edits or regenerates a message was found. Taken as one rewind for every ten turns at most: 1,400 a day, about 700 an hour at a peak four times the mean, about 0.2 a second.
- **Per rewind:** one `commit` of four statements of two binds each, and the job spec's one update when it lands. 1,400 rewinds are 5,600 statements a day.
- **Rows, a session of 4 turns,** run: a rewind before `msg_3` removed 5 stamps and 2 turns, visiting the session's 9 stamps by the key's prefix and its 2 turns by a range; 4 and 3 buffers on Postgres.
- **Rows, a session of 10,000 turns and 100,000 stamps,** run on both engines in a table of 200,009 stamps and 30,005 turns. Before its last turn: 10 stamps and 1 turn removed, and all 100,000 of the session's stamps visited, because the key holds the path before the turn: about 400,100 virtual machine steps on SQLite, 1,472 buffers by the primary key on Postgres (whose planner chose a sequential scan, this session being half the table). Before its first turn: 99,990 stamps and 9,999 turns in one commit of 38 to 56 ms on SQLite and 55 to 70 ms on Postgres on one machine (research, not asserted). That session is twice part 5's bound; a session at the bound holds about 53,600 stamps, and one of 43 calls tens.
- **The removal costs the session's stamps, not the removed ones.** Stated as the profile, not a cap: the direction, if rewinds of sessions near the bound become common, is an index on `(session_key, turn_number)`, which visits only the removed rows at one more index entry on every stamp written. Stamps are written about a hundred times as often as a session is rewound, so it is not made here.
- **Per flush of stamps:** one more read, `live_numbers`, of at most 1,024 pairs, one primary-key probe each (2,099 buffers for 1,024 pairs on Postgres), sent only when a row names a number above 0.
- **Per change through a handle in a turn, 37,500 a day at most:** the guard's `find` gains one index-only probe; where part 5 sent no statement, one query of one statement is sent. A handle under 0 costs what part 5 costs.
- **Per read, per index visit, per batch and per corpus: nothing.** A 10,000-file write through a handle in a turn is one call and one probe.
- **Per lock.** The hold locks one session's row for one commit of four statements: about 70 ms at most, measured for a session twice the bound; a session of tens of stamps visits tens of rows. Only that session's writers wait (decision 4); a stamp flush holding a row of it is the store's one flush task in that process, so every kind that flush carries waits with it. No read waits (run). On SQLite the rewind is the root's one writer for its commit, as every `commit` is, and readers do not wait under WAL (run).
- **The declared budgets.** No statement binds more than three values but `live_numbers`, whose pairs are cut by `key_chunks(width=2)`: at most `FLUSH_ROWS` in a flush, and a change's paths in the guard.

## Left as it is

- The handle's verbs and `Run`; `turn_counter` and everything under 0; `current_stamps`, the trim and part 5's bound; the call log; part 9's records and every file; `MANAGEMENT_METHODS`; `last_used_at`.
- **The kind `STAMPS` and its coarse key,** part 5's; decision 12 names the window it leaves.

## Tests

Each is written before the code and seen failing. `tests/kernel_store/` runs on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; the nodes named "Postgres leg" run there alone. No test reads a clock: the store's clock is set, two connections are held in order by events, and statements, rows and waiting locks are counted.

- `tests/kernel_store/test_rewind.py::test_a_rewind_is_one_commit_of_four_statements_of_two_binds_each`, statements and binds counted; `::test_a_rewind_removes_the_named_turn_and_every_later_one_and_keeps_the_earlier`, turn rows counted; `::test_a_rewind_removes_the_stamps_of_the_removed_turns_and_keeps_the_rest`; `::test_a_rewind_keeps_the_ground_row_and_every_stamp_under_zero`; `::test_a_rewind_before_the_first_turn_removes_every_turn_and_keeps_number_zero`; `::test_a_rewind_leaves_the_counter_and_the_next_turn_takes_a_number_above_every_removed_one`; `::test_a_rewind_leaves_every_other_sessions_rows`.
- `::test_a_rewind_reports_the_rows_it_removed`, the two counts of `Rewind` against the rows counted before and after.
- `::test_a_rewind_to_a_turn_the_session_does_not_have_removes_nothing_and_is_not_found`, the words compared and every table counted unchanged; `::test_a_rewind_to_a_turn_an_earlier_rewind_removed_is_not_found`; `::test_a_rewind_of_a_session_that_is_not_stored_is_not_found_with_part_twos_words`; `::test_an_unlawful_turn_id_is_refused_before_any_statement`, statements counted at 0.
- `::test_the_current_stamp_of_each_path_after_a_rewind_is_the_kept_turns`, parametrized over the six rows of decision 6.
- `::test_a_line_of_a_new_turn_after_a_rewind_starts_from_the_last_kept_state`, and `::test_a_rewind_that_keeps_no_state_leaves_the_ground_rows_state`.
- `::test_the_removal_of_a_sessions_stamps_reads_the_primary_key`, by the plan on both engines; `::test_a_rewind_of_ten_thousand_turns_and_a_hundred_thousand_stamps_is_one_commit`, marked `slow`, statements counted at four and rows removed counted.
- `tests/kernel_store/test_stamps.py::test_a_flush_drops_a_stamp_of_a_removed_turn_and_stores_the_rest`, rows counted; `::test_a_flush_of_stamps_under_zero_sends_no_read_of_live_numbers`, statements counted; `::test_a_flush_reads_the_live_numbers_of_a_thousand_and_twenty_four_rows_in_one_statement`; `::test_a_forgetting_under_a_removed_turn_writes_nothing`; `::test_a_stamp_of_a_removed_turn_put_before_a_rewind_and_flushed_after_it_is_not_current`, the test part 6's review asks for, with two stores on one database.
- Postgres leg, in `tests/kernel_store/test_rewind.py`: `::test_a_rewind_waits_for_a_flush_that_resolved_the_session_and_then_removes_its_rows`, and `::test_a_flush_begun_while_a_rewind_is_open_waits_and_drops_the_removed_turns_rows`, each seen as a waiting row lock in `pg_locks`; `::test_a_start_turn_begun_during_a_rewind_waits_and_is_kept`; `::test_a_start_turn_committed_before_the_hold_is_removed`; `::test_a_second_rewind_waits_and_is_refused_or_removes_more`; `::test_a_rewind_behind_a_close_is_not_found`, and `::test_a_close_waits_for_a_rewind`; `::test_a_fork_that_resolved_its_source_is_not_cut_by_a_rewind`, once part 8 is on `dev`; `::test_no_read_of_the_session_waits_for_a_rewind`, a plain read, the current stamps, a line's state and the guard's read each returning while the rewind is open, the waiting locks counted at 0; `::test_a_call_of_another_session_does_not_wait_for_a_rewind`.
- `tests/base/test_session_rewind.py::test_a_change_through_a_handle_in_a_removed_turn_is_refused_and_nothing_is_dispatched`, the router's calls counted at 0 and the words compared; parametrized over every op of `WRITE_GATED_OPS` a handle forwards; `::test_a_change_is_refused_with_the_guard_off_and_with_every_path_waiting`, statements counted at one query; `::test_a_read_through_a_handle_in_a_removed_turn_is_served_and_its_stamps_are_dropped`; `::test_a_change_through_a_handle_under_zero_sends_what_part_five_sends`, statements counted; `::test_a_waiting_stamp_of_a_removed_turn_does_not_fill_a_precondition`; `::test_the_handles_turn_is_left_as_it_is_and_a_start_turn_makes_its_changes_pass_again`; `::test_a_rewind_judges_no_right_leaves_no_call_and_does_not_move_last_used_at`; `::test_a_rewind_sends_no_statement_to_any_mount`, the mount's calls counted at 0.
- `tests/shell/test_session_lines.py::test_a_line_of_a_removed_turn_runs_its_reads_refuses_its_changes_and_warns_that_its_state_was_not_kept`.
- `tests/test_sync.py`: the twin of `rewind`, and the count at `:355` rising by one for it. `tests/test_package.py`: `Rewind` exported. `tests/test_session_records.py::test_a_rewind_takes_its_fields_by_keyword_only_and_is_frozen`.

## Scope

In: the files of decision 14; the test files named above; the pages under "What the docs must say".

Out:

- `files=` and `preview=`, what is put back, and the rewind's step for a policy: part 10.
- `fork`, and what a fork copies: part 8. This part relies on a fork's source being taken through `resolve` in the transaction that copies it.
- The job record, `cancel_session_jobs`, `REWIND_CANCEL_REASON` and the field `jobs`: the spec that builds the job.
- Which stamp of a path is current, and the kind's key: part 5.
- An undo of a rewind: none is made (decision 11).
- A shell command or an MCP tool that rewinds: none is made.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md),** "Rewind": `session.rewind(*, before_turn) -> Rewind`, with part 10's `files` and `preview` as additions; a cut before the first turn names it; what is filed outside every turn is kept; a handle left in a removed turn reads, and its changes are refused until it starts a turn; `Rewind` has `before_turn`, `turns` and `stamps`, and gains `jobs` and `files` from the parts that make them. "Refusals": the two `vfs.not_found` rows gain the words of decisions 8 and 9. "Choices Still Open" loses "Undo of a rewind": none.
- **[Rewind a Conversation and Put Its Files Back](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md):** every `before=` becomes `before_turn=`, and a short section shows a rewind without files, then `start_turn`.
- **Docstrings.** `AsyncSession.rewind` and `Session.rewind`: what is removed and kept, that it cannot be undone and a fork is how to keep the old line, that it changes no file, and what a handle in a removed turn is answered. `Rewind`: each field.

## Earlier decisions this reverses

- **The turns spec, decision 12:** the argument `before`, the `NamedTuple`, the drain of step 2, the unlocked `find` of R1 before the commit, `rewind_turns(transaction, session_key, n) -> tuple[int, int]`, and "the handle has no turn" after a rewind of its own turn. Decisions 1, 2, 3 and 8.
- **The same spec, decision 14:** a detail that repeats the session id and the turn id. Decision 9.
- **The same spec, decision 15:** "takes no lock before it reads", and a rewind before the first turn that leaves the shell at `/` and makes the next record a first turn. Decisions 4 and 5, with part 6's number 0.
- **The same spec, decision 8:** "A call whose every path had a stamp still waiting issues no statement, and is not checked", and a stamp of a dead turn "stored all the same". Decisions 7 and 8.
- **Part 6, decision 9's reason,** read as "a late record belongs to nothing": a late stamp is now never stored. Decision 7.
- **Part 5, decision 6:** step 3 sends `find`, and a change whose every path waits, or whose handle's guard is off, sends no statement. Decision 8, for a handle in a turn.
- **The planned API page:** `before`, and `Rewind.before`. Decisions 1 and 2.

## Not checked

- Nothing of `src/` was changed or run with this design. The probe sent each statement as text through `sqlite3` and `psycopg`, not through the kernel store or SQLAlchemy; that SQLAlchemy renders `with_for_update()` as nothing on SQLite and as `FOR UPDATE` on Postgres was not run here.
- The probe ran on Postgres 16 alone. `FOR UPDATE`, `FOR KEY SHARE` and their conflict are in every version vfs serves.
- `vfs_sessions` was built with the columns this part reads, not every column part 2 gives it.
- Postgres's plan for the stamps' delete of a session that is a small share of a large table was not run at that share; the four-turn session's delete used the primary key.
- That the shell prints "No such file or directory" with the path of the refused verb when its error carries no path was not run.
- The job spec's statements were not run: the job is not built.
- Of part 8, being written beside this part, only its probe's `resolve` of the parent was read. Part 10 was read from its source spec.
- The rate of rewinds is an assumption.
- The statements on an engine of the generic floor were not run.

## One line

`await session.rewind(before_turn=id)` takes the session's row for one commit of four statements, removes that turn and every later one with their stamps and shell states, keeps everything filed under number 0 and changes no file; no stamp of a removed turn is ever stored after it, a handle left in a removed turn reads and has its changes refused `vfs.not_found`, a turn the session does not have is refused `vfs.not_found`, waiting jobs of the removed turns are cancelled by the job spec in the same commit, and nothing undoes it.
