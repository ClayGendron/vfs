# A program that takes a long input reads it as it goes, and a file's time is shown

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `363b6a41`. It was found while building the shell of 0.1.0 ([the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), its landings 2, 5 and 8 and their reviews) and is not needed for 0.1.0.

## The outcome wanted

`xargs` starts its first command before its input ends. `grep -l`, `grep -L` and a `/dev/stdin` operand stop reading at their answer. `grep -q` over files answers 0 once a line matched, whatever a later line costs. `date -r FILE`, `stat -c %y` and `%Y`, and `cp -u` and `mv -u` read a file's modified time, which the host already sends. One `strftime` serves `printf %(...)T` and `date`.

## Builds on

- [grep stops reading at its answer](../2026-12-09-grep-stops-reading-at-its-answer/spec.md), built: `read_to_answer` for `-q` and `-m`.
- [The rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md), built: `xargs`, `timeout`, `env`, `date`, `stat`, `rg`.
- [Shell file operations](../2026-11-22-shell-file-operations/spec.md), built in part; its status line names `cp -u` by time and GNU's words inside a recursive copy as left.

## What the code does today

| Fact | How it is known |
|---|---|
| `xargs` reads its whole input with `stdin_all` before the first command runs. | READ, `crates/vfs-shell/src/programs/run.rs:202`. |
| `xargs -P N` is accepted and runs one command at a time; `-L -s -E -e -a -p -x -i -l` print "option '-X' is not supported" with status 1. | READ, `run.rs:8-22` (the module's doc), `:188-192`. |
| `rg` reads no `.gitignore` or `.ignore`. | READ, `crates/vfs-shell/src/programs/rg.rs:26`. |
| `timeout` bounds its command's waits on the host's clock; its verb calls are bounded by the line's deadline only. | READ, `run.rs:23-31`. |
| The host sends a file's modified time on every `stat` reply, in microseconds, on both wires. | READ, `crates/vfs-shell/src/machine/mod.rs:303-311`; `crates/vfs-shell-wasm/src/wire.rs:202`, `:529-533`; `crates/vfs-core/src/shell_binding.rs:734-750`; `src/vfs/shell/host.py:759`, `:893`; the memory host keeps one, `crates/vfs-shell/src/host/memory.rs:84`, `:145`, `:464`. |
| `Prog::stat` drops it: it returns kind, size and the executable bit. | READ, `crates/vfs-shell/src/programs/mod.rs:187-204`. |
| `stat -c` refuses `%y`, `%Y` and every time, owner or mode sequence, saying "the host's stat carries no times". | READ, `crates/vfs-shell/src/programs/inspect.rs:75-83`, `:108-119`. |
| `date -r` is not served. | READ, `crates/vfs-shell/src/programs/clock.rs:16`, `:77`. |
| Two `strftime`s with their own calendar code: `machine/printf.rs` (no flags, no errors) and `programs/clock.rs` (GNU flags and widths, errors in words). The note named `programs/printf.rs`; the file is `machine/printf.rs`. | READ, `crates/vfs-shell/src/machine/printf.rs:683-760`; `crates/vfs-shell/src/programs/clock.rs:281-300`. |
| `grep -l` and `-L` without `-m`, and every file operand, are read whole; `/dev/stdin` goes through `Prog::file`, which reads all of standard input. | READ, `crates/vfs-shell/src/programs/grep.rs:273-279`; `crates/vfs-shell/src/programs/mod.rs:277-278`. |
| Under `-q`, `search` keeps matching after the first selected line. A later line that spends the pattern's budget sets `spent`, and the caller then skips `any = true`, so the status is 2 where a match was found. | READ, `grep.rs:536-548` (`continue` past the match), `:310-318`, `:354-357`. |
| A bare `cp -u` or `mv -u` copies whatever the times. | READ, `crates/vfs-shell/src/programs/files.rs:718-723` (`Ok(_) => {}`). |
| A recursive copy is one host `Copy`; a clash inside the tree comes back as one error, printed `cannot create regular file 'TARGET': ...`. GNU prints one line per clashing entry and copies the rest. | READ, `files.rs:861-893`; the file-operations status line ("the memory host refuses the whole copy with `File exists`"). |

## The problem

`find . -name '*.md' | xargs grep -l TODO` over the reference deployment's 10,000,000 files holds the whole list before the first `grep`. A pipe into `grep -l` reads its writer to the end, so the writer never ends 141. A line that asks `date -r f` or `stat -c %y f` is refused, though the time is on the wire. `cp -u` copies files it should skip, so a sync loop writes every file every time: at the nightly 1,000,000 files that is a write per file where none was due.

## Decisions

1. **`xargs` reads its input a chunk at a time and runs each batch once it is full or the input ends.** Reason: GNU's behaviour, and the bound the reference deployment needs.
2. **`-P N` keeps running one command at a time, as documented.** Reason: a line's children share one machine; parallel children are the runner's work in [xargs and find -exec through the runner](../2026-11-25-xargs-and-find-exec-dispatch-through-the-runner-so-no-program-runs-another/spec.md).
3. **`Prog::stat` returns `modified`, and `stat -c` serves `%y` and `%Y`, `date -r FILE` prints the file's time.** A host that sends no time leaves both refused in words, as today. Reason: the change is one field through one helper and two format arms.
4. **`cp -u` and `mv -u` skip a target whose time is equal or newer, and with no time on either side answer status 1 before any transfer.** Reason: the file-operations spec's text for `-u`.
5. **One `strftime`, the one in `programs/clock.rs`, serves both.** `printf %(...)T` maps its error to its own words. Reason: the duplicate calendar code is the smell; the `clock.rs` one is the stricter.
6. **`grep -l` and `-L` alone stop at their answer on standard input; `/dev/stdin` and `/dev/fd/0` read as `-`.** Reason: GNU's answers recorded in the grep spec's decision 10.
7. **Under `-q`, `search` returns at the first selected line.** Reason: the answer is known; GNU stops.
8. **`rg` reads `.gitignore` and `.ignore` as it walks, unless `--no-ignore` or `-u`.** Reason: ripgrep's default; a caller types `rg` expecting it.

## Cost

Decision 1 holds one batch of at most `ARGV_BYTE_BUDGET`, 128 KiB, beside one chunk; today it holds the whole input. Decision 8 adds one read per directory that holds an ignore file: per verb call, bounded by the directories `rg` already lists.

## Tests

- `crates/vfs-shell/tests/laws.rs`: `seq 1 1000000000000 | xargs -n1 | head -1` ends in a counted number of steps; `seq 1 200000 | grep -l 5; echo ${PIPESTATUS[@]}` prints `(standard input)` and `141 0`.
- Recorded cases under `tests/shell/cases/programs/`: `grep -q` over a file whose later line spends the budget answers 0; `date -r`, `stat -c %Y`, `cp -u` against touched files.
- `tests/shell/test_file_times.py`: `stat -c %Y` prints the row's `updated_at` in seconds.

## Scope

In: `crates/vfs-shell/src/programs/{run,grep,rg,inspect,clock,files,mod}.rs`, `crates/vfs-shell/src/machine/printf.rs`. Out: `-P` in parallel and `find -exec`, the runner spec; GNU option differences of single programs.

## Not checked

- What GNU prints for each clashing entry inside a recursive copy; the oracle was not run for it.
- Whether `timeout`'s interval should also bound verb calls; [a line that is ended is ended everywhere](../2026-12-09-a-line-that-is-ended-is-ended-everywhere/spec.md) holds the deadline side.
- No line was run through the shell in writing this spec.

## Choices to confirm

1. **Inside a recursive copy, GNU's per-entry words.** Side taken: not built here; the host's `Copy` refuses the whole tree before it writes, which leaves nothing half-copied. Per-entry words need the copy walked in the machine.
2. **`rg`'s ignore files.** Side taken: read them, as ripgrep does. The other side is to keep the documented difference.

## One line

Long inputs are read as they go, `-q` answers at its match, and the file time the host already sends reaches `date`, `stat`, `cp -u` and `mv -u`.
