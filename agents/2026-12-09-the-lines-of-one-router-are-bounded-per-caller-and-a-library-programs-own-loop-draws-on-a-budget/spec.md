# The lines of one router are bounded per caller, and a library program's own loop draws on a budget

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `363b6a41`. It was found while building the shell of 0.1.0 ([the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), landings 1, 3 and 8 and their reviews) and is not needed for 0.1.0.

## The outcome wanted

One caller cannot hold every running line of a router. A router answers a line from any event loop with a `Run`, never a raw `RuntimeError`. A task a verb starts inside a line takes its own turn. A loop inside a library program is bounded on the reference host as on the vfs host. A deadline that fires during the module's first compile frees its worker. The test that rebuilds the module does not.

## Builds on

- [A router bounds its running lines](../2026-12-04-a-router-bounds-its-running-lines-and-runs-them-on-a-pool-of-their-own/spec.md), built; its "Known limit" section states the three limits of the bound this spec takes.
- [Shell runtime termination](../2026-11-22-shell-runtime-termination/spec.md), built in part.

## What the code does today

| Fact | How it is known |
|---|---|
| A router's bound is one `asyncio.Semaphore` of `lines` turns, by default four a core. Any caller takes any turn. | READ, `src/vfs/shell/host.py:102-111`, `:335-338`, `:293-305`. |
| The semaphore binds to the first loop that waits on it; a contended line on another loop raises `RuntimeError`. The router's docstring says so. | READ, `src/vfs/base.py:272`; the router spec's known limit; the review of landing 8, L1 (EXECUTED there). |
| A line marks its held turn in the context variable `_HELD`; a task created inside the line copies the context and so runs a later line on that turn. | READ, `host.py:216`, `:293-305`; the router spec's known limit. |
| `Limits` has no field that counts work inside a library program; programs reach a checkpoint only on output, a flush or a chunk of standard input. A loop between two checkpoints is bounded on the vfs host by the module's fuel and the line's deadline, and on the native reference host by nothing. | READ, `crates/vfs-shell/src/machine/mod.rs:45-62`; `crates/vfs-shell/src/programs/mod.rs:152`, `:210`; `crates/vfs-shell/src/programs/pure.rs:75`. |
| `uniq -f` with a huge count looped over every field count before its fix; the loop now ends at the end of the line. | READ, `crates/vfs-shell/src/programs/text.rs:1541-1549`; the merge `363b6a41`. |
| The machine is made on a shell worker by `_started`. The first in a process compiles the module inside a `OnceLock`, with no check of the deadline. A deadline that fires cancels the await, and the worker compiles on to the end. | READ, `src/vfs/shell/host.py:455`, `:530-532`; `crates/vfs-core/src/shell_binding.rs:347-360`, `:394-407`. |
| `module_laws.rs` builds the module with a nested `cargo build --release --target wasm32-unknown-unknown` into `target/module-laws`, once for its file, beside the copy `crates/vfs-core/build.rs` builds into its own `OUT_DIR`. | READ, `crates/vfs-shell-wasm/tests/module_laws.rs:24-48`; `crates/vfs-core/build.rs:25-50`. |

## The problem

At the reference deployment's 20 verb calls a second at peak, the top 1% of identities issue 10 to 20% of calls. One such caller that sends `lines` lines at once makes every other caller's line wait up to its deadline. The bound protects the process, not one caller from another. A library program that loops on the reference host has no stop, so a law run there can hang the test run; the `uniq -f` case did. A cold compile under a short deadline holds one of `SHELL_WORKERS` threads for the length of the compile.

## Decisions

1. **Each router keeps a per-caller bound beside its `lines`, keyed by the authority's principal.** The default is half of `lines`, at least 1; a host sets it as `lines_per_caller`. Reason: the router spec's stated direction.
2. **The router's turns are made per event loop.** A router holds one semaphore per running loop, in a mapping keyed by the loop. Reason: a router built in one `asyncio.run` and used in the next is how a script and a test both use it.
3. **A verb's tasks run with `_HELD` cleared.** The host wraps each verb call in a context copied with `_HELD` empty. Reason: a turn is the line's, not its tasks'.
4. **`Limits` gains `program_steps`, counted by a `Prog::tick` that each loop over input lines or fields calls once a turn, and spent ends the line 137 with its name.** Reason: the reference host has no fuel, and every law runs there.
5. **The first compile is made before the first line, at import of the shell host on a worker of its own, and a line waits for it under its deadline without holding a shell worker.** Reason: the compile cannot be stopped midway; moving it off the shell pool frees the pool.
6. **`module_laws.rs` reads the module the binding embeds, through a `vfs-shell-wasm` build script output, and builds nothing itself.** Reason: one build of the module, not two.

## Cost

Decision 1 adds a mapping from principal to count per router, bounded by the callers with a line running, at most `lines` entries. Decision 4 adds one counter increment per line of input a program reads: per verb call, in proportion to what it reads.

## Tests

- `tests/shell/test_lines.py`: a caller at its per-caller bound waits while another caller's line runs at once; a router used under two `asyncio.run` calls answers each contended line with a `Run`; a task a verb starts runs its line on a turn of its own.
- `crates/vfs-shell/tests/laws.rs`: a `uniq -f` over a long line with `program_steps` of 100 ends 137 on the memory host.
- `tests/shell/test_host.py`: a line under a deadline that passes during the first compile leaves `SHELL_WORKERS` free workers when it returns, counted by the pool's queue.

## Scope

In: `src/vfs/shell/host.py`, `src/vfs/base.py`, `src/vfs/offload.py`, `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell/src/programs/`, `crates/vfs-core/src/shell_binding.rs`, `crates/vfs-shell-wasm/tests/module_laws.rs`. Out: the termination items of [a line that is ended is ended everywhere](../2026-12-09-a-line-that-is-ended-is-ended-everywhere/spec.md).

## Not checked

- The two tests once said to depend on the 30-second default under load, `test_a_refusal_repeated_in_a_loop_is_kept_once` and `test_the_facts_a_line_keeps_are_bounded_and_the_rest_counted`, no longer depend on the 30-second default: both run under `Deadline.never()` (`tests/shell/test_host.py:1340`, `:1347`), built by landing 1.
- How long `module_laws.rs` takes; no cargo was run.
- No line was run in writing this spec.

## Choices to confirm

1. **The per-caller default.** Side taken: half of `lines`. A host-set bound is the other side; both are additive.
2. **Where the first compile runs.** Side taken: a worker of its own at import. The other side is to keep it on the shell pool and document the held worker.

## One line

No caller holds a router's every turn, no loop goes unbounded on any host, and no worker is held by a compile its line no longer waits for.
