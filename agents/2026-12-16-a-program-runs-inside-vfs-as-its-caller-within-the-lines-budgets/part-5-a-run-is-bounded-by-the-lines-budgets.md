# A run is bounded by the line's budgets: work done, time, memory, output, file calls and input

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0. It is part 5 of [the plan](plan.md). It was [reviewed twice](reviews/part-5-spec-review.md) on 2026-12-22 and amended for every finding, and the review's standing verdict is "Fit to build". It was built on 2026-12-22. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output, unless another folder is named.

## The outcome wanted

Every run of a program ends within the line's budgets, each budget with its own status, and the caller is answered at the deadline, or as soon after it as the storage has settled the one verb then in flight.

```
$ python3 -c "while True: pass"
python3: the run stopped at its fuel budget of 20000000000          # 137
$ python3 -c "import time; time.sleep(60)"
python3: the run's deadline passed                                  # 124, at 30 s
$ python3 -c "import os; [os.stat('/work/a') for _ in range(20000)]"
python3: the run stopped at its verb_calls budget of 10000          # 137
$ awk 'BEGIN{while (1) print "x"}'
awk: the run stopped at its output_bytes budget of 16777216         # 137, with the first 16 MiB
```

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, not built: the package `src/vfs/programs/`; `shared_wasiverse()` in its `store.py`, the process's one `Wasiverse`, through which every call of wasiverse goes; the marker `programs(*names)`; and `files_gone(word, error)`, the answer for a program whose files have gone.
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, not built: `CallerFiles` takes `charge: Callable[[], Errno | None]` and calls it once before each verb call it makes, and never otherwise. This part gives that function.
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, not built: `CallerFiles` takes `hold_bytes: int`, the most bytes its unwritten bodies hold. This part gives the figure. The two can be written side by side.
- **Spec 5, built on `spec-5-side-specs` and not yet on `dev`**: a stored script a line starts takes the lower of each ceiling and the sooner deadline (`src/vfs/shell/host.py:542-547`), `ToolPlaces` (`src/vfs/offload.py:382`) and `LeftToolTasks` (`src/vfs/catalogue.py:285`).
- **wasiverse 0.1.0**: `run_async`, its limits, `on_output` and `Completed`.

## Terms

The plan's terms hold. This part adds five.

- **The run's budget**: `RunBudget`, the figures one run is handed.
- **The meter**: `RunMeter`, one run's live counts: its verb calls, its output, and the stop.
- **A file call**: one operation on a file or folder that a program asks the engine for. wasiverse counts them.
- **A place**: permission for one run to be alive. A file system has a fixed count of them.
- **An end**: one way a run ends, a member of `End`.

## What is so today

### vfs

- **A line's budgets are `ShellBudgets`** (`src/vfs/shell/budgets.py:63`), set by the host with `shell_budgets=`. A `cli` call may lower each but `lines` and `module_memory_bytes` (`:44`). `output_bytes` counts both streams together, and `module_memory_bytes`, 256 MiB, is the memory of the shell's own module.
- **A running line publishes its ceilings, not what it has left.** `active_line_budget()` answers `limits`, `fuel` and `deadline` (`src/vfs/shell/host.py:236-250`). The verb calls spent are the line's own count (`:937-943`).
- **One line runs one `exec` at a time, and each draws about three verb calls.** A line lowered to 10 verb calls made 3 calls of `exec`, and each was handed 10 (EXECUTED, [the line probe](probes/part-5/review_how_many_execs_one_line_makes_and_how_many_run_at_once.py), run again on this tree with the same counts).
- **A status comes from the kind of the refusal** (`src/vfs/results/execution.py:50`, `:496`): `budget_exhausted` 137, `timeout` 124, `cancelled` 130, and every kind not named, `internal` among them, 126.
- **A line's gathered input past 16 MiB answers 137** and runs nothing (`src/vfs/shell/host_components.py:55`, `:488-500`). Input handed to `exec` directly has no bound.
- **`ToolPlaces` hands places out in arrival order.** A place given back goes to the longest waiter, a newcomer never overtakes one, a deadline ends a wait, and a forked child starts with none held (`src/vfs/offload.py:389-396`, `:426`, `:536`).

### wasiverse 0.1.0

What each limit does when reached (EXECUTED, `what_each_limit_reached_looks_like`). `exit_code` is `None` wherever `stopped` is set, and what the program had printed is kept.

| Limit, and its default | When reached | What `Completed` says |
|---|---|---|
| `max_fuel`, none | the program stops | `stopped` "out of fuel" |
| `timeout_s`, 60 s | the program stops, unless it is waiting on a file | `stopped` "timeout", `fuel_used` `None` |
| `max_memory_bytes`, 1 GiB, at most 4 GiB | the program's request for memory fails, and it decides | its own status and words, such as `perl` 12 and Python's `MemoryError` 1; or `stopped` "memory limit exceeded" where it could not go on, as `jq` could not |
| `max_output_bytes`, 16 MiB, for each stream | the rest of that stream is dropped, and the program runs on | `truncated` names the stream; the status is the program's |
| `max_file_calls`, 10,000 | the program stops | `stopped` "out of file calls" |
| `max_open_files`, 1,024 | the next open fails with "No file descriptors available" | the program's own status |
| standard input, no limit | 64 MiB was taken whole | nothing |

