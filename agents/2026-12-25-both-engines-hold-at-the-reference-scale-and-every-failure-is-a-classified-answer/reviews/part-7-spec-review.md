# Spec review: a slow mount costs a call a set time and is named

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 7](../part-7-a-slow-mount-costs-a-call-a-set-time-and-is-named.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `dd2801e62e43`), with [the plan](../plan.md) and [part 6](../part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md) whole, decision 5 of [part 5](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md), [the source](../../2026-11-18-a-call-that-reaches-several-mounts-bounds-each-mount/spec.md) whole, the five saved outputs and the patch of the trial, and the tree at `0b0dbfda`. Six questions came with it, and no answer, no summary and no expected verdict. Three throwaway probes ran on a scratch copy of `src/` with the amended trial of part 6 and the trial of part 7 applied, over in-memory SQLite and storage doubles. The first ran lines with the ceilings of MCP, a mount whose timeout is shorter than its `grep`, and a cancelled probe of a mark. The second ran the MCP line with the dead mounts first and last. The third ran the gate in the trash and with `after` alone, two searches in one line, and a late page of `tree` with 10 seconds left and a timeout of 5. A fourth, of calls queued for a Postgres pool, failed on its own constructor call, was not repeated, and supports nothing here. The saved probes of the spec were read and not run again. The box was 45 minutes, and every step was reached inside it. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Do the gate and `Cursor.reaches` agree with part 6 in every case?** Yes, in every case run. EXECUTED on the trial, with a storage that pages itself and one that does not: `tree("/trash")`, the trash with `limit=1`, the trash with `after` alone, `tree("/")` with `after` alone, and a key past the mount. In each, `reaches` said `nothing` exactly where `_asked` sent nothing, no `tree` was sent behind a late root, and one record named the mount. A paged `glob` over both sides of the tombstone agreed too. A mount beneath a late one has its own gate and shows by decision 9 of part 6 (READ, `enter` in the patch); that case was not run.
2. **Can one caller get a healthy mount marked by a call other than a page of `tree`?** Yes, and the setting the docs are to advise makes it ordinary. EXECUTED: with a timeout shorter than one caller's `grep`, the mount was marked, and another caller's `ls("/")` and `grep` were answered "not asked", while a `stat` of the same mount answered at once. A `glob`, a `search` and the `stat` of many named roots mark in the same way (READ, `bounded` in the patch, where only the word `tree` is let off). That is H1.
3. **Does the line's deadline reach every verb call?** Yes, as far as reading shows. READ: a nested script goes through the same `_run_bound`; the waits of a step run under `ensure_future`, which copies the context (`src/vfs/shell/host.py:861`); a host tool's verbs run in a copy of the caller's context (`src/vfs/tool_context.py:2174`, `:2211`, `src/vfs/offload.py:719`); and a run's task is made inside `line_deadline`, whose context wasiverse carries into the tool's thread (`_door_tools.py:251`). Work that outlives the line and is made inside it with a copied context was looked for and not found among the listed `create_task` calls that make verb calls. The test in `test_limits.py` settles programs. What the deadline then does to the second search of a line is M1.
4. **Is there an order that loses a task, misplaces a fault or closes a storage under a call?** None was found. READ: a second cancel during the unwind leaves the task in `tasks`; no await stands between the end of the wait and the cancel; `close()` parks its targets before the drain, so a `close()` cut there can be tried again; `remove_mount` hands back a storage with a call unwinding as `dev` does today, and the session gate lets it end. One order loses a turn and not a task: a caller who cancels the probe of a mark (L1).
5. **Is the rule for two mounts right?** Yes. READ: the views and the heads are built apart from `capable` and are not in what `several` is given, so one mount and `/mcp` is one mount. A search whose branches are all empty is timed only if its probes reach two mounts, and with no probe there is no call. A paged `glob` counts mounts its key has passed, so its last mount may be timed where a call of one mount is not. Its work has a budget, so that is harmless.
6. **Are the kept tasks and the turns acceptable at the reference deployment?** The turns are: 200 dead mounts is not a deployment, and one dead mount is one turn. The text on who pays them is inexact (L3). The kept tasks are not costed for the default host over MCP, where no mark is ever set (M2).

