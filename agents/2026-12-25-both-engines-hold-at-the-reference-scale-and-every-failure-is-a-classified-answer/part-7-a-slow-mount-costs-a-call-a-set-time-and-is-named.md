# A slow mount costs a call a set time and is named

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 7 of [the plan](plan.md), which cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves story H6 of [the roadmap](../../context/standards/roadmap.md), criteria 1 and 5. It is converted from landings 2 to 4 of [a call that reaches several mounts bounds each mount](../2026-11-18-a-call-that-reaches-several-mounts-bounds-each-mount/spec.md) (the source). It rests on part 6, which cuts and bounds the calls that this part times, and on the first landing of the source, which is built.

Claims carry a label. EXECUTED means a probe ran. READ means the code was read at `0b0dbfda`. INFERRED means neither. The probes are [what each verb says of a stuck mount](probes/part-7/what_each_verb_says_of_a_stuck_mount_output.md) (the verbs probe), [what a line says of a stuck mount](probes/part-7/what_a_line_says_of_a_stuck_mount_output.md) (the line probe), [what a timeout costs and leaves](probes/part-7/what_a_timeout_costs_and_leaves_output.md) (the engines probe) and [what a close waits for](probes/part-7/what_a_close_waits_for_output.md) (the close probe). All four ran on [a trial of the decisions](probes/part-7/a_trial_of_the_decisions_output.md) (the trial), whose [patch](probes/part-7/a_trial_of_the_decisions.patch) goes on top of [the amended trial of part 6](probes/part-6/the_amended_trial.patch).

## The outcome wanted

- **One dead mount no longer holds a listing or a search.** The call waits a set time for each mount, returns what the others gave, and names the late one.
- **The next call does not wait again.** For the length of the timeout, a mount that ran over is answered for at once.
- **A shell line says it too.** A line whose deadline is shorter than the timeout still gets the rows of the live mounts.
- **A write is never cut by time.** Neither is a read of one mount.
- **A call over healthy mounts sends the statements it sent before**, with a limit or without one.

```text
/fast answers, /dead never does          before                 after
ls("/")                                  never returns          /fast, and /dead bare, one warning at /dead
tree("/")                                never returns          the files of /fast, /dead bare, one warning
grep("hay")                              never returns          the rows of /fast, one warning
grep("hay", paths=("/fast", "/dead"))    never returns          the rows of /fast, success=False, errors at /dead
`grep -r hay /` in a 10 s line           exit 124, no rows      exit 0, the rows of /fast, a line on stderr
ls("/dead"), write("/dead/x")            waits                  waits
```

## Builds on

- **The first landing of the source, built on `dev`**: a cancelled read leaves its storage whole. [The cancellation page](../../documentation/maintainers/cancellation.md) has the rules for each engine.
- **Part 6, specified and not built**: [a listing at a mount point](part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md). This part is built after it and relies on:
  - decision 8: `globbed` "still makes its call through `called`. That keeps the one place where part 7 times a call";
  - decision 9: a point beneath a failed mount shows only when a mount at or beneath it gave a row;
  - decision 13: one semaphore of 16 for each verb call, with "the slot is taken outside `called`", so that the timer "starts when a mount is asked and not while the call waits its turn". The gate "takes one slot for the root, gives it back, and then takes one for the `tree`";
  - decision 14: "The gate of part 7 holds for a `tree` with no `limit`." On a page with a `limit`, from a storage that pages itself, the mount's own page call is the timed call;
  - decision 15: `Cursor.served`, and the cursor's sets `passed` and `failed`.
- **Part 2, specified and not built, and not waited for.** It makes the default of `retryable` follow the kind. This part passes `retryable=True` in both of its errors, which is right before part 2 and after it.

## Terms

- **Timed call**: a call on the storage of a mount that the kernel waits for no longer than the mount's timeout.
- **Late call**: a timed call whose timeout passed before it answered.
- **Addressed storage**: the storage that a call names, or the only one it reaches. Without its answer the call has nothing to return.
- **Mark**: the kernel's note that a mount ran over. While it stands, timed calls on that mount are not sent.
- **Probe of a mark**: the one timed call in each timeout that is sent all the same, to learn whether the mount answers again.
- **Gate**: the rule that a mount's `tree` is asked only after its root has answered.

## What the code does today