- **`timeout_s` alone does not end a run that waits in a file call.** `timeout_s=1` over a read of 3 s ended at 3.00 s (EXECUTED, `what_the_release_checks_and_where_a_run_waits`).
- **A deadline around the awaited call does, and leaves nothing running.** Cancelled at 0.5 s in a file call, in a tight loop and in endless output, the run's task ended within 1 ms each time. The provider's waiting call was cancelled and no other call followed, and the next run started on the same single worker (EXECUTED, `what_a_deadline_around_a_run_leaves_behind`).
- **A start cannot be cut short.** A cancelled call waits for the start in progress (READ, wasiverse `python/wasiverse/_run.py:293-301`). With an empty compiled cache the task of a first JavaScript run ended 2.1 s after its caller was answered, and 3.1 s on another reading. The compiled program was kept: the next run took 0.02 s (EXECUTED).
- **No file call is made before the start is over.** wasiverse calls the provider only once its start of the run has returned: 0 file calls came sooner over 5 runs (EXECUTED, `when_a_stopped_runs_write_lands`; READ, `python/wasiverse/_run.py:295-303`).
- **Programs read a large file in pieces of different sizes.** For each MiB, `awk` and `sed` make 1,024 reads of 1 KiB, and Python, Perl, `md5sum` and `node`'s `readFileSync` 16 of 64 KiB. Opening and closing it add 2 to 5 calls (EXECUTED, `how_many_file_calls_a_large_read_takes`). Part 3 measured the same, and 256 for a module `node` imports.
- **A recursion without end is stopped in three programs and reported by two.** `awk`, `jq` and `perl` stopped with "out of bounds memory access"; `node` and Python printed their own error and exited 1 (EXECUTED, `what_a_recursion_without_end_answers`).
- **There is no fixed number of runs.** 20 at once all ran (EXECUTED). `PoolExhausted` arises only with `pooling=True` (READ, wasiverse `docs/production.md:220`), which vfs does not ask for.
- **`on_output` is called on the caller's loop, inside the run's task** (READ, `python/wasiverse/_drive.py:66`, `:336-337`). It receives each piece up to a stream's limit, and a piece marked `truncated` where the limit is passed, which holds the last bytes that fit or none (EXECUTED).
- **`timeout_s=0` and `max_memory_bytes=0` raise `ValueError`, and so does a count past 2**64 - 1** (EXECUTED).
- **Python's image is what needs memory.** A small run held 1.2 MiB in `awk`, 1.6 in `jq`, 9 in `js`, 14 in `perl` and 40 in `python` with no image, and each ran at a limit just over its peak. 10 MB of rows held whole took `awk` 18 MiB and `jq` 49 (EXECUTED, `how_little_memory_each_program_runs_in`). From the every-package image `print(1)` holds 237 MiB. Reading 100,000 rows of CSV failed at 256 MiB, and 300,000 ran at 512 MiB with a peak of 284 (EXECUTED, `what_a_fork_of_the_python_image_costs`).
- **A fork holds its image twice in the host.** `max_memory_bytes` and `peak_memory_bytes` count the program's memory alone, and wasiverse keeps a second copy of the image until the run ends. One idle fork added 475 MiB to the process and two added 483 each; one that held 250 MiB more added 725. A run with no image added 15 MiB, and `awk` under 1 (EXECUTED, `what_a_live_run_holds_of_the_hosts_memory`). So a fork at the 512 MiB limit holds about 750 MiB of the host.

## The problem

A program is code a caller wrote, and nothing in it stops itself. wasiverse's time limit waits for a file call, its output limit drops bytes and runs on, and it bounds no input and no count of runs. The line's budgets are the host's statement of what a caller may spend, and a program must not be a way round them. At the reference deployment a run is one verb call in a hundred and can hold three quarters of a gigabyte of the host, so a burst of runs with no count is the process's memory.

## Decisions

### The module and the figures

1. **`src/vfs/programs/limits.py` holds every figure and every end of a run**: `RunBudget`, `budget_for`, `RunMeter`, `End`, `EndAnswer`, `ENDS`, `RunEnd`, `RunRefused`, `Ended`, `answer_of`, `within`, `stdin_refusal`, `FILE_CALLS_PER_VERB_CALL`, `OPEN_FILES` and `TRAP_STATUS`. Reason: a reader finds them in one place, and part 6 makes its one call through them. In `LAYERS` of `tests/lint/test_code_shape.py`, `vfs.programs.limits` has a rung of its own, above `vfs.catalogue` and below `vfs.base`, while the package's other modules keep part 2's. The module reads `RouterLines`, `ToolPlaces` and `LeftToolTasks`, which stand on higher rungs than the package's, and an import for typing alone counts too.
2. **`shell_budgets` gains two names that only a host sets: `program_memory_bytes` and `program_runs`.** They are fields of `ShellBudgets` and members of `HOST_BUDGETS`, beside `lines`. They are not in `LIMITS`, so the shell's machine is never handed them, and not in `LOWERABLE`, so a `cli` call that names one is refused `vfs.invalid`, as one that names `lines` is. Reason: the budgets are the host's one statement of what a caller may spend, and a second keyword would split it.

    | Name | Default | Allowed |
    |---|---|---|
    | `program_memory_bytes` | `PROGRAM_MEMORY_BYTES`, 512 MiB | 1 to 4 GiB; 0 or more than 4 GiB raises `ValueError` when the file system is made |
    | `program_runs` | `PROGRAM_RUNS`, 4 | a count from 1 |

    4 GiB is the most a 32-bit WebAssembly memory holds, and wasiverse refuses more (EXECUTED).
