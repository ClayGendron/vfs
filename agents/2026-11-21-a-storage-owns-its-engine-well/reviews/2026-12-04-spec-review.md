# Spec review: A storage owns its engine well

Reviewed: [the spec](../spec.md), the draft of 2026-11-21, at commit `bd9bc4d1` on the branch `a-storage-owns-its-engine-well`, cut from `origin/dev` with no commit of `dev` missing, by a reader that did not write it. Read with it: [the research it builds on](../../2026-11-21-a-storage-always-owns-its-sessions/research.md), [AGENTS.md](../../../AGENTS.md), [how we code](../../../context/standards/how-we-code.md), [testing](../../../context/standards/testing.md), and the live tree, read-only: `src/vfs/storage/backends/database/core.py`, `engine.py`, `drivers.py`, `oneconnection.py`, `dialects.py`, `backend.py`, `src/vfs/kernel_store/store.py`, and `tests/storage/database/test_engine.py`. Not read: any summary of the spec or account of how it was written; no expected verdict was offered. Two probes were written and kept beside the spec, each with its output recorded: [probe 01](../probe-01-engine-builds-and-setting-statements.py) with [its output](../probe-01-output.txt) counts engine builds per storage and every statement a `stat` sends, at the driver on SQLite and at SQLAlchemy and asyncpg on Postgres 19; [probe 02](../probe-02-engine-arguments-accepted-today.py) with [its output](../probe-02-output.txt) runs each engine argument the spec names. A third, run in the scratch directory and not kept, read the pragmas of a mount in an attached SQLite schema. The box was 25 minutes and the review finished inside it. Labels: EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning from the two.

## Decisions, one line each

1. Settings sent once at `connect`, only a reset at checkout: holds on SQLite, EXECUTED: a `stat` on an in-memory storage sends 9 statements, 7 of them the six `PRAGMA`s and `SELECT vec_version()`, on every call. It is moot on Postgres, EXECUTED: a `stat` there sends 3 statements, `BEGIN ISOLATION LEVEL REPEATABLE READ`, the select and `ROLLBACK`, and no setting; the isolation pin rides asyncpg's own `BEGIN`. The spec does not say which settings a checkout must reset (its "Not checked" leaves it open), M2.
2. A first-touch failure from an engine argument classed `invalid`: not buildable as written, H1. The classifier sees a driver error and cannot know an engine argument caused it.
3. Every in-memory spelling covered before the pool is chosen: holds, EXECUTED: `file::memory:?cache=shared&uri=true` gets `AsyncAdaptedQueuePool`, and 7 of 8 concurrent writes failed `unavailable` (the spec says all 8).
4. Refuse a creator on SQLite unless the caller opts out by name: the opt-out's name is not decided, H2.
5. A pool given to a second storage refused by a mark: holds, EXECUTED: two storages given one `pool` are both built and share it. READ: SQLAlchemy forwards a pool event listened on an `Engine` to `engine.pool`, so each storage's checkout and connect listeners would fire on the other's connections, and `engine.dispose()` disposes the shared pool.
6. Rename the host's `session_factory` to `sessions` and make `EngineHost.engine` read-only: holds. READ: 12 uses in `src/` (`engine.py`, `backend.py`, `kernel_store/store.py`), 276 in 42 test files, one assignment to `host.engine` in `tests/storage/database/test_engine.py:497`; none in `documentation/`, `docs/` or `README.md` names the attribute.
7. A test pins `expire_on_commit=False`: holds as a configuration pin only, L1. READ: no storage session loads an ORM instance (`grep` for `session.add`, `session.get`, `session.scalars` under `src/vfs/storage` and `src/vfs/kernel_store` finds none), so the setting has no observable behaviour to pin.
8. A shared engine is its own later spec: contradicts the spec's own outcome line, H3.

## Acceptance criteria, countable as written

"A second `stat` on an in-memory storage sends no `PRAGMA`": countable, but it names no test file and counts only `PRAGMA`, not the vector probe, M1.
"The engine leg runs `engine_arguments` with a pool class and a `do_connect` hook on Postgres": countable once it names the file and what is counted, M1.
"Each defect gets its reproducing test first": not countable as written; the defects are not listed as tests, M1.

## The diagram and the scope

The diagram: none, and none is needed: the change moves listeners inside one module and adds construction-time refusals; no architecture page is redrawn.
The scope: two landings, M3. Settings once per connection, the refusals and the names are one landing; a pool shared by several storages changes how a storage is built and needs a new public argument.
Dependencies: pull request 27 (landed, READ: `engine_arguments=` and no `session_factory=` in `DatabaseStorage.__init__`); the research memo (landed). The open branch drafting "Postgres storage states its pool and what a burst beyond it gets" touches pool size, not where settings are sent; no file is rewritten by both.

## Scale and the production posture

Per verb call, about 150,000 a day: on SQLite 7 statements a call change nothing today, about 1,050,000 a day (EXECUTED count, INFERRED product); after decision 1 the cost is 7 per new connection, and a pooled file opens a connection only when the statistics move or the pool grows. On Postgres nothing changes, EXECUTED.
Per lock: the checkout statements on an in-memory storage run on the one connection under its turn lock, so each call holds the turn for 7 more round trips to the driver thread (INFERRED).
No statement, loop or structure grows with batch size; the mark of decision 5 is one weak reference per pool given (INFERRED).
Engines per storage today: one, on every engine, EXECUTED. Two storages on one Postgres database: two engines and two pools, EXECUTED. READ: a file system whose root is a database storage builds a third, the kernel store's, on the same database, `src/vfs/kernel_store/store.py:538`.

