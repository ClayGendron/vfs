# A router bounds the lines it runs at once, and runs their slices on a pool of their own

A draft, split on 2026-12-04 from [the line's verb budget](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md), whose decisions 4 and 5 it carries; that spec's first landing built decisions 1 to 3. It is not reviewed, and nothing is built.

## The outcome wanted

One caller's lines can delay only other lines, never another caller's verbs, and a router runs at most a declared number of lines at once, each one beyond it waiting for its turn under its own deadline.

## Builds on

The verb budget and the host-level budgets of [the first landing](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md) (built on 2026-12-04): `AsyncVirtualFileSystem(shell_budgets=...)` holds every budget of a line by name, and `cli(..., limits=...)` may only lower one. The offload pool of `src/vfs/offload.py`: one `ThreadPoolExecutor` for the process, `OFFLOAD_WORKERS` threads, `os.cpu_count()`. The driver of `src/vfs/shell/host.py`, which runs each construction and each `step` of the machine on that pool through `call_offloaded`. [A shell line has one admission budget and one terminal outcome](../2026-11-22-shell-runtime-termination/spec.md), active and not built, which owns the driver, worker lifecycle and the deadline across a queue; its first decision creates the line's control before work is submitted, which is where a wait for a turn belongs.

## The problem

- A slice of the machine that cannot yield (a pattern match, a long arithmetic chain) holds a worker of the shared pool until its fuel slice ends. The second structural review measured 32 lines at once, each in a slow pattern match, making a concurrent `echo hi` wait 6.0 seconds while reads and writes beside them stayed under 150 ms (`agents/2026-11-21-the-shell-speaks-bash/reviews/structural-review-2.md`, finding 1). Reads and writes stayed fast because most verbs run on the loop; grep's verify stage, rebuild's stages, glob judging and edit's matching take the same pool, so a verb that offloads waits behind the lines too.
- Nothing bounds how many lines run at once on one router. Each may hold 256 MiB of module memory (`MODULE_MEMORY_BYTES`), 64 MiB of machine memory (`memory_bytes`), 128 MiB of open bodies on the host (`READING_BYTES`) and 16 MiB of output.
- The termination spec reports that the `slice` limit has no effect in the product, because the WebAssembly build replaces the operation counter with its fuel probe; only `fuel_slice` decides how long a slice holds a worker.

## Decisions

1. The shell's construction and steps run on a pool of their own, `shell_pool()`, beside `offload_pool()`, so a line can delay only other lines and never a verb that offloads.
2. A router admits at most `shell_budgets["lines"]` lines at once; a line past the bound waits for its turn under its own deadline, and a line whose deadline passes while it waits ends with status 124 and `timeout`, having sent no request.
3. `lines` is a host-level budget only: a `cli` call that names it is `invalid`, since one caller's line cannot choose how many others run.

## What is known

- The shell's pool size and the line bound are not measured. At the reference deployment's peak of about 20 verb calls a second, with search under a tenth and `cli` a share of the rest not yet measured, a bound of a few lines a core keeps a line's wait short; the default is to be measured by a counted test of how many lines hold the pool at once, not by seconds.
- A line's wait for its turn must not count against its fuel or its verb budget; it counts against its deadline, which crosses absolute, as the offload pool's first law states.
- A forked child must make its own shell pool, as `_forget_pool` does for the offload pool.

## Tests

A counted test holds `lines + 1` lines at a barrier and finds exactly `lines` running; a line past the bound whose deadline passes while it waits sends no request and ends 124; a verb that offloads returns while every shell worker is held, counted by the hops it made.

## Scope

`src/vfs/offload.py`, `src/vfs/shell/host.py`, the router's `shell_budgets`, and the termination spec's line control, which this lands after or beside.

## Choices to confirm

The line bound's default; the shell pool's size; whether the bound is per router or per process, since the pool is per process.

## One line

Lines wait for lines, and nothing else waits for a line.
