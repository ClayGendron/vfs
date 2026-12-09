# grep stops reading at its answer

A draft, written on 2026-12-09 from the code review of the five decided shell fixes ([the review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-1-five-decided-fixes-code-review.md), L1). It is not reviewed, and nothing is built. Checked against branch `wt/fixes` at `1fec76cc`, cut from `dev` at `0f5a92e2`. It serves the scope spec [the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md). It waits for the rewrite of `grep`'s option reading in `crates/vfs-shell/src/programs/grep.rs`, which is in flight on another branch.

## The outcome wanted

`grep -q` stops reading its input once a line matches, and `grep -m N` once it has selected N lines, as GNU grep does. A writer piped into such a `grep` then ends with 141 when it has more to write, and `PIPESTATUS` reads as bash's.

```bash
seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}
```

prints `141 0`, as bash 5.3.15 does.

## Builds on

- `grep` in `crates/vfs-shell/src/programs/grep.rs`: built on `dev`. Its option reading is being rewritten on another branch; this work is built after that lands.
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

## Tests

- `crates/vfs-shell/tests/laws.rs` or a file beside it: `seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}` prints `141 0`; `seq 1 200000 | grep -m1 5; echo ${PIPESTATUS[@]}` prints `5` and `141 0`; `seq 1 200000 | grep -m2 5; echo ${PIPESTATUS[@]}` prints `5`, `15` and `141 0`; `seq 1 10 | grep -q 5; echo ${PIPESTATUS[@]}` prints `0 0`.
- `seq 1 1000000000000 | grep -q 5` ends with status 0 within a counted number of steps, not by a budget.
- A recorded corpus case under `tests/shell/cases/programs/` with the lines above, recorded by `scripts/shell_record.py`.
- The corpus and `known_failures.txt` unchanged otherwise.

## Scope

In: `-q` and `-m` reading standard input in `crates/vfs-shell/src/programs/grep.rs`. Out: the option reader, which another branch rewrites; `sed q` and other programs that could stop early, which a sweep would list.

## Not checked

- Whether other programs of the library (`sed q`, `head` on a second operand) read past their answer.
- How the rewritten option reader names `-q` and `-m`.

## One line

`grep -q` and `grep -m N` stop reading a pipe at their answer, so the writer ends with 141 as in bash.
