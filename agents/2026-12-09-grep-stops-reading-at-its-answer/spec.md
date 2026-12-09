# grep stops reading at its answer

Built on 2026-12-09, on branch `wt/grep-stop` cut from `abbdd925`. Written on 2026-12-09 from the code review of the five decided shell fixes ([the review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-1-five-decided-fixes-code-review.md), L1). It serves the scope spec [the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md). `grep -q` and `grep -m N` now read standard input a chunk at a time through `read_to_answer` in `crates/vfs-shell/src/programs/grep.rs`, and stop once a line settles the answer, so `seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}` prints `141 0` as bash does. File operands, `/dev/stdin` and `/dev/fd/N` are still read whole, `-l` and `-L` with `-m` read a pipe to its end as GNU's do, and `-l` and `-L` alone still read to the end where GNU's stop. The code review of landing 8 (G1) found the early stop taken for `-l -m` and `-L -m`; it is now taken only for `-q`, or for `-m` without `-l` and `-L`. The same fix made two older context forms GNU's: no `--` between adjacent lines under `-A`, and no context lines under `-o`. The option reader this waited for is in the base: `grep` reads its options through the one `getopt`.

## The outcome wanted

`grep -q` stops reading its input once a line matches, and `grep -m N` once it has selected N lines, as GNU grep does. A writer piped into such a `grep` then ends with 141 when it has more to write, and `PIPESTATUS` reads as bash's.

```bash
seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}
```

prints `141 0`, as bash 5.3.15 does.

## Builds on

- `grep` in `crates/vfs-shell/src/programs/grep.rs`: built, its options read through the one `getopt` of `programs/mod.rs`.
- `Prog::stdin_chunk` in `crates/vfs-shell/src/programs/mod.rs`, which returns standard input a chunk at a time: built.
- The pipe's SIGPIPE path: a writer whose reader is gone ends with 141 (`write_or_die` in `crates/vfs-shell/src/machine/exec.rs`): built.

## What the code does today

| Fact | How it is known |
|---|---|
| `seq 1 200000 \| grep -q 5; echo ${PIPESTATUS[@]}` prints `0 0` in the shell and `141 0` in bash 5.3.15. | EXECUTED by the code review of 2026-12-09, and the bash answer again on 2026-12-09 in the pinned image. |
| `seq 1 200000 \| grep -m1 5; echo ${PIPESTATUS[@]}` prints `5` and then `141 0` in bash 5.3.15; the shell's `grep -m1` reads to the end of its input. | EXECUTED (bash), and by the code review (the shell). |
| `seq 1 200000 \| grep -m2 5; echo ${PIPESTATUS[@]}` prints `5`, `15` and then `141 0` in bash 5.3.15. | EXECUTED, 2026-12-09. |
| `grep` reads each operand whole through `prog.file(&path)`, standard input included, before it matches a line. | READ, `crates/vfs-shell/src/programs/grep.rs:268`. |
| `-q` returns once a file has matched, and `-m` stops selecting at its count, both after the whole input is read. | READ, `crates/vfs-shell/src/programs/grep.rs:310`, `:456`. |

## The problem

A pipeline with `grep -q` or `grep -m N` as its reader reads its writer to the end. The answer printed is right, but `PIPESTATUS` differs from bash's, and a writer of an unbounded stream (`seq 1 1000000000000`) runs until a budget ends the line where bash's ends at once. Under `pipefail` the pipeline's status differs too.

## Decisions