3. **`budget_for(lines: RouterLines) -> RunBudget` draws the figures**, from the file system's budgets, each lowered by the running line's ceiling where `active_line_budget()` answers one. `RunBudget` is a frozen dataclass with `slots=True`.

    | Field | Drawn from | Default | Handed to wasiverse as |
    |---|---|---|---|
    | `fuel` | `fuel` | 20,000,000,000 | `max_fuel` |
    | `deadline` | now plus `deadline_ms`, or the line's deadline if sooner | 30 s | `timeout_s`, the seconds left once a place is had |
    | `program_memory_bytes` | `program_memory_bytes`, the file system's alone | 512 MiB | `max_memory_bytes` |
    | `output_bytes` | `output_bytes` | 16 MiB | `max_output_bytes` |
    | `verb_calls` | `verb_calls` | 10,000 | nothing: the meter counts them |
    | `file_calls` | 2,048 × `verb_calls`, or × 1 where that is 0, at most 2**64 - 1 | 20,480,000 | `max_file_calls` |
    | `open_files` | `OPEN_FILES` | 1,024 | `max_open_files` |
    | `hold_bytes` | `memory_bytes` | 64 MiB | nothing: `CallerFiles` takes it |

    `RunBudget.keywords(meter: RunMeter, timeout_s: float) -> dict[str, Any]` answers the six keywords of the table and `on_output=meter.on_output`. Every limit is named, so that no default of wasiverse's decides one: its 60 s would cut a host's longer deadline.
4. **A run inside a line is handed the line's ceilings afresh; only time is handed as what is left.** Every count is the line's ceiling and not its remainder, and the `exec` that starts the run draws its few verb calls from the line's own count. The deadline is an instant, so a run ends no later than its line. Reason: a stored script a line starts is treated so today (`host.py:542-547`), and a program and a script in one line must meet one rule. The price is stated under Security, and choice 1 gives the other side.

### Each figure

5. **`fuel` is the line's.** It is a count of instructions, so a loop ends by its own work and not by the machine's speed. It is not exact between two runs of one Python program, so a test pins the end and never the figure. The default is over four imports of pandas with no image, and thousands of starts from the image (3.5 million each, EXECUTED).
6. **A program's memory is `program_memory_bytes`, 512 MiB, and the shell's `module_memory_bytes` stays the shell's alone.** Reason: a fork of Python's image takes 237 MiB before its first line, so the shell's 256 MiB left 19 and failed on 100,000 rows of CSV, while raising the shell's figure would give every line memory it does not need. Memory is taken only as a program asks for it, so the others cost no more than they use.
7. **A program that handles its own failed allocation answers its own status and words.** Only `stopped` "memory limit exceeded" answers 137. Reason: a process whose allocation fails is told so and decides, and vfs cannot tell a `MemoryError` from another failure by the status.
8. **A run's verb calls are its own count, and the call past it ends the run.** `RunMeter.charge() -> Errno | None` answers `None` and adds one while there is room. The call past the budget settles the stop, then answers `Errno.EDQUOT`, so no verb is made. Once a stop is settled every later charge answers `EDQUOT`. The run then ends 137, even if the program saw the errno and exited 0 (EXECUTED, `one_task_and_one_place_bound_a_run`). Reason: a line ends the same way, "the call past it is never made" (`budgets.py:22`), and `EDQUOT` names a spent allowance where `EIO` would name a fault.
9. **wasiverse's count of file calls is 2,048 times the verb calls.** It counts every call a program makes to its files, answered from memory or not. A verb call fetches a window of 1 MiB (part 3), which Python reads in 16 calls and `awk` and `sed` in 1,024 of 1 KiB, the smallest read any of them asks for a large file (EXECUTED, `how_many_file_calls_a_large_read_takes`). So a program that reads in order meets the verb count first, at a lowered line too. That is twice the 1,024, because an open and the read of its first window are one verb call (part 3), so the 1,024 alone leave no room for the calls that open, end and close a file: `awk` read 3 MiB in 3 verb calls and 3,076 file calls (EXECUTED, `a_read_provider_over_vfs_verbs_run_by_real_programs`). At 16 times, `sed` ended "out of file calls" after 156 MiB of a file, and under a line lowered to 10 verb calls `awk` and `sed` ended after 0.16 MiB, inside their first window (EXECUTED). The file-call count is there for the program whose calls make no verb, such as one that writes a body a byte at a time, and `fuel` and the deadline usually end that one sooner. Choice 2 gives the other side.
10. **The meter stops the run once the two streams together pass `output_bytes`.** `on_output` appends to one `bytearray` a stream, cuts the piece that crosses to the room left, and settles the stop. A piece marked `truncated` settles it too. After a stop it keeps nothing. It never raises, since a raise ends wasiverse's delivery. Exactly the budget is no stop (EXECUTED). Reason: a line counts both streams together and ends there, and wasiverse alone runs on: endless output ran to its time limit (EXECUTED).
11. **`OPEN_FILES` is 1,024 and is no end.** The next open fails and the program goes on. It is wasiverse's default, and no line budget is its counterpart, so no host sets it.
12. **`hold_bytes` is the line's `memory_bytes`, and a write past it answers `EFBIG`.** The run goes on. Reason: `memory_bytes` is what the host holds for a line. A host that wants larger files from programs raises it. wasiverse's own `max_staged_bytes` is not handed, since it bounds other kinds of provider.
13. **Standard input is handed whole as `stdin=`, at most `DEFAULT_STDIN_BYTES`, 16 MiB.** A line's bound stands as built. For input handed to `exec` directly, `stdin_refusal(path: Path, stdin: bytes | None) -> ResultError | None` answers `vfs.budget_exhausted` at the path with "standard input exceeded 16777216 bytes", and part 6 asks it before anything else of the run is made. `None` is empty input. Reason: ruled on 2026-12-16, input is gathered whole up to a bound, and one figure serves a script, a tool and a program.

