# A storage owns its engine well

A draft, written on 2026-11-21 from what pull request 27 left about the engine a storage builds, reviewed on 2026-12-04 against `bd9bc4d1` ([the review](reviews/2026-12-04-spec-review.md)), and amended the same day. Landing 1 is built on the branch `a-storage-owns-its-engine-well`; landing 2 is specified and not built.

## The outcome wanted

A storage builds its engine once, sends its session settings once per connection, refuses every engine argument it cannot honour with a `ValueError` that names it, and, in landing 2, several storages on one database can share one pool.

## Builds on

Pull request 27, which removed `DatabaseStorage(session_factory=...)` and added `engine_arguments=` (landed, READ in `backend.py`), and `agents/2026-11-21-a-storage-always-owns-its-sessions/research.md` (landed).

## Already built

Measured on 2026-12-04 at `bd9bc4d1` by [probe 01](probe-01-engine-builds-and-setting-statements.py), [its output](probe-01-output.txt).

- A storage builds one engine, on SQLite in memory, in a file, and on Postgres 19. EXECUTED.
- A Postgres storage sends no setting statement per connection or per call: a `stat` is `BEGIN ISOLATION LEVEL REPEATABLE READ`, the select and `ROLLBACK`, the isolation pin riding asyncpg's own `BEGIN`. EXECUTED.
- An in-memory URL that SQLAlchemy gives one connection is refused `poolclass`, `pool_recycle` and `pool` (`drivers.py:157-162`). READ.

## The problem

Each was shown by a script that ran, unless it says "read".

### Cost per call

- **A SQLite storage stamps its session settings at every checkout.** A probe for the vector function and six `PRAGMA` statements are sent each time a connection leaves the pool, 7 of the 9 statements of a `stat` on an in-memory storage. At the reference deployment's 150,000 verb calls a day, that is about a million statements a day that change nothing.
- **Several storages on one database each build an engine and a pool.** Two storages on one Postgres database built two engines and two pools. A file system whose root is a database storage builds a third on the same database for the kernel store (read, `kernel_store/store.py:538`).

### Arguments that are not refused

- **A synchronous `creator` is accepted, and first touch answers `unavailable`, retryable.** A caller that retries on `retryable` never stops.
- **`connect_args={"autocommit": True}` on SQLite is accepted; first touch succeeds and every write answers `unavailable`, retryable,** "Safety level may not be changed inside a transaction": under that mode the driver's `commit()` does nothing, so first touch's transaction stays open.
- **One `pool=` given to two storages is accepted, and both share it.** SQLAlchemy forwards a pool event listened on an engine to its pool, so each storage's listeners fire on the other's connections, and one storage's `close()` disposes the pool the other uses (read).
- **An in-memory SQLite database named with `file::memory:` is served by a pool of several connections.** SQLAlchemy classes `sqlite+aiosqlite:///file::memory:?cache=shared&uri=true` as a file, so the storage gets a queue pool and takes no turns. Of eight writes at once, seven failed `unavailable`. A `NullPool` or a `pool_recycle` there loses the database, where the other in-memory spellings refuse both.
- **An `async_creator` on SQLite gives up the closing of a failed statement's cursor.** SQLAlchemy ignores `connect_args` when `async_creator` is given, so the connections are not `ClosingConnection`. On Python 3.11 that is the open cursor `drivers.py` describes. Read.
- **A connection that an application opens on `storage.engine` beside a call costs an in-memory storage its database.** The checkout stamps its settings on the one connection inside the call's transaction, the stamp fails, and SQLAlchemy throws the connection away. Read.

### Names and pins

- **The engine host's attribute `session_factory` keeps the name of the removed constructor argument, and `EngineHost.engine` can be assigned to.** 12 uses in `engine.py`, `backend.py` and `kernel_store/store.py`, 276 in 42 test files, none in the documentation (read).
- **No test pins `expire_on_commit=False` on a storage's sessions.** No storage session loads an ORM instance, so the setting has no behaviour to observe (read).

## Decisions

1. **On SQLite, the vector extension and the six session settings are sent once, at `connect`, SQLAlchemy's own recipe, and a checkout resets only what changed.** Two things a connection's life can change: a `busy_timeout` lowered through `vfs_busy_timeout_ms`, which the `begin` listener records on the connection record with the value it read, and which the next checkout restores; and the driver's `isolation_level` set back to `""` by SQLAlchemy's isolation reset, which the next checkout sets to `None` when it is not `None`. A clean checkout sends no statement. Postgres and the generic floor are unchanged: neither sends a setting.
2. **An engine argument that cannot work is refused at construction, before any connection, with a `ValueError` that names it:** `creator` on every dialect, since an async engine takes `async_creator`; `connect_args['autocommit']` on SQLite, since vfs sends its own `BEGIN` and the driver must not commit for it. The classifier's default for a failure it does not know is unchanged: a driver error does not say an engine argument caused it.
3. **Every in-memory spelling is held in one connection:** a SQLite URI naming `file::memory:` or the `memdb` VFS is given `StaticPool` and `pool_recycle=-1`, and refused `pool`, as the spellings SQLAlchemy already gives one connection are. The record place of such a URL is unchanged: none.
4. **`async_creator` on SQLite is refused.** A connection vfs does not open is not a `ClosingConnection`, and `connect_args` carries what a caller needs.
5. **A pool given to a second storage is refused,** by a mark the first storage leaves on it, held by weak reference so a dropped pool is forgotten.
6. **`EngineHost.engine` becomes a read-only property, and the host's attribute `session_factory` is renamed `sessions` in a landing of its own.**
7. **A test pins `expire_on_commit=False` as configuration,** read off a session the host makes.
8. **Several storages share one pool only through an engine vfs builds once, never through a raw `pool=`:** landing 2.

