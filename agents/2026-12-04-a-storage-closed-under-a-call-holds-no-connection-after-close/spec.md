# A storage closed under a call holds no connection after close

A draft, written on 2026-12-04 against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It was found while [the close-refusal spec](../2026-11-21-a-close-during-a-planning-hop-answers-one-refusal/spec.md) was reviewed.

## The outcome wanted

Once `AsyncVirtualFileSystem.close()` has returned, no storage it closed holds an open connection or pool, even when a verb was inside that storage when the close landed.

## What the code does today

- `close()` empties the mount table and then disposes each owned storage's engine, without waiting for storage calls already under way (`src/vfs/base.py:559-583`).
- A `DatabaseStorage` revives after close: a verb re-mints the pool and its connections (`src/vfs/storage/backends/database/engine.py:396`).
- So a verb that passed the router's gate before the close and opens its session after the dispose re-mints the pool. EXECUTED on a SQLite file: a scoped `glob` held after its first touch, the router closed, the read released; the call answered its result, and the storage's pool then held one connection (`Pool size: 5  Connections in pool: 1`) after `close()` had returned. Nothing closes it later.

## The problem

A process that closes its file system and goes on, or a test that closes and removes its directory, keeps a SQLite connection (and on SQLite a `-wal` file beside the database) or a Postgres session open. At the reference deployment's 20 verb calls a second at peak, a close at a deploy or a reconfiguration lands under some call almost every time.

## Choices to confirm

Either `close()` waits for storage calls in flight (a counter in `_call_storage`, waited within `close_timeout`), or the storage's close is made to win (a closed latch that a revival after a router close does not cross). The first is additive to the router and the cheaper to reverse, and is the side this draft takes; it adds a counter update to every storage call and makes `close()` wait up to `close_timeout`, which changes what a caller of `close()` sees.

## Tests

- A test in `tests/base/` that holds a storage read after its first touch, closes the router, releases the read, and asserts the storage's pool holds no connection once the call and the close have both returned.

## Not checked

- Postgres; the kernel store's own close, which already waits for its transactions.

## One line

A close leaves nothing open, even when a call was inside a storage as it landed.
