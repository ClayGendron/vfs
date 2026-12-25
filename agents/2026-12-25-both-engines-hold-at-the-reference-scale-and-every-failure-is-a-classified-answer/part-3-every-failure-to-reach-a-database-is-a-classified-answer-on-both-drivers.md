# Every failure to reach a database is a classified answer on both drivers

Written on 2026-12-25 against `dev` at `0b0dbfda`, reviewed twice on 2026-12-25; every finding of [the review](reviews/part-3-spec-review.md) is answered in the text. Nothing is built. It is part 3 of [the plan for both engines at the reference scale](plan.md), which serves spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) and criterion 2 of story D7 in [the roadmap](../../context/standards/roadmap.md). It converts eight sources: [a refused connect](../2026-12-04-a-connect-the-driver-refuses-is-answered-as-vfs-and-never-escapes-raw/spec.md), [a connection lost under psycopg](../2026-12-04-a-connection-lost-under-psycopg-is-called-lost-as-under-asyncpg/spec.md), [the code of a doubt](../2026-12-04-a-commit-in-doubt-carries-the-drivers-error-code/spec.md), [a database in `SQL_ASCII`](../2026-12-04-a-postgres-database-in-sql-ascii-is-refused-at-first-touch/spec.md), [shared memory](../2026-12-04-two-storages-on-one-shared-memory-sqlite-database-lock-each-other-out/spec.md), [an attached schema](../2026-12-04-a-sqlite-mount-in-an-attached-schema-gets-its-own-settings/spec.md), [a write beside a batch](../2026-11-21-a-write-beside-a-batch-on-sqlite-is-refused-after-twenty-seconds/spec.md) and [the seam's text](../2026-12-04-the-seam-docstring-states-its-fault-model-and-the-two-halves-of-the-gate/spec.md). It rests on part 2, which gives it three error kinds, and on part 5, which guards the kernel store's commit. It is built after both, in one pull request.

## The outcome wanted

A caller of any verb gets an answer whatever refuses or drops the connection. No exception of a driver reaches it.

- A database that refuses the role is answered `vfs.unavailable.deployment`, not retryable, with the engine's code: `data={"vfs.engine_error": {"dialect": "postgresql", "sqlstate": "28P01"}}`. Today the same call raises `asyncpg.exceptions.InvalidPasswordError`.
- A connection that was cut while it lay idle, or inside a statement, costs the caller nothing. The call runs once more and is served.
- A commit whose outcome is unknown is still answered once, `vfs.unavailable.in_doubt`, and never run again. It now carries the code of the failure where the driver reports one.
- A write that waited for SQLite's one writer and never got it is answered `vfs.unavailable.busy`. The caller sends it again and need not read anything first.
- A database that vfs cannot serve correctly is refused at first touch, before it holds a file: a Postgres database in `SQL_ASCII`, and a second storage on one shared-memory SQLite database.
- A SQLite mount in an attached schema gets the page size, the cache and the journal mode that a mount in the main file gets.
- A text argument that cannot be written as UTF-8 is refused `vfs.invalid` by every verb. The object in `arguments` of `exec` is no text, and the storage that binds it judges it.

It is seen by one table of failures run on both Postgres drivers, by counts of attempts, and by one test over every text argument of every verb.

## Builds on

- **Part 2, [an error line and its flag agree about a retry](part-2-an-error-line-and-its-flag-agree-about-a-retry-and-a-time-carries-its-zone.md).** Specified, not built, and built first. Four of its decisions are relied on.
  - Its decision 1 adds `ErrorKind.deployment` (`vfs.unavailable.deployment`, class `never`) and `ErrorKind.database_busy` (`vfs.unavailable.busy`, class `transient`). It says of the second that it "has no producer in this part. Part 3 gives it its first."
  - Its decision 2 makes the refusals of `schemas.py`, a server too old, a missing vector function and a wrong text encoding `deployment`. The last keeps its keys `found` and `expected`. It leaves a privilege refused inside a running verb to this part.
  - Its decision 4 makes the default of `retryable` follow the kind. `retryable=True` on a kind of class `never` raises `ValueError`. So `classify_failure` passes its flag explicitly at each branch.
  - Its decision 6 keeps the refusal of a closed storage `vfs.unavailable.backend` with a false flag.
- **Part 5, [a call cancelled, closed or carried across a fork](part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md).** Specified, not built, and built first. Its decisions 8 and 9 put the kernel store's commit (`src/vfs/kernel_store/store.py:813`) behind the guard and leave the commits of first touch bare. Decision 9 here needs that: without it a kernel store's transaction that lost its connection at the commit would be run twice. Its decision 13 refuses a storage carried across a fork as a kind of `StorageClosed`, which is asked before first touch and so before decision 14's claim. Its decision 18 takes turns at the dispose inside `EngineCore.close`, which decision 14 runs before it releases a name. Part 3 lands second and merges the constructor and `close`.
- **The commit guard**, `src/vfs/storage/backends/database/commits.py:76`, on `dev`. Every verb that changes a mount commits through it, last. It turns a connection lost at the commit into `CommitInDoubt`, which is not a `DBAPIError` and passes the retry.
- **The retry**, `EngineCore.with_retry` (`src/vfs/storage/backends/database/core.py:202`), and **the classifier**, `EngineCore.classify_failure` (`core.py:241`), both on `dev`.
- **The engine's code in an answer**, `engine_error_data` in `src/vfs/storage/backends/database/failures.py`, on `dev`. Its answer is the `data` of an error, or none where the driver reports no code.

## Terms

- **A refused connect** is a failure to open a connection: the server refused, the server was not there, the driver refused an argument, or the application's own code that runs inside the connect failed.
- **The application's code inside a connect** is a password function in `connect_args`, a `do_connect` hook, a connect listener, an `async_creator`, or the creator of a pool the application made.
- **SQLSTATE** is the five-character code Postgres gives an error. Its first two characters are its class.
- **A lost connection** is one that was open and is gone.
- **A redrive** is one more run of a whole attempt, after a lost connection. **A try** is one of the four that the retry gives to a conflict.
- **In doubt** means that a commit was sent and its answer never came.
- **A held writer** is the writer lock of a SQLite file, held by another transaction for longer than a caller waits.
- **A shared-memory database** is a SQLite database in memory that several connections of one process open by one name, through SQLite's shared cache.
- **The pool** is SQLAlchemy's store of open connections. **An application-made pool** is one the application built and gave in `engine_arguments["pool"]`.
- **An unpaired surrogate** is a code point from U+D800 to U+DFFF in a Python string. It cannot be written as UTF-8.

## What the code does today

Each claim was checked at `0b0dbfda`. The probes are under `probes/part-3/`, each with its output beside it.

**A refused connect raises under asyncpg.** EXECUTED, [the connection probe](probes/part-3/what_a_refused_or_cut_connection_answers_output.md):

| Failure | asyncpg | psycopg |
|---|---|---|
| A wrong password, at first touch and at `install_extensions` | raises `InvalidPasswordError` | `vfs.unavailable`, retryable, no code |
| A missing database | raises `InvalidCatalogNameError` | `vfs.unavailable`, retryable, no code |
| A wrong password, in an application-made pool | raises | `vfs.unavailable`, retryable, no code |
| A port nobody listens on, a host with no address | `vfs.unavailable`, retryable | the same |
| An argument the driver does not know | raises `TypeError` | `vfs.internal` |
| A value the driver refuses | raises `ClientConfigurationError`, a `ValueError` | `vfs.unavailable`, retryable |
| The connection cut while it is being set up | raises `InterfaceError` | `vfs.unavailable.backend` |
| The role's login withdrawn from a mount that serves | the first call `vfs.unavailable.backend`, the second raises | `vfs.unavailable`, retryable |

**A setting the server refuses, and a failure of the application's own code, raise too.** EXECUTED, [the probe of the code inside a connect](probes/part-3/what_the_code_inside_a_connect_raises_output.md). Under asyncpg an unknown name in `server_settings` leaves the connect with code `42704`, and a wrong value with `22023`. Under psycopg neither has a code. A password function whose token service answers an error page raises `json.JSONDecodeError`, a `ValueError`. One that gets a null raises a `TypeError`. A `do_connect` hook that fails raises the same on both drivers, and the docstring of `DatabaseStorage.engine` offers that hook to an application.

The reason is in SQLAlchemy. It wraps a failed connect only when the exception belongs to the driver's own DBAPI classes, and asyncpg's exceptions do not (READ, SQLAlchemy 2.0.52). One case is caught by hand: a refused `CONNECT` privilege, through `is_unwrapped_privilege_refusal` (`schemas.py:124`, `engine.py:351`, `store.py:966`).

**A lost connection is one refused call.** EXECUTED, the same probe. A cut inside a statement, inside the `COPY` of a bulk insert, or while the connection lay idle is `vfs.unavailable.backend`, retryable, after one attempt, on both drivers. With five idle connections cut at once, the first call is refused and the next two are served ([the restart probe](probes/part-3/what_a_restart_and_a_long_schema_name_answer_output.md)).

**A doubt has no code.** EXECUTED. `classify_failure` answers `CommitInDoubt` before it reads the code (`core.py:256`). psycopg reports `57P01` on the underlying error. asyncpg reports none, because its adapter raises an `InterfaceError` of its own.

**A privilege withdrawn under a running verb is `vfs.internal`.** EXECUTED on both drivers, with code `42501`. `is_permanent_defect` holds the whole of class `42`.

**A held writer is a `conflict`.** EXECUTED, [the SQLite probe](probes/part-3/what_sqlite_answers_output.md): four attempts, then `vfs.conflict`, retryable. A read beside it is served.

**Two storages on one shared-memory database lock each other out.** EXECUTED, the same probe. Of four concurrent writes on each, the first storage served four and the second refused four. The error is SQLite's code 6, a locked table, which no wait clears. A database opened through SQLite's `memdb` file system, with no shared cache, served all eight.

**A storage dropped with no close lives on.** EXECUTED, [the probe of a dropped storage](probes/part-3/what_frees_a_dropped_storage_output.md), with automatic garbage collection off. Its host stays after the last outside reference goes, and leaves when Python collects garbage. A host whose statistics pass still runs stays even then, because the pass holds it. A second storage on the name is locked out at that moment today, too.

**An attached schema gets some of the settings.** EXECUTED, the same probe. The attached file has a page size of 4,096 and a cache of 2,000 KiB, where the main file has 16,384 and 262,144 KiB. Its journal mode, `synchronous` and mapped size are right already. `PRAGMA journal_mode = WAL` with no schema changes every attached database, the application's own included.

**A schema nobody attached** is `vfs.unavailable`, retryable (EXECUTED). **A schema name of 64 characters on Postgres** is the same (EXECUTED), from SQLAlchemy's `IdentifierError`.

**A `SQL_ASCII` database is served, and damages answers.** EXECUTED, [the encoding probe](probes/part-3/what_a_database_of_another_encoding_answers_output.md). A write of 50 `é` is served, and `read` with `range=(1, 3)` then answers `vfs.unavailable`, retryable, SQLSTATE `22021`. `SHOW server_encoding` answers `SQL_ASCII` there and `UTF8` on the usual database. The code compares with `UTF-8` (`engine.py:653`), which is how SQLite spells it.

**Seven text arguments are not refused for a surrogate.** EXECUTED, [the surrogate probe](probes/part-3/what_a_surrogate_in_each_text_argument_answers_output.md), over the text arguments of the verbs. `ext` of `glob`, `grep` and `search`, and `query` of `search`, raise `UnicodeEncodeError`. `ext_not` of `search` is `vfs.unavailable`. `ext_not` of `glob` and `grep`, and `columns`, are served. `args` and `env` of `exec` reach the mounted storage as given. Every other text argument of a verb that was run is `vfs.invalid`. The object in `arguments` of `exec` reaches the storage too, and a tool refuses it when it reads it (READ, `src/vfs/tool_input.py:154`, `:195`).

## The problem

**A caller cannot rely on the answer.** The seam promises that a failure is returned and never raised. On the driver that production uses, a changed password breaks that promise at every call. A server that wraps vfs then answers its own caller with a stack trace.

**The advice is wrong where there is an answer.** A role with no rights is told to retry, or is told that vfs has a bug. An agent that obeys the first loops, and a person who reads the second looks in the wrong place.

**A restart of the database is visible to callers.** The reference deployment sends about 5 verb calls a second and about 20 at peak. Each process that holds a pool refuses at least one call after each restart, failover or idle cut, though nothing was changed and the same call succeeds.

**A busy SQLite file tells the caller to read again.** A `conflict` means that a row changed. Beside a 10,000-file batch no row changed. The advice costs an agent a read and a new edit for nothing.

**Two databases that vfs accepts cannot be served right.** Each is a store that takes files first and fails later.

## Decisions

### Refused connects

### 1. Every failure to open a connection leaves the engine as `ConnectRefused`

`ConnectRefused(SQLAlchemyError)` is added to `src/vfs/storage/backends/database/drivers.py`. It keeps the driver's exception as `orig` and as its cause. Its property `sqlstate` answers `sqlstate_attribute(orig)`, or `None`. Every handler that catches a verb's failure already catches `SQLAlchemyError` (`backend.py:1828`, `:2297`, `:2323`, `:2536`, `acceptance.py:114`), so none is edited.

It is raised in one place: a wrapper on the `raw_connection` method of the synchronous engine. `EngineCore.__init__` installs it by `answer_refused_connects(bind)`, in `drivers.py`, for every profile but SQLite's. The wrapper passes on any `SQLAlchemyError` unchanged, such as the pool's `TimeoutError`. It turns any other `Exception` into `ConnectRefused`. It does not catch a `BaseException`, so a cancellation passes.

Decided 2026-12-25: the wrapper and not a `do_connect` listener, because the listener misses two of the cases in the table above. SQLAlchemy sends `do_connect` only from the connect function it makes itself, so an application-made pool never sends it. The event is also over before the connection is set up, and asyncpg sends its codec statements during that set-up. Every connection of a session or of an engine is drawn through `raw_connection`, a pre-ping's included. EXECUTED under [the prototype](probes/part-3/prototype.py): the table's cases, both of these included, raise nothing. `ty` accepts the assignment (EXECUTED on a file of six lines).

An engine copied by `AsyncEngine.execution_options` would not carry the wrapper. vfs makes no such copy (READ), and the docstring of `answer_refused_connects` says that none may be made.

SQLite is left out, because `aiosqlite` raises SQLite's own classes and SQLAlchemy wraps them today.

### 2. The SQLSTATE decides the kind of a refused connect, and the message never does

`classify_failure` judges `ConnectRefused` directly after `StorageClosed`:

| `sqlstate` | Kind | Flag | Detail, after the context |
|---|---|---|---|
| class `28` | `deployment` | false | `could not connect: the database refused this role's login; check the user, the password and the server's access rules` |
| `3D000` | `deployment` | false | `could not connect: the database this URL names does not exist` |
| `42501` | `deployment` | false | `could not connect: this role may not connect to the database; grant it CONNECT` |
| any other of class `22`, `42` or `0A` | `deployment` | false | `could not connect: the server refused a setting of the connection: ` and the driver's text |
| `53300` | `backend_unavailable` | true | `could not connect: the server has no connection left for this role` |
| none, and `orig` is an `ssl.SSLCertVerificationError` | `deployment` | false | `could not connect: a certificate was not accepted: ` and the driver's text |
| none, and `orig` is a `ValueError`, a `TypeError` or the DBAPI's `ProgrammingError` that the driver or SQLAlchemy raised | `deployment` | false | `could not connect: the driver refused an argument: ` and the driver's text |
| any other, or none | `backend_unavailable` | true | `could not connect: ` and the driver's text |

The rows are asked from the top. The context is the caller's, such as `First touch`. `data` is `engine_error_data(profile, exc)` in every row, so it holds the code or is absent. For a refused role or database vfs's own words are used, because the driver's text names the role or the database. This is the rule that `first_touch_refusal` states for itself (`schemas.py:150`). For a refused setting the driver's text is kept, because it names the setting to change.

`could not connect` with no code covers a server that is not there, which a retry can clear. An uncoded `InterfaceError` is there too.

A setting that the server refuses and an argument that the driver refuses are `deployment`, because no wait changes either. Class `0A` is there for a server that cannot serve the client's encoding, as with a database in `MULE_INTERNAL`. The class of the exception is read, and never its text. `TypeError` is among them so that a misspelt argument answers alike on both drivers. The DBAPI's class is read as `dialect.loaded_dbapi.ProgrammingError`.

**Who raised it is read from the traceback.** The class alone does not say that the driver refused an argument, because the application's code inside a connect raises the same classes when its token service is out. `raised_by_the_driver(dialect, exc) -> bool` in `drivers.py` answers. It follows `exc.__traceback__` to its last frame and reads that frame's module name, `__name__`. It answers true where the first part of the name is `sqlalchemy` or equals `dialect.driver`, and false for an exception with no traceback. EXECUTED, [the same probe](probes/part-3/what_the_code_inside_a_connect_raises_output.md): a misspelt argument was raised in `sqlalchemy` or `psycopg`, and a refused value in `asyncpg`. Each failure of a password function, a `do_connect` hook, a connect listener and an `async_creator` was raised in `json` or in the application's module. Each of those is `backend_unavailable`, retryable, and the next call may succeed.

Decided 2026-12-25: the traceback and not a look at the engine arguments, because a `do_connect` hook and a connect listener are put on the engine and stand in no argument.

A doubtful case falls to retryable. A flag wrongly true costs one more call, and a flag wrongly false ends the work. One such case is an argument of a wrong type that Python's own library refuses: `timeout="soon"` raises its `TypeError` in `asyncio`. It is retryable, and the text names the type.

A certificate has a row of its own, because its class is a `ValueError` raised in `ssl`, and a person must act before it is accepted. The cause stays on the exception, which SQLAlchemy's logging and a debugger still show.

**psycopg gives no code for a refused connect.** A wrong password there is `backend_unavailable`, retryable, and so is a setting given through `options`. The driver's text would tell the two apart, and it is translated by the server's language setting, so it is not read. The reference page says so.

### 3. The special case for a refused `CONNECT` goes away

`is_unwrapped_privilege_refusal` is deleted, with the two `except Exception` handlers that call it (`engine.py:348-353`, `store.py:965-969`). `first_touch_refusal` returns `None` for a `ConnectRefused`, and `KernelStore._classify` gives one to the core before it reads the privilege. Otherwise both would answer with words about a schema or about tables. Where part 4 has landed, the handlers of `ensure_ready` stand in one private method that first touch and `migrate` share, so the first of the two is deleted there, and a refused connect is handled there once.

A refused `CONNECT` at first touch then loses its `data["schema"]` and gains nothing else. The code stays.

### 4. `install_extensions` catches what first touch catches

Its handler (`engine.py:380`) becomes `except (SQLAlchemyError, OSError)`, which holds `StorageClosed` too (`closing.py:37`). A `ConnectRefused` goes to `classify_failure` before the privilege branch. That branch answers `permission_denied` for a role that may not install, and stays. EXECUTED: with the wrapper alone, a wrong password still raised here.

### 5. A refused connect is not retried by vfs

`with_retry` does not catch `ConnectRefused`, `53300` included. A full server is not helped by four more tries from each caller. The answer says it is retryable, and the caller's pace decides.

### Rights withdrawn from a mount that serves

### 6. A refused privilege is judged before the statement defects

`classify_failure` asks `is_insufficient_privilege(exc)` before `is_permanent_defect(exc)`. The answer is `deployment`, with the detail `{context} failed: this database role lacks a privilege the statement needs: {origin}` and the code. The driver's text is kept, as it is for a defect today, because it names the table to grant.

Decided 2026-12-25 in the plan: a privilege is the role's to fix and never a bug of vfs.

### Lost connections

### 7. A connection is lost when the flag, the dialect or the code says so

`is_disconnect` (`dialects.py:874`) reads, in this order:

1. A bare `ConnectionError` is a loss. It is the class of `OSError` that Python raises for a reset or a broken pipe. Any other `OSError`, a `TimeoutError` included, is none, as today.
2. The flag SQLAlchemy wrote, as today.
3. A SQLSTATE of class `08`, or one of `57P01`, `57P02`, `57P05`, `25P03` and `25P04`. The set is a constant, `_LOST_CONNECTION_SQLSTATES`.
4. The dialect's own test, as today.

The five codes are the ones with which Postgres ends a session: an administrator's end, a crash of another backend, the idle limit, the idle limit inside a transaction, and the limit on a transaction. After each the connection is gone, so the code is as sure as the flag. `57P03`, a server that is starting, belongs to a refused connect and is not in the set.

**Every reader of the flag asks this function.** `_probe_vector_function` (`engine.py:633`) and `probe_durability` (`durability.py:61`) read `exc.connection_invalidated` alone today. Both ask `is_disconnect` in its place, so that a loss known only by its code goes to the retry and is not answered as a missing extension. `probe_durability` takes the dialect as its third argument, before the schema.

The guard of the commit asks the same function (`commits.py:77`), and its answer does not change. It already puts every failure of a commit in doubt, except a retryable code on a living connection, and none of these codes is retryable.

### 8. A call whose connection was lost before its commit runs once more, whole

`LOST_CONNECTION_REDRIVES: Final = 1` is a module constant of `core.py`. `with_retry` catches `ConnectionError` beside `DBAPIError` and `StaleSnapshot`. For each failure it asks, in this order:

1. Is it a `StaleSnapshot`, or retryable by the profile? Then it is one of the four tries, as today.
2. Is it a lost connection, and is a redrive left? Then the attempt runs again at once.
3. Otherwise it is raised, as today.

The redrive is not one of the four tries and does not wait. A wait serves two rivals that collided, and here there is no rival. A call can therefore run five times at most. A second loss is answered `vfs.unavailable.backend`, retryable, as today. Losses are counted for each call, not for each try.

**Why it is safe.** An attempt opens its own session, and its commit is its last act. The guard turns a loss at that commit into `CommitInDoubt`, which `with_retry` does not catch. So a loss that `with_retry` sees came before the commit was sent, and the first attempt can never land. The server rolls it back when it sees that the connection is gone. Until then the second run waits for any row the first had locked, as a call sent again by the caller would. A verb that commits in several transactions runs each one through `with_retry` alone, so only the lost one runs again. The commits of first touch and of the schema step have no guard, and stay bare: a second run finds what the first made, which first touch already does for two processes that race.

**What the redrive draws.** SQLAlchemy marks the whole pool stale when it sees a loss. EXECUTED under the prototype: with five idle connections cut at once, the next call was served on both drivers.

`pool_pre_ping` stays off by default. It costs a round trip for each checkout, and it does not cover a cut inside a statement.

### 9. A database in one connection gets no redrive

Where the pool is a `StaticPool`, the redrive count is 0. There the lost connection was the database. A second run would meet an empty one before first touch has made its tables. EXECUTED: the write is answered `vfs.unavailable.backend` after one attempt, as today.

The kernel store runs its transactions through the same `with_retry` (`store.py:785`). It gets the redrive with no edit, once part 5's guard stands on its commit. A transaction that sends no commit through the guard must not be added there. The docstring of `with_retry` says so: "An attempt's commit is its last act, and goes through the guard."

### 10. A doubt carries the code of the failure behind it

The branch for `CommitInDoubt` passes `data=engine_error_data(self.profile, exc.__cause__)`. The guard sets that cause (`commits.py:79`). The kind stays `vfs.unavailable.in_doubt` and the flag stays false.

The code says how the connection ended. It does not say that the commit failed, and the docstring says that. Under psycopg it is `57P01` for an ended backend. asyncpg gives none for the same cut, and `data` is then absent (EXECUTED on both).

### A held writer on SQLite

### 11. A held writer that never came free is `vfs.unavailable.busy`

`classify_failure` tells the two causes of a `StaleSnapshot` apart. Where the retryable link of the exception's chain is a SQLite error with code 5, the answer is `ErrorKind.database_busy`, retryable, with the detail `{context} waited for the database's one writer and gave up: {exc.context}` and the code. `retryable_link` (`dialects.py`) finds that link today. Every other `StaleSnapshot` stays a `conflict`: a guard's own signal, a Postgres serialization failure and a deadlock.

`KernelStore._unavailable` (`store.py:1056`) does the same, and answers `database_busy` in place of `vfs.unavailable` for code 5. Its other exhausted tries keep their kind.

Decided 2026-12-25 in the plan: `busy`, because no row changed under the caller and reading again is the wrong advice. The code that branches on `conflict` was read: `writes.py:472`, `embed.py`, `acceptance.py`, `pairs.py`, `rewind.py` and `session_guard.py:883`. None depends on the busy case.

### 12. The wait for the writer stays as it is

Four tries of five seconds stay, about twenty seconds in all. A batch does not give the writer up half way, because its change is one transaction. A longer wait would hold an agent for the length of a batch. A deployment whose writers meet often belongs on Postgres, and part 9's page for SQLite says so.

### Databases vfs cannot serve

### 13. A Postgres database in `SQL_ASCII` is refused at first touch

The profile of Postgres gets `text_encoding_probe="SHOW server_encoding"`. A new field beside it, `refused_encodings: frozenset[str]`, empty by default, names the answers that are refused: `UTF-16le` and `UTF-16be` for SQLite, `SQL_ASCII` for Postgres. `_probe_text_encoding` refuses when the answer is in the set. It no longer compares with one spelling of UTF-8, since the two engines spell it differently.

The kind is `deployment` and `data` is `{"found": "SQL_ASCII", "expected": "UTF-8"}`. The detail keeps its first words, `the database stores text as SQL_ASCII`, and goes on: `vfs stores text as UTF-8 and needs an engine that knows it; make the mount in a new database with that encoding`. One detail serves both engines.

No other encoding of Postgres is refused. The server converts from the client's UTF-8. EXECUTED: a `LATIN1` database served the write of `é` and the same range. A character that `LATIN1` lacks fails there, which is under "Left as it is".

### 14. A second storage on one shared-memory database is refused while the first is open

`drivers.py` gets a register: a `weakref.WeakValueDictionary` from the database's name to the host that uses it, with a `threading.Lock`. Three functions stand beside it.

- `shared_memory_name(url) -> str | None` answers `url.database` where vfs holds the database in one connection, `uri` is on and the query holds `cache=shared`. It answers `None` otherwise. The first is the test that `merge_engine_arguments` makes (`drivers.py:176`), `lives_in_one_connection(url) or _memory_read_as_file(url)`. The first half alone misses `file::memory:`, which SQLAlchemy reads as a file and which locks a second storage out too (EXECUTED, [the probe of the register](probes/part-3/round-2/what_the_register_of_shared_memory_rests_on_output.md)).
- `claim_shared_memory(name, holder) -> EngineHost | None` records the holder and answers `None` where the name is free or already the holder's. Otherwise it answers the host that has the name.
- `release_shared_memory(name, holder)` frees a name that the holder has.

`EngineHost._first_touch` claims before its first statement. It raises `StorageClosed` before the claim where the gate is shut, so a closed host never takes a name. No `await` stands between the two. This is for a first touch that a close overtakes: `ensure_ready` asks the gate before it waits for the first-touch lock, and not after. EXECUTED, [the probe of the register](probes/part-3/round-2/what_the_register_of_shared_memory_rests_on_output.md): without the check, the second of two first calls took the name again after the close had released it, and with it the name stayed free. Both calls are answered as a closed storage in either case.

A refusal is `deployment`, with the detail `another storage of this process has the shared-memory database {name} open, and two would lock each other out; give both mounts one storage, or name a second database` and `data={"database": name}`. A failed first touch keeps the claim until `close`, so that its next try is judged alike. `start` followed by a verb claims again.

**The release is part of the dispose.** `EngineHost.close` hands `dispose_once_empty` one function that disposes the engine and then releases the name. A close that was cut short leaves both to the last session in hand (READ, `engine.py:538`, `closing.py:83`), so the name is never free while a connection is open. A dispose that was itself cancelled releases nothing, and the next `close` finishes both.

**A storage dropped with no close.** The map is weak. A host stands in a reference cycle with its engine's listeners, and a storage in a file system stands in one with that, so a dropped host leaves the map only when Python collects garbage. `EngineHost` therefore does this when its claim is answered with another host:

1. It asks that host's new property `in_use`: whether a session is in hand (a new property `SessionGate.in_hand`) or the statistics pass runs. If so, the claim is refused.
2. Otherwise it drops its own reference to that host, calls `gc.collect()` once, outside the register's lock, and claims again. A name still taken is refused.

Each host collects once in its life, so a mount that was configured wrongly does not pay for a whole collection at every call. A name whose holder is dropped after that one collection is free when Python's own collection runs. EXECUTED, [the probe of a dropped storage](probes/part-3/what_frees_a_dropped_storage_output.md): one collection freed the host of a dropped file system whose pass had ended, and the second storage was served. While the pass still ran the host stayed. That call is refused, as it is locked out today, and a call after the pass has ended is judged afresh. The dropped database's files are not promised to the second storage: SQLite keeps them only as long as a connection to them.

The claim is made at first touch and not in the constructor, because a constructor does no refusal of a live state elsewhere, and a storage that is never used holds nothing.

A `memdb` database is registered only where its URL asks for `cache=shared`. Without it SQLite locks the database as it locks a file, and two storages on one were both served. With it the second storage was locked out like any other (EXECUTED for both, [the probe of the register](probes/part-3/round-2/what_the_register_of_shared_memory_rests_on_output.md)). One storage on a shared-memory database is served as today.

### 15. The settings of a SQLite file are sent with a schema's name

The profile's `session_settings` is split in two, by what SQLite scopes to a connection and to a database.

- `session_settings` keeps `busy_timeout`, `case_sensitive_like` and `analysis_limit`. They are spelled as today.
- `database_settings`, a new field, holds `PRAGMA {schema}.synchronous = FULL`, `PRAGMA {schema}.mmap_size = 8589934592` and `PRAGMA {schema}.cache_size = -262144`.
- `file_settings` becomes `PRAGMA {schema}.page_size = 16384` and `PRAGMA {schema}.journal_mode = WAL`.

Each is formatted with a schema that the dialect has quoted, as `durability_probe` is. `EngineCore` takes `schema: str | None = None`. `EngineHost` passes the mount's, and the kernel store passes none.

**When they are sent.** The connect listener sends `session_settings`, then `database_settings` for `main`: six statements, as today. An application attaches its schema in a connect listener of its own, which runs after vfs's. So the attached schema's `database_settings` are sent at the connection's first checkout, from the checkout listener, and `record.info` marks it done. A mount with no schema, or with the schema `main`, sends nothing there. `apply_file_settings` sends the file settings for `main` and then for the attached schema.

EXECUTED under a patch of the same shape: the attached file has pages of 16,384 bytes and the full cache, and the three settings were sent once for each connection.

**A file that exists keeps its page size.** SQLite fixes it with the first table. Such a mount works as before.

**A setting the application made for its attached database.** One made in a connect listener is overwritten at the first checkout. A mount in a schema whose listener sets `PRAGMA tenant.synchronous = NORMAL` declares `relaxed` today, and declares `full` after this part. One made in a checkout listener stands, because that runs after vfs's own, as `test_a_mount_in_an_attached_schema_reads_its_own_databases_setting` does. This changes what such an application has today.

**Another attached database is left alone.** The journal mode is no longer sent without a name, so an application's own attached file keeps its own. This changes what such an application sees today, and it is the lesser surprise.

### 16. A schema that cannot exist is `deployment`

- **SQLite, not attached.** Before the file settings, first touch reads the names of `PRAGMA database_list` where a schema is named. If the name is absent, compared without case, the answer is `deployment`, with the detail `no database is attached as {schema}; attach it in a connect listener on the storage's engine` and `data={"schema": schema}`. The first checkout reads the same list before it sends decision 15's settings, and sends none for an absent name, so it raises nothing.
- **Postgres, a name that is too long.** `first_touch_refusal` answers SQLAlchemy's `IdentifierError` with `deployment`, the detail `{text}; name a shorter schema`, where `{text}` is SQLAlchemy's own, and `data={"schema": schema}`. No connection is needed to judge it, and no wait shortens a name.

### Text that is not UTF-8

### 17. Every text argument refuses an unpaired surrogate as `invalid`

`src/vfs/params.py` gets a value rule, `Encodable(param)`, beside `Words` and `Environment`. It refuses a text, a set or sequence with an item, or a mapping with a name or a value, that cannot be written as UTF-8, with `{op} {param} must be text that UTF-8 can hold, got a lone surrogate`. `VALUE_RULES` holds it for `ext` and `ext_not` of `glob`, `grep` and `search`, for `query` of `search`, for `columns` of each verb that takes it, and for `args` and `env` of `exec`. In each verb the new rules come after those that stand there, in the order of the verb's rows in `PARAMS`. The verbs that take `columns` are `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search` and `traverse`.

The rule is named for these and not put in the check of every string, because every other text argument that was run is refused already with words of its own, which tests hold. `arguments` of `exec` gets no rule: it is an object of any depth, the kernel hands it on as given, and a tool judges it whole. EXECUTED with a stand-in rule at the gate, over the nodes of `test_words.py`, `test_tools.py` and `test_call.py` that hand such a word or environment to a program, a tool or an MCP server, and over `test_call_log_text.py`: the exit status stays 2, the kind stays `invalid`, and one node changes, by its words. A body is not encoded a second time.

### The seam's text

### 18. The seam's module docstring states the fault model and the gate

The module docstring of `src/vfs/storage/protocol.py` gains two sections after "The atomic unit.". The first is this text:

```text
**The fault model.** The engine owns media faults and the atomic
commit. The ``durability`` trait says what a commit means on this
mount. Engines fail in part, by a timeout, a deadlock, a lost
serialization race or a dropped connection. Each failure is classified
and returned on the result, and none is raised. A retryable outcome
discards the session and runs the whole method again from its first
read. A method that keeps losing to other changes returns a retryable
``conflict``. One that never got SQLite's writer returns a retryable
``database_busy``. A connection lost before the commit was sent runs
the method once more, and a second loss is a retryable
``backend_unavailable``. A connection lost at the commit is
``in_doubt``, and is never run again. A database that refuses this
deployment, by its role, its name, its version or its encoding, is
``deployment``, and no retry clears it. A value over the engine's own
limit for one value is ``unsupported``. A statement the engine rejects
as malformed is ``internal`` and is never retried. Any other engine
failure is ``unavailable`` and retryable. A failure classified from an
engine's error carries the engine's own code in
``data["vfs.engine_error"]`` where the driver reports one. The tables
are private to vfs, so a row changed outside these methods, by a job
or a migration that holds SQL credentials, is outside the contract.
Identities are never reused. An entry id is minted once, and an index
epoch that a failed build left behind is skipped.
```

The second, "**The gate.**", is the source's text, word for word, from decision 1 of [its spec](../2026-12-04-the-seam-docstring-states-its-fault-model-and-the-two-halves-of-the-gate/spec.md). Its sentence on the mount's declared capabilities stays, because no landed work derives a verb for a storage.

Each section stands once. A kind is named by its member of `ErrorKind`.

### The order of the classifier

### 19. `classify_failure` asks in one order

The order after this part: a closed storage; a refused connect (decision 2, its rows from the top); a doubt (10); a held writer (11); any other stale snapshot; a lost connection (7); a value too large; a refused privilege (6); a statement defect; and `vfs.unavailable`, retryable, for the rest. The docstring lists it. A lost connection stands before the privilege, since a code on a dead connection says how it died.

Whichever of this part and [part 2 of the search half of spec 9](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) lands second gives the branch for a refused connect the keyword `words_apart`. When it is true, the message ends with the driver error's type name, and the driver's text stands in `data["words"]` alone.

## Cost

| What is added | Rides on | Count | Bound |
|---|---|---|---|
| The wrapper on `raw_connection` | per checkout | One Python call, no statement | One frame |
| A redrive | per lost connection | At most one more run of a call that failed. A 10,000-file batch cut at its end runs whole once more, inside the caller's one call | `LOST_CONNECTION_REDRIVES = 1` |
| `SHOW server_encoding` | per storage, at first touch | 1 statement | Once in a storage's life, and again after a failed first touch |
| `PRAGMA database_list` | per storage and per connection, only for a named schema on SQLite | 1 each | Once for each, by `record.info` |
| The attached schema's settings | per connection, the same mounts | 3 statements | Once for each connection |
| The register of shared memory | per storage | 1 entry | Weak; gone with the storage |
| A garbage collection | per storage whose name is taken | 1 at most, on the event loop | Once in a host's life, and none where the holder is in use |
| The walk of a traceback | per uncoded refusal of a connect | One step for each frame | The depth of one connect |
| The rule for surrogates | per verb call | One test of each `ext`, `columns` and `args` item, each entry of `env`, and `query` | The length of the argument |

No statement is added to a verb that succeeds. No lock on a database is added, and no read waits for anything new. The lock of the register is held for one look at a dictionary.

During an outage each call tries to open a connection once at most, because a refused connect is not retried. A call that held a connection when the outage began tries once more than today. At the peak of 20 calls a second that is at most 20 attempts a second across the deployment.

## Left as it is

- **A write of a character that a `LATIN1` database lacks** is `vfs.unavailable`, retryable, SQLSTATE `22P05` (EXECUTED). The flag is wrong there. The plan refuses `SQL_ASCII` alone, and this case damages no stored file.
- **An argument of a wrong type that Python's library refuses inside a connect** is `backend_unavailable`, retryable, by decision 2.
- **Any other uncoded engine failure** stays `vfs.unavailable`, retryable.
- **An in-memory SQLite database whose one connection is lost.** The call after the loss answers `no such table`, and the one after that finds an empty mount (EXECUTED for the first; the second is READ from `_rearm`). Its data is gone either way.
- **A shared cache over a file on disk.** It is not in memory, so no register covers it. SQLite's own documentation advises against it.
- **A shared-memory name in a forked child.** The child inherits the register, and a close there disposes nothing by part 5's decision 13, so a name that was open at the fork stays taken in the child until the inherited storage is dropped. The child names another database (INFERRED).
- **Spellings of one shared-memory name.** Two URLs that name one database in two spellings are two names to the register. One name used both under `memdb` and without it is one name to the register, so the second storage is refused though the databases are two.
- **The mount methods and the constructors of values.** `add_mount`, `remove_mount`, `update_mount` and `install_extensions` raise `ValueError` for a path that is not lawful, as their docstrings say (`base.py:1008`). `Entry` and `session()` raise a validation error of their own class. None is a driver's exception.
- **The pool's size, its how-to pages and a transaction pooler.** They are part 9's.
- **The names of `retry_attempts` and `retry_base_delay`.** Neither counts the redrive.

## Tests

Each is written first and seen failing. Every engine test runs under `VFS_TEST_POSTGRES_URL`. One marked "both drivers" is parametrized over `DRIVER_LEGS` and runs under `VFS_TEST_POSTGRES_PSYCOPG_URL` too. None reads a clock.

**`tests/storage/database/test_connects.py`, new.**

- `test_a_refused_connect_is_classified_and_never_raised`, both drivers. A table: a wrong password, a missing database, a role with no login, a role refused `CONNECT`, a dead port, an unknown host, an argument the driver does not know, a value it refuses, a setting with an unknown name and a setting with a wrong value. The settings are given in `server_settings` under asyncpg, and are `deployment` with `42704` and `22023`. They are given through `options` under psycopg, have no code, and are `backend_unavailable`. Each row holds the kind, the flag and the code for each driver. The same rows run through a verb and through `install_extensions`.
- `test_a_pool_the_application_made_answers_the_same`, both drivers: the password row, with `engine_arguments={"pool": ...}`.
- `test_a_connection_cut_while_it_is_set_up_is_answered`, both drivers.
- `test_a_login_withdrawn_from_a_serving_mount_is_deployment`, asyncpg: the call after the idle cut is `deployment` with `28000`.
- `test_a_full_server_is_retryable_and_tried_once`, both drivers: a role made with `CONNECTION LIMIT 0`, as `test_engine.py:1194` makes it, through a verb and through the kernel store. asyncpg holds `53300`; psycopg holds no code. One attempt is counted.
- `test_a_failure_of_the_applications_code_in_a_connect_is_retryable`. Under asyncpg a password function raises `json.JSONDecodeError`, and one raises a `TypeError`. Under both drivers a `do_connect` hook, a connect listener and an `async_creator` raise a `TypeError`. Each answer is `backend_unavailable`, retryable, and the call after the code recovers is served.
- `test_a_certificate_that_is_not_accepted_is_deployment`: a stand-in `ssl.SSLCertVerificationError`, with no server.
- `test_every_code_of_a_refused_connect_has_its_row`: decision 2's table over stand-in errors, with no server, `42501` beside another code of class `42`.
- `test_the_pools_timeout_is_not_a_refused_connect`: a pool of one, held, with `pool_timeout` at its least; the answer is `vfs.unavailable`.
- `test_a_cancelled_connect_stays_a_cancellation`.
- `test_no_detail_of_a_coded_refusal_names_the_role`: the leak test. The detail of the password and database rows holds neither the role nor the database.

**`tests/storage/database/test_commits.py`.**

- `test_an_idle_cut_is_one_more_attempt_and_the_call_is_served`, both drivers, a read and a write. The spy counts two sessions. This is criterion 2 of story D7.
- `test_every_idle_connection_cut_at_once_is_one_more_attempt`, both drivers, with five.
- `test_a_second_loss_is_answered_after_two_attempts`, both drivers.
- `test_a_cut_inside_a_bulk_copy_is_served_and_lands_once`, both drivers: the rows are counted.
- `test_a_loss_and_a_conflict_are_counted_apart`: a stand-in attempt that loses once and conflicts three times is served on its fifth run; one that conflicts four times is answered after four.
- `test_a_doubt_carries_the_drivers_code_and_is_never_run_again`, both drivers: one attempt; psycopg holds `57P01`, asyncpg holds no `data`.
- `test_an_in_memory_database_is_not_run_again`.

These stand today and move:

- `TestAGuardedCommit::test_a_connection_lost_inside_the_statement_is_backend_unavailable` counts one session. It now loses the connection twice and counts two. It was run under the prototype and fails as it stands (EXECUTED).
- `test_a_backend_ended_inside_a_statement_is_backend_unavailable` ends one backend while a second connection holds the row, and awaits the write before it releases the row. Under this part the second run waits for that row, so the test never ends (EXECUTED: it was stopped at its deadline under the prototype, and passes on the tree). It releases the holder once the backend has ended, expects the write served on two sessions, and is renamed `test_a_backend_ended_inside_a_statement_is_run_once_more`.

**`tests/storage/database/test_dialects.py`.** `is_disconnect` over the codes of decision 7, a bare `ConnectionResetError`, and a plain `OSError`, which stays none (`:394` stands).

**`tests/storage/database/test_durability.py`.** `test_a_loss_known_by_its_code_is_raised_to_the_retry`: a stand-in error with `57P01` and no flag leaves `probe_durability`. The helper at `:60` passes the dialect. `test_engine.py` holds the same for `_probe_vector_function`.

**`tests/storage/database/test_engine.py`.**

- `test_a_verbs_privilege_refusal_is_still_internal` becomes `test_a_verbs_privilege_refusal_is_deployment`, on the Postgres leg.
- `test_a_connect_failure_other_than_a_refused_privilege_is_raised_as_before` (`:1194`) and `test_an_unwrapped_driver_error_at_first_touch_is_answered_only_for_a_refused_privilege` go. `test_connects.py` holds what replaces them. The refused-`CONNECT` test beside them loses `data["schema"]`.
- `TestBusyWriter::test_a_write_behind_a_held_lock_gives_up_after_four_tries_and_changes_nothing` expects `database_busy`, and the docstring of the class says so.
- `test_a_database_in_sql_ascii_is_refused_and_one_in_latin1_is_served`, Postgres: it makes the two databases from `template0` and drops them. The refusal holds `found` and `expected`, and no table was made.
- `test_the_encoding_is_asked_once_a_storage`, Postgres: one `SHOW server_encoding` over three calls.
- `test_a_schema_nobody_attached_is_deployment` on SQLite, `test_a_schema_name_too_long_is_deployment` on Postgres.
- `test_a_second_storage_on_one_shared_memory_database_is_refused_until_the_first_closes`: refused, then served after the close. Beside it: one storage that closes and starts again is served, two names are served, and `memdb` is served. The refusal has three rows: a named database, `file::memory:`, and `memdb` with `cache=shared`.
- `test_a_close_cut_short_frees_the_name_with_its_last_session`: refused while the session is in hand, served after it ends.
- `test_a_storage_dropped_with_no_close_frees_its_name`, with automatic collection off: one row for a bare storage and one for a storage in a file system, each written to, its statistics pass settled, then dropped; the second storage is served. The driver warns with a `ResourceWarning` for each connection that is collected open (EXECUTED, [the probe of the register](probes/part-3/round-2/what_the_register_of_shared_memory_rests_on_output.md)), and the suite makes one an error (`pyproject.toml:179`), so the part of the test that drops the storage and makes the second call runs under `warnings.catch_warnings()` with that class ignored.
- `test_a_first_touch_overtaken_by_a_close_claims_nothing`: two first calls at once, the first held before its first statement, and a close; both are refused, and another storage on the name is served.
- `test_a_refused_storage_collects_garbage_once`: `gc.collect` is counted over three refused calls, one; and none while the holder has a session in hand.
- `test_an_attached_schema_gets_the_files_settings`: the five values equal those of `main`; a third attached file keeps its journal mode; the settings are counted once for each connection.

**Others.**

- `tests/storage/database/test_failures.py`: `test_a_write_that_outlives_its_retries_on_busy_carries_sqlite_busy` and `test_a_read_and_first_touch_that_outlive_their_retries_carry_the_field` expect the new kind. `test_the_other_classified_sites_carry_the_field` gains the doubt with a coded cause.
- `tests/storage/database/test_core.py`: `SETTINGS_PER_CONNECTION` adds `len(SQLITE.database_settings)`, the helper `_settings` counts the formatted `database_settings` too, and `TestFileSettings` reads the formatted statements. `STAMP` in `tests/support/cancelled_callers.py` adds `database_settings`, formatted with `main`, after the session settings. `tests/test_command_line.py:29` formats the file setting with `main`.
- `tests/storage/database/test_schemas.py:206-211` goes with its function.
- `tests/storage/database/test_replays.py::test_a_second_send_waits_its_bound_then_answers_conflict`: the SQLite leg expects `database_busy`, Postgres stays `conflict`, and the name ends in `then_is_refused_retryably`.
- `tests/kernel_store/test_store.py`: a wrong password raises `KernelStoreUnavailable` whose error is `deployment`; the held writer's error at `:741` is `database_busy`, and the warning at `:1159` keeps the kind `unavailable` with the new words; a connection cut before the commit is two attempts and one row; one cut at the commit is one attempt. `test_a_lost_connection_in_a_store_try_is_backend_unavailable` counts two tries. `test_a_store_whose_role_is_refused_connect_raises_its_one_exception` expects `deployment` and loses `data["schema"]`. `test_an_unwrapped_driver_error_at_the_stores_first_touch…` goes.
- `tests/kernel_store/test_behind.py`: `test_drain_raises_when_its_flush_fails` and `test_a_drain_behind_a_failed_flush_raises` expect `database_busy`.
- `tests/fixtures/params/table.json`: `value_rules` gains the `Encodable` rows of decision 17, which `tests/test_steps.py::test_the_rules_are_unchanged` reads.
- `tests/programs/test_words.py::test_a_refusal_says_what_it_refused` expects decision 17's words for a word with a surrogate.
- `tests/storage/test_protocol.py::test_the_seam_docstring_states_the_three_contracts_once` and `::test_the_fault_model_names_only_what_the_tree_declares`. The second holds each double-backquoted name of the section to a member of `ErrorKind`, a key of `TRAIT_KEYS`, or a text that begins `data[`.
- `tests/base/test_unencodable_text.py::test_every_text_argument_refuses_a_lone_surrogate`, on SQLite. It is driven by `PARAMS`, so a new argument of kind `str`, `str_seq`, `str_set` or `str_map` joins by itself; one with no lawful call to put it in fails the test until a call is written. `exec` runs against a recording storage, which is not called. Every answer is `invalid`, and none is raised.

Two tests build a storage on `file::memory:?cache=shared` (`tests/storage/test_memory.py:60`, `tests/storage/database/test_statistics.py:491`). Each must close it, or the register refuses the next one in the same process while the first is alive.

## Scope

**In.** Under `src/vfs/storage/backends/database/`: `core.py` (`__init__`, `with_retry`, `classify_failure`, `apply_file_settings`, the two SQLite listeners), `dialects.py` (`is_disconnect` and the profile's fields), `drivers.py` (`ConnectRefused`, the wrapper, `raised_by_the_driver`, the register), `closing.py` (`SessionGate.in_hand`), `durability.py` (`probe_durability`), `engine.py` (`ensure_ready`, `install_extensions`, `_first_touch`, `_probe_text_encoding`, `_probe_vector_function`, `in_use`, the claim, the release in `close`), `schemas.py` (`first_touch_refusal`, and the function that goes), and one docstring paragraph in `backend.py`. Then `src/vfs/kernel_store/store.py` (`_first_touch`, `_unavailable`, `_classify`), `src/vfs/storage/protocol.py` (the docstring), `src/vfs/params.py` (one rule), the tests above and the pages below. `failures.py` needs no edit: it reads `orig`, which `ConnectRefused` has.

**Out.** The three kinds and the words of an error line are part 2's. The commit guard of the kernel store is part 5's. The pages on running each engine are part 9's. No table changes, and `SCHEMA_FORMAT_VERSION` stays.

## What the docs must say

- `documentation/reference/python-api/results.md`, "What an Error Says": a short table of what a failure to reach a database answers, with the kind, the flag and what to do. It says that under psycopg a refused login has no code and is `vfs.unavailable.backend`. It says that a failing password function or `do_connect` hook is `vfs.unavailable.backend` and may be retried.
- `documentation/reference/python-api/storage.md:36`: a second send on SQLite answers `vfs.unavailable.busy`, and on Postgres a `conflict`. Both are retryable.
- `documentation/how-to/take-vfs-to-production.md`: a call whose connection was cut before its commit is run once more by vfs; a doubt is not; a `SQL_ASCII` database is refused. An application that attaches a SQLite schema makes a setting of its own for it in a checkout listener.
- `documentation/maintainers/kernel-store.md:44` and `:58`: a refused connect, and `vfs.unavailable.busy` for a held writer.
- `documentation/maintainers/cancellation.md:88`: the six settings sent at open, and the three more for an attached schema.
- The docstring of `DatabaseStorage` (`backend.py:250`): the held writer's kind, and the kind of a second send. The docstrings of `with_retry`, `classify_failure`, `is_disconnect`, `probe_durability` and `EngineHost.close`, which releases the name.

## Earlier decisions this reverses

- **A lost connection is answered after one attempt.** Today's `with_retry` and the two tests in `test_commits.py` hold it. Decision 8.
- **A held writer is a `conflict`.** The docstring of `DatabaseStorage` teaches it. Decision 11.
- **A privilege refused inside a verb is `vfs.internal`.** `test_a_verbs_privilege_refusal_is_still_internal` holds it. Decision 6.
- **A connect that fails for a cause other than a privilege is raised.** `test_engine.py:1194` holds it. Decision 1.
- **A setting an application makes for its attached database in a connect listener stands.** It is overwritten at the first checkout, and one made in a checkout listener stands. Decision 15.
- **The plan's `do_connect` listener.** Decision 1 takes a wrapper of `raw_connection` in its place, and gives the reason.

## Not checked

- No test was run on a built part 3. The prototype patches the classes at run time, and it passes a `TypeError` on, where decision 2 answers it. It has no register, no new kinds, no `refused_encodings`, no rule for text, no reading of the traceback and no row for a refused setting. The two last were run by a probe of their own at `raw_connection`.
- Three nodes of the suite were run under the prototype for this text: the two of `test_commits.py` that move, and `test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves`, which passes. For [the review](reviews/part-3-spec-review.md) the two nodes of `test_behind.py` and the two of `test_store.py` that count a try or read `data["schema"]` were run under it, and each fails as it stands. The other tests named as moving were read.
- The setting that an application makes for its attached database in a connect listener was run for the review, and no output of that run is saved.
- The register, `in_use` and the one collection of decision 14 were not built. The probes ran the collection by hand, and a stand-in for the claim and the release.
- The kernel store was not run with a cut connection. Part 5 holds its guard.
- `57P02`, `57P05`, `25P03` and `25P04` were not produced on a server. The codes are Postgres's documented ones.
- `raised_by_the_driver` was run on Python 3.13 with the two drivers' installed wheels. A driver the generic floor serves, whose package has another name than `dialect.driver`, falls to retryable.
- Only Postgres 16.16 was run. SQLAlchemy 2.0.52, asyncpg 0.32.0, psycopg 3.3.9 and SQLite 3.55.0 were the versions.
- An application's own `handle_error` listener was not run. Under psycopg SQLAlchemy calls it for a refused connect today; it is not called for a `ConnectRefused` (INFERRED).
- The surrogate probe did not reach a batch's second forms. The test driven by `PARAMS` does.

## Choices to confirm

1. **Is a call whose connection was lost before its commit run once more by vfs?** Options: once, or never. Taken: once, as the plan does. The constant can be set to 0 with no other change.
2. **Is a held SQLite writer `vfs.unavailable.busy` or `vfs.conflict`?** Taken: `busy`, as the plan does. A kind that changes after the release breaks a caller who matches it, so this is ruled before it.
3. **Is a `SQL_ASCII` database refused, or documented?** Taken: refused. A refusal can be lifted later, and an accepted store cannot be refused later without stranding it.
4. **Is an argument that the driver refuses `deployment`, a `TypeError` included?** Options: `deployment`, or `backend_unavailable` as every uncoded failure, or raised as a mistake of the host's code. Taken: `deployment`, because no retry changes it and both drivers then answer alike. An uncoded failure that the application's own code raised inside the connect is retryable, by decision 2. The cost is that a lasting mistake in that code is told to retry, with its own text in the detail.
5. **Does the refused connect hide the driver's text for a known code?** Options: vfs's words, or the driver's text beside them. Taken: vfs's words, because the text names the role and an agent may read it. The code stays in `data`.
6. **Is a second storage on one `memdb` database refused too?** Taken: no where the URL asks for no shared cache, because both were served. Only the shared cache locks a second connection out.
7. **Is the journal mode of another attached database left alone?** Options: left alone, or changed to WAL as today. Taken: left alone. An application that relied on it sets the mode itself.
8. **Does a storage look for a dropped one by collecting garbage?** Options: once in a storage's life, at every refused call, or never, which leaves the name taken until Python collects by itself. Taken: once. It serves a program that drops a storage and makes it again, and a mount configured wrongly does not pay at every call.

## One line

A failure to reach a database is always an answer that says whether to try again, and a connection lost before a commit costs the caller nothing.