- EXECUTED, the verbs probe: with one mount stuck, `ls`, `tree`, `glob`, `grep` and `search` over `/` give no answer, and the rows of the healthy mount are never returned.
- READ: `gather_settled` waits for every call it is given (`src/vfs/listing.py:93`). The fan-out gathers all its mounts by it (`src/vfs/base.py:5152`), and a listing its mounted roots (`src/vfs/listing.py:764`).
- READ: every call on a mount by a listing or a search goes through `MountListing.called` (`src/vfs/listing.py:328`): `globbed`, the branches of `grep` and `search`, the roots, the deeper trees, and the probes of named roots through `listed`.
- READ: `glob`, `grep`, `search` and an unpaged `ls` stop their own work after `WALL_TIME_BUDGET`, 10 seconds (`src/vfs/deadline.py:38`; `listings.py:115` for `ls`). `tree` has no such budget (`tree_rows`, `listings.py:192`), and its time grows with the size of the mount.
- READ: a line over MCP ends after 10 seconds (`src/vfs/mcp/line_tool.py:51`), and any other line after 30 (`src/vfs/shell/budgets.py:33`).
- EXECUTED, the line probe: a line that meets a stuck mount ends at 124 with none of the rows it could have had.
- READ: a line drops the warnings of an `ls` that succeeded (`src/vfs/shell/host.py:1100`). A mount that is down is therefore not named to `ls` in a line, today as well.
- READ: `retry_after_ms` is a documented data key of `timeout` and `unavailable` (`src/vfs/result_errors.py:82`), and nothing in `src/` sets it.

## The problem

vfs shows many storages as one tree. The price today is that the slowest storage sets the time of every call over the tree, and a storage that never answers sets it to for ever. At the reference peak, about 20 calls a second arrive and three in four are reads. A dead mount directly under `/` holds each `ls("/")` and each search of the whole tree, and every held call keeps its task and its caller.

A bare time limit is not enough, for three reasons. Without a memory of the failure, each call pays the limit again. A limit on work that grows with a mount is a limit on the size of a mount, which AGENTS.md forbids. And a limit longer than the caller's own deadline is never reached: a line over MCP would be killed at 10 seconds and would never learn which mount was slow.

## Decisions

### What is timed

### 1. A call is timed when another answer waits for it and its own work is small or has a budget.

| Call on a storage | Timed |
|---|---|
| The `stat` of a mounted root, in `ls`, `tree` and `glob`, in one path or a batch | yes |
| Every call of a `glob`, `grep` or `search` that reaches two or more mounts, the probes of named roots among them | yes |
| The `tree` of a mount beneath the one listed | by decision 2 |
| Any call of a `glob`, `grep` or `search` that reaches one mount | no |
| The storage of the path that `ls`, `stat`, `tree` or `read` names | no |
| The rows of a batch: `read`, `stat` or `ls` of many paths | no |
| `locate`, the check of a caller's rights, the check of a mount point | no |
| Every write, every grant verb, `exec`, `traverse` and `versions` | no |

The addressed storage has nobody waiting behind it, and there is no smaller call to fall back on. Each storage in a batch is addressed by rows that the caller named, and a batch of 10,000 rows is a supported call whose time grows with it. A write that is cut by time leaves its caller not knowing what landed. This is decision 2 of the source, checked again: the budgets it rests on are still there.

**A search reaches two mounts** when the mounts of its branches and the mounts of its probed roots, taken together, are two or more different ones. One mount asked for both its live rows and its trash is one mount. A view, or a head such as `/mcp`, is no mount and does not count. The root is a mount like any other, so it is timed in a search that reaches another. A new method answers it: `MountListing.several(roots, asked) -> bool`, from the paths of the branches and `probed(roots)`. `_glob_dispatches` and `_grep_dispatches` call it once and hand `timed=` to their branches and to `root_probes`. The probes of `glob` are those left by part 6, decision 6.

### 2. A deeper `tree` waits behind its mount's root, or is timed where `limit` bounds it.

Decided 2026-12-25 by the plan and by part 6, decision 14. For each mount beneath the listed path, the `tree` call takes one of three ways.

| The listing | What the kernel does with the mount |
|---|---|
| No cursor, or a cursor with no `limit`, or a storage that does not page itself | **Gate.** A timed `stat` of the root is sent first. When it is late, or the mount is marked, the `tree` is not sent. Otherwise the `tree` is sent and waited for without limit. |
| A page with a `limit`, from a storage that pages itself | **Timed.** The page call itself is timed. |
| A page whose key lies past the mount | Neither. No storage is asked, as today. |

