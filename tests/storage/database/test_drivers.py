"""What VFS asks of a driver for one URL, and the SQLite cursor that closes itself when its statement fails.

A cursor that is left open after a failure keeps its statement on Python
3.11. A connection closed while that cursor lives leaves its log and its
index file behind, and freeing the cursor later waits on the connection.
These tests hold the cursor in hand across the close, as a traceback does.
"""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool, NullPool, Pool, StaticPool

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.drivers import (
    _DRIVER_DEFAULT,
    ClosingConnection,
    ClosingCursor,
    merge_engine_arguments,
)

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Iterator

CLOSED = "Cannot operate on a closed cursor"
COUNTING = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT x FROM c"
"""A statement with no last row, so a fetch of every row ends only when it is stopped."""


def left_behind(folder: pathlib.Path) -> list[str]:
    """The log and index files SQLite has not deleted in ``folder``."""
    return sorted(path.name for path in folder.iterdir() if path.name.endswith(("-wal", "-shm")))


def is_closed(cursor: sqlite3.Cursor) -> bool:
    """Report whether ``cursor`` refuses a fetch as a closed cursor does."""
    try:
        cursor.fetchone()
    except sqlite3.ProgrammingError as refused:
        return CLOSED in str(refused)
    return False


async def _never() -> Any:
    """An async creator nothing calls: each test that names one is refused before any connection."""
    raise AssertionError("no connection is opened")


@pytest.fixture
def connects() -> Iterator[list[object]]:
    """Every connection any pool opens while the test runs."""
    opened: list[object] = []

    def connected(*connection: object) -> None:
        opened.append(connection)

    event.listen(Pool, "connect", connected)
    yield opened
    event.remove(Pool, "connect", connected)


@pytest.fixture
def connection() -> Iterator[ClosingConnection]:
    """An in-memory database with one table whose column is unique."""
    with closing(sqlite3.connect(":memory:", factory=ClosingConnection, isolation_level=None)) as opened:
        opened.execute("CREATE TABLE t (x INTEGER UNIQUE)")
        yield opened


UNSUPPORTED = "mssql+aioodbc://sa:pw@host/db"
"""A URL of an engine vfs no longer supports, which the generic floor serves."""
SQLITE = "sqlite+aiosqlite:////tmp/vfs.sqlite"
POSTGRES = "postgresql+asyncpg://vfs:vfs@host/vfs"
READ_AS_FILE = [
    "sqlite+aiosqlite:///file::memory:?cache=shared&uri=true",
    "sqlite+aiosqlite:///file::memory:?uri=true",
    "sqlite+aiosqlite:///file:/memx?vfs=memdb&uri=true",
]
"""The in-memory spellings that SQLAlchemy takes for a file, and would give a pool of many connections."""
IN_MEMORY = [
    "sqlite+aiosqlite://",
    "sqlite+aiosqlite:///:memory:",
    "sqlite+aiosqlite:///file:one?mode=memory&uri=true",
    *READ_AS_FILE,
]
"""Each way a URL names a database in memory, which VFS holds in one connection."""


