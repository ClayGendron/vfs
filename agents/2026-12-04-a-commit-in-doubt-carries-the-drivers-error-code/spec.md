# A commit in doubt carries the driver's error code

A draft, written on 2026-12-04 from the landing of two changes side by side: [a commit whose connection drops answers in doubt](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md) and the change that puts the driver's own error code on a classified engine failure. The facts were read on `dev` at `cfd698dc`. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

Every classified engine failure carries the engine's own code in `vfs.engine_error`, the commit in doubt included, or the exception is a decision with its reason written down.

## Builds on

- [A commit whose connection drops answers in doubt](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), which adds `CommitInDoubt` and the kind `vfs.unavailable.in_doubt`.
- The change landed as "A classified engine failure carries the driver's own error code", which adds `ENGINE_ERROR_KEY` and `engine_error_data`.

## What the code does today

- `classify_failure` returns the in-doubt answer first, before `engine_error_data` is read, so that answer carries no `vfs.engine_error` (`src/vfs/storage/backends/database/core.py`, `classify_failure`). Its docstring says so: "Every branch but the commit in doubt carries the engine's own code".
- `CommitInDoubt` is raised with the driver's message as text, `raise CommitInDoubt(str(driver_origin(exc))) from exc`, so the driver's exception is its `__cause__` (`src/vfs/storage/backends/database/commits.py:79`).
- The two changes were written apart. Neither one's spec says what the other's branch should carry; the order of the branches was chosen when the two were merged.

## The problem

A caller that logs or dispatches on `vfs.engine_error` finds it on a disconnect, on a conflict and on every other engine failure, and not on the one failure where the engine's own word matters most for telling what happened to the commit. Not run: no in-doubt answer was produced and read for this spec.

## Decisions to make

1. **Whether the in-doubt answer carries the code.** The driver's exception is reachable through `__cause__`. `engine_error_data` could read it there, or `CommitInDoubt` could hold the record itself.
2. **What the code means at a commit.** The code is of the failure that broke the connection, not of the commit's outcome. Whether that could mislead a caller into reading the commit as failed is the reason to leave it off.
3. **If it stays off, where the reason is written.** The docstring states the fact and not the reason.

## Tests

Not decided. The in-doubt answer's shape is pinned by the in-doubt spec's tests; a test that it does or does not hold `vfs.engine_error` belongs with them, driven by the same fault the existing tests inject.

## Scope

In: the data of the in-doubt answer. Out: when a commit is in doubt, its retry class, and the record's own shape.

## Not checked

- What code each driver reports for a connection lost at commit (asyncpg, psycopg, aiosqlite).
- The kernel store's own in-doubt path.

## One line

The in-doubt error is the only engine failure without the driver's code, by accident of merge order, and that should be decided on purpose.
