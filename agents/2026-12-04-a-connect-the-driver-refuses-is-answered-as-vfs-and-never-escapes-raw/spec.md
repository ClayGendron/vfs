# A connect the driver refuses is answered as vfs and never escapes raw

A draft, written on 2026-12-04 from what [the first-touch schema spec](../2026-11-25-first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal/spec.md) left, after finding M1 of [its code review](../../context/reviews/2026-12-03-first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal-code-review.md). The facts were read or run on that spec's work branch at `363f96d3`, on Postgres 19.0 with asyncpg 0.31.0 and SQLAlchemy 2.0.52. The probes are in [probes/](probes/); `p03` was run after the over-long-name fix, at the commit that follows `55a3a49b`. It is not reviewed, and nothing is built. It serves the roadmap's story D3, whose refusals the first-touch schema spec built.

## The outcome wanted

A connect that the database refuses never reaches a caller as the driver's own exception. A mount answers it as a `Result` with a classified error, and the kernel store raises it as `KernelStoreUnavailable`, at first touch and at every later connect a verb makes. The kind and the `retryable` flag say whether a retry can help, so a wrong password, a missing database and a full connection table are told apart.

## Builds on

- The first-touch schema spec, built on its work branch, which catches one of these: an unwrapped driver error carrying SQLSTATE 42501 at first touch answers that spec's privilege refusal on the mount (`src/vfs/storage/backends/database/engine.py:272-276`) and is raised as `KernelStoreUnavailable` on the store (`src/vfs/kernel_store/store.py:738-744`), read by `is_unwrapped_privilege_refusal` (`src/vfs/storage/backends/database/dialects.py:861`), which reads the code off the error's own attribute and imports no driver.
- `EngineCore.with_retry` (`src/vfs/storage/backends/database/core.py:154`), which retries a `DBAPIError` and a `StaleSnapshot` and lets every other failure escape to the caller's classifier.

## The problem

- **SQLAlchemy's asyncpg adapter wraps no failure of the driver's connect.** The adapter's `connect` calls `asyncpg.connect` through `await_only` with no `try` around it (READ, `sqlalchemy/dialects/postgresql/asyncpg.py:935-955` in the installed SQLAlchemy 2.0.52). So a refused connect reaches vfs as an `asyncpg.exceptions` class, which is no `SQLAlchemyError` and no `OSError`.
- **At first touch, four connect failures escaped raw on the tip before the fix.** `p01` built a mount and a store per case on the branch at `c9105243` and called mount `write`, mount `first_touch()` and store `commit`. Each of the three raised (EXECUTED, `p01`):
  - 42501, `CONNECT` withdrawn from `PUBLIC` and the role holding none: `asyncpg.exceptions.InsufficientPrivilegeError`, "permission denied for database".
  - 28P01, a wrong password: `InvalidPasswordError`.
  - 3D000, a database that does not exist: `InvalidCatalogNameError`.
  - 53300, a role made with `CONNECTION LIMIT 0`: `TooManyConnectionsError`.
- **After the fix only 42501 is answered.** On `363f96d3` the 42501 case answers `vfs.unavailable`, `retryable` false, `data == {"schema": <name>}` on the mount and inside `KernelStoreUnavailable` on the store; 28P01, 3D000 and 53300 raise as before (EXECUTED, `p01`). The first-touch handlers are `engine.py:267-276` and `store.py:736-744`.
- **A later connect escapes raw on every verb.** `p02` gave a role `CONNECT`, wrote once, withdrew `CONNECT` from the role and from `PUBLIC`, and ended the role's server sessions. The next `read` answered `vfs.unavailable`, `retryable` true, for the connection closed under it; the `read` after it and a `write` both raised `asyncpg.exceptions.InsufficientPrivilegeError`, 42501 (EXECUTED, `p02`). First touch had already run, so its catch did not apply. The verb handlers catch `(SQLAlchemyError, OSError)` (READ, `src/vfs/storage/backends/database/backend.py:1409` in `_execute` and `:1561`; `engine.py:346` in `detect_due` and `:820`; `store.py:610`, `:717`).
- **The four codes need different answers.** A wrong password and a withdrawn grant are fixed by a person and no retry clears them; a missing database is a misconfiguration; a full connection table clears when another session leaves, so it is an operating condition a retry can clear.

At the reference deployment every caller shares one database and about 20 verb calls a second arrive at peak. A rights change (a revoked `CONNECT`, a rotated password) is a person's act a few times a day; after it, every verb whose pool opens a new connection raises a driver exception into the agent's host instead of answering, until the host restarts or the right is given back.

## Decisions to make

1. **Which kind and which `retryable` each code answers.** 42501 is settled at first touch as the privilege refusal, `retryable` false, naming the schema. 28P01, 3D000 and 53300 need a kind and a flag each, and whether a later 42501 answers the same refusal or one that names the database rather than the schema.
2. **Where the one catch lives.** A catch in each verb handler repeats the predicate at every site. A wrapper at the engine's connect (an `async_creator_fn` that re-raises the driver's error as a SQLAlchemy `DBAPIError`, or a pool `connect` event) would let every existing `(SQLAlchemyError, OSError)` handler classify it, and would make the first-touch catches redundant. A wrapped error then also enters `with_retry`, which retries any `DBAPIError` the classifier marks retryable, so the decision says which of the four are retried.
3. **Later pool connects on every verb.** Whether a verb whose connect is refused answers through the same classifier as first touch, and whether `pool_pre_ping` or a reconnect changes what the first call after a dropped connection answers (today `retryable` true, "connection was closed in the middle of operation").
4. **The psycopg driver.** The bulk-path spec adds a psycopg leg; psycopg's errors carry `sqlstate` (psycopg 3) or `pgcode` (psycopg2), both of which the predicate reads, but whether SQLAlchemy's psycopg dialects wrap a connect failure was not checked.
5. **A schema name longer than the engine's identifier limit.** The first-touch schema spec made the step not due for such a name, so first touch answers what it answered before the step existed. That answer is retryable today and is owed a decision: a 76-byte name answers `vfs.unavailable`, `retryable` true, no `data`, "First touch failed: Identifier ... exceeds maximum length of 63 characters", on the first call and on the next, and no schema whose name begins it is made (EXECUTED, `p03`, after the fix). The choice is the same kind as a missing schema with `retryable` false and the schema named, or a refusal of its own at the storage's constructor.

## Tests

Not decided. Each case `p01` and `p02` runs becomes a test on the Postgres leg with a real `vfs_r_` role: the mount's `write` and `first_touch()` and the store's `commit` answer, never raise, for each code at first touch and on a later verb. A SQLite-leg test injects an unwrapped error carrying each code at the connect, so the 100% coverage gate holds without a server.

## Scope

In: `src/vfs/storage/backends/database/engine.py`, `backend.py`, `core.py`, `dialects.py` and `src/vfs/kernel_store/store.py`, by decision 2. Out: the rendered line of a non-retryable `unavailable`, [its own draft](../2026-12-03-a-refusal-that-no-retry-helps-does-not-read-retry-shortly/spec.md); the psycopg leg itself, the bulk-path spec.

## Not checked

- SQLite: a file the process may not open raises `sqlite3.OperationalError` wrapped by SQLAlchemy, which the handlers already classify; it was not run.
- Whether `pool_pre_ping` is set on either engine, and what it changes for a later connect.
- A TLS or network failure at connect, which asyncpg raises as `OSError` or `ConnectionError` and the handlers already catch.

## One line

A connect the database refuses answers through vfs's own classifier at first touch and on every later verb, with a kind and a flag per cause, and never reaches a caller as asyncpg's exception.