## Decisions, one line each

- 1, what is timed: holds, on decision 2 of the source. The `stat` of named roots is a batch by its own reasoning, and is timed because the search it belongs to is.
- 2, the gate: holds. EXECUTED in the trash and with `after` alone, which the spec lists as not run.
- 3, the timer in `called`: holds, and agrees with decision 13 of part 6.
- 4, the setting: holds as an interface. Its reason, three budgets, is broken by the advice of 5 seconds (H1).
- 5, the record: holds. The departure from the source's detail is named.
- 6, the late call: holds.
- 7, the mark: does not hold, because work that is only long can set it (H1); L1.
- 8, the line: holds for the first search of a line and not for the next (M1).
- 9, `ls` in a line: holds. EXECUTED for `ls -l /` and `echo /*` as well.
- 10, `close()`: holds, on the parking and the session gate of `dev`.

## Acceptance criteria, countable as written

- Criterion 1 of H6: countable. The rows, one `vfs.timeout`, and one call cancelled. The departure from its `deadline=` is the plan's and is named.
- Criterion 5 of H6: countable. Statements compared with a limit and with `None`, on both engines.
- The other tests each count calls, states or records, and time is moved by `MovedClock`. Each states an answer that `dev` does not give, or is marked as a guard to be seen failing against a mutation.
- Missing: a search of any verb but `tree` that runs long over a live mount (H1), the second search of a line (M1), and a cancelled probe (L1).

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none. A note.
- The scope: one pull request, as the plan rules. It touches six files the plan's table does not give this part, and Scope names each with what changes.
- Depends on part 6, drafted and not built. The quoted places, decisions 8, 9, 13, 14 and 15, say what is claimed. Part 2 is named and not waited for. Part 5 is relied on and not named (M2).

## Scale and the production posture

- Statements: none added. READ, the engines probe: seven calls send equal counts on SQLite and on Postgres 16.
- Marks: one for each mount. Slots: 16 for each verb call, from part 6.
- Late tasks: the bound given is one for each probe, which holds only where marks are set (M2).
- A 10,000-file batch is never timed, in either direction. No statement grows with it.
- No lock is added, and no read waits on a writer. No designed cap: a `tree` past its gate has no limit. A page of `tree` and a search do have one, which `None` lifts.

## Constitution and AGENTS.md checks

- Primitives: Mount gains a field. No sixth primitive; a mark is state of the kernel and is not addressed.
- Layers: `cursor.py` may import `vfs.mounts`, one rung beneath it, and `mounts.py` may import `vfs.deadline` (READ, `tests/lint/test_code_shape.py:78`).
- Imports, `assert`, counts and clocks: as the rules ask. The clock is read through `vfs.deadline`.
- Names: the two literal words follow `if_vid` (READ, `src/vfs/base.py:2349`).

## Premortem

- One agent's heavy pattern hides a live mount from everybody, again and again: H1.
- A line over MCP reports a live mount as late, and its `grep` exits 1 as if nothing matched: M1.
- A dead mount costs every whole-tree line nine seconds for as long as it is down, and nobody planned for it: M2.

## Findings, most severe first

