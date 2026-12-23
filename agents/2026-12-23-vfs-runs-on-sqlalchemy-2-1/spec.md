# vfs runs on SQLAlchemy 2.1

A draft, written on 2026-12-23 beside the change that caps SQLAlchemy below 2.1 on the branch `pin-sqlalchemy-below-2-1`. The facts about vfs were read on `dev` at `29591618`, and the facts about SQLAlchemy in the source archives of 2.0.52, 2.0.59, 2.1.0 and 2.1.10; paths beginning `sqlalchemy/` are of 2.1.10 unless another version is named. One half of one failure was run, and nothing was run on SQLAlchemy 2.1: each fact below says whether it was run or read. It is not reviewed, and nothing is built. It serves no roadmap story. The build waits for the first of the Choices to confirm.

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

1. **No SQLite connection that must load the vector extension opens.** 2.1 moved the aiosqlite adapter onto the shared cursor class `AsyncAdapt_dbapi_cursor` (SQLAlchemy change 10415). That class makes one driver cursor when it is built and runs every `execute` on it (`sqlalchemy/connectors/asyncio.py:173-181` and `:290-301`). The refused version question closes that cursor, and the first session setting after it meets a closed cursor. *Run*: on a plain `sqlite3` connection of class `ClosingConnection`, `has_sqlite_vec` returned `False` and the next `execute` on the same cursor raised `ProgrammingError: Cannot operate on a closed cursor.` *Read*: that 2.1 reuses the cursor. A core built with `vector=False`, and a connection that already carries the function, do not take this path.
2. **A write whose connection is gone is reported as a success.** The adapter's `commit()` and `rollback()` call the driver only when the driver connection still holds a `sqlite3` connection, and otherwise return without an error (`sqlalchemy/dialects/sqlite/aiosqlite.py:226-232`, the same in 2.1.0). aiosqlite drops its `sqlite3` connection when it is closed. A driver connection closed under an open transaction then loses the transaction, `session.commit()` returns, the guard sees no error, and the caller is told the write landed. *Read* only. The trigger is narrow, since something must close the driver connection between the transaction's last statement and its commit, but the outcome is the one the in-doubt answer exists to prevent. The kernel's own records are committed through the same adapter when they are kept in SQLite (`src/vfs/kernel_store/store.py:767` and `:975`).

No upstream issue for the guard in `commit()` was found, and none is cited here. The guard is explicit code, no 2.0 or 2.1 changelog entry that explains it was found, and whether SQLAlchemy regards it as a bug is not established.

### What else 2.1 asks of vfs

The work that proposed the cap named five places to adapt. Only the first was checked by running any part of it.

| Place | State | What is known |
|---|---|---|
| `_on_connect` | Verified in part | Problem 1. The vfs half was run, the 2.1 half was read. |
| `src/vfs/url.py` | Unverified | The need was named without its reason. One change that reaches it was read: 2.1 decodes percent escapes in the database part of a URL string, and 2.0 leaves them (`doc/build/changelog/migration_21.rst`, change 11234). A SQLite URL string whose path holds a literal `%3F` would then name another file. Whether anything else in the module is affected is not known. |
| `Row._tuple()` and `Result.tuples()` | Unverified on vfs | 2.1 deprecates both (`sqlalchemy/engine/row.py:76-81`, `sqlalchemy/engine/result.py:813-818`). They still answer. `src/` calls `_tuple()` once (`src/vfs/storage/backends/database/indexing.py:860`) and `tuples()` nowhere; the tests under `tests/storage/database/` call both. |
| `mode=memory` in a SQLite URL | Unverified on vfs | 2.1 warns when that argument alone makes it choose the pool of one connection, and says a future release will choose a pool of many (`sqlalchemy/dialects/sqlite/pysqlite.py:685-708`). `lives_in_one_connection` asks the dialect for that very choice (`drivers.py:207-216`), so its answer for such a URL would turn false in that release. |
| `Select` and `Row` annotations | Unverified on vfs | 2.1 types a statement as `Select[int, str]` where 2.0 types it as `Select[tuple[int, str]]` (`migration_21.rst`, change 10635). Four annotations in `src/` name a tuple: `session_changes.py:159`, `:178` and `:333`, and `indexing.py:999`. What `ty` reports on 2.1 is not known. |

## Decisions

