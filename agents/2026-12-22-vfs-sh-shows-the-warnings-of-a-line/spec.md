# `vfs sh` shows the warnings of a line

A draft, written on 2026-12-22. It is not reviewed, and nothing is built. It was checked against `fd0e5b39`. It rests on spec 6, the work directory [a program runs inside vfs as its caller](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md), which is on the branch `claude/bold-franklin-fj76za` and not on `dev`. It takes up finding L4 of [the code review of part 6](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/code-reviews/part-6-code-review.md), which was found and not built. EXECUTED marks a fact that was run, by the source named beside it; READ marks one read in the cited file.

## The outcome wanted

A person at a terminal who runs a line with `vfs sh` learns of each change the line lost. A program can end with status 0 after a save was refused. The warning on the answer is then the only sign of it, and `vfs sh` writes it to standard error.

## Builds on

- [Part 6](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) of spec 6, built on the branch and not on `dev`. Its decision 16 makes each refused file call of a program a warning of the `Run`. Its Scope names this work as separate.
- `render_errors` (`src/vfs/results/render.py:201`), which draws the errors of a `Run` one to a line and draws equal ones once.

## What the code does today

- `_write_run_output` (`src/vfs/cli.py:118-129`) writes the two streams of a `Run`. It writes the errors only where the line failed and its standard error is empty. The one-line form and the loop of a session of lines both use it (`src/vfs/cli.py:148`, `:178`).
- `perl -e 'unlink "/ro/f"; print "said\n"'`, where the caller may only read `/ro`, prints `said` and nothing more, with status 0. The `Run` holds `WARNING /ro/f: Permission denied` (EXECUTED in the code review of part 6, and again by [the probe](probes/what_a_line_leaves_in_its_streams_and_in_its_warnings.txt)). MCP shows that warning (EXECUTED in the same review).
- A shell word prints its own refusal, and the `Run` holds a warning of it too. `cat /absent` writes "cat: /absent: No such file or directory", and the warning beside it says "Not found" (EXECUTED, the probe).
- `2>/dev/null` hides what a word prints and never the warning. `cat /absent 2>/dev/null; echo on` prints `on` alone, and its `Run` holds the warning (EXECUTED, the probe).
- `rg` over `/` holds three warnings of its own, one for each of `/dev/stdin`, `/dev/stdout` and `/dev/stderr` (EXECUTED, the probe).
- A line keeps each distinct refusal once, at most `LINE_FACTS`, 100, and one more fact counts the rest (`src/vfs/shell/host_components.py:58`, `:89-120`).

## The problem

The reference page tells a reader to "read the warnings of a run that changed files", since `awk`, `perl` and `node` can exit 0 when a save was refused (`documentation/reference/programs.md:207`). `vfs sh` gives no way to read them. A script that runs `vfs sh -c` sees status 0 and an empty standard error, and goes on as if the file were saved.

## Decisions

1. **`vfs sh` writes every warning of a line to standard error, whether or not the line succeeded.** Each is the line `render_errors` draws, and they come after what the line itself wrote to standard error. Reason: it is what MCP answers for the same line, so one line tells its caller the same facts at both doors.
2. **A fact of severity `error` is written as it is today**: where the line failed and its standard error is empty. Reason: a line stopped at its fuel, and one that does not parse, had the reason in their standard error, and one stopped at its deadline had an empty one, so today's rule loses nothing there and says nothing twice (EXECUTED on 2026-12-22, three lines run while this was written, not kept).
3. **The warnings are written once.** Where decision 2 writes the errors, both go in one call of `render_errors`, so its order holds: errors, then warnings. Notes of severity `info` are not written, except where decision 2 already writes them.
4. **Standard output and the status do not change.** Reason: a pipe after `vfs sh` reads the first, a script tests the second, and a warning is no failure.
5. **Where the line's standard error does not end in a line feed, one is written before the first warning.** Reason: a warning glued to a program's last word cannot be found by a search for a line that begins with `WARNING`.
6. **A warning that repeats what a word printed is written all the same.** Reason: only the text of the two could be compared. A word's text is its own, and a wrong match would hide a lost save again.

## Cost

At most 101 lines for one line of the shell, the bound of `LINE_FACTS`. No verb, no statement and no lock is added.

## Tests

In `tests/test_cli.py`, written first:

- `test_write_run_output_writes_the_warnings_of_a_line_that_succeeded`: a `Run` with status 0, text on both streams and one warning. Standard output is unchanged, and standard error is the line's text and then one line that begins with `WARNING`.
- `test_write_run_output_writes_a_warning_once_beside_the_errors_of_a_failed_line`: a failed `Run` with an empty standard error, one error and one warning gives two lines, the error first.
- `test_write_run_output_puts_a_warning_on_a_line_of_its_own`: a standard error with no line feed at its end.
- `test_sh_shows_a_warning_that_the_line_sent_to_dev_null`: `cat /absent 2>/dev/null` under `vfs sh -c`. Standard output is empty, and standard error holds the warning alone.
- `test_write_run_output_renders_errors_when_stderr_empty` (`tests/test_cli.py:422`) stands as it is.

## Scope

In: `_write_run_output` in `src/vfs/cli.py`, `tests/test_cli.py`, and the two pages below.

Out: which refusals become warnings, which is part 6's decision 16. The three warnings of `rg` over `/` are among them. Out too: `exec` and `cli` from Python, whose caller holds the `Run`.

## What the docs must say

- `documentation/reference/programs.md:207`: `vfs sh` writes the warnings to standard error, after the line's own.
- `documentation/how-to/expose-over-mcp.md`, "Shell and Index Maintenance": the same sentence, and that `2>/dev/null` inside the line does not hide them, while `vfs sh ... 2>/dev/null` outside it does.

## Not checked

- What a terminal shows was read from the two strings `_write_run_output` wrote, not from a terminal.
- How often a line in ordinary use holds a warning that its words already printed.

## Choices to confirm

1. **Whether every warning is written, though the line hid its text with `2>/dev/null`.** The side taken: every one. Changing it later is one condition in one function, and what it guards against is a lost save that nothing shows. There are three other sides. A flag, `--warnings`, would leave the default silent, and a caller who does not know of the harm would not ask for it. Writing only the warnings of refused changes would drop the noise of `cat /absent`, but no field of a warning says today whether it was a change or a read. Writing none and saying so on the page is the fix the code review offered as the smallest.

## One line

`vfs sh` writes each warning of a line to standard error after the line's own text, so that a save a program lost with status 0 is seen at a terminal as it is over MCP.
