# Two background jobs that each write a file both keep their bytes

Written and built on 2026-12-09, on branch `wt/bg-write` cut from `claude/amazing-ramanujan-op9z63` at `d5f35dbd`; every fact below was checked against that tree. It was reviewed the same day ([the code review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-8-two-background-jobs-both-keep-their-bytes-code-review.md)), and its three findings are answered in that file's Disposition. It serves the scope spec [the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md): a line an agent types must not lose a write without a word.

## The outcome wanted

Jobs that run at once, as background jobs or as the stages of one pipeline, each keep every byte they write to a file. `echo x > f1 & echo y > f2 & wait; cat f1 f2` prints `x` and `y`, as bash 5.3.15 does. Each file is written once for each range of bytes it is sent, and a write the host refuses is said once, by the shell that opened the file.

## What the code does today

Each line was run on 2026-12-09 through the crate's memory host at `d5f35dbd`, and through `bash --norc --noprofile -c` in the pinned image `debian:pinned` (bash 5.3.15).

| Line (in an empty directory) | The shell | bash 5.3.15 | How it is known |
|---|---|---|---|
| `echo y > f2 & wait; cat f2` | `y` | `y` | EXECUTED |
| `echo x > f1 & echo y > f2 & wait; cat f1 f2` | `x`; `f2` exists and is empty; nothing on standard error | `x`, `y` | EXECUTED |
| `echo x > f1 & echo y > f2 & echo z > f3 & wait; cat f1 f2 f3` | `x` | `x`, `y`, `z` | EXECUTED |
| `echo x > f1 & echo y > f2 & wait $!; cat f2` | nothing | `y` | EXECUTED |
| `{ echo x > f1 & echo y > f2 & }; wait; cat f1 f2` | `x` | `x`, `y` | EXECUTED |
| `echo x & echo y > f2 & wait; cat f2` | `y` | `y` | EXECUTED |
| `echo x > f & echo y >> f & wait; cat f` | `x`, `y` | `x`, `y` | EXECUTED |
| `sort a > f1 & echo y > f2 & wait; cat f1 f2` | both files whole | both files whole | EXECUTED |
| `echo x > f1 \| echo y > f2` | `f2` empty | `f2` holds `y` | EXECUTED, by the counted test |
| `echo x > f1 & echo y > f2 & wait; echo; cat f2`, through `od -c` | `\n` | `\n y \n` | EXECUTED; the blank line is printed, and only the write to `f2` is lost |

## The problem

Two causes, read in the code and proven by the counted tests below: each test of the first group failed before the two halves of the fix together, and each of the last two groups fails when its one half is removed.

- `flush_all` (`crates/vfs-shell/src/machine/exec.rs`) is run by every shell that ends, a background job and a pipeline stage among them, and it flushed every dirty writer of the line, read from the hub that all shells share. So the job that ended first flushed the other job's file as well.
- `FileWriter::flush` (`crates/vfs-shell/src/machine/files.rs`) took the bytes out of the buffer before its host call, but cleared the opening mode (`pending`) only when the reply came. A second flush of the same writer, made while the first was awaiting its reply, found the writer still dirty and sent the opening mode again with no bytes: a truncating write that emptied the file the first write had just filled. A refusal of that write was also taken by the wrong shell, so it was said twice.

## Decisions

1. **Decided 2026-12-09: a writer's flush is sent once.** A writer marks a flush in flight before its host call and clears the mark when the reply comes. A flush that finds the writer in flight waits for that reply first, then sends what is still held. So the opening mode is sent once, each range of bytes is sent once, and bytes held while a flush awaits its reply are kept and sent next, in order. The wait asks nothing of the host: the reply it waits for is already outstanding, and the machine polls the line again when it comes.
2. **Decided 2026-12-09: a shell that ends flushes only the writers it owns or holds.** A writer records the task path of the shell that opened it. `flush_all` writes out the writers that shell or its children opened, and the writers its descriptors hold, inherited ones among them, so what a job wrote is in its file when the job ends, as in bash. It never touches a file another job opened. The line's own shell is the parent of every task, so the line's end still flushes every writer.
3. **Decided 2026-12-09: a read of a path still flushes every writer of that path** (`sync_path`), whoever owns it, since bash's reader sees every byte written before it. With decision 1 that flush cannot repeat a write.
4. **Decided 2026-12-09: a job ended by a fatal stop still skips its final flush**, as the line-termination landing decided; nothing here changes that path.

## Tests

1. `crates/vfs-shell/tests/background_writes.rs`, on the memory host, counting `Write` requests per path and never time: two writers to two files, with replies in order and reversed; three writers; writers in a group and waited by `$!`; two pipeline stages; two appenders to one file (both lines kept, two writes); a reader after `wait`; and a refused write said once, with the other file whole. Each failed before the two halves of the fix together, and passes after them.
2. In the same file, two readers racing an in-flight first write: `echo x > f & test -e g; cat f; wait; cat f`, and its two-file form with `g`. Each file holds its bytes, is written once with bytes, and the second `cat` reads them. Both fail when a flush stops waiting for one already awaiting its reply (decision 1 removed): the reader's flush sends the truncation again with no bytes.
3. In the same file, `{ echo a; test -e z; echo b; } > f & test -e y & wait`: `f` holds `a` and `b`, written by two requests, the opening and the group's end. It fails with three requests when every shell that ends flushes every dirty writer again (decision 2 removed): the sibling's end sends the group's held line early. Decision 2 changes when and in how many requests a job's bytes are sent, not what a file holds.
4. Four recorded corpus cases under `tests/shell/cases/lists/`: `two-background-writers-to-two-files-both-keep-their-bytes`, `three-background-writers-each-keep-their-bytes`, `background-writers-waited-by-pid-keep-their-bytes`, `background-writers-in-a-group-keep-their-bytes`. Each failed before the two halves together, unlisted, and passes after them.

## Scope

In: `FileWriter` and its flush in `crates/vfs-shell/src/machine/files.rs`, and `flush_all` and the two places a writer is opened in `crates/vfs-shell/src/machine/exec.rs`. Out: the vfs host, which receives the same `Write` requests minus the repeated empty one; the termination landing's handling of a fatal stop in a job.

## Left as it is

- A refused write names the absolute path, `bash: line 1: /w/f: Permission denied`, where bash names the path as typed, `f`; the foreground `echo x > f` does the same at `d5f35dbd`, so it predates this work.
- `{ echo a; cat f; echo b; } > f`, in the foreground or as a job, leaves `a`, `a`, `b` in `f`, where GNU `cat` says `cat: f: input file is output file` and the file holds `a`, `b`; the foreground line does the same at `d5f35dbd`.

## One line

A file writer sends each flush once and a shell that ends flushes only its own writers, so two jobs that each write a file both keep their bytes, as in bash.
