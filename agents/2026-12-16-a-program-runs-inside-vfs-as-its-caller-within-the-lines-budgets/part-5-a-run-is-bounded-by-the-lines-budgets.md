# A run is bounded by the line's budgets: work done, time, memory, output, file calls, and 16 MiB of standard input

A draft, written on 2026-12-17. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `21235f52`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 5 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs". It is written from the budgets of [the generic host](../2026-11-25-a-generic-wasm-host-runs-stored-programs-with-the-callers-verbs/spec.md), read as evidence of intent, from decisions 20 and 24 of [spec 5's part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), and from wasiverse as built. A line marked READ was read in the named file. A line marked EXECUTED was run by one of four probes under [probes/part-5/](probes/part-5/), each beside its output: [what each wasiverse limit does when reached](probes/part-5/part_5_what_each_wasiverse_limit_does_when_reached.py) (the limits probe), [how much memory and fuel Python with pandas needs](probes/part-5/part_5_how_much_memory_and_fuel_python_with_pandas_needs.py) (the memory probe), [an outer deadline cancels a run on another thread's loop](probes/part-5/part_5_an_outer_deadline_cancels_a_run_on_another_threads_loop.py) (the deadline probe) and [what a line hands an exec of its budgets and deadline](probes/part-5/part_5_what_a_line_hands_an_exec_of_its_budgets_and_deadline.py) (the line probe).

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