class TestTheEngineArguments:
    def test_a_sqlite_url_opens_closing_connections(self) -> None:
        assert merge_engine_arguments(SQLITE) == {"connect_args": {"factory": ClosingConnection}}

    @pytest.mark.parametrize("url", IN_MEMORY)
    def test_an_in_memory_url_keeps_its_one_connection_too(self, url) -> None:
        assert merge_engine_arguments(url) == {
            "connect_args": {"factory": ClosingConnection},
            "poolclass": StaticPool,
            "pool_recycle": -1,
        }

    @pytest.mark.parametrize("url", [POSTGRES, UNSUPPORTED], ids=["postgres", "unsupported"])
    def test_any_other_url_needs_nothing(self, url) -> None:
        assert merge_engine_arguments(url) == {}

    def test_an_argument_vfs_has_no_stake_in_passes_through(self) -> None:
        given = {"pool_size": 3, "max_overflow": 0, "pool_pre_ping": True, "connect_args": {"timeout": 9}}
        assert merge_engine_arguments(POSTGRES, given) == given

    def test_connect_arguments_are_merged_key_by_key(self) -> None:
        """Guards the merge: the application's ``connect_args`` put in whole would drop the connection class."""
        given = {"pool_size": 1, "connect_args": {"timeout": 9}}
        merged = merge_engine_arguments(SQLITE, given)
        assert merged == {"pool_size": 1, "connect_args": {"timeout": 9, "factory": ClosingConnection}}
        # The application's own mapping is left as it was given.
        assert given == {"pool_size": 1, "connect_args": {"timeout": 9}}

    def test_the_value_vfs_requires_is_accepted_when_the_application_gives_it_too(self) -> None:
        given = {"connect_args": {"factory": ClosingConnection}}
        assert merge_engine_arguments(SQLITE, given) == given

    @pytest.mark.parametrize(
        ("given", "named"),
        [
            ({"poolclass": NullPool}, r"engine_arguments\['poolclass'\]"),
            ({"poolclass": AsyncAdaptedQueuePool}, r"engine_arguments\['poolclass'\]"),
            ({"pool_recycle": 3600}, r"engine_arguments\['pool_recycle'\]"),
        ],
        ids=["no pool", "a queue pool", "a recycle"],
    )
    def test_an_in_memory_url_is_refused_a_pool_that_opens_a_second_connection(self, given, named) -> None:
        """Guards the refusal: a second connection to an in-memory database is a new one with no table in it."""
        # The six spellings are read in one place, which the test of the pool they get asks for each.
        with pytest.raises(ValueError, match=named) as refused:
            merge_engine_arguments(IN_MEMORY[0], given)
        assert "because an in-memory database lives in its one connection" in str(refused.value)

    def test_an_in_memory_url_is_refused_a_pool_of_the_applications_making(self) -> None:
        """Guards the refusal: a pool that is passed in whole is one VFS cannot hold to the one connection."""
        with pytest.raises(ValueError, match=r"engine_arguments\['pool'\]") as refused:
            merge_engine_arguments(IN_MEMORY[0], {"pool": create_engine("sqlite://").pool})
        assert "because an in-memory database lives in its one connection" in str(refused.value)

    def test_a_url_of_a_file_takes_a_pool_of_the_applications_making(self) -> None:
        pool = create_engine("sqlite://").pool
        assert merge_engine_arguments(SQLITE, {"pool": pool})["pool"] is pool

    @pytest.mark.parametrize("url", [SQLITE, IN_MEMORY[0], POSTGRES, UNSUPPORTED])
    def test_a_creator_is_refused_on_every_dialect(self, url) -> None:
        """Guards a synchronous creator, which an async engine cannot use, answered retryable at first touch."""
        with pytest.raises(ValueError, match=r"engine_arguments\['creator'\]") as refused:
            merge_engine_arguments(url, {"creator": sqlite3.connect})
        assert "async_creator" in str(refused.value)

    @pytest.mark.parametrize("url", [SQLITE, IN_MEMORY[0]], ids=["file", "memory"])
    def test_an_async_creator_is_refused_on_sqlite(self, url) -> None:
        """Guards a SQLite connection VFS does not open, whose failed cursors stay open."""
        with pytest.raises(ValueError, match=r"engine_arguments\['async_creator'\]") as refused:
            merge_engine_arguments(url, {"async_creator": _never})
        assert "ClosingConnection" in str(refused.value)

    def test_an_async_creator_passes_through_on_postgres(self) -> None:
        assert merge_engine_arguments(POSTGRES, {"async_creator": _never}) == {"async_creator": _never}

    @pytest.mark.parametrize("value", [True, False])
    def test_a_driver_autocommit_is_refused_on_sqlite(self, value) -> None:
        """Guards a driver that commits for VFS, or never does, where VFS sends its own ``BEGIN``."""
        with pytest.raises(ValueError, match=r"engine_arguments\['connect_args'\]\['autocommit'\]"):
            merge_engine_arguments(SQLITE, {"connect_args": {"autocommit": value}})

    def test_the_drivers_own_autocommit_default_passes_through(self) -> None:
        """Guards a refusal of the value the driver takes when the key is absent, which changes nothing."""
        default = _DRIVER_DEFAULT
        assert default == getattr(sqlite3, "LEGACY_TRANSACTION_CONTROL", default)
        merged = merge_engine_arguments(SQLITE, {"connect_args": {"autocommit": default}})
        assert merged["connect_args"]["autocommit"] == default

    @pytest.mark.parametrize("options", [None, ["no", "mapping"]], ids=["none", "a list"])
    def test_execution_options_that_are_no_mapping_are_left_to_sqlalchemy(self, options) -> None:
        """Guards the look inside the options: one that is no mapping holds no isolation level to refuse."""
        assert merge_engine_arguments(POSTGRES, {"execution_options": options}) == {"execution_options": options}

    def test_an_in_memory_url_takes_the_pool_of_one_connection_when_it_is_named(self) -> None:
        merged = merge_engine_arguments(IN_MEMORY[0], {"poolclass": StaticPool, "pool_recycle": -1})
        assert (merged["poolclass"], merged["pool_recycle"]) == (StaticPool, -1)

    @pytest.mark.parametrize(
        "given",
        [{"poolclass": NullPool}, {"poolclass": AsyncAdaptedQueuePool, "pool_size": 2}, {"pool_recycle": 3600}],
        ids=["no pool", "a queue pool", "a recycle"],
    )
    def test_a_url_of_a_file_takes_any_pool(self, given) -> None:
        """Guards where the refusal stops: a database in a file is there for every connection that opens it."""
        assert merge_engine_arguments(SQLITE, given) == {**given, "connect_args": {"factory": ClosingConnection}}

    # Refused before the URL is read: each spelling on one engine, and one spelling on the other.
    @pytest.mark.parametrize(
        ("url", "given", "named"),
        [
            (POSTGRES, {"isolation_level": "AUTOCOMMIT"}, r"engine_arguments\['isolation_level'\]"),
            (SQLITE, {"isolation_level": "AUTOCOMMIT"}, r"engine_arguments\['isolation_level'\]"),
            (POSTGRES, {"isolation_level": "autocommit"}, r"engine_arguments\['isolation_level'\]"),
            (
                POSTGRES,
                {"execution_options": {"isolation_level": "AutoCommit"}},
                r"engine_arguments\['execution_options'\]\['isolation_level'\]",
            ),
        ],
        ids=["on the engine", "on the engine of a file", "in lower case", "in its execution options"],
    )
    def test_autocommit_is_refused_on_either_engine(self, url, given, named) -> None:
        """Guards the refusal: under autocommit each statement of a write commits alone, and a failed write is torn."""
        with pytest.raises(ValueError, match=named) as refused:
            merge_engine_arguments(url, given)
        assert "must not be 'AUTOCOMMIT', because a write is one transaction" in str(refused.value)

    @pytest.mark.parametrize("url", [SQLITE, POSTGRES, UNSUPPORTED], ids=["file", "postgres", "unsupported"])
    def test_any_other_isolation_level_passes_through(self, url) -> None:
        given = {"isolation_level": "SERIALIZABLE", "execution_options": {"isolation_level": "REPEATABLE READ"}}
        merged = merge_engine_arguments(url, given)
        assert {key: merged[key] for key in given} == given

    @pytest.mark.parametrize(
        ("url", "given", "named"),
        [
            (
                SQLITE,
                {"connect_args": {"factory": sqlite3.Connection}},
                r"engine_arguments\['connect_args'\]\['factory'\]",
            ),
        ],
        ids=["sqlite"],
    )
    def test_another_value_for_an_argument_vfs_requires_is_refused_by_name(self, url, given, named) -> None:
        """Guards the refusal: a required argument dropped in silence is a storage that corrupts text or leaks files."""
        with pytest.raises(ValueError, match=named) as refused:
            merge_engine_arguments(url, given)
        assert "because" in str(refused.value)


