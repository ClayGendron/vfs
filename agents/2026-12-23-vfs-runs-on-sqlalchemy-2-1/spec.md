# vfs runs on SQLAlchemy 2.1

A draft, written on 2026-12-23 beside the change that caps SQLAlchemy below 2.1 on the branch `pin-sqlalchemy-below-2-1`. The facts about vfs were read on `dev` at `29591618`, and the facts about SQLAlchemy in the source archives of 2.0.52, 2.0.59, 2.1.0 and 2.1.10; paths beginning `sqlalchemy/` are of 2.1.10 unless another version is named. Both failures were run on 2.1.0 and 2.1.10, on SQLite; Postgres was not run on 2.1. Each fact below says whether it was run or read, and the programs that ran them are in [probes/](probes/README.md). It has had no spec review, and nothing is built. It serves no roadmap story. The build waits for the first of the Choices to confirm.

## The outcome wanted

An application that installs vfs beside SQLAlchemy 2.1 gets a vfs that opens SQLite databases and never reports a lost write as a success. It is seen when the requirement in `pyproject.toml` admits 2.1, `uv.lock` holds a 2.1 release, and the whole suite passes on it, both engines included.

## Builds on

- The cap, `sqlalchemy[asyncio]>=2.0,<2.1` in `pyproject.toml`, on the branch `pin-sqlalchemy-below-2-1`. It is what keeps an install off 2.1 until this work is built.
- [A commit whose connection drops answers in doubt](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), built on `dev`. It makes a commit that fails with its outcome unknown answer `vfs.unavailable.in_doubt`, not retryable. It rests on the driver raising.

## Terms

- **Adapter**: SQLAlchemy's synchronous face on an async driver. For SQLite the driver is aiosqlite, and the adapter's connection and cursor each hold one of aiosqlite's.
- **Driver connection**: the aiosqlite connection an adapter connection holds.

## What the code does today

On SQLAlchemy 2.0, which `uv.lock` holds at 2.0.52, both of these are sound.

- When a SQLite connection opens, `_on_connect` makes one adapter cursor, asks on it whether the connection already answers the vector extension's version function, loads the extension when it does not, and sends the profile's session settings on the same cursor (`src/vfs/storage/backends/database/core.py:353-361`). On a new connection the question is refused, and `has_sqlite_vec` turns the refusal into `False` (`src/vfs/storage/backends/database/drivers.py:352-359`).
- Every driver cursor is a `ClosingCursor`, which closes itself when its statement fails (`drivers.py:287-299`).
- On 2.0.52 the adapter cursor makes a new driver cursor for each `execute` (`sqlalchemy/dialects/sqlite/aiosqlite.py:183-213` in 2.0.52), so a closed one is never used again.
- A write's commit goes through one guard, which answers in doubt when `session.commit()` raises a `DBAPIError` or an `OSError` on a lost connection (`src/vfs/storage/backends/database/commits.py:63-79`). On 2.0.52 and 2.0.59 the adapter's `commit()` always calls the driver, and aiosqlite raises on a closed connection.

## The problem

SQLAlchemy 2.1.0 to 2.1.10 breaks vfs on SQLite in two ways.

1. **No SQLite connection that must load the vector extension opens.** 2.1 moved the aiosqlite adapter onto the shared cursor class `AsyncAdapt_dbapi_cursor` (SQLAlchemy change 10415). That class makes one driver cursor when it is built and runs every `execute` on it (`sqlalchemy/connectors/asyncio.py:173-181` and `:290-301`). The refused version question closes that cursor, and the first session setting after it meets a closed cursor. *Run* ([p02](probes/p02_what_vfs_meets.py)): on 2.1.0 and 2.1.10 the first connection of an `EngineCore` on a SQLite file raises `ProgrammingError: Cannot operate on a closed cursor.`; on 2.0.52 it opens. A core built with `vector=False` opens on all three. A connection that already carries the function does not take this path either (*read*).
2. **A write whose connection is gone is reported as a success.** The adapter's `commit()` and `rollback()` call the driver only when the driver connection still holds a `sqlite3` connection, and otherwise return without an error (`sqlalchemy/dialects/sqlite/aiosqlite.py:226-232`, the same in 2.1.0). aiosqlite drops its `sqlite3` connection when it is closed. A driver connection closed under an open transaction then loses the transaction, `session.commit()` returns, the guard sees no error, and the caller is told the write landed. *Run* ([p01](probes/p01_a_commit_on_a_closed_connection.py)), on SQLAlchemy and aiosqlite alone: a row is inserted, the driver connection is closed, and the transaction is committed. On 2.0.52 the commit raises `OperationalError: no active connection`. On 2.1.0 and 2.1.10 it returns, and the row is not there. The pool then hands the dead connection out once more: the next checkout raises `no active connection`, and the one after it works. On 2.0.52 the next checkout works. The trigger is narrow, since something must close the driver connection between the transaction's last statement and its commit, but the outcome is the one the in-doubt answer exists to prevent. The kernel's own records are committed through the same adapter when they are kept in SQLite (*read*, `src/vfs/kernel_store/store.py:767` and `:975`).

