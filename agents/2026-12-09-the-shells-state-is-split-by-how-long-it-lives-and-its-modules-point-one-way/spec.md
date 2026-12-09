# The shell's state is split by how long it lives, and its modules point one way

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `39bc44e7`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and is not needed for 0.1.0. The two readings disagree on whether this is needed; the disagreement is recorded as the first choice.

## The outcome wanted

A value that lives for the shell, a value that lives for one command or one word, and a value that lives for the line are in three different structures, and a fork copies only the first. The crate's modules depend in one direction and a test holds it.

## What the code does today

| Fact | How it is known |
|---|---|
| `Shell` in `crates/vfs-shell/src/machine/shell.rs:276` has 44 public fields: variables, functions, descriptors and options beside per-statement flags such as `in_condition`, `top_level`, `defer_writes` and `piped`. `fork` clones all and clears some; callers clear `loop_depth` and `in_condition` by hand at four sites. | READ |
| `Hub` in `machine/io.rs:25` has 27 public fields: transport, output, budgets, writers, jobs, and `last_sub_status` and `sub_depth`, which belong to one shell and sit on the value every fork of the line shares. Both fields predate this pull request. | READ |
| No script was found whose answer differs from bash because of the two shared fields: `x=$(false) \| y=$(true); echo ${PIPESTATUS[@]}` prints `1 0`. | EXECUTED at `39bc44e7`, one script |
| The doc of `crates/vfs-shell/src/lib.rs` says the crate has three parts that point one way. There are five modules; `machine`, `programs` and `manuals` import each other. | READ |
| `REFUSED`, the table of words the shell refuses, is in `syntax/parser.rs`, whose module doc says nothing there knows how a tree runs. `pattern.rs`, `regex.rs` and `printf.rs` are kernels with no interpreter state and sit under `machine/`. | READ |
| `_Host` in `src/vfs/shell/host.py` holds verb metering, the open-file cache, the host-program runner, the evidence kept for a line, the dispatch of requests and the error mapping; the file is 973 lines under a ceiling of 1,000. | READ, the second reading |
| Nothing holds a size ceiling or a layer order on the Rust crates, as `tests/lint/test_code_shape.py` does for Python. Seven Rust files are between 1,946 and 3,044 lines. | READ |
| brush passes an `ExecutionParameters` value down; mvdan/sh keeps such state in fields of its runner. brush's `interp.rs` holds the same concerns `machine/exec.rs` does. | READ, the first reading's sources |

## The problem

Flags that belong to one command are stored on the shell and restored by hand, so a fork inherits what its caller forgot to clear. A crate with no rule on its modules grows the cycles its own doc denies.

## Decisions

1. **The doc of `lib.rs` says what the module graph is.** This is a correction and lands at once.
2. **`last_sub_status` and `sub_depth` move from `Hub` to the shell they belong to.**
3. **`REFUSED` is checked by a pass after the parse, in the machine.** The parser knows grammar only.
4. **`host.py` splits by concern**, the budget policy and the line driver into modules of their own, before it reaches its ceiling.
5. **A test in `crates/vfs-shell/tests/source_rules.rs` holds the module order the crate decides on.**

## Choices to confirm

- **Whether `Shell` is split into a persistent state and a context passed down.** The first reading makes no move: prior art is split, and no defect was shown. The second ranks it high. This spec takes the split only for the per-statement flags a fork must not inherit, and only once a script shows a fork inheriting one wrongly.
- **Whether the crate is made acyclic** (a `protocol` module with no dependency on the machine, a `cli` module for the option reader and manuals, programs handed to the machine as a table) or the cycle between `machine`, `programs` and `manuals` is accepted and written down. Modules of one Rust crate may import each other; the cost of the cycle is to a reader, not to the build.
- **Whether the large files are split.** The first reading keeps `exec.rs`, `expand.rs`, `parser.rs` and `sed.rs` whole, each one thing that is large. The second splits all seven. The program files split under [a command of the shell is one row and one file](../2026-12-09-a-command-of-the-shell-is-one-row-and-one-file/spec.md) either way.

## Tests

- The corpus passes unchanged.
- The module-order test fails on an import against the order.
- A script, if one is found, in which two stages of a pipeline each read the status of their own substitution.

## Scope

In: `crates/vfs-shell/src/lib.rs`, `machine/shell.rs`, `machine/io.rs`, `syntax/parser.rs`, `src/vfs/shell/host.py`, `crates/vfs-shell/tests/source_rules.rs`. Out: anything that changes what a line prints.

## Not checked

- Which of the 44 fields a fork inherits and should not; the second reading names `pending_outputs`, `local_options`, `break_status` and `defer_writes`, and none was run.

## One line

Three lifetimes, three structures; one direction, one test.
