# A storage closed under a call neither strands the call nor holds a connection after close

A draft, written on 2026-12-04 against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. Built on 2026-12-22, as "Choices to confirm" says. It was found while [the close-refusal spec](../2026-11-21-a-close-during-a-planning-hop-answers-one-refusal/spec.md) was reviewed.

## The outcome wanted

Once `AsyncVirtualFileSystem.close()` has returned, every verb that was inside a storage it closed returns, and no such storage holds an open connection or pool.

## What the code does today

- `close()` empties the mount table and then disposes each owned storage's engine, without waiting for storage calls already under way (`src/vfs/base.py:559-583`).
- A `DatabaseStorage` revives after close: a verb re-mints the pool and its connections (`src/vfs/storage/backends/database/engine.py:396`).
- So a verb that passed the router's gate before the close and opens its session after the dispose re-mints the pool. EXECUTED on a SQLite file: a scoped `glob` held after its first touch, the router closed, the read released; the call answered its result, and the storage's pool then held one connection (`Pool size: 5  Connections in pool: 1`) after `close()` had returned. Nothing closes it later.
- A call whose statement is in flight on `InMemoryStorage` when the close lands can wait for ever. EXECUTED: a scoped `glob` whose mount read was held while its root probe's `stat` ran, with the router closed in that window, hung in 3 of 600 runs under `pytest -n auto` on a loaded four-core machine; every stack waited on the driver (`attempts.py:145`), the driver's worker thread had ended, and `aiosqlite`'s graceful close was in progress (`sqlalchemy/dialects/sqlite/aiosqlite.py:377`). A verb that never returns is worse than an error: the router's `close_timeout` bounds the close, not the call.
- The same race can make `close()` itself raise. EXECUTED once, in a run of `test_a_close_during_the_planning_hop_answers_a_result` under `pytest -n auto` on a loaded four-core machine: both `yields=1` cases saw `close()` return `KeyError('connection')`; 1,200 later runs of the same test did not show it. READ: `StaticPool.dispose` and `StaticPool._do_get` both delete the pool's memoized `connection` (`sqlalchemy/pool/impl.py:477-519`), so a dispose that a call in flight interleaves with can delete it twice. INFERRED: the fix of the close-refusal spec does not touch `close()` or the storage, so this predates it.

## The problem

A process that closes its file system and goes on, or a test that closes and removes its directory, keeps a SQLite connection (and on SQLite a `-wal` file beside the database) or a Postgres session open. At the reference deployment's 20 verb calls a second at peak, a close at a deploy or a reconfiguration lands under some call almost every time.

## Choices to confirm

Either `close()` waits for storage calls in flight (a counter in `_call_storage`, waited within `close_timeout`), or the storage's close is made to win (a closed latch that a revival after a router close does not cross). The first is additive to the router and the cheaper to reverse, and is the side this draft takes; it adds a counter update to every storage call and makes `close()` wait up to `close_timeout`, which changes what a caller of `close()` sees.

Built, and changed on 2026-12-22: both, and in the storage rather than in the router. A closed storage stays closed until its host calls `first_touch()`, so a verb no longer revives it. `close()` waits for the sessions in hand, not for the calls: a call inside a transaction finishes, and a call between two transactions is refused. A close whose `close_timeout` runs out raises `TimeoutError`, and the last session in hand disposes the engine. The gate that counts and refuses the sessions is `src/vfs/storage/backends/database/closing.py`.

## Tests

- A test in `tests/base/` that closes the router while a storage statement is in flight and asserts the call returns.
- A test in `tests/base/` that interleaves a storage call in flight with the dispose and asserts `close()` raises nothing.
- A test in `tests/base/` that holds a storage read after its first touch, closes the router, releases the read, and asserts the storage's pool holds no connection once the call and the close have both returned.

## Not checked

- Postgres; the kernel store's own close, which already waits for its transactions.

## One line

A close strands no call and leaves nothing open, even when a call was inside a storage as it landed.
