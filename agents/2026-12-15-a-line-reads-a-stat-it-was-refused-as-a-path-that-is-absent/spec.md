# A line says so when a `stat` it asked was refused, and does not read the path as absent

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed, and nothing is built. It serves no story of the roadmap by number: it was found by the review of [part 8 of the tool spec](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), which ran a line with no hop left, and it is work that review found and that part does not do. [A probe](probes/what_a_line_does_with_a_refused_stat.py) was run for the facts below, and [its output](probes/output.md) is beside it.

## The outcome wanted

A line or a script that tests a path, `[ -e state ] || first_run`, never takes the branch for an absent file because the storage could not be reached, a deadline passed or a budget was spent. When a `stat` is refused for any reason but absence, the command that asked says the reason on standard error in the words of that reason, and the refusal is a warning of the line's answer. A caller reading the answer can tell "not there" from "could not be read".

## Builds on

- The shell on `dev`: the host answers the machine's `stat` request (`src/vfs/shell/host.py:618-622`), the table from a refusal's kind to a host error (`src/vfs/shell/invocation.py:57-69`, `:371-374`), and the refusals a line keeps as warnings (`src/vfs/shell/host_components.py:70-91`). All are built.
- Nothing waits on this work, and it waits on nothing. Part 8 of the tool spec counts the depth of `exec` apart from the hops so that no script reaches the case by nesting.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe. The file `/work/f.txt` exists in every run.

- **A refused `stat` is not kept.** The host answers the machine's `stat` with `self._refusal(result, keep=False)` (`src/vfs/shell/host.py:620`), so the refusal is no warning of the line, where every other refused verb is kept (`src/vfs/shell/host_components.py:81-91`).
- **A kind the table does not hold becomes "Invalid argument".** `host_error_code` answers `invalid` for a kind with no row (`src/vfs/shell/invocation.py:371-374`), and the table has no row for `vfs.timeout` or `vfs.budget_exhausted` (`:57-69`).
- **A test answers false for every failed `stat`.** The machine's test reads a reply that is not a row as an absent path (`crates/vfs-shell/src/machine/test.rs:38-62`).
- **With no hop left.** Run: `cat /work/f.txt` printed the text. `ls /work` printed "ls: cannot access '/work': No such file or directory", status 2, and the answer held no error. `[ -f /work/f.txt ]` and `test -d /work` answered 1. `[ -e /work/f.txt ] || echo first-run` printed `first-run`, status 0, with no warning. `cd /work` printed "No such file or directory". `echo x > /work/o.txt` printed "Invalid argument". `echo /work/*.txt` printed the pattern, status 0, and here alone the answer held a `vfs.budget_exhausted` warning.
- **With a refusal stood in for the answer of `stat`.** Run, for each of `vfs.unavailable`, `vfs.timeout`, `vfs.budget_exhausted` and `vfs.permission_denied`: `[ -f /work/f.txt ]` answered 1, `[ -e /work/f.txt ] || echo first-run` printed `first-run` with status 0 and no warning, and `ls /work/f.txt` printed "No such file or directory".
- **No shipped route leaves a line without a hop.** `cli` takes none, and the budget is 16 where a file system names none (`src/vfs/base.py:384`, `:3718-3737`). A storage that cannot be reached and a deadline are reached by any line.

## The problem

A test is how a script decides what to do. `[ -e state ] || first_run` is the commonest line of a script that keeps state, and on `dev` it runs `first_run` when the database dropped one statement, with status 0 and nothing in the answer to show it. An agent that reads the answer cannot tell, and a script that overwrites its state on a first run destroys it.

The rule the shell follows elsewhere is the opposite one: each thing vfs refused inside a line is a warning of the answer. `stat` alone is left out, because a test of a path that is not there is not a refusal worth keeping. The exception is right for absence and wrong for every other kind.

## Decisions

