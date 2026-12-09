# A shell read program prints the warnings its verb returned

Built on 2026-12-09: `report` in `src/vfs/shell/invocation.py` prints every warning a verb returned, once, as `NAME: warning: MESSAGE` on standard error, and keeps it on the line's result; the exit status is unchanged. The function moved from `_report` in `programs.py` to `report` in `invocation.py` since this spec was written. A draft, written on 2026-12-04 against the branch `search-says-how-many-bytes-rows-it-could-not-read` at `bcaaebc4`, which is `dev` at `bd9bc4d1` plus the pending-rendering count on `search`. It is not reviewed, and nothing is built. It was found by the code review of that branch, as its finding L2.

## The outcome wanted

An agent that runs `search` inside a shell line reads on standard error every warning the verb put on its result: that binaries in scope are still pending a rendering, that the scan stopped at its wall, that the answer was cut at a budget. The rows on standard output and the exit status stay as they are. The same holds for every read program that reports through the same function.

## The facts

- `_report` in `src/vfs/shell/programs.py` prints only the facts of a result whose severity is `error`. A fact of severity `warning` is dropped.
- EXECUTED on the branch named above: one mount holds a pending binary and a text file, and the line `search note` runs as a named caller. Standard output is `/a/note.md`, the exit status is 0, standard error is empty, and the result the program read carried the `pending_rendering` warning.
- The same call through `AsyncVirtualFileSystem.search(...)` and `to_str()` prints the row and one `WARNING mount /a: ...` line after it.
- The wall record and the truncation record of a search are warnings too, so the shell hides them the same way. This is older than the pending count.

## Decisions

### 1. A read program prints each warning of its verb's result to standard error, once, after its rows

The line is `NAME: warning: MESSAGE`, with the fact's own message, its contract phrase removed, or `NAME: PATH: warning: MESSAGE` for a fact with a path. A warning that the answer was cut short keeps its own line, `NAME: the answer is incomplete: ...`, as before. The exit status does not change: a warning is not a failure. It is printed where `report` prints today, before the rows, since the two streams are apart.

### 2. Which programs

Every program that reports through `report`: `glob`, `search`, `traverse`, `grants`, `grant`, `revoke`, `edit`, `mkedge` and `rmedge`. The served `grep` and `find` print their own way and are named as left out. `test_every_program_that_reports_through_report_is_listed` holds the list against `PROGRAMS`.

### 3. A warning counts against the line's output budget

It is bytes the line prints, so it is charged as standard error already is.

### 4. Standard error, and identical lines once

Decided 2026-12-09: a warning goes to standard error, so an agent reading standard output as data is not disturbed. Identical warnings print once, since `report` prints a line once; warnings from many mounts differ by their source and path and print once each, with no fold into a count. Reason: additive, and the fold is a rendering choice the line's result already makes with its rollup.

## Tests

Built in `tests/shell/test_refusal_words.py`: a `search` whose answer carries a `pending_rendering` warning twice prints `search: warning: ...` once, exits 0 and keeps one warning; `search` and `glob` with no warning print nothing more than today. The truncation warning's line is pinned by the existing tests of `tests/shell/test_programs.py`.

## Scope

The shell's Python host programs only. No verb, no result field and no renderer changes.

## One line

The shell's read programs drop every warning a verb returns, so an agent in a shell line is not told what a search left out; print them on standard error.
