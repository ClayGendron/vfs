# Every library program returns to its slice

A draft, written on 2026-12-04 from the code review of the standing program table (`context/reviews/2026-12-04-the-shell-runs-the-standing-program-table-code-review.md`, H2). It is not reviewed, and nothing is built.

## The outcome wanted

No program of the shell's library runs more than a bounded amount of work between two returns from `Machine::step`. Each returns to the host within its slice however much it reads, writes or passes through a pipe, as the machine's loops already do.

## Builds on

- `io::checkpoint` in `crates/vfs-shell/src/machine/io.rs`, which ticks the slice and yields once it is spent; today only `crates/vfs-shell/src/machine/exec.rs` calls it, at its loops (lines 398, 676, 784, 902 at `74914029`).
- The `Sink` of `crates/vfs-shell/src/programs/pure.rs`, which writes a chunk of 4,096 bytes at a time and checkpoints at each flush; `seq` and `nl` use it since the review's answer.

## The problem

- No program in `crates/vfs-shell/src/programs/{text,grep,files,sed}.rs` or `mod.rs` calls `io::checkpoint`. A pipe write is charged and released, not counted as output, a loop iteration or a tick.
- Reproduction, driving `Machine::step` with `Limits { slice: 100, .. }` over an empty reference host: `printf %08000000d 0 | cat | sort | wc -c` and `printf %08000000d 0 | tr 0 1 | wc -c` each finish in one step, 8,000,000 bytes through each pipe without one return to the host. `seq 1 2000000 | wc -l` takes 37 steps.
- Each older program is bounded by its input, so its work ends; the gap is the slice, which a host uses to stay responsive and to cancel. On the vfs host the WebAssembly fuel and epoch deadline still bound the line.

## Decisions

### 1. Every program that writes or reads in a loop checkpoints once per chunk it moves.

`Prog::out` and `Prog::stdin_chunk` are the two places every byte passes; a checkpoint after each is one change that covers every program, and the cost is one tick per chunk.

### 2. A law pins it.

`crates/vfs-shell/tests/laws.rs` gains a case per family (`cat`, `tr`, `sort`, `grep`, `sed`, `head`, `tail`) that drives a pipe of a few megabytes with a slice of 100 and asserts more than one step, counted, never timed.

## Tests

- The law above, seen failing for each program before the change.
- The existing corpus and `known_failures.txt` unchanged.

## Scope

`crates/vfs-shell/src/programs/mod.rs` (`Prog::out`, `Prog::stdin_chunk`), and the laws.

## Not checked

Whether a checkpoint per chunk changes the request keys a line asks; it should not, since a checkpoint asks nothing.

## One line

Every library program hands control back to its host within its slice, as `seq` and `nl` now do.
