# A turn is stored at once by `start_turn`, a handle files what it does under its turn, a session's shell keeps its directory and exported variables from one line to the next, and a call's row names its session and its turn

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It was reviewed once, and [the review](reviews/2026-12-13-part-6-spec-review.md) found it not yet fit to build; it was amended the same day to answer every finding, together with part 5, whose decision 5 now decides which of a path's stamps is current and that no stamp of a removed turn is stored. A second round of the review found it not yet fit again, and it was amended once more the same day: a stored directory is the normalized form of where the line ended, so it is bounded (decisions 11 and 12), and `_session_cli` saves a cut reply by part 4 after it stores the shell's state (decisions 13 and 21). Nothing is built. It is part 6 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the turns spec](../2026-11-22-a-session-works-in-turns-and-rewinds-or-forks-at-one/spec.md), decisions 1 to 11, 20 to 22 and 25, under the plan's rulings 1, 2, 4, 7, 14, 19 and 20 and the rulings of [the overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) the plan keeps in force. It holds no open choice: every choice is decided below with its reason. Three probes were run for it: [what a line keeps of the shell today](probes/part_6_what_a_line_keeps_of_the_shell_today_output.md) by [this probe](probes/part_6_what_a_line_keeps_of_the_shell_today.py); [what the statements for a turn and for the shell's state do on SQLite and on Postgres 16](probes/part_6_what_the_turn_statements_do_on_each_engine_output.md) by [this probe](probes/part_6_what_the_turn_statements_do_on_each_engine.py); and [what naming a session and a turn costs on a call's row](probes/part_6_what_naming_a_session_and_a_turn_costs_on_a_calls_row_output.md) by [this probe](probes/part_6_what_naming_a_session_and_a_turn_costs_on_a_calls_row.py). For the two amendments a fourth was run: [what a closing row, a given `cwd` and a stored state do](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md) by [this probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do.py); part 5's [probe of which stamp is current](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md) ran decision 17's case. It rests on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), on [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md) of the same plan, on the kernel store and the shell, both built, and on spec 2's part 5, which is built on a branch and is not on `dev`. Its third round said "Fit to build" at `c725a835`, and its one Low was written in after it: `PWD` and `TMPDIR` are left out of the count of kept variables.

## The outcome wanted

- A host starts a turn with one awaited call, `await session.start_turn("msg_5")`, and passes the id of the message being answered. The turn is stored when the call returns, so a turn in which no file is touched is still a turn.
- The same call again, from any request and any process, carries the turn on and makes no second turn.
- Everything done through that handle afterwards is filed under that turn: what it is shown, where its shell goes, and its calls. A handle that starts no turn files under number 0, which is outside every turn.
- `await session.turns()` returns the session's turns, oldest first, one bounded page at a time.
- A line run through a session starts in the directory where the session's last line ended, with the variables that line had exported. `cd /notes` in one line and `ls` in the next lists `/notes`.
- The call log says which session and which turn a call belongs to, and one indexed read returns the calls of one session and turn.

How it is seen: after `start_turn("msg_4")`, `start_turn("msg_5")` and `start_turn("msg_4")` again, `turns()` holds two rows, numbered 1 and 2; `session.cli("cd /notes")` and then `session.cli("pwd")` prints `/notes`; and `SELECT verb FROM vfs_calls WHERE session_owner_id = 'ann' AND session_id = 'thread-7' AND turn_id = 'msg_4'` returns that turn's calls through `ix_vfs_calls_session`.

## Builds on

- **Part 2 of this plan, fit to build at its seventh round (`1dbc4714`), not built.** Relied on: its decision 4, `vfs_sessions` with `session_key`, `owner_id` and `id`, and `uq_vfs_sessions_owner_id` on `(owner_id, id)`; its decision 8, `SessionRef`, `resolve`, which reads the key of a live row, `removed_at IS NULL`, in a writer transaction and ends `FOR KEY SHARE` on Postgres, `find`, the same read with no lock, the rule that no row is written under a dead key, that a closing row is not a session from the close's commit, and the words a call is refused with when its session is not stored; its decision 10, the lifetime is a floor and no read filters on it; its decision 12, the close, the free and the reclaim of a removal; its decision 14, `SESSION_CHILDREN`, a module-level tuple of `src/vfs/kernel_store/sessions.py`, to which this part adds `remove_turns`, its functions defined in `src/vfs/kernel_store/session_children.py`; its decision 16, how a call that manages a record raises. This part adds one column to its table (decision 3).
- **[Part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md) of this plan, specified, reviewed and amended beside this part, fit to build at its fourth round (`33bb6d2e`), and not built.** Relied on: its decision 1, `vfs_session_stamps` keyed by `(session_key, path, turn_number)`; its decision 4, the kind `STAMPS` and `write_stamps`; its decision 5, which rules that a path's current stamp is the one stored last, that each stamp deletes the path's stamps of a higher number, and that no stamp of a number that is not live is stored, and states what two flushes of one path that overlap on Postgres leave; its decision 9, `forget_beneath`; its decision 12, the trim by turns; its decision 14, `session.cli` through the guard and the kernel's `_session_cli`; its decision 16, `remove_stamps` in `src/vfs/kernel_store/session_children.py` and in `SESSION_CHILDREN`. This part removes part 5's `STAMP_TURN`, so `NO_TURN` is the one name of 0, and passes the kernel's `_guarded(ref, *, write_guard, turn_number=...)` the number of the call's `SessionLabel`. It extends part 5's `_session_cli` and its `tests/shell/test_session_lines.py`, and adds no `_session_line`. This part is built after it.
- **[Part 7](part-7-a-rewind-removes-the-named-turn-and-every-later-one-with-what-they-were-shown-puts-the-shell-where-the-last-kept-turn-left-it-and-changes-no-file.md) of this plan, fit to build at its second round (`b156c7ce`, the review's verdict at `deaf207f`), not built.** It removes turns and their stamps and states by number (its decisions 3 and 5), builds the tests of a live number in part 5's statements (its decision 7), and answers a handle left in a removed turn (its decision 8).
- **[Part 4](part-4-a-stream-a-call-through-a-session-prints-past-its-reply-is-saved-whole-in-the-sessions-folder-and-the-reply-names-its-whole-path.md) of this plan, reviewed in two rounds and fit to build, committed at `91f2d0c1` and `62c2fcee`, not built.** Its decision 4 cuts the reply of a line through a session and saves its streams whole with the kernel's private `_with_saved_output(run, who) -> Run`, and its decision 12 adds `Run.saved`. Whichever of parts 4 and 6 lands second calls part 4's `_with_saved_output` on the `Run` that `_session_cli` returns, after this part stores the shell's state and before the reply is returned, so that a line run with `session.cli` is cut and its cut output saved (part 4, decision 4). Part 4's first test of `tests/base/test_saved_output.py` drives `session.cli`, so a landing that moves `session.cli` off the call fails it.
- **The kernel store, built.** `query`, `commit`, `record_after`, `next_number`, `upsert_rows`, `delete_where` and `now` (`src/vfs/kernel_store/store.py:231`, `:243`, `:253`, `:274`, `:298`, `:353`, `:223`). `next_number` is one `UPDATE … RETURNING` on the one row that holds a counter (`store.py:274-289`). `upsert_rows` with an empty `update` does nothing on a conflict (`store.py:329-330`). The eight rules for code that keeps a record are at `documentation/maintainers/kernel-store.md:158-167`.
- **The handle, built.** `AsyncSession` holds three slots (`src/vfs/session.py:66`) and forwards `cli` with `cwd="/"` (`session.py:435-438`); its twin is `src/vfs/sync_session.py:461-462`. Part 2 adds a fourth slot, `_ref`.
- **The shell, built.** A line runs in a machine made with an environment and a directory (`src/vfs/shell/host.py:264-280`). The machine's state that outlives a command is one struct, `ShellState`, which holds `cwd` (`crates/vfs-shell/src/machine/shell.rs:303`, `:316`), by [the spec that split the shell's state](../2026-12-09-the-shells-state-is-split-by-how-long-it-lives-and-its-modules-point-one-way/spec.md). `Shell::exported` lists every exported variable that holds a scalar, by name (`shell.rs:482`).
- **The id rule, built.** `check_session_id` (`src/vfs/session_ids.py:41-71`) and `session_refusal` (`:85-88`).
- **Spec 2's part 5, built on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`, read at `5cb56242`, and not on `dev`.** Relied on: its decision 4, `vfs_calls` has 36 columns, among them `session_id` and `turn_id`, both `BytewiseString(255)`, and `turn_id` is "Null until turns are built"; its decision 10, a `Call` carries `session_id` and `turn_id`, and `call_ids` imports the standard library and `python-ulid` only; its decision 11, the handle names its session around each call it forwards through a context variable, a verb run by a line carries the session too, and `turn_id` is "declared, and filled by the spec that builds turns"; its decision 13, a flush is one single-row statement of 36 binds run by the driver for every row; its decision 14, five indexes and "No index is made on `parent_call_id`, `session_id`, `job_id` or `request_key`"; its decision 1, a call is an entry into a routed op, `cli` or a change of the mount table. On the branch the handle wraps each forwarded method in `session_scope(self._id, kernel=self._fs)` (`src/vfs/session.py:55`), a call takes `current_session_id(kernel)` when it begins (`src/vfs/call_log.py:1231`), and the row's `turn_id` is `call.turn_id` (`call_log.py:1328`). This part is built after spec 2's part 5 lands on `dev` (decision 15).

## Terms

- **Turn.** One message of the conversation and everything done to answer it. A row of `vfs_session_turns`.
- **Turn id.** The id the host gives a turn, usually the id of the user's message. Unique within one session.
- **Turn number.** A whole number, 1 or more, taken from the session's counter when the turn is first stored. A later turn has a higher number. A number is never given twice.
- **Number 0.** The number of everything a session does outside any turn. It is no turn: it has no id and `turns()` never lists it.
- **Ground row.** The row of number 0, with a null `turn_id`. It is made only when a line run outside any turn changes the shell's state, and holds that state.
- **Carried on.** A `start_turn` of an id the session already has. It writes nothing and puts the handle in that turn.
- **Live.** A number is live when it is 0 or a row of the session holds it. A number whose row a rewind removed is dead.
- **Shell state.** What a session keeps of its shell between two lines: the working directory and the exported variables.
- **Label.** The four values a call takes from its handle when it begins: the session's owner id, the session's id, the turn's id and the turn's number.

## What the code does today

Checked at `63e83d8d`. No file under `src/`, `tests/`, `crates/` or `documentation/` differs between that commit and the checkout this was written on.

- **No turn exists.** No table, no `start_turn`, no `turns`. `build_kernel_tables` makes one table, `vfs_kernel_meta` (`src/vfs/models/kernel_rows.py:37-41`), and `KERNEL_FORMAT_VERSION` is 1 (`kernel_rows.py:27`). `"vfs_session"` is already a kernel table prefix (`kernel_rows.py:30`).
- **A handle never changes.** Its docstring says "Nothing on a handle changes after it is made, so several calls may run through one handle at once" (`src/vfs/session.py:59`).
- **Every line starts at `/` with four variables.** `Session.cli` passes `cwd="/"` unless told otherwise (`session.py:435-438`), and a line starts with `ENVIRONMENT`, which is `HOME`, `PATH`, `LC_ALL` and `TZ` (`src/vfs/shell/host.py:151-156`), and with `PWD` set to the directory (`host.py:267`).
- **Nothing of one line reaches the next.** Run through a handle on `dev`: `cd /notes && pwd` prints `/notes`, and `pwd` on the next line prints `/`. After `export X=1; Y=2; f() { echo in f; }`, the next line prints `[] []` for the two variables and `f: command not found`, status 127.
- **What a new bash process would inherit is exactly what the shell marks exported.** Run: `export -p` on a fresh line prints `HOME`, `LC_ALL`, `PATH`, `PWD` and `TZ`. After `cd /notes`, `PWD` is exported and `OLDPWD` is set and not exported (`crates/vfs-shell/src/machine/builtins/nav.rs:364`), and `cd -` as the first command of a line answers `cd: OLDPWD not set`, status 1.
- **The shell keeps no history.** `history` and `fc` answer "not supported in this shell", status 1 (`crates/vfs-shell/src/machine/builtins/mod.rs:328-331`; run).
- **A subshell's directory is its own.** Run: `(cd /notes; pwd); pwd` prints `/notes` and then `/`. A subshell is given a copy of `ShellState` (`shell.rs:301-303`).
- **A line may start in a directory that is not there.** Run with `cwd="/nowhere"`: `pwd` prints `/nowhere`, `ls` answers "cannot access '.': No such file or directory", and `cd /notes && pwd` prints `/notes`.
- **The machine does not say where a line ended.** A step's status is `Running`, `Done(status)` or `Ended` (`crates/vfs-shell/src/machine/mod.rs:540-547`), and `Done` carries the exit status alone across the wire (`crates/vfs-shell-wasm/src/wire.rs:301`). The machine's public members in Python are `step`, `cancel`, `memory_used`, `fuel_used` and `terminal_span` (run). One value is already reported only when a line is done: the span of a final plain `cat` (`mod.rs:566-567`, `wire.rs:325-334`, `crates/vfs-core/src/shell_binding.rs:309`), which the host reads when the state is `"done"` (`host.py:432-433`).
- **The published pages describe an earlier design.** [The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md) gives `start_turn(id=None) -> str`, an id vfs makes, "1 to 255 visible ASCII characters", and "A call made through a handle with no turn started goes into the session's latest turn".

## The problem

A conversation is edited, regenerated and branched by the message. A session that cannot say which message a read, a line or a change belonged to cannot be rewound to before one or forked at one, and the plan's ruling 1 makes both part of 0.1.0 with a host that "passes ids and nothing else". Parts 5, 7, 8, 9 and 10 each file or remove records by a turn's number, and none of them can be built until one part says what a turn is, how it is numbered, and which turn a call is in.

A shell that forgets its directory after every line is not the shell a caller expects. Each line of a session is one tool call; a caller that sends `cd /projects/acme` and then `ls` is answered with the root. At the reference deployment a session runs about 40 calls, so the error is met in most sessions that use the shell at all.

The call log of spec 2 keeps a column for a turn and fills it with nothing. A session is named by its owner id and its id together (the plan's rulings 2 and 14), and a call's row holds the id alone, so no query of the log finds one session's calls exactly, and none finds a turn's.

## Decisions

### 1. A turn is a record the kernel keeps, and no file, path or op

A turn is a row in the kernel's store, in the place part 2's decision 1 names. It has no path, no entry and no version. `start_turn` and `turns` are methods of a session's handle and of nothing else: the file system object has neither, no shell command and no MCP tool starts or lists a turn, and no policy is asked about one.

Reason: the source's decision 1. A turn is bookkeeping about a conversation, and a caller that could start a turn from a shell line could move its own records between messages.

### 2. `vfs_session_turns` holds one row for each turn, under the session's key and a number

| Column | Type | Holds |
|---|---|---|
| `session_key` | `BigInteger().with_variant(Integer, "sqlite")`, not null | The session, by the key of part 2's decision 4. |
| `number` | `BigInteger`, not null | The turn's number, 1 or more, from the session's counter (decision 3). 0 on the ground row. |
| `turn_id` | `BytewiseString(255)`, null | The id as the host gave it. Null on the ground row alone. |
| `shell_state` | `Text`, null | The shell's state as the turn's last line that changed it left it (decision 11). Null until a line changes it. |
| `started_at` | `DateTime(timezone=True)`, not null | `store.now()` when the row was written. Shown by `turns()`, and never compared or sorted on. |

- **The primary key is `(session_key, number)`.** A page of turns, the removal of a session's turns and the test that a number is live each read it.
- **`uq_vfs_session_turns_id` is unique on `(session_key, turn_id)`.** It is the conflict target of `start_turn`'s insert and the index of the read by id. A null `turn_id` is distinct from every other on both engines, and the ground row of a second session was written beside the first's on both (run).
- **`ix_vfs_session_turns_state` is on `(session_key, number)`, partial where `shell_state IS NOT NULL` on both engines,** as `src/vfs/models/rows.py:229-230` writes a partial index. A line's first read walks it backwards from the handle's number and stops at the first row.
- **No foreign key,** as no table in the tree has one. A turn row is written only under a key that `resolve` returned in the same transaction (part 2, decision 8).
- **An order is the number, never `started_at`.** A ruling in force (the plan, "Rulings in force"): an order is a counter and never a clock.
- **The table joins `build_kernel_tables`,** and `KernelTables` gains the field `session_turns`. Its name begins with the prefix `"vfs_session"`, which is already declared (`kernel_rows.py:30`).
- **`KERNEL_FORMAT_VERSION` becomes the value on `dev` plus one,** once for the whole landing: this table, the column of decision 3 and the columns and the index of decision 15. No migration is written: the design is not released.
- **No turn has a lifetime of its own.** A turn lives as long as its session and is removed with it (decision 16), or by a rewind, which is part 7's.
- **No count of turns is capped.** Every statement of this part visits rows in proportion to what it returns: read on Postgres in a session of 100,000 turns, a page of 101 visited 101 rows and the read of a line's state visited 1.

Reason: the source's decision 2, with the owner's columns of part 2 and the ground row of decision 8. A key of `(session_key, number)` keeps a session's turns together and in order, which is how every reader wants them.

### 3. A turn's number comes from a counter on the session's row, and never from a clock

This landing adds one column to part 2's table: `vfs_sessions.turn_counter`, `BigInteger`, not null, `server_default="0"` as `src/vfs/models/rows.py:482` writes a counter's default. `open_session` (part 2, decision 5) names it 0 in its insert. It holds the last number handed out.

- **A number is taken with `store.next_number(transaction, sessions.c.turn_counter, sessions.c.session_key == key)`,** which is `UPDATE vfs_sessions SET turn_counter = turn_counter + 1 WHERE session_key = :k RETURNING turn_counter`.
- **Two starts never take one number.** Run on Postgres at READ COMMITTED: a second take in the same session waited for the first transaction and then returned the next number; a take in another session did not wait. On SQLite a `commit` is the file's one writer.
- **The counter is never lowered.** A rewind removes rows and leaves the counter, so a removed turn's number is never given to another turn. Run on both engines: after turns 990 to 1000 were removed, `msg_990` started again was numbered 1001.
- **Numbers may skip.** A start that loses a race for a new id has taken a number it does not use (decision 5). Nothing reads a gap as a fact.
- **What the counter's row lock holds off, run on Postgres.** While a take was not committed: a plain read of the session's row, a `FOR KEY SHARE` read of it as `resolve` sends, and a read of the session's turns did not wait; a touch of `last_used_at` waited, and so did the close and the free of a removal ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)). A take while another transaction held the row `FOR KEY SHARE` did not wait; while a start held it so, the close did not wait and the free did. So a `start_turn` holds off, for one commit of three statements, another `start_turn` of the same session, that session's touch, which part 2 writes behind on the store's own task, and that session's removal. A start of another session waits only when a writer of part 2 that locks several sessions' rows, a touch flush or an expiry's close, holds its row while it waits on this one, and then for one commit of each (run by the review). No read waits.

Reason: the source's decision 4, and the rule that an order is a counter. A counter on the session's own row serializes the starts of one session and nothing else. The column is added here and not in part 2 because the counter has no reader until turns exist; the overview's table for `vfs_sessions` names "a counter for turn numbers", and part 2's table as written has none.

### 4. A turn id is held to the session id's rule whole, and the host always gives it

```python
def check_turn_id(id: object, *, op: str = "start_turn") -> str: ...
def turn_refusal(detail: str, *, op: str = "start_turn") -> ValidationError: ...
```

Both are added to `src/vfs/session_ids.py`. `check_turn_id` and `check_session_id` share one private body that takes the words "a turn id" or "a session id" for its messages.

- **A lawful turn id is one segment of a vfs path, written as a path keeps it, of at most 255 bytes in UTF-8.** It is a `str`. It is not empty or blank. It holds no `/`, NUL, control character or lone surrogate, and none of the format and bidi characters a path refuses. It is in NFC with no space at either end. It is not `.`, `..`, `.vfs` or `.agents`. This is `check_session_id`'s rule with no term added or taken away (`session_ids.py:41-71`).
- **An id is kept exactly as given** and compared by bytes: `turn_id` is a `BytewiseString`, which pins `COLLATE "C"` on Postgres (`rows.py:175`).
- **An id need only differ from the other turns of the same session.**
- **A value that is no `str` raises `TypeError`,** "a turn id is a str, got int", as a session id's does. Any other unlawful id raises `ValidationError` with one `vfs.invalid` error (`src/vfs/result_errors.py:134`) that names the rule broken, and `Outcome(ops=(op,))`. The length is checked first, so a refusal that repeats an id is bounded. No statement is sent for a refused id.
- **The id is required.** `start_turn()` with no id raises `TypeError`, as a missing argument does. vfs makes no turn id.
- **Parts 7 and 8 check `before_turn` with the same function** and pass their own `op`.

Reason for the rule: the source's decision 3 gave a turn id "spec 2's rule for a session id, so that the guide's one sentence about an id is true of both". That rule has since become "anything one segment of a vfs path allows" (the plan, "Rulings in force"), and this decision keeps the two ids on one rule. The rule admits the ids the studied stacks make, which are 16 alphanumerics, UUIDs and `msg_…` (the source's decision 3), and an application's own ids outside ASCII. It refuses what no engine stores (NUL) and what would make two ids that print alike. A turn id that is one path segment may later be written into a path or a file name without a second rule.

Reason for a required id: **Decided 2026-12-12** (the plan's ruling 1): "A host passes ids and nothing else." A turn is the host's message, and the host holds its id. An id vfs made would be a second name for the same message, which the host would have to read back and store before it could rewind; and a host that called `start_turn()` on each of three requests of one message would make three turns. The source's made id, its four tries and its `vfs.internal` refusal are not built. This departs from the overview's list of public names, which gives `start_turn(id=None)`.

### 5. `start_turn(id)` is one read when the turn is there, and one commit of three statements when it is not

```python
async def start_turn(self, id: str) -> Turn: ...

@dataclass(frozen=True, slots=True)
class Turn:
    id: str
    number: int
    started_at: datetime
```

The steps, for a handle whose `SessionRef` is `ref`:

1. `check_turn_id(id)`. A refused id sends nothing.
2. **The read, in a `query`.** `SELECT t.number, t.started_at FROM vfs_sessions s JOIN vfs_session_turns t ON t.session_key = s.session_key AND t.turn_id = :t WHERE s.owner_id = :o AND s.id = :i AND s.removed_at IS NULL`. A row is the turn: go to step 4. Read on both engines: one probe of `uq_vfs_sessions_owner_id` and one of `uq_vfs_session_turns_id`. The read names a live row alone, as `resolve` and `find` do: a closing row is a session that is not stored (part 2, decision 8). Run on both engines: on a closing row the read without the term found the turn and the read with it found nothing, as `resolve` did ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)). A `start_turn` on a closing row then reaches step 3 and raises its class of `vfs.not_found`.
3. **The store, in a `commit`,** when the read found nothing. (a) `resolve(store, transaction, [ref])`. With no key the call raises the class of `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session", and nothing is written. (b) `next_number` of decision 3. (c) `store.upsert_rows(transaction, turns, [row], key=("session_key", "turn_id"), update=())`, which is `INSERT … ON CONFLICT (session_key, turn_id) DO NOTHING`, with `started_at = store.now()`. (d) Only when the insert wrote no row, `SELECT number, started_at FROM vfs_session_turns WHERE session_key = :k AND turn_id = :t`: another start of the same id stored it first, and that row is the turn.
4. The handle's turn becomes that `Turn` (decision 7), and the call returns it.

- **The turn is stored when the call returns.** It is written with `commit` and is not put behind. So `turns()`, a rewind and a fork, in any process, see a turn in which nothing else happened.
- **Two starts of one new id make one turn.** Run on both engines: 32 starts of 16 ids at once, each on its own connection, left 16 rows with 16 different numbers, and every caller of one id was answered the same number. On Postgres the second start of an id waited at the counter until the first committed, took the next number, wrote no row, and read the first one's turn.
- **A retry is safe.** The store runs a transaction's function again from its first statement when the engine asks for a retry (`store.py:600-615`), and a try that is rolled back gives its number back with it.
- **`start_turn` is not a use of the session.** It does not move `last_used_at`: the use is the call that made the handle (part 2, decision 9).
- **It judges no right.** The handle was made for the caller's authority, and its session was found under that authority's owner id. No file is read or changed.
- **The synchronous face has the twin** `Session.start_turn(id) -> Turn`, through `_await` (`src/vfs/sync.py:972`).

Reason: the source's decision 4, with the session found by part 2's names. The read comes first because a turn spans several requests and most starts find their turn: a read never waits on a writer, takes no number and takes no row lock. The call returns a `Turn` and not the id, which the caller already holds; the number and the time are what the caller did not have.

### 6. A second `start_turn` of an id carries the turn on, a removed turn starts again as a new one, and `start_turn` never rewinds

- **An id the session has is carried on.** It is one read and no write, at any number of calls, from any handle and any process. It answers the same `Turn` as the first call did.
- **This holds for an earlier turn.** With `msg_4` and `msg_5` stored, `start_turn("msg_4")` puts the handle in `msg_4`. Nothing is removed and `msg_5` stays.
- **A removed turn's id starts a new turn.** After a rewind removed `msg_5`, `start_turn("msg_5")` finds no row and stores one, with a number above every number the session has given out.
- **`start_turn` never rewinds, and no call of vfs infers an edit from the ids it is shown.** A host that throws a message away calls `rewind`, which is part 7's.

Reason: the source's decision 5. A turn often spans several requests, and a request is sometimes sent twice; both must be harmless. A late request for an earlier message does happen: a tool's result for `msg_4` can arrive after `msg_5` has started.

### 7. The turn is on the handle, two handles hold their own, and the store holds no current turn

```python
@property
def turn(self) -> Turn | None: ...
```

- **The handle gains a fifth slot, `_turn`,** which holds the `Turn` the last `start_turn` on that handle returned, or `None`. `session.turn` returns it and does no I/O.
- **It is the one value of a handle that changes.** The handle's docstring is corrected to say so. Everything else on a handle is as part 2 leaves it.
- **A call takes the handle's turn when the call begins.** Each forwarded method reads the slot once, at its start, into the label of decision 15. A `start_turn` on the same handle part-way through a long call does not move that call, the verbs a line runs, or any record they leave.
- **Two handles of one session hold their own turns.** One may be in `msg_4` while another is in `msg_5`, in one process or in two. Each files what it does under its own turn, and neither moves the other.
- **The session's row has no column for a current turn.** `turn_counter` is the last number handed out and names no turn a handle is in.
- **A handle does not learn that its turn was removed.** `session.turn` goes on returning the value. What its calls are then answered is part 7's, which reads the test of decision 9.
- **The synchronous face has the property** `Session.turn`.

Reason: the source's decision 6. Two requests on one session must not fight over a pointer. A stored current turn would be written by every `start_turn` and read by every call, and a second device would move the first one's records to its own message. The request already knows its message, so the request carries it.

### 8. A handle that has started no turn files under number 0, which is outside every turn

```python
NO_TURN: Final = 0
```

- **Every record a call leaves names one number, known when the call begins, with no statement.** It is the number of the handle's turn, or 0 when the handle has started none.
- **Number 0 is no turn.** It has no id, `turns()` never lists it, and no `before_turn` can name it. It needs no row: a session that never starts a turn has no row in `vfs_session_turns` unless a line changes its shell's state (decision 11).
- **Number 0 is below every turn.** A record filed under 0 is earlier, by number, than every turn's. The plan's row for part 7 removes "that turn and every later one", and 0 is neither a turn that can be named nor later than one; so, read with that row, no rewind removes what is filed under 0. This part states the number. Parts 7 and 8 own the cut and what a fork is given.
- **A host that never calls `start_turn` has a whole session.** It is shown files, its shell keeps its state, its calls name the session, and all of it is filed under 0. It has no turn to rewind to or fork at.
- **A handle outside every turn is not moved into one.** In a session that has turns, a handle that starts none still files under 0. It does not look the session's turns up.
- **Its shell is the ground's.** A line run outside any turn starts from the ground row's state and stores to it (decision 11). It does not see a directory a turn moved to, and a turn sees the ground's state only until a turn at or below its own stores one.

Reason: three, and each reverses the source's decision 7, which filed such a record "under the session's latest turn, found when the record is written".

- *One number for one call, in every store.* A call's row is filled when the call begins, by spec 2's decision 11, with no read. A stamp is written later, on the store's own task. A change's record is written on the mount, in the change's own transaction (the plan's ruling 4), and a mount cannot read the kernel store's tables there. Under the source's rule the three would find "the latest turn" at three different instants, and the mount would need a read of the kernel store before every change through such a handle.
- *vfs makes no turn.* With no turn yet, the source made a first turn with an id of its own. That is an id the host never passed, against ruling 1, and a row written on the path of a read.
- *A rewind undoes only what a named turn did.* A handle that started no turn may be a background task that has nothing to do with the newest message. Filed under the latest turn, its changes would be put back by a rewind of a message it never served.

The number costs a stamp nothing: the stamp stored last is current whatever its number (decision 17, by part 5's decision 5). It costs a rewind its reach: no rewind removes what is filed under 0. A host that uses turns starts one on every handle, so that a rewind reaches its work, and decision 19 says so as a rule.

### 9. A number is live when it is 0 or a row of the session holds it

```python
def turn_is_live(tables: KernelTables, session_key: ColumnElement[int], number: ColumnElement[int]) -> ColumnElement[bool]: ...
```

It returns the SQL predicate `:n = 0 OR EXISTS (SELECT 1 FROM vfs_session_turns WHERE session_key = :k AND number = :n)`, for another part to put inside its own statement. Run on both engines: number 0 with no row is live, a number with a row is live, and a number with no row is not; the `EXISTS` is one probe of the primary key.

- **A dead number belongs to nothing else.** The counter is never lowered (decision 3), so a record that names a removed turn's number is never taken for a later turn's.
- **A session removed and made again has a new key** (part 2, decision 8), so a record of the old session names no row of the new.
- **This part gives the test and nothing more.** That no stamp of a dead number is stored, and so none is current, is part 5's rule (its decision 5); the statements that apply the test where a stamp is written, `live_numbers` in `write_stamps` and `turn_is_live` in `forget_beneath`, are part 7's (its decision 7), with the test that a stamp of a removed turn put before a rewind and flushed after it is not stored. What a call through a handle in a removed turn is answered is part 7's (its decision 8).
- **A late stamp is never "a record that belongs to nothing" in the table.** Stored, it would delete the path's stamps of later live turns and be read as current, by part 5's rule that the stamp stored last is current: run on both engines, a late stamp of a removed turn 5 deleted turn 6's stamp and read as current, and with the read of live numbers it was dropped and turn 6's stamp stood ([part 5's probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)).

Reason: the source's decision 8. A rewind cannot wait for every process, so a record put behind before a rewind may arrive after it. Because the counter never gives a dead number again, the test tells such a record from every later turn's, and the part that writes the record drops it there.

### 10. A session keeps its shell's directory and its exported variables, and nothing else of the shell

| Part of the shell | Kept | Why |
|---|---|---|
| The working directory | Yes | A new bash process starts where its parent stood. |
| Every exported variable that holds a scalar, `PWD` and `TMPDIR` left out | Yes | A new bash process inherits its environment. The host sets those two for every line. |
| Variables that are not exported, `OLDPWD` among them | No | A new process does not inherit them. |
| Functions, `export -f` included | No | A function is a parsed body, and keeping it would parse it again on every line. |
| Options, `shopt`, aliases, traps, the directory stack, the positional parameters, `$?` | No | A new process has none of them. |
| History | No | See below. |

- **The rule in one sentence:** each line of a session is a new bash process, started in the directory where the session's last line ended, with the environment that line had exported.
- **`Session.cli` takes `cwd: str | None = None`.** `None` starts the line in the session's directory. A path starts the line there, with the session's variables. The synchronous twin takes the same. `fs.cli`, which has no session, keeps `cwd="/"` and keeps nothing.
- **A session with no stored state starts a line at `/` with `ENVIRONMENT`,** as today (`host.py:151-156`).
- **The stored variables are the whole environment of the next line.** A line that ran `unset HOME` leaves a session with no `HOME`. The host adds the variables of `HOST_SET` and nothing else.
- **`HOST_SET: Final = frozenset({"PWD", "TMPDIR"})`,** in `src/vfs/shell/host.py`, names the variables the host sets for every line. A name in it is never stored, so a line's `export TMPDIR=/x` does not outlive the line. `PWD` is set from the directory (`host.py:267`). `TMPDIR` is set by part 3 from the session's folder (its decision 17); it is left out here whether or not part 3 has landed, because a stored copy would hand a session that was given a copy of this state the folder of another session, which the plan's ruling 9 closes to it.
- **The line starts at the stored path as text.** Whether the directory still exists, and whether the caller may still list it, is found by the line's first verb, as it is for a `cwd` a caller gives today (run: a line started in `/nowhere` runs, and `ls` there answers "No such file or directory").
- **History is not kept.** `history` and `fc` go on answering "not supported in this shell". The plan left this to this part.
- **`exec` is left as it is.** It runs one program with the `cwd` and `env` its caller gives (`session.py:440-451`) and is no line of the session's shell.
- **A member added to an audience runs with what the earlier members' lines left.** By the plan's ruling 20, a member added to an audience starts the session's next line with the directory and variables its earlier lines left, including text a line read under the earlier members' rights and exported. A host that must not share them makes a session for the new people.

Reason: the source's decision 9. The environment and the directory are what one Unix process hands the next, so the rule needs no list of its own and matches what bash does. Reason for no history: bash run on one line keeps none; the host keeps the messages; the call log of spec 2 keeps the text of every line with its session and turn (decision 15); and a history would be one write of the whole line on every line, where the state of decision 11 is written only when a line changes it.

### 11. The state is read when a line starts, and stored on the turn's row when a line ends having changed it

```python
class ShellState(NamedTuple):
    cwd: str
    env: tuple[tuple[str, str], ...]   # sorted by name; HOST_SET left out

