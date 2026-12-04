# A close during a fan-out answers one refusal

Written on 2026-11-21 from a failure the work on bounded test waits found under load. Amended on 2026-12-04 after its review, against `dev` at `bd9bc4d1`: the window is not the planning hop but the storage calls that follow it, and both open choices are decided. The work directory keeps its first name. Fit to build per [the review](reviews/2026-12-04-spec-review.md).

## The outcome wanted

A `glob`, `grep` or `search` whose router is closed while the call is under way answers either its result or a single `backend_unavailable` refusal with the message "the filesystem is closed". It never answers a storage's own failure, and no SQL or driver text of a storage reaches the caller's `Result` on this path.

## Builds on

- `AsyncVirtualFileSystem.close()` (`src/vfs/base.py:538`), which empties the mount table and then closes each owned storage, built on `dev`.
- The router's closed gates: `_route_fanout` (`src/vfs/base.py:2140`), the check after the planning hop in `_glob_dispatches` and `_grep_dispatches` (`src/vfs/base.py:2303`, `:2386`), and the gate at the top of `_call_storage` (`src/vfs/base.py:3010`), all built on `dev`.
- The storage's revival after close: "No close is one-shot: verbs revive after close and re-mint pools and connections" (`src/vfs/storage/backends/database/engine.py:396`), built on `dev`.

## What the code does today