- **The gate opens on any answer.** A root that refuses the caller, or that fails at once, has answered, and its `tree` is then asked as today. Only the two answers of decisions 5 and 7 close the gate. So the calls sent over mounts that answer are those of today, and criterion 5 of H6 holds.
- **In a listing with heads the gate costs no call.** It is the `stat` that gives the head. A bare listing with a gate, which is the trash and the two paged cases of the first row, sends one `stat` more for each mount it enters.
- **Each mount goes through its gate alone.** The `tree` of a live mount follows its own `stat` and never waits for the `stat` of another. The two calls are sent one after the other where they went together, so a `tree` over healthy mounts takes one round trip more.
- **A mount that declares `tree` and not `stat` has no gate**, and its `tree` is timed. Both databases declare both.
- **A closed gate is the failure of that mount's `tree`.** The answer of the `stat` takes its place, so decision 9 of part 6 treats the mount as a failed region, and the mount is reported once.

The cursor says which way holds: `Cursor.reaches(mount, *, trash) -> Literal["nothing", "page", "rest"]`. It is `nothing` when the key is past the mount, `page` when there is a `limit` and `pages_itself(mount)`, and `rest` otherwise. The kernel hands it to `MountListing.listed` and `tree` as `reach`, a callable, because `listing.py` and `cursor.py` stand on one rung of the layer ladder and neither imports the other. With no cursor `reach` is `None` and means `rest`. `_glob_dispatches` asks it too: a paged `glob` does not time a mount it will not ask. Without that rule, an empty answer that no storage gave would clear a mark.

A gate lets one case through. A root that answers and a `tree` that then never does holds the call, as today. A time limit there would be a limit on the size of a mount. The storage's own failure, a dropped connection for example, ends it.

### 3. The timer stands in `MountListing.called`, around the storage call alone.

`called` gains `timed: bool = False`, by name only, so it never reaches a storage. `listed`, `root_probes` and `_root_probe` hand it on, `globbed` passes it through, and `_in_turn` of part 6 passes `timed=True` unless it is told otherwise. When it is true the call goes through `LateCalls.bounded` (decision 6).

The wait begins when the slot of part 6 is held and the storage is asked. It covers the storage's queue for a connection, its statements and the skips of a paged listing. It does not cover the planning before it or the judging of rows after it. Those have budgets of their own, which this part leaves alone (decision 8 of the source).

### The setting

### 4. The limit belongs to the mount, is 30 seconds unless it is set, and `None` is no limit.

| Where | Signature | Meaning |
|---|---|---|
| Both kernels' constructors | `mount_timeout: float \| None = MOUNT_TIMEOUT`, after `close_timeout` | The root's own timeout, and the one a mount gets when `add_mount` is given none |
| `add_mount` | `timeout: float \| None \| Literal["default"] = "default"`, after `posture` | `"default"` takes the constructor's |
| `update_mount` | `timeout: float \| None \| Literal["unchanged"] = "unchanged"`, after `permissions` | `None` takes the limit away |
| `Mount` | `timeout: float \| None = MOUNT_TIMEOUT`, after `declared_caps` | What is in force |
| `MountPayload` | `timeout: float \| None`, after `owned` | The same, in seconds |

- `MOUNT_TIMEOUT: Final = 3 * WALL_TIME_BUDGET` stands in `mounts.py`, which is 30.0. Three budgets leave a storage that stops its own work at 10 seconds the time to say so. Its shorter answer, with its rows, is better than none. The constant is not exported.
- **The word is a literal and not a new type.** `None` must mean "no limit", so it cannot also mean "not given". `if_vid: Vid | Literal["absent"] | None` is the precedent (`src/vfs/base.py:2349`), and the naming page asks that a type in a public signature be public.
- `validate_timeout(timeout: object) -> float | None` in `mounts.py` takes a finite `int` or `float` above zero, or `None`. Anything else raises `ValueError`: zero, a negative number, `nan`, `inf`, a `bool`, and any other string. The words are "timeout must be a number of seconds above zero, or None for no limit, got ...". `add_mount` calls it beside the check of the mask, before the directory is made. `update_mount` calls it before any storage is asked, and the constructor before the root is built.
- `update_mount("/", timeout=...)` changes the root alone. It does not change what later mounts get. A change of `timeout` needs what every change of policy needs, and nothing more.
- A listing reads one copy of the table, so a change holds from the next call on.
- **The call log keeps it.** `_encode_non_op` (`src/vfs/call_log.py:1227`) writes `timeout` as a number. `_encode_arguments` drops every `None` (`:1269`), so the one argument whose `None` says something is let through, and is written as `null`.

No verb takes a time. Decided 2026-12-25 by the plan; it is under its choices to confirm.

### What a caller is told

### 5. A late call is one `vfs.timeout` failure of its mount, and the merge rules decide the rest.