START_STATE: Final = ShellState("/", tuple(sorted(ENVIRONMENT)))   # in src/vfs/shell/host.py, beside ENVIRONMENT
```

**The stored form** is one text: a JSON object, `{"cwd":"/notes","env":{"HOME":"/","LC_ALL":"C.UTF-8","PATH":"/usr/bin:/bin","TZ":"UTC"}}`, with keys sorted, no spaces, and characters outside ASCII written as themselves. JSON writes a control character as an escape, so the text holds no NUL and both engines store it. `encode_shell_state` and `decode_shell_state` in `src/vfs/turns.py` are the one pair that writes and reads it.

**A line starts.** A line is no read verb in the sense of rule 3 of the kernel store's rules (`kernel-store.md:162`): every line through a session sends one read of its state, in a `query`, before it runs, as the source's decision 10 did, and writes nothing unless the state changed. After every refusal that needs no statement (a consulting policy, a system caller, a `limits` that is refused), the read is, with `n` the number of the label:

```sql
SELECT shell_state FROM vfs_session_turns
WHERE session_key = (SELECT session_key FROM vfs_sessions WHERE owner_id = :o AND id = :i AND removed_at IS NULL)
  AND number <= :n AND shell_state IS NOT NULL
ORDER BY number DESC LIMIT 1
```

- No row is `START_STATE`. A session that is not stored, a closing row among them, reads no row. Run on both engines: on a closing row the read without `removed_at IS NULL` found the state and the read with it found nothing ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)).
- The session's key is a scalar subquery and not a join. Read on Postgres in a session of 100,000 turns with 50,000 stored states: this form walked `ix_vfs_session_turns_state` backwards and visited 1 row; the same read written as a join read every state of the session at or below the number and sorted them.
- A `cwd` the caller gave replaces the state's directory for this line, and only for this line.
- A stored text that does not decode refuses the line with one error, `classified(ErrorKind.internal, None, detail="the shell's stored directory and variables could not be read; vfs wrote them, so report this")`, and nothing runs. vfs alone writes the text.

**A line ends.** When the machine reports that the line ran to its end (decision 13), the host builds the end state part by part:

- **The directory to store** is `normalize_path` of the line's end directory (`src/vfs/paths.py:533-555`), the form the storage stats and stores, and the end directory and the start directory are compared in that form. When the two differ, the normalized end directory is stored; otherwise the directory of the state the line read when it started is kept, `/` when it read none. A normalized end directory that `validate_path` refuses (`paths.py:575-597`) is not stored, and the session's own directory is kept with the line's variables. A line given a `cwd` that it does not leave therefore never stores that `cwd`, whatever else it changes.
- **The variables to store** are the line's end variables, by decision 12.
- **So a stored directory is a normalized path that a `cd` of the line reached and that passes `validate_path`.** The machine sets a shell's directory in one function, the `cd` builtin, and only after a `stat` found its target a directory (`crates/vfs-shell/src/machine/builtins/nav.rs:242-248`, `:320-327`, `:352-358`). It keeps the text typed, while the storage stats the normalized form, which strips the whitespace around each segment and drops empty and `.` segments before `validate_path` measures it (`paths.py:533-555`, `:575-597`, "the gate normalizes before calling"). Run on `dev` through `fs.cli`, a `cd` to `/notes` followed by 1,000,000 spaces, by 3,000 tabs, by two 0x1c characters, by 2,000 `./` segments or by 2,000 slashes each exited 0 and `ls` then listed `plan.md`; `pwd | wc -c` printed 1000007, 3007 and 9 for the first three, and 7 for the last two, which the shell folds itself; `normalize_path` of each text typed is `/notes`, 6 bytes, which `validate_path` passes and decision 11's encoding stores as 25 bytes ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)). The text typed is never stored. A given `cwd` is not checked today: run on `dev`, a line given 5,001 bytes ran and `pwd | wc -c` printed 5002; `cd sub` from it failed, status 1, and left it there, so such a line stores nothing; `cd ..` and `cd /notes` from it reached `/` and `/notes`; and a `cd` to a path of 1,100 bytes failed, status 1 ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)).

When the state so built differs from the state the line read when it started, `START_STATE` when it read none, it is stored through `record_after`, before `cli` returns, in one transaction: `resolve`, then

- for a number of 1 or more, `UPDATE vfs_session_turns SET shell_state = :state WHERE session_key = :k AND number = :n`;
- for number 0, `store.upsert_rows(transaction, turns, [row], key=("session_key", "number"), update=("shell_state",))` with `turn_id` null, which makes the ground row the first time and replaces its state after.

What follows:

- **A line that changes neither the directory nor an exported variable writes nothing.** Its whole cost to this part is the one read.
- **A line given a `cwd` that does not leave it** does not move the session's directory. When it exports or unsets a variable, the session's own directory is stored with the new variables.
- **Nothing is stored** when the line did not parse, or when a budget, the deadline or a cancel ended it. Where a cut line stood is an accident of the cut. A line that ends by `exit` ran to its end, and its state is kept.
- **A later turn starts where the earlier one ended,** with no copy made when the turn starts: its first line reads the nearest state at or below its number.
- **A line in an earlier turn starts from that turn's state,** not from a later turn's.
- **Two handles in two turns.** A handle in turn 4 reads the nearest state at or below 4 and stores on row 4. A handle in turn 5 reads row 5's state once row 5 has one, and row 4's until then.
- **An update that matches no row stores nothing.** That is a line whose turn a rewind removed. Run on both engines: 0 rows. What that line is told is part 7's.
- **A session that is not stored** when the line ends: nothing is stored, and the result carries one warning of the kind `vfs.not_found`, "the shell's directory and variables were not kept: the session is not stored".
- **A store that cannot be read** when the line starts refuses the line with the store's fact, through `refused_line` (`host.py:209-211`), and nothing runs. A session that cannot find its shell does not guess a directory.
- **A store that cannot be written** when the line ends leaves the result as it is, with the one warning of the kind `vfs.unavailable` that `record_after` returns (`store.py:253-268`). The line ran, and its result is not lost.
- **On SQLite a line that stores its state waits for the root file's one writer,** behind a mount's batch, up to the store's four tries of five seconds (`kernel-store.md:30`); past them the line keeps its result with one `vfs.unavailable` warning, as above. A `start_turn` that stores a turn waits the same way and then raises the store's fact (decision 20).
- **Part 4's save follows the store.** Once part 4 has landed, `_session_cli` calls part 4's `_with_saved_output` on the `Run` that `run_session_cli` returns, after the state is stored and before the reply is returned (decision 21). So a cut line's directory and variables are kept whether or not its save succeeds, and a warning of the store and one of the save can stand on one `Run`.
- **The state is a record after, in the kernel store's sense** (rule 6 of `kernel-store.md:158-167`), and none of it is put behind.

Reason: the source's decision 10. Storing only a change keeps the common line to one read. Reading the nearest earlier state lets a rewind and a fork restore the shell by removing or copying rows, with no second rule to keep in step; those parts say so for themselves.

### 12. The kept variables are bounded by `SHELL_ENV_BYTES`, and two lines at once leave the state of the one that ends last

- **`SHELL_ENV_BYTES` is 32,768.** It counts the UTF-8 bytes of the names and the values of every exported variable that holds a scalar, as the machine holds them when the line ends, with the names of `HOST_SET`, `PWD` and `TMPDIR`, left out. Reason: neither is stored, and `PWD` holds the directory as typed, so a `cd` padded with 40,000 spaces exports a 40,011-byte `PWD` line (run on `dev`); counted, it would cost a kept `export` and its warning would blame the variables, though only the normalized directory and the variables are stored. It is the shell crate's constant `ENV_BYTES`, in `crates/vfs-shell/src/machine/mod.rs` beside `MEMORY_BYTES` (`mod.rs:69`). The binding adds it to the module as `SHELL_ENV_BYTES`, as it adds the crate's `BUDGET_STATUS` as `SHELL_BUDGET_STATUS` (`crates/vfs-core/src/python.rs:852`), and Python reads it as `extension().SHELL_ENV_BYTES`, as it reads the shell's other constants (`src/vfs/shell/budgets.py:46`).
- **Over the bound, the directory is kept and the variables are not.** The stored state is the line's new directory with the variables the line started with. The result carries one warning of the kind `vfs.budget_exhausted.truncated` (`result_errors.py:144`): "the line left <n> bytes of exported variables and a session keeps 32768; the directory was kept and the variables are as the line found them".
- **The stored directory is a normalized path that passes `validate_path`** (decision 11), so it is at most `MAX_PATH_LENGTH` bytes, 1,024 (`src/vfs/paths.py:41`), and holds no control character, which `validate_path` refuses. A given `cwd` is never stored unless a `cd` reached it, and a padded `cd` stores its normalized form, never the text typed.
- **The stored text is bounded by the bytes counted.** JSON writes a control character as six bytes, a `"` or a `\` as two, and a variable with a one-byte name and an empty value as seven bytes, `"A":"",`, for one counted. So a stored text is at most `7 × SHELL_ENV_BYTES + 2 × MAX_PATH_LENGTH + 19` bytes, the 19 being the frame `{"cwd":"","env":{}}`: 231,443 bytes. Run in Python with the encoding of decision 11: one variable of 32,767 control characters stored 196,628 bytes; 3,392 variables of the shortest distinct names and empty values, 6,731 bytes counted, stored 27,102; a directory of 1,024 double quotes stored 2,066 ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)). A stored directory holds no control character, so the directory is at most doubled: a `"` or a `\` passes `validate_path` (run: a directory of 20 double quotes) and is written as two bytes, and any other character as itself.
- **It is not a budget of the line.** It is in no `limits`, spends nothing while the line runs, and ends no line.
- **Two lines at once on one number.** Each starts from the state stored when it started. Each stores its own end state when it ends, if it changed anything. The state left is the state of the line that ended last, whole. The two are not merged. Run on Postgres: a second store of one turn's state waited for the first one's commit, and a read of the state meanwhile did not wait.
- **A line that changed nothing never overwrites the state another line stored.**

Reason: the source's decision 11, with the bound counted where it is enforced. The state is read at the start of every line, so its size is a cost on every line; 32,768 bytes is the source's figure and is many times a typical environment. It bounds one session's shell and no corpus. Two bash processes started from one parent do not merge their environments either, and a state write that was refused would have nowhere to go, since the line has already run.

### 13. The machine reports where a line ended, only when it ran to its end

- **`Step` gains `end: Option<EndState>`,** present only with `Status::Done`, beside `terminal` (`crates/vfs-shell/src/machine/mod.rs:566-567`). `EndState` holds the top-level shell's `cwd`, the byte count of decision 12, and `exported: Option<Vec<(String, String)>>` from `Shell::exported` (`shell.rs:482`), which is `None` when the count is over `SHELL_ENV_BYTES`. A subshell's directory is never reported: it changed a copy.
- **Where it is built.** The top-level `Shell` is a local of the root future of `exec::run_line`, which returns the status alone (`crates/vfs-shell/src/machine/exec/mod.rs:87-121`). Before that future returns `Ok`, after `flush_all` and the writes refused only as the line ends, it builds the `EndState` from `sh` and gives it to the hub; `Machine::step` takes it on `Status::Done` as it takes the terminal span (`mod.rs:641-645`). No other path sets it, so a line that returns `Err` or is ended reports none.
- **The wire gains the key `end`,** written only on done, as `terminal` is (`crates/vfs-shell-wasm/src/wire.rs:325-334`): `"end":{"cwd":…,"bytes":…,"env":[[name,value],…]}`, with `env` left out over the bound.
- **The binding gains the getter `end_state`,** `(cwd, bytes, env | None) | None`, kept as `terminal_span` is (`crates/vfs-core/src/shell_binding.rs:100`, `:309`), and `src/vfs/_native.pyi` declares it.
- **`src/vfs/shell/host.py` gains `run_session_cli(fs, line, authority, lines, *, state, limits, stdin) -> tuple[Run, ShellState | None]`.** It runs the line from `state` and returns the result, which already carries the warning of decision 12 when there is one, and the end state, or `None` for a line that did not run to its end. `run_cli` and `run_line` keep their signatures and their answers, so `fs.cli` is unchanged by this part. This part adds no field to `Run`; part 4 adds `Run.saved` (its decision 12), which this part neither reads nor sets.
- **Variables over the bound do not cross the wire.** A line may hold 64 MiB of memory (`mod.rs:69`; run), and the machine counts before it serializes.

Reason: the facts a line's end state is built from live in the machine, and the one precedent for a value reported only on done is the terminal span. The oracle rule of AGENTS.md holds: the count is made in the crate, once.

### 14. `session.turns(...)` returns one bounded page, oldest first

```python
async def turns(self, *, after: str | None = None, limit: int | None = None) -> TurnPage: ...