### Runs alive at once

14. **A file system runs at most `program_runs` programs at once, 4 by default, and the reason is the host's memory.** The figure is sized from what a run holds of the host and not from its limit: four Python forks at 512 MiB hold about 3 GiB, and four idle ones 1.9, where eight would hold 6 and 3.8. The deployment has 0.4 runs alive at peak (Cost), so four leave room for a burst. It does not follow the cores, because a run that waits on a file holds memory and no worker. It is a budget and not a constant, because how much memory a host has is the host's fact: one with more memory, or with no Python, raises it. wasiverse sets no count of its own, and tells its caller to put one in front (READ, `docs/production.md:224`).
15. **The places are a `ToolPlaces(program_runs)`, made at first use by the `RouterLines` that holds the budgets, as `run_places`.** No new class is made. Its arrival order, its deadline and its reset in a forked child are what this part needs. It gains one method, `release_when_done` (decision 18). A run holds a place of its own beside whatever turn or place its line or tool holds: a line's turn bounds waiting, a run's place bounds memory. A line that waits for a place keeps its turn, as one that waits for a slow tool does (`src/vfs/shell/host.py:636-645`); Cost states what that does to other lines.
    **Amended on 2026-12-23: each place has a thread beside it.** The runs of every file system in a process were stepped on wasiverse's one pool, `min(8, cores)` wide. Runs that compute filled it, and a run that had called a verb and reached its deadline was then waited for behind a step that was only queued: on four cores, with four runs spinning, one with a deadline of 1.0 s was answered after 6.31 s, and after 0.61 s on threads of its own (EXECUTED on wasiverse 0.1.1, [`when_a_run_is_answered_while_other_runs_compute`](probes/release-0.1.1/when_a_run_is_answered_while_other_runs_compute.txt)). `ProgramThreads(program_runs)` in `src/vfs/offload.py`, held by `RouterLines` as `run_threads`, is handed to wasiverse as `executor=`. Its threads are made at the first run, and ended at the file system's close once no run is under way. So decision 14's "holds memory and no worker" is true of memory alone: a run has a thread, which costs nothing while the run waits.
16. **A run waits for its place within its deadline.** The deadline is made when `budget_for` is called, so the wait spends it. The seconds left are read once, after the place is had. At 0 nothing starts, the place is given back and the answer is 124, as it is for a run that gets no place in time. Otherwise that same figure is `timeout_s`. Reason: read twice, the second reading could be 0, for which wasiverse raises `ValueError`, and a passed deadline would answer 126.

### Running a bounded program

17. **`within` is the one function that runs a bounded program, and part 6 and part 12 call it.**

    ```python
    async def within(
        start: Callable[[dict[str, Any]], Coroutine[Any, Any, Completed]],
        budget: RunBudget,
        meter: RunMeter,
        *,
        places: ToolPlaces,
        left: LeftToolTasks,
        word: str,
    ) -> RunEnd: ...
    ```

    It takes the place, calls `start(budget.keywords(meter, seconds_left))` and answers how the run ended. `start` is the caller's one call of wasiverse, through `shared_wasiverse()`, with those keywords and its own. Whatever else a run must wait for, such as Python's image, is awaited inside `start`, so the deadline bounds it, and the run holds its place meanwhile. `start` charges the meter for nothing of its own: only the run's file calls do, since decision 20 reads the count. Everything runs on the file system's own loop, with no thread of vfs's.