No upstream issue for the guard in `commit()` was found, and none is cited here. The guard is explicit code, no 2.0 or 2.1 changelog entry that explains it was found, and whether SQLAlchemy regards it as a bug is not established.

### What else 2.1 asks of vfs

The work that proposed the cap named five places to adapt. Three are verified, and two are not.

| Place | State | What is known |
|---|---|---|
| `_on_connect` | Verified | Problem 1. |
| `src/vfs/url.py` | Verified | Two changes to how a URL is read reach it, both *run* on 2.1.0 and 2.1.10 ([p02](probes/p02_what_vfs_meets.py)). The first: a bare `postgresql://` URL names the driver `psycopg`, where 2.0 names `psycopg2` (`doc/build/changelog/migration_21.rst`, change 13010). `_storage_for` refuses any Postgres driver but `asyncpg` and `psycopg` (`src/vfs/url.py:100-103`), so `kernel_from_url` accepts a URL it refuses today, and `tests/test_url.py::test_kernel_from_url_refuses_sync_driver[postgresql-sync]` fails with `DID NOT RAISE ValueError`. The second: 2.1 decodes percent escapes in the database part of a URL string, and 2.0 leaves them (change 11234). `sqlite+aiosqlite:////data/a%3Fb.db` names the file `/data/a%3Fb.db` on 2.0 and `/data/a?b.db` on 2.1. An upgrade can then open a new, empty database with no error. |
| `mode=memory` in a SQLite URL | Verified | 2.1 warns when that argument alone makes it choose the pool of one connection, and says a future release will choose a pool of many (`sqlalchemy/dialects/sqlite/pysqlite.py:685-708`). `lives_in_one_connection` asks the dialect for that very choice (`drivers.py:207-216`). *Run*: on 2.1.0 and 2.1.10 vfs still requires the pool of one connection for such a URL, and the warning is raised from `drivers.py:216`. *Read*: in the release the warning speaks of, the answer turns false. |
| `Row._tuple()` and `Result.tuples()` | Unverified on vfs | 2.1 deprecates both (`sqlalchemy/engine/row.py:76-81`, `sqlalchemy/engine/result.py:813-818`), and both are still there. `src/` calls `_tuple()` once (`src/vfs/storage/backends/database/indexing.py:860`) and `tuples()` nowhere; the tests under `tests/storage/database/` call both. |
| `Select` and `Row` annotations | Unverified on vfs | 2.1 types a statement as `Select[int, str]` where 2.0 types it as `Select[tuple[int, str]]` (`migration_21.rst`, change 10635). Four annotations in `src/` name a tuple: `session_changes.py:159`, `:178` and `:333`, and `indexing.py:999`. What `ty` reports on 2.1 is not known. |

Four test files, `test_core.py`, `test_commits.py` and `test_drivers.py` under `tests/storage/database/` and `tests/test_url.py`, were run on SQLite, 144 tests in all. On 2.0.52 all pass. On 2.1.0 and on 2.1.10, 120 pass, 12 fail and 12 end in an error. With the version question asked on a cursor of its own ([p03](probes/p03_a_cursor_of_its_own.py)), 142 pass on each and 2 fail: the lost commit of problem 2, and the bare `postgresql://` URL.

## Decisions