1. **`-q` and `-m N` stop reading once their answer is known.** For `-q`, the first selected line of any operand; for `-m N`, the Nth selected line of the operand being read. Reason: GNU grep's documented behaviour ("stop reading a file after NUM matching lines"; `-q` "exit immediately with zero status if any match is found"), and what makes the writer end with 141.
2. **Standard input is read a chunk at a time, through `stdin_chunk`, when `-q` or `-m` is given.** The lines of each chunk are matched as they arrive, a partial last line carried to the next chunk. Reason: reading whole cannot stop early.
3. **A file operand read through the host is read whole, as today.** Reason: stopping early saves no writer; only a pipe has one.
4. **Output and statuses are otherwise unchanged.** `-c`, `-l`, `-L` and context options keep their answers.
5. **Decided 2026-12-09: the lines are judged twice.** `read_to_answer` matches each complete line as its chunk arrives, to know when to stop, and `search` matches the bytes read as today, so every form prints what it printed before. Reason: the scope asks that `grep` not be restructured, and the second pass costs only the lines up to the answer.
6. **Decided 2026-12-09: with `-A N`, reading stops N lines past the last selected line**, where lines are printed (not with `-q`, `-c`, `-l`, `-L` or `-o`). Reason: GNU prints that trailing context; `seq 1 200000 | grep -m2 -A1 5` prints `5`, `6`, `--`, `15`, `16` and `141 0` in bash 5.3.15.
7. **Decided 2026-12-09: `-m 0` reads nothing.** Reason: GNU's answer; `seq 1 200000 | grep -m0 5; echo ${PIPESTATUS[@]}` prints `141 1` in bash 5.3.15.
8. **Decided 2026-12-09: a line the pattern cannot be matched against within its budget also ends the reading.** Reason: `search` stops at that line and reports it, so nothing after it changes the answer.
9. **Decided 2026-12-09: only the operand `-` (and standard input when no operand is given) is read this way.** Reason: the spec's Decision 3; `/dev/stdin` and `/dev/fd/N` go through the shared `Prog::file` and stay as they are.
10. **Decided 2026-12-09: the early stop is taken for `-q`, or for `-m` given without `-l` and without `-L`.** Reason: GNU's answers in the pinned image, writer's status after `seq 1 200000 |`: `-l -m1`, `-l -m5`, `-L -m1`, `-m1 -l -c` and `-m1 -L -c` read to the end (`0`); `-q -l`, `-q -L`, `-q -c`, `-q -m1 -l`, `-m1 -c`, `-m1 -o` and `-m1 -v` stop (`141`); `-c` alone reads to the end (`0`); `-l`, `-L`, `-l -c` and `-L -c` alone stop (`141`). The last four are not built: the shell reads to the end there, as before this work.
11. **Decided 2026-12-09: a context line adjacent to the last printed line prints no `--`, and under `-o` context lines are passed over while the `--` between groups stays.** Reason: GNU's output; `grep -m 2 -A 3 5` over `5 15 25 35` printed a `--` between `5` and `15`, and `grep -m2 -A2 -o 5` over `seq 1 30` printed the context lines `6` and `7`, where GNU prints `5`, `--`, `5`. Both were older than this work, found by the same review, and each is one condition in `search`.

## Tests

Built: the laws `grep_q_and_m_stop_reading_a_pipe_at_their_answer`, `grep_q_reads_a_bounded_number_of_chunks_whatever_its_writer_has_left` (`seq 1 1000000000000` into `-q`, `-m3` and `-m2 -A1 -c`, under 20 steps at a slice of 1) and `grep_m_matches_a_line_that_spans_two_chunks_whole` in `crates/vfs-shell/tests/laws.rs`; the recorded cases `quiet-stops-reading-a-pipe`, `max-count-stops-reading-a-pipe` and `max-count-with-count-and-context-stops-reading-a-pipe` under `tests/shell/cases/programs/grep/`. The first two laws and the three cases failed before the change. After the code review of landing 8: the law lines `grep -l -m1` and `grep -L -m1`, and the recorded cases `list-with-max-count-reads-a-pipe-to-the-end`, `after-context-of-adjacent-matches-has-no-separator` and `only-matching-with-context-prints-separators-only`; the three cases failed before the fix.

- `crates/vfs-shell/tests/laws.rs` or a file beside it: `seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}` prints `141 0`; `seq 1 200000 | grep -m1 5; echo ${PIPESTATUS[@]}` prints `5` and `141 0`; `seq 1 200000 | grep -m2 5; echo ${PIPESTATUS[@]}` prints `5`, `15` and `141 0`; `seq 1 10 | grep -q 5; echo ${PIPESTATUS[@]}` prints `0 0`.
- `seq 1 1000000000000 | grep -q 5` ends with status 0 within a counted number of steps, not by a budget.
- A recorded corpus case under `tests/shell/cases/programs/` with the lines above, recorded by `scripts/shell_record.py`.
- The corpus and `known_failures.txt` unchanged otherwise.

## Scope

In: `-q` and `-m` reading standard input in `crates/vfs-shell/src/programs/grep.rs`. Out: the option reader; `sed q` and other programs that could stop early, which a sweep would list.

## Not built

- `-l` and `-L` without `-q` or `-m` read a pipe to its end; GNU's stop at the first match, and the writer ends 141.
- `grep -q 5 f nofile` reports `nofile`; GNU stops at the first match and reports nothing.
- `grep -m1 -f /dev/null` selects every line; GNU selects none.
- `-b` is taken and ignored.
- A binary input answers `Binary file (standard input) matches` on standard output; GNU 3.x writes `grep: (standard input): binary file matches` to standard error.
- `{ grep -m1 5; cat; } < f` leaves nothing for `cat`; GNU leaves a regular file's standard input just after the matching line.

## Not checked

- Whether other programs of the library (`sed q`, `head` on a second operand) read past their answer.

## One line

`grep -q` and `grep -m N` stop reading a pipe at their answer, so the writer ends with 141 as in bash.
