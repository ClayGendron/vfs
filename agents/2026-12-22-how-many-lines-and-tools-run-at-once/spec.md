# How many lines and tools run at once

Written on 2026-12-22 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs`. Decisions 1 to 4 are taken and built on that branch. The limit for programs under "Choices to confirm" is a draft, and nothing of it is built. The measurements are [what a place costs](probes/results.md) and [what it costs when a line runs Python, JavaScript or Perl](probes/wasiverse/results.md).

## The outcome wanted

A host can tell how many lines and tools to run at once from two numbers it knows. No number of agents makes lines and tools wait for each other until they time out. A program that computes does not slow the reads beside it.

## Builds on

- [The tool design](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/spec.md), built on this branch.

## Terms

- **Shell turn**: room for one shell line to run. A file system has four for each core unless its host says otherwise (`lines` of `shell_budgets`), so 16 on the machine measured.
- **Tool place**: room for one plain tool, one written with `def`, to run on a thread. A file system has 32 (`tool_places`).
- The measurements call both of them slots.
- **Program**: Python, JavaScript or Perl run in WebAssembly from a snapshot, by a tool a host writes.

## What the measurements say

- **A place is held for a short time, so few are held at once.** Sixteen agents that pause 5 s between calls held 0.06 shell turns on average and 2 at most. A hundred and sixty held 2.8 on average.
- **A core gives out before turns do.** One process ran about 30 lines a second at 16 turns and 37 at 64. More processes are what add lines: two ran 58 and three ran 78.
- **A slow tool is what fills places.** A hundred and sixty agents that call a tool of 2 s waited 3.5 s for a place at 32 of them, and 0.01 s where the tool was written with `async def`.
- **The number needed is a product.** The places held at once are the calls that start in a second times the seconds each one holds its place.
- **More turns than a machine serves slow everyone.** With 64 callers that never pause, a plain read beside them took 132 ms at 16 turns and 929 ms at 64, p95.

## Decisions

Each was decided and built on 2026-12-22.

1. **Lines and tools cannot wait for each other for good.** Lines that start plain tools wait for places, and tools that start lines wait for turns. With every turn and every place taken by such calls, nothing moved until a deadline passed: 47% of the calls of 128 agents timed out, and 95% at 192. A plain tool's call now has one turn of its own for the lines it starts, and a line has one for the lines of the `async` tools it starts. A line that finds no shared turn takes whichever comes first. The same measurement on the finished change lost none of 674 calls at 128 agents and none of 742 at 192 (`92afcdad`).
2. **The lines one tool starts at once are bounded, whether a line or `exec` started the tool.** Before, a tool that a line started could start any number of lines side by side; 201 were seen. Now they run on the shared turns and the one of the tool's own (`92afcdad`).
3. **A tool that starts two plain tools at once does not wait for itself.** A plain tool lends its place to a plain tool it starts, one at a time. The second waited for one of the file system's places alone, so with all 8 places taken by such tools, all 8 calls timed out. It now waits for the lent place too and takes whichever comes first (`a3aaa73a`).
4. **A host sets how many plain tools run at once,** with `tool_places` on `AsyncVirtualFileSystem` and `VirtualFileSystem`. The default stays 32, and the default of 16 turns stays, since both are far above what sixteen agents hold. The guide to tools gives the product above, and says that a tool that waits on a network is written with `async def` (`888389ad`).

## The problem left

A turn held by a program is not a turn held by a line. `echo` holds one for 5 ms. Python from a snapshot with its standard library takes about 300 ms to open and Python with 90 libraries about 650 ms, all of it work for a core. Sixteen callers that never pause got 10 lines a second of the first and 4 of the second, and the plain reads of four other callers rose from 16 ms to 191 ms and 626 ms. With at most three programs at once the lines a second stayed the same, 9.6 and 4.0, and the reads fell to 11 ms and 44 ms.

Two causes are in wasiverse 0.1.0: each open reads and hashes the program's file whole, and each copies the whole snapshot. A third is an order: where wasiverse starts its engine before vfs starts its own, every later run of wasiverse in that process raises.

## Scope

In: the limits on lines and tools, and their documentation. Out: the engine of the shell, wasiverse, and a schedule that puts one caller before another.

## Not checked

- A database on another machine, and an engine other than Postgres 16.
- A container whose processor limit is below its machine's cores: `lines` counts the machine's.
- A program that computes for seconds, or that calls back into vfs from inside.

## Choices to confirm

1. **Whether programs have a limit of their own.** Recommended: yes, one less than the cores, set by the host beside `tool_places` and named by the tool that runs a program. The other side is a host's own semaphore in its tool, which works today and which each host has to think of.
2. **Whether vfs starts its engine before a tool can start another.** Recommended: yes, as the first tool is added, which costs the start of the engine once in a process that may never run a line.

## One line

The places held at once are the calls a second times the seconds each holds one; lines and tools no longer freeze each other, and programs that fill a core still want a smaller limit of their own.