## Landings

### Landing 1: settings once, every argument honoured or refused, names

Decisions 1 to 7, the rename of decision 6 aside. It stands alone: no public argument is added, and the refusals are new `ValueError`s at construction.

Measured after it was built, by probe 01 again ([its output](probe-01-output-after.txt)), run: a `stat` on an in-memory storage sends 2 statements, `BEGIN` and the select, where it sent 9; a file storage sent 14 setting statements over a write and three `stat`s, 7 for each of the 2 connections it opened, the second a replacement after the planner statistics moved, whose 7 fall across the windows of three `stat`s because the statistics pass runs beside them; Postgres is unchanged at 3 statements a `stat` and none a setting.

Tests, each written and seen failing first:

- `tests/storage/database/test_core.py`: a second `stat` on an in-memory storage sends 0 statements outside the verb's own (no `PRAGMA`, no `SELECT vec_version()`), counted at `ClosingCursor.execute`; on a file storage, N `stat`s send 7 setting statements per `connect` event and none per call; after a begin with `vfs_busy_timeout_ms`, the next checkout reads `busy_timeout` 5000, and a checkout after a clean transaction sends 0 statements; a connection whose driver `isolation_level` was set to `""` is `None` after its next checkout; a second lowering in one checkout restores the first value; assigning `host.engine` raises `AttributeError`; the host's `session_factory()` makes a session with `expire_on_commit` false.
- `tests/storage/database/test_drivers.py`: each refusal of decisions 2 to 5 raises a `ValueError` whose text names the argument, and a `connect` spy on SQLAlchemy's pool counts 0 connections; a pool whose build failed is not held, and a second build with it succeeds; the driver's own autocommit default passes through; `file::memory:` and `memdb` URIs get `StaticPool` and `pool_recycle` -1; eight concurrent writes on `file::memory:?cache=shared&uri=true` all succeed.
- `tests/storage/database/test_engine.py`: on Postgres (`-m postgres`), a storage with `poolclass=NullPool` and a `do_connect` hook serves a write and a read, the hook counted once per connection.

### The rename, a landing of its own

The host's attribute `session_factory` becomes `sessions` in `engine.py`, `backend.py`, `kernel_store/store.py` and every test, as one change with nothing else in it, landed when no open branch adds a use of the old name: `git diff origin/dev...origin/<branch> -- src tests | grep -c '^+.*session_factory'` reads 0 for every open branch.

### Landing 2: several storages share one pool

Not built by landing 1. A storage takes an engine vfs built, `DatabaseEngine(url=..., engine_arguments=...)`, in place of `url`, and several storages on one database take the same one. Each storage keeps its schema, in its tables; its isolation pins, which are per-connection execution options; and its listeners, registered once on the shared engine and keyed by host on the connection record, so one host's statistics listener never replaces another's connection. The shared engine counts the storages that hold it, and a storage's `close()` disposes the pool only when it was the last. On Postgres the kernel store takes its root's engine. Tests: two storages on one shared engine open one pool (counted connect events), each provisions its own schema, each connection carries its storage's isolation pin, and closing one leaves the other serving with its pool open.

## Choices taken in the build

1. **`async_creator` on SQLite is refused outright.** Not taken: refused unless the caller opts out by a named argument, which would add a public name no caller has asked for.
2. **A first-touch failure keeps the classifier's default, retryable `unavailable`; the arguments that caused the two run failures are refused at construction instead.** Not taken: classing a first-touch failure `invalid`, which would need a heuristic that cannot tell a bad argument from a server that is down.
3. **A pool, once given to a storage, is refused to every other for as long as it exists, even after the first storage closes.** Not taken: releasing the mark at `close()`, which a revived storage, whose verbs re-mint after close, would contradict.
4. **The rename of `session_factory` to `sessions` is left out of landing 1.** On 2026-12-04 three open branches added lines that use the old name (33, 3 and 1, run); git merges those cleanly beside a rename, and `dev` would then fail at attribute access with no conflict to warn of it. Not taken: renaming in landing 1.
5. **The shared pool is landing 2.** Not taken: building it in landing 1, which changes how a storage is built and adds a public argument.

## Scope

In landing 1: `core.py`, `engine.py`, `drivers.py`, and their tests. Out of landing 1: the shared pool, by decision 8. Out of this spec: the cache and page settings of a mount in an attached SQLite schema, [its own draft](../2026-12-04-a-sqlite-mount-in-an-attached-schema-gets-its-own-settings/spec.md); a pool's size under a burst, drafted on another branch.

## One line

A storage sends its settings once per connection, refuses every engine argument it cannot honour, and names its own parts as what they are.