1. **A `stat` refused for any kind but `vfs.not_found` is kept as a warning of the line.** The host keeps the fact as it keeps every other refused verb's. A `vfs.not_found` is not kept, as today. Reason: a path a caller may not list answers `vfs.not_found` already, so absence and hiding stay one silent answer, and every other kind is a thing the caller should see.
2. **The table gains a row for `vfs.timeout` and one for `vfs.budget_exhausted`.** `vfs.timeout` reads "Connection timed out" and `vfs.budget_exhausted` reads "Resource temporarily unavailable", each with a host error of its own. Reason: "Invalid argument" tells a reader the line was wrong, and it was not.
3. **A command that asked the `stat` prints the refusal's own words.** `ls`, `cd`, `stat` and a redirect print "Input/output error", "Permission denied", "Connection timed out" or "Resource temporarily unavailable" where each prints "No such file or directory" or "Invalid argument" today. Reason: the machine already carries the host error to the command; only the table and the commands' own wording read it as absence.
4. **A test whose `stat` was refused for a kind other than `vfs.not_found` and `vfs.permission_denied` answers 2 and says why.** `[`, `test` and `[[` print "`<path>`: `<the words>`" on standard error under the command's name and answer status 2, which is the status a test has for an error. For `vfs.permission_denied` a test answers 1 in silence, as bash does for a path it may not search, and the warning of decision 1 is kept. Reason: bash answers false for every failed `stat`, and vfs departs from it here because the answer goes to an agent that acts on it; a status of 2 does not stop `||` from running, so the line on standard error and the warning are what tell the caller.
5. **A pattern that could not be listed is unchanged.** It is left unexpanded and its warning is kept, as today.

## Tests

Each is written first and seen failing. In `tests/shell/`, with a storage double that refuses `stat` with a named kind.

- `test_a_refused_stat_is_a_warning_of_the_line`: for `vfs.unavailable`, `vfs.timeout`, `vfs.budget_exhausted` and `vfs.permission_denied.policy`, the answer of `[ -e f ] || echo first-run` holds one warning of that kind at the path; for `vfs.not_found` it holds none.
- `test_a_test_says_why_it_could_not_answer`: for the first three kinds the test's status is 2 and standard error names the path and the words; for a policy's denial it is 1 with nothing printed.
- `test_a_command_prints_the_words_of_the_refusal`: `ls`, `cd`, `stat` and a redirect, one case a kind.
- `test_a_missing_path_is_still_silent`: `[ -e missing ]` answers 1, prints nothing and keeps nothing; a path the caller may not list answers the same bytes.
- A case in the Rust machine's own tests for the test builtin's status 2.

## Scope

In: `src/vfs/shell/host.py` (the `stat` answer keeps its refusal), `src/vfs/shell/invocation.py` (two rows), `crates/vfs-shell/src/machine/mod.rs` (two host errors), `crates/vfs-shell/src/machine/test.rs` (the status of a refused test), the commands that word a host error, `crates/vfs-shell-wasm/src/wire.rs` (the two codes), and `documentation/reference/shell.md`.

Out: what bounds a script that runs a script, which is part 8 of the tool spec. Whether a line stops at the first refusal of this kind, which no shell does.

## Not checked

- No storage was made to fail. The second block of the probe stands a refusal in for the answer of `stat`, which shows what the host and the machine do with it and not that a storage answers so.
- Why `ls` prints "No such file or directory" for a host error that the table reads as input/output was not traced past the run.
- The Postgres leg was not run. The change issues no statement.
- No spec review was run.

## Choices to confirm

1. **What a test answers when it could not be answered.** The side taken: status 2 with a line on standard error (decision 4). The other side is bash's: false in silence, with the warning of decision 1 as the only sign.
2. **Whether a policy's denial of a `stat` is said.** The side taken: a test stays silent and the warning is kept (decision 4). The other side keeps nothing, so a policy can hide a path from a line as a posture does.

## One line

A `stat` a line was refused for any reason but absence is kept as a warning and said in its own words, so a script's test of a file that exists is never answered "not there" by a failure.