1. **The cap lifts when three things hold together.** A commit on a closed driver connection raises on every 2.1 release the requirement admits; `_on_connect` no longer sends on a cursor a refusal closed; and the whole suite, `ruff` and `ty` pass with a 2.1 release in `uv.lock`, on SQLite and on both Postgres drivers. Any one alone leaves an install that fails to open or that hides a lost write.
2. **`_on_connect` takes a new cursor after the version question.** The cursor the question ran on is closed and not used again, and the session settings run on the new one. This is correct on 2.0 as well, where every `execute` already has a driver cursor of its own, so it can land before the cap lifts. `ClosingCursor` keeps its contract: a cursor whose statement failed stays closed.
3. **SQLAlchemy is asked about the `commit()` guard before vfs works around it.** The question is a small program on SQLAlchemy and aiosqlite alone that closes the driver connection inside a transaction and commits, with what 2.0 and 2.1 each do. It is run on 2.1 before it is sent, since the behaviour has only been read. The link to the issue, and the answer, are added to this spec. The guard is SQLAlchemy's code, and every user of its aiosqlite adapter meets it.
4. **The four unverified places are settled by evidence, not from the table.** Each is checked with a 2.1 release installed: the suite, `ty`, and the deprecation warnings raised from `src/`. A place with nothing to change is struck here with what showed it.
5. **`mode=memory` stays a database in one connection, whatever pool SQLAlchemy picks.** vfs recognises the argument itself, beside the two spellings `_memory_read_as_file` already recognises (`drivers.py:379-386`). A pool of many connections opens a second, empty database, which is the failure `merge_engine_arguments` guards against.
6. **The requirement gets a new cap, `<2.2`, in the change that lifts this one.** A minor release of SQLAlchemy changed the adapter under vfs once, and an install must not meet the next one first. `pyproject.toml` caps `openpyxl`, `mcp` and `mcp-types` at a minor line in the same way.

## Tests

The tests that show the two failures exist. A test-first build installs a 2.1 release on its branch and sees them fail before any code changes.

- **A lost commit.** `tests/storage/database/test_commits.py::test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves[sqlite]` closes the driver connection before the commit and requires the in-doubt answer. It is the test that must go red if the cap is lifted too early: on a 2.1 whose `commit()` still returns in silence, the write answers success and the test's first assertion on the errors fails. This was reasoned from the source, not run. It shows that failure only once Decision 2 is built, because until then the storage it needs does not open on 2.1. It is never skipped, or changed to accept a success, to lift the cap.
- **A new connection.** `tests/storage/database/test_core.py`, `test_a_core_without_the_vector_function_loads_no_extension`, opens a connection that must load the extension, and so meets problem 1 on 2.1. On 2.0 the old and the new `_on_connect` run the same statements on the driver, so no test of behaviour tells them apart there.
- **An escaped path.** A new test in `tests/test_url.py`: a SQLite URL string with a percent escape in its path opens the file that this spec, once the `url.py` row is settled, says it names.
- **`mode=memory`.** `tests/storage/database/test_drivers.py`, `test_an_in_memory_url_keeps_its_one_connection_too`, already holds `file:one?mode=memory&uri=true` to one connection. A new case beside it has the dialect answer the pool of many connections for that URL, and vfs still requires `StaticPool`.
- The Postgres legs, `postgres` and `postgres_psycopg`, run on 2.1 before the cap lifts, since 2.1 moved those adapters onto the same shared classes.

## Scope

In: `pyproject.toml` and `uv.lock`; `_on_connect` in `src/vfs/storage/backends/database/core.py`; `_memory_read_as_file` in `src/vfs/storage/backends/database/drivers.py`; `src/vfs/url.py`, the one `_tuple()` call and the four annotations, where Decision 4 shows a need; the tests above.

Out: any use of what 2.1 adds; a change to `ClosingCursor`, which is sound; a change to what an in-doubt answer means, which belongs to the in-doubt commit spec.

## Not checked

- vfs was not run on any 2.1 release, and neither was SQLAlchemy 2.1 alone.
- What Postgres does on 2.1, on asyncpg or psycopg, was neither read nor run.
- What becomes of a closed connection after a silent `commit()` and `rollback()`, and whether the pool hands it out again, was not established.
- SQLAlchemy's issue tracker was not searched exhaustively; that no issue was found is not proof that none exists.
- vfs on 2.0.59, which a fresh install gets under the cap, was not run; `uv.lock` and the workflows hold 2.0.52.

## Choices to confirm

1. **Who makes a commit on a closed connection raise.** Either upstream changes `commit()`, or vfs checks the driver connection itself before it commits. The side taken is to wait for upstream: the cap stays, nothing is lost by waiting, and a vfs check would have to cover the storage's commits and the kernel store's alike and would still leave a gap between the check and the commit. If upstream answers that the guard is intended, the vfs check is the only road to 2.1, and it is designed here before the cap lifts.
2. **Whether 2.0 is still served once 2.1 is.** Either the requirement becomes `>=2.0,<2.2`, or its floor rises to 2.1. The side taken is to keep the floor, since raising it later is easy and lowering it is not. Its cost is that `uv.lock` holds one version, so the other line is untested unless a workflow leg installs it, and that the annotations of one line may not satisfy `ty` on the other.

## One line

SQLAlchemy 2.1 is admitted once a commit on a closed SQLite connection raises again, a new connection sends its settings on a cursor no refusal closed, and the whole suite passes on it.