18. **The run is one task, and its place is given back once, as that task ends.** `ToolPlaces` gains `release_when_done(task: asyncio.Task[Any]) -> None`, which `within` calls as the task is made. It keeps the task in a set and adds a done callback that takes the task out of the set and gives the place back. That callback runs for an end, an error, a cancel, and a cancel before the first step, where a `finally` inside the coroutine would never run (EXECUTED: 20 tasks, no body entered, 20 callbacks). So a place is held until the run has let go of its memory, not only until its caller is answered. `start` is called inside the task, so one that raises as it is called ends as any other run does, and the same callback gives the place back.

    A loop closed with the task unfinished runs no callback, and the place would be held for ever (EXECUTED, `a_place_held_on_a_closed_loop_is_given_back`: the next run answered that it had not started). So `_reclaim_stranded`, which each acquire and each release already calls to take back a place handed to a waiter of a closed loop (`src/vfs/offload.py:526`), also takes out of the set each task whose loop is closed and gives its place back. A place is given back only by whoever took its task out of the set, so once. With it the next run on a new loop ran (EXECUTED). A forked child starts with the set empty. Reason: `ToolPlaces` promises use from one event loop after another, `asyncio.run` and `vfs.sync` end their tasks before they close a loop, and a loop closed by hand does not.
19. **`within` waits for the first of three: the task, the meter's stop and the deadline.** The meter's `stopped` is an `asyncio.Future[End]` of the running loop, and the first stop wins.

    - A stop is settled: the task is cancelled if it is not done, and the stop is the end, whether or not the run also ended.
    - The task ended: the end is read from `Completed.stopped`, or from the exception.
    - The deadline passed: it is settled on the meter as a stop is, the task is cancelled, and the end is `deadline`, whether or not the run also ended while it was waited for. So a charge after the deadline is refused too, and no output is kept.
    - The caller of `within` was cancelled: the meter is stopped, so a run whose cancel a host's own code swallows calls no verb more, the task is cancelled, and the cancel is raised again.

    Reason: a run the meter stopped must never answer its program's own 0.
20. **A cancelled run that has made a verb call is awaited until its task ends; one that has made none is not.** The meter's count of verb calls says which. After the first charge the program's start is over, so what is left is the verb in flight, and the answer waits for its storage to settle it, as a line's does (`src/vfs/shell/host.py:855-860`). A cancel that arrives during this wait is kept and raised once the task has ended. Before the first charge no verb was sent and nothing can land, so the task is handed to the file system's `LeftToolTasks`, which holds it, reads its error and cancels it on close. This holds for every cancel of decision 19: a stop, the deadline and a cancel of the caller. An awaited task's own error is read and dropped, since the stop is the end.

    Reason: a change must never land after the `exec` that made it has answered, and a caller must not wait seconds past its deadline for a compile. With a commit in flight on SQLite, a run that was not awaited was answered while its file did not exist, and the file was there 1.5 s later. One that was awaited was answered 0.6 s later with the file there, a second cancel included (EXECUTED, `when_a_stopped_runs_write_lands`).
21. **A verb in flight at a stop is cancelled, never shielded.** It settles as its storage settles a cancel: a change lands whole or not at all (`src/vfs/storage/backends/database/attempts.py:20-27`). A program makes one file call at a time, so at most one verb is cut, and no other follows. Files closed before the stop stay written, and a body not yet written is dropped (part 4). Reason: one rule for a cancelled verb, whoever sent it.
22. **`timeout_s` is handed the seconds left as well.** Either limit answers 124. Reason: wasiverse's stops a tight loop on its own clock even while vfs's loop is busy, and vfs's stops a run that waits. The figure is drawn before `start` waits for anything, so after a long wait for Python's image vfs's deadline comes first.

### How a run ends

23. **One table, `ENDS: Mapping[End, EndAnswer]`, gives each end its kind, status, budget name and words.** `within` returns `RunEnd`: `end`, `completed`, `failure`, `stdout` and `stderr`. `answer_of(ended: RunEnd, word: str, budget: RunBudget) -> Ended` answers what part 6 shows: `kind`, `status`, `data`, which is `{"budget": name, "limit": N}` for a budget's end and `None` otherwise; `error`, the `ResultError` a refused run carried and `None` for every other end; and `line`, `"<word>: <words>\n"`, put after what the program wrote to standard error.

    | `End` | Known by | Kind | Status | Words |
    |---|---|---|---|---|
    | `exited` | `stopped` is `None` | none | the program's | none |
    | `fuel` | "out of fuel" | `budget_exhausted` | 137 | the run stopped at its fuel budget of N |
    | `memory` | "memory limit exceeded" | `budget_exhausted` | 137 | the run stopped at its program_memory_bytes budget of N |
    | `file_calls` | "out of file calls" | `budget_exhausted` | 137 | the run stopped at its file_calls budget of N |
    | `verb_calls` | the meter | `budget_exhausted` | 137 | the run stopped at its verb_calls budget of N |
    | `output_bytes` | the meter | `budget_exhausted` | 137 | the run stopped at its output_bytes budget of N |
    | `deadline` | the deadline, or "timeout" | `timeout` | 124 | the run's deadline passed |
    | `not_started` | no place in time | `timeout` | 124 | the run's deadline passed before it started |
    | `files_gone` | `NotDownloaded` raised | part 2's | 126 | part 2's |
    | `refused` | `RunRefused` raised | the carried error's | the carried error's | the carried error's message |
    | `failed` | any other exception, or "cancelled" where `within` cancelled nothing | `internal` | 126 | the run failed inside vfs; the host's log holds the cause |
    | `trapped` | "uncaught exception", or a trap's own text | none | 134 | the program trapped: the string |

    A cancel of the task that `within` did not ask for is `failed` too. Reason: 137, 124 and 126 are read from the kind, as every refusal's status is, and a line names its spent budget and its size in the same form.
