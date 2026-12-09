# Each defect the second structural reading claimed and nobody ran is run, and fixed or struck

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `39bc44e7`. [The second structural reading](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md) claimed twelve defects by reading; its disposition records which were run and fixed. The ones below were read as described and not run, or not read at all.

## The outcome wanted

Each claim is either a failing test and its fix, or a line in this spec saying what was measured and why it is no defect.

## What the code does today

| Claim | State |
|---|---|
| `FileWriter.in_flight` has no guard if a flush is cancelled; a dropped `HostCall` leaves its entry in `hub.outstanding`; `list_all` does not charge the line's memory; the host's `_opens` holds a reader that stopped early until the line ends. `crates/vfs-shell/src/machine/files.rs`, `machine/io.rs`, `src/vfs/shell/host.py`. | Not read, not run |
| `Options::get_set_option` in `machine/shell.rs:206` clones the options and a 59-entry map on every read, in loops of `set -o`, `$SHELLOPTS` and `local -`. | Not read; a cost, not a wrong answer |
| `src/vfs/caller_rights.py` judges a directory's `can_write` with the verb `write`, where `storage/backends/database/caller_rights.py` judges `add`, and skips the gate for trash paths. The two fields are what `ls -l` shows; no verb's refusal reads them. | Read as described, not run |
| `Stamping` overrides `Visibility.reads()` to record what it judged, and `prepare()` to undo an assumption of its parent. | Not read |
| `shell_pool()` in `src/vfs/offload.py` has no shutdown beside `shutdown_offload_pool()`. | Not read |
| An `asyncio.Semaphore` is made in `AsyncVirtualFileSystem.__init__`, before any loop runs. | Not read |
| `_Host._feed` names `invocation.FILES_FROM_BYTES`, a constant of one option, in the transport every host program's input uses. | Not read |
| `host.py` ignores `recursive` on a copy request where the memory host enforces it; the memory host shows a directory's size as 4096 and the vfs host 0; a move onto a directory differs between the two. | Not read |
| `served.grep` writes its reasons without `invocation.report()`, so it does not join repeated reasons or mark a warning as the verb programs do. | Not read |
| The caret under a syntax error is drawn in `host.py` and in `results/execution.py`, joined by two dictionary keys. | Not read |

## Decisions

1. **Each row is run before it is believed.** A claim made by reading a seam is a hypothesis: of the twelve defects the reading tabled, eight were confirmed and one (`chmod` under a constant umask) showed no effect on the vfs host.
2. **A confirmed row is fixed where it is small and behaviour-keeping, and becomes a spec of its own where it is not.**
3. **The rows about the two hosts differing belong to the law tests in `crates/vfs-shell/tests/laws.rs`**: a difference between the memory host and the vfs host is a law not yet written.

## Tests

One per confirmed row, written and seen failing first.

## Scope

In: the files each row names. Out: the structural moves, which have specs of their own.

## One line

Run each claim; fix it or strike it.