| Field | Value |
|---|---|
| `kind` | `ErrorKind.timeout`, with `retryable=True` |
| `path`, `source` | The mount's path. The error is made at the storage's root, and `with_mount` puts both right, as for every error the kernel makes for a mount. |
| `message` | The kind's words, then "`{op}` was not answered within `{seconds}` s, the timeout of this mount, and was cancelled". When a line's deadline cut the wait (decision 8) the middle reads "the time the line had left for it". |
| `data` | `timeout_ms`: the mount's timeout as a whole number of milliseconds, never less than 1 |

The seconds are rounded to a tenth. No other path stands in the text. A caller who reads that a named mount is asked with no limit might take it as advice, and it leads to the one call that never ends. So the record does not say it, and the docs do. This departs from the source, whose detail said so.

No merge rule changes. EXECUTED, the verbs probe:

| Where the late mount is | Rows | Record |
|---|---|---|
| A mount point in `ls`, `tree` or `glob` | the mount point, bare | one warning |
| A mount searched because it lies in the tree | the other mounts' | one warning; the call fails only when every mount fails |
| A mount the caller named in `glob`, `grep` or `search` | the other mounts' | errors; the call fails, as for any named mount that fails |

A named root and its mount are two calls, so a late mount can give two errors that differ in the verb they name. Two equal ones become one, as today.

`timeout_ms` is also how the kernel knows its own answer: `ran_over(answer)` is true when a failure in it carries that key. A `timeout` that a storage gave is an answer, and opens a gate. `TIMEOUT_KEY = "timeout_ms"` stands in `mounts.py`. The docstring of `ResultError` (`src/vfs/result_errors.py:82`) names the key beside `retry_after_ms`.

On a page, the cursor learns of a late mount from the same key. The late call never reaches the line that fills `Cursor.failed`, so `served` adds the source of each record that carries `timeout_ms`. A page then reports the mount once, by the rule of part 6, decision 14.

### 6. A late call is cancelled when its time is up, and nobody waits for it to end.

`LateCalls` is a small class in `mounts.py`, beside `Removals`, which is its precedent: state the kernel keeps between calls, with no lock. The kernel makes one and hands it to each `MountListing` as the field `late`, because the marks outlive a copy of the table. It holds `tasks`, the late calls that have not ended, and `marks`.

`LateCalls.bounded(call, mount, op, answer)` does this:

1. A mount whose timeout is `None` is awaited plainly. There is no task and no timer.
2. A marked mount is answered for by decision 7.
3. Otherwise the call runs in a task of its own, and `asyncio.wait` waits for it until the time is up.
4. If it ended, any mark on the mount is cleared and its result, or its exception, is the call's.
5. If it did not, the task is cancelled and kept, the mount is marked, and the error of decision 5 is returned at once.

- **`asyncio.wait` and not `asyncio.timeout`.** `asyncio.timeout` cancels and then waits for the cancelled call to unwind. On SQLite that is the end of the statement in hand, and on a dead peer it may never come.
- **The task is kept until it ends**, since the loop holds only a weak reference. A callback then drops it. If it ended with an exception that is no cancellation, the callback hands it to `loop.call_exception_handler` with the words "a call on a mount that had run over its timeout failed". EXECUTED, the close probe.
- **A caller's own cancel is as today.** The storage call is cancelled, the caller waits until it has unwound, and the same cancellation is raised, with its message. No mark is set. This is criterion 3 of H6. EXECUTED, the close probe.
- **What the cancel leaves.** EXECUTED, the engines probe: a `grep` is cut while another transaction holds the mount's tables on Postgres, or the one connection of an in-memory SQLite. The answer comes while the call is still unwinding. Once the hold ends no late call and no connection is left out, and the file reads whole.

### 7. A mount that ran over is not asked again until its timeout has passed, and then by one call.

- A late call sets a mark on its mount, which stands for one timeout.
- While it stands, a timed call on that mount is not sent. The answer is one `ErrorKind.backend_unavailable` at the mount's path, `retryable=True`. Its words are "not asked: this mount ran over its timeout on an earlier call". Its data holds `timeout_ms` and `retry_after_ms`, the time until the mark can be tried, at least 1. The merge rules treat it as any failure of the mount.
- The first timed call after that is the probe of the mark. It moves the mark one timeout on, and is sent. Calls that arrive meanwhile are still answered at once.
- Any timed call that ends in time clears the mark, whatever it answered. So does `update_mount` when it is given a `timeout`. `remove_mount` drops it.
- A mark holds the storage object it was set for. A listing that began before a mount was replaced cannot mark the new one.
- A call that is not timed reads no mark, sets none and clears none.
- Calls that were already waiting when the mark was set each wait out their own time.