class TestACursorWhoseStatementFails:
    def test_a_refused_begin_closes_its_cursor_and_the_closed_file_keeps_no_log(self, tmp_path) -> None:
        path = tmp_path / "one.sqlite"
        with closing(sqlite3.connect(path, isolation_level=None)) as holder:
            holder.execute("PRAGMA journal_mode=WAL")
            holder.execute("CREATE TABLE t (x)")
            holder.execute("BEGIN IMMEDIATE")
            waiter = sqlite3.connect(path, factory=ClosingConnection, isolation_level=None, timeout=0)
            assert waiter.execute("SELECT count(*) FROM t").fetchall() == [(0,)]
            cursor = waiter.cursor()
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                cursor.execute("BEGIN IMMEDIATE")
            holder.execute("COMMIT")
        waiter.close()
        assert left_behind(tmp_path) == []
        assert is_closed(cursor)

    def test_a_statement_that_cannot_be_prepared_closes_its_cursor(self, connection) -> None:
        cursor = connection.cursor()
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            cursor.execute("SELECT x FROM missing")
        assert is_closed(cursor)

    def test_a_batch_that_fails_on_a_later_row_closes_its_cursor(self, connection) -> None:
        cursor = connection.cursor()
        with pytest.raises(sqlite3.IntegrityError):
            cursor.executemany("INSERT INTO t VALUES (?)", [(1,), (1,)])
        assert is_closed(cursor)

    def test_a_script_that_fails_closes_its_cursor(self, connection) -> None:
        cursor = connection.cursor()
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            cursor.executescript("INSERT INTO t VALUES (1); INSERT INTO missing VALUES (1);")
        assert is_closed(cursor)

    @pytest.mark.parametrize("fetch", ["fetchone", "fetchmany", "fetchall"])
    def test_a_fetch_that_is_stopped_closes_its_cursor(self, connection, fetch) -> None:
        cursor = connection.cursor()
        cursor.execute(COUNTING)
        connection.set_progress_handler(lambda: 1, 1)
        with pytest.raises(sqlite3.OperationalError, match="interrupted"):
            getattr(cursor, fetch)()
        connection.set_progress_handler(None, 1)
        assert is_closed(cursor)

    def test_a_statement_that_succeeds_leaves_its_cursor_open(self, connection) -> None:
        cursor = connection.cursor()
        cursor.execute("INSERT INTO t VALUES (1)")
        cursor.executemany("INSERT INTO t VALUES (?)", [(2,), (3,)])
        assert cursor.execute("SELECT x FROM t ORDER BY x").fetchall() == [(1,), (2,), (3,)]
        assert cursor.fetchone() is None

    def test_a_failure_on_a_closed_connection_is_the_one_the_caller_sees(self) -> None:
        opened = sqlite3.connect(":memory:", factory=ClosingConnection)
        cursor = opened.cursor()
        opened.close()
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            cursor.execute("SELECT 1")


