# A shell read program prints the warnings its verb returned

A draft, written on 2026-12-04 against the branch `search-says-how-many-bytes-rows-it-could-not-read` at `bcaaebc4`, which is `dev` at `bd9bc4d1` plus the pending-rendering count on `search`. It is not reviewed, and nothing is built. It was found by the code review of that branch, as its finding L2.

## The outcome wanted

An agent that runs `search` inside a shell line reads on standard error every warning the verb put on its result: that binaries in scope are still pending a rendering, that the scan stopped at its wall, that the answer was cut at a budget. The rows on standard output and the exit status stay as they are. The same holds for every read program that reports through the same function.

## The facts

- `_report` in `src/vfs/shell/programs.py` prints only the facts of a result whose severity is `error`. A fact of severity `warning` is dropped.
- EXECUTED on the branch named above: one mount holds a pending binary and a text file, and the line `search note` runs as a named caller. Standard output is `/a/note.md`, the exit status is 0, standard error is empty, and the result the program read carried the `pending_rendering` warning.
- The same call through `AsyncVirtualFileSystem.search(...)` and `to_str()` prints the row and one `WARNING mount /a: ...` line after it.
- The wall record and the truncation record of a search are warnings too, so the shell hides them the same way. This is older than the pending count.

## Decisions

### 1. A read program prints each warning of its verb's result to standard error, once, after its rows

The line is `NAME: warning: MESSAGE`, with the fact's own message. The exit status does not change: a warning is not a failure.

### 2. Which programs

Every program that reports through `_report`. The build lists them and holds the list with a test, so a program added later is covered or named as left out.

### 3. A warning counts against the line's output budget

It is bytes the line prints, so it is charged as standard error already is.

## Choices to confirm

- Whether a warning goes to standard error (taken here: an agent reading standard output as data is not disturbed) or to standard output after the rows.
- Whether identical warnings from many mounts are printed once each or folded into one line with a count.

## Tests

Written first and seen failing: `search` over a pending binary prints the warning on standard error and exits 0; a search cut at its budget prints the truncation warning; a program with no warning prints nothing more than today; the recorded corpus is unchanged for every case that carries no warning.

## Scope

The shell's Python host programs only. No verb, no result field and no renderer changes.

## One line

The shell's read programs drop every warning a verb returns, so an agent in a shell line is not told what a search left out; print them on standard error.
