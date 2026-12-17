# A run is bounded by the line's budgets: work done, time, memory, output, file calls, and 16 MiB of standard input

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-5-spec-review.md)) and amended on 2026-12-17 to answer each reading, the second reading's fix text written in as given; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `21235f52`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 5 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs". It is written from the budgets of [the generic host](../2026-11-25-a-generic-wasm-host-runs-stored-programs-with-the-callers-verbs/spec.md), read as evidence of intent, from decisions 20 and 24 of [spec 5's part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), and from wasiverse as built. A line marked READ was read in the named file. A line marked EXECUTED was run by a probe under [probes/part-5/](probes/part-5/), each beside its output: [what each wasiverse limit does when reached](probes/part-5/part_5_what_each_wasiverse_limit_does_when_reached.py) (the limits probe), [how much memory and fuel Python with pandas needs](probes/part-5/part_5_how_much_memory_and_fuel_python_with_pandas_needs.py) (the memory probe), [an outer deadline cancels a run on another thread's loop](probes/part-5/part_5_an_outer_deadline_cancels_a_run_on_another_threads_loop.py) (the deadline probe), [what a line hands an exec of its budgets and deadline](probes/part-5/part_5_what_a_line_hands_an_exec_of_its_budgets_and_deadline.py) (the line probe), [a stop set on either thread wakes the outer deadline](probes/part-5/part_5_a_stop_set_on_either_thread_wakes_the_outer_deadline.py) (the stop probe), or by one of the review's three probes, named there.

## The outcome wanted

Every run of a program ends by the line's budgets, each with its own status, and the caller is answered at the deadline whatever the program is doing.

```
$ python3 -c "while True: pass"
python3: the run stopped at its fuel budget of 20000000000       # 137
$ python3 -c "import time; time.sleep(60)"
python3: the run's deadline passed                                 # 124, answered at 30 s
$ python3 -c "import os; [os.stat('/work/a') for _ in range(20000)]"
python3: the run stopped at its verb_calls budget of 10000         # 137
$ head -c 20000000 /work/big.bin | jq .                           # 137, nothing ran: input past 16 MiB
```

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: the package `src/vfs/programs/`, the marker `programs(*names)`, the tiers of its decision 27, and decision 21 (each run runs in a loop of its own thread of the `vfs-programs` pool, whose width this part gives).
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: `charge: Callable[[], Errno | None]` (decision 2), the two counts (decision 7), the window and its memory (decision 13), `Opened` a handle (Cost).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: `hold_bytes` and its errno (decision 6), four times `hold_bytes` at a text commit (Cost), a cancelled run writes nothing more (decision 3), a write draws one charge (decision 20).
- **Spec 5 on this branch**: part 8 decisions 20 and 24 (a script runs under the lower of each ceiling and the sooner deadline; a budget 137, a deadline 124, a cancel 130), part 9 decision 16 (gathered input bounded by `DEFAULT_STDIN_BYTES`).
- **wasiverse as built at `b79f2eb`**, relied on as it stands: `run_async`'s limits (`tests_wasiverse/public_api.txt`), `on_output` (`python/wasiverse/_runner.py:137-180`), the trap strings (`crates/wasiverse-core/src/error.rs:39-51`), the memory ceiling of 4 GiB (`python/wasiverse/_validate.py:322-324`, `_types.py:38`), the pooled engine (`_process.py:126-147`), a cancel leaving nothing running (`_runner.py:791-798`).
- **[The plan](plan.md)**: its row for part 5, the seam "Part 5 and parts 3, 4 and 6", choices 4 and 5, and its Cost rules, the bullet on runs alive at once as amended after this part's review.

## What this part asks of wasiverse

Nothing. Every limit below is one wasiverse has today, and what it lacks, a stop at the output cap and the output of a cancelled run, vfs does on its own side (decisions 9 and 18).

## Terms

The plan's terms hold, and part 3's and part 4's. This part adds five.

- **The run's budget**: `RunBudget`, the figures one run is handed.
- **The meter**: `RunMeter`, one run's live counts: its verb calls, its output, and the stop the outer deadline waits on.
- **A place**: one of the process's places for a run alive at once. A run holds one from before its start until its coroutine on its thread has ended.
- **The outer deadline**: `within`, the function that awaits a run and answers at the run's deadline or at the meter's stop.
- **An end**: one way a run ends, a member of `End`.

## What the code does today

### vfs

- **A line's budgets** are `ShellBudgets` (`src/vfs/shell/budgets.py:62-81`), set by a host through `AsyncVirtualFileSystem(shell_budgets=...)` (`src/vfs/base.py:580`, `:592`). Defaults: `fuel` 20,000,000,000, "about five seconds of the machine's work" (`crates/vfs-core/src/shell_binding.rs:33-35`); `module_memory_bytes` 256 MiB, "linear memory an instance may grow to" (`:38-39`); `verb_calls` 10,000, `output_bytes` 16 MiB for both streams together, `memory_bytes` 64 MiB (`crates/vfs-shell/src/machine/mod.rs:51-79`); `deadline_ms` 30,000 (`budgets.py:33`). A `cli` call may lower every one but `lines` and `module_memory_bytes` (`budgets.py:43`).
- **A running line publishes its ceilings, not what it has left.** `ActiveLineBudget` holds `limits`, `fuel` and `deadline` (`src/vfs/shell/host.py:230-235`, read by `active_line_budget()`, `:244`). The count of verb calls spent is the line host's own (`_Host.draw`, `:913-919`); the fuel spent is the line machine's, read at the line's end (`:786`). EXECUTED, the line probe: a tool run from a line saw exactly those three fields, the lowered `verb_calls` 40 and `output_bytes` 4,096, and 5.0 s left of a 5,000 ms deadline; run directly it saw `None`; its `exec` drew on the line's count, which ended the line 137.
- **A script takes the lower of each ceiling and the sooner deadline** (`host.py:535-547`), and starts with its caller's ceilings, not what is left (spec 5 part 8 decision 20 and its choice 6).
- **One line runs one `exec` at a time.** EXECUTED, the review's line probe: a line lowered to `verb_calls` 10 made 3 calls of `exec`, about three verb calls each, before it stopped 137, and each was handed `verb_calls` 10; four in the background ran one at a time.
- **A line's deadline cancels a verb in flight**, which "settles as its storage settles a cancel" (`host.py:300-304`): on a database the statement in flight ends, no other is sent, the transaction rolls back; a write cancelled before its commit began changes nothing, one cancelled later landed whole (`src/vfs/storage/backends/database/attempts.py:20-27`). SQLite waits at most 5,000 ms for a lock (`dialects.py:476`). The call log keeps a cancelled verb's row (`call_log.py:1478-1495`).
- **Statuses**: `budget_exhausted` 137, `timeout` 124, `cancelled` 130, and every kind not named, `unavailable` among them, 126, "found and not run" (`src/vfs/results/execution.py:50-57`, `:495-512`); a line prints "bash: the line stopped at its verb_calls budget of 3" (`budget_sentence`, `budgets.py:181`; EXECUTED).
- **Gathered input** past `DEFAULT_STDIN_BYTES`, 16 MiB, answers 137 with "standard input exceeded 16777216 bytes" and runs nothing (`src/vfs/shell/host_components.py:50`, `:464-470`). `stdin=` handed to `exec` directly has no bound today.
- **Places**: a router's lines and a file system's tool threads wait for a place within their deadline and answer 124 at it (`host.py:634-637`; `ToolPlaces.acquire`, `src/vfs/offload.py:405-429`). The shell's pool is as wide as the cores (`offload.py:112`).
- **No per-caller bound is built.** The spec [the lines of one router are bounded per caller](../2026-12-09-the-lines-of-one-router-are-bounded-per-caller-and-a-library-programs-own-loop-draws-on-a-budget/spec.md) is a draft; `lines_per_caller` appears nowhere in `src/` (READ, a search of `src/vfs`).

### wasiverse at `b79f2eb`

EXECUTED, the limits probe, with Python and Perl through `run_async`:

| Limit (default) | When reached | `Completed` | Output before it | Escaped? |
|---|---|---|---|---|
| `fuel` (none) | a tight loop | `exit_code` None, `trapped` "out of fuel" | kept ("before") | no |
| `deadline_s` (60 s) | a tight loop | None, "deadline", `fuel_used` None | kept | yes, by a file call in flight: the plan's 3 s read ended at 3.37 s |
| `memory_bytes` (1 GiB; at most 4 GiB) | one step of 400 MiB, or 1 MiB steps, at 256 MiB | Python: exit 1, `MemoryError`; Perl: exit 12 or 1, "Out of memory" | kept | the program sees a failed allocation and exits by itself; "memory limit exceeded" is the trap where it cannot |
| `output_bytes` (16 MiB) | 4 MiB to stdout at 1 MiB | the run goes on; `truncated` ("stdout",); exit 3 as the program chose | head of 1 MiB kept | yes: output written forever ran to its deadline; each stream is counted apart (600 KiB to each at 1 MiB cut nothing) |
| `max_file_calls` (10,000) | 100 `stat` calls at 20 | None, "out of file calls"; 20 provider calls made | kept | no |
| `max_open_files` (1,024) | 40 opens at 8 | the ninth open fails with errno 33, "No file descriptors available"; exit 0 | kept | no |
| `stdin` | 64 MiB | read whole, exit 0 | | no bound exists |

- **Runs at once.** Every run of at most 1 GiB runs on one pooled engine of 16 instances for the process (`_process.py:126-147`; `config.rs`, `DEFAULT_POOL_INSTANCES = 16`), and `run_wasm_async` draws one the same way (`_wasm_run.py:40`). A run past the instances raises: of 20 Perl runs held at once, 16 ran and 4 raised `RuntimeError: pooling allocator exhausted: no free instance slot available` (EXECUTED, the review's first probe; of 17, one, the stop probe). An instance is freed by `machine.close()` in a `finally` before `run_async` returns or raises (`_runner.py:797`, `:1173-1175`). Each step is sent to a pool of `min(8, cores)` threads (`_types.py:41-42`, `_runner.py:759-766`); a run awaiting a provider call holds none.
- **`on_output`** is called on the thread whose loop awaits `run_async` (EXECUTED, the review's first probe); it receives each chunk up to the cap, then one empty chunk with `cut=True`, and `Completed` keeps the head (EXECUTED, the memory probe). A raise in it ends delivery with a warning (`_runner.py:170-178`).
- **Python with pandas** (`pd.read_csv` of 1,000 rows and a `groupby`) failed with `MemoryError` at 48 and 64 MiB and ran at 96 MiB, using about 4.8 billion fuel; Python's `print` about 38 million (EXECUTED). Fuel differs between runs of one program: 4,795,786,905 and 4,795,896,553 for pandas (EXECUTED, the review's re-run).
- **A cancel across loops.** EXECUTED, the deadline probe: a run on a pool thread's own loop, awaited on vfs's loop through `asyncio.wrap_future(asyncio.run_coroutine_threadsafe(...))`, its file calls made by vfs verbs on vfs's loop, a policy holding one verb for 3 s. Cancelled at 1 s and not awaited, the caller was answered at 1.00 s, the held verb was cancelled, no provider call followed, and the run's task ended by 1.01 s (3 verbs started, 2 finished, 1 cancelled). The process's first run, answered during its load, ended 0.32 s after its answer on one run and 4.11 s on another; it loaded once, the next run not at all.

## The problem

A program is code a caller wrote, and nothing in it stops itself. wasiverse's deadline waits for a file call in flight, its output cap drops bytes and runs on, it bounds no input, and a run past its 16 instances raises. The line's budgets are the host's statement of what a caller may spend, and a program must not be a way round a lowered line. At the reference deployment a run is one verb call in a hundred and holds a thread and up to a quarter of a gigabyte; with no count of runs alive at once, the process's memory has no bound.

## Decisions

### The module and what a run is handed

1. **`src/vfs/programs/limits.py` holds every figure and status of a run.** It makes `RunBudget`, `budget_for`, `RunMeter`, `Stop` (the meter's or the deadline's stop: `verb_calls`, `output_bytes`, `deadline`, and `asked`, which part 14 adds), `End`, `EndAnswer`, `ENDS`, `RunEnd`, `Ended`, `answer_of`, `within`, `RunPlaces`, `PLACES`, `RUN_PLACES`, `WASIVERSE_POOL_INSTANCES`, `FILE_CALLS_PER_VERB_CALL`, `OPEN_FILES`, `WASIVERSE_MEMORY_CEILING` and `stdin_refusal`. It imports `wasiverse` for `Completed`, `OutputChunk` and `Errno` only. Reason: the plan gives every figure and status to this part, and one module is where a reader finds them.
2. **`budget_for(lines: RouterLines) -> RunBudget` draws each figure from the file system's line budgets, lowered by the running line's ceilings where one runs.** `RunBudget` is a frozen dataclass with `slots=True`:

    | Field | Drawn from | Default | Handed to wasiverse as |
    |---|---|---|---|
    | `fuel` | `fuel` | 20,000,000,000 | `fuel` |
    | `deadline` | an instant: now plus `deadline_ms`, or the running line's deadline if sooner | 30 s | `deadline_s`, the seconds left at the start (decision 17) |
    | `memory_bytes` | `module_memory_bytes`, at most `WASIVERSE_MEMORY_CEILING`, 4 GiB | 256 MiB | `memory_bytes` |
    | `output_bytes` | `output_bytes` | 16 MiB | `output_bytes` |
    | `verb_calls` | `verb_calls` | 10,000 | the meter's count (decision 7) |
    | `file_calls` | `FILE_CALLS_PER_VERB_CALL` × `verb_calls` | 160,000 | `max_file_calls` |
    | `open_files` | `OPEN_FILES` | 1,024 | `max_open_files` |
    | `hold_bytes` | `memory_bytes` | 64 MiB | part 4's `CallerFiles(hold_bytes=)` |
    | `tool_calls` | `verb_calls` + 2 | 10,002 | `max_tool_calls`, where part 13 passes `tools=`; the two more are the `list` frame Python's import sends and the call past the count, which must reach the meter to end the run 137 (amended on 2026-12-17 after the review of part 13, by its measurement) |
    | `tool_request_bytes` | `DEFAULT_STDIN_BYTES` | 16 MiB | `max_tool_request_bytes`, the same |

    `RunBudget.keywords(meter) -> dict[str, object]` returns the wasiverse keywords of the table but `max_tool_calls` and `max_tool_request_bytes`, which part 13's `door_keywords` hands, `on_output=meter.on_output` among them; part 6 hands them to its one call and its count of the call's keywords counts them. Inside a running line, each figure drawn from a budget is the lower of the file system's and `active_line_budget().limits` (or `.fuel`), and `deadline` the sooner, as `host.py:535-547` does for a script. Reason: the plan's row, "each wasiverse limit as a figure drawn from the line's budgets"; precedent: spec 5 part 8 decision 20.
3. **A host changes a run's figures through `shell_budgets`, and a `cli` call's `limits` lowers them for the runs of its line.** No keyword is added. `module_memory_bytes` is set by the host alone, as for the shell's own module. Fixed for every host: `RUN_PLACES`, `OPEN_FILES`, `FILE_CALLS_PER_VERB_CALL`, `WASIVERSE_MEMORY_CEILING` and the input bound. Reason: the line's budgets are the host's one statement of what a caller may spend, and the plan gives this part nothing outside `src/vfs/programs/`.
4. **A run inside a line is handed the line's ceilings afresh, as a nested script is; only time is handed as what is left.** One rule holds for everything a line starts. The deadline is an instant, so a run ends no later than its line. Every count, `verb_calls`, `fuel` and `output_bytes`, is the line's ceiling, not its remainder, and the `exec` that starts a run draws about three verb calls from the line's own count (EXECUTED, the review's line probe). So a line lowered to V verb calls makes about V/3 runs of up to V verb calls each: about V²/3 in all, 30 at V = 10 where the line itself makes 10; `fuel` and `output_bytes` multiply the same way. The line's deadline bounds the whole: a line runs one `exec` at a time (EXECUTED), so it holds one run place at most, for at most its deadline, 30 s by default. Reason: spec 5 part 8 decision 20, "a script starts with its caller's ceilings and not with what its caller has left", taken so a program and a script in one line meet one rule; the line's spent counts are not published (`host.py:230-235`). It is choice 1.

### Each figure

5. **`fuel` is the line's, 20,000,000,000.** Reached: `trapped` "out of fuel", 137. Python's start is about 38 million and a pandas `read_csv` about 4.8 billion, a quarter of it (EXECUTED). Reason: a count of the program's own work, which ends a loop by its instructions and not by the machine's speed; it is not exact from run to run, since a program's hashing and randomness vary, so a test pins the end and never an exact `fuel_used`. It is choice 2.
6. **`memory_bytes` is the line's `module_memory_bytes`, 256 MiB, at most 4 GiB.** `WASIVERSE_MEMORY_CEILING = 4 << 30` is wasiverse's own cap, above which it raises `ValueError` (`_validate.py:322-324`), so a host's larger figure is handed as 4 GiB. A program that sees a failed allocation and exits answers its own status, as a process whose allocation fails does; `trapped` "memory limit exceeded" answers 137. Reason: `module_memory_bytes` is the linear memory a WebAssembly instance may grow to, which is what this figure is; 256 MiB is 2.7 times what pandas needed (between 64 and 96 MiB, EXECUTED).
7. **A run's verb calls are its own count, `verb_calls`, 10,000, and every file call and door call that makes a verb draws on it.** `RunMeter.charge() -> Errno | None` is the `charge` part 3's `CallerFiles` takes; it runs on the file system's loop, where part 3's provider runs. It answers `None` and adds one while the count has room. The call that would pass it answers `Errno.EDQUOT`, so no verb is made, and sets the meter's stop to `Stop.verb_calls` before it returns (decision 9); the caller is answered 137 with "the run stopped at its verb_calls budget of N". This amends part 3's decision 7: a refused charge answers the file call `EDQUOT` and stops the run; the program goes on only until the stop lands. Reason: the plan's choice 5, one count a program and a line end on; a line ends at "the call past it is never made" (`src/vfs/shell/budgets.py:19-23`). `EDQUOT`, "quota exceeded", names a spent allowance where `EIO` would name a fault. `du` over 10,000 children (part 3, Cost) and about 5,000 new files (part 4, Cost) end at this count. Once the meter's stop is `Stop.asked`, `charge` answers `Errno.ECANCELED` and adds nothing (part 14) (added on 2026-12-17 after the review of part 14).
8. **`max_file_calls` is `FILE_CALLS_PER_VERB_CALL`, 16, times `verb_calls`: 160,000.** Reached: `trapped` "out of file calls", 137, "the run stopped at its file_calls budget of N". Reason: wasiverse counts every provider call, about 16 for each window of 1 MiB read at 64 KiB a call (part 3, decision 7), so handing `verb_calls` itself would end a read of 625 MiB on wasiverse's count first; at 16 times, a read at 64 KiB a call meets the verb count first, and wasiverse's count ends only a program whose calls are answered from memory, such as more than 160,000 unbuffered writes into pending bodies. This refines the plan's choice 5, which handed `verb_calls` as `max_file_calls`; it is choice 3.
9. **`output_bytes` is the line's, 16 MiB, handed to wasiverse for each stream, and the meter stops the run once the two streams together pass it.** `RunMeter(budget: RunBudget, loop: asyncio.AbstractEventLoop)` takes the file system's loop. Its `stopped` is an `asyncio.Future[Stop]` of that loop, settled only on that loop by one method that sets it if not done, so the first stop wins. `charge`, on that loop, calls the method directly. `on_output(chunk: OutputChunk) -> None`, on the run's thread, appends the chunk to the kept streams under the meter's lock; at the chunk that takes both streams past `output_bytes`, or one with `cut=True`, it marks itself cut and sends the stop by `loop.call_soon_threadsafe`, which wakes a loop from another thread where an `asyncio.Event` set across threads does not (EXECUTED, the stop probe: the stop sent this way woke the outer deadline at 0.07 s, the event at the 10 s deadline); a `RuntimeError` from a closed loop is caught and ignored, since no caller is left to answer. After the stop it keeps nothing and returns; it never raises, since a raise ends wasiverse's delivery. Reached: 137, "the run stopped at its output_bytes budget of N"; a run that ends first holding `Completed.truncated` ends the same way. Reason: wasiverse cuts a stream and runs on, so output written forever ran to its deadline (EXECUTED), while a line counts both streams together and ends at the budget (`crates/vfs-shell/src/machine/mod.rs:62`).
10. **`max_open_files` is `OPEN_FILES`, 1,024.** Reached: the program's open fails with errno 33 and the run goes on (EXECUTED). It is not an end. Reason: wasiverse's default and Linux's default soft `RLIMIT_NOFILE`; part 3's handles are about 1.3 MiB at that count. No line budget is its counterpart, so it is fixed.
11. **`hold_bytes` is the line's `memory_bytes`, 64 MiB, and its errno is `EFBIG`.** A write past it answers `EFBIG` and the run goes on, as part 4's decision 6 says. Reason: `memory_bytes` bounds what the host holds for a line, as `hold_bytes` bounds what the host holds for a run; `EFBIG` is POSIX's answer to a write past `RLIMIT_FSIZE`. A file larger than 64 MiB written by a program needs a host that raises `memory_bytes`.
12. **Standard input is bounded by `DEFAULT_STDIN_BYTES`, 16 MiB, read from `src/vfs/shell/host_components.py:50`, for a line's gathered input and for `stdin=` handed to `exec` directly.** A line's bound stands as built (spec 5 part 9 decision 16). For a direct call, `stdin_refusal(path: Path, stdin: bytes | None) -> ResultError | None` answers `vfs.budget_exhausted` at the path with the detail "standard input exceeded 16777216 bytes" for longer input, and `None` otherwise. Part 6 calls it before a place is asked for, so a refused run takes no place and makes no file call. Reason: ruled 2026-12-16, input is gathered whole "up to a bound"; wasiverse sets none (64 MiB ran, EXECUTED); one figure for a script, a tool's line and a word.

### Runs alive at once

13. **`RUN_PLACES` is `min(os.cpu_count() or 1, WASIVERSE_POOL_INSTANCES)`, for the process, and `PLACES = RunPlaces(RUN_PLACES)` is its one count.** `WASIVERSE_POOL_INSTANCES: Final = 16` is the instance count of wasiverse's pooled engine (`_process.py:140`), past which a run raises before it starts (EXECUTED). `RUN_PLACES` is the width of part 6's `vfs-programs` pool. Every wasiverse run vfs starts, a word's through part 6 and a module's through part 12, takes a place, so vfs never asks for more instances than wasiverse holds. A run takes a place of its own whether a line or a direct call started it, with the line's place of `lines` held beside it, as the plan's Cost bullet on runs alive at once now says, amended after this part's review. Past eight runs at once, a step may wait for one of wasiverse's `min(8, cores)` threads while its run holds a place; the deadline still answers it. Reason: a running program's work is CPU, and the shell's pool is as wide as the cores for the same reason (`offload.py:110-112`); the 16 is a fact of the engine, no cap of vfs's. No knob, as `SHELL_WORKERS` has none.
14. **A caller waits for a place in arrival order within the run's deadline, and is answered 124 at it, with nothing run.** `RunPlaces.acquire(deadline: Deadline) -> bool` and `release()` are thread-safe and loop-independent, as `ToolPlaces` is (`offload.py:378-429`), with one difference. `release` hands the place to the front live waiter, leaving the held count unchanged and settling its future true by `call_soon_threadsafe`; `acquire` takes a free place directly only when no one waits. `RunPlaces._reset_after_fork()` sets the held count to 0 and drops the waiters, as `ToolPlaces._reset_after_fork` does (`offload.py:472`), and [part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) calls it in a forked child, which has none of the threads that held a place. So a newcomer never overtakes a waiter, as one does in `ToolPlaces`, whose `release` lowers the count and wakes the front waiter (`offload.py:405-470`; EXECUTED, the review's second scratch probe: the newcomer took the place and the waiter still waited). The refusal is `vfs.timeout` with "the run's deadline passed before a place was free". Reason: precedent, a line waiting for its place (`host.py:634-637`) and a tool thread (`offload.py:566`).
15. **A place is given back exactly once on every path after a granted `acquire`.** Part 6 makes one `_Claim` (a lock and two flags, `started` and `abandoned`) for each run. The coroutine sent to the run's thread first takes the lock: if `abandoned` is set it returns at once, else it sets `started` and enters `try: await run_async(...) finally: PLACES.release()`. A done callback on the concurrent future of `run_coroutine_threadsafe` takes the same lock: if the future was cancelled and `started` is not set, it sets `abandoned` and calls `PLACES.release()`. A submit that raises releases the place in the `except` around it. So the place is released by the `finally` when the run started, by the callback when it never did, and never twice. A started run's place is never released by the callback: done callbacks run at the cancel, before the run has settled, and the `finally` runs once `run_async` has returned or raised, after wasiverse has freed its instance (EXECUTED, the stop probe: held 1 when `within` answered, 0 after the `finally`). A coroutine cancelled before its first step never enters its `try`, so its `finally` never runs (EXECUTED, the review's second scratch probe: 20 of 20), which is the path the callback covers. Part 12 does the same. So a run stopped at its deadline holds its place until it settles (decision 20), and a first load holds it to its end. Reason: a place freed at the answer would let a new run start while an instance is still in use, and the seventeenth would raise.
16. **Fairness between callers is arrival order, and nothing more.** One caller can hold every place for at most one deadline and one settle each. The per-caller bound of the 2026-12-09 draft is not built; when it is, whether it also counts run places is that spec's to decide. Reason: no per-caller count exists to read, and this part changes nothing outside `src/vfs/programs/`.

### The deadline

17. **The run's deadline is made when its place is asked for, and the wait spends it.** At the start, wasiverse is handed `deadline_s` as the seconds left; a deadline already passed answers 124 and starts nothing. Reason: spec 5 part 8 decision 20, where a script's deadline is made when its place is asked for; wasiverse's own deadline stops the program's own work on its epoch and keeps its `Completed`.
18. **`within(run: Awaitable[Completed], budget: RunBudget, meter: RunMeter) -> RunEnd` is the outer deadline.** It runs on the file system's loop and awaits the first of three: the run, `meter.stopped` and `budget.deadline`. `RunEnd` holds `completed: Completed | None`, `stopped: Stop | None`, `failure: BaseException | None`, `stdout` and `stderr`.
    - The meter's stop set, whether or not the run has also ended: it cancels `run` if not done and returns `RunEnd(completed=<the Completed, if the run ended>, stopped=<the stop>)`. The stop wins, so a run the meter stopped never answers its own status, 0 included; `charge` sets the stop before a program can see its `EDQUOT` (EXECUTED, the stop probe).
    - The run ended with no stop: `RunEnd(completed=...)`.
    - The run raised an exception other than `CancelledError`: `RunEnd(failure=<the exception>)`; `answer_of` reads it by type. `ArtifactsMissing` is part 2's: `store.files_gone`, `vfs.unavailable.program`, 126, never retry. A `RuntimeError` whose text begins `pooling allocator exhausted` is `failed_busy`: `vfs.unavailable`, 126, "the run could not start: no program instance was free; retry shortly". Every other exception is `failed`: `vfs.internal`, 126, "the run failed inside vfs; the host's log holds the cause". No exception's text reaches the caller; the host's log keeps it with its type.
    - The deadline first: it cancels `run`, does not await it, and returns `RunEnd(stopped=Stop.deadline)`.
    - Its own caller cancelled: it cancels `run` and raises `CancelledError`.
    Where nothing was completed, `stdout` and `stderr` are copies, under the meter's lock, of the bytes `on_output` kept. `run` is an awaitable of the file system's loop whose cancel cancels the run's coroutine on its own loop; part 6 builds it as `asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, thread_loop))`, whose cancel calls `task.cancel` on that loop and is done at once (EXECUTED, the deadline probe). Part 12 wraps its call of `run_wasm_async` the same way. Reason: the plan's seam; the caller is answered at the deadline whichever side is taken; a stopped run's `Completed` is never built, so its output comes from `on_output`; an exception is an end like any other, never a crash of `exec`.
19. **A file call in flight at the deadline is cancelled, never shielded.** The cancel reaches the verb's task on the file system's loop, which settles as its storage settles a cancel, as a line's verb does (`host.py:300-304`); on a database a change lands whole or not at all (`attempts.py:20-27`), and the kernel's record of a change that landed runs to its end. Reason: one rule for a cancelled verb; a shielded write would outlive the answer by its whole length, a cancelled one by its statement (EXECUTED, the deadline probe).
20. **After the answer, a run's coroutine ends within one statement.** With a verb in flight it ends when that statement does: on SQLite at most `busy_timeout`, 5,000 ms, waiting for a lock, plus the statement; on Postgres when the commit holding the lock it waits on ends, which `AGENTS.md` holds to the length of a commit. A first verification, load or compile, which runs before the run's first await, runs to its end (EXECUTED, the first run ended 0.32 s after its answer on one run and 4.11 s on another; the length is the load's, not a bound). No file call starts after the answer (EXECUTED: 0).
21. **What a run ended at its deadline leaves**: one row for each verb it started, at most one of them cancelled, since a program sends one file call at a time (EXECUTED); each change committed before the stop; no pending body (part 4 decision 3).
22. **A caller whose deadline passes during a first run's verification, load or compile is answered 124, "the run's deadline passed", and that work is kept.** It answers part 2's decision 21. wasiverse keeps the digest and the loaded module for the process, so the next run pays neither (EXECUTED: loads 1, then 0).

### How a run ends

23. **One table, `ENDS: Mapping[End, EndAnswer]`, gives each end its kind, status and words.** `EndAnswer` holds `kind: ErrorKind | None`, `status: int | None`, `budget: str | None` and `words: str`. `answer_of(end: RunEnd, word: str, budget: RunBudget) -> Ended` reads the end, the table and the figure; `Ended`, a frozen dataclass, gives part 6 four fields: `kind: ErrorKind | None`, `status: int | None`, `data: Mapping[str, object] | None`, which is `{"budget": name, "limit": N}` for a budget's end, and `line: str`, one line for standard error, `"{word}: {words}\n"`, appended after what the program wrote and empty where the table's words are none.

    | End | Known by | Kind | Status | Words on standard error |
    |---|---|---|---|---|
    | `exited` | `trapped` None, no stop | none | the program's | none |
    | `fuel` | "out of fuel" | `budget_exhausted` | 137 | the run stopped at its fuel budget of N |
    | `memory` | "memory limit exceeded" | `budget_exhausted` | 137 | the run stopped at its module_memory_bytes budget of N |
    | `file_calls` | "out of file calls" | `budget_exhausted` | 137 | the run stopped at its file_calls budget of N |
    | `verb_calls` | `Stop.verb_calls` | `budget_exhausted` | 137 | the run stopped at its verb_calls budget of N |
    | `output_bytes` | `Stop.output_bytes`, or `truncated` not empty | `budget_exhausted` | 137 | the run stopped at its output_bytes budget of N |
    | `deadline` | `Stop.deadline`, or "deadline" | `timeout` | 124 | the run's deadline passed |
    | `asked` | `Stop.asked` | `interrupted` | 126 | none (part 14 adds the row and words the answer) |
    | `no_place` | `acquire` answered false | `timeout` | 124 | the run's deadline passed before a place was free |
    | `input` | `stdin_refusal` | `budget_exhausted` | 137 | standard input exceeded 16777216 bytes |
    | `cancelled` | "cancelled" | `cancelled` | 130 | none |
    | `files_gone` | `failure` is `ArtifactsMissing` | `program_unavailable`, by `store.files_gone` | 126 | part 2's, which name no host path |
    | `failed_busy` | `failure` is a `RuntimeError` beginning "pooling allocator exhausted" | `unavailable` | 126 | the run could not start: no program instance was free; retry shortly |
    | `failed` | any other `failure` | `internal` | 126 | the run failed inside vfs; the host's log holds the cause |
    | `trapped` | any other `trapped` string | none | 134 | the program trapped: the string |

    What the program wrote before its end is kept: `Completed`'s streams where the run completed, the meter's otherwise, nothing for `no_place` and `input`. A caller's own cancel propagates as `CancelledError`, answered 130 by the caller's machinery. Reason: spec 5 part 8 decision 24 and `execution.py:50-57` read 137, 124, 130 and 126 from the kind, and a line names its budget and its size (`budget_sentence`). wasiverse's pool exhausted is a resource briefly out, which `vfs.unavailable` names ("retry shortly", `result_errors.py:156`); missing files are part 2's kind, which a retry never mends; any other exception, a `TypeError` from a keyword vfs built among them, is vfs's own fault, which `vfs.internal` names. An exception's text is kept from the caller because wasiverse's name host paths (`_artifacts.py:132`, `:222`, `:226`). A trap other than a limit is the program's own failure, as a tool's exception is exit 1 with `success` true; 134 is new to vfs: no status of this branch names a trap, and a shell's 128 plus `SIGABRT` is the nearest convention. `EDQUOT` before the stop, `EFBIG` and errno 33 reach the program alone.
24. **A run whose program handles its own out-of-memory answers its own status.** Python's `MemoryError` exits 1 and Perl's "Out of memory" 12 or 1 (EXECUTED); vfs cannot tell them from the program's other failures and does not try. Reason: a process whose allocation fails is told so and decides; the figure still bounds the memory.

## Cost

The multiplier is the verb call, about 150,000 a day, 20 a second at peak. The plan's assumptions hold: one verb call in a hundred is a run, 1,500 a day, 0.2 a second at peak; a run makes 50 file calls. This part adds the *assumption* that a run lasts 2 s on the mean: a pandas start is about 4.8 billion fuel, and the deadline probe's warm runs took under 0.1 s.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Places in use | per run | 0.2 a second × 2 s | 0.4 at peak, against `RUN_PLACES`, at most 16 |
| Memory of one run, worst | per place | 256 MiB of linear memory + 4 × 64 MiB at a text commit (part 4) + 4 MiB of windows + 1.3 MiB of handles (part 3) + 2 × 16 MiB kept by wasiverse + 2 × 16 MiB kept by the meter + 16 MiB of input | about 600 MiB, a sum of ceilings |
| Memory of the process, worst | per process | at most 16 places × 600 MiB | about 9.4 GiB; 2.3 GiB at 4 cores |
| Memory, measured pandas run | per place | 96 MiB of linear memory, the least that ran (EXECUTED) | about 1.6 GiB at 16 places, all busy |
| Verb calls a run may make | per run | `verb_calls` | 10,000 at most; 50 at the assumption, 75,000 a day as the plan states |
| Verb calls one line's runs may make | per line | about V/3 runs × V | about V²/3 by count: 30 at V = 10 (EXECUTED), 33 million at the default; bounded by one run place for the line's 30 s |
| A charge | per file call that makes a verb | one comparison and one addition on the loop | 75,000 a day |
| `on_output` | per chunk of 64 KiB | one copy into the meter under its lock, one cross-thread call at the stop | at most 2 × 16 MiB a run |
| After a stop | per run stopped | the statement in flight | 5 s on SQLite at most waiting for a lock; one commit's length on Postgres |

- **The plan's worst case falls from 64 GiB to about 9.4 GiB**: one place a core up to wasiverse's 16, not four a core, and 256 MiB a run, not 1 GiB.
- **The product is per process.** A host running N processes of vfs on one machine holds up to N times it; `RUN_PLACES` is a count of one process.
- **A read never waits on a run.** A place is a count of the process, never a database lock, and only a run waits for one.
- **No lock and no transaction is held across a run.** Each verb commits on its own; a stop leaves at most one in flight, settled by its storage.
- **No designed scale cap.** Every figure bounds one run or the process; none bounds a corpus, a directory or a file. A host gives a run more through `shell_budgets`.

## Security

A program is code a caller wrote, run as that caller.

- **It cannot raise a figure.** vfs computes each before the run from the host's budgets and the line's ceilings; a program sends none, and a `cli` call only lowers.
- **What one line can spend through its runs**: each run is handed the line's ceilings afresh (decision 4), so a line lowered to V verb calls lets its runs make about V²/3 verb calls, and the same for `fuel` and `output_bytes`; only the line's deadline bounds the whole, at one run place for 30 s by default. A host that needs a lowered line to bound its programs' total needs choice 1's other side.
- **What it cannot escape**: a file call in flight (the outer deadline answers and cancels it), output written forever (the meter stops it within a chunk), a tight loop (fuel and the epoch), input past the bound (refused before the run), wasiverse's instance pool (a place is held before every run).
- **What one caller can do to others**: hold every place by sending runs at once, each for one deadline; others wait in order and are answered 124 at their own deadlines. No per-caller bound exists to stop it (decision 16).

## Tests

Each is seen failing before its code, counts or states, and reads no clock: a deadline is driven by `vfs.deadline`'s fake clock, or is `Deadline(at=-1.0)`. In `tests/programs/test_limits.py`, with no program's files:

- `test_a_runs_budget_is_the_file_systems_line_budgets`: `shell_budgets` of `fuel` 9e9, `verb_calls` 500, `module_memory_bytes` 128 MiB, `memory_bytes` 32 MiB, `output_bytes` 4,096 give each, `file_calls` 8,000 and `hold_bytes` 32 MiB; none gives the defaults.
- `test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline`: a bound `ActiveLineBudget` with `verb_calls` 40, `fuel` 1e9 and an earlier deadline gives each; one with higher figures gives the file system's.
- `test_memory_is_handed_at_most_at_wasiverses_ceiling`: `module_memory_bytes` of 8 GiB gives 4 GiB.
- `test_run_places_is_never_above_wasiverses_instances`: with `os.cpu_count` patched to 64, `RUN_PLACES` is 16; to 4, it is 4; to `None`, 1.
- `test_keywords_name_every_limit_and_the_meters_on_output`: the keys of `keywords(meter)` are `fuel`, `deadline_s`, `memory_bytes`, `output_bytes`, `max_file_calls`, `max_open_files`, `on_output`, and never `max_tool_calls` or `max_tool_request_bytes`, which part 13's `door_keywords` hands from `budget.tool_calls` and `budget.tool_request_bytes` (amended on 2026-12-17 after the review of part 13, so that the two mappings one call spreads share no key).
- `test_charge_counts_to_the_budget_and_the_call_past_it_is_edquot_and_stops_the_run`: `verb_calls` 3; three `None`, then `Errno.EDQUOT` with `stopped` already done with `Stop.verb_calls`; a fifth call `EDQUOT` again, and the stop unchanged.
- `test_output_past_the_budget_across_both_streams_stops_the_run_and_keeps_the_head`: `output_bytes` 100; `on_output` called from a second thread with chunks of 60 to stdout and 60 to stderr; `stopped`, awaited on the test's loop, is `Stop.output_bytes`, the meter holds 60 and 60, and a further chunk adds nothing; a chunk with `cut=True` stops it too.
- `test_a_stop_set_on_the_runs_thread_wakes_within_before_its_deadline`: a run on a thread's own loop whose `on_output` passes the bound, a deadline whose fake clock is never advanced; `within` returns `Stop.output_bytes`, and the count of `on_output` calls after the stop that kept bytes is 0.
- `test_input_past_the_bound_is_refused_137_and_takes_no_place`: one byte more than `DEFAULT_STDIN_BYTES` answers `vfs.budget_exhausted` with the detail; exactly the bound and `None` answer `None`.
- `test_every_end_is_in_the_table_and_every_wasiverse_limit_string_has_an_end`: `set(ENDS) == set(End)`; the five limit strings of `error.rs:39-51` each map to their end, and "stack overflow" to `trapped`; each status is the one `execution.py` reads from the kind.
- `test_answer_of_names_the_budget_and_its_size_and_keeps_what_was_written`: for each end, the kind, the status, the data and the line; a stop keeps the meter's bytes, a completed run `Completed`'s.
- `test_within_returns_the_end_of_a_run_that_finishes`: a run on a thread's own loop answering a `Completed` before its deadline.
- `test_within_answers_at_the_deadline_without_waiting_for_the_run_to_settle`: a run on a thread's own loop that, cancelled, waits on an event the test sets only after `within` returns; `within` returns `Stop.deadline` while the event is unset; the run's coroutine ends cancelled once it is set.
- `test_within_answers_at_the_meters_stop`: a charge past the count during the run; `Stop.verb_calls`, and the run cancelled.
- `test_a_run_that_ends_behind_a_stop_answers_the_stop`: the run returns a `Completed` with exit 0 after a charge past the count; `answer_of` answers `verb_calls`, 137, with `Completed`'s streams.
- `test_a_run_that_raises_is_answered_by_its_type_and_shows_no_text`: the run raises `ArtifactsMissing("/srv/store/python has no MANIFEST")`, `RuntimeError("pooling allocator exhausted: /srv")` and `TypeError("/srv")` in turn; `within` returns each as its `failure`; `answer_of` answers `vfs.unavailable.program`, `vfs.unavailable` and `vfs.internal`, each 126, and no standard error line holds a `/` from the exception's text; the host's log holds each text with its type.
- `test_a_cancel_of_within_cancels_the_run`.
- `test_a_caller_waits_for_a_place_in_order_and_is_answered_124_at_its_deadline`: `RunPlaces(1)` held; an acquire with a passed deadline answers false; two waiters are served in arrival order; with the place held and waiter A queued, a release followed at once by acquirer B grants A and leaves B waiting.
- `test_a_run_cancelled_before_it_starts_gives_its_place_back_once`: twenty submits each cancelled at once; `PLACES`' held count is 0 at the end and `release` was called twenty times. A submit to a closed loop raises and leaves the held count as it was.
- `test_a_place_is_held_until_the_runs_coroutine_ends`: a coroutine submitted with `run_coroutine_threadsafe`, releasing its place in a `finally` as decision 15 says, held at its deadline; after `within` answers, `PLACES`' held count is 1, and 0 only after the coroutine's `finally`.
- `test_a_run_ended_at_its_deadline_leaves_one_row_for_each_verb_it_started`: `CallerFiles` over a file system in memory, called from a thread's own loop, three writes, a policy holding the second's commit; at the deadline the first file is stored and the others are not, the call log holds one row a verb started, the held one cancelled, and no verb starts after the answer.

In `tests/programs/test_limit_runs.py`, through `wasiverse.run_async` with `caller_mount` and `within`, since no `exec` of a word exists before part 6:

- `test_awk_meets_each_limit_as_the_table_says`, marked `programs("awk")`: a loop past `fuel`, 137; the same past a passed deadline, 124; output written forever past `output_bytes`, 137 with the head kept and the deadline unreached; `getline` of one file past `verb_calls`, 137.
- `test_perl_meets_memory_and_open_files`, marked `programs("perl")`: 400 MiB at 256 MiB exits by itself; 40 opens at `OPEN_FILES` of 8 is the program's own errno and exit 0.
- `test_runs_past_wasiverses_instances_are_one_failed_end_and_through_places_none`, marked `programs("utils")`: `WASIVERSE_POOL_INSTANCES + 1` runs held in a provider call outside `PLACES` give one `failed_busy` end and no uncaught exception; the same count through `PLACES` gives every run `exited` and at most 16 alive at once.
- `test_pandas_reads_a_csv_within_the_default_budget`, marked `programs("python")` and `slow`: `pd.read_csv` and a `groupby` exit 0 under `budget_for` of a default file system.

## Scope

In: `src/vfs/programs/limits.py` (every name of decision 1); `tests/programs/test_limits.py`, `tests/programs/test_limit_runs.py`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and its CI is the gate.

Out:

- Part 6: the call of `run_async` with `RunBudget.keywords(meter)`; `RunMeter(budget, loop)` made with the file system's loop and its `charge` handed to `CallerFiles`; the pool of `RUN_PLACES` threads; the hop of a provider call to the file system's loop; `stdin_refusal` before `PLACES.acquire`; `budget_for(lines)` before `PLACES.acquire(budget.deadline)`, so the wait spends the run's deadline; the `_Claim` of decision 15, its `finally`, its done callback and the `except` around the submit; the awaitable built with `wrap_future`; `within`, `answer_of` and the conversion of `Ended` and `RunEnd` to a `Run`.
- Part 12: the call of `run_wasm_async` with `RunBudget.keywords(meter)` and a `RunMeter` made as part 6 makes it, inside `within`, its place of `PLACES` released the same way, and a bound on a module's size.
- Part 13: which verbs the door serves and what a door call answers. If part 13 lets a program start a run, a run waiting for a place while holding one can wait on every place; part 13 decides how that is ruled out.
- A remaining count published by a line's host: choice 1.
- A per-caller bound on places: the 2026-12-09 draft.

## What the docs must say

- The docstrings of `limits.py` say each figure, what it is drawn from and how a host changes it, the count of places and the fact behind its 16, and the table of ends. They name no spec.
- `shell_budgets`' docstring on `AsyncVirtualFileSystem` gains one sentence in part 6's commit, the first a caller can see: the budgets also bound each program a word runs, with `module_memory_bytes` as its memory, and a run inside a line is handed the line's ceilings afresh.

## Not checked

- `awk`, `jq` and `utils` were not run here; Python and Perl were.
- The JavaScript program has never been built here; its memory and fuel are not known.
- A compile into an empty cache under a deadline was not run; the first load was, from a warm compiled cache.
- The deadline probe ran on SQLite in memory, with the held verb held in a policy, not in a statement; a statement in flight on Postgres at a cancel was not run.
- `max_tool_calls` and `max_tool_request_bytes` were not run.
- Memory was measured as the least `memory_bytes` that ran, not as a peak; the host process's own memory per run was not measured.
- A host that also runs wasiverse itself in the same process shares its 16 instances with vfs; such a host's runs can exhaust the pool under vfs's places, and vfs then answers `failed_busy`. Not run.
- The run's mean duration and the share of verb calls that are runs are *assumptions*.

## Choices to confirm

1. **What a run inside a line spends.** The side taken: a run is handed the line's ceilings afresh, as a nested script is (decision 4), so a line lowered to V verb calls lets its runs make about V²/3, and only the line's deadline bounds the whole. The other side, in full: every count a run spends is taken from what the line has left, for programs and nested scripts alike, so a lowered line bounds everything started under it by its own figures. It would change `src/vfs/shell/host.py`: `ActiveLineBudget` (`:230-235`) would carry the line's spent verb calls (today private to `_Host.draw`, `:913-919`), fuel and output (today the line machine's, read only at the line's end, `:786`; whether `crates/vfs-shell` can report them mid-line through `crates/vfs-core/src/shell_binding.rs` was not checked), and the nested script's path (`:535-547`) would start its machine with the remainder and add back what it spent; `budget_for` would read the remainder, and part 6 would add the run's spend back after `within`. It reverses spec 5 part 8 decision 20 and its choice 6, and changes nothing of decision 24's statuses. Its costs: one read of the line's counts at each `exec` and one write back; a run stopped at its deadline reports no `fuel_used`, so its fuel would be taken as all it was handed; and a run started late in a line gets what is left, so a pandas start, a quarter of the line's fuel, leaves a line four such runs in all.
2. **One `fuel` for a line and a run.** The side taken: a run's fuel is the line's, so pandas work of more than about four reads like the probe's needs a host that raises `fuel`, which raises a line's too. The other side gives programs a figure of their own, a new keyword.
3. **What wasiverse's count is handed.** The side taken: 16 times `verb_calls`, so the verb count is the one a reading program meets (decision 8). The plan's choice 5 hands `verb_calls` itself, which ends a 625 MiB read on wasiverse's count with no errno before the verb count is reached.
4. **What a trap that is no limit answers.** The side taken: the program's failure, 134, with wasiverse's string (decision 23). The other side answers `vfs.internal`, which says vfs failed.

## One line

`limits.py` draws a run's figures from the line budgets, afresh inside a line but for its deadline, bounds input at 16 MiB and runs at once at one a core up to wasiverse's 16, stops a run at its verb calls or output, answers at its deadline cancelling any file call in flight, and reads every end through one table.
