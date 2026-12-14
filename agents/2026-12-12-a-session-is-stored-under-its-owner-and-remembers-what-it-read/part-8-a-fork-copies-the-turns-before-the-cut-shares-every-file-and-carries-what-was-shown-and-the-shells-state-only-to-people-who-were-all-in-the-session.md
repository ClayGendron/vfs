# A fork copies the turns before the cut, shares every file, and carries what was shown and the shell's state only to people who were all in the session

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It was reviewed in one round, and [the review](reviews/2026-12-13-part-8-spec-review.md) holds each finding, its answer and the verdict of that round, "Not yet". It was amended the same day to answer it: H1, a pass or a removal that took on the fork's forming row before its opening freed and reclaimed the opened fork, is answered by [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md)'s seventh amendment, which decision 12 now cites instead of amending part 2; M1 by decision 7 and Cost, against [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md) as amended and committed at `e5452672`; L5 by part 2's decision 5, whose words decision 12 cites; and L1 to L4 and L6 in decisions 2, 9, 10, 11, 16 and 17, Cost and the tests. A second round found it fit to build with three write-ins, which are made: step 6's two frees are bounded by the `removed_at` the making wrote, decision 7 says what a keyed change sent again through the fork is answered, and step 2.6 cites the kernel store's own commit. Part 5's second amendment, at `c725a835`, made a stamp's `request_key` the request id of the caller and the key; Builds on and decision 7 follow it, and decision 7 now says that no change through the fork holds the parent's request id. After [the cross-part review](reviews/2026-12-13-cross-part-review.md) of 2026-12-13: step 5 never runs `open_session` again for a fork whose name was removed before its folder, and raises `vfs.not_found` (its M1); a test that needs part 7, 9 or 10 is written by whichever of the two lands second (its M4); part 2's term is formed (its L1); Builds on gives each part's present status and the decisions of parts 7 and 9 relied on (its L2); and decision 7 says where the root keeps no session folders (its L8). Nothing is built. It is part 8 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the turns spec](../2026-11-22-a-session-works-in-turns-and-rewinds-or-forks-at-one/spec.md), decisions 16 to 19 and the ruling of 2026-12-05 written at its line 830, and from [the session-row spec](../2026-12-06-a-sessions-row-is-kept-under-an-id-unique-across-the-file-system/spec.md), decision 17, under the plan's rulings 1, 2, 7, 9, 12, 19, 20, 22, 26, 31 and 32. It holds no open choice: every choice is decided below with its reason. Two probes were run for it: [what a fork sends and waits for on each engine](probes/part_8_what_a_fork_sends_and_waits_for_on_each_engine_output.md), by [this probe](probes/part_8_what_a_fork_sends_and_waits_for_on_each_engine.py), and [what step 6 frees after an opening whose answer was lost](probes/part_8_what_step_6_frees_after_an_opening_whose_answer_was_lost_output.md), by [this one](probes/part_8_what_step_6_frees_after_an_opening_whose_answer_was_lost.py). Part 2's probe for its seventh amendment ran a fork's opening against part 2's pass and removal: [what a free does to a row that opened](probes/part_2_what_a_free_does_to_a_row_that_opened_output.md).

## The outcome wanted

- A host branches a conversation with one awaited call on the handle of the session it branches from: `branch = await session.fork("thread-8", before_turn="msg_5")`. The new session holds every turn before `msg_5`, what the session was shown in them and where its shell stood. It shares every file with the old one.
- The same call carries a session to a changed set of people: `await session.fork("thread-7", audience=["ann", "bob", "cy"], actor="room-bot")`. The people are named the three ways `fs.session` names them, and the new owner may keep the id.
- People who were all in the old session get the whole of it. A set that holds anyone who was not in it gets the turns alone: no record of what was shown and no shell state.
- A fork never undoes, and is never undone by, the other session's changes to files. A rewind of the fork puts back only what the fork changed.
- A fork is bounded however long the session is: its statements copy rows in chunks of a fixed size, each its own short commit, and no read waits for any of them.

How it is seen: after `await session.fork("thread-8")` on a session of `ann` and `bob` that holds 4 turns, `await branch.turns()` lists the same 4 turns with the same ids and numbers, `branch.parent` is `SessionParent(owner_id="audience:1", id="thread-7", before_turn=None, number=5)`, and a `start_turn("msg_9")` on the branch is numbered 5; the same fork to `audience=["ann", "cy"]` lists the 4 turns and leaves `vfs_session_stamps` with no row under the new session's key.

## Builds on