1. **The cap lifts when three things hold together.** A commit on a closed driver connection ends in an error on every release the requirement admits, by SQLAlchemy's change or, if the first of the Choices to confirm goes the other way, by a check in vfs. `_on_connect` no longer sends on a cursor a refusal closed. And the whole suite, `ruff` and `ty` pass with a 2.1 release in `uv.lock`, on SQLite and on both Postgres drivers. The third shows the first two only on the one release in the lock, so the first is shown for each other release the requirement admits by running [p01](probes/p01_a_commit_on_a_closed_connection.py) on it, or by the named commit test where the check is in vfs.
2. **`_on_connect` takes a new cursor after the version question.** The cursor the question ran on is closed and not used again, and the session settings run on the new one. This is correct on 2.0 as well, where every `execute` already has a driver cursor of its own, so it can land before the cap lifts. `ClosingCursor` keeps its contract: a cursor whose statement failed stays closed.
3. **SQLAlchemy is asked about the `commit()` guard before vfs works around it.** The question is [p01](probes/p01_a_commit_on_a_closed_connection.py), which needs no vfs, with what it showed: the commit raises on 2.0.52, and returns with the row lost on 2.1.0 and 2.1.10. The link to the issue, and the answer, are added to this spec. The guard is SQLAlchemy's code, and every user of its aiosqlite adapter meets it.
4. **The two unverified places are settled by evidence, not from the table.** Each is checked with a 2.1 release installed: the whole suite, `ty`, and the deprecation warnings raised from `src/`. A place with nothing to change is struck here with what showed it.
5. **`mode=memory` stays a database in one connection, whatever pool SQLAlchemy picks.** vfs recognises the argument itself, beside the two spellings `_memory_read_as_file` already recognises (`drivers.py:379-386`). A pool of many connections opens a second, empty database, which is the failure `merge_engine_arguments` guards against.
6. **A bare `postgresql://` URL given to `kernel_from_url` stays refused, on 2.0 and on 2.1.** This keeps today's behaviour: the function's docstring requires an explicit async driver, and an existing test pins the refusal. `get_driver_name()` cannot tell the bare URL from `postgresql+psycopg://` on 2.1, so `_storage_for` reads the URL's `drivername`, which holds a `+` only when a driver was named. The message is the one given today.
7. **The requirement gets a new cap, `<2.2`, in the change that lifts this one.** A minor release of SQLAlchemy changed the adapter under vfs once, and an install must not meet the next one first. `pyproject.toml` caps `openpyxl`, `mcp` and `mcp-types` at a minor line in the same way.
8. **The requirement admits no release on which vfs reports a lost write as a success.** The range `>=2.0,<2.2` alone would admit 2.1.0 to 2.1.10, so it is never the requirement while those releases lose a write under vfs. They are kept out by a `!=` clause for each, with one for any later release before the fix, or by a floor at the first 2.1 release whose `commit()` raises; the second of the Choices to confirm is between the two. `uv.lock` does not do this work: it fixes the version for this repository and its workflows, and an install of the published package reads only the requirement. Where vfs checks the connection itself, neither is needed for the commit.

## Left as it is

- A bare `postgresql://` URL given to `PostgresStorage` or `DatabaseStorage` directly. Neither asks that the URL name a driver, and the default is SQLAlchemy's.
- `ClosingCursor`, which is sound, and what an in-doubt answer means, which belongs to the in-doubt commit spec.

## Tests

The tests that show the two failures exist. A test-first build installs a 2.1 release on its branch and sees them fail before any code changes.

- **A lost commit.** `tests/storage/database/test_commits.py::test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves[sqlite]` closes the driver connection before the commit and requires the in-doubt answer. It is the test that must go red if the cap is lifted too early: on a 2.1 whose `commit()` still returns in silence, the write answers success and the test's first assertion on the errors fails. Run on 2.1.0 and 2.1.10 with the version question on a cursor of its own: that assertion fails, with no error in the answer. Until Decision 2 is built the test fails there for problem 1 instead, because the storage it needs does not open. It is never skipped, or changed to accept a success, to lift the cap.
- **A new connection.** `tests/storage/database/test_core.py`, `test_a_core_without_the_vector_function_loads_no_extension`, opens a connection that must load the extension. It fails on 2.1.0 and 2.1.10 as the code is, and passes with the version question on a cursor of its own. On 2.0 the old and the new `_on_connect` run the same statements on the driver, so no test of behaviour tells them apart there.
- **A bare Postgres URL.** `tests/test_url.py::test_kernel_from_url_refuses_sync_driver[postgresql-sync]` exists, passes on 2.0.52 and fails on 2.1.0 and 2.1.10. It passes on both lines once Decision 6 is built, unchanged.
- **An escaped path.** A new test in `tests/test_url.py` gives `kernel_from_url` a SQLite URL string whose path holds `a%3Fb.db`, writes a file, and reads the name of the database file made on disk. If the third of the Choices to confirm stands as taken, the name is `a?b.db` on 2.1, and `a%3Fb.db` on 2.0 for as long as 2.0 is served. If it is overturned, the name is `a%3Fb.db` on both.
- **`mode=memory`.** `tests/storage/database/test_drivers.py`, `test_an_in_memory_url_keeps_its_one_connection_too`, already holds `file:one?mode=memory&uri=true` to one connection. A new case beside it has the dialect answer the pool of many connections for that URL, and vfs still requires `StaticPool`.
- The Postgres legs, `postgres` and `postgres_psycopg`, run on 2.1 before the cap lifts, since the 2.1 changelog says those adapters moved onto the same shared classes (change 10415).

