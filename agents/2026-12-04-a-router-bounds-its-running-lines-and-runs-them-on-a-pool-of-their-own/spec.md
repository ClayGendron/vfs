# A router bounds the lines it runs at once, and runs their slices on a pool of their own

A draft, split on 2026-12-04 from [the line's verb budget](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md), whose decisions 4 and 5 it carries; that spec's first landing built decisions 1 to 3. Made buildable on 2026-12-09; it is not reviewed. Status on 2026-12-09: built on the branch `wt/pool` from `ef54e115`. Built: decisions 1 to 12, every test of the section "Tests", and the budgets table, the router's docstring and the cancellation page. Not built: the per-caller bound of "Known limit", and a counted measurement of the default at the reference deployment. Not checked: Postgres and SQLite engine legs, since the bound adds no statement and a waiting line sends none.

## The outcome wanted

One caller's lines can delay only other lines, never another caller's verbs, and a router runs at most a declared number of lines at once, each one beyond it waiting for its turn under its own deadline.

## Builds on

The verb budget and the host-level budgets of [the first landing](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md) (built on 2026-12-04): `AsyncVirtualFileSystem(shell_budgets=...)` holds every budget of a line by name, and `cli(..., limits=...)` may only lower one. The offload pool of `src/vfs/offload.py`: one `ThreadPoolExecutor` for the process, `OFFLOAD_WORKERS` threads, `os.cpu_count()`. [A shell line has one admission budget and one terminal outcome](../2026-11-22-shell-runtime-termination/spec.md), whose deadline work is built: `src/vfs/shell/host.py` awaits the machine's construction, every slice and every verb through one helper, `_within(deadline, work)`; a deadline already past starts nothing and answers 124 through `_timed_out()`; the machine is built on a worker through `call_offloaded`. The wait for a turn goes through the same helper, so it is bounded by the same deadline and ends the same way.

## The problem

- A slice of the machine that cannot yield (a pattern match, a long arithmetic chain) holds a worker of the shared pool until its fuel slice ends. The second structural review measured 32 lines at once, each in a slow pattern match, making a concurrent `echo hi` wait 6.0 seconds while reads and writes beside them stayed under 150 ms (`agents/2026-11-21-the-shell-speaks-bash/reviews/structural-review-2.md`, finding 1). Reads and writes stayed fast because most verbs run on the loop; grep's verify stage, rebuild's stages, glob judging and edit's matching take the same pool, so a verb that offloads waits behind the lines too.
- Nothing bounds how many lines run at once on one router. Each may hold 256 MiB of module memory (`MODULE_MEMORY_BYTES`), 64 MiB of machine memory (`memory_bytes`), 128 MiB of open bodies on the host (`READING_BYTES`) and 16 MiB of output.

## Decisions

1. The shell's construction and steps run on a pool of their own, `shell_pool()` in `src/vfs/offload.py`, beside `offload_pool()`, so a line can delay only other lines and never a verb that offloads. A program the host runs (`find`, `grep -r`, `search`, a long `--files-from` list) is verb work and keeps the offload pool.
2. A router admits at most `shell_budgets["lines"]` lines at once; a line past the bound waits for its turn under its own deadline, and a line whose deadline passes while it waits ends with status 124 and `timeout`, having sent no request and made no machine.
3. `lines` is a host-level budget only: a `cli` call that names it is `invalid`, since one caller's line cannot choose how many others run.
4. Decided 2026-12-09: the shell pool's size is `os.cpu_count()`, the named constant `SHELL_WORKERS` beside `OFFLOAD_WORKERS`, read once at import as that one is. Its threads are named `vfs-shell`. A forked child forgets the inherited shell pool and makes its own on its first hop, in the same fork hook that forgets the offload pool. Reason: a slice is CPU work that releases the GIL, so more workers than cores only oversubscribes, as the offload pool's width measurement found.
5. Decided 2026-12-09: the bound is per router. The pool is per process; the bound is the router's, an `asyncio.Semaphore` the router makes at construction from `shell_budgets["lines"]`. Two routers in one process each admit their own lines and share the pool's workers. Reason: the budgets are already the router's, set once by its host, and a router is the unit a host configures.
6. Decided 2026-12-09: the default of `lines` is four a core, `RUNNING_LINES = 4 * SHELL_WORKERS` in `src/vfs/shell/host.py`. Reason: a line spends most of its life awaiting verbs on the loop and not holding a worker, so more lines than workers is right. The figure is a starting point, and a counted measurement at the reference deployment replaces it.
7. Decided 2026-12-09: `lines` is a count from 1. `shell_budgets={"lines": 0}` or a negative value raises `ValueError` at construction, where every other host budget is validated, since a router that admits no line would answer every `cli` call 124 after its deadline. `vfs.shell.host.BUDGETS` stays the budgets of one line; `HOST_BUDGETS` is `BUDGETS` and `lines`.
8. Decided 2026-12-09: the wait holds nothing. A line takes its turn after its arguments are checked and before its machine is made, so a waiting line holds no worker, no machine and no memory beyond its arguments, and sends no request. The wait counts against the line's deadline only, never against its fuel or its verb budget.
9. Decided 2026-12-09: the turn is released on every way a line ends: success, a refusal at construction, a budget, the deadline, a cancel by the caller, and an exception out of a verb. The release is one `finally` around everything after the turn is taken.
10. Decided 2026-12-09: the admission is fair in arrival order. `asyncio.Semaphore` wakes its waiters first in, first out, and a waiter cancelled or timed out leaves the queue without taking a turn.
11. Decided 2026-12-09: a nested line takes no second turn. The machine cannot start a line: `cli` is no program of the shell and no program the host runs calls it. A line can be nested only by a custom router whose verb calls its own `cli`, or a custom program that calls `cli` on the router it is handed. Such a line runs on the turn of the line it is nested in: the turns a task holds are kept in a context variable, and a line whose router's turn is already held by its context does not wait for another. Without this, a nested line at a bound of one would wait for the turn its own caller holds until the outer deadline ended both.
12. Decided 2026-12-09: `vfs.shell.run_line` takes the turns as an optional `turns` semaphore. With none, as before, a line it runs waits for no turn; the router always passes its own.

## Known limit

One caller may hold every turn of a router: a caller who sends `lines` lines at once makes every other caller's line wait for one of them to end, up to its own deadline. The bound protects the process, not one caller from another. The future direction is a per-caller bound beside the router's, keyed by the authority's principal; it is not built.

A router used from two event loops, one after the other or at once, is not supported by the bound: the semaphore binds to the first loop that waits on it, and a line on another loop that must wait for a turn raises `RuntimeError` instead of answering. The router's mount lock binds the same way, so a router is already one loop's.

A task that a verb starts from inside a line inherits that line's held turn through its context, so a line such a task runs later takes no turn of that router. No storage in the tree starts a task that runs `cli`.

## What is known

- The shell's pool size and the line bound are not measured. At the reference deployment's peak of about 20 verb calls a second, with search under a tenth and `cli` a share of the rest not yet measured, a bound of a few lines a core keeps a line's wait short; the default is to be measured by a counted test of how many lines hold the pool at once, not by seconds.
- A line's wait for its turn does not count against its fuel or its verb budget; it counts against its deadline, which crosses absolute, as the offload pool's first law states.

## Tests

In `tests/shell/test_lines.py` and `tests/test_offload.py`, counting and never timing:

- `lines + 1` lines held at a verb find exactly `lines` machines made, and the last is made once one of them ends.
- a line past the bound whose deadline passes while it waits makes no machine, sends no request and ends 124.
- after a line that holds the only turn ends in each way of decision 9, the line waiting behind it runs.
- waiters take the turn in the order they arrived.
- a verb that offloads (grep's verify stage) returns while every shell worker is held, counted by the hops it made: at least one on the offload pool, none on the shell pool.
- a line's construction and every slice hop to the shell pool, none to the offload pool.
- a nested line at a bound of one runs on its caller's turn.
- `lines` named in `cli` is `invalid`; `lines` of 0 or less at the router is a `ValueError`; two routers each admit their own lines.
- a forked child makes its own shell pool.

## Scope

`src/vfs/offload.py`, `src/vfs/shell/host.py`, the router's `shell_budgets` in `src/vfs/base.py`, `documentation/reference/shell.md`, and `documentation/maintainers/cancellation.md`.

## One line

Lines wait for lines, and nothing else waits for a line.
