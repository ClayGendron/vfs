# Each defect the second structural reading claimed and nobody ran is run, and fixed or struck

Resolved on the work branch through `6e1061fa` plus the transport default-cap cleanup (`src/vfs/shell/host_components.py`), awaiting review and CI on pull request 127. [The second structural reading](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md) claimed twelve defects by reading; each row below was inspected, tested, and either fixed test-first or struck with its measured evidence.

## The outcome wanted

Each claim is either a failing test and its fix, or a line in this spec saying what was measured and why it is no defect.

## What the code does today

| Claim | State |
|---|---|
| `FileWriter.in_flight` has no guard if a flush is cancelled; a dropped `HostCall` leaves its entry in `hub.outstanding`; `list_all` does not charge the line's memory; the host's `_opens` holds a reader that stopped early until the line ends. `crates/vfs-shell/src/machine/files.rs`, `machine/io.rs`, `src/vfs/shell/host.py`. | **Fixed (first three) at `9ea02d3f` / Struck (fourth):** `InFlightGuard` resets `in_flight` on drop, `Drop for HostCall` removes cancelled entries from `hub.outstanding`, and `list_all` charges `hub.fits(held)?` per page (unit-tested in `machine/files.rs` and `machine/io.rs`). For `_opens`, `OpenFileCache` (`src/vfs/shell/host_components.py`) stores only a 3-field `_Seen(path, version, content_hash)` metadata tuple per open for one line's duration (bounded by the verb budget), while file bodies are LRU-evicted past `READING_BYTES` and reclaimed when the line ends. |
| `Options::get_set_option` in `machine/shell.rs:206` clones the options and a 59-entry map on every read, in loops of `set -o`, `$SHELLOPTS` and `local -`. | **Fixed at `9ea02d3f`:** `Options::get_set_option` dispatches directly on `Options` fields with zero cloning or allocation. |
| `src/vfs/caller_rights.py` judges a directory's `can_write` with the verb `write`, where `storage/backends/database/caller_rights.py` judges `add`, and skips the gate for trash paths. The two fields are what `ls -l` shows; no verb's refusal reads them. | **Struck (verified):** `check_target_path(rel, verb="write")` (`src/vfs/paths.py`) delegates to `check_reserved_path(rel, head_ok=False, verb="write")`, which refuses `/.vfs`, `/.vfs/trash`, and `/.vfs/trash/...` (`"write"` is not in `TRASH_TARGET_VERBS`). `check_writable_composed(..., "write")` (`src/vfs/permissions.py`) checks only whether the op is in `WRITE_GATED_OPS` and the resolved `PermissionMap` rule is `"read_write"`; `"add"` is a storage-level rung already enforced by `Stamping._rights_of` (`storage/backends/database/caller_rights.py`). |
| `Stamping` overrides `Visibility.reads()` to record what it judged, and `prepare()` to undo an assumption of its parent. | **Struck (verified):** `Stamping` (`src/vfs/storage/backends/database/caller_rights.py`) is a minimal 28-line `Visibility` subclass used only when `columns` asks for `CALLER_FIELDS`; `reads()` records `(can_read, can_write)` for judged rows and `prepare()` skips range-branch session settings on whole-mount views that emit no range branch. |
| `shell_pool()` in `src/vfs/offload.py` has no shutdown beside `shutdown_offload_pool()`. | **Fixed at `8347a742`:** added `shutdown_shell_pool()` beside `shutdown_offload_pool()`, with tests in `tests/shell/test_host_components.py`. |
| An `asyncio.Semaphore` is made in `AsyncVirtualFileSystem.__init__`, before any loop runs. | **Fixed at `12210acb`:** `RouterLines.turns` (`src/vfs/shell/budgets.py`) lazily constructs `asyncio.Semaphore` on first use inside a running event loop. |
| `_Host._feed` names `invocation.FILES_FROM_BYTES`, a constant of one option, in the transport every host program's input uses. | **Fixed in `host_components.py`:** `ProgramRunner` uses its own transport constant `DEFAULT_STDIN_BYTES` instead of importing `invocation.FILES_FROM_BYTES`. |
| `host.py` ignores `recursive` on a copy request where the memory host enforces it; the memory host shows a directory's size as 4096 and the vfs host 0; a move onto a directory differs between the two. | **Struck (verified):** `crates/vfs-shell/src/programs/files/manage.rs` enforces `-r`/`-R` for directory copies, resolves directory targets, and rejects file-onto-directory and non-empty directory overwrites before emitting `Request::Copy` or `Request::Move` (always setting `recursive: kind == EntryKind::Directory`). Directory size is intentionally host-supplied (`crates/vfs-shell/src/programs/inspect.rs` documents that `stat` prints what the host reports rather than a synthetic 4096 block size). |
| `served.grep` writes its reasons without `invocation.report()`, so it does not join repeated reasons or mark a warning as the verb programs do. | **Fixed at `8347a742`:** `served.py` routes all verb facts through the shared `report_facts()` helper in `src/vfs/shell/invocation.py`. |
| The caret under a syntax error is drawn in `host.py` and in `results/execution.py`, joined by two dictionary keys. | **Fixed at `8347a742`:** extracted shared `CARET_WINDOW` and `caret_lines()` helper in `src/vfs/results/execution.py`, used by `src/vfs/shell/host.py`. |

## Decisions

1. **Each row is run before it is believed.** Each row in the table above was verified on this branch before pull request 127 is ready.
2. **Every confirmed row is fixed on this branch**, and each row that proved not to be a defect is struck with its verification recorded above.
3. **Host parity differences belong to the law tests in `crates/vfs-shell/tests/laws.rs`**: no unverified divergence remains between the two hosts.

## Tests

One per confirmed row, written and seen failing first.

## Scope

In: the files each row names. Out: the structural moves, which have specs of their own.

## One line

All ten claims verified: seven fixed on the branch and three struck with recorded evidence.