**A late page of `tree` sets no mark by itself.** A page under `max_depth` reads more rows than it returns until part 10 is built. One caller with such a page could then hide a healthy mount from everyone. So after a late page the kernel sends one timed `stat` of the root, and that call marks or does not, as any does. The `stat` answers only the kernel, and its record is dropped. A call over a dead mount waits two timeouts for its first page, and the pages after it wait for none. EXECUTED, the verbs probe: two calls on the mount for the first page, none for the second.

**A mount that is only busy can be marked.** An in-memory storage serves one call at a time, and a pool can be used up. The `stat` of a root then waits behind other work, and 30 seconds of that is a mark. It means the mount did not serve a one-row read in 30 seconds. It clears with the first probe after the work ends.

The other side keeps no memory. Every listing above a dead mount would then wait a whole timeout for as long as the mount is down. That is the outcome this part is to end.

### 8. Inside a line, a timed call leaves the line time to answer.

A line that is killed at its deadline returns nothing, so a timeout longer than what the line has left helps nobody. The wait is the lesser of the mount's timeout and `max(left - LINE_RESERVE, left / 2)`, where `left` is the time to the line's deadline and `LINE_RESERVE = 1.0` second. The kernel's own store divides its time to close in the same way (`src/vfs/kernel_store/store.py:693`).

- The line's deadline reaches the kernel through a context variable in `src/vfs/deadline.py`, beside the ceilings that already travel so: `line_deadline(deadline)`, a context manager that keeps the sooner of its argument and the one in force, and `current_line_deadline()`. `shell/host.py` cannot be asked: it stands above `mounts.py` on the ladder.
- `_line_run` in `shell/host.py` enters it where it sets the line's other ceilings. `within` in `programs/limits.py` enters it around the task of a program's run, whose own deadline kills it in the same way.
- **A wait cut by a line sets no mark.** The mount did not run over its own timeout, and a caller who sends a line with a short deadline must not hide a mount from others. The price: over MCP, where a line has 10 seconds and the default timeout is 30, a dead mount is never marked by a line, and each line that searches the whole tree takes about 9 seconds and then answers. A host that serves agents sets `mount_timeout=5.0`, and then the first line marks it. The docs say so.
- A mount whose timeout is `None` is waited for without limit in a line too, and the line's deadline ends the line.

EXECUTED, the line probe: with 10 seconds, `grep -r hay / ; echo after` ends at 124 with nothing today. On the trial it prints the rows of `/fast`, names `/dead` on standard error, runs `echo after`, and exits 0.

This decision is not in the source, which was written when no line had a deadline shorter than its timeout.

### 9. `ls` in a line keeps the record of a mount that did not answer.

`_list` in `shell/host.py` hands each record of kind `timeout` or `backend_unavailable` on an `ls` that succeeded to `self.keep`, which the line's evidence already goes through. The line then carries it once, as a warning. Nothing is printed and the exit status stays 0, as for an `ls` that shows every name. Without it the row of `/dead` stands in the line's output and nothing says that the mount is dead. EXECUTED, the line probe: the errors of `ls /` hold `vfs.timeout` on the trial, and are empty without this decision.

The records of other kinds, a truncated listing for example, stay dropped as they are.

### The close

### 10. `close()` gives late calls half of `close_timeout`, and then closes their storages.

The storage beneath a late call may still be unwinding it. After the wait for `/bin` starts, `close()` makes one deadline of `close_timeout`. It waits for the late calls for at most half of it, and then closes every target at once within what is left. `KernelStore.close(within=...)` is given the same remainder. With no late call the wait is not entered, and each target has the whole `close_timeout`, as now.

- Only calls that are late already are waited for. A timed call in the middle of its time belongs to a caller, and a database lets the sessions in hand end first (`closing.py`).
- `LateCalls.drain(within)` waits only for the tasks of the running loop, because a task of another loop cannot be awaited.
- A late call that is still there after that is left to its storage's `close`, which either waits for it or cuts it.

EXECUTED, the close probe: a late call that ends within the half has unwound before its storage is closed, and one that never ends does not keep `close()` from returning.

## Cost

| Added | Rides on | Arithmetic | Bound |
|---|---|---|---|
| Statements | every verb call | none. EXECUTED, the engines probe: seven calls over three mounts send the same number of statements with a limit and with `None`, on SQLite and on Postgres 16 | none needed |
| A task and a timer | each timed call | a listing or search over `m` mounts makes `m`, or `2m` where roots are probed. About 113,000 reads a day; one task and one timer handle each, no I/O | freed when the call ends |
| A round trip | an unpaged `tree` over mounts | the `tree` of a mount follows its `stat` | one |
| A `stat` more | a bare `tree` with a gate | the trash; a page with no `limit`; a storage that does not page itself | one for each mount entered |
| A mark | each mount that ran over | one small object | the number of mounts |
| A late task | each late call | at the peak, 20 calls a second for the first 30 seconds are up to 600 for each dead mount, all waiting at once. Then one probe in each timeout: 2,880 a day | it ends when its driver lets go |