24. **The streams are `Completed`'s where the run ended with no stop, and the meter's otherwise.** `Completed` is never built for a cancelled run, and what it printed is still the caller's. A run stopped by fuel gave both the same bytes (EXECUTED). The meter's are read after the wait of decision 20.
25. **A run that `start` refuses answers in the refusal's own words.** `RunRefused(error: ResultError)` is an exception of `limits.py`, raised inside `start` when something known only there forbids the run. Its end is `refused`: `answer_of` takes the kind, the status that kind has, and the data from the error, hands the error itself on as `Ended.error`, and logs nothing, since whoever raises it has logged what the host needs. The place is given back as for any end. Part 9 raises it twice: for an image larger than `program_memory_bytes`, `vfs.budget_exhausted`, 137, asked at the run because the size is known only once the image is loaded; and for an image that could not be made, `vfs.unavailable`, 126. Reason: any other exception raised in `start` is `failed`, which says that vfs broke.
26. **No other exception's text reaches the caller.** For the end `failed` the host's log keeps it, one `ERROR` on the module's own logger, `vfs.programs.limits`, with the word and the type. `NotDownloaded` is not logged here, since part 2's `files_gone`, which part 6 calls for that end, writes its one line. Until it is called, `answer_of` answers the kind, 126 and words that name no folder. Reason: wasiverse's messages can name the host's folders.
27. **A trap is the program's own failure: 134, with `success` true.** An example is "out of bounds memory access", which a recursion without end gave in `awk`, `jq` and `perl` (EXECUTED, `what_a_recursion_without_end_answers`). 134 is new to vfs. It is a shell's 128 plus the number of `SIGABRT`, which is what a crashed process answers. Choice 3 gives the other side.
28. **A cancel of the `exec` itself is raised, not tabled**, after the wait of decision 20. The caller's machinery answers it 130, as it does for any verb.

## Cost

The multiplier is the verb call. The plan's *assumptions* hold: 1,500 runs a day, 0.2 a second at peak, 50 file calls a run. This part adds one *assumption*: a run lasts 2 s on the mean.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Places in use | per run | 0.2 a second × 2 s | 0.4 at peak, against 4 |
| A run's memory in the host, at worst | per place | 512 MiB at the limit; the second copy of Python's image, 237 MiB more, went with wasiverse 0.1.1 | 512 MiB; 2 GiB at 4 places, 0.9 GiB for four idle forks |
| Python's image itself | per process | loaded once (part 9) | 237 MiB |
| What vfs holds beside it, at worst | per place | 4 × 64 MiB at the commit of a text body (part 4), about 5 MiB of windows and handles (part 3), 2 × 16 MiB of output, and the input | about 330 MiB, a sum of ceilings; with the two rows above, about 3.5 GiB in all at 4 places |
| Input | per run | 16 MiB of input raised the process's peak by 64 MiB, the program's own memory included (EXECUTED) | 16 MiB |
| A charge | per verb call of a run | one comparison and one addition | 75,000 a day |
| `on_output` | per piece the program prints | one append | at most `output_bytes` pieces |
| Verb calls of one line's runs | per line | about V/3 runs × V | about V²/3, and the line's deadline |
| After a stop | per run stopped | the statement in flight, waited for, or the start in progress, not waited for | the storage's settle; a compile, 2 to 3 s for JavaScript with an empty cache |

- **The product is a file system's.** Two in one process, or two processes on one machine, each hold their own.
- **What waits on a run.** No lock and no transaction is held across one, and a verb called directly never waits. A line that types a program waits for a place and keeps its line turn meanwhile, as it does behind a slow tool. So where every place is held, enough lines that type programs hold every turn, and any other line then waits, up to its deadline. At 0.4 places in use this is rare; a host whose programs run long raises `program_runs`, and `lines` with it. Part 8's `sed` adds up to 13 runs a second of a few milliseconds each, 0.03 of a place.
- **A run that waits for Python's image holds its place.** The wait is inside `start`, so that one function bounds a run and its wait. Until a process has loaded its image, four Python runs hold every place and a `jq` behind them waits too: about 1.5 s where the host saved the image to a file, and 8 to 13 s where it did not (part 9), once a process. Both are inside a line's 30 s. A waiting run holds none of a program's memory.
- **No designed cap.** Each figure bounds one run or one file system, and a host raises it.

## Security

- **A program cannot raise a figure.** vfs draws each before the run, and a `cli` call only lowers.
- **What a lowered line does not bound.** Each run is handed the line's ceilings afresh. A line lowered to V verb calls makes about V/3 runs, so they may make about V²/3 between them: 30 at V = 10. `fuel` and `output_bytes` multiply the same way. The line's deadline bounds the whole, at one run at a time.
- **What one caller can do to others**: hold every place for one deadline by starting runs at once. Others wait in arrival order, a one-line `awk` behind four Python runs among them, and answer 124 at their own deadlines; the lines among them hold their turns meanwhile. No bound per caller exists in vfs, and this part adds none.

## Tests

Each is written and seen failing before its code. Each asserts counts and states, never times. A test of the deadline uses a run that ends only when it is cancelled, so no timing decides it. The doubles' deadline always answers that a moment is left, so a slow machine never leaves a run unstarted.

