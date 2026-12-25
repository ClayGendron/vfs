# A slow mount costs a call a set time and is named

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-7-spec-review.md) is answered in the text. Nothing is built. It is part 7 of [the plan](plan.md), which cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves story H6 of [the roadmap](../../context/standards/roadmap.md), criteria 1 and 5. It is converted from landings 2 to 4 of [a call that reaches several mounts bounds each mount](../2026-11-18-a-call-that-reaches-several-mounts-bounds-each-mount/spec.md) (the source). It rests on part 6, which cuts and bounds the calls that this part times, and on the first landing of the source, which is built.

Claims carry a label. EXECUTED means a probe ran. READ means the code was read at `0b0dbfda`. INFERRED means neither. The probes are [what each verb says of a stuck mount](probes/part-7/what_each_verb_says_of_a_stuck_mount_output.md) (the verbs probe), [what a line says of a stuck mount](probes/part-7/what_a_line_says_of_a_stuck_mount_output.md) (the line probe), [what a timeout costs and leaves](probes/part-7/what_a_timeout_costs_and_leaves_output.md) (the engines probe), [what a close waits for](probes/part-7/what_a_close_waits_for_output.md) (the close probe), [what the first review found](probes/part-7/what_the_first_review_found_output.md) (the review probe) and [what the second review found](probes/part-7/what_the_second_review_found_output.md) (the second review probe). All six ran on [a trial of the decisions](probes/part-7/a_trial_of_the_decisions_output.md) (the trial), amended after each review. Its [patch](probes/part-7/a_trial_of_the_decisions.patch) goes on top of the two patches of part 6, [the amended trial](probes/part-6/the_amended_trial.patch) and then [the fix](probes/part-6/the_fix_after_the_second_review.patch).

## The outcome wanted

- **One dead mount no longer holds a listing or a search.** The call waits a set time for each mount, returns what the others gave, and names the late one.
- **Soon no call waits.** At most two timeouts after the first call over a dead mount, that mount is answered for at once. This holds too for a mount whose driver gives up by itself before the timeout. An `ls` or an unpaged `tree` learns it in one timeout. From then on at most one call in each timeout waits a second to learn whether the mount is well.
- **A live mount is never hidden for being asked something long.** Only a one-row question that goes unanswered, or that fails slowly because the storage cannot be reached, hides a mount from other callers.
- **A shell line says it too.** A line whose deadline is shorter than the timeout still gets the rows of the live mounts for its first search or listing.
- **A write is never cut by time.** Neither is a read of one mount.
- **A call whose mounts answer in time sends the statements it sent before**, with a limit or without one.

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
  - decision 9: a point beneath a failed mount shows only when a mount at or beneath it gave a row, and on a page each point at or above the key counts as told;
  - decision 13: one semaphore of 16 for each verb call, with "the slot is taken outside `called`", so that the timer "starts when a mount is asked and not while the call waits its turn". The gate "takes one slot for the root, gives it back, and then takes one for the `tree`";
  - decision 14: "The gate of part 7 holds for a `tree` with no `limit`." On a page with a `limit`, from a storage that pages itself, the mount's own page call is the timed call;
  - decision 15: `Cursor.served`, the cursor's set `passed`, and its list `failed` of pairs: "the path of each mount whose page call failed, and the answer as the storage gave it".