No lock is added, and no read waits on a writer.

**What one listing over dead mounts can wait.** Part 6 asks 16 at a time, so the first listing over `d` dead mounts waits up to `d / 16` turns of the timeout, rounded up. Two hundred dead mounts are 13 turns, six and a half minutes at 30 seconds. The next listing waits for none of them. When the marks run out together, one listing in each timeout pays those turns again, as the probe. In a line the wait is cut by the line's own time. One dead mount is one turn.

**A late task that never ends.** A driver that does not let go of a cancelled call keeps its task and its connection. When the pool is used up, later probes wait for a connection and are cancelled there, which costs nothing. So the connections held are bounded by the pool. The tasks grow only as the probes do, and only on a driver that ignores a cancel.

**Several waits in one call.** A `grep` over MCP with a read budget asks its mounts one after another (`src/vfs/base.py:7254`), so its waits add up. A `glob` may ask its rows, and then a head. After the first late call the mark answers the rest at once.

## Left as it is

- **A read of one mount, and a batch, wait without limit.** In a line, `grep -r hay /fast /dead` first asks a `stat` of both names, which is a batch, and ends at the line's deadline as today. EXECUTED, the line probe. A host that wants a limit puts its own around the call.
- **The budgets inside a storage.** A host that builds a storage with `grep_wall_seconds` above 10 gives its mount a timeout of three times that number.
- **A host's own tool that calls verbs under `@tool(deadline=...)`.** Its deadline is not handed on, so its own time may end before a mount's. The variable of decision 8 can be set there later.
- **The storage protocol and `gather_settled`.** A storage does not know that it is timed.
- **A timeout that crosses a hop**, decision 10 of the source, until a storage wraps a kernel.

## Tests

Each is written first and seen failing. Those that guard what stays are seen failing once against a mutation. Time is moved by `MovedClock` (`tests/support/clocks.py:69`), which moves the clock of `vfs.deadline` and the loop's own together. No test reads the runner's clock. The doubles go in `tests/support/base_doubles.py`: `StuckStorage(ops, pager=False)`, whose named ops wait on a gate and which counts calls sent, cancelled and unwound.

`tests/base/test_slow_mounts.py`, new:

| Test | Decision |
|---|---|
| `test_a_stuck_mount_costs_a_grep_its_timeout_and_is_named` (criterion 1 of H6: the fast rows, one `vfs.timeout` at the mount's path, one call cancelled; `glob` and `search` beside it) | 1, 5, 6 |
| `test_a_listing_shows_a_late_mount_bare_with_one_warning` (`ls`, `ls` of a batch, `tree`, `glob`; whole and as a page) | 1, 5 |
| `test_a_late_mount_the_caller_named_fails_the_call_and_keeps_the_rows` | 5 |
| `test_a_search_that_reaches_one_mount_is_not_timed` (one mount; live and trash of one mount; one mount and `/mcp`) | 1 |
| `test_an_addressed_storage_and_a_batch_are_not_timed` (`ls`, `stat`, `read`, `tree` of one path; `read` and `stat` of two mounts) | 1 |
| `test_a_write_over_two_mounts_is_never_cut_by_time` (both results when the gate opens, no call cancelled) | 1 |
| `test_a_tree_is_not_asked_of_a_mount_whose_root_is_late` (no `tree` call is counted; whole, with `after` alone, on a storage that does not page itself, and in the trash) | 2 |
| `test_a_tree_past_its_gate_is_waited_for_without_limit` | 2 |
| `test_a_root_that_refuses_or_fails_still_opens_the_gate` | 2 |
| `test_one_late_root_does_not_hold_the_tree_of_another_mount` (the `tree` of the live mount is sent while the root is stuck) | 2 |
| `test_a_mount_beneath_a_late_one_shows_only_when_it_gives_a_row` | 2 |
| `test_a_page_of_a_tree_is_timed_and_reports_a_late_mount_once` | 2, 5 |
| `test_a_page_past_a_mount_neither_asks_it_nor_clears_its_mark` (`tree` and `glob`) | 2, 7 |
| `test_a_late_call_is_cancelled_kept_and_let_go` (one task kept while it unwinds, none after; a fault reaches the loop's handler) | 6 |
| `test_a_callers_cancel_is_raised_as_it_was_given_and_marks_nothing` | 6 |
| `test_a_marked_mount_is_not_asked_until_its_timeout_has_passed` (calls counted; the kind, `retry_after_ms`, `timeout_ms`) | 7 |
| `test_one_probe_is_sent_in_each_timeout` (ten calls at once after the mark ran out send one) | 7 |
| `test_an_answer_in_time_clears_the_mark` (a success and a refusal) | 7 |
| `test_a_mark_goes_with_a_new_timeout_and_with_the_mount` (`update_mount`; `remove_mount` and `add_mount`; a late answer of the storage that was there before) | 7 |
| `test_a_late_page_of_a_tree_marks_only_a_mount_whose_root_is_late_too` | 7 |
| `test_a_mount_with_no_limit_is_awaited_in_the_callers_own_task` (no task is made) | 4, 6 |
| `test_a_timed_call_leaves_a_line_the_time_to_answer` (10 seconds left waits 9, one second waits a half; no mark) | 8 |
| `test_a_mark_names_no_mount_a_refused_caller_may_not_see` (`glob`, `grep` and `tree` by a caller whom the holder refuses; a leak test) | 7 |

Elsewhere:

- `tests/base/test_mounts.py::test_close_waits_for_a_late_call_before_it_closes_the_storage` and `::test_a_late_call_that_never_ends_does_not_hold_the_close`, for decision 10.
- `tests/base/test_mount_admin.py::test_a_timeout_is_set_kept_and_taken_away` (constructor, `add_mount`, `update_mount`, the root, the payload) and `::test_a_timeout_that_is_no_time_is_refused_before_anything_is_made` (zero, negative, `nan`, `inf`, `True`, a word; no `mkdir` is counted).
- `tests/shell/test_host.py::test_a_line_over_a_stuck_mount_gives_the_other_rows_and_names_it` and `::test_ls_in_a_line_keeps_the_record_of_a_mount_that_is_down`.
- `tests/programs/test_limits.py::test_a_run_hands_its_deadline_to_the_calls_it_makes`, with the doubles that file has.
- `tests/test_deadline.py::test_a_line_deadline_inside_another_is_the_sooner`.
- `tests/test_call_log.py::test_a_timeout_is_kept_and_no_limit_is_not_lost`.
- `tests/storage/database/test_late_reads.py::test_a_late_read_leaves_the_store_whole_and_no_connection_out`: an in-memory SQLite whose turn is held, and the Postgres leg with a table lock held by another connection.
- `tests/storage/database/test_late_reads.py::test_a_timeout_adds_no_statement`: the statements of `ls`, `tree`, a page of `tree`, `glob`, `grep` and `search` over two mounts, with a limit and with `None`, on both engines. This is criterion 5 of H6.

One existing test breaks: `tests/base/test_mount_admin.py::test_every_payload_is_a_json_fixed_point` pins the keys of the payload and gains `timeout`. EXECUTED on the trial, with 14 others that passed.

## Scope

In, one pull request:

- `src/vfs/mounts.py`: `MOUNT_TIMEOUT`, `TIMEOUT_KEY`, `validate_timeout`, `LateCalls`, `ran_over`, the two errors, the field of `Mount` and `MountPayload`.
- `src/vfs/listing.py`: `called`, `globbed`, `listed`, `tree`, `_in_turn`, `_heads`, `root_probes`, `_root_probe`, the new `several`, the field `late`. `_heads` is split into the asking and the making of rows, so that `tree` makes the rows from the answers of its gates.
- `src/vfs/cursor.py`: `reaches`, and one line in `served`.
- `src/vfs/base.py`: the constructor, `add_mount`, `update_mount`, `_attach_mount`, `_detach_mount`, `close`, `_rebuild_sorted_mounts`, `_route_single`, `_glob_dispatches`, `_grep_dispatches`.
- `src/vfs/sync.py`: three signatures.
- `src/vfs/deadline.py`, `src/vfs/shell/host.py`, `src/vfs/programs/limits.py`: decision 8, and decision 9 in `host.py`.
- `src/vfs/call_log.py`: decision 4.
- `src/vfs/result_errors.py`: one sentence of a docstring.
- The tests and pages named here.

Out:

- A `deadline=` on a verb. It can be added later beside this, and story H6 criteria 2 and 4 belong with it and with the run ledger.
- A flag of `vfs serve` for the timeout: [the other half's plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) owns the surface of the command line.
- How many rows a page of `tree` reads: part 10.
- Whether a refused connection is retried: part 3. A late call is no failed connection, and is not tried again.

## What the docs must say

- `documentation/maintainers/mounts.md`: the last paragraph of "What a listing shows at a mount point" says that a listing waits with no time limit (`:61`). It gives way to a section "How long a call waits for a mount": the table of decision 1, the gate, the mark and its probe, and the turns of 16. The bullet on cost (`:55`) says that `tree` asks a mounted root before that mount's subtree.
- `documentation/how-to/take-vfs-to-production.md`: one step. A mount has 30 seconds in a listing or a search over several. A host that serves agents over MCP sets `mount_timeout=5.0`, because a line there has 10. A storage built with longer budgets needs three times its longest. `None` waits for ever.
- The same page: a call that names one mount, and a batch of paths, wait without limit, and so does every write.
- `documentation/reference/glossary.md`: the Mount term gains a sentence on its timeout.
- `documentation/maintainers/cancellation.md`: a third source of a cancel, the kernel's own at a mount's timeout, whose caller does not wait for the unwind.
- Docstrings: both constructors, `add_mount`, `update_mount` (whose `None` differs here from its other arguments), `close`, `Mount`, `MountPayload`, and one sentence each in `ls`, `tree`, `glob`, `grep` and `search`: a mount that ran over is named by a record, and none of its rows are in the answer.
- `context/standards/roadmap.md`, story H6: criterion 1 met by the mount's `timeout=`, criterion 5 met, criterion 2 with nothing to refuse.

## Earlier decisions this reverses

- [A mount is listed as a directory is](../2026-11-18-a-mount-is-listed-as-a-directory-is/spec.md), decision 6: a listing waits for each mounted storage, and `tree` asks the mounts beneath it at the same time as their roots. It now waits for a set time, and a mount's `tree` follows its root.
- Story H6, criterion 1: a call's `deadline=`. The plan records it.
- The source, decision 2: a deeper `tree` is never timed. A page with a `limit` is, by part 6, decision 14.
- The source, decision 5: the detail says that a mount named alone is waited for without limit. It is left to the docs (decision 5).
- The source, decision 9: `close()` also cancels the timed calls still running. It waits for late calls alone, because `dev` now lets a call in hand end (decision 10).

## Not checked

- The Postgres leg ran on version 16 alone, over asyncpg. psycopg was not run.
- A peer that vanishes from the network was not run. A held lock and a held connection stood in for it. INFERRED: a cancel sent to a peer that is gone ends when the driver gives up, and the task is kept until then.
- `within` was read and changed on the trial, and no program was run: none is on the machine used. READ: wasiverse carries its caller's context into a tool's thread (`_door_tools.py`, `contextvars.copy_context`). The test of decision 8 for programs settles it.
- The trial does not guard `drain` by loop, does not take the sooner of two line deadlines, and holds no docstrings. `ty` was not run on it.
- The gate in the trash, and with `after` alone, was built in the trial and not run.
- The whole suite was not run, so a few more tests that pin a signature or a payload may break.

## Choices to confirm

1. **Is the limit cut by a line's deadline?** The side taken: yes, and such a cut sets no mark (decision 8). The other side leaves the two numbers apart, and with both defaults a dead mount then ends every whole-tree line over MCP at 124 with no rows and no name. It is additive, and can be taken out by removing one `min`.
2. **What is the default timeout for a host that serves MCP?** The side taken: 30 seconds everywhere, and the docs advise 5. The other side has `vfs serve` pass 5 by itself, which marks a dead mount at the first line and cuts a mount whose honest search takes six.
3. **Does a late page of `tree` cost a second call to the root?** The side taken: yes, so that a heavy page never hides a healthy mount (decision 7). The other side marks at once and waits one timeout and not two. After part 10 a page reads what it returns, and the second call can go.
4. **Is a page of `tree` with a `limit` timed?** The side taken: yes, by part 6. A page that honestly takes longer than the timeout loses that mount's rows and names it. The remedy is a longer `timeout` or a listing with no `limit`. The other side asks each root on each page.
5. **Are the words `"default"` and `"unchanged"` or a public marker object?** The side taken: the words, as `if_vid="absent"` has it. A marker object would be one more public name.
6. **Does a batch of paths over several mounts wait without limit?** The side taken: yes, as the source rules. The other side times each mount's share of a `stat` or a `read`, so that `grep -r hay /fast /dead` in a line is answered too. It would put a limit on a 10,000-row read. It can be added later.

The mount's `timeout=` over a call's `deadline=`, and the default of 30 seconds, are choices 2 and 3 of the plan.

## One line

A listing or a search over several mounts waits a set time for each, returns what the others gave with a record that names the late one, cancels the late call, and asks that mount once in each timeout until it answers; a write, a batch and a read of one mount are never cut by time.