`tests/programs/test_limits.py`, with no program's files, over doubles of `start`:

- Figures: `test_a_runs_budget_is_the_file_systems_line_budgets`; `test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline`; `test_a_programs_memory_is_never_the_shells_module_memory`; `test_file_calls_never_pass_the_largest_count`; `test_the_keywords_name_every_limit_and_the_meters_on_output`; `test_input_past_the_bound_is_refused_and_exactly_the_bound_is_not`.
- The meter: `test_the_charge_past_the_budget_answers_edquot_and_settles_the_stop`, with the stop settled before the errno is returned; `test_output_past_the_budget_across_both_streams_stops_the_run_and_keeps_the_head`; `test_exactly_the_output_budget_is_no_stop`; `test_a_truncated_piece_stops_the_run`.
- `within`: `test_a_run_that_finishes_answers_its_completed`; `test_the_deadline_answers_while_the_cancelled_run_is_still_settling`, where the run has made no charge and waits on an event the test sets after the answer; `test_a_verb_in_flight_at_a_stop_settles_before_the_answer`, once for each of the deadline, a meter's stop and a cancel of the caller, where the double makes one charge and then holds an event, and `within` is not done until it is set; `test_a_second_cancel_during_the_wait_is_raised_once_the_run_has_ended`; `test_a_run_that_exits_0_behind_a_stop_answers_the_stop`; `test_a_run_that_raises_shows_no_text_and_logs_its_type`, for `NotDownloaded` and for a `TypeError` that names a host path; `test_a_refusal_raised_in_start_answers_its_own_kind_and_words`, for `vfs.budget_exhausted` with its data, 137, and `vfs.unavailable`, 126, with nothing logged; `test_a_run_cancelled_by_no_one_here_is_a_failure`; `test_a_cancel_of_the_caller_cancels_the_run`; `test_a_left_run_is_cancelled_when_the_file_system_closes`.
- Places: `test_a_place_is_held_until_the_run_has_settled`; `test_a_run_cancelled_before_its_first_step_gives_its_place_back_once`; `test_a_start_that_raises_gives_its_place_back`; `test_a_run_with_no_place_in_time_starts_nothing_and_answers_124`; `test_a_place_had_with_no_time_left_starts_nothing_and_is_given_back`; `test_runs_are_served_in_arrival_order`.
- The table: `test_every_end_has_a_row_and_its_status_is_the_kinds`; `test_every_stop_word_of_wasiverse_has_an_end`, over its six fixed words and a trap's text; `test_the_answer_names_the_budget_and_its_size`.

`tests/programs/test_limit_runs.py`, through `shared_wasiverse().run_async` and `within`:

- `test_awk_meets_each_limit_as_the_table_says`, marked `programs("awk")`: fuel, the deadline in a loop and in a file call, output forever, and verb calls; each end, its status and what was printed before it.
- `test_a_verb_in_flight_at_the_deadline_is_cancelled_and_no_other_starts`, marked `programs("awk")`: `CallerFiles` over a file system in memory whose policy holds the second read; one row a verb started, the held one cancelled.
- `test_awk_reads_past_a_window_under_a_lowered_verb_budget`, marked `programs("awk")`: `verb_calls` 3 over a file of 3 MiB, exit 0.
- `test_awk_that_recurses_without_end_answers_134`, marked `programs("awk")`, over `function f(n){return f(n+1)+1} BEGIN{f(1)}`.
- `test_jq_past_its_memory_answers_137_and_perl_its_own_status`, marked `programs("jq", "perl")`.
- `test_pandas_reads_a_csv_within_the_default_budget`, marked `programs("python")` and `slow`, with no image. Part 9 repeats it from the image.

`tests/test_offload.py`: `test_a_place_held_on_a_closed_loop_is_given_back_at_the_next_acquire`, over a task left unfinished on a loop closed by hand; `test_a_place_given_back_as_its_task_ends_is_given_back_once`, where the callback and the sweep both meet one task; `test_a_forked_child_holds_no_task_of_its_parents`.

`tests/shell/test_budgets.py`: `test_the_program_budgets_are_the_hosts_alone`; `test_a_program_memory_of_nothing_or_past_4_gib_is_refused_at_construction`; `test_a_program_runs_of_nothing_is_refused_at_construction`; `test_the_shells_machine_is_handed_no_program_budget`. `tests/shell/test_lines.py:273` gains the two names.

## Scope

In: `src/vfs/programs/limits.py`; `ToolPlaces.release_when_done`, its sweep and the docstring in `src/vfs/offload.py`; the rung of `vfs.programs.limits` in `tests/lint/test_code_shape.py`; `src/vfs/shell/budgets.py` (the two names, their defaults and checks, `RouterLines.run_places`); the re-exports of `src/vfs/shell/host.py`; the sentence on `shell_budgets` in the docstring of `src/vfs/base.py`; the test files named; the changes below to `documentation/reference/shell.md` and to the docstrings.

Out:

- Part 6: the one call of `shared_wasiverse().run_async`; `stdin_refusal` first, then `budget_for(lines)`, `RunMeter(budget)`, `CallerFiles(..., charge=meter.charge, hold_bytes=budget.hold_bytes)` and `within`; turning `Ended` into a `Run`, with `Ended.error` as the error where there is one; `files_gone`'s one call; its `words.py`, on a rung above this module's.
- Part 9: the two checks that raise `RunRefused`, and the wait for the image inside `start`.
- Part 12: its call of `run_wasm_async` through `within`, and the bounds on a module's size and compile.
- Part 13: the door's two figures, `max_tool_requests` and `max_tool_request_bytes`, and how a program that starts a run is kept from waiting on its own place.
- Part 14: an end for a run that a policy asks about, with its row in `ENDS`.
- A bound on places for each caller: [the spec of 2026-12-09](../2026-12-09-the-lines-of-one-router-are-bounded-per-caller-and-a-library-programs-own-loop-draws-on-a-budget/spec.md).

## What the docs must say

- The table of budgets in `documentation/reference/shell.md` gains "Memory of a program a line or an `exec` runs (`program_memory_bytes`, set by its host only)", 512 MiB, and "Programs one file system runs at once (`program_runs`, set by its host only)", 4.
- The docstring of the file system says that `shell_budgets` also bounds each program, that a run inside a line is handed the line's ceilings afresh, and that the memory to plan for is `program_runs` times the sum of `program_memory_bytes` and, for Python, the size of its image.
- `shell.md:427` says that `lines` is the one budget the host's alone and that a `cli` call may lower any but the module's memory; both name the two new budgets. `:431` says that a line waiting for a program's place holds its turn, as for a slow tool. The docstrings of `HOST_BUDGETS`, `LOWERABLE` and `RouterLines` name them, and that of `ToolPlaces` says it also counts a file system's runs of programs, which hold no thread of vfs's.

## Earlier decisions this reverses

All are of this part's text of 2026-12-16: a program's memory taken from the shell's `module_memory_bytes`; one count of runs for the process, `min(cores, 16)`, that no host could set; a class of its own for places, which `ToolPlaces` as built replaces; a stop, a claim and a cancel carried between two threads' loops; and an end for `PoolExhausted`, which cannot arise. Of the text of 2026-12-22 before its review: a stopped run never awaited, and 16 file calls for each verb call.

## Not checked

- The probes of `within` used path providers, one over SQLite in a file. Part 3's provider and a statement in flight on Postgres at a cancel were not run.
- The least memory of `sqlite3`, `rg` and `sed`.
- The mean length of a run and the share of verb calls that are runs are *assumptions*.
- macOS and Windows.
- The figures of memory and time are 0.1.0's. The plan's first ask of wasiverse would remove a fork's second copy and most of its first, so both defaults are measured again on the release that holds it.
- Four forks alive at once: the figure is four times one and two, which were measured.

## Choices to confirm

1. **What a run inside a line spends.** The side taken: the line's ceilings afresh, as a nested script does (decision 4). The other side takes every count from what the line has left, for programs and scripts alike, so a lowered line bounds all it starts. It needs the line's spent counts published while it runs, and it reverses spec 5's rule for scripts. It can be added later.
2. **What wasiverse's count of file calls is handed.** The side taken: 2,048 times the verb calls (decision 9). The other side hands the verb count itself, one figure fewer, and ends long reads early under a name no host sets.
3. **What a trap that is no limit answers.** The side taken: the program's failure, 134 (decision 27). The other side answers `vfs.internal`, which says that vfs failed.

## One line

A run is one task on the file system's loop, handed the line's ceilings afresh and what is left of its time, with 512 MiB of memory and one of 4 places; it is cancelled at its deadline, its last verb call or its last byte of output, answered once the verb in flight has settled, and one table gives each end its status and words.

## Built

Built on 2026-12-22. Departures: the deadline is settled on the meter as a stop is, so no verb is charged and no output is kept once it has passed (decision 19). `test_no_verb_is_charged_after_any_stop` holds the rule for every stop.

`start` is called inside the run's task, so one that raises needs no path of its own (decision 18).

`NotDownloaded` is logged by `files_gone` alone, and `test_a_run_that_raises_shows_no_text_and_logs_its_type` holds that this module adds no second line for it (decision 26).

`RunEnd.failure` of a run cancelled by nothing here is the `CancelledError` (decision 23).

wasiverse keeps the low 8 bits of a program's status (READ, `crates/wasiverse-core/src/session.rs:858`), so it is always one a `Run` takes: `awk` told to exit 300 answered 44.

Closed after [the code review](code-reviews/part-5-code-review.md): a cancel of the caller settles the meter as a stop does (decision 19). Before, a run whose cancel a policy or a storage of the host's swallowed went on calling verbs. `test_a_cancelled_run_that_goes_on_is_charged_for_no_more` holds it.

`ToolPlaces.acquire` waits with `asyncio.wait` and not `asyncio.wait_for`, which on Python 3.11 drops a cancel that lands as the place is handed over (decision 16). It holds for tools as for runs. `test_a_cancel_that_lands_as_a_place_is_handed_over_is_raised` holds it.

A budget of 0 verb calls hands 2,048 file calls and not 0, so the run ends at its first verb call under the name a host set, `verb_calls` (decision 9). `test_a_run_of_no_verb_calls_may_still_ask_for_a_file` holds it.