- **Part 2, specified and not built, and not waited for.** It makes the default of `retryable` follow the kind. This part passes `retryable=True` in both of its errors, which is right before part 2 and after it.
- **Part 5, specified and not built, and not waited for.** Its [decision 5](part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#5-a-wait-in-a-queue-ends-at-the-cancellation) ends a cancelled wait for a connection of a SQLite file at once. Until it is built such a late call stays until a connection is free.

## Terms

- **Timed call**: a call on the storage of a mount that the kernel waits for no longer than the mount's timeout.
- **Late call**: a timed call whose timeout passed before it answered.
- **Addressed storage**: the storage that a call names, or the only one it reaches. Without its answer the call has nothing to return.
- **Check**: one `stat` of a mount's root that the kernel sends for itself, in a task that belongs to no caller.
- **Mark**: the kernel's note that a mount's root was not answered within the whole timeout, or could not be reached, more than a second after it was asked. While it stands, timed calls on that mount are not sent.
- **Due**: a mark is due when its timeout has passed since it was set. The next timed call then starts a check.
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

- **The gate opens on any answer.** A root that refuses the caller, or that fails, has answered, and its `tree` is then asked as today. Only the two answers of decisions 5 and 7 close the gate. So the calls sent over mounts that answer are those of today, and criterion 5 of H6 holds.
- **The gate opens on a slow failure too** (decision 7), because that failure is the storage's own and carries no `timeout_ms`. The `tree` then fails in the same way, once, and is the mount's one failure. So the first `tree` over a mount whose driver gives up on a connect after 10 seconds waits 20. The mark is set by then, and the next `tree` asks nothing. EXECUTED, the second review probe.
- **In a listing with heads the gate costs no call.** It is the `stat` that gives the head. A bare listing with a gate, which is the trash and the two paged cases of the first row, sends one `stat` more for each mount it enters.
- **Each mount goes through its gate alone.** The `tree` of a live mount follows its own `stat` and never waits for the `stat` of another. The two calls are sent one after the other where they went together, so a `tree` over healthy mounts takes one round trip more.
- **A mount that declares `tree` and not `stat` has no gate**, and its `tree` is timed. Both databases declare both.
- **A closed gate is the failure of that mount's `tree`.** The answer of the `stat` takes its place, so decision 9 of part 6 treats the mount as a failed region, and the mount is reported once.

The cursor says which way holds: `Cursor.reaches(mount, *, trash) -> Literal["nothing", "page", "rest"]`. It is `nothing` when the key is past the mount, `page` when there is a `limit` and `pages_itself(mount)`, and `rest` otherwise. The kernel hands it to `MountListing.listed` and `tree` as `reach`, a callable, because `listing.py` and `cursor.py` stand on one rung of the layer ladder and neither imports the other. With no cursor `reach` is `None` and means `rest`. `_glob_dispatches` asks it too: a paged `glob` does not time a mount it will not ask. Without that rule, an empty answer that no storage gave would clear a mark, and a mark that is due would start a check for a mount the page does not need.

A gate lets one case through. A root that answers and a `tree` that then never does holds the call, as today. A time limit there would be a limit on the size of a mount. The storage's own failure, a dropped connection for example, ends it.

### 3. The timer stands in `MountListing.called`, around the storage call alone.

`called` gains `timed: bool = False`, by name only, so it never reaches a storage. It also hands `LateCalls.bounded` the callable that makes the check of decision 7, since `LateCalls` knows no storage call. `listed`, `root_probes` and `_root_probe` hand it on, `globbed` passes it through, and `_in_turn` of part 6 passes `timed=True` unless it is told otherwise. When it is true the call goes through `LateCalls.bounded` (decision 6).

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

- `MOUNT_TIMEOUT: Final = 3 * WALL_TIME_BUDGET` stands in `mounts.py`, which is 30.0. Three budgets leave a storage that stops its own work at 10 seconds the time to say so. Its shorter answer, with its rows, is better than none. A host may set less. A search that then honestly takes longer loses that mount's rows and names it, and by decision 7 it hides the mount from nobody. The constant is not exported.
- **The word is a literal and not a new type.** `None` must mean "no limit", so it cannot also mean "not given". `if_vid: Vid | Literal["absent"] | None` is the precedent (`src/vfs/base.py:2349`), and the naming page asks that a type in a public signature be public.
- `validate_timeout(timeout: object) -> float | None` in `mounts.py` takes a finite `int` or `float` above zero, or `None`. Anything else raises `ValueError`: zero, a negative number, `nan`, `inf`, a `bool`, and any other string. An `int` too large for a `float` is refused in the same words, since `math.isfinite` raises `OverflowError` for it. The words are "timeout must be a number of seconds above zero, or None for no limit, got ...". `add_mount` calls it beside the check of the mask, before the directory is made. `update_mount` calls it before any storage is asked, and the constructor before the root is built.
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

On a page, the cursor learns of a late mount from the same key. The late call never reaches the line that fills `Cursor.failed`, so `served` adds a pair to `failed` for each record that carries `timeout_ms`: the record's source, and a failed answer of the cursor's own op that holds one error of the record's kind at the storage's root. The answer is written in the storage's own paths because every other answer in `failed` is. Decision 9 of part 6 never recovers such an answer, since it is no `not_found`. A page then reports the mount once, by the rule of part 6, decision 14. EXECUTED, the second review probe: over a late mount with a live one beneath it, `tree` and `glob` drained at `limit=1` give each row of the whole listing once, and every record names the late mount.

### 6. A late call is cancelled when its time is up, and nobody waits for it to end.

`LateCalls` is a small class in `mounts.py`, beside `Removals`, which is its precedent: state the kernel keeps between calls, with no lock. The kernel makes one and hands it to each `MountListing` as the field `late`, because the marks outlive a copy of the table. It is given one argument, `table`, a callable that returns the kernel's table of mounts as it is now (decision 7). A `MountListing` made with no `late`, as some tests make it, gets one over an empty table, which marks nothing. It holds `tasks`, the late calls that have not ended, `checks`, the checks that are out, and `marks`.

`LateCalls.bounded(call, mount, op, answer, *, of_root, root)` does this. `of_root` says that the call is itself the `stat` of the root alone, which is `path=ROOT` and no batch. `root` makes the check's call, and is `None` for a storage that declares no `stat`.

1. A mount whose timeout is `None` is awaited plainly. There is no task and no timer.
2. A marked mount is answered for by decision 7.
3. Otherwise the call runs in a task of its own, and `asyncio.wait` waits for it until the time is up.
4. If it ended, its result, or its exception, is the call's, and decision 7 says whether the mark is cleared.
5. If it did not, the task is cancelled and kept, the mount is marked or a check is started by decision 7, and the error of decision 5 is returned at once.

- **`asyncio.wait` and not `asyncio.timeout`.** `asyncio.timeout` cancels and then waits for the cancelled call to unwind. On SQLite that is the end of the statement in hand, and on a dead peer it may never come.
- **The task is kept until it ends**, since the loop holds only a weak reference. A callback then drops it. If it ended with an exception that is no cancellation, the callback hands it to `loop.call_exception_handler` with the words "a call on a mount that had run over its timeout failed". EXECUTED, the close probe.
- **A caller's own cancel is as today.** The storage call is cancelled, the caller waits until it has unwound, and the same cancellation is raised, with its message. No mark is set and no check is started. This is criterion 3 of H6. EXECUTED, the close probe.
- **What the cancel leaves.** EXECUTED, the engines probe: a `grep` is cut while another transaction holds the mount's tables on Postgres, or the one connection of an in-memory SQLite. The answer comes while the call is still unwinding. Once the hold ends no late call and no connection is left out, and the file reads whole.

### 7. A mount that ran over is not asked again until its timeout has passed, and then by one call.

Here a mount has run over when its root was asked and did not answer, or was slow to say that it cannot be reached, and the one call is the kernel's own.

**Only the root's own `stat` marks a mount.** A mark hides a mount from every caller, so it must rest on a question that is small for any mount.

- A `stat` of the root alone that had the whole timeout and did not answer sets the mark, which stands for one timeout and is then due.
- **Any other late call sets no mark.** That is a `glob`, `grep` or `search`, the `stat` of roots a caller named, a page of `tree`, and any call whose wait a line cut. After such a call `LateCalls` starts a **check**: one `stat` of the mount's root, as the system actor, in a task of its own with a fresh `contextvars.Context`, so that no line's deadline or ceiling reaches it. The caller's answer does not wait for it.
- The check has the mount's whole timeout. If it answers in time, it clears any mark, but for the case of the next bullet. An exception is an answer here too, and is dropped: the next call meets it. If the check does not answer, it is cancelled and kept as a late call is, and the mark is set.
- **A slow failure to reach the mount is no answer.** It is a failed answer that holds a failure of kind `unavailable`, `backend_unavailable` or `timeout`, and that came more than `CHECK_WAIT` after the call was sent. A driver that gives up on a connect after 10 seconds gives one. From the check, or from a `stat` of the root alone, it sets the mark, which stands for one timeout. From any other timed call it starts a check, as a late call does. In each case the caller still gets the storage's own failure, and no mark is cleared. A failure that comes sooner clears the mark as any answer does, because a call that meets it does not wait. A refusal of the caller, a failure of any other kind, and an exception are answers however long they took. The three kinds are matched as they stand and not by their family, so `unavailable.integrity` is an answer.
- One check runs for a mount at a time. After a late call, or a slow failure, none is started while a mark stands and is not due.
- While a mark stands, a timed call on that mount is not sent. The answer is one `ErrorKind.backend_unavailable` at the mount's path, `retryable=True`. Its words are "not asked: this mount did not answer an earlier call in time". Its data holds `timeout_ms` and `retry_after_ms`, the time until the mark is due, at least 1. The merge rules treat it as any failure of the mount.
- **A mark that is due is tried by a check, and never by a caller's own call.** The first timed call that finds the mark due moves it one timeout on, starts the check and waits for it for at most `CHECK_WAIT = 1.0` second, and never longer than its own wait. If the check answers by then, the call is sent, with what is left of its one wait. If it does not, the call is answered "not asked" and the check runs on to the mount's whole timeout. Calls that arrive meanwhile are answered so at once. A mount that is well gives one row in far less than a second, so the first call after an outage has its rows. A mount that is still dead costs one call a second, and not a timeout.
- **The check outlives the caller that started it.** A caller who cancels, or whose line is cut, leaves the check to end by itself, so the mount is learned to be well all the same.
- Any timed call that ends in time clears the mark, whatever it answered, but for a slow failure to reach the mount. `update_mount` with a `timeout`, and `remove_mount`, drop the mark and cancel the check.
- A mark holds the storage object it was set for. `LateCalls` sets a mark or starts a check only while the kernel's table, read through `table` at that moment, holds the same storage at the mount's path. So a listing that began before a mount was removed or replaced asks nothing more of the old storage, and touches no mark or check of the new one. `table` is a callable and not the table, because `close()` puts a new table in its place (READ, `src/vfs/base.py:1069`).
- A call that is not timed reads no mark, sets none and clears none.
- Calls that were already waiting when the mark was set each wait out their own time.
- A storage that declares no `stat` (`Mount.declared_caps`) is never marked, because there is no small question to ask it. Each call over it waits its timeout. Both databases declare `stat`. A mount whose `deny_ops` holds `stat` is checked all the same: the question is the kernel's own, and its answer reaches no caller.
- `LateCalls` reads only tasks of the running loop. A check left by a loop that has ended counts as none.

EXECUTED, the review probe:

| Case | What happened |
|---|---|
| A `glob`, `grep`, `search`, page of `tree` or `stat` of named roots runs over on a live mount | one check each, no mark; another caller's `ls("/")` has no error, and its next search is sent |
| Ten `grep` calls over a dead mount, each cut by a line | one check, which sees no line deadline and no row ceiling; the mark stands after the whole timeout, and the next `grep` sends nothing |
| Ten calls at once find a mark due with a timeout of 3 seconds, and the mount is still dead | one `stat` is sent and no `grep`; all ten are answered while the check is still out |
| One call finds a mark due, and the mount is well | the same call returns the mount's rows |
| That caller is cancelled while the check is out | the check goes on, clears the mark, and the next caller has the rows |
| A long `grep` finds a mark due, and the mount is well | it is late, and no mark is left |

EXECUTED, the second review probe:

| Case | What happened |
|---|---|
| Postgres 16 behind a peer that went silent, over asyncpg and over psycopg. The driver gives up on a connect after 3 seconds, the timeout is 6, and each of five lines with a `grep` has 4 | the first waits and is cut, its check fails and sets the mark, and the other four send nothing. Without the rule on a slow failure all five waited, and no mark was ever set |
| The same mount, two `ls("/")` | the first gets the storage's own failure and sets the mark, and the second sends nothing |
| Each of the three kinds after two seconds, from the root's `stat` and from a `grep` | marked, the `grep` by one check; the next call sends nothing |
| The same kinds at once; `permission_denied` or an exception after two seconds | no mark, and the next call is sent |
| A mount is replaced while a `grep` on it is out, and the `grep` then runs over | the old storage is not asked again, no check is out, and the next `ls` marks the new mount |

**What the first callers wait.** A mark is set at most one timeout after a late call that was not the root's own, and sooner where the check fails sooner. So a second `grep` right after the first waits again, and a third does not. On a page of `tree` the mount point's head is asked after the page (part 6, decision 14). That is the root's own `stat`, so the first page over a dead mount waits two timeouts and sets the mark, and the pages after it wait for none. EXECUTED, the verbs probe.

**A mount that is only busy can be marked.** An in-memory storage serves one call at a time, and a pool can be used up. The check then waits behind other work, the late call that is still unwinding included, and 30 seconds of that is a mark. A pool whose own wait is shorter than the timeout fails slowly, and is a mark by the rule above. A mark therefore means one thing: the mount did not serve a one-row read in the whole of its timeout, or in the time its own driver gave it, which was more than a second. It clears with the first check after the work ends.

The other side keeps no memory. Every listing above a dead mount would then wait a whole timeout for as long as the mount is down. That is the outcome this part is to end.

### 8. Inside a line, a timed call leaves the line time to answer.

A line that is killed at its deadline returns nothing, so a timeout longer than what the line has left helps nobody. The wait is the lesser of the mount's timeout and `max(left - LINE_RESERVE, left / 2)`, where `left` is the time to the line's deadline and `LINE_RESERVE = 1.0` second. The kernel's own store divides its time to close in the same way (`src/vfs/kernel_store/store.py:693`).

- The line's deadline reaches the kernel through a context variable in `src/vfs/deadline.py`, beside the ceilings that already travel so: `line_deadline(deadline)`, a context manager that keeps the sooner of its argument and the one in force, and `current_line_deadline()`. `shell/host.py` cannot be asked: it stands above `mounts.py` on the ladder.
- `_line_run` in `shell/host.py` enters it where it sets the line's other ceilings. `within` in `programs/limits.py` enters it around the task of a program's run, whose own deadline kills it in the same way.
- **A wait cut by a line sets no mark itself.** The mount did not run over its own timeout, and a caller who sends a line with a short deadline must not hide a mount from others. The mount is marked by the check that its first line starts. With both defaults over MCP that is about 39 seconds after the first line: 9 of its wait and 30 of the check. With a driver that gives up on a connect after 10 seconds it is about 19. Until then each line that searches the whole tree takes about 9 seconds and then answers.
- **A later search in the same line may lose live mounts too.** The first search that meets a dead mount can spend all but a second of its line. A later one in the same line then waits for each mount, live ones among them, for half of what is left, and a live mount that needs longer is named as late and gives no rows. That lasts until the check of decision 7 has marked the dead mount. The outcome is promised for the first listing or search of a line. EXECUTED, the review probe: a line of 30 seconds with two `grep` calls over a live mount that takes 1.5 seconds and a dead one prints the live rows once, names both mounts after `second`, and exits 1. After the check the same line prints them twice and exits 0.
- A mount whose timeout is `None` is waited for without limit in a line too, and the line's deadline ends the line.

EXECUTED, the line probe: with 10 seconds, `grep -r hay / ; echo after` ends at 124 with nothing today. On the trial it prints the rows of `/fast`, names `/dead` on standard error, runs `echo after`, and exits 0.

This decision is not in the source, which was written when no line had a deadline shorter than its timeout.

### 9. `ls` in a line keeps the record of a mount that did not answer.

`_list` in `shell/host.py` hands each record of kind `timeout` or `backend_unavailable` on an `ls` that succeeded to `self.keep`, which the line's evidence already goes through. The line then carries it once, as a warning. Nothing is printed and the exit status stays 0, as for an `ls` that shows every name. Without it the row of `/dead` stands in the line's output and nothing says that the mount is dead. EXECUTED, the line probe: the errors of `ls /` hold `vfs.timeout` on the trial, and are empty without this decision.

The records of other kinds, a truncated listing for example, stay dropped as they are.

### The close

### 10. `close()` gives late calls half of `close_timeout`, and then closes their storages.

The storage beneath a late call may still be unwinding it. After the wait for `/bin` starts, `close()` makes one deadline of `close_timeout`. It cancels the checks first, which end at once and leave their `stat` among the late calls. It waits for the late calls for at most half of it, and then closes every target at once within what is left. `KernelStore.close(within=...)` is given the same remainder. No check starts after that, because the kernel's table is empty by then (decision 7). With no late call the wait is not entered, and each target has the whole `close_timeout`, as now.

- Only calls that are late already are waited for. A timed call in the middle of its time belongs to a caller, and a database lets the sessions in hand end first (`closing.py`).
- `LateCalls.drain(within)` cancels and waits for only the checks and tasks of the running loop, because a task of another loop cannot be awaited.
- A late call that is still there after that is left to its storage's `close`, which either waits for it or cuts it.

EXECUTED, the close probe: a late call that ends within the half has unwound before its storage is closed, and one that never ends does not keep `close()` from returning. EXECUTED, the review probe: a check that is out is cancelled by `close`, by `remove_mount` and by `update_mount(timeout=)`, and nothing is left of it.

## Cost

| Added | Rides on | Arithmetic | Bound |
|---|---|---|---|
| Statements | a verb call whose mounts answer in time | none. EXECUTED, the engines probe: seven calls over three mounts send the same number of statements with a limit and with `None`, on SQLite and on Postgres 16 | none needed |
| A task and a timer | each timed call | a listing or search over `m` mounts makes `m`, or `2m` where roots are probed. About 113,000 reads a day; one task and one timer handle each, no I/O | freed when the call ends |
| A round trip | an unpaged `tree` over mounts | the `tree` of a mount follows its `stat` | one |
| A `stat` more | a bare `tree` with a gate | the trash; a page with no `limit`; a storage that does not page itself | one for each mount entered |
| A check | each mount that had a late call or a slow failure | one `stat` of one row by the system actor. A dead mount that is asked all day has one in every two timeouts, one of waiting and one of asking: 1,440 a day at 30 seconds. Where the driver gives up after 10 seconds it has one in every 40: 2,160 a day. It never has more than one in each timeout: 2,880. Each holds one caller for at most a second | at most one at a time for each mount; it takes no slot of part 6 |
| A mark | each mount whose root did not answer, or failed slowly | one small object | the number of mounts |
| A late task, outside a line | each late call | at 20 calls a second, all over the whole tree, a dead mount first met by a `stat` is marked after 30 seconds: 600 late calls. First met by a `grep` it is marked after 60: 1,200, of which 600 wait at once | two timeouts of arrivals, then one check in each timeout at most |
| A late task, over MCP with both defaults | each line over the whole tree | a line waits about 9 seconds, so 180 callers wait at once. The mark comes after about 39 seconds: about 780 late calls | the first line's wait and one timeout of arrivals, then as above |

A wait that a line cuts sets no mark itself. Until the check that its late call starts has run its timeout, each line over the whole tree waits about 9 seconds and leaves one late call. After it, the mark answers. This holds whatever connect time the driver has, since a check that fails after more than a second marks as one that runs over does. A connect time of a second or less sets no mark, and then no call waits longer than that for the connect. With `mount_timeout=5.0` the mark comes after 10 seconds, and 200 late calls.

No lock is added, and no read waits on a writer.

**What one listing over dead mounts can wait.** Part 6 asks 16 at a time, so the first listing over `d` dead mounts waits up to `d / 16` turns of the timeout, rounded up. Two hundred dead mounts are 13 turns, six and a half minutes at 30 seconds. A mark lasts one timeout, so the first of them are due before such a listing ends. The next listing finds them due and waits for their checks, 16 at a time and at most `CHECK_WAIT` each: 13 seconds and not six minutes. Listings that arrive together share the checks, since a mount whose check is out is answered for at once. In a line the wait is cut by the line's own time. One dead mount is one turn.

**A late task that never ends.** A driver that does not let go of a cancelled call keeps its task and its connection. So the connections held are bounded by the pool. On Postgres a call cancelled in the pool's queue ends there. On a SQLite file it stays until a connection is free, until part 5, decision 5, is built. This part does not wait for part 5. Once the mark stands, the tasks grow only as the checks do, and only on a driver that ignores a cancel.

**Several waits in one call.** A `grep` over MCP with a read budget asks its mounts one after another (`src/vfs/base.py:7254`), so each dead mount costs a wait of its own. This is the `grep` verb asked for `content` under a byte ceiling, and not the shell's `grep`, which names no columns (READ, `src/vfs/base.py:3405`, `src/vfs/shell/served.py:305`). Its waits add up: `d` dead mounts are `d` timeouts, one after another, in the first such call. The check of each starts as its own wait ends, so each is marked one timeout after that. A page, and a `glob` whose rows hold a mount point, ask the rows and then a head: two waits for one dead mount in the first call.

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
| `test_a_mount_beneath_a_late_one_shows_only_when_it_gives_a_row` (`tree` and `glob`; drained at `limit=1` it gives the rows of the whole listing, by the told rule of part 6, decision 9) | 2, 5 |
| `test_a_page_of_a_tree_is_timed_and_reports_a_late_mount_once` | 2, 5 |
| `test_a_page_past_a_mount_neither_asks_it_nor_clears_its_mark` (`tree` and `glob`) | 2, 7 |
| `test_a_late_call_is_cancelled_kept_and_let_go` (one task kept while it unwinds, none after; a fault reaches the loop's handler) | 6 |
| `test_a_callers_cancel_is_raised_as_it_was_given_and_marks_nothing` | 6 |
| `test_a_marked_mount_is_not_asked_until_its_timeout_has_passed` (a late `stat` of the root alone marks; calls counted; the kind, `retry_after_ms`, `timeout_ms`) | 7 |
| `test_a_long_search_of_a_live_mount_does_not_hide_it` (`glob`, `grep`, `search`, a page of `tree` and named roots late, the root's `stat` prompt: no mark, one `stat` more, and the next caller's call is sent) | 7 |
| `test_a_call_cut_by_a_line_starts_one_check_that_marks_a_dead_mount` (ten cut calls send one `stat`; it sees no line deadline and no ceiling; the mark is set after the whole timeout) | 7, 8 |
| `test_one_check_is_sent_when_a_mark_is_due` (ten calls at once send one `stat` and nothing else, and each is answered after `CHECK_WAIT` with the check still out; when the root answers, the call that waited returns the mount's rows) | 7 |
| `test_a_check_goes_on_when_the_caller_that_started_it_is_cancelled` (the caller of a due mark cancelled, and cut by a line; the root answers, the mark is gone, and the next caller has the rows) | 7 |
| `test_a_storage_with_no_stat_is_never_marked` | 7 |
| `test_a_mount_that_fails_slowly_is_marked_and_one_that_fails_at_once_is_not` (the `stat` of the root, a `grep` that is not cut, and a `grep` cut by a line whose check then fails, each with `backend_unavailable` two seconds after it was sent: the next call sends nothing; `unavailable` and `timeout` the same; the same failure at once: no mark, and the next call is sent; `permission_denied` and an exception after two seconds: no mark; a `tree` sends its `stat` and its `tree`, has one record, and the next sends nothing) | 2, 7 |
| `test_an_answer_in_time_clears_the_mark` (a success, a refusal and an exception of the check; a success of a call that was waiting) | 7 |
| `test_a_mark_goes_with_a_new_timeout_and_with_the_mount` (`update_mount`; `remove_mount` and `add_mount`; a check that is out is cancelled; a late answer of the storage that was there before; a call that runs over after its mount was replaced starts no check) | 7 |
| `test_a_mount_with_no_limit_is_awaited_in_the_callers_own_task` (no task is made) | 4, 6 |
| `test_a_timed_call_leaves_a_line_the_time_to_answer` (10 seconds left waits 9, one second waits a half; no mark when the call ends) | 8 |
| `test_a_second_search_in_a_line_names_each_mount_it_could_not_wait_for` (one record for each mount cut in each search, and no mark on the live one) | 8 |
| `test_a_mark_names_no_mount_a_refused_caller_may_not_see` (`glob`, `grep` and `tree` by a caller whom the holder answers with a refusal; a leak test. A holder that is late in place of refusing may name a mount beneath it, by decision 11 of part 6, where only a denial hides) | 7 |

Elsewhere:

- `tests/base/test_mounts.py::test_close_waits_for_a_late_call_before_it_closes_the_storage`, `::test_a_late_call_that_never_ends_does_not_hold_the_close` and `::test_close_cancels_a_check_that_is_out`, for decision 10.
- `tests/base/test_mount_admin.py::test_a_timeout_is_set_kept_and_taken_away` (constructor, `add_mount`, `update_mount`, the root, the payload) and `::test_a_timeout_that_is_no_time_is_refused_before_anything_is_made` (zero, negative, `nan`, `inf`, `True`, a word, `10**400`; no `mkdir` is counted).
- `tests/shell/test_host.py::test_a_line_over_a_stuck_mount_gives_the_other_rows_and_names_it` and `::test_ls_in_a_line_keeps_the_record_of_a_mount_that_is_down`.
- `tests/programs/test_limits.py::test_a_run_hands_its_deadline_to_the_calls_it_makes`, with the doubles that file has.
- `tests/test_deadline.py::test_a_line_deadline_inside_another_is_the_sooner`.
- `tests/test_call_log.py::test_a_timeout_is_kept_and_no_limit_is_not_lost`.
- `tests/storage/database/test_late_reads.py::test_a_late_read_leaves_the_store_whole_and_no_connection_out`: an in-memory SQLite whose turn is held, and the Postgres leg with a table lock held by another connection.
- `tests/storage/database/test_late_reads.py::test_a_timeout_adds_no_statement`: the statements of `ls`, `tree`, a page of `tree`, `glob`, `grep` and `search` over two mounts, with a limit and with `None`, on both engines. This is criterion 5 of H6.

One existing test breaks: `tests/base/test_mount_admin.py::test_every_payload_is_a_json_fixed_point` pins the keys of the payload and gains `timeout`. EXECUTED on the trial, with 14 others that passed.

## Scope

In, one pull request:

- `src/vfs/mounts.py`: `MOUNT_TIMEOUT`, `LINE_RESERVE`, `CHECK_WAIT`, `TIMEOUT_KEY`, `validate_timeout`, `LateCalls`, `ran_over`, the two errors, the field of `Mount` and `MountPayload`.
- `src/vfs/listing.py`: `called`, `globbed`, `listed`, `tree`, `_in_turn`, `_heads`, `root_probes`, `_root_probe`, the new `several`, the field `late`. `_heads` is split into the asking and the making of rows, so that `tree` makes the rows from the answers of its gates.
- `src/vfs/cursor.py`: `reaches`, and one statement in `served`.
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

- `documentation/maintainers/mounts.md`: the last paragraph of "What a listing shows at a mount point" says that a listing waits with no time limit (`:61`). It gives way to a section "How long a call waits for a mount": the table of decision 1, the gate, the check, the mark, and the turns of 16. The bullet on cost (`:55`) says that `tree` asks a mounted root before that mount's subtree.
- `documentation/how-to/take-vfs-to-production.md`: one step. A mount has 30 seconds in a listing or a search over several. A dead mount is answered for at once after two timeouts at most, whatever connect time its driver has, so a host that serves agents over MCP, where a line has 10 seconds, may set `mount_timeout=5.0` to learn it in about 10 seconds and not in about 39. A host that sets `mount_timeout=5.0` also builds its storages with `grep_wall_seconds`, `glob_wall_seconds` and `search_wall_seconds` of at most a third of it, or a search that honestly takes longer loses that mount's rows and names it. An in-memory storage takes the first two alone (`src/vfs/storage/backends/memory.py:79`). A storage built with longer budgets needs three times its longest. `None` waits for ever.
- The same page: a call that names one mount, and a batch of paths, wait without limit, and so does every write.
- `documentation/reference/glossary.md`: the Mount term gains a sentence on its timeout.
- `documentation/maintainers/cancellation.md`: a third source of a cancel, the kernel's own at a mount's timeout, whose caller does not wait for the unwind. The check is a call that no caller owns, and `close`, `remove_mount` and `update_mount(timeout=)` cancel it.
- Docstrings: both constructors, `add_mount`, `update_mount` (whose `None` differs here from its other arguments), `close`, `Mount`, `MountPayload`, and one sentence each in `ls`, `tree`, `glob`, `grep` and `search`: a mount that ran over is named by a record, and none of its rows are in the answer.
- `context/standards/roadmap.md`, story H6: criterion 1 met by the mount's `timeout=`, criterion 5 met, criterion 2 with nothing to refuse.

## Earlier decisions this reverses

- [A mount is listed as a directory is](../2026-11-18-a-mount-is-listed-as-a-directory-is/spec.md), decision 6: a listing waits for each mounted storage, and `tree` asks the mounts beneath it at the same time as their roots. It now waits for a set time, and a mount's `tree` follows its root.
- Story H6, criterion 1: a call's `deadline=`. The plan records it.
- The source, decision 2: a deeper `tree` is never timed. A page with a `limit` is, by part 6, decision 14.
- The source, decision 5: the detail says that a mount named alone is waited for without limit. It is left to the docs (decision 5).
- The source, decision 9: `close()` also cancels the timed calls still running. It waits for late calls alone, because `dev` now lets a call in hand end (decision 10).

## Not checked

- The Postgres leg ran on version 16 alone. psycopg was run for a silent peer and for nothing else.
- A peer that vanishes from a real network was not run. A held lock, a held connection and a proxy that goes silent stood in for it. Behind the proxy a cancelled connect ended and left no late call. INFERRED: a cancel sent to a peer that is gone ends when the driver gives up, and the task is kept until then.
- A pool whose own wait ends before the mount's timeout was not run. READ: a storage answers `unavailable` for it (`src/vfs/storage/backends/database/core.py:274`), and the rule on a slow failure takes that kind. The doubles ran the kind.
- `within` was read and changed on the trial, and no program was run: none is on the machine used. READ: wasiverse carries its caller's context into a tool's thread (`_door_tools.py`, `contextvars.copy_context`). The test of decision 8 for programs settles it.
- The trial does not guard `drain` or the checks by loop, does not take the sooner of two line deadlines, and holds no docstrings. `ty` was not run on it.
- The gate in the trash, and with `after` alone, was run by the review and not by a saved probe.
- The whole suite was not run, so a few more tests that pin a signature or a payload may break.

## Choices to confirm

1. **Is the limit cut by a line's deadline?** The side taken: yes, and such a cut sets no mark but starts a check (decisions 7 and 8). The other side leaves the two numbers apart, and with both defaults a dead mount then ends every whole-tree line over MCP at 124 with no rows and no name. It is additive, and can be taken out by removing one `min`.
2. **What is the default timeout for a host that serves MCP?** The side taken: 30 seconds everywhere, and the docs name 5 with its price. The other side has `vfs serve` pass 5 by itself, which marks a dead mount after about 10 seconds and not 39, and cuts a mount whose honest search takes six.
3. **Does the call that finds a mark due wait for the check?** The side taken: yes, for at most a second, so that a mount that is well again gives its rows to the first call that asks (decision 7). The other side answers that call "not asked" at once as well. Nobody then ever waits for a marked mount, and the first call after an outage misses a live mount's rows, however long ago the outage was.
4. **Is a page of `tree` with a `limit` timed?** The side taken: yes, by part 6. A page that honestly takes longer than the timeout loses that mount's rows and names it. The remedy is a longer `timeout` or a listing with no `limit`. The other side asks each root on each page.
5. **Are the words `"default"` and `"unchanged"` or a public marker object?** The side taken: the words, as `if_vid="absent"` has it. A marker object would be one more public name.
6. **Does a batch of paths over several mounts wait without limit?** The side taken: yes, as the source rules. The other side times each mount's share of a `stat` or a `read`, so that `grep -r hay /fast /dead` in a line is answered too. It would put a limit on a 10,000-row read. It can be added later.

The mount's `timeout=` over a call's `deadline=`, and the default of 30 seconds, are choices 2 and 3 of the plan.

## One line

A listing or a search over several mounts waits a set time for each, returns what the others gave with a record that names the late one, cancels the late call, and, once a one-row question to that mount has gone unanswered too, or has failed slowly, stops asking it until such a question is answered; a write, a batch and a read of one mount are never cut by time.