class TestTheConnection:
    @pytest.mark.parametrize(
        ("method", "arguments"),
        [
            ("execute", ("SELECT 1",)),
            ("executemany", ("INSERT INTO t VALUES (?)", [(1,)])),
            ("executescript", ("INSERT INTO t VALUES (2);",)),
        ],
    )
    def test_every_way_to_run_a_statement_hands_back_a_closing_cursor(self, connection, method, arguments) -> None:
        assert isinstance(getattr(connection, method)(*arguments), ClosingCursor)

    def test_a_cursor_class_that_is_asked_for_by_name_is_the_one_made(self, connection) -> None:
        assert type(connection.cursor(sqlite3.Cursor)) is sqlite3.Cursor
        assert type(connection.cursor()) is ClosingCursor

    def test_a_statement_run_on_the_connection_closes_its_cursor_when_it_fails(self, connection, monkeypatch) -> None:
        made: list[sqlite3.Cursor] = []
        cursor = ClosingConnection.cursor

        def kept(self: ClosingConnection) -> sqlite3.Cursor:
            made.append(cursor(self))
            return made[-1]

        monkeypatch.setattr(ClosingConnection, "cursor", kept)
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            connection.execute("SELECT x FROM missing")
        assert [is_closed(one) for one in made] == [True]