- **A run's figures are the host's line budgets**, set by the keyword `shell_budgets` as a line's are, and lowered by a running line as a script is.
- **vfs answers at the deadline**, even with a file call in flight. The call in flight is cancelled as a line's verb is, and lands whole or not at all.
- **Runs alive at once are bounded per process**, and their memory is a stated product.
- **One table** gives each way a run ends its kind, status and words.

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: the package `src/vfs/programs/`, the marker `programs(*names)`, the tiers of its decision 27 (`limits.py` is covered with no program), and decision 21 (each run runs on a thread of the `vfs-programs` pool in a loop of that thread; this part gives the pool's width and cancels across the two loops).
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: `charge: Callable[[], Errno | None]` (decision 2), the two counts (decision 7), the window and its memory (decision 13), `Opened` a handle (Cost).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: `hold_bytes` and its errno (decision 6), four times `hold_bytes` at a text commit (Cost), a cancelled run writes nothing more (decision 3), a write draws one charge (decision 20).
- **Spec 5 on this branch**: part 8 decisions 20 and 24 (a script runs under the lower of each ceiling and the sooner deadline; a budget 137, a deadline 124, a cancel 130), part 9 decision 16 (gathered input bounded by `DEFAULT_STDIN_BYTES`).
- **wasiverse as built at `b79f2eb`**, relied on as it stands: `run_async`'s limits (`tests_wasiverse/public_api.txt`), `on_output` (`python/wasiverse/_runner.py:137-180`), the trap strings (`crates/wasiverse-core/src/error.rs:39-51`), the memory ceiling of 4 GiB (`python/wasiverse/_validate.py:322-324`, `_types.py:38`), a cancel leaving nothing running (`_runner.py:791-798`).
- **[The plan](plan.md)**: its row for part 5, the seam "Part 5 and parts 3, 4 and 6", choices 4 and 5, and its Cost rules.

## What this part asks of wasiverse

Nothing. Every limit below is one wasiverse has today, and what it lacks, a stop at the output cap and the output of a cancelled run, vfs does on its own side (decisions 9 and 18).

## Terms

The plan's terms hold, and part 3's and part 4's. This part adds five.

- **The run's budget**: `RunBudget`, the figures one run is handed.
- **The meter**: `RunMeter`, one run's live counts: its verb calls, its output, and the stop the outer deadline waits on.
- **A place**: one of the process's places for a run alive at once. A run holds one from before its start until its task on its thread has ended.
- **The outer deadline**: `within`, the function that awaits a run and answers at the run's deadline or at the meter's stop.
- **An end**: one way a run ends, a member of `End`.

## What the code does today

### vfs

- **A line's budgets** are `ShellBudgets` (`src/vfs/shell/budgets.py:62-81`), set by a host through `AsyncVirtualFileSystem(shell_budgets=...)` (`src/vfs/base.py:580`, `:592`). Defaults: `fuel` 20,000,000,000, "about five seconds of the machine's work" (`crates/vfs-core/src/shell_binding.rs:33-35`); `module_memory_bytes` 256 MiB, "linear memory an instance may grow to" (`:38-39`); `verb_calls` 10,000, `output_bytes` 16 MiB for both streams together, `memory_bytes` 64 MiB (`crates/vfs-shell/src/machine/mod.rs:51-79`); `deadline_ms` 30,000 (`budgets.py:33`). A `cli` call may lower every one but `lines` and `module_memory_bytes` (`budgets.py:43`).
- **A running line publishes its ceilings, not what it has left.** `ActiveLineBudget` holds `limits`, `fuel` and `deadline` (`src/vfs/shell/host.py:230-235`, read by `active_line_budget()`, `:244`). The count of verb calls spent is the line host's own (`_Host.draw`, `:913-919`). EXECUTED, the line probe: a tool run from a line saw exactly those three fields, the lowered `verb_calls` 40 and `output_bytes` 4,096, and 5.0 s left of a 5,000 ms deadline; run directly it saw `None`; its `exec` drew on the line's count, which ended the line 137.
- **A script takes the lower of each ceiling and the sooner deadline** (`host.py:541-547`), and starts with its caller's ceilings, not what is left (spec 5 part 8 decision 20 and its choice 6).
- **A line's deadline cancels a verb in flight**, which "settles as its storage settles a cancel" (`host.py:300-304`). A database storage settles one so: the statement in flight ends, no other is sent, the transaction rolls back; a write cancelled before its commit began changes nothing, one cancelled later landed whole (`src/vfs/storage/backends/database/attempts.py:20-27`). SQLite waits at most 5,000 ms for a lock (`dialects.py:476`).
- **Statuses**: `budget_exhausted` 137, `timeout` 124, `cancelled` 130 (`src/vfs/results/execution.py:53-56`); a line prints "bash: the line stopped at its verb_calls budget of 3" (`budget_sentence`, `budgets.py:181`; EXECUTED). A tool past its own deadline answers `vfs.timeout`, 124, and a line prints "slow: deadline passed; the tool may still be running" (EXECUTED, the line probe).
- **Gathered input** past `DEFAULT_STDIN_BYTES`, 16 MiB, answers 137 with "standard input exceeded 16777216 bytes" and runs nothing (`src/vfs/shell/host_components.py:50`, `:464-470`). `stdin=` handed to `exec` directly has no bound today.
- **Places**: a router's lines wait for a place within their deadline and answer 124 at it (`host.py:634-637`); a file system's tool threads wait in arrival order within the deadline (`ToolPlaces.acquire`, `src/vfs/offload.py:405-429`). The shell's pool is as wide as the cores (`offload.py:112`).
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

- **`on_output`** receives each chunk up to the cap, then one empty chunk with `cut=True`, and `Completed` still holds the head (EXECUTED, the memory probe).
- **Python with pandas** (`pd.read_csv` of 1,000 rows and a `groupby`) failed with `MemoryError` at 48 and 64 MiB and ran at 96 MiB, using 4,795,786,905 fuel; `numpy` ran at 48 MiB with 808,692,658; `print` 37,908,146; Perl's `print` 1,591,789 (EXECUTED, the memory probe and the limits probe).
- **A cancel across loops.** EXECUTED, the deadline probe: a run on a pool thread's own loop, awaited on vfs's loop through `asyncio.wrap_future(asyncio.run_coroutine_threadsafe(...))`, its file calls made by vfs verbs as a named caller on vfs's loop, a policy holding one verb for 3 s. Cancelled at 1 s and not awaited, the caller was answered at 1.00 s, the held verb was cancelled, no provider call followed, and the run's task ended by 1.01 s. Of a program's three files the first landed and the held second did not (3 verbs started, 2 finished, 1 cancelled; the path provider used there writes each file twice). A tight loop ended by 1.01 s. The process's first run, answered at 0.05 s during its load, ended by 0.37 s; it loaded once, and the next run not at all.

## The problem

A program is code a caller wrote, and nothing in it stops itself. wasiverse's deadline waits for a file call in flight, its output cap drops bytes and runs on, and it bounds no input. The line's budgets are the host's statement of what a caller may spend, and a program must not be a way round a lowered line. At the reference deployment a run is one verb call in a hundred and holds a thread and up to a quarter of a gigabyte; with no count of runs alive at once, the process's memory has no bound.

## Decisions

### The module and what a run is handed

1. **`src/vfs/programs/limits.py` holds every figure and status of a run.** It makes `RunBudget`, `budget_for`, `RunMeter`, `Stop`, `End`, `EndAnswer`, `ENDS`, `RunEnd`, `Ended`, `answer_of`, `within`, `RunPlaces`, `PLACES`, `RUN_PLACES`, `FILE_CALLS_PER_VERB_CALL`, `OPEN_FILES`, `WASIVERSE_MEMORY_CEILING` and `stdin_refusal`. It imports `wasiverse` for `Completed` and `Errno` only. Reason: the plan gives every figure and status to this part, and one module is where a reader finds them.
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
    | `tool_calls` | `verb_calls` | 10,000 | `max_tool_calls`, where part 13 passes `tools=` |
    | `tool_request_bytes` | `DEFAULT_STDIN_BYTES` | 16 MiB | `max_tool_request_bytes`, the same |

    `RunBudget.keywords(meter) -> dict[str, object]` returns the wasiverse keywords of the table, `on_output=meter.on_output` among them; part 6 hands them to its one call and its count of the call's keywords counts them. Inside a running line, each figure drawn from a budget is the lower of the file system's and `active_line_budget().limits` (or `.fuel`), and `deadline` the sooner, as `host.py:541-547` does for a script. Reason: the plan's row, "each wasiverse limit as a figure drawn from the line's budgets"; precedent: spec 5 part 8 decision 20.
3. **A host changes a run's figures through `shell_budgets`, and a `cli` call's `limits` lowers them for the runs of its line.** No keyword is added. `module_memory_bytes` is set by the host alone, as for the shell's own module. Fixed for every host: `RUN_PLACES`, `OPEN_FILES`, `FILE_CALLS_PER_VERB_CALL`, `WASIVERSE_MEMORY_CEILING` and the input bound. Reason: the line's budgets are the host's one statement of what a caller may spend, and the plan gives this part nothing outside `src/vfs/programs/`.
4. **A run starts with its caller's ceilings, not with what its line has left; only time is handed as what is left.** The deadline is an instant, so a run inside a line ends at that line's deadline. The line's verb calls spent are held by the line's host and are not published (EXECUTED, the line probe), and the `exec` that starts the run draws one of them. So a run inside a line may make up to `verb_calls` verb calls of its own however many its line spent; the line's deadline, its count of `exec` calls and the depth of `exec` (at most `hop_budget`, `src/vfs/base.py:3868`) bound the whole. Reason: spec 5 part 8 decision 20, "a script starts with its caller's ceilings and not with what its caller has left", taken for the same reason; publishing a remaining count changes the shell host, outside this part. It is choice 1.

### Each figure

5. **`fuel` is the line's, 20,000,000,000.** Reached: `trapped` "out of fuel", 137. Python's start is 37,908,146 and a pandas `read_csv` 4,795,786,905, a quarter of it (EXECUTED). Reason: a count that ends the same program at the same instruction on every machine, which a test can pin; the deadline alone ends a run by the machine's speed. It is choice 2.
6. **`memory_bytes` is the line's `module_memory_bytes`, 256 MiB, at most 4 GiB.** `WASIVERSE_MEMORY_CEILING = 4 << 30` is wasiverse's own cap, above which it raises `ValueError` (`_validate.py:322-324`), so a host's larger figure is handed as 4 GiB. A program that sees a failed allocation and exits answers its own status, as a process whose allocation fails does; `trapped` "memory limit exceeded" answers 137. Reason: `module_memory_bytes` is the linear memory a WebAssembly instance may grow to, which is what this figure is; 256 MiB is 2.7 times what pandas needed (between 64 and 96 MiB, EXECUTED).
7. **A run's verb calls are its own count, `verb_calls`, 10,000, and every file call and door call that makes a verb draws on it.** `RunMeter.charge() -> Errno | None` is the `charge` part 3's `CallerFiles` takes. It answers `None` and adds one while the count has room. The call that would pass it answers `Errno.EDQUOT`, so no verb is made, and it stops the run (decision 18): the caller is answered 137 with "the run stopped at its verb_calls budget of N". `charge` runs on the file system's loop, where part 3's provider runs, and needs no lock. Reason: the plan's choice 5, one count a program and a line end on; a line ends at "the call past it is never made" (`src/vfs/shell/budgets.py:19-23`). `EDQUOT`, "quota exceeded", names a spent allowance where `EIO` would name a fault; the program sees it only if it acts before the stop lands. The 20,000 verb calls of `du` over 10,000 children (part 3, Cost) end at this count; about 5,000 new files a run (part 4, Cost) do too.
8. **`max_file_calls` is `FILE_CALLS_PER_VERB_CALL`, 16, times `verb_calls`: 160,000.** Reached: `trapped` "out of file calls", 137, "the run stopped at its file_calls budget of N". Reason: wasiverse counts every provider call, about 16 for each window of 1 MiB read at 64 KiB a call (part 3, decision 7), so handing `verb_calls` itself would end a read of 625 MiB on wasiverse's count first; at 16 times, a read at 64 KiB a call meets the verb count first, and wasiverse's count ends only a program whose calls are answered from memory, such as more than 160,000 unbuffered writes into pending bodies. This refines the plan's choice 5, which handed `verb_calls` as `max_file_calls`; it is choice 3.
9. **`output_bytes` is the line's, 16 MiB, handed to wasiverse for each stream, and the meter stops the run once the two streams together pass it.** `RunMeter.on_output(chunk)` runs on the run's thread; it keeps each chunk's bytes, adds their length, and at the chunk that takes the sum past `output_bytes`, or at a chunk with `cut=True`, stops the run. Reached: 137, "the run stopped at its output_bytes budget of N". A run that ends before the stop lands, holding `Completed.truncated`, ends the same way. Reason: wasiverse cuts a stream and runs on, so output written forever ran to its deadline (EXECUTED), while a line counts both streams together and ends at the budget (`crates/vfs-shell/src/machine/mod.rs:62`).
10. **`max_open_files` is `OPEN_FILES`, 1,024.** Reached: the program's open fails with errno 33 and the run goes on (EXECUTED). It is not an end. Reason: wasiverse's default and Linux's default soft `RLIMIT_NOFILE`; part 3's handles are about 1.3 MiB at that count. No line budget is its counterpart, so it is fixed.
11. **`hold_bytes` is the line's `memory_bytes`, 64 MiB, and its errno is `EFBIG`.** A write past it answers `EFBIG` and the run goes on, as part 4's decision 6 says. Reason: `memory_bytes` bounds what the host holds for a line, as `hold_bytes` bounds what the host holds for a run; `EFBIG` is POSIX's answer to a write past `RLIMIT_FSIZE`. A file larger than 64 MiB written by a program needs a host that raises `memory_bytes`.
12. **Standard input is bounded by `DEFAULT_STDIN_BYTES`, 16 MiB, read from `src/vfs/shell/host_components.py:50`, for a line's gathered input and for `stdin=` handed to `exec` directly.** A line's bound stands as built (spec 5 part 9 decision 16). For a direct call, `stdin_refusal(path: Path, stdin: bytes | None) -> ResultError | None` answers `vfs.budget_exhausted` at the path with the detail "standard input exceeded 16777216 bytes" for input longer than the bound, and `None` otherwise. Part 6 calls it before a place is asked for, so a refused run takes no place, writes nothing and makes no file call. Reason: ruled 2026-12-16, input is gathered whole "up to a bound"; wasiverse sets none (64 MiB ran, EXECUTED); one figure for a script, a tool's line and a word, the constant already built.

### Runs alive at once

13. **`RUN_PLACES` is `os.cpu_count() or 1`, for the process, and `PLACES = RunPlaces(RUN_PLACES)` is its one count.** It is the width of part 6's `vfs-programs` pool. A run holds a place whether a line or a direct call started it, and takes no place of `lines`. Reason: a running program's work is CPU, as a slice of a line is, and the shell's pool is as wide for the same reason (`offload.py:110-112`); memory is the process's, so the count is too. No knob, as `SHELL_WORKERS` has none.
14. **A caller waits for a place in arrival order within the run's deadline, and is answered 124 at it, with nothing run.** `RunPlaces.acquire(deadline: Deadline) -> bool` and `release()` are thread-safe and loop-independent, as `ToolPlaces` is (`offload.py:378-429`). The refusal is `vfs.timeout` with "the run's deadline passed before a place was free". Reason: precedent, a line waiting for its place (`host.py:634-637`) and a tool thread (`offload.py:566`).
15. **A place is given back when the run's task on its thread has ended, not when the caller is answered.** Part 6 releases it in a done callback of that task. So the threads running programs never outnumber `RUN_PLACES`, a run stopped at its deadline holds its place until it settles (decision 20), and a first load the deadline did not stop holds it to its end. Reason: the deadline probe's run settled after the answer (EXECUTED); a place freed at the answer would let a new run queue behind a thread still busy.
16. **Fairness between callers is arrival order, and nothing more.** One caller can hold every place for at most one deadline and one settle each. The per-caller bound of the 2026-12-09 draft is not built; when it is, whether it also counts run places is that spec's to decide. Reason: no per-caller count exists to read, and this part changes nothing outside `src/vfs/programs/`.

### The deadline

17. **The run's deadline is made when its place is asked for, and the wait spends it.** At the start, wasiverse is handed `deadline_s` as the seconds left; a deadline already passed answers 124 and starts nothing. Reason: spec 5 part 8 decision 20, where a script's deadline is made when its place is asked for; wasiverse's own deadline stops the program's own work on its epoch and keeps its `Completed`.
18. **`within(run: Awaitable[Completed], budget: RunBudget, meter: RunMeter) -> RunEnd` is the outer deadline.** It awaits the first of three: the run, `meter.stopped` and `budget.deadline`.
    - The run first: `RunEnd(completed=..., stopped=None)`.
    - The meter or the deadline first: it cancels `run`, does not await it, and returns `RunEnd(completed=None, stopped=Stop.verb_calls | Stop.output_bytes | Stop.deadline, stdout=..., stderr=...)`, the streams being the bytes `meter.on_output` kept up to the stop.
    - Its own caller cancelled: it cancels `run` and raises `CancelledError`.
    `run` is an awaitable of the file system's loop whose cancel cancels the run's task on its own loop; part 6 builds it as `asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, thread_loop))`, whose cancel calls `task.cancel` on that loop and is done at once (EXECUTED, the deadline probe). Part 12 wraps its call of `run_wasm_async` the same way. Reason: the plan's seam; the caller is answered at the deadline whichever side is taken; a stopped run's `Completed` is never built, so its output comes from `on_output`.
19. **A file call in flight at the deadline is cancelled, never shielded.** The cancel reaches the verb's task on the file system's loop, which settles as its storage settles a cancel, as a line's verb does (`host.py:300-304`). Every verb the provider calls is safe so on a database storage: the statement in flight ends, nothing more is sent, the transaction rolls back, and a change lands whole or not at all (`attempts.py:20-27`); the kernel's record of a change that landed runs to its end. On any other storage a cancel settles as that storage settles it for a line. Reason: one rule for a cancelled verb; a shielded write would outlive the answer by its whole length, a cancelled one by its statement (EXECUTED, the deadline probe).
20. **After the answer, a run's task ends within one statement.** With no verb in flight it ends within one tick of the engine's epoch (EXECUTED, about 0.01 s). With one in flight it ends when that statement does: on SQLite at most `busy_timeout`, 5,000 ms, waiting for a lock, plus the statement; on Postgres when the commit holding the lock it waits on ends, which `AGENTS.md` holds to the length of a commit. A first verification, load or compile, which runs before the run's first await, runs to its end (EXECUTED, the first run ended 0.32 s after its answer). No file call starts after the answer (EXECUTED: 0).
21. **What a run ended at its deadline leaves**: one row for each verb it started, at most one of them cancelled, since a program sends one file call at a time (EXECUTED); each change committed before the stop; no pending body (part 4 decision 3).
22. **A caller whose deadline passes during a first run's verification, load or compile is answered 124, "the run's deadline passed", and that work is kept.** It answers part 2's decision 21. wasiverse keeps the digest and the loaded module for the process, so the next run pays neither (EXECUTED: loads 1, then 0).

### How a run ends

23. **One table, `ENDS: Mapping[End, EndAnswer]`, gives each end its kind, status and words.** `EndAnswer` holds `kind: ErrorKind | None`, `status: int | None`, `budget: str | None` and `words: str`. `answer_of(end: RunEnd, word: str, budget: RunBudget) -> Ended` reads the end, the table and the figure; `Ended`, a frozen dataclass, gives part 6 the kind, the status, the data `{"budget": name, "limit": N}` and one line for standard error, `"{word}: {words}\n"`, appended after what the program wrote.

    | End | Known by | Kind | Status | Words on standard error |
    |---|---|---|---|---|
    | `exited` | `trapped` None | none | the program's | none |
    | `fuel` | "out of fuel" | `budget_exhausted` | 137 | the run stopped at its fuel budget of N |
    | `memory` | "memory limit exceeded" | `budget_exhausted` | 137 | the run stopped at its module_memory_bytes budget of N |
    | `file_calls` | "out of file calls" | `budget_exhausted` | 137 | the run stopped at its file_calls budget of N |
    | `verb_calls` | `Stop.verb_calls` | `budget_exhausted` | 137 | the run stopped at its verb_calls budget of N |
    | `output_bytes` | `Stop.output_bytes`, or `truncated` not empty | `budget_exhausted` | 137 | the run stopped at its output_bytes budget of N |
    | `deadline` | `Stop.deadline`, or "deadline" | `timeout` | 124 | the run's deadline passed |
    | `no_place` | `acquire` answered false | `timeout` | 124 | the run's deadline passed before a place was free |
    | `input` | `stdin_refusal` | `budget_exhausted` | 137 | standard input exceeded 16777216 bytes |
    | `cancelled` | "cancelled" | `cancelled` | 130 | none |
    | `trapped` | any other `trapped` string | none | 134 | the program trapped: the string |

    What the program wrote before its end is kept: `Completed`'s streams for an end wasiverse reports, the meter's for a stop of vfs's, nothing for `no_place` and `input`, where nothing ran. A caller's own cancel propagates as `CancelledError` and the caller's machinery answers 130. Reason: spec 5 part 8 decision 24 and `execution.py:53-56` read 137, 124 and 130 from the kind, and a line names its budget and its size (`budget_sentence`). A trap other than a limit is the program's own failure, as a tool's exception is exit 1 with `success` true; 134 is 128 plus `SIGABRT`, what a shell shows for a process that aborts. `Errno` answers that are no end, `EDQUOT` before the stop, `EFBIG` and errno 33, reach the program alone.
24. **A run whose program handles its own out-of-memory answers its own status.** Python's `MemoryError` exits 1 and Perl's "Out of memory" 12 or 1 (EXECUTED); vfs cannot tell them from the program's other failures and does not try. Reason: a process whose allocation fails is told so and decides; the figure still bounds the memory.

## Cost

The multiplier is the verb call, about 150,000 a day, 20 a second at peak. The plan's assumptions hold: one verb call in a hundred is a run, 1,500 a day, 0.2 a second at peak; a run makes 50 file calls. This part adds the *assumption* that a run lasts 2 s on the mean: a pandas start is 4,795,786,905 fuel, and the deadline probe's warm runs took under 0.1 s.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Places in use | per run | 0.2 a second × 2 s | 0.4 at peak, against `RUN_PLACES` of 16 on a 16-core host, an *assumption* |
| Memory of one run, worst | per place | 256 MiB of linear memory + 4 × 64 MiB at a text commit (part 4) + 4 MiB of windows + 1.3 MiB of handles (part 3) + 2 × 16 MiB kept by wasiverse + 2 × 16 MiB kept by the meter + 16 MiB of input | about 600 MiB |
| Memory of the process, worst | per process | 16 places × 600 MiB | about 9.4 GiB; 2.3 GiB at 4 cores |
| Memory, measured pandas run | per place | 96 MiB of linear memory, the least that ran (EXECUTED) | about 1.6 GiB at 16 places, all busy |
| Verb calls a run may make | per run | `verb_calls` | 10,000 at most; 50 at the assumption, 75,000 a day as the plan states |
| A charge | per file call that makes a verb | one comparison and one addition on the loop | 75,000 a day |
| `on_output` | per chunk of 64 KiB | one copy into the meter, under a lock | at most 2 × 16 MiB a run |
| After a stop | per run stopped | the statement in flight | 5 s on SQLite at most waiting for a lock; one commit's length on Postgres |

- **The plan's worst case falls from 64 GiB to about 9.4 GiB** at 16 cores: one place a core, not four, and 256 MiB a run, not 1 GiB.
- **A read never waits on a run.** A place is a count of the process, never a database lock, and only a run waits for one.
- **No lock and no transaction is held across a run.** Each verb commits on its own; a stop leaves at most one in flight, settled by its storage.
- **No designed scale cap.** Every figure bounds one run or the process; none bounds a corpus, a directory or a file. A host gives a run more through `shell_budgets`.

## Security

A program is code a caller wrote, run as that caller.

- **It cannot raise a figure.** vfs computes each before the run from the host's budgets and the line's ceilings; a program sends none, and a `cli` call only lowers.
- **What it can hold, and for how long**: one place, until its deadline and one settle; its linear memory up to `memory_bytes`; pending bodies up to `hold_bytes`; output up to `output_bytes` a stream; one verb in flight.
- **What it cannot escape**: a file call in flight (the outer deadline answers and cancels it), output written forever (the meter stops it), a tight loop (fuel and the epoch), input past the bound (refused before the run).
- **What one caller can do to others**: hold every place by sending runs at once, each for one deadline; others wait in order and are answered 124 at their own deadlines. No per-caller bound exists to stop it (decision 16).

## Tests

Each is written and seen failing before its code, counts or states, and reads no clock: a deadline is driven through the fake clock `vfs.deadline` names, or is `Deadline(at=-1.0)`. In `tests/programs/test_limits.py`, with no program's files:

- `test_a_runs_budget_is_the_file_systems_line_budgets`: `shell_budgets` of `fuel` 9e9, `verb_calls` 500, `module_memory_bytes` 128 MiB, `memory_bytes` 32 MiB, `output_bytes` 4,096 give each, `file_calls` 8,000 and `hold_bytes` 32 MiB; none gives decision 2's defaults.
- `test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline`: under a bound `ActiveLineBudget` with `verb_calls` 40, `fuel` 1e9 and an earlier deadline, each is taken; under one with higher figures, the file system's are.
- `test_memory_is_handed_at_most_at_wasiverses_ceiling`: `module_memory_bytes` of 8 GiB gives 4 GiB.
- `test_keywords_name_every_limit_and_the_meters_on_output`: the keys of `keywords(meter)` are `fuel`, `deadline_s`, `memory_bytes`, `output_bytes`, `max_file_calls`, `max_open_files`, `on_output`; with tools, `max_tool_calls` and `max_tool_request_bytes` too.
- `test_charge_counts_to_the_budget_and_the_call_past_it_is_edquot_and_stops_the_run`: `verb_calls` 3; three `None`, then `Errno.EDQUOT` and `stopped` set with `Stop.verb_calls`; a fifth call `EDQUOT` again.
- `test_output_past_the_budget_across_both_streams_stops_the_run_and_keeps_the_head`: `output_bytes` 100; chunks of 60 to stdout and 60 to stderr stop it, and the meter holds 60 and 60; a chunk with `cut=True` stops it too.
- `test_input_past_the_bound_is_refused_137_and_takes_no_place`: one byte more than `DEFAULT_STDIN_BYTES` answers `vfs.budget_exhausted` with the detail; exactly the bound and `None` answer `None`.
- `test_every_end_is_in_the_table_and_every_wasiverse_limit_string_has_an_end`: `set(ENDS) == set(End)`; "out of fuel", "deadline", "cancelled", "out of file calls" and "memory limit exceeded", the five limit strings of `error.rs:39-51`, each map to their end, and "stack overflow" to `trapped`; each status is the one `execution.py` reads from the kind.
- `test_answer_of_names_the_budget_and_its_size_and_keeps_what_was_written`: for each end, the kind, the status, the data and the line; a stop keeps the meter's bytes, an end of wasiverse's `Completed`'s.
- `test_within_returns_the_end_of_a_run_that_finishes`: a run on a thread's own loop answering a `Completed` before its deadline.
- `test_within_answers_at_the_deadline_without_waiting_for_the_run_to_settle`: a run on a thread's own loop that, cancelled, waits on an event the test sets only after `within` returns; `within` returns `Stop.deadline` while the event is unset; the run's task ends cancelled once it is set.
- `test_within_answers_at_the_meters_stop`: a charge past the count during the run; `Stop.verb_calls`, and the run cancelled.
- `test_a_cancel_of_within_cancels_the_run`.
- `test_a_caller_waits_for_a_place_in_order_and_is_answered_124_at_its_deadline`: `RunPlaces(1)` held; a second acquire with a passed deadline answers false; two waiters are served in arrival order on a release.
- `test_a_place_is_held_until_the_runs_task_ends`: after `within` answers a deadline, `PLACES`' held count stays 1 until the run's task ends, then 0.
- `test_a_run_ended_at_its_deadline_leaves_one_row_for_each_verb_it_started`: part 3's and part 4's `CallerFiles` over a file system in memory, its methods sent from a thread's own loop as a program's are, three writes, a policy holding the second's commit; at the deadline the first file is stored, the second and third are not, the call log holds one row for each verb started, the held one is cancelled, and no verb starts after the answer.

In `tests/programs/test_limit_runs.py`, through `wasiverse.run_async` with `caller_mount` and `within`, since no `exec` of a word exists before part 6:

- `test_awk_meets_each_limit_as_the_table_says`, marked `programs("awk")`: a loop past `fuel`, 137; the same past a passed deadline, 124; output written forever past `output_bytes`, 137 with the head kept; `getline` of one file past `verb_calls`, 137.
- `test_perl_meets_memory_and_open_files`, marked `programs("perl")`: 400 MiB at 256 MiB exits by itself; 40 opens at `OPEN_FILES` of 8 is the program's own errno and exit 0.
- `test_pandas_reads_a_csv_within_the_default_budget`, marked `programs("python")` and `slow`: `pd.read_csv` and a `groupby` exit 0 under `budget_for` of a default file system.

## Scope

In: `src/vfs/programs/limits.py` (every name of decision 1); `tests/programs/test_limits.py`, `tests/programs/test_limit_runs.py`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and its CI is the gate.

Out:

- The call of `run_async`, its keywords beyond decision 2's, the pool and its threads, the hop of a provider call to the file system's loop, the call of `stdin_refusal`, `acquire` and `release`, and the conversion of `Ended` and `RunEnd` to a `Run`: part 6.
- The call of `run_wasm_async` inside `within`, and a bound on a module's size: part 12.
- Which verbs the door serves and what a door call answers: part 13. If part 13 lets a program start a run, a run waiting for a place while holding one can wait on every place; part 13 decides how that is ruled out.
- A remaining count published by a line's host: choice 1.
- A per-caller bound on places: the 2026-12-09 draft.

## What the docs must say

- The docstrings of `limits.py` say each figure, what it is drawn from and how a host changes it, and the table of ends. They name no spec.
- `shell_budgets`' docstring on `AsyncVirtualFileSystem` gains one sentence in part 6's commit, the first a caller can see: the budgets also bound each program a word runs, with `module_memory_bytes` as its memory.

## Not checked

- `awk`, `jq` and `utils` were not run here; Python and Perl were.
- The JavaScript program has never been built here; its memory and fuel are not known.
- A compile into an empty cache under a deadline was not run; the first load was, from a warm compiled cache.
- The deadline probe ran on SQLite in memory, with the held verb held in a policy, not in a statement; a statement in flight on Postgres at a cancel was not run. That the call log keeps the cancelled verb's row was not checked.
- `max_tool_calls` and `max_tool_request_bytes` were not run.
- Memory was measured as the least `memory_bytes` that ran, not as a peak; the host process's own memory per run was not measured.
- The run's mean duration and the share of verb calls that are runs are *assumptions*.

## Choices to confirm

1. **What a run inside a line is handed.** The side taken: its caller's ceilings anew, with the line's deadline and the depth of `exec` bounding the whole (decision 4), as a script is. The other side hands what the line has left of each count and takes what the run spends from the line, which needs the line's host to publish its counts and take them back, a change of `src/vfs/shell/host.py` outside this part.
2. **One `fuel` for a line and a run.** The side taken: a run's fuel is the line's, so pandas work of more than about four reads like the probe's needs a host that raises `fuel`, which raises a line's too. The other side gives programs a figure of their own, a new keyword.
3. **What wasiverse's count is handed.** The side taken: 16 times `verb_calls`, so the verb count is the one a reading program meets (decision 8). The plan's choice 5 hands `verb_calls` itself, which ends a 625 MiB read on wasiverse's count with no errno before the verb count is reached.
4. **What a trap that is no limit answers.** The side taken: the program's failure, 134, with wasiverse's string (decision 23). The other side answers `vfs.internal`, which says vfs failed.

## One line

`limits.py` draws every figure of a run from the host's line budgets, lowered inside a line, bounds input at 16 MiB and runs at once at one a core, stops a run at its verb calls or its output, answers at its deadline while cancelling any file call in flight as a line does, and reads every end through one table of kinds, statuses and words.
