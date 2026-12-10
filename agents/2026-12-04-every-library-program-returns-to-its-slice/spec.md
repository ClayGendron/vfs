# Every library program returns to its slice

A spec written on 2026-12-04 from the code review of the standing program table (`context/reviews/2026-12-04-the-shell-runs-the-standing-program-table-code-review.md`, H2). Built on 2026-12-09: `Prog::out` checkpoints after each write and `Prog::stdin_chunk` after each chunk it returns, in `crates/vfs-shell/src/programs/mod.rs`. The law `every_library_program_hands_control_back_within_its_slice` in `crates/vfs-shell/tests/laws.rs` drives 8,000,000 bytes from `printf` into `cat`, `tr`, `sort`, `grep`, `sed`, `head` and `tail` with a slice of 100 and asserts more than one step for each; before the change all seven ran in one step. Built on 2026-12-09 after the code review: a here-string or here-document reaches a program a pipe's worth (64 KiB, `io::PIPE_CAPACITY`) at a time, and the law `a_program_reading_a_here_string_hands_control_back_within_its_slice` feeds the same seven families, and `cat` from a here-document, 8,000,000 bytes with a slice of 10 and asserts more than two steps beyond the assignment alone; before the change each took the assignment's one step. Run: `cargo test --release -p vfs-shell -p vfs-shell-wasm`, the corpus and `known_failures.txt` unchanged.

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

### 3. A here-string or here-document is handed out a pipe's worth at a time.

Decided 2026-12-09: the `Fd::Buffer` arm of `Prog::next_stdin_chunk` returns at most `io::PIPE_CAPACITY` bytes per call. Reason: the buffer arm returned its whole rest in one chunk, so a program reading megabytes from `<<<` ticked the slice once; a pipe already hands out 64 KiB at a time, and the outcome covers every input.

### 4. The checkpoint in `Prog::out` is defence in depth, not pinned by a test.

Decided 2026-12-09: no library program writes more than a bounded number of times per chunk it reads, or per host request it makes, so removing the `out` checkpoint leaves every law green. Checked by reading every `prog.out` call site: `cat`, `tee`, `tr`, `sort`, `uniq`, `cut`, `wc`, `head` and `tail` in `programs/text.rs` write once per chunk read or once per operand; `grep` writes once per file in `programs/grep.rs`; `sed` reads its whole input and writes once in `programs/mod.rs`; `ls`, `cp`, `mv`, `rm -v` and `mkdir -v` in `programs/files.rs` write once per host request, and each request returns to the host; `basename`, `dirname` and the other one-shot programs of `programs/pure.rs` write once; `seq` and `nl` write through the `Sink`, which checkpoints at each flush of its own. The checkpoint stays: it costs one tick per write and covers a later program that writes in a loop.

## Checked

A checkpoint per chunk changes no request key a line asks: `two_runs_of_one_line_ask_equal_key_lists` and `the_order_replies_arrive_in_changes_nothing` pass unchanged, and the corpus passes with `known_failures.txt` unchanged.

Decided 2026-12-09: the law moves 8 MB, not 3 MB. A pipe chunk is 64 KiB, so 3 MB is about 90 checkpoints, under a slice of 100.

## One line

Every library program hands control back to its host within its slice, as `seq` and `nl` now do.