class TestAStorageRefusedAnArgument:
    @pytest.mark.parametrize(
        ("url", "given", "named"),
        [
            (SQLITE, {"creator": sqlite3.connect}, r"\['creator'\]"),
            (SQLITE, {"async_creator": _never}, r"\['async_creator'\]"),
            (SQLITE, {"connect_args": {"autocommit": True}}, r"\['connect_args'\]\['autocommit'\]"),
            (READ_AS_FILE[0], {"poolclass": NullPool}, r"\['poolclass'\]"),
        ],
        ids=["creator", "async creator", "driver autocommit", "shared cache without its one connection"],
    )
    def test_is_refused_when_it_is_built_and_opens_no_connection(self, url, given, named, connects) -> None:
        with pytest.raises(ValueError, match=named):
            DatabaseStorage(url=url, engine_arguments=given)
        assert connects == []

    async def test_a_pool_given_to_a_second_storage_is_refused(self, tmp_path, connects) -> None:
        """Guards two storages on one raw pool: each one's listeners fire on the other's connections."""
        url = f"sqlite+aiosqlite:///{tmp_path / 'vfs.sqlite'}"
        pool = create_async_engine(url).sync_engine.pool
        first = DatabaseStorage(url=url, engine_arguments={"pool": pool})
        with pytest.raises(ValueError, match=r"engine_arguments\['pool'\] is held by another storage"):
            DatabaseStorage(url=url, engine_arguments={"pool": pool})
        assert connects == []
        await first.close()
        with pytest.raises(ValueError, match=r"engine_arguments\['pool'\] is held by another storage"):
            DatabaseStorage(url=url, engine_arguments={"pool": pool})

    async def test_a_refused_pool_is_left_as_it_was(self, tmp_path) -> None:
        """Guards a refused build that still put its own dialect and listeners on the first storage's pool."""
        url = f"sqlite+aiosqlite:///{tmp_path / 'vfs.sqlite'}"
        pool: Any = create_async_engine(url).sync_engine.pool
        first = DatabaseStorage(url=url, engine_arguments={"pool": pool})
        before = (len(pool.dispatch.connect), pool._dialect)
        for other in (url, "postgresql+asyncpg://vfs:vfs@localhost:1/none"):
            with pytest.raises(ValueError, match=r"engine_arguments\['pool'\] is held by another storage"):
                DatabaseStorage(url=other, engine_arguments={"pool": pool})
        assert (len(pool.dispatch.connect), pool._dialect) == before
        await first.engine.dispose()
        assert (await first.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        await first.close()

    @pytest.mark.parametrize(
        ("broken", "raised"),
        [({"bogus": 1}, TypeError), ({"pool_size": "many"}, (TypeError, ValueError))],
        ids=["an unknown argument", "a size that is no number"],
    )
    async def test_a_pool_whose_build_failed_is_not_held(self, tmp_path, connects, broken, raised) -> None:
        """Guards a pool claimed before its engine is built: a failed build left it held by no storage."""
        url = f"sqlite+aiosqlite:///{tmp_path / 'vfs.sqlite'}"
        pool = create_async_engine(url).sync_engine.pool
        with pytest.raises(raised):
            DatabaseStorage(url=url, engine_arguments={"pool": pool, **broken})
        storage = DatabaseStorage(url=url, engine_arguments={"pool": pool})
        assert connects == []
        await storage.close()

    def test_a_pool_given_as_a_class_is_never_held(self, tmp_path) -> None:
        """Guards a class claimed as a pool: SQLAlchemy refuses each build, and VFS never names it held."""
        url = f"sqlite+aiosqlite:///{tmp_path / 'vfs.sqlite'}"
        for _ in range(2):
            with pytest.raises(AttributeError):
                DatabaseStorage(url=url, engine_arguments={"pool": AsyncAdaptedQueuePool})

    async def test_a_shared_cache_in_memory_takes_turns_on_its_one_connection(self) -> None:
        """Guards a queue pool on ``file::memory:``: of eight writes at once, seven failed with the table locked."""
        storage = DatabaseStorage(url=READ_AS_FILE[0])
        assert isinstance(storage.engine.sync_engine.pool, StaticPool)
        writes = await asyncio.gather(
            *(storage.write(entries=[Entry(path=Path(f"/f{n}.txt"), content="x")]) for n in range(8))
        )
        assert [write.success for write in writes] == [True] * 8
        await storage.close()


class TestAStorageOpenedFromAUrl:
    async def test_its_connections_close_a_cursor_whose_statement_fails(self, tmp_path) -> None:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path / 'vfs.sqlite'}")
        assert (await storage.write(entries=[Entry(path=Path("/one.txt"), content="x")])).success is True
        async with storage._host.engine.connect() as connection:
            raw = await connection.get_raw_connection()
            assert isinstance(raw.driver_connection._conn, ClosingConnection)  # ty: ignore[missing-union-attribute]
        await storage.close()