**H1. Any long `glob`, `grep` or `search` marks a live mount and hides it from every caller, and the advised setting makes that ordinary** ([decision 7](../part-7-a-slow-mount-costs-a-call-a-set-time-and-is-named.md#7-a-mount-that-ran-over-is-not-asked-again-until-its-timeout-has-passed-and-then-by-one-call); decision 4; "What the docs must say"). Decision 7 keeps a late page of `tree` from marking, so that one caller cannot "hide a healthy mount from everyone". It lets every other timed call mark. A `grep` may honestly work for 10 seconds, and the production page is to advise `mount_timeout=5.0`, in the same step that asks for three times the longest budget. EXECUTED: with a timeout below one caller's `grep`, a second caller's `ls("/")` and `grep` answered `vfs.unavailable.backend`, "not asked", while the mount's `stat` answered at once. At 30 seconds it is rarer and still open: a budget is read between statements and batches and never inside one (READ, `src/vfs/storage/backends/database/grep.py:67`, `reads.py:604`), and no engine sets a statement timeout. The spec's own claim that a mark "means the mount did not serve a one-row read in 30 seconds" is therefore false.

The page's own remedy fails where it is most needed. EXECUTED: with a timeout of 5 and a line of 10 seconds, a dead mount's page waits 5, the `stat` after it has less than 5 left, its wait is cut by the line, and no mark is set. Consequence if built: one heavy search every few seconds removes a live mount from every agent's listings, and a dead mount met by pages is not marked in a line. What the design should be: only a one-row question that had the mount's whole timeout may mark, and no caller waits for it. Fix text, in place of the paragraph "A late page of `tree` sets no mark by itself", with the first bullet and choice 3 changed to match:

> **Only the root's own `stat` marks a mount.** A `stat` of the root alone that had the whole timeout and did not answer sets the mark. Any other late call does not: a `glob`, `grep` or `search`, the `stat` of roots a caller named, a page of `tree`, and any call whose wait a line cut. After such a call `LateCalls` starts a **check**: one `stat` of the mount's root, as the system actor, in a task of its own with a fresh `contextvars.Context`, so that no line's deadline or ceiling reaches it. The caller's answer does not wait for it. The check has the mount's whole timeout. If it answers in time, whatever it says, it clears any mark. If it does not, it is cancelled and kept as a late call is, and the mark is set. One check runs for a mount at a time, and none is sent while a mark stands and is not due. `MountListing.called` hands `bounded` the callable that makes it, since `LateCalls` knows no storage. `close()` cancels the checks before it waits for the late calls. A mount that does not declare `stat` is marked by any late call that had the whole timeout.

With it a short line can lead to a mark honestly, so decision 8's "a dead mount is never marked by a line" becomes "is marked by the check that its first line starts". Cost gains: "at most one `stat` at a time for each mount that had a late call". The docs sentence: "A host that sets `mount_timeout=5.0` also builds its storages with `grep_wall_seconds`, `glob_wall_seconds` and `search_wall_seconds` of at most a third of it, or a search that honestly takes longer loses that mount's rows and names it." Tests: `test_a_long_search_of_a_live_mount_does_not_hide_it` (`glob`, `grep`, `search` and named roots late, the `stat` prompt: the next caller's call is sent) and `test_a_call_cut_by_a_line_starts_one_check_that_marks_a_dead_mount` (ten cut calls send one `stat`; the mark is set after the whole timeout).

**M1. The second search of a line loses the rows of live mounts** (decision 8; the third bullet of The outcome wanted). The first search over a dead mount spends all but a second, and the next one waits for every mount, live or dead, for half of what is left. EXECUTED, a line of 10 seconds with a live mount whose `grep` takes 1.5 seconds: `grep -r hay / ; echo second ; grep -r hay /` printed the live rows once. The second `grep` said "/live ... was not answered within 0.5 s" and the line exited 1, which is what `grep` answers when nothing matches. With no dead mount the same line prints the rows twice. The outcome "still gets the rows of the live mounts" is not kept, and the spec does not say so. With H1's check the case is left to the first timeout and to each probe of a mark, so stating it is enough. Closes with this text in decision 8 and one test:

> The first search that meets a dead mount can spend all but a second of its line. A later one in the same line then waits for each mount, live ones among them, for half of what is left, and a live mount that needs longer is named as late and gives no rows. That lasts until the check of decision 7 has marked the dead mount. The outcome is promised for the first listing or search of a line.

The test: `tests/base/test_slow_mounts.py::test_a_second_search_in_a_line_names_each_mount_it_could_not_wait_for`, which holds one record for each mount cut and no mark on the live one. The third outcome bullet gains "for its first search".

**M2. The cost of late calls is given for a host that sets marks, and the default host over MCP sets none** (Cost, the row "A late task", and "A late task that never ends"). By decision 8 a wait cut by a line sets no mark, and with both defaults every wait over MCP is cut. So "one probe in each timeout: 2,880 a day" does not hold there. EXECUTED: no mark stood after two lines had met a dead mount. If the 20 calls a second of the peak are lines over the whole tree, each holds its caller about 9 seconds, about 180 stand at once, and 20 late calls a second are made for as long as the mount is down. "The tasks grow only as the probes do" is false there too. And "cancelled there, which costs nothing" is not true on `dev` for a SQLite file: part 5 found that a caller cancelled in the pool's queue is not back while another holds the connection, and its decision 5 changes that. Part 5 is not named here. Closes with H1's check, which bounds this at one timeout, and with these sentences:

> A line sets no mark itself. Until the check that its late call starts has run its timeout, each line over the whole tree waits about 9 seconds and leaves one late call: at 20 a second, up to about 600 in the first 30 seconds, and 180 callers waiting at once. After it, the mark answers.

> On Postgres a call cancelled in the pool's queue ends there. On a SQLite file it stays until a connection is free, until part 5, decision 5, is built. This part does not wait for part 5.

**L1. A cancelled probe hides a live mount for another timeout** (decision 7). The probe moves the mark on before it is sent. EXECUTED: when its caller cancelled it, the next caller was answered "not asked" though the mount was well. Agents cancel often. Fix text, after "It moves the mark one timeout on, and is sent": "A probe whose caller cancels it, or whose wait a line cuts, gives its turn back: the mark is due at once, and the next timed call is the probe." The test `test_one_probe_is_sent_in_each_timeout` gains the case.

**L2. A mark answers for one mount, and not for "the rest"** (Cost, "Several waits in one call"). A `grep` with a read budget asks its mounts in turn, so each dead mount costs a whole timeout of its own: three are 90 seconds. The path is the `grep` verb asked for `content` under a byte ceiling, and not the shell's `grep`, which names no columns (READ, `src/vfs/base.py:3405`, `src/vfs/shell/served.py:305`). Fix text: "Its waits add up: `d` dead mounts are `d` timeouts, one after another, in the first such call. After it each is marked."

**L3. Not one listing pays the turns when marks run out together** (Cost, "What one listing over dead mounts can wait"). Each mark is moved on as its own probe is sent, so listings that arrive together share the mounts out, 16 to each at a time (INFERRED from `_standing` in the patch and the slots of part 6). Fix text: "When the marks run out together, the listings that arrive then share the probes, and each waits at least one turn."

**L4. `LINE_RESERVE` has no home** (Scope). Fix text, for the line on `src/vfs/mounts.py`: "`MOUNT_TIMEOUT`, `LINE_RESERVE`, `TIMEOUT_KEY`, ...". The same line names `math.isfinite`'s one gap: "an `int` too large for a `float` is refused in the same words", since `isfinite` raises `OverflowError` for it.

## Checked and found clean

- **The facts about the tree.** READ and true at `0b0dbfda`: `gather_settled` and its two callers, `called`, the budgets of `ls` and the lack of one in `tree`, the two line deadlines, the unused `retry_after_ms`, the `None` that the call log drops, the division of time in the kernel store's close, and the two lines of `mounts.md`.
- **The line, over the wire.** EXECUTED with the ceilings of MCP: `grep -r`, `find`, `tree`, `ls -l` and `echo /*` over `/` with a dead mount each gave the live rows and kept the record. One and two dead mounts, mounted first or last, cost one wait.
- **A record beneath a late holder.** When a mount that would refuse a caller is late in place of refusing, a record may name a mount beneath it. That follows decision 11 of part 6, by which only a denial hides (INFERRED). A note, and the leak test should say that its holder answers.
- **A storage that swallows its cancel** and answers a page late can add its key to a cursor before the page is cut. Only that mount's rows, already reported as missing, are touched (INFERRED). A note.
- **The choices.** Choices 1, 2, 4, 5 and 6 take the side that can be changed later. Choice 3 goes away with H1's check, which costs the caller no second wait.
- **The reversals.** All five are named, and the two of the listing spec and the source say what is claimed.
- **What a builder would guess.** With H1, M1 and L4 written in, nothing: every name, place, keyword order, error field and test is given.
- **Not reached**: a program's run, psycopg, a peer that is gone, and the whole suite, as the spec says of itself.

## Disposition

2026-12-25, after round 1. The cases were run on an amended trial, in [the review probe](../probes/part-7/what_the_first_review_found_output.md), and the other four probes of the part were run on it again.

- **H1**: taken in decision 7 with the fix text, and in decisions 3, 4, 6, 8 and 10, Terms, Cost, Tests, the docs and choice 3. Only a `stat` of the root alone that had the whole timeout marks. Any other late call starts a check that no caller waits for. Three departures. First, by the fix text a caller's own call still tries a mark that is due, so a long `grep` as that call would run late, no check would be sent because the mark had just been moved on, and a live mount would stay hidden. A due mark is therefore tried by a check too, and its caller waits for it for at most one second (`CHECK_WAIT`). Second, a storage that declares no `stat` is never marked, where the fix text marks it after any late call: that would hide a live mount for a long search, which is this finding. Third, the docs say that a host may set 5 seconds and not that it sets it, because the check now marks a dead mount with the default too. The outcome "the next call does not wait again" now says two timeouts at most.
- **M1**: taken in decision 8 with the text given, in the third bullet on the rows of a line under The outcome wanted, and in `test_a_second_search_in_a_line_names_each_mount_it_could_not_wait_for`. EXECUTED again: the same line prints both searches once the check has marked the dead mount.
- **M2**: taken in Cost, decision 8 and Builds on, where part 5, decision 5, is named. One departure in the arithmetic: the mark comes one timeout after the first line's own wait, so after about 39 seconds and about 780 late calls, and not 30 seconds and 600. A row for calls outside a line is added.
- **L1**: taken in decision 7 in another way. The check belongs to no caller, so a caller who cancels, or whose line is cut, loses no turn: the check goes on and clears the mark. The case is `test_a_check_goes_on_when_the_caller_that_started_it_is_cancelled`, and `test_one_probe_is_sent_in_each_timeout` is now `test_one_check_is_sent_when_a_mark_is_due`.
- **L2**: taken in Cost, with the path named. The last sentence of the fix text now says that each is marked by its check, one timeout after its own wait.
- **L3**: taken in Cost. Since a caller waits at most a second for a check, the turns after the first listing are of one second and not of the timeout. The text also says that marks lapse before a listing over more than 16 dead mounts ends.
- **L4**: taken as written in Scope, with `CHECK_WAIT` beside it, and the `int` too large for a `float` in decision 4 and its test.

## Round 2

Dated 2026-12-25, the last round, by a fresh reader that did not write the spec. The amended text was read whole from the working tree (SHA-256 beginning `2e3e16e77d75`) against round 1, its Disposition, the amended patch and the saved outputs, with part 6 and the second round of [its review](part-6-spec-review.md). Three throwaway probes ran on a scratch copy of `src/` with both amended trials applied. The first put a Postgres 16 mount, over asyncpg, behind a proxy that then went silent: with the driver's own connect time, and with one shorter than the mount's timeout. The second listed a mount beneath a late one, whole and paged. The third replaced a mount while a call on it was out. The first and third ran again with the fix text below written into a second copy, and so did the saved review probe, which gave its saved output but for one rounded figure. The box was 45 minutes, and every step was reached inside it. The labels are those of the first paragraph.

**The round-1 findings.**

- **H1: closed.** Only the root's own `stat` marks. The saved output shows one check and no mark for each of the five long calls (EXECUTED again).
- **M1: closed.** The text, the outcome bullet and the test are there.
- **M2: closed.** The bound holds where the check does not answer. M3 is the case where it does. The arithmetic is right: 9 s and 30 s, 180 waiting, 780 late calls, and 1,440 checks a day.
- **L1: closed.** The check belongs to no caller, so a cancel loses no turn (EXECUTED again).
- **L2, L3, L4: closed**, each with its text in place.

**The departures, judged.**

- **A due mark is tried by a check, for which its caller waits at most a second: sound.** The fix text of round 1 would have kept a live mount hidden behind a long `grep`. The check runs on after the second, so a mount that takes longer to answer is still learned to be well.
- **A storage with no `stat` is never marked: sound.** Marking it would be H1 again. Its cost is stated.
- **The docs say "may set 5" and not "sets 5": sound**, with the sentence on the three budgets beside it.
- **39 seconds and 780 late calls: right**, and round 1's figures were too low.

**The questions, answered for the amended text.**

1. **The gate and `reaches` against part 6.** They agree. EXECUTED, `/late` stuck with a live mount at `/late/r/n`: whole, with `after` alone, and with `limit`, both verbs show `/late` bare with one record, and show the mount beneath only when it gave a row. Round 1 ran the trash. Part 6's second round changes two things this part leans on (L6).
2. **A healthy mount marked by one caller.** Not by a call that is only long. A pool that is used up can do it, through untimed calls: many reads that name the one mount, or a long write on an in-memory store. The mount then did not serve a one-row read for the whole timeout, and any other caller would have waited as long. The text says so, and the check that is out clears the mark as soon as the work ends (READ, `_checked`). Accepted.
3. **The line's deadline.** Round 1's reading stands: it reaches every call by the context, and the check alone leaves it, on purpose. The test for programs settles what was not run.
4. **Orders of ending, cancel, removal and close.** No order loses a task or closes a storage that `dev` protects. One order crosses two mounts (L5). A note: a fault raised while a call unwinds after a caller's cancel or a `close` reaches the loop's handler too, with words that say the call ran over. The words are loose and the fault is not lost.
5. **Two mounts.** Round 1's answer stands. The root counts as a mount, and nothing asks it by a timed call when it is the only one.
6. **Cost.** Acceptable. Turns of 16 are now a second each. The tasks are bounded by the check, save in M3.

**M3 (new, Medium; the amendment made it). A dead mount whose driver gives up inside the timeout is never marked, so every call over the tree goes on waiting** ([decision 7](../part-7-a-slow-mount-costs-a-call-a-set-time-and-is-named.md#7-a-mount-that-ran-over-is-not-asked-again-until-its-timeout-has-passed-and-then-by-one-call), "If it answers in time, whatever it says, it clears any mark"; the second outcome; Cost, the row "over MCP"). A failure to connect is an answer by this rule, however long it took. EXECUTED, with a silent peer, a mount timeout of 6 s, a connect time of 3 s and lines of 4 s: five `grep` calls, each sent after the check of the one before had ended, all waited and were cut, and no mark was ever set. With the driver's own 60 s the mount was marked after the first `ls`, and the next three were answered at once. A connect time under 30 seconds is an ordinary production setting (`connect_args={"timeout": 10}`). With it, each whole-tree line over MCP pays its 9 seconds for as long as the database is down, with 180 callers waiting at the peak, and an `ls("/")` pays 10. That is the state M2 was closed to end, and "at most two timeouts after the first call over a dead mount, that mount is answered for at once" is false there. A pool's own wait does the same once a mount's timeout is above it: SQLAlchemy's is 30 s (INFERRED). A connection that is refused at once costs nothing and needs no mark. What closes it: the text below, and its test. EXECUTED with it written into the scratch copy: the first of the five lines waits and the other four are answered at once, and the saved review probe gives its saved output, so no live mount is hidden by it.

Fix text, for decision 7, after the bullet on the check, whose "If it answers in time, whatever it says, it clears any mark" becomes "If it answers in time, it clears any mark, but for the case of the next bullet":

> - **A slow failure to reach the mount is no answer.** It is a failed answer of kind `unavailable`, `backend_unavailable` or `timeout` that came more than `CHECK_WAIT` after the call was sent, for example a driver that gives up on a connect after 10 seconds. From the check, or from a `stat` of the root alone, it sets the mark, which stands for one timeout. From any other timed call it starts a check, as a late call does. In each case the caller still gets the storage's own failure, and no mark is cleared. A failure that comes sooner clears the mark as any answer does, because a call that meets it does not wait. A refusal of the caller, and an exception, are answers however long they took.

With it: the bullet "Any timed call that ends in time clears the mark, whatever it answered" gains "but for a slow failure to reach the mount". Step 4 of decision 6 becomes "If it ended, its result, or its exception, is the call's, and decision 7 says whether the mark is cleared." The words "not asked: this mount ran over its timeout on an earlier call" become "not asked: this mount did not answer an earlier call in time". The third outcome's "Only a one-row question that goes unanswered hides a mount" becomes "Only a one-row question that goes unanswered, or that fails slowly because the storage cannot be reached, hides a mount". The Terms entry of Mark gains "or could not be reached, more than a second after it was asked". In decision 2 the gate still opens on such a failure, since it carries no `timeout_ms`: the `tree` then fails in the same way, once, and is the mount's one failure. Test, in `tests/base/test_slow_mounts.py`: `test_a_mount_that_fails_slowly_is_marked_and_one_that_fails_at_once_is_not` (the `stat` of the root, and a `grep` cut by a line whose check then fails, each with `backend_unavailable` two seconds after it was sent: the next call sends nothing; the same failure at once: no mark, and the next call is sent; `permission_denied` after two seconds: no mark). In `test_an_answer_in_time_clears_the_mark`, the success, refusal and exception stand as they are.

**L5 (new, Low; the amendment made it). A listing older than a `remove_mount` starts a check on the storage that was handed back, and that check stands in for the new mount's** (decision 7, "A mark holds the storage object it was set for"). `checks` and `marks` are kept by path. EXECUTED: a `grep` began on `/m`, `/m` was removed and another storage mounted there, and the `grep` then ran over. Its check asked the old storage. While it was out, a late `grep` on the new mount started no check. An `ls` marked the new mount, and when the old check ran over it put the old storage's mark in that one's place, so the new dead mount was asked again. It heals by itself after a timeout. Fix text, in place of "A mark holds the storage object it was set for. A listing that began before a mount was replaced cannot mark the new one.":

> A mark holds the storage object it was set for. `LateCalls` is given a callable that reads the kernel's table as it is now, and it sets a mark or starts a check only while that table holds the same storage at the mount's path. So a listing that began before a mount was removed or replaced asks nothing more of the old storage, and touches no mark or check of the new one.

It is a callable and not the table, because `close()` puts a new table in its place (READ, `src/vfs/base.py:1069`). `test_a_mark_goes_with_a_new_timeout_and_with_the_mount` gains "a call that runs over after its mount was replaced starts no check". EXECUTED in the scratch copy: no check of the old storage is out.

**L6 (new, Low). `Cursor.failed` is to be a mapping, and "told" is to be read with the key** (Builds on; the last paragraph of decision 5). The second round of part 6's review, L10, makes `failed` a mapping of a mount's path to its failed answer, and its H2 adds that on a page each point at or above the key is told. This part says that `served` "adds the source of each record that carries `timeout_ms`", which fits a set alone. Fix text, in place of that sentence's end:

> so `served` puts each record that carries `timeout_ms` into `failed` under its source, as a failed answer that holds that record. Decision 9 of part 6 never recovers such an answer, since it is no `not_found`.

In Builds on, "the cursor's sets `passed` and `failed`" becomes "the cursor's set `passed` and its mapping `failed`". `test_a_mount_beneath_a_late_one_shows_only_when_it_gives_a_row` gains: "drained at `limit=1` it gives the rows of the whole listing, by the told rule of part 6, decision 9".

**Notes.** The spec lists a peer that vanishes as not run. It was run here through a proxy that went silent: the late call was cancelled, kept, and let go, and `close()` returned. That is no proof for a real network, or for psycopg. Two things the trial leaves out stay as the spec says: the guard by loop, and the sooner of two line deadlines.

Not reached: a program's run, psycopg, and the whole suite.

Disposition of round 2, on 2026-12-25: **M3** is taken in decision 7 with the fix text, and in the outcomes, Terms, decisions 2, 6 and 8, Cost, Tests and the docs; it was run again on the amended trial, over asyncpg and psycopg, in [the second review probe](../probes/part-7/what_the_second_review_found_output.md), with two additions: the three kinds are matched as they stand and not by family, and the outcome and Cost now say at most one check in each timeout, since a check that fails sooner ends sooner. **L5** is taken in decisions 6, 7 and 10 and in the test named, and was run again. **L6** is taken in Builds on, decision 5 and the test named, with one departure: part 6, amended after its own second round, holds `failed` as a list of pairs and not as a mapping, so `served` adds a pair whose answer is written in the storage's own paths; the drain at `limit=1` was run on both patches of part 6 and gave the rows of the whole listing. The other five probes were run again and gave their saved output, but for the new words of the refusal and one rounded figure; no third round is held.

## Verdict

Not yet: H1, M1 and M2. On the uncommitted draft over `0b0dbfda`, 2026-12-25.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`: Not yet: M3. H1, M1, M2 and L1 to L4 are closed, and L5 and L6 are write-ins. The fix text of M3 closes it as it stands, with its test.
