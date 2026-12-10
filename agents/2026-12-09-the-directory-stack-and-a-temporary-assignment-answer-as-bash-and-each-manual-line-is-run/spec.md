# The directory stack and a temporary assignment answer as bash, and each manual line is run

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `1f18577f`. It was found while building the shell of 0.1.0 ([the builtin options spec](../2026-12-09-a-bash-builtin-refuses-an-option-it-does-not-know-and-reads-its-flags-as-bash-does/spec.md), [its review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-9-a-bash-builtin-refuses-an-unknown-option-code-review.md), whose disposition names what was left, and [the manuals review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-7-every-builtin-prints-its-manual-code-review.md)) and is not needed for 0.1.0. Every difference below was run on 2026-12-09: the script through a release build of the shell at `1f18577f`, and through bash 5.3.15 in the pinned image of `scripts/shell_record.py`.

## The outcome wanted

`pushd` names itself in its messages, as bash's does. `readonly r; r=2 cmd` prints bash's error where bash prints it and runs `cmd`, as bash does. Each option line of a builtin's manual is held by a test that runs the line, not only one that finds its name in the option table.

## Builds on

- [A bash builtin refuses an option it does not know and reads its flags as bash does](../2026-12-09-a-bash-builtin-refuses-an-option-it-does-not-know-and-reads-its-flags-as-bash-does/spec.md): built; `stack_words` reads the directory stack's words, `--` included.
- [A builtin of the shell prints its own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md): built; `crates/vfs-shell/tests/manuals.rs`.

## What the code does today

| Script | bash 5.3.15 | The shell | Code |
|---|---|---|---|
| `pushd nope` | `pushd: nope: No such file or directory` | `cd: nope: No such file or directory` | `crates/vfs-shell/src/machine/builtins.rs:1378`, `:1390`: `pushd` hands its directory to `cd`, which prints in its own name |
| `pushd +5` with only the working directory on the stack | `pushd: directory stack empty` | `pushd: +5: directory stack index out of range` | `builtins.rs:1293-1297`, `:1361`: `stack_range` tests `sh.dir_stack.is_empty()`, which is not what bash tests here |
| `readonly r; r=2 true 2>&1; echo $?` | the error on standard error, not through `2>&1`; `0` | the error through `2>&1`; `0` | `crates/vfs-shell/src/machine/exec.rs:1049-1068`: redirections are applied before the temporary assignments, and the error is written after |
| `readonly r; r=3 echo hi` | the error, then `hi`, status 0 | the error; `echo` does not run, status 0 | `exec.rs:1449-1460`: the arm returns `Flow::CommandFailed(0)` |

The manuals' tests compare each option line's form and whether it takes a value with the reader's table (`crates/vfs-shell/tests/manuals.rs:427`, `every_manual_lists_what_its_reader_declares`), and run every form of `xargs` and `timeout` and every listed form of a builtin to see it is not refused (`:517`). No test runs what a line's sentence says an option does. The manuals review accepted this as its L3, since a sentence cannot be compared mechanically; its M1, two manuals false about `%a` and `-l`, is the kind it misses.

Answered as bash does at `1f18577f`, and so not in this spec: `a[1/0]=2` under `set -e` (both end the shell, status 1, `division by 0 (error token is "0")`); `--` in `unset`, `unset -v`, `shopt`, `shopt -s`, `wait`, `wait -- $!`, `mapfile -t --` and `mapfile --`; `cd nope`, `cd FILE`, `cd a b`, `cd` with `HOME` unset, `cd -` with `OLDPWD` unset, `pushd` with no other directory, and `popd` on an empty stack.

## The problem

A caller that types `pushd build` and reads `cd: build: No such file or directory` reads a message about a command it did not type. A temporary assignment to a read-only name is rare, but where it is typed bash runs the command and the shell does not, so the line's later output is missing. A manual that says the wrong thing about an option passes every test today, so the next drift between a program and its manual lands unseen.

## Decisions

1. **`pushd DIR` prints a failure to change directory as `pushd: DIR: REASON`.** `cd` takes the name it prints under, as an argument the builtin passes. Reason: bash's words.
2. **`pushd +N` and `-N` past a stack holding only the working directory print `directory stack empty`.** `stack_range` tests the stack `stack_of` returns, not `dir_stack`. Reason: bash's words; `dirs` and `popd` already answer so.
3. **A temporary assignment to a read-only name prints its error before the command's redirections apply, and the command runs, with status as the command's.** Under `set -e` the shell still ends with 1, as the builtin options landing decided. Reason: bash's answer outside posix mode, the mode the shell runs in.
4. **Each builtin's manual carries, per option line, one example the manuals' test runs, with its bash answer recorded.** The test runs the example through the shell and compares with a recorded case under `tests/shell/cases/builtins/manual-examples/`. Reason: a run example is the mechanical check L3 found missing; it holds what a line says, not only that the line exists.

## Tests

- Recorded cases under `tests/shell/cases/builtins/`: `pushd-names-itself-when-cd-fails`, `pushd-past-a-stack-of-one-is-empty`, `a-temporary-assignment-to-a-readonly-name-runs-the-command`, each seen failing first.
- `crates/vfs-shell/tests/manuals.rs`: `every_manual_example_answers_as_its_record`, with the examples of decision 4.

## Scope

In: `crates/vfs-shell/src/machine/{builtins,exec}.rs`, `crates/vfs-shell/src/manuals/`, `crates/vfs-shell/tests/manuals.rs`. Out: the programs' manuals beyond the builtins (choice 1); the options of programs, in [the spec on programs' options](../2026-12-09-a-program-reads-the-options-gnus-reads-and-prints-what-gnus-prints-in-the-forms-still-left/spec.md).

## Not checked

- Posix mode for decision 3: no case was run under `set -o posix`.
- Which builtins of the manual table lack an example that is cheap to record; the count of option lines was not taken.
- A `--` edge in a builtin other than the four named above.

## Choices to confirm

1. **Decision 4 for builtins only, or for programs too.** Side taken: builtins only; programs follow once the shape holds. The other side covers every manual at once.
2. **An example per option line, or per manual.** Side taken: per option line, since a manual's error is in one line. Per manual is cheaper and catches less.

## One line

`pushd` speaks in its own name and past a stack of one says it is empty, a temporary assignment to a read-only name runs its command as in bash, and each builtin manual's option lines are run.