@dataclass(frozen=True, slots=True)
class TurnPage:
    rows: tuple[Turn, ...]
    next_after: str | None

TURNS_PAGE_DEFAULT: Final = 100
```

- **Two statements in one `query`:** part 2's `find` for the session's key, then `SELECT number, turn_id, started_at FROM vfs_session_turns WHERE session_key = :k AND number > :after ORDER BY number LIMIT :limit + 1`. The extra row says whether there is more and is not returned.
- **The key is bound, and is neither joined nor a subquery.** Read on Postgres in a session of 100,000 turns: by a bound key the first page of 101 and a page after turn 50,000 each visited 101 rows of the primary key; written as a join, the page after turn 50,000 read 50,000 rows and sorted them. With the key as a subquery the recorded run visited 101 rows, and an earlier run of the same statement, on other statistics and not recorded, chose a sort of the whole session; a bound key leaves the planner no such choice.
- **The order is the number's.** `next_after` is the last number of the page in decimal, or `None` on the last page. `after=None` starts after 0, so the ground row is never listed. `after` is a value a page returned, a decimal number from 1 to 9223372036854775807 with no sign and no leading zero, or the call raises `vfs.invalid`, "after is a value a page returned", before any statement. Run: a page after 9223372036854775807 ran on both engines and returned no row; after 9223372036854775808, the SQLite driver raised `OverflowError` at the bind ([the fourth probe](probes/part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do_output.md)).
- **A cursor is a position and not a turn,** so a rewind between two pages cannot strand it: the next page holds the turns numbered above it that are left.
- **`limit=None` is `TURNS_PAGE_DEFAULT`.** A `limit` is an `int` from 1 to `INT_CEILING` (`src/vfs/steps.py:83`), or the call raises `vfs.invalid`, "limit is an int from 1 to 2147483647". These are the words and the range of part 2's decision 11.
- **A session that is not stored, and a session with no turn, give an empty page.**
- **It is not a use of the session,** and it judges no right. The handle is the reach: a call for other people has another owner id and so another session (the plan's ruling 19), and is shown an empty page. A member added to an audience is shown the turns of every session of that audience, by the plan's ruling 20.
- **The synchronous face has the twin** `Session.turns(...)`, through `_await`.

Reason: the source's decision 20, in the shape of part 2's page. A host that supplies its own message ids needs a listing to show a conversation's turns and to find where a rewind may cut; a page is bounded because a session's turns are not.

### 15. A call's row names its session's owner id, its session, its turn's id and its turn's number, and one index finds them

This part is one pull request, opened after part 5 and spec 2's part 5 are on `dev`; no piece of it lands before them. This decision fills spec 2's `turn_id`, and adds two columns and one index to `vfs_calls`.

| Column | Type | Holds | State |
|---|---|---|---|
| `session_owner_id` | `BytewiseString(255)`, null | The owner id of the session the call was made through. | added |
| `session_id` | `BytewiseString(255)`, null | The session's id. | spec 2's, filled there |
| `turn_id` | `BytewiseString(255)`, null | The id of the turn the handle was in when the call began. Null outside any turn. | spec 2's, filled here |
| `turn_number` | `BigInteger`, null | The turn's number, 0 outside any turn. Null for a call made through no session. | added |

`ix_vfs_calls_session` is on `(session_owner_id, session_id, turn_id)`, partial where `session_id IS NOT NULL` on both engines.

- **What "the calls of this session and turn" needs.** A session is its owner id and its id together: two owners that say one id have two sessions (the plan's ruling 2). Spec 2's row holds the id alone. Its column `owner_key` is "one value for this actor with exactly these subjects" (its decision 4), and the actor is no part of a session's owner (the plan's ruling 14); an audience's id is a number vfs made, which no column of the row holds. So the owner id is added. With it, `WHERE session_owner_id = :o AND session_id = :i AND turn_id = :t ORDER BY started_at` is one range of one index, and `turn_id IS NULL` in its place returns the session's calls outside any turn.
- **The index holds the turn's id and not its number,** because the id is what a host holds, and a turn a rewind removed has no row left to look its number up in while its calls still stand in the log.
- **The number is a column and no part of the index.** It tells apart two turns that bore one id, the one a rewind removed and the one started again, and it orders a session's calls turn by turn.
- **`started_at` is no part of the index.** Measured at 1,000,000 calls, each index built in one pass: with it the index took 133 bytes a call on Postgres and 141 on SQLite; without it, 22 and 105, because Postgres stores once a key that many rows repeat. A turn's calls are few enough to sort.
- **What fills them.** `src/vfs/call_ids.py` gains `SessionLabel`, a `NamedTuple` of `owner_id`, `id`, `turn_id` and `turn_number`. `session_scope` takes a `SessionLabel` in place of the id, and `current_session(kernel)` returns it in place of `current_session_id`. The handle binds `SessionLabel(ref.owner_id, ref.id, turn.id, turn.number)`, or `(…, None, NO_TURN)` outside any turn, around each call it forwards, read once when the call begins (decision 7). `Call` gains `session_owner_id` and `turn_number`, and the call log fills all four from the label when the call begins. A verb run by a line carries its line's label, as spec 2's decision 11 has it for the session.
- **A storage may read the label,** since `call_ids` imports no part of vfs (spec 2's decision 10). What a mount writes is part 9's, which reads this same label and binds no second carrier (part 9's decisions 5 and 6), so the call's row, its stamps and its record on the mount name the one number the handle read when the call began.
- **Two lives of one name share the log's session columns.** A name removed and made again is two sessions that share the owner id and the id in the log, and their turn numbers both begin at 1. While the new session stands, its calls are those that began at or after its `created_at`.
- **`start_turn` and `turns` leave no row.** By spec 2's decision 1 a call is an entry into a routed op, `cli` or a change of the mount table, and they are none of these.
- **Spec 2's flush becomes 38 binds a row** (its decision 13), still one compiled statement at any size.
- **This departs from spec 2's decision 14,** "No index is made on … `session_id`". Its reason was that each index is paid on every call. Measured on both engines at 1,000,000 calls, every one of them through a session, which is the dearest case: the index is 28 bytes a call on Postgres and 129 on SQLite; with the two columns and the filled `turn_id` a call's row grows from 351 to 451 bytes on Postgres and from 391 to 579 on SQLite; a flush of 1,024 calls took 23.2 ms where it took 18.9 on Postgres, and 9.4 where it took 7.2 on SQLite, on the store's own task. What it buys: the calls of one session and turn in 0.09 ms on Postgres and 0.01 on SQLite, against 22 and 20 ms through the time index when the reader already knows the day, and 59 and 143 ms with no window, which is a scan that grows with the log.

Reason: the plan gives this part "what fills `turn_id` on a call's row", and a turn id alone finds nothing: it is unique only within a session, and a session is not named by its id alone. A conversation's audit, "what did this session do in this message", is the question the log is asked about a session, and it should not cost a scan of every caller's day.

### 16. `remove_turns` joins the reclaim, and nothing of this part is written behind

```python
async def remove_turns(store: KernelStore, transaction: Transaction, session_key: int, limit: int) -> int: ...
```

- It is `store.delete_where(transaction, turns, key=(turns.c.session_key, turns.c.number), where=turns.c.session_key == session_key, limit=limit, order_by=turns.c.number)`, and returns the rows it deleted. The ground row goes with the others.
- **It is appended to `SESSION_CHILDREN` after part 5's `remove_stamps`,** so the tuple reads `(remove_stamps, remove_turns)`: the stamps, which name turns by number, then the turns, then the marker.
- Run on both engines at `DESTROY_CHUNK`, 5,000 (`src/vfs/kernel_store/destroy.py:41`): a session of 12,001 turns went in chunks of 5,000, 5,000 and 2,001 on SQLite, and one of 100,000 in 20 chunks on Postgres, each by the primary key, with every other session's rows left.
- **It is defined in `src/vfs/kernel_store/session_children.py`,** beside part 5's `remove_stamps` (part 5, decision 16), which imports the store and the kernel's tables and nothing of `vfs.kernel_store.sessions`. Reason: `SESSION_CHILDREN` is a module-level tuple of `sessions.py`, and `turns.py` imports `sessions.py` for `resolve` and `find`, so `remove_turns` defined in `turns.py` would make the two import each other.
- **This part adds no discard to step 2 of a removal and registers no destroyer and no kind.** A turn is written by `commit` and the shell's state by `record_after`; neither is put behind, so nothing of this part waits in a buffer when a session is removed. A `start_turn` or a state store that races a removal either resolved its key before the close, commits before the free, which waits for its `FOR KEY SHARE` read, and its row is reclaimed with the rest; or resolves after the close, finds no key, and writes nothing. The close does not wait for it (run, decision 3).

Reason: part 2's decision 14 gives one order for a removal and for the destroy pass, and asks each later part for its function.

### 17. A stamp is filed under the number its call's label held, and a stamp written before this landing stays under 0

- **Before this landing** every stamp is filed under 0 (the plan, "The order"). Those rows are not moved or rewritten: the design is not released, and 0 says of them what is true, that they were shown outside any turn.
- **From this landing** a stamp's `turn_number` is the number of the label its call began with. A stamp that is written behind and stored after its handle has moved to another turn still names the turn its call began in.
- **The turn rides where the session rides.** Part 5 owns how a line's session reaches the verbs the line runs; the number is in the same label, so a verb inside a line files under the turn of the handle that ran the line.
- **A stamp filed under a number below another stamp of the same path is current.** Part 5's decision 5 rules it: the current stamp is the one stored last, and each stamp deletes the path's stamps of a higher number. So a read or a change through a handle carried on in an earlier turn (decision 6), or through a handle outside every turn in a session that has turns (decision 8), is remembered at once, and one read through any handle clears a refusal. Run on both engines: turn 5's `v1` and then turn 4's `v2` left `v2` current and turn 5's row gone; a handle under 0 then shown `v3` left the row under 0 alone; a forgetting under 0 beside turn 5's `v7` left no version current ([part 5's probe](probes/part_5_which_stamp_is_current_across_turns_on_each_engine_output.md)).
- **Two flushes that overlap.** The rule holds for flushes that do not overlap. When two flushes of one path overlap on Postgres, neither sees the other's row, and the stamp of the higher number stays current whichever commits last, at a cost of at most one refusal that a read clears (part 5, decision 5, "Two flushes that overlap", run on Postgres 16.16). On SQLite the root file's one writer orders them. So a handle in an earlier turn is held to its own read except in that case, where it is refused once and then held.
- **What it costs a rewind.** A stamp under 0 that deleted a turn's stamp is kept by every rewind, since no rewind reaches 0 (decision 8), and it is the stamp the session was shown last. A stamp of an earlier turn that deleted a later turn's stamp leaves the later turn nothing of that path to remove. In both cases a rewind finds what the session was shown last below its cut (part 5, decision 5, run).
- **A stamp of a turn a rewind removed is never stored** (part 5, decision 5; part 7, decision 7), so the deletes of a late stamp never reach a live turn's rows.

Reason: the number must be the one the call began with, or a call's row, its stamps and its changes would name different turns; and a handle in an earlier turn, or in none, must be held to what it was itself shown.

### 18. A handle is put back in a stored turn by the spec that builds the job

The source's decision 25 gave the handle a private method, `_at_turn(turn_id, number)`, for a resumed job. It is not built here.

- **What a later spec may rely on:** a handle's turn is one `Turn` value in one slot, and nothing else of the handle or the store says which turn it is in. A job that stored a turn's id and number can put a handle in that turn with no statement.
- **The method is added with its first caller,** by the spec that builds the job, as the plan leaves a job's rules to that spec.

Reason: a private method with no caller is dead code, which AGENTS.md names as a smell, and the job is not built.

### 19. A host maps its chat stack to a session and its turns by five rules

1. **The session id is the stack's conversation id,** passed as it came, with the people of the request.
2. **The turn id is the id of the user's message being answered.** Every request that belongs to that message starts it, as the first thing done with the handle. Any number of starts make one turn.
3. **An edit or a regenerate is one `rewind` and one `start_turn`.** vfs never infers it.
4. **A branch into a new conversation is one `fork`.**
5. **Every id a stack makes is accepted as it comes,** when it passes decision 4.

| Stack | Session id | Turn id |
|---|---|---|
| Vercel AI SDK | the chat `id` | the id of the last user message in `messages` |
| AG-UI | `threadId` | the id of the last user message in `messages`, and never `runId` |
| LangGraph | `thread_id` | an id the application gives the run and keeps with its checkpoint |
| Its own loop | the conversation's id | the user message's id |

`rewind` and `fork` are named here as the calls a host makes, and parts 7 and 8 own them. The tests replay the first two rules for each row as a list of requests and count the turns.

Reason: the source's decision 22. AG-UI's `runId` is new for every run, and one message's work spans several runs when a tool's result comes back as a new run; a turn named by `runId` would be a turn for each.

### 20. What each call returns and raises

| Call | Returns | Raises |
|---|---|---|
| `session.start_turn(id)` | `Turn` | `TypeError` for an id that is no `str` or is missing; `ValidationError`, `vfs.invalid`, for an unlawful id; the class of `vfs.not_found` for a session that is not stored; `VFSError` with the store's fact |
| `session.turns(...)` | `TurnPage` | `vfs.invalid` for a bad `after` or `limit`; `VFSError` with the store's fact |
| `session.turn` | `Turn` or `None` | nothing |
| `session.cli(...)` | `Run` | as today; a store that cannot be read refuses the line in its `Run` |

Each kind is raised as the class `exception_for_kind` maps it to (`src/vfs/exceptions.py:90`), carrying a result with the one fact, as part 2's decision 16 has it. The store's fact is `KernelStoreUnavailable.error`. A closed synchronous facade raises `RuntimeError` from `_await`, as today. No error kind is added, and none of these calls is a step a policy sees.

### 21. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/turns.py`, new | `Turn`, `TurnPage`, `NO_TURN`, `TURNS_PAGE_DEFAULT`, `ShellState`, `encode_shell_state`, `decode_shell_state`. It imports the standard library alone: it joins the rung of `vfs.deadline` (`tests/lint/test_code_shape.py:66`) and `IMPORTS_NO_VFS_MODULE` (`:105`). |
| `src/vfs/session_ids.py` | `check_turn_id`, `turn_refusal`, and the body the two checks share |
| `src/vfs/models/kernel_rows.py` | `vfs_session_turns`, the field `session_turns`, `turn_counter`, the format number; the two columns and the index of decision 15 |
| `src/vfs/kernel_store/turns.py`, new | `find_turn`, `store_turn`, `turns_page`, `read_shell_state`, `write_shell_state`, `turn_is_live` |
| `src/vfs/kernel_store/session_children.py` (part 5) | `remove_turns` |
| `src/vfs/kernel_store/sessions.py` | `turn_counter = 0` in `open_session`; `remove_turns` in `SESSION_CHILDREN` |
| `src/vfs/kernel_store/stamps.py` (part 5) | `STAMP_TURN` removed |
| `src/vfs/base.py` | the private coroutines `_start_turn` and `_turns`, and part 5's `_session_cli` extended to read and store the shell's state, which call the store and the shell; no statement; `_guarded` passed the label's number; when part 4 has landed, part 4's `_with_saved_output` called in `_session_cli` on the `Run` that `run_session_cli` returns, after the state is stored and before the reply is returned |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | the slot `_turn`, `turn`, `start_turn`, `turns`, `cli` with `cwd=None`, the label around each forwarded call |
| `tests/test_sync.py` | the count at `:355` rises by two for `start_turn` and `turns`, which are no op: `assert len(SESSION_COROUTINES) == len(ALL_OPS) + 3  # cli, start_turn and turns, which are no op`, where no earlier landing added a coroutine to `AsyncSession` |
| `src/vfs/shell/host.py` | `HOST_SET`, `START_STATE`, `run_session_cli` |
| `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `crates/vfs-core/src/python.rs`, `src/vfs/_native.pyi` | `ENV_BYTES`, `EndState`, the key `end`, the getter `end_state`, `SHELL_ENV_BYTES` |
| `src/vfs/call_ids.py`, `src/vfs/call_log.py` | `SessionLabel`, `current_session`, the two fields of `Call`, the four values filled |
| `src/vfs/__init__.py` | `Turn` and `TurnPage` exported |

No statement of this part is in `vfs.base` or `vfs.session`, by rule 2 of the kernel store's rules. `vfs.turns` sits below `vfs.session_ids`, `vfs.kernel_store` and `vfs.shell` (`test_code_shape.py:86-89`), so each may import it, and it imports none of them.

## Cost

Against the reference deployment: about 3,500 sessions and 14,000 turns a day, at 4 prompts a session, and about 150,000 verb calls a day.

- **Per verb call, 150,000 a day: no statement on the caller's path.** A verb through a handle reads its turn from the handle. The call's row, which spec 2 writes behind, carries two more values and one more index entry.
- **Per request, about 14,000 a day and more where a turn spans several:** one `start_turn`. A turn that is there costs one read of two index probes in a `query`. A new turn, about 14,000 a day, costs that read and one `commit` of three statements, or four for the loser of a race.
- **Per line run through a session:** one read of one row at its start, in a `query`, which makes a line no read verb in the sense of rule 3 of the kernel store's rules (decision 11). If every one of the 150,000 calls were a line, that is 150,000 single-row reads a day, about 20 a second at peak. A write follows only a line that changed the directory or an exported variable: one `record_after` of two statements.
- **Per file write and per index visit: nothing.** No statement of this part is on a write's path or on an index pass.
- **Per batch: nothing that grows.** A 10,000-file write through a handle is one call and one row of the log.
- **Rows standing at a year:** about 5,100,000 turn rows, 14,000 a day for 365 days, under a primary key, a unique constraint and a partial index, and at most one ground row for each of 1,280,000 sessions. A stored state is at most 231,443 bytes as text, 32,768 bytes of variables and one path as counted (decision 12).
- **The call log at a year:** 54,750,000 rows. The index of decision 15 is about 1.5 GB at 28 bytes a call on Postgres. The two columns, the filled `turn_id` and the index together are about 5.5 GB at 100 bytes a call, beside the 19.2 GB the log holds at 351 bytes a call without them. These are the measured figures for a log in which every call is made through a session with ids of 36 characters; a call through no session adds no index entry.
- **Per corpus, the destroy pass:** at a steady state the turns of about 3,500 sessions pass their lifetime a day, about 14,000 rows, three chunks of `remove_turns`.
- **Per lock.** A `start_turn` that stores a turn holds the session's row for one commit of three statements, against another `start_turn` of the same session, that session's touch on the store's task, and that session's removal. A state store holds one turn's row for one commit, against another line's store on the same number. Each is a lock taken inside a short transaction of one session's own records. A start of another session waits only when a writer of part 2 that locks several sessions' rows, a touch flush or an expiry's close, holds its row while it waits on this one, and then for one commit of each (decision 3). No read waits for any of them: run on Postgres, a plain read of the session's row, the `FOR KEY SHARE` read of `resolve`, a read of the session's turns and a read of a line's state each returned while the writer was open. On SQLite each `commit` and `record_after` is the root's one writer for two to four statements, and waits behind a mount's batch up to the store's four tries of five seconds (decision 11).
- **The declared budgets.** No statement of this part binds more than five values or grows with a batch. `remove_turns` is bounded by `DESTROY_CHUNK`. A page is bounded by its `limit`. The state is bounded by `SHELL_ENV_BYTES`.

## Left as it is

- **`fs.cli`.** A line with no session starts at `/` with `ENVIRONMENT` and keeps nothing.
- **`exec`,** on the file system and on the handle.
- **`OLDPWD`.** It is not exported and not kept, and `cd -` as a line's first command answers as today.
- **`history` and `fc`.** They answer "not supported in this shell".
- **`Run`.** This part adds no field to it; part 4 adds `Run.saved`.
- **The handle's verbs.** Their arguments and answers do not change.
- **`last_used_at`.** No call of this part moves it.
- **`MANAGEMENT_METHODS`.** `start_turn` and `turns` are methods of the handle, and the router gains no public coroutine.
- **A stamp's row and which stamp is current.** Part 5's (its decision 5), which this part relies on and does not change.

## Tests

Each is written before the code and seen failing. `tests/kernel_store/` runs on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; the nodes named "Postgres leg" run there alone. No test reads a clock: the store's clock is set, and statements and rows are counted.

- `tests/models/test_kernel_rows.py::test_the_family_holds_the_turn_table_its_key_its_constraint_and_its_partial_index`, and `::test_a_sessions_row_holds_a_turn_counter_that_starts_at_zero`. The pinned format number moves by one.
- `tests/test_session_ids.py::test_a_turn_id_is_held_to_every_rule_of_a_session_id`, parametrized over the cases of the session id's test; `::test_a_turn_id_that_is_no_str_raises_type_error`; `::test_a_turn_refusal_says_turn_and_names_its_op`.
- `tests/test_turns.py::test_a_shell_state_is_encoded_with_sorted_keys_and_decodes_to_itself`, `::test_two_equal_states_are_one_text`, `::test_a_state_with_a_control_character_holds_no_nul_as_stored`.
- `tests/kernel_store/test_turns.py::test_a_new_turn_is_one_read_and_one_commit_of_three_statements`, `::test_a_turn_that_is_there_is_one_read_and_no_write`, `::test_a_turn_is_stored_when_start_turn_returns`, read through a second store on the same database; `::test_numbers_rise_from_one_and_a_removed_turns_number_is_not_given_again`; `::test_an_earlier_turn_is_carried_on_and_the_later_one_stays`; `::test_a_start_for_a_session_that_is_not_stored_is_not_found_and_writes_nothing`; `::test_a_start_and_a_lines_read_find_nothing_on_a_closing_row`, on both engines, rows counted.
- `::test_sixteen_ids_started_twice_each_at_once_leave_sixteen_turns_with_sixteen_numbers`, on both engines, each caller of one id answered one number.
- `::test_a_page_walks_every_turn_in_number_order_and_never_shows_the_ground_row`, `::test_a_page_after_a_removed_turn_holds_the_turns_above_it`, `::test_a_bad_after_and_a_bad_limit_are_each_refused_before_a_statement`, with `after` of 9223372036854775808 among them, `::test_a_page_of_a_session_that_is_not_stored_is_empty`, `::test_a_page_in_a_session_of_ten_thousand_turns_reads_its_limit_and_one_row`, marked `slow`, rows counted.
- `::test_a_state_is_read_from_the_nearest_turn_at_or_below`, `::test_a_state_of_number_zero_makes_the_ground_row_once_and_replaces_it_after`, `::test_a_state_for_a_turn_with_no_row_stores_nothing`, `::test_a_number_is_live_when_it_is_zero_or_has_a_row`.
- `::test_remove_turns_deletes_a_chunk_of_one_sessions_rows_and_no_others`, and `tests/kernel_store/test_sessions.py::test_the_reclaim_deletes_stamps_then_turns_then_the_marker`.
- Postgres leg: `::test_a_second_start_in_one_session_waits_for_the_first_and_takes_the_next_number`, seen as a waiting row lock in `pg_locks`; `::test_a_start_in_another_session_and_every_read_of_this_one_do_not_wait`; `::test_a_start_does_not_wait_for_a_key_share_read_of_its_sessions_row`; `::test_the_free_waits_for_a_start_that_resolved_the_session_and_then_reclaims_its_turn`, and `::test_the_close_does_not_wait_for_a_start`; `::test_the_read_of_a_lines_state_visits_one_row_in_a_session_of_many_states`, by `EXPLAIN (ANALYZE)` rows; `::test_a_read_of_a_state_does_not_wait_for_a_store_of_it`.
- `tests/base/test_session_turns.py::test_the_handles_turn_is_none_until_a_start_and_then_the_turn`, `::test_two_handles_of_one_session_hold_two_turns_and_neither_moves_the_other`, `::test_a_call_keeps_the_turn_it_began_in_when_the_handle_moves`, `::test_a_handle_that_starts_no_turn_files_under_zero_and_sends_no_statement`, `::test_start_turn_and_turns_judge_no_right_and_leave_no_call`, `::test_a_refused_turn_id_sends_no_statement`, statements counted at 0.
- `::test_a_stamp_names_the_turn_its_call_began_in_when_written_after_the_handle_moved`, rows counted after a drain, and the same for a verb inside a line; `::test_a_refusal_through_a_handle_in_an_earlier_turn_is_cleared_by_its_own_read`, and `::test_a_handle_outside_every_turn_is_held_to_its_own_read_in_a_session_that_has_turns`, refusals counted.
- `::test_a_call_for_other_people_is_shown_none_of_the_sessions_turns`: the leak test. After `ann` and `bob` start two turns, a session of the same id for `ann`, `bob` and `cy`, and one for `ann` alone, each get an empty page, and a `start_turn` through either stores a turn numbered 1 in its own session.
- `::test_each_chat_stacks_requests_make_the_turns_its_row_says`, parametrized over the four rows of decision 19.
- `tests/shell/test_session_lines.py::test_a_line_starts_where_the_last_line_ended`, `::test_an_exported_variable_reaches_the_next_line_and_an_unexported_one_a_function_and_oldpwd_do_not`, `::test_an_unset_of_a_host_variable_is_kept`, `::test_pwd_and_tmpdir_are_never_stored`, `::test_a_subshells_directory_is_not_kept`, `::test_a_line_that_exits_keeps_its_directory`, `::test_a_line_a_budget_ended_and_a_line_that_does_not_parse_keep_nothing`, `::test_a_given_cwd_starts_the_line_there_and_moves_the_session_only_when_the_line_leaves_it`, with the case of a variable exported under a given `cwd`, which stores the session's own directory with the new variable; `::test_a_given_cwd_that_no_cd_reached_is_never_stored`, a `cwd` of 5,001 bytes among its cases; `::test_a_cd_to_a_padded_path_stores_its_normalized_form`, with cases of `/notes` followed by 1,000,000 spaces, by 3,000 tabs and by two 0x1c characters: each stores `/notes`, the next line's `pwd` prints `/notes`, and the stored text's bytes are counted against the ceiling of decision 12; `::test_a_line_past_its_reply_through_a_session_is_cut_and_saved_and_its_state_kept`, built by whichever of parts 4 and 6 lands second: a line that runs `cd /notes; export K=v` and then prints past part 4's reply is cut, its stream saved and named in `Run.saved`, and the next line starts in `/notes` with `K` set; one `record_after` of the state is counted before the save's one `write`; `::test_history_is_not_supported_through_a_session`.
- `::test_a_line_that_changes_nothing_sends_one_read_and_no_write`, `::test_a_line_that_changes_its_directory_sends_one_read_and_one_record`, `::test_a_refused_line_sends_no_statement`: statements counted.
- `::test_variables_over_the_bound_keep_the_directory_and_warn_truncated`, `::test_two_lines_at_once_leave_the_state_of_the_one_that_ended_last`, held by events and not by time; `::test_a_later_turn_starts_from_the_earlier_turns_state_and_an_earlier_turn_keeps_its_own`; `::test_a_line_outside_any_turn_keeps_its_own_shell`.
- `::test_a_store_that_cannot_be_read_refuses_the_line`, `::test_a_store_that_cannot_be_written_leaves_the_result_with_one_warning`, `::test_a_session_removed_under_a_line_keeps_no_state_and_warns`, `::test_bare_cli_keeps_nothing`, `::test_a_state_that_does_not_decode_refuses_the_line_as_internal`, the kind and the words compared and nothing run.
- `tests/test_turns.py::test_a_stored_state_is_at_most_its_ceiling_in_bytes`: the three cases of decision 12's run, each under 231,443 bytes.
- `crates/vfs-shell/tests/end_state.rs::a_done_line_reports_its_directory_and_exported_scalars`, `::a_line_that_is_ended_reports_no_end`, `::variables_over_the_bound_are_counted_and_not_reported`, `::a_subshell_does_not_move_the_reported_directory`, `::a_padded_cd_does_not_count_its_pwd`. `tests/test_native.py::test_the_machine_reports_an_end_state_only_when_done`, `::test_the_bound_on_kept_variables_is_the_crates`.
- In `tests/test_call_log.py`: `::test_a_call_in_a_turn_names_its_sessions_owner_its_session_its_turn_and_its_number`, `::test_a_call_outside_any_turn_has_no_turn_id_and_number_zero`, `::test_a_call_through_no_session_has_none_of_the_four`, `::test_a_verb_inside_a_line_carries_its_lines_turn`, `::test_two_sessions_of_one_id_under_two_owners_are_told_apart_in_the_log`, which is the leak test of the label; `::test_the_calls_of_one_session_and_turn_are_read_through_the_session_index`, by the plan on both engines; `::test_a_flush_is_one_statement_of_thirty_eight_binds_at_any_size`. `tests/models/test_kernel_rows.py::test_the_call_table_holds_the_two_columns_and_the_session_index`.
- `tests/base/test_session_handle.py::test_a_verb_through_a_handle_sends_no_statement_to_the_store`, part 2's test, is narrowed to the routed verbs and `exec`: `cli` now sends one read, and `start_turn` and `turns` are counted in the tests above.
- `tests/test_sync.py`: the twins of `start_turn` and `turns` and the property `turn`, and `test_the_constructors_and_the_context_managers_are_twins` with the count at `:355` raised by two (decision 21). `tests/test_package.py`: the two exported names. `tests/lint/test_code_shape.py`: `vfs.turns` on its rung and among the modules that import no part of vfs.

## Scope

In: the files of decision 21; the test files named above; the pages under "What the docs must say".

Out:

- `rewind`, what it removes, and what a handle in a removed turn is answered: part 7.
- `fork`, the lineage columns, and what of a session's turns and shell a fork is given: part 8.
- Which stamp of a path is current, and that no stamp of a dead number is stored: part 5, decision 5. The statements that test a live number where a stamp is written: part 7, decision 7.
- Where the session and the turn are written on a mount: part 9.
- A turn for a job, and the private method that puts a handle back in a turn: the spec that builds the job.
- A turn for a call over MCP. A call over MCP uses no session until [the spec that gives a served request a session](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md) is built, and that spec says which turn its handle starts.
- A method that reads the call log. Spec 2 reads it with SQL, and this part adds a query to its page.
- A shell command or an MCP tool that starts or lists a turn: none is made.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md).** "Turns": the two signatures of decisions 5 and 14, awaited; the id is required and vfs makes none; the id's rule in the words of "The Id"; `start_turn` returns a `Turn`; a handle that starts no turn files under number 0, outside every turn, in place of "goes into the session's latest turn"; `turns` returns a page. "The Shell": the table of decision 10, `cwd=None`, the bound and its warning. "Mapping a Chat Stack": the table of decision 19 and the rule that every request starts its message's turn. "Choices Still Open" loses "Shell history between lines". The table of limits, whose row "A turn id" gives "1 to 255 visible ASCII characters" (`sessions-and-turns.md:207`), gives the rule of decision 4.
- **[Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md).** The example that calls `start_turn()` with no id is removed, and the sentence on calls made before any turn is replaced by decision 8's. A short section shows `cd` in one line and `ls` in the next.
- **[Rewind a Conversation and Put Its Files Back](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md).** Its `start_turn` calls are awaited.
- **[The glossary](../../documentation/reference/glossary.md),** "Turn": a turn has an id the application gives and a number vfs gives; what is done outside any turn is under number 0. The notice that the turn is not built is removed.
- **`documentation/maintainers/kernel-store.md`.** "Not built yet" loses the turn.
- **Spec 2's `documentation/reference/call-log.md`,** once it is on `dev`: the two columns, the index, `turn_id` as filled, and a query "Every call of one session and turn". The test of spec 2's part 9 that holds the page to its tables covers them.
- **Docstrings.** `AsyncSession`: the turn is the one value that changes, and a handle is one request's. `start_turn`, `turns`, `turn` and `cli` on both faces. `vfs.shell`'s module docstring: what a session keeps of the shell.

## Earlier decisions this reverses

- **The overview's list of public names:** `start_turn(id=None)` that returns the id, and `turns` that returns a tuple. Decisions 4, 5 and 14.
- **The turns spec, decision 3:** an id of visible ASCII, and an id vfs makes. Decision 4.
- **The same spec, decision 7:** a handle with no turn files under the session's latest turn, found at the write, and `make_first_turn`. Decision 8.
- **The same spec, decision 11:** the bound counts the bytes of the encoded object. Decision 12 counts names and values in the machine.
- **The same spec, decision 20:** `after` is a turn id, and an `after` that is no turn is refused `vfs.not_found`. Decision 14.
- **The same spec, decision 21:** the four calls join `MANAGEMENT_METHODS`. They are methods of the handle.
- **The same spec, decision 25:** `_at_turn` is built with the turn. Decision 18.
- **Spec 2's part 5, decision 14:** no index on `session_id`. Decision 15. Its decisions 4 and 13 grow by two columns and two binds.
- **Part 2 of this plan, decision 8:** "nothing on it changes after it is made". Decision 7. Its decision 4's table gains a column, and one of its tests is narrowed.
- **The planned API page and the first guide:** an id made by vfs, "1 to 255 visible ASCII characters", and the latest turn for a handle that started none.
- **This part as first reviewed, decision 17:** a stamp under a lower number is not current where a higher turn stamped the path, and a host avoids it by starting a turn on every request. Part 5's decision 5 now rules that the stamp stored last is current.
- **This part as first reviewed, decision 15:** a mount's record is filed through a second scope, `filing_scope`. Part 9 reads the label, and this part names no second carrier.

## Not checked

- Nothing of `src/` or `crates/` was changed or run with this design. The probes ran the statements as text, through `sqlite3` and `psycopg`, and not through the kernel store's members; `store_turn` was not run as one function.
- The probes ran on Postgres 16 alone. Row locks, `FOR KEY SHARE` and `ON CONFLICT … DO NOTHING` are in every version vfs serves.
- Decision 17's case was run as statements by part 5's probe, not through a handle; the guard of part 5 was not run.
- Parts 3, 7 and 9 were read only for the lines that name a turn, `TMPDIR`, a live number or this part; parts 8 and 10 were not read for the first amendment. For the second, part 4 was read at `62c2fcee` for its decision 4 and `Run.saved`, and part 2 at `1dbc4714` for its decision 14.
- The waits of a multi-row writer of part 2 on a start of another session were run by the review and not again.
- Spec 2's part 5 was read on its branch at `5cb56242`, where it is built through its part 9. Whether it lands on `dev` as it stands there was not checked. The plan names the branch at `1b4c1a87`, which is an ancestor of that commit.
- The machine's end state was not built. That `ShellState.cwd` and `Shell::exported` hold what a line's last command left was read (`shell.rs:316`, `:482`) and not run past the wire.
- The normalized directory was run as `normalize_path` and `validate_path` of the text each `cd` was given, beside the line that ran it, and not through a host that stores it. That the shell keeps that text as its directory was read from `nav.rs` and shown by `pwd | wc -c`, and its own folding of `.` segments and repeated slashes by the same count.
- The bytes of `vfs_session_turns` at 5,100,000 rows were not measured. The call log's bytes were, at 1,000,000 rows; the figures at a year are those multiplied.
- A flush's time was measured on one machine with every text column null. It is evidence for the cost section and no test asserts it.
- The statements on an engine of the generic floor were not run.
- That a context variable bound by the synchronous face's caller reaches the call is listed as not checked in spec 2's part 5, and was not run here either.

## One line

`await session.start_turn(id)` stores a turn under the session's next number or carries on the one that is there; a handle files everything it does under its own turn, or under number 0 when it started none; a session's shell keeps its directory and exported variables on the turn's row, and no history; and a call's row names its session's owner id, its session, its turn and its turn's number, found through one index.
