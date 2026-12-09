# The shell's state is split by how long it lives, and its modules point one way

A draft, written on 2026-12-09 and aligned with the design decisions for pull request 127. It was checked against the work branch at `e8942dfc`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and lands on pull request 127 before merge.

## The outcome wanted

A value that lives for the shell, a value that lives for one command or one word, and a value that lives for the line are in three different structures, and a fork copies only the first. The crate's modules depend in one direction, monolithic modules are split by noun and stage, and tests hold both the module graph and file-size ceilings.

## What the code does today

| Fact | How it is known |
|---|---|
| `Shell` in `crates/vfs-shell/src/machine/shell.rs:276` has 44 public fields: variables, functions, descriptors and options beside per-statement flags such as `in_condition`, `top_level`, `defer_writes` and `piped`, plus three dead fields (`hashed`, `in_funsub`, `next_fd`). `fork` clones all and clears some; callers clear `loop_depth` and `in_condition` by hand at four sites. | READ |
| `Hub` in `machine/io.rs:25` has 27 public fields: transport, output, budgets, writers, jobs, and `last_sub_status` and `sub_depth`, which belong to one shell and sit on the value every fork of the line shares. Both fields predate this pull request. | READ |
| `Prog.sh` is public, allowing programs and helpers to reach into `Shell` directly, and `Stat`/`List`/`Read` calls in `builtins.rs:1621` (`is_directory`) and `expand.rs` (`is_dir`, `exists`) bypass `sync_path`. | READ, the first reading (`L1`) |
| No script was found whose answer differs from bash because of the two shared fields: `x=$(false) \| y=$(true); echo ${PIPESTATUS[@]}` prints `1 0`. | EXECUTED at `39bc44e7`, one script |
| The doc of `crates/vfs-shell/src/lib.rs` says the crate has three parts that point one way. There are five modules; `machine`, `programs` and `manuals` import each other. | READ |
| `REFUSED`, the table of words the shell refuses, is in `syntax/parser.rs`, whose module doc says nothing there knows how a tree runs. `pattern.rs`, `regex.rs` and `printf.rs` are kernels with no interpreter state and sit under `machine/`. | READ |
| `_Host` in `src/vfs/shell/host.py` holds verb metering, the open-file cache, the host-program runner, the evidence kept for a line, the dispatch of requests and the error mapping; the file is 973 lines under a ceiling of 1,000. | READ, the second reading |
| Nothing holds a size ceiling or a layer order on the Rust crates, as `tests/lint/test_code_shape.py` does for Python. Seven Rust files are between 1,946 and 3,044 lines. | READ |
| brush passes an `ExecutionParameters` value down; mvdan/sh keeps such state in fields of its runner. brush's `interp.rs` holds the same concerns `machine/exec.rs` does. | READ, the first reading's sources |

## The problem

Flags that belong to one command are stored on the shell and restored by hand, so a fork inherits what its caller forgot to clear. A crate with no rule on its modules grows the cycles its own doc denies and multi-thousand-line monoliths.

## Decisions

1. **Split `Shell` into persistent `ShellState` (cloned by `fork()`) and per-command `ExecFrame` (passed down, never cloned by `fork()`), and remove the dead fields (`hashed`, `in_funsub`, `next_fd`).**
2. **Decompose `Hub` into private sub-structs (transport, output, budgets, writers, jobs) and move `last_sub_status` and `sub_depth` to per-shell state.**
3. **Encapsulate `Prog.sh` and funnel `Stat`/`List`/`Read` through one `sync_path`-guarded helper**, fixing unsynced reads in `builtins.rs` and `expand.rs`.
4. **`REFUSED` is checked by a pass after the parse, in the machine.** The parser knows grammar only.
5. **Split `src/vfs/shell/host.py` by concern into focused collaborators**: `budgets.py` (`ShellBudgets`), `OpenFileCache`, `ProgramRunner`, and `RefusalLog`.
6. **Break the 3-way Rust module cycle (`machine <-> programs <-> manuals`) into an acyclic module graph** and update `lib.rs` to state the exact graph.
7. **Split all seven monolithic Rust files by noun or stage**: `builtins.rs`, `exec.rs`, `sed.rs`, `parser.rs`, `expand.rs`, `text.rs` and `files.rs`.
8. **Add both an acyclic module-layer check and a Rust file-size baseline check to `crates/vfs-shell/tests/source_rules.rs`**, matching `tests/lint/test_code_shape.py`.

## Tests

- The corpus passes unchanged.
- The module-order test fails on an import against the declared layer order, and the size-baseline test fails when a Rust file exceeds its ceiling.
- A test verifies that `sync_path` runs before `Stat`/`List`/`Read` on buffered deferred writes.
- A script in which two stages of a pipeline each read the status of their own substitution.

## Scope

In: `crates/vfs-shell/src/`, `crates/vfs-shell/tests/source_rules.rs`, `src/vfs/shell/{host,budgets}.py` and new collaborator modules. Out: anything that changes what a line prints.

## Not checked

- Which of the 44 fields a fork inherits and should not; each field is audited as it moves into `ShellState` or `ExecFrame`.

## One line

Three lifetimes, three structures; one direction, one test.