- **Part 2 of this plan, fit to build at its seventh round (`1dbc4714`), not built.** Relied on: decision 2, the arguments of `fs.session`, their checks and words; decision 3, the owner id; decision 4, `vfs_sessions` with `life` and `uq_vfs_sessions_owner_id`; decision 5, `open_session`, whose step A reads a name with no lock and whose step B writes under the set's point with `upsert_rows(..., update=())` and reads the row by its name, and the refusal of a closing row; decision 8, `SessionRef`, `resolve`, `find`, `life_of`, and no row written under a dead key; decision 11, `SessionInfo`; decisions 12 and 13, the close, the free, the marker, the reclaim, `SESSION_CLOSE_GRACE` of one hour, and the pass that takes on a row closing past it, as amended in its seventh round: a row inserted closing and set live later is formed (part 2's term), each free tests `removed_at <= :closed_by`, the reclaim's free returns the keys it freed and only those are its round's markers, a removal whose free changes no row reads the row again and raises a retryable `vfs.unavailable` with no step 4 when its `id` is kept, `reclaim_markers` reads only `id IS NULL AND removed_at IS NOT NULL` and every delete of a marker carries that test, and the refusals of decisions 5 and 12 read "being made or removed"; decision 14, `SESSION_CHILDREN`; decision 16, how a managing call raises.
- **Part 3, fit to build at its second round, with its three Lows written in at `e55bb68f`, not built.** Relied on: decision 1, a folder is `/tmp/<owner's segment>/<id>`; decision 4, `session_folder` set by the rebuild door `in_session`; decisions 8 and 11, what a path beneath `/tmp` outside the call's folder answers, naming the caller's own folder; decision 12, the steps that make a folder for a session's life; decision 18, the owner of a keyed call's replay gains `session_folder`, so a keyed call sent through another session is another call; its Scope, which leaves to this part whether a fork starts with a copy.
- **Part 5, fit to build at its fourth round (`33bb6d2e`), not built; this part read it as amended at `e5452672` and `c725a835`.** Relied on, as committed at `c725a835`: decision 1, `vfs_session_stamps (session_key, path, turn_number, vid, request_key, held)`, keyed on the first three; the last two were added by part 5's amendment, which was its uncommitted working copy when this part was reviewed and is the table this part's copy names; decision 4, stamps written behind under the handle's scope, a lost stamp costing only the guard; decision 5, "The current stamp of a session and a path is the stamp stored last", each write under `n` deleting the path's stamps numbered above `n`, and "No stamp of a number that is not live is stored, and none is current"; decision 7, a keyed change sent again is filled with the `held` of a stamp that holds its request id, `request_id_of` of the caller's authority and the key; decision 11, `write_guard` is the handle's; decision 12, at most 16 MiB of stamps, charged 256 bytes a row beside its path and 64 for a request id, about 53,600 rows at the mean path; its Cost, which says the stamps a session holds are not measured and gives the bound instead; its Scope, which leaves the copy of stamps here.
- **Part 6, fit to build at its third round (`c725a835`), not built.** Relied on: decision 2, `vfs_session_turns (session_key, number, turn_id, shell_state, started_at)`, keyed on `(session_key, number)`, unique on `(session_key, turn_id)`; decision 3, `turn_counter`, never lowered; decision 4, `check_turn_id(id, *, op=)`; decision 7, the slot `_turn`; decision 8, number 0 and the ground row; decision 11, the shell state; decision 19, rule 4, "A branch into a new conversation is one `fork`".
- **Part 7, fit to build at its second round (`b156c7ce`, the review's verdict at `deaf207f`), not built.** Relied on: decision 4, the hold takes the session's row `FOR UPDATE`, which waits for `resolve`'s `FOR KEY SHARE`, so every writer of the session's records is ordered against a rewind; decision 6, after a rewind a path's current stamp is the one the kept turns left; decision 7, no record is stored under a dead number; decision 12, what a call racing a rewind sees; and that a rewind removes the turn it names and every later one.
- **Part 9, fit to build at its fourth round (`91200d6f`), and at its fifth of part 10's write-in (`30fd2f7c`), not built.** Relied on: decisions 7 and 8, a change through a session is filed under the life `life_of` returns before the storage is called and confirmed inside the change's transaction; decision 9, the record is read by the life.
- **The job spec, drafted.** [Its decision 35](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md): `fork` copies no row of `vfs_jobs`, and a job names its session by key.
- **The kernel store, built.** `query`, `commit`, `record_after`, `upsert_rows`, `delete_where` and `now` (`src/vfs/kernel_store/store.py:231`, `:243`, `:253`, `:298`, `:353`, `:223`). `commit` is cancellable (`store.py:243-251`); `record_after` runs each try to its end and never raises a store failure (`store.py:253-268`), through `run_to_its_end` (`src/vfs/storage/backends/database/attempts.py:151`). A failed try is run again from its first statement (`store.py:584-618`). `upsert_rows` sorts, chunks, and does nothing on a conflict when `update` is empty (`store.py:298-334`). `DESTROY_CHUNK` is 5,000 (`src/vfs/kernel_store/destroy.py:41`). The seams `kernel-store:before-try` and `kernel-store:before-commit` (`store.py:601`, `:606`) hold a test inside a try.
- **The handle and the authority, built.** `AsyncSession` (`src/vfs/session.py:50`), three slots (`:66`), refusing the anonymous caller (`:68-76`); its twin wraps one (`src/vfs/sync_session.py:34`, `:45`) through `_await` (`src/vfs/sync.py:972`). `Authority.system()` has no subject (`src/vfs/authority.py:253-255`); `MAX_SUBJECTS` is 64 (`authority.py:82`).

## Terms

- **Parent.** The session of the handle `fork` is called on. **Fork.** The session it makes.
- **Old people, `P`.** The parent's principal, its audience's members, or none for the system.
- **New people, `N`.** Those the fork is made for, named by `principal`, `audience` or `authority`, else the old people.
- **Cut.** The turn number below which the parent's records are copied. With `before_turn` it is the named turn's number; without it is the parent's `turn_counter` plus one.
- **Whole copy.** A fork whose new people were all among the old people. It is given the turn rows with their states, the ground row and the stamps below the cut.
- **Bare copy.** A fork whose new people hold anyone who was not among the old people. It is given the turn rows with no state, and nothing else.
- **Forming.** The fork's row from its insert to its opening: `removed_at` is set and `id` is kept, as part 2's closing row. No call finds it as a session.
- **Opening.** The one `UPDATE` that sets `removed_at` to null on a forming row. From its commit the fork is a session.
- **Chunk.** One `commit` of the copy, of at most `FORK_CHUNK` rows.
- **Lineage.** The four columns that name the parent and the cut.

## What the code does today

Checked at `63e83d8d`. `git diff 63e83d8d HEAD -- src/` is empty on the checkout this was written on.

- **No fork exists.** No `fork`, no lineage column, no copy.
- **No session is stored.** `build_kernel_tables` makes one table, `vfs_kernel_meta` (`src/vfs/models/kernel_rows.py:54-70`), with a `CheckConstraint` (`kernel_rows.py:67`); `KERNEL_FORMAT_VERSION` is 1 (`kernel_rows.py:27`).
- **A handle is made with no I/O and never changes.** `fs.session` is a plain function (`src/vfs/base.py:774-791`), and the docstring says "Nothing on a handle changes after it is made" (`src/vfs/session.py:59`).
- **The kinds a refusal takes exist.** `vfs.not_found`, `vfs.exists`, `vfs.invalid`, `vfs.conflict` and `vfs.unavailable` (`src/vfs/result_errors.py:118-155`). `exists` and `conflict` raise `WriteConflictError`, `invalid` raises `ValidationError` (`src/vfs/exceptions.py:72-87`), through `exception_for_kind` (`exceptions.py:90`).
- **The router's eight management methods** name no session (`src/vfs/ops.py:300-311`).
- **The published pages describe the earlier design.** [The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md) gives `session.fork(id=None, *, before=None)` "of the same owner", and says a changed set of people is "refused the id the conversation used" and carried over to a new id. So does [the guide](../../documentation/how-to/keep-a-session-for-each-conversation.md).

## The problem

A chat application branches a conversation from an earlier message, or a group chat gains or loses a person. The plan's ruling 1 makes vfs keep every piece of a session's state, so the branch must carry what the session remembered, and ruling 2 makes a fork the one way a session reaches a changed set of people.

Three things make this hard. Turns have no cap and stamps reach about 53,600 rows, so one transaction that copies them holds SQLite's one writer for as long as the copy takes. A fork to other people may show what the old people were shown to someone never in the room. And the parent is used while it is copied: a turn starts, a rewind removes turns, a removal ends it.

## Decisions

### 1. `session.fork` is awaited, names a cut, and names the new people as `fs.session` does

**Decided 2026-12-12** (the plan's rulings 2 and 7) **and 2026-12-13** (the plan's rulings 26, 31 and 32).

```python
async def fork(
    self, id: str | None = None, *,
    before_turn: str | None = None,
    authority: Authority | None = None,
    principal: str | None = None, audience: Sequence[str] | None = None,
    actor: str | None = None,
) -> AsyncSession: ...
```

- **`id`** is the fork's id: `None` makes one with `new_session_id()`, and a given id passes `check_session_id`. It may equal the parent's id when the new owner differs (ruling 2).
- **`before_turn`** names a turn of the parent, which is left out while every earlier turn is copied (ruling 7). It passes `check_turn_id(before_turn, op="fork")`. `None` copies every turn.
- **`principal`, `audience`, `actor` and `authority`** are part 2's decision 2, argument for argument and word for word, built into an authority by the private function `fs.session` uses, given `op="fork"`. `principal="p"` is `p` acting for itself or through `actor`; `audience=[...]` is those people through `actor`; `authority=` is a verified token or `Authority.system()`, with its own actor.
- **None of the three** means the handle's own authority: the same people and the same actor. The fork goes to the owner `fs.session` would find for them: the principal's id, or the oldest audience of exactly that set (part 2, decision 5).
- **Every argument is checked before any statement:** the id, `before_turn`, the people and the actor, then decision 2's rule. A refused argument sends nothing.
- **The returned handle** is made as `fs.session` makes one (part 2, decision 8; part 3, decision 12): the fork's `SessionRef`, the new authority with the fork's folder, the parent handle's `write_guard`, and no turn. A host that wants another guard calls `fs.session` for the fork's name.
- **The synchronous face** has `Session.fork(...)`, through `_await`, wrapping the handle by the private constructor its `session` uses.

Reason: the rulings. The guard is not an argument because it says how one program wants to be answered, not what the session is (part 5, decision 11).

### 2. A fork goes to people who share a person with the parent, the system's only to the system, and never onto its own name

Let `P` be the old people and `N` the new people, each a set of principal ids.

- **`N` equal to `P`, or sharing at least one id with it, is allowed.** Reason: the source's ruling of 2026-12-05, "the new owner must share at least one subject with the old": a conversation is carried on by someone who was in it.
- **The system's session forks only to the system.** `P` or `N` empty with the other not raises `ValidationError`, `vfs.invalid`, "a session of the system is forked only to the system, and no other session is forked to it". Reason: the system has no subject to share (`authority.py:253-255`), and an operator's session carried to a person, or a person's to the operator, is a change of plane no conversation asks for.
- **No shared person** raises `vfs.invalid`, "a session is forked only to people who share a person with it, and the people named share none".
- **The parent's own name.** `N` equal to `P` with the parent's id raises `vfs.invalid`, "a session is not forked onto its own name: give another id or other people", before any statement.
- **The old people must still be the stored ones.** For a parent of an audience, the read takes the audience's stored digest; when it differs from the digest of the handle's members, the call raises `WriteConflictError`, `vfs.conflict`, "the session's people changed after this handle was made; make the handle again with fs.session and fork again". The digest is read at step 1, again at the making, and again at the opening (decision 9), and a fork whose parent's digest moved after the making is ended by step 6 with the same refusal, since its later chunks may carry what was shown after a member left. Reason: this rule and decision 3 judge a set, and a set the store no longer holds is not one the parent is shared with.
- **The anonymous caller is never a target,** refused as `fs.session` refuses it. **No right is judged:** a fork touches vfs's own records and no file, and a person in `N` reaches each file through the fork as any call of `N` does.

Reason: ruling 2 and the source's decision 17. One shared person is enough, because a group chat that gains a person is the case the ruling was made for.

### 3. A whole copy goes only to people who were all in the parent; any other fork is given the turns alone

- **When every new person was an old person** (`N` is a subset of `P`, equal included, and the system's to the system), the fork is a whole copy: the turn rows below the cut with their shell states, the ground row, and every stamp below the cut.
- **When any new person was not an old person,** the fork is a bare copy: the turn rows below the cut with their ids, numbers and start times, each with a null state, and no ground row and no stamp.
- **Why the stamps and the state are held back.** A stamp names a path and the version shown; a state names a directory and exported variables, which may hold a token. Each tells what the old people did and saw, which a person outside `P` was never shown. Of the two readings, a fork to a shared set carries everything or only what the new people could already see, this part takes the one that shows less.
- **Why the turns go with a bare copy.** A turn row holds the host's own message id, a number and a start time; the host shows its messages to the new people itself, and the ids let a later `rewind(before_turn=...)` on the fork name the same messages.
- **What a bare copy costs.** Its shell starts as a new session's (part 6, decision 11), and its first change to a file is sent as written until something is read through it (part 5, decision 13).
- **A subset gains nothing.** Each person in `N` was in `P` and could already reach the parent, as every member reads every session of an audience (ruling 20).

Reason: the plan asks for the side that shows less, and ruling 20 makes membership of an audience the line inside which a session's state is shared.

### 4. A fork into an audience that already exists is a session of that audience, and its members read it as any other

**Decided 2026-12-12** (the plan's rulings 19, 20 and 22).

- **The fork goes to the oldest audience of `N`'s set,** made when the set has none, exactly as part 2's step B places a new session.
- **Every member of that audience reads the fork** as every session of it (ruling 20). By decision 3 a whole copy goes there only when every member was an old person, so no member reads of it what it could not read of the parent.
- **A member added later** reads the fork's copied stamps and state, as every other session's: adding a person is the deliberate act ruling 20 names.
- **A person in the old people and not the new** keeps the parent, whole, and reaches nothing of the fork: no call of theirs is a call of `N` (ruling 19), so no handle, turn or folder of the fork. Files outside `/tmp` are judged by grants, as before.
- **A person in the new people and not the old** reaches the fork and its folder, and none of the parent's: not its stamps, not its state and not its folder.

Reason: the rulings place a session by its people alone, and a fork is a session.

### 5. A fork to a name its new owner already holds is refused, and a name in the middle of a making or a removal is answered as busy

- **The name is read as `fs.session` reads it,** by part 2's step A for `N`: one principal's id, then every audience of the set.
- **A live session found** raises `WriteConflictError`, `vfs.exists`, "the new owner already holds a session of that id; nothing was forked". Its data is `{"owner_id": ..., "id": ..., "same_fork": bool}`. `same_fork` is true when its lineage names this parent and this `before_turn`, so a host that lost the reply to its own fork knows the fork stands. The words carry no value, since an id may hold any character (part 2, decision 14).
- **A forming or closing row found** raises `vfs.unavailable`, retryable, "a session of that name is being made or removed; fork again". A row closing for more than `SESSION_CLOSE_GRACE` is answered with part 2's words for it.
- **The data names no lineage of another session,** only whether it is this fork: the session found may be a fork of other people's conversation, and its parent's name is theirs.

Reason: the source's decision 16 never adopts a session that is there, since it may have gone its own way; the OpenAI Agents SDK once merged a second history into a branch name it accepted. Busy for a forming row keeps two forks of one name from both succeeding.

### 6. Copied turns keep their ids and their numbers, and the fork's counter starts at the cut less one

- **The cut.** With `before_turn`, the number of that turn of the parent; a turn the parent does not have raises `NotFoundError`, `vfs.not_found`, "the session has no turn of that id; nothing was forked", with the data `{"before_turn": ...}`. Without it, the parent's `turn_counter` plus one, read in the making. A parent with no turn has a cut of 1.
- **Copied rows are those with `number < cut`.** A whole copy reads `number > -1`, which takes the ground row; a bare copy reads `number > 0`.
- **A copied turn keeps its id, its number and its `started_at`.** Reason: a stamp names its turn by number, and kept numbers let a stamp be copied as it is; a host's message ids name the same messages in both sessions.
- **`turn_counter` of the fork is the cut less one.** Its first new turn is numbered the cut, above every copied row and every number the parent lost below it.
- **A turn the parent starts while the fork is made is not copied.** Its number is at or above the cut. Run on Postgres: a `start_turn` between the making and the copy took 10101 against a cut of 10101, was not copied, and the fork opened.
- **A fork of a fork** copies its parent's rows, among them the rows its parent was given, under the same numbers.

Reason: the source's decision 17, kept.

### 7. Stamps below the cut are copied with every column of their table, and no test of liveness is made

- **Every stamp of the parent with `turn_number < cut` is copied, with every column of `vfs_session_stamps` as part 5 leaves the table:** at `c725a835`, `session_key`, `path`, `turn_number`, `vid`, `request_key` and `held` (part 5, decision 1). `copy_stamps` builds its column list from the table's columns, with the fork's key in place of `session_key`, so a column part 5 adds before this part is built is carried with no change here. Reason: the guard reads `vid`, `request_key` and `held` together (part 5, decisions 5 and 7), and the stamp's `request_key` is the request id of the parent's caller and key, so it reaches only a change of that caller with that key. Through the fork no change is that caller where the root keeps session folders (part 3, decision 5): the request id is made of the caller's owner form, which part 3's decision 18 gives the session's folder, and a fork's folder is never its parent's, since a fork never takes its parent's name (decisions 2 and 14). So there every change through the fork is held to the stamp's `vid`. The two columns are carried as they stand all the same: they cost only their charge, and where the root keeps no session folders the call carries no folder and the request id is made without it, so they reach only a resend of the same caller and key, filled with `held`, which is the safe side.
- **What a keyed change sent again through the fork is answered.** Through the fork it is another call where the root keeps session folders (part 3, decisions 5 and 18): its body runs, and the storage's kept answer for the parent is not handed to it. Its request id is not the stamp's, so it is filled with the stamp's `vid`, the vid the parent's first send left, as any change through the fork is, and it runs a second time over what that send made. This is part 3's ruling for a keyed call sent through any session other than the one that made it: the key names one call of one session. A host that branches a conversation and sends a keyed change again through the branch makes a new change, and gives it a new key. Where the root keeps no session folders, the same caller's resend through the fork (the same actor, subjects and narrowing) holds the parent's request id, is filled with the stamp's `held`, and a keyed mount answers it from the parent's kept answer, as it would through the parent: the same caller and key, answered once. Another actor, or a fork to fewer of the parent's people, makes another request id, is filled with the stamp's `vid`, and runs as another call.
- **No test of liveness is made, because there is nothing to filter.** No stamp of a number that is not live is stored (part 5, decision 5; part 7, decision 7), so every stamp below the cut is of a live number or of 0. Under part 5's rule a path's rows rise in number in the order they were stored, so the fork's highest row of each path below the cut is the one the kept turns stored last, which is what a rewind of the parent to the cut leaves (part 7, decision 6). A fork at a turn and a rewind to it agree on every path.
- **The source filtered on liveness, and the filter is not carried.** Run on Postgres: with `EXISTS (SELECT 1 FROM vfs_session_turns ...)` a chunk of 5,000 stamps was planned over a sequential scan of 37,902 turn rows; without it the chunk read its 5,000 rows through the primary key. On SQLite the filter was a probe a row.
- **The bound is the parent's.** The parent holds at most 16 MiB of stamps (part 5, decision 12): about 53,600 rows at the mean path, and at most about 65,300 at the shortest, since each row is charged at least 257 bytes. A copy is at most 11 chunks of stamps at the mean path and 14 at the shortest.
- **Stamps waiting behind in this process are stored first.** The fork awaits `store.drain(parent_ref.scope)` before its first read. A stamp another process has not yet stored is not copied, and costs the fork the guard on one path (part 5, decision 4).

Reason: part 5's rule for the current stamp and its table, part 7's rule that no record is stored under a dead number, and the measured plan.

### 8. A whole copy carries each turn's shell state as it stands, a working directory in the parent's folder included

- **The state is copied with its turn row,** a whole copy's `shell_state` column as it is and a bare copy's null (decision 3). No value inside the JSON is rewritten.
- **A directory inside the parent's folder stays the parent's path.** A line of the fork that starts there is refused beneath `/tmp` by part 3's decision 8, and part 3's decision 11 adds the fork's own folder to the refusal's words. Reason: vfs does not rewrite a program's state, and the refusal says where to go.
- **A line of the parent that ends while the fork copies** stores its state on the parent's turn row by `record_after` (part 6, decision 11). The fork holds the parent as each chunk read it, so a fork of a turn in progress holds it as far as it had got, as the source's decision 17 said.

### 9. The fork is made in several short commits, around a row that no call finds until it is opened

**Decided 2026-12-12** (the plan's ruling 1): every piece of the fork's state is kept by vfs, in the kernel store, and the host passes ids.

`src` is the parent's key, `new` the fork's, `cut` decision 6's.

**Step 0, no statement.** Decision 1's arguments and decision 2's rule; then `await store.drain(parent_ref.scope)`.

**Step 1, one `query`, no lock: the read.** (1) `SELECT session_key, audience_key, turn_counter FROM vfs_sessions WHERE owner_id = :po AND id = :pid AND removed_at IS NULL`; no row raises part 2's `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session". (2) For a parent of an audience, `SELECT member_digest FROM vfs_audiences WHERE audience_key = :a` (decision 2). (3) With `before_turn`, `SELECT number FROM vfs_session_turns WHERE session_key = :src AND turn_id = :t` (decision 6). (4) Part 2's step A for the new name, one or two statements (decision 5). Two to five statements.

**Step 2, one `commit`: the making.** The fork's life is made with `new_session_life()` before the first try, so every try writes the same life. Part 2's step B, through one private function of `vfs.kernel_store.sessions` that `open_session` also calls. (1) `serialize_on(transaction, AUDIENCE_POINT + d)` for `N`'s digest; the system takes none. (2) Step A again for the new name, answered by decision 5. (3) The parent's row, its digest and the cut again; what this step reads is what the fork is made from. (4) The oldest audience of the set, or one made with its members. (5) `upsert_rows(transaction, sessions, [row], key=("owner_id", "id"), update=())` of the row forming: `removed_at`, `created_at` and `last_used_at` at `store.now()`, that `life`, `turn_counter = cut - 1`, and decision 13's lineage. (6) `SELECT session_key, life, removed_at FROM vfs_sessions WHERE owner_id = :o AND id = :id`: the row is the fork's when its `life` is the one written, and another life is answered by decision 5. A try the store runs again after a retryable failure was rolled back whole, so its read finds no row of this life or, after a rival, another's; a commit whose outcome is unknown raises a driver error at `transaction.commit()` (`src/vfs/kernel_store/store.py:607`), which is not among the states the store runs again, `40001` and `40P01` (`src/vfs/storage/backends/database/dialects.py:419`), and leaves as `KernelStoreUnavailable` (`store.py:618`); it is never run again, and is answered by step 6. Four to ten statements on SQLite, one more on Postgres.

**Step 3, chunks, each one `commit`: the copy.** Turns, then for a whole copy stamps. Each chunk sends four statements: (1) `SELECT session_key FROM vfs_sessions WHERE session_key = :new AND removed_at IS NOT NULL AND id IS NOT NULL`, ending `FOR KEY SHARE` on Postgres; no row means the pass took the row on, answered as step 4.3 answers it. (2) `resolve(store, transaction, [parent_ref])`; no key, or a key other than `src`, ends the fork by step 6 with part 2's `vfs.not_found`. (3) The last row copied, `SELECT number FROM vfs_session_turns WHERE session_key = :new ORDER BY number DESC LIMIT 1` or `SELECT path, turn_number FROM vfs_session_stamps WHERE session_key = :new ORDER BY path DESC, turn_number DESC LIMIT 1`. (4) The copy:

```sql
INSERT INTO vfs_session_turns (session_key, number, turn_id, shell_state, started_at)
SELECT :new, t.number, t.turn_id, CASE WHEN :whole = 1 THEN t.shell_state END, t.started_at
FROM vfs_session_turns t
WHERE t.session_key = :src AND t.number > :after AND t.number < :cut
ORDER BY t.number LIMIT :FORK_CHUNK

INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid, request_key, held)
SELECT :new, s.path, s.turn_number, s.vid, s.request_key, s.held
FROM vfs_session_stamps s
WHERE s.session_key = :src AND (s.path, s.turn_number) > (:after_path, :after_turn) AND s.turn_number < :cut
ORDER BY s.path, s.turn_number LIMIT :FORK_CHUNK
```

With no row copied yet, `after` is -1 for a whole copy and 0 for a bare one, and the stamps bind `('', -1)`. A table's copy ends with the first chunk that copies fewer than `FORK_CHUNK` rows, so an exact multiple ends with a chunk of none (run: 100,000 stamps took 21 chunks). They are built with `insert().from_select()` and `tuple_()`.

**Step 4, one `commit`: the opening.** (1) `resolve` of the parent, as in a chunk. (2) `SELECT (SELECT number FROM vfs_session_turns WHERE session_key = :src AND number >= :lowest AND number < :cut ORDER BY number DESC LIMIT 1), (SELECT number FROM vfs_session_turns WHERE session_key = :new ORDER BY number DESC LIMIT 1)`, `lowest` 0 for a whole copy and 1 for a bare one; two different numbers, and the fork ends by step 6 as decision 11 says. (3) For a parent of an audience, `SELECT member_digest FROM vfs_audiences WHERE audience_key = :a`; a digest other than the one step 2 read ends the fork by step 6 with decision 2's `vfs.conflict`. (4) `UPDATE vfs_sessions SET removed_at = NULL, last_used_at = :now WHERE session_key = :new AND removed_at IS NOT NULL AND id IS NOT NULL`; no row means the pass or a removal took the row on and freed it (decision 10), and the call raises `vfs.unavailable`, retryable, "the fork was ended before it was made; fork again". Three statements, four for a parent of an audience. The opening runs at most once: its commit is never run again when its outcome is unknown.

**Step 5: the folder and the handle.** Part 3's decision 12 with the fork's `SessionRef` and its life, both from the `OpenedSession` that `fork_session` returns (decision 17), through the private function the kernel's `session` also calls. A failure here leaves the fork standing and is raised; the next `fs.session` of the name makes the folder.

- **Where part 3's decision 12 would run `open_session` again, the fork does not.** Part 3's steps 4 and 6 run it again when the life read after step 1 or after the make is not the one handed to them, and raise "the session was removed while its folder was being made; call fs.session again" after a second run. For a fork, `open_session` is find-or-make: run after a removal of the fork's name, it would make an empty session with no turns and no lineage, and `fork` would return its handle; and those words tell a host to call `fs.session`, which does the same. So the private function is told not to run it again for a fork. When the life read is not the fork's, the fork ends any folder it made, by `delete_session_folder(folder, life=L)`, `L` the fork's life, and the slices, as part 3's step 6 does, and raises `NotFoundError`, `vfs.not_found`, with part 2's words, "the session is not stored: it was removed or it expired; make it again with fs.session" (part 2, decision 8). No session is made under the name, and part 3's decision 12 is otherwise run as it stands. Reason: a fork removed before its folder is gone, and a host that wants a session of that name makes it with `fs.session`, knowing it starts empty.

**Step 6: what ends a fork before its opening.** One `record_after` of the free, `UPDATE vfs_sessions SET id = NULL WHERE session_key = :new AND id IS NOT NULL AND removed_at <= :made_at`, then the refusal or failure is raised. `made_at` is the `removed_at` step 2 wrote, which the fork holds from before its first try. When the making's own commit raised or was cancelled, the fork holds no key, and step 6 frees by name and life: one `record_after` of `UPDATE vfs_sessions SET id = NULL WHERE owner_id = :o AND id = :id AND life = :life AND removed_at <= :made_at`, then the failure or the cancellation is raised. A row opened since, or opened and closed again by a removal, is left to whoever holds it, as part 2's frees leave it (part 2, decision 12). Reason for the bound: an opening whose commit landed and whose answer was lost runs step 6, and a removal of the fork's name may have closed the fork in between and be running its endings by name; with `removed_at IS NOT NULL` alone the free would free that row while the removal holds it, which is the harm part 2's bound stops. Run on both engines ([the probe](probes/part_8_what_step_6_frees_after_an_opening_whose_answer_was_lost_output.md)): on a row still forming both bounded frees changed 1 row; on a fork opened, 0; on a fork opened and closed again by a removal, the frees as they stood changed 1 row and the bounded frees 0; on a row the pass had freed, 0. Reason: on Postgres an attempt runs in its caller's task (`src/vfs/storage/backends/database/core.py:199-208`), so a cancellation or a lost connection at the commit may leave a forming row committed, which would answer its name as busy until the pass, an hour or more; the life is the fork's alone, so the free never reaches a row of another making. A free that finds no such row changes nothing. The forming row is then a marker, and part 2's reclaim deletes its rows in the next pass and flags an audience the making made (part 2, decision 13). Run on both engines: the free, stamps and turns by chunks of 5,000, then the marker, left no row under the key.

- **Measured** with a parent of 10,001 turn rows and 100,000 stamps: a whole copy of every turn sent 4 statements to read, 6 on SQLite and 7 on Postgres to make, 3 chunks of turns and 21 of stamps of 4 statements each, and 3 to open; it held the parent's own 10,001 turns, 1,001 states and 100,000 stamps. A bare copy held 10,000 turns, no state and no stamp. No row came into Python; a copy binds 6 values, the making at most 13.
- **`FORK_CHUNK: Final = 5_000`,** in `src/vfs/session_records.py`: the size the reclaim deletes these rows by, at which the longest chunk held SQLite's writer for 11.4 ms. It is its own constant, since the two answer different costs.
- **Why not one transaction,** as the source had it: turns have no cap, and one commit would hold SQLite's one writer for the whole copy, 116 ms at the largest measured and growing with the session.
- **Why a forming row.** Rows need the fork's key before they are written, and a half-copied session must not be found. A row with `removed_at` set is passed by `resolve`, `find`, `life_of` and a listing, refused as busy by `fs.session` and `fs.remove_session`, and taken on by part 2's pass after `SESSION_CLOSE_GRACE`: no new state and no new sweep.
- **Why the guard.** No row is written under a dead key: on Postgres the free sets `id`, a column of a unique index, so it waits for a chunk holding the row `FOR KEY SHARE` (run), and the reclaim after it deletes what the chunk wrote. On SQLite chunks and the free are writers and never overlap.
- **Why the parent is taken in each chunk.** Part 7 orders every writer of a session's records against a rewind through `resolve`, whose `FOR KEY SHARE` its hold `FOR UPDATE` waits for. Run on Postgres: a rewind's hold waited for an open chunk, and a chunk's take waited for an open rewind, while a plain read of the parent's turns waited for neither. So no chunk runs beside a rewind of its parent, and step 4.2 catches one between chunks.
- **Why the position is read in the chunk.** A failed try runs again from its first statement (`store.py:584-618`), so a chunk run twice never copies a row twice, and nothing of the progress is held in memory.
- **`open_session` is shared, not called:** it returns a session it finds, which a fork refuses, and writes a live row.

### 10. A fork that stops before its opening leaves a marker or a forming row, and the pass removes either

- **A making whose commit raised or was cancelled** runs step 6 by name and life, then raises (decision 9).
- **A refusal, a failure or a cancellation after the making** runs step 6, then raises. The free is a `record_after`, which runs its try to its end and then lets a cancellation through (`store.py:253-268`); a chunk cancelled in the middle is rolled back or committed whole, and the free covers its rows either way.
- **A free that fails, or a process that dies,** leaves the row forming. The name answers busy until part 2's pass, or a removal of the name, takes the row on after `SESSION_CLOSE_GRACE`, ends what the name finds, frees it and reclaims its rows (part 2, decisions 12 and 13).
- **A fork whose process is alive past the grace** is raced by that pass or removal, and the one whose statement commits first wins, by part 2's seventh amendment (decision 12): when the opening commits before the free, the free changes nothing, the removal is told to call again, and the fork stands whole; when the free commits first, the next chunk finds no forming row and the opening opens nothing, the fork is told "the fork was ended before it was made; fork again", and the pass reclaims the marker.
- **Before the next pass** a marker and its copied rows stand under a key no reader matches: for the largest session, at most 16 MiB of stamps and its turns. **After the opening nothing is undone.**

Reason: part 2's marker already makes a session's rows reclaimable in chunks, so a fork adds no sweep. Only the free runs on the failing call, which an agent waits on; the reclaim of the copied rows, in chunks of `DESTROY_CHUNK`, is the pass's work.

### 11. What races a fork, and what each answers

A case marked run was run in [the probe](probes/part_8_what_a_fork_sends_and_waits_for_on_each_engine_output.md); a wait was run on Postgres, and SQLite's one writer orders every case.

- **A `start_turn` on the parent** takes a number at or above the cut and is not copied (decision 6), and never waits for a fork.
- **A rewind of the parent at or above the cut** removes nothing the fork copies.
- **A rewind of the parent below the cut** waits for an open chunk and makes the next chunk wait for it (decision 9). It removes the live turn it names and every later one, so the parent's top number below the cut falls. When a chunk had already copied a removed row, step 4.2 sees two numbers and the fork ends with `WriteConflictError`, `vfs.conflict`, "the session was rewound while it was being forked; nothing was forked; fork again". When the rewind came before the chunks that read those rows, the copy equals the rewound parent and the fork opens. Run: a rewind to before turn 9000 after a first chunk that copied up to 5099 left fork and parent at 8,900 turns, 890 states and 89,990 stamps each; a rewind to before turn 3000 made the opening read 2999 against 5099, and the ended fork left no row. `vfs.conflict`, because the fork's view went stale and a fork made again reads afresh.
- **A second fork to the same name** waits at the point of `N`'s set, then reads the forming row and is answered busy, or the opened row and is refused as existing. Run: eight makings of one name at once made one row, and seven were answered "being made or removed". The system's forks, which take no point, wait at `uq_vfs_sessions_owner_id`, and the second insert writes nothing.
- **A removal of the parent.** Its close waits for no chunk, and its free waits for a chunk that took the parent (run). The next chunk or the opening then finds no key and ends the fork with `vfs.not_found`. A close after the opening finds a fork already whole; removing the parent changes nothing in it.
- **A member change to `N`'s set,** and `fs.session` or `fs.remove_session` of the fork's name, wait at the point or are answered busy (decision 12).
- **A member removed from the parent's audience during the copy** moves its digest; the opening reads it and ends the fork with `vfs.conflict` (decisions 2 and 9).
- **The pass, or a removal of the fork's name, past the grace.** Each reads the forming row as a closing row past the grace and takes it on. Run on both engines by part 2's probe ([its output](probes/part_2_what_a_free_does_to_a_row_that_opened_output.md)), in the orders this part's review ran and three more: an opening committed after the pass's read left the fork live with its id and 4 turns, and the round freed and reclaimed only the other rows it read; on Postgres a free sent while the opening was open waited and freed nothing, and an opening sent while the free was open waited and opened nothing, after which the round reclaimed the marker and no row of it stood; a removal that took the row on was told to call again, and the fork stood. A later pass left no marker.
- **Nothing reads a fork's rows before its opening.** `resolve`, `find` and `life_of` read only rows whose `removed_at` is null, no handle of the fork exists before step 5, and no change is filed under its life (part 9, decision 7).

### 12. A forming row is a closing row to every statement of part 2, and part 2's frees leave a fork that opened

A forming row is, to every reader of part 2, a closing row, and part 2 says so: its seventh amendment names such a row formed (part 2's term) and makes every statement that ends a row safe against one. This part changes nothing of part 2 and relies on these of its decisions.

- **The words.** Part 2's decision 5 refuses a name whose row is forming or closing with "the session is being made or removed; call fs.session again", and one past the grace with "the session's making or removal could not finish; the system's fs.remove_session(owner, id) ends it or raises why"; its decision 12 tells a second removal "the session is being made or removed by another call or by fs.destroy(); call again". This part adds no words of its own for them.
- **The frees.** Part 2's decisions 12 and 13: each free tests `removed_at <= :closed_by`, the time of its own close or the grace's bound it took the row on under; the reclaim's free returns the keys it freed, and only those, with the markers it read, are its round's markers; a removal whose free changes no row reads the row again and, when its `id` is kept, raises a retryable `vfs.unavailable` and runs no step 4; `reclaim_markers` reads only `id IS NULL AND removed_at IS NOT NULL`, answers any other row as not a marker and deletes nothing of it; and every delete of a marker carries the same test. So a pass or a removal that took the forming row on and lost to the opening frees, reclaims and deletes nothing of the fork. Reason: without them, the review of this part ran a pass that freed an opened fork, and, with a predicate on the free alone, a reclaim by key that deleted its turns and its row.
- **One case is named.** A fork forming past `SESSION_CLOSE_GRACE` is raced by the pass, whose ending by name may remove the fork's new, empty folder after the opening; the next `fs.session` of the name makes it again. It is part 2's named case of an ending in flight past the grace (its decision 14).

### 13. Four lineage columns record the parent and the cut, and nothing reads through them

`vfs_sessions` gains `parent_owner_id`, `parent_id` and `fork_before`, each `BytewiseString(255)`, null, and `fork_number`, `BigInteger`, null: the parent's owner id and id, the `before_turn` given or null, and the cut.

- **`ck_vfs_sessions_lineage`:** `(parent_id IS NULL) = (parent_owner_id IS NULL) AND (parent_id IS NULL) = (fork_number IS NULL) AND (fork_before IS NULL OR parent_id IS NOT NULL)`. A session `fs.session` made has all four null. The table was made with it on both engines.
- **Written once,** by step 2's insert. **No index:** no call searches by a parent, and an index would be paid on every insert.
- **Two name columns,** because a parent's id alone does not name it (ruling 2), and its key names a row a removal deletes.
- **Readers.** `SessionParent(owner_id: str, id: str, before_turn: str | None, number: int)`, a frozen dataclass of `src/vfs/session_records.py`. `SessionRef` gains a last field `parent: SessionParent | None = None`, filled by part 2's step A and step B row reads, which read the four columns with the row at no further statement. `session.parent` returns it with no I/O on every handle of a fork, not only the one `fork` returns. `SessionInfo` gains `parent` from the same columns.
- **Removing the parent changes nothing** in the fork; the lineage keeps the parent's name, which may since name another session. **A fork of a fork** names its own parent.
- **`KERNEL_FORMAT_VERSION` becomes the value on `dev` plus one.**

Reason: the source's decision 19, with a second name column for ruling 2. The source set `parent` only on the handle `fork` returned, because a handle was made with no I/O; part 2's `fs.session` reads the row, so the stored lineage reaches every handle at no cost.

### 14. A fork shares every file, gets nothing of the parent's folder, and takes no job

**Decided 2026-12-12** (the plan's rulings 9 and 12).

| A fork copies | A fork shares | A fork leaves behind |
|---|---|---|
| The turn rows below the cut | Every file outside `/tmp` | The parent's folder and every file in it |
| For a whole copy: their states, the ground row, the stamps below the cut | | Waiting jobs |
| | | The record of changes |

- **Files.** A change through either session is seen by the other, whose next change to that file is refused as changed until it reads it again (part 5, decision 8).
- **The folder.** No file of the parent's folder is copied or reachable through the fork. The fork's own folder, `/tmp/<new owner's segment>/<id>`, is made empty by step 5 and holds only what calls through the fork write. Reason: ruling 9, temporary data must not pass from one conversation to another; ruling 12, what an operator removes must stand nowhere a later read reaches, and a copy would outlive the parent's removal; and a copy would be an unbounded subtree write for data the agent can make again.
- **Waiting jobs.** The fork copies no row of `vfs_jobs` and changes none, and calls no `cancel_session_jobs`. A job stays with the parent, and named through the fork is not found, since a job names its session by key. The job spec's decision 35 carries it out; its `test_a_fork_takes_no_job` holds it.

Reason: the source's decision 18 and the job spec's decision 35: a question put to a person once is not put twice.

### 15. A fork copies no record of changes, so its rewind never undoes its parent's changes, nor its parent's the fork's

**Decided 2026-12-12** (the plan's ruling 4).

- **No row of `vfs_session_changes` is copied, moved or renamed.** Part 9 files a change under the session's `life`; the fork's life is its own, made in step 2, and a life is never given twice (part 2, decision 4).
- **A rewind of the fork reads the record by the fork's life** (part 9, decision 9), so it puts back only what the fork changed and never what its parent changed. A rewind to before a copied turn puts no file back for it: those changes were the parent's.
- **A rewind of the parent never undoes the fork's changes,** and the parent's removal ends its own life alone.

Parts 9 and 10 cite this decision. Reason: the rewind spec's decision 16, "A fork's own rewind selects rows of the fork's key alone, so it puts back what the fork changed and never what its parent did", carried from the key to the life; a fork holding its parent's rows could undo its parent's work in a shared file.

### 16. What the call returns and raises

| Case | Kind, raised as | Words |
|---|---|---|
| A value of the wrong type | `TypeError` | as `check_session_id`, `check_turn_id` and part 2 word it |
| An unlawful id or turn id, a refused mix of people and actor, the anonymous caller | `vfs.invalid`, `ValidationError` | part 2's decision 2, part 6's decision 4 |
| The system to people or people to the system; no shared person; the parent's own name | `vfs.invalid`, `ValidationError` | decision 2 |
| The parent not stored, or removed during the fork; no such turn | `vfs.not_found`, `NotFoundError` | part 2's decision 8; decision 6 |
| The fork's name removed between the opening and the folder | `vfs.not_found`, `NotFoundError` | part 2's decision 8; decision 9, step 5 |
| The new owner holds the id | `vfs.exists`, `WriteConflictError` | decision 5 |
| The people changed since the handle, or during the copy; a rewind below the copy | `vfs.conflict`, `WriteConflictError` | decisions 2 and 11 |
| The name forming or closing; the forming row taken on and freed before the opening | `vfs.unavailable`, retryable, `VFSError` | decisions 5 and 9 |
| The store cannot be read or written | its fact, `VFSError` | `KernelStoreUnavailable.error` |

- **Returns** the fork's `AsyncSession`, or its twin. Argument refusals and decision 2's rules come before any statement, then the read's, then the making's. No error kind is added; each is raised as `exception_for_kind` maps it, carrying a result with the one fact (part 2, decision 16).
- **A fork is no op.** It is a method of the handle, as `start_turn` is: it joins no op set and not `MANAGEMENT_METHODS`, no policy judges it, no shell command or MCP tool reaches it, and it leaves no call's row.

### 17. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/models/kernel_rows.py` | the four lineage columns, `ck_vfs_sessions_lineage`, the format number |
| `src/vfs/session_records.py` | `SessionParent`, `FORK_CHUNK`, the field `parent` of `SessionRef` and of `SessionInfo` |
| `src/vfs/kernel_store/forks.py`, new | `fork_session(store, parent, authority, id, before_turn) -> OpenedSession`: steps 1 to 4 and 6; the fork's `SessionRef` and the life step 2 wrote, which step 5 hands to part 3's decision 12 as its life with no further statement |
| `src/vfs/kernel_store/sessions.py` | step B factored into one private function that `open_session` and `fork_session` call; the lineage read in step A |
| `src/vfs/kernel_store/turns.py` | `copy_turns(store, transaction, src, new, cut, whole, limit) -> int` |
| `src/vfs/kernel_store/stamps.py` | `copy_stamps(store, transaction, src, new, cut, limit) -> int`, whose column list is the table's (decision 7) |
| `src/vfs/base.py` | `_fork`, which builds the authority with the function `session` uses, calls `fork_session`, and builds the handle with the folder by the function `session` uses, told not to run `open_session` again (decision 9, step 5) |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | `fork` and `parent`, and their twins |
| `src/vfs/__init__.py` | `SessionParent` exported |

No statement is in `vfs.base` or `vfs.session`, by rule 2 of the kernel store's rules (`documentation/maintainers/kernel-store.md:158-167`). `vfs.kernel_store.forks` imports `sessions`, `turns` and `stamps` of its own package, and none of them imports it.

## Cost

Against the reference deployment: about 3,500 sessions a day and about 4 turns a session (the plan, "Cost"). A session's stamps are one for each file its reads returned and its changes left, which part 5's "Cost" says is not measured; part 5 bounds them at 16 MiB a session, about 53,600 at the mean path (its decision 12), so a fork's copy of stamps is stated for `s` stamps and at that bound. No measurement of how often a conversation is branched or carried to a changed room was found; this part assumes one fork for every ten sessions, about 350 a day, and takes one for every session, 3,500 a day, as the ceiling.

- **Per verb call, 150,000 a day: nothing.** `parent` is read with the row `fs.session` already reads.
- **Per fork:** for a session of 4 turns and fewer than 5,000 stamps, 5 transactions and about 21 to 23 statements on Postgres (a read of 3 or 4, a making of 7, a chunk of turns and one of stamps of 4 each, an opening of 3, or 4 for a parent of an audience), then part 3's folder; each further 5,000 stamps adds one chunk of 4 statements, and a parent at part 5's bound takes 11 chunks of stamps at the mean path. At the ceiling, 17,500 short commits a day for the session of 4 turns, about 0.6 a second over an eight-hour day and about 2.4 at the 4× peak; at the assumed rate a tenth of that.
- **The largest fork measured,** 10,001 turns and 100,000 stamps, nearly twice part 5's bound: 24 chunks, 116 ms on SQLite and 331 ms on Postgres, the longest chunk 11.4 ms and 22.3 ms, on one machine, as research.
- **Per file write, per index visit and per batch: nothing.** A fork writes no file, is on no index pass, binds at most 13 values, and copies at most `FORK_CHUNK` rows a statement.
- **Rows standing.** A whole copy doubles the parent's turn and stamp rows below the cut: 5 turn rows for a session of 4 turns, about 1,750 a day at the assumed rate and 17,500 at the ceiling, and as many stamps as the parents hold, at most part 5's bound for each fork. A fork is a session, and its stamps count against its own bound from then on (part 5, decision 12). They are the fork's own, and are reclaimed with it.
- **Per lock.** No table is locked, and no read waits for a fork.
  - *The point of `N`'s set* is held for the making's one commit of at most 11 statements. Run on Postgres, only another making or first call of the same set, and an insert of the same name, waited behind it; another set's point, a plain read of the name, a read of the parent's turns, the parent resolved `FOR KEY SHARE` and a `start_turn` on the parent did not.
  - *A chunk* holds the fork's row and the parent's `FOR KEY SHARE`, and its own inserts, for one commit. Run on Postgres, the free of the forming row, a rewind's hold of the parent and a removal's free of the parent waited, each a writer of one session that the dead-key rule or part 7 orders; a removal's close of the parent and plain reads of the parent's turns, the fork's turns and the fork's name, a `start_turn`, a stamp's upsert and a rewind's delete on the parent, the parent resolved `FOR KEY SHARE`, and the point of the fork's set did not.
  - *On SQLite* a chunk is a writer of the root's file for one chunk, at most 11.4 ms measured. Run: a plain read while a chunk was open did not wait; a second writer waited, and began once the chunk committed. The largest fork takes that writer 24 times, each for one chunk.
  - *The opening* takes the parent as a chunk does and updates the fork's row alone.

## Left as it is

- **`fs.session`.** Its arguments and its answers, but for decision 13's `parent`. The words it answers a forming row with are part 2's (its decision 5).
- **The parent.** A fork changes no row of the parent: not its turns, stamps, counter, `last_used_at`, folder or jobs. The parent handle's turn is not moved.
- **The record of changes and its table.** Part 9's.
- **What a rewind removes.** Part 7's. This part relies only on a rewind removing the turn it names and every later one.
- **`MANAGEMENT_METHODS`, the op sets, the call log and the policies.**
- **Stamps put behind by another process.** Not drained across processes.

## Tests

Each is written before the code and seen failing. `tests/kernel_store/` runs on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; "Postgres leg" nodes run there alone. No test reads a clock: the store's clock is set, statements and rows are counted, and a race is held at the store's seams (`store.py:601`, `:606`) and by events.

- `tests/models/test_kernel_rows.py::test_the_sessions_table_holds_four_lineage_columns_and_their_check`, `::test_the_lineage_check_refuses_a_parent_id_with_no_owner_and_a_cut_with_no_parent`; the pinned format number moves by one.
- `tests/kernel_store/test_forks.py::test_a_whole_fork_of_every_turn_holds_the_parents_turns_states_ground_row_and_stamps`, `::test_a_fork_before_a_turn_holds_only_rows_below_its_number`, `::test_a_fork_keeps_turn_ids_and_numbers_and_its_counter_is_the_cut_less_one`, `::test_a_fork_of_a_parent_with_no_turn_has_a_cut_of_one`, `::test_the_stamps_below_the_cut_are_copied_with_every_column_and_the_current_stamp_of_each_path_is_the_parents_below_the_cut`: stamps written through part 5's `write_stamps` in several turns, keyed and not, and the fork's `current_stamps` compared with the parent's after a rewind to the cut, column by column; `::test_a_keyed_change_sent_again_through_the_fork_is_filled_with_the_stamps_vid_and_is_another_call`, which asserts that the fork's stamp holds the parent's request id and `held`, that the resend through the fork is filled with the stamp's `vid`, that it lands and is not answered from the parent's kept answer, and that the same resend through the parent is answered `vfs.replayed`.
- `::test_a_fork_is_four_statements_a_chunk_and_ends_with_the_first_short_chunk`, 10,001 turns and 20,000 stamps, `slow`; `::test_no_statement_of_a_fork_binds_more_than_thirteen_values`; `::test_a_chunk_run_twice_copies_no_row_twice`, the first commit failed at the seam.
- `::test_a_fork_before_a_turn_the_parent_lacks_is_not_found_and_makes_no_row`, `::test_a_fork_of_a_parent_that_is_not_stored_is_not_found_and_makes_no_row`, `::test_a_fork_to_a_name_the_new_owner_holds_is_exists_and_says_whether_it_is_this_fork`, `::test_a_fork_to_a_forming_name_is_busy_and_retryable`, `::test_a_fork_may_keep_the_id_under_a_new_owner`.
- `::test_a_start_turn_on_the_parent_after_the_making_is_not_copied`, `::test_a_rewind_above_what_was_copied_leaves_a_fork_equal_to_the_rewound_parent`, `::test_a_rewind_below_what_was_copied_ends_the_fork_with_conflict`, `::test_a_parent_removed_before_the_opening_ends_the_fork_as_not_found`, `::test_a_parent_removed_after_the_opening_leaves_the_fork_whole`.
- `::test_a_refusal_after_the_making_frees_the_name_and_the_pass_leaves_no_row_under_the_key`, `::test_a_making_whose_commit_raised_frees_its_row_by_name_and_life`, `::test_step_6_frees_no_row_opened_or_opened_and_closed_again_since_its_making`, the opening committed and its answer replaced by a failure the test raises, a removal's close committed between, and each of step 6's two frees sent, the commit failed at the seam `kernel-store:before-commit` after the insert was sent, and on Postgres the making cancelled at its commit, `::test_a_member_removed_from_the_parents_audience_during_the_copy_ends_the_fork_with_conflict`, `::test_a_fork_cancelled_between_chunks_frees_the_name_before_the_cancellation_is_raised`, `::test_a_forming_row_past_the_grace_is_ended_by_the_pass_and_its_opening_refused`.
- `tests/kernel_store/test_forks.py::test_a_fork_whose_forming_row_the_pass_took_on_opens_whole_when_the_opening_commits_first` and `::test_a_fork_whose_forming_row_the_pass_freed_first_is_ended_before_it_was_made_and_leaves_no_row`, each with the pass's read held at a seam until the fork's step 4, on both engines; `::test_a_removal_that_took_on_a_forming_row_is_busy_once_the_fork_opens`. Part 2's own tests of its frees against an opened row are part 2's (its "Tests"). `tests/kernel_store/test_sessions.py::test_a_forming_row_is_refused_by_session_and_remove_session_as_being_made_or_removed`.
- The leak tests. `tests/kernel_store/test_forks.py::test_a_fork_to_people_not_all_in_the_session_carries_no_stamp_no_state_and_no_ground_row`, `::test_a_forming_row_is_found_by_no_resolve_find_life_of_or_listing`, `::test_the_exists_refusal_names_no_lineage_of_the_session_found`. `tests/base/test_session_fork.py::test_a_fork_gets_nothing_of_the_parents_folder_and_cannot_reach_it`, every op at the parent's folder through the fork answered as part 3's decision 8 says; `::test_a_person_in_the_parent_and_not_the_fork_reaches_nothing_of_the_fork`; `::test_a_person_in_the_fork_and_not_the_parent_reaches_nothing_of_the_parent`.
- `tests/base/test_session_fork.py::test_each_refused_argument_sends_no_statement`, over decision 16's rows that need no read; `::test_people_named_three_ways_reach_one_owner`, `::test_no_people_named_forks_for_the_handles_own_people_and_actor`, `::test_the_system_forks_only_to_the_system`, `::test_a_fork_to_people_who_share_none_is_refused`, `::test_a_fork_onto_its_own_name_is_refused`, `::test_a_fork_after_a_member_change_is_conflict`.
- `::test_the_fork_handle_has_no_turn_the_parents_guard_and_its_own_empty_folder`, which also reads the life part 3's folder carries against the fork's row, so step 5 takes it from `fork_session` with no further statement, `::test_parent_is_read_on_every_handle_of_a_fork_and_is_none_on_a_session`, `::test_a_listing_shows_each_forks_parent`, `::test_removing_the_parent_changes_nothing_in_the_fork`, `::test_a_fork_of_a_fork_names_its_own_parent`, `::test_a_fork_changes_no_file_and_the_other_sides_next_change_is_refused_as_changed`, `::test_a_fork_judges_no_right_and_leaves_no_call`. `::test_a_fork_whose_name_is_removed_before_its_folder_is_not_found_and_no_session_is_made_under_it`, which removes the fork's name between step 4 and step 5, sees `vfs.not_found` with part 2's words, no row under the name, no folder at its path, and no `open_session` sent. A test that needs two parts is written by whichever of them lands second (the plan, "The order"): `::test_a_change_through_the_fork_is_filed_under_the_forks_life_and_not_the_parents`, which counts the rows of part 9's record under each life, is written by this landing when part 9 is on `dev`, and by part 9's landing when it is not; `::test_a_rewind_of_the_fork_puts_back_only_what_the_fork_changed` is written by this landing when part 10 is on `dev`, and by part 10's landing when it is not.
- Postgres leg, `tests/kernel_store/test_forks.py`: `::test_a_second_making_of_one_set_waits_at_the_point_and_is_then_busy`, seen in `pg_locks`; `::test_eight_forks_of_one_name_at_once_make_one_row`; `::test_no_read_waits_for_a_making_or_a_chunk`, over each read "Cost" lists; `::test_the_free_of_a_forming_row_waits_for_an_open_chunk`; `::test_a_rewind_waits_for_an_open_chunk_and_a_chunk_for_an_open_rewind`; `::test_a_chunk_of_stamps_visits_its_rows_alone`, by `EXPLAIN (ANALYZE)` rows. SQLite: `::test_a_read_does_not_wait_for_an_open_chunk_and_a_second_writer_begins_after_its_commit`. Postgres leg, `tests/kernel_store/test_rewind.py::test_a_fork_that_resolved_its_source_is_not_cut_by_a_rewind`, the fork racing a rewind, needs part 7's `rewind`: it is written by this landing when part 7 is on `dev`, and by part 7's landing when it is not (the plan, "The order").
- `tests/test_sync.py`: the twin of `fork` and the property `parent`. `fork` is a coroutine of the handle, so the count at `tests/test_sync.py:355` rises by one from what `dev` holds when this part lands: `len(ALL_OPS) + 4` after part 6 alone, `+ 5` when part 7's `rewind` has landed. `parent` is a property and adds none. `tests/test_package.py`: `SessionParent` exported.

## Scope

In: the files of decision 17 and the tests above. Part 2's statements and words for a forming row are part 2's, by its seventh amendment, and are built in part 2's landing.

Out:

- What a rewind removes and how it races a handle in a removed turn: part 7. This part relies on a rewind removing the turn it names and every later one.
- The record of changes and its table: part 9. A rewind that puts files back: part 10. Decision 15 is the rule both cite.
- The job's table and `cancel_session_jobs`: the job spec, whose decision 35 this part keeps.
- A copy of a folder: not built by any part. A host that wants a file in the fork's folder writes it through the fork.
- A fork that reads through its parent, a list of a session's forks, and a removal of a parent that carries to its forks.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md).** "Fork": decision 1's signature, awaited; `before_turn` in place of `before`; the three ways to name the people and the default; decision 2's rule; decision 3's whole and bare copy; decision 14's table with the folder; decision 15 in one sentence; `session.parent` as a `SessionParent` on every handle of a fork. Its sentence that a changed set of people "is refused the id" becomes: a fork carries it, and may keep the id. The errors gain decision 16's rows.
- **[Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md).** "Step 6" is awaited and uses `before_turn`; its sentence that `parent` is only on the handle `fork` returns is removed; the section on a changed room shows `await session.fork("thread-7", audience=[...], actor=...)` and says what the new people are given.
- **[How Jobs, Sessions and Turns Fit Together](../../documentation/explanation/how-jobs-sessions-and-turns-fit-together.md).** "What a Rewind and a Fork Change": a fork to people who were not all in the room carries the turns alone, and why.
- **[Rewind a Conversation and Put Its Files Back](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md).** Its sentence on a fork stands, and gains decision 15's case of a rewind to before a copied turn.
- **[The glossary](../../documentation/reference/glossary.md).** "Fork": a new session of the turns before a cut, which shares the files.
- **Docstrings.** `AsyncSession.fork` and `parent`, their twins, `SessionParent`, `FORK_CHUNK`, and `fork_session`, each in words and with no reference to a document.

## Earlier decisions this reverses

- **The turns spec, decision 16:** `fork(id=None, before=)`, "There is no fork to another owner", the refusal "a session is not forked onto its own id", and the data `parent` and `fork_before` of the session found. Decisions 1, 2 and 5; the plan's rulings 2 and 7.
- **The same spec, decision 17:** one `commit` of F1 to F6, a stamp copied only when its turn is live, and "A crash or a cancel. The transaction is rolled back". Decisions 7, 9 and 10.
- **The same spec, decision 19:** one column `parent_id`, and `session.parent` as a slot set only on the handle `fork` returns. Decision 13.
- **The session-row spec, decision 17:** `make_fork` with `ON CONFLICT (id)`, and a fork to an authority that shares a subject carrying everything. Decisions 3 and 9.
- **The rewind spec, decision 16:** a fork's rewind selects rows "of the fork's key". Decision 15 reads it by the fork's life, as part 9 files.
- **Part 2 of this plan, decisions 8 and 11:** its `SessionRef` gains a field, and its `SessionInfo` gains one (decision 13). The words of a closing row and the frees are no longer amended here: part 2's seventh amendment carries them, and decision 12 cites it.
- **The plan's row for part 8:** `fork(id, before_turn=, authority=)` gains `principal`, `audience` and `actor` by rulings 26, 31 and 32, and "shares a person with the old" is narrowed by decision 3 in what it carries.
- **The planned API page and the guide,** as "What the docs must say" lists.

## Not checked

- Nothing of `src/` was changed or run with this design. The probe sent the statements as text, through `sqlite3` and `psycopg`, and not through the kernel store's members; `fork_session` was not run as one function, and SQLAlchemy's rendering of `insert().from_select()` with `tuple_()` was not printed.
- The probe ran on Postgres 16 alone. `FOR KEY SHARE`, row values and `INSERT ... SELECT ... LIMIT` are in every version vfs serves.
- The engine of the generic floor was not run.
- Part 7 was read as it stands at `deaf207f`, for its decisions 3, 4, 6, 7 and 12, which are the ones this part relies on. The probe's rewinds were its own two deletes and part 7's hold, not part 7's function.
- Part 3's steps for the folder were not run for a fork, and the case of decision 12 in which the pass ends a fork's new folder was reasoned and not run.
- The probe did not insert the member rows of an audience the making makes; part 2's probe ran that insert.
- Step 6's two frees were run as statements against a row in each state they can meet, not after a real lost answer; the cancellation of step 6 through `record_after` was not run; it was read (`store.py:253-268`). Nor was step 6 by name and life after a making whose commit raised; a cancellation at a commit on Postgres was read from `core.py:199-208`.
- The race of the pass and of a removal against the opening was run by part 2's probe, with part 2's amended statements and part 8's opening sent as text, and not through a fork's steps; the opening's read of the parent's digest (decision 9, step 4.3) was not run.
- The stamp copy with `request_key` and `held` was not run; the probe's copy named four columns. The two columns are carried by the same `INSERT ... SELECT` through the same primary key, and add two values a row and no bind.
- Two processes were not run on SQLite; the probe used two connections of one process.
- The rate of forks is an assumption; no measured figure was found.
- Times are one machine's and are asserted by no test.

## One line

A fork copies a session's turns before the cut in short chunks around a row nobody finds until it opens, carries what was shown and the shell's state only to people who were all in the session, shares the files, and keeps its own record of changes so neither side undoes the other.