## Scope

In: `pyproject.toml` and `uv.lock`; `_on_connect` in `src/vfs/storage/backends/database/core.py`; `_memory_read_as_file` in `src/vfs/storage/backends/database/drivers.py`; `_storage_for` in `src/vfs/url.py`; the one `_tuple()` call and the four annotations, where Decision 4 shows a need; the tests and the docs named here.

Out: any use of what 2.1 adds, and what Left as it is names.

## What the docs must say

- The docstring of `kernel_from_url` says how an escaped path in a URL string is read, as the third of the Choices to confirm settles it.
- The release notes of the version that admits 2.1 say that such a path can name another file than before, if that choice stands as taken.

## Not checked

- Beyond the four test files named above, the suite was not run on 2.1, and neither was `ty`.
- What Postgres does on 2.1, on asyncpg or psycopg, was not run. Only the changelog's statement that both adapters moved onto the shared classes was read.
- 2.1.1 to 2.1.9 were neither read nor run. They are taken to behave as 2.1.0 and 2.1.10 do.
- SQLAlchemy's issue tracker was not searched exhaustively; that no issue was found is not proof that none exists.
- vfs on 2.0.59, which a fresh install gets under the cap, was not run; `uv.lock` and the workflows hold 2.0.52.

## Choices to confirm

1. **Who makes a commit on a closed connection raise.** Either upstream changes `commit()`, or vfs checks the driver connection itself before it commits. The side taken is to wait for upstream: the cap stays, nothing is lost by waiting, and a vfs check would have to cover the storage's commits and the kernel store's alike and would still leave a gap between the check and the commit. What the check gives in return is every 2.1 release, with none excluded for the commit. If upstream answers that the guard is intended, the vfs check is the only road to 2.1, and it is designed here before the cap lifts.
2. **Whether 2.0 is still served once 2.1 is.** Either the requirement becomes `>=2.0,<2.2` with a `!=` clause for each broken 2.1 release, or its floor rises to the first 2.1 release whose `commit()` raises, which needs no exclusion. Keeping 2.0 costs eleven clauses today, 2.1.0 to 2.1.10, and one more for each release until the fix; `uv.lock` holds one version, so the other line is untested unless a workflow leg installs it; and the annotations of one line may not satisfy `ty` on the other. Raising the floor costs every application that must stay on 2.0: it can no longer install vfs. The side taken is to keep 2.0, since raising the floor later is easy and lowering it is not.
3. **Which file an escaped path in a URL string names.** Either vfs follows SQLAlchemy, so that `a%3Fb.db` in a URL is the file `a?b.db` on 2.1, or it keeps 2.0's reading, so that it is the file `a%3Fb.db` on both lines. Following SQLAlchemy costs a silent change: an application whose path holds an escape opens a new, empty database after the upgrade, and while 2.0 is served the same URL names two files on the two lines. Keeping 2.0's reading costs a parsing rule of vfs's own ahead of `make_url`, and a URL that SQLAlchemy 2.1 itself wrote as a string, which escapes such characters, would open the wrong file. The side taken is to follow SQLAlchemy: it adds no parsing, a URL means in vfs what it means in SQLAlchemy, and this design has not been released, so no released use of it depends on the old reading. The case for the other side grows once a release has shipped on 2.0. A Postgres database name in a URL string is read the same way, and the choice covers it. `SQLiteStorage(path=...)` is untouched either way, since its path is never read as a URL string.

## One line

SQLAlchemy 2.1 is admitted, without the releases that lose a write in silence, once a commit on a closed SQLite connection ends in an error, a new connection sends its settings on a cursor no refusal closed, and the whole suite passes on it.