- Every call on a storage passes through `_call_storage`, which refuses with `_closed_error` when the mount table is empty (`src/vfs/base.py:3010`). The check runs once, before the storage is awaited.
- `close()` empties the mount table and then disposes each owned storage's engine (`src/vfs/base.py:559-583`). It does not wait for storage calls already under way.
- A `DatabaseStorage` verb runs its first touch (`ensure_ready`) and then opens its session (`src/vfs/storage/backends/database/backend.py:1401-1427`). A dispose between the two leaves the call to open a new connection. For `InMemoryStorage` that connection is a new, empty `:memory:` database, so the call's first statement fails with "no such table: vfs_principal_revisions", classified `unavailable` (`src/vfs/storage/backends/database/core.py:217`). A statement on the disposed connection fails with "Cannot operate on a closed database.", classified `backend_unavailable` with that text (`core.py:210`).
- The planning hop is already guarded: a close that lands in it is seen by the check after the hop, and the call answers one `_closed_error` (EXECUTED: `planned_scope`'s hop held on an event, the router closed, the hop released, for `glob` and `grep`: one error, "the filesystem is closed").

## The problem

- **The test sometimes fails.** `test_a_close_during_the_planning_hop_answers_a_result` in `tests/base/test_glob_namespace.py` starts a `glob` or `grep` over an `InMemoryStorage` and closes the router after zero or one yields. Under load (800 runs, eight busy loops on four cores) it failed a few times, always with `yields=1`, the `Result` carrying `backend_unavailable` and `unavailable` "glob failed: no such table: vfs_principal_revisions".
- **The window is the dispatch, not the planning hop.** When the hop ends before the close lands, the call passes the router's gate and is inside the storage (the root probe's `stat` and the mount's `glob` or `grep`) when `close()` disposes it. EXECUTED: the storage's read held after its first touch, the router closed, the read released: on `InMemoryStorage` the call answers two errors, `backend_unavailable` "stat failed: Cannot operate on a closed database." and `unavailable` "glob failed: no such table: vfs_principal_revisions" (the same for `grep`).
- **Both errors carry a storage's internal text.** Even the accepted single `backend_unavailable` of the racing test can be the storage's "stat failed: Cannot operate on a closed database.", not the router's refusal.

## Decisions

1. **The refusal is decided in the router, in `_call_storage`, when the storage answers.** A storage call that returns a failed `Result` after the mount table was emptied answers `_closed_error(op)` in place of the storage's failure; a call that succeeded is returned as it is. A partial answer, rows beside a fatal error, is a failed `Result` and is replaced whole. Reason: the call passed the router's only gate before the close; the first point at which the close can be seen for that call is when the storage answers, and `_call_storage` is the one place every storage call passes. Equal refusals merge into one (`Result.merge` keeps one of each kind, path and message, `src/vfs/results/envelope.py:621-625`), so a fan-out answers one refusal. Not taken: making `InMemoryStorage` refuse a call that arrives after `close()` began. It would contradict the storage's revival contract (`engine.py:396`), it would still answer a second, differently worded refusal beside the router's, and it leaves every other storage's text open on the same path.
2. **A storage's lost database is not reclassified at its error funnel.** `classify_failure` keeps today's classification; the router's refusal replaces the failure before it reaches the caller. Reason: a missing table is a real `unavailable` for a storage used directly, and the funnel cannot tell a close from a broken database without new state on every statement. Not taken: classifying an `OperationalError` about a missing table on a storage being closed as `backend_unavailable` at the funnel, which needs a closing flag read on every failure and still carries SQL text.
3. **The check covers every verb, not only `glob` and `grep`.** Every verb reaches storages through `_call_storage`, and the same race gives the same leak for any of them. A write that succeeded keeps its success. On `DatabaseStorage` a failed mutation committed nothing (its runner commits iff the batch succeeded), so the refusal hides no change; a storage outside the repository whose failed answer can follow a partial effect, or a `run` with effects, has that effect reported as the refusal. One answer must outlive this check once it exists: the open change that answers a commit whose connection dropped as `vfs.unavailable.in_doubt` returns a failed `Result` that says the change may have landed, and a close that overtakes that call must not replace it with the closed refusal. That kind is not on this branch's base, so whichever of the two changes merges second adds the exception and its test.
4. **`src/vfs/base.py` does not grow.** The check adds about ten lines; `_reaches_beneath`, a module helper about permission maps, moves unchanged to `src/vfs/permissions.py` as `reaches_beneath`, and the size entry of `base.py` in `tests/lint/allowlist.py` is lowered to the new count.

## Cost

- Per verb call: one more truthiness test of the mount table dict for each storage call, after it answers. No statement, no lock, no await. About 150,000 verb calls a day, a few storage calls each: under a million dict tests a day.
- A read never waits on a writer: the check reads a reference the event loop already holds and takes no lock.

## Tests

- `tests/base/test_glob_namespace.py::test_a_close_while_the_storage_reads_answers_one_refusal[glob]`, `[grep]` and `[search]`: the storage's read for the verb is held on an event after its first touch, the root probe's `stat` is let finish, the router is closed, the read is released; the `Result`'s errors are exactly one `backend_unavailable` "Backend unavailable: the filesystem is closed". It fails on `bd9bc4d1` with `unavailable` "glob failed: no such table: vfs_principal_revisions" (and the same for `grep`).
- The test waits for the probe because a close that lands while the probe's statement is in flight can leave that statement waiting for ever on the in-memory driver (EXECUTED: 3 of 600 runs under `pytest -n auto`, every stack waiting on the driver after its thread ended). With the probe in flight the same reproduction answers the two errors of The problem on `bd9bc4d1` (EXECUTED). The wait for ever is a defect of its own, written in [the draft spec on a storage closed under a call](../2026-12-04-a-storage-closed-under-a-call-holds-no-connection-after-close/spec.md).
- The planning hop held on an event, the router closed, the hop released, answers the one refusal on `bd9bc4d1` (EXECUTED, a probe). It is not kept as a test: with the check after the hop deleted, the gate at the top of `_call_storage` still refuses every dispatch, so no one-line mutation makes such a test fail.
- `test_a_close_during_the_planning_hop_answers_a_result`: unchanged, and run 300 times.
- No wait in these tests carries a timeout or a sleep; the run's deadline bounds them, as `tests/support/loop_ticks.py` describes.

## Scope

- In: `_call_storage` in `src/vfs/base.py`; `reaches_beneath` moved to `src/vfs/permissions.py`; the size entry in `tests/lint/allowlist.py`; the tests above.
- Out: a storage call in flight across `close()` that succeeds re-mints the storage's engine after its dispose, so a connection stays open after the router's close; that is [a draft spec of its own](../2026-12-04-a-storage-closed-under-a-call-holds-no-connection-after-close/spec.md). The close timeout and the statistics pass have specs of their own.

## Not checked

- Postgres was not run. A Postgres storage disposed under a call revives its pool on the server, as a SQLite file does, so the second error is not expected there; the router's check covers any failure it does give.
- On a SQLite file (EXECUTED, the same held read): the call answers its result with no error, since the revived connection opens the same file; the leak named under Scope was seen there.

## One line

A call caught by a close is refused once, by the router, in its own words, and never carries a closed storage's failure.