## Constitution and AGENTS.md checks

Primitives: none is added; the spec touches the Mount's connectivity only.
Lean on SQLAlchemy: decision 1 is SQLAlchemy's own recipe, the `connect` event; no `DialectProfile` field is needed, because the settings already are one (`session_settings`).
`assert` narrows, count never clock, imports at the top: no decision conflicts.
Green tree: the rename of decision 6 touches 42 test files in one landing and is mechanical.

## Premortem

Settings moved to `connect`, and the busy timeout a kernel-store flush lowered through `vfs_busy_timeout_ms` stays lowered on that pooled connection for every later verb, so a mount write behind a batch gives up early: M2.
Settings moved to `connect`, and a SQLite isolation option sets the driver's `isolation_level` back to `""` through SQLAlchemy's reset at checkin, so the driver's own deferred `BEGIN` returns on the next checkout: M2. READ: SQLAlchemy's pysqlite `set_isolation_level` sets `""` for every level but `AUTOCOMMIT`; no tuned profile pins an isolation level on SQLite today, and one test does it by monkeypatch.
Settings moved to `connect`, and `connect_args={"autocommit": True}` no longer fails at checkout: EXECUTED today it answers every write `unavailable`, retryable, "Safety level may not be changed inside a transaction", because `commit()` does nothing under that mode and first touch's transaction stays open; with the checkout statements gone the failure would move or vanish (INFERRED). Refusing it at construction closes it: H1.

## Findings, most severe first

H1. [Decision 2](../spec.md#decisions) cannot be built: a driver error does not say an engine argument caused it, so the build would invent a heuristic. EXECUTED: a synchronous `creator` gives `vfs.unavailable`, retryable, at first touch; `connect_args={"autocommit": True}` passes first touch and fails every write `vfs.unavailable`, retryable. Fix text: "Both are refused at construction with a `ValueError` naming the argument, before any connection: `creator` on every dialect, since an async engine takes `async_creator`, and `connect_args['autocommit']` on SQLite, where vfs sends its own `BEGIN`. The classifier's default is unchanged."
H2. [Decision 4](../spec.md#decisions) leaves the opt-out's name to the build. Fix text: "`async_creator` on SQLite is refused outright; no opt-out argument is added. A SQLite connection vfs does not open is not a `ClosingConnection`, and `connect_args` carries what a caller needs."
H3. [The outcome](../spec.md#the-outcome-wanted) says several storages on one database can share one pool, and [decision 8](../spec.md#decisions) puts that out. Fix: make it landing 2, with its decisions written, and say landing 1 stands without it.
M1. [Tests](../spec.md#tests): no criterion names a file, a node or a count beyond one. Closed by criteria that name `tests/storage/database/test_core.py` and `test_engine.py` tests and count statements at the driver and connect events.
M2. [Decision 1](../spec.md#decisions) does not say what a checkout must still reset. Closed by naming the two: a lowered `busy_timeout`, restored to the value read before it was lowered, and a driver `isolation_level` that is not `None`; each sent only when it changed, so a clean checkout sends nothing, counted.
M3. [Scope](../spec.md#scope) is two landings, H3's cut.
M4. The spec's claims are partly stale: "Eight writes at once all failed" is 7 of 8 (EXECUTED); the autocommit failure is at the first write, not first touch (EXECUTED); "Not checked: whether the rename touches anything outside `tests/`" is answered: 12 uses in three `src/` modules, none in the docs (READ).
L1. [Decision 7](../spec.md#decisions): fix text "The pin is a configuration pin: no storage session loads an ORM instance, so `expire_on_commit` has no behaviour to observe; the test reads it off a session the host makes."
L2. The spec does not say what is already built. Fix text: "Built before this spec: one engine per storage on every engine (EXECUTED), zero setting statements per call on Postgres (EXECUTED), and the in-memory refusals of `poolclass`, `pool_recycle` and `pool` (`drivers.py:157-162`)."

## Checked and found clean

The connection an application opens on `storage.engine` beside a call on an in-memory storage: decision 1 closes it, since a clean checkout then sends nothing (INFERRED from `core.py:282-291`).
Postgres isolation pins: carried by asyncpg's `BEGIN ISOLATION LEVEL`, EXECUTED; decision 1 leaves them alone.
The generic floor: declares no session settings and gets no SQLite listener, READ `dialects.py:453-459`, `core.py:134-135`.
The kernel store builds its engine through the same `merge_engine_arguments`, READ `store.py:538`, so every refusal of landing 1 reaches it, and it never receives `pool`, READ `drivers.py:198`.
Outside this spec, EXECUTED: a mount in an attached SQLite schema gets `page_size` 4096 and `cache_size` -2000 on its own database where `main` gets 16384 and -262144; written as its own draft spec.

## Disposition

H1 fixed: decision 2 now refuses `creator` everywhere and `connect_args['autocommit']` on SQLite at construction; the classifier is unchanged.
H2 fixed: decision 4 refuses `async_creator` on SQLite outright, recorded under "Choices taken in the build" with the opt-out not taken.
H3 fixed: a "Landings" section; landing 2 holds the shared pool with its decisions.
M1 fixed: every test criterion names its file and its count.
M2 fixed: decision 1 names the two checkout resets and counts a clean checkout at zero statements.
M3 fixed: with H3.
M4 fixed: the problem section is restated against `bd9bc4d1`.
L1 and L2 fixed with the fix text.

## Verdict

Not yet: H1, H2 and H3, with M1 to M4.
2026-12-04, re-read on the amended draft: Fit to build, landing 1; landing 2 is specified and not built by it.
