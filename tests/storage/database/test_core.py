"""The engine core: what any database needs, built with no connection, and the host built on it.

The core is the part of the engine host that knows nothing of a mount:
the engine, the dialect profile, the sessions and the attempts they run
in, the retry, the classifier, the file settings and the dispose. The
host's own lifecycle is pinned in ``test_engine.py``.
"""

from __future__ import annotations

import asyncio
import gc
import os
import weakref
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool, Pool

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import core as core_module
from vfs.storage.backends.database.core import BUSY_TIMEOUT_CAP, EngineCore
from vfs.storage.backends.database.dialects import SQLITE, SQLITE_VEC_PROBE
from vfs.storage.backends.database.drivers import ClosingCursor, load_sqlite_vec
from vfs.storage.backends.database.engine import EngineHost

if TYPE_CHECKING:
    import pathlib

SETTINGS_PER_CONNECTION = len(SQLITE.session_settings) + 1
"""The profile's settings and the vector probe, sent when a connection opens."""

# The members any database needs, as the core declares them.
CORE_MEMBERS = (
    "engine",
    "session_factory",
    "profile",
    "parameter_budget",
    "membership_budget",
    "with_retry",
    "classify_failure",
    "apply_file_settings",
    "close",
)


def _file_url(tmp_path: pathlib.Path) -> str:
    """A SQLite URL for a file under *tmp_path* that does not exist yet."""
    return f"sqlite+aiosqlite:///{tmp_path}/core.db"


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


class TestConstruction:
    async def test_a_core_opens_no_connection_when_it_is_built(self, tmp_path: pathlib.Path) -> None:
        """Guards a core that connects while it is built: SQLite would make the file then."""
        opened: list[object] = []

        def connected(*connection: object) -> None:
            opened.append(connection)

        event.listen(Pool, "connect", connected)
        try:
            core = EngineCore(url=_file_url(tmp_path))
        finally:
            event.remove(Pool, "connect", connected)
        assert (len(opened), sorted(tmp_path.iterdir())) == (0, [])
        await core.close()
        assert sorted(tmp_path.iterdir()) == []

    async def test_a_core_without_the_vector_function_loads_no_extension(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a checkout that probes for, or loads, the vector extension on a core built without it."""
        probes: list[object] = []
        real = core_module.has_sqlite_vec

        def probed(cursor: Any) -> bool:
            probes.append(cursor)
            return real(cursor)

        monkeypatch.setattr(core_module, "has_sqlite_vec", probed)
        plain = EngineCore(url=_file_url(tmp_path), vector=False)
        async with plain.engine.connect() as conn:
            with pytest.raises(OperationalError, match="vec_version"):
                await conn.execute(text(SQLITE_VEC_PROBE))
        await plain.close()
        assert len(probes) == 0
        vector = EngineCore(url=_file_url(tmp_path))
        async with vector.engine.connect() as conn:
            assert str((await conn.execute(text(SQLITE_VEC_PROBE))).scalar_one()).startswith("v")
        await vector.close()
        assert len(probes) == 1

    async def test_a_connection_that_already_answers_the_vector_function_is_not_loaded_again(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a second load into a connection the application's own pool listener loaded first."""
        url = _file_url(tmp_path)
        pool: Any = create_async_engine(url).sync_engine.pool
        event.listen(pool, "connect", lambda connection, _record: load_sqlite_vec(connection))
        loads: list[object] = []
        monkeypatch.setattr(core_module, "load_sqlite_vec", loads.append)
        core = EngineCore(url=url, engine_arguments={"pool": pool})
        async with core.engine.connect() as conn:
            assert str((await conn.execute(text(SQLITE_VEC_PROBE))).scalar_one()).startswith("v")
        await core.close()
        assert len(loads) == 0


# ---------------------------------------------------------------------------
# File settings
# ---------------------------------------------------------------------------


class TestFileSettings:
    async def test_the_file_settings_are_the_profiles_and_none_when_it_declares_none(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a core that sends settings its profile does not declare, or opens a connection to send none."""
        sent: list[str] = []

        def recorded(_conn: object, _cursor: object, statement: str, *_rest: object) -> None:
            sent.append(statement)

        settled = EngineCore(url=_file_url(tmp_path))
        event.listen(settled.engine.sync_engine, "before_cursor_execute", recorded)
        await settled.apply_file_settings()
        await settled.close()
        assert sent == list(SQLITE.file_settings)
        sent.clear()
        monkeypatch.setattr(core_module, "profile_for", lambda _name: replace(SQLITE, file_settings=()))
        bare = EngineCore(url=f"sqlite+aiosqlite:///{tmp_path}/bare.db")
        event.listen(bare.engine.sync_engine, "before_cursor_execute", recorded)
        await bare.apply_file_settings()
        await bare.close()
        assert (sent, (tmp_path / "bare.db").exists()) == ([], False)


# ---------------------------------------------------------------------------
# Transaction control
# ---------------------------------------------------------------------------


class TestTransactionControl:
    @pytest.mark.parametrize(("own", "lowest", "carried"), [(5_000, 1_500, 1_500), (0, 1_500, 0)])
    async def test_a_begin_lowers_the_busy_timeout_to_its_option_and_never_raises_it(
        self, tmp_path: pathlib.Path, own: int, lowest: int, carried: int
    ) -> None:
        """Guards a SQLite ``BEGIN`` sent before the wait its option bounds is set, or one that raises the wait."""
        core = EngineCore(url=_file_url(tmp_path), vector=False)
        bind = core.engine.sync_engine
        waits: list[tuple[str, int]] = []

        @event.listens_for(bind, "checkout")
        def own_wait(dbapi_connection: Any, *_rest: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute(f"PRAGMA busy_timeout = {own}")
            cursor.close()

        @event.listens_for(bind, "before_cursor_execute")
        def read_the_wait(conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
            cursor = conn.connection.dbapi_connection.cursor()
            cursor.execute("PRAGMA busy_timeout")
            waits.append((statement, cursor.fetchone()[0]))
            cursor.close()

        async with core.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True, BUSY_TIMEOUT_CAP: lowest})
            await session.commit()
        await core.close()
        assert waits == [("BEGIN IMMEDIATE", carried)]


# ---------------------------------------------------------------------------
# Session settings, once per connection
# ---------------------------------------------------------------------------


class TestSessionSettings:
    async def test_a_second_call_on_an_in_memory_storage_sends_no_setting(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards the stamp at every checkout: 7 of the 9 statements of a ``stat`` changed nothing."""
        sent = _driver_statements(monkeypatch)
        storage = DatabaseStorage(url="sqlite+aiosqlite://")
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        await storage._host.settle_statistics()
        sent.clear()
        assert (await storage.stat(path=Path("/a.txt"))).success is True
        assert (_settings(sent), len(sent)) == (0, 2)
        await storage.close()

    async def test_a_file_storage_sends_its_settings_once_per_connection_and_never_per_call(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sent = _driver_statements(monkeypatch)
        storage = DatabaseStorage(url=_file_url(tmp_path))
        opened: list[object] = []
        event.listen(storage.engine.sync_engine, "connect", lambda *connection: opened.append(connection))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        await storage._host.settle_statistics()
        # First touch probes the vector function as a statement of its own; count from after it.
        assert len(opened) >= 1
        sent.clear()
        opened.clear()
        for _ in range(5):
            assert (await storage.stat(path=Path("/a.txt"))).success is True
        await storage._host.settle_statistics()
        assert _settings(sent) == SETTINGS_PER_CONNECTION * len(opened)
        await storage.close()

    async def test_a_second_lowering_in_one_checkout_restores_the_first_value(self, tmp_path: pathlib.Path) -> None:
        """Guards a note overwritten by a second, lower cap, which would restore the first cap instead of the wait."""
        core = EngineCore(url=_file_url(tmp_path), vector=False)
        async with core.engine.connect() as conn:
            for cap in (1_500, 1_000):
                capped = await conn.execution_options(vfs_writer=True, **{BUSY_TIMEOUT_CAP: cap})
                async with capped.begin():
                    await capped.execute(text("SELECT 1"))
        async with core.engine.connect() as conn:
            wait = (await conn.execute(text("PRAGMA busy_timeout"))).scalar_one()
        assert wait == 5_000
        await core.close()

    async def test_a_clean_checkout_sends_nothing(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        core = EngineCore(url=_file_url(tmp_path))
        async with core.session_factory() as session:
            await session.execute(text("SELECT 1"))
        sent = _driver_statements(monkeypatch)
        async with core.session_factory() as session:
            await session.execute(text("SELECT 1"))
        assert sent == ["BEGIN", "SELECT 1"]
        await core.close()

    async def test_a_lowered_busy_timeout_is_restored_at_the_next_checkout(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a connection that keeps a flush's lowered wait for every later call it serves."""
        core = EngineCore(url=_file_url(tmp_path), vector=False)
        async with core.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True, BUSY_TIMEOUT_CAP: 1_500})
            await session.commit()
        sent = _driver_statements(monkeypatch)
        async with core.session_factory() as session:
            wait = (await session.execute(text("PRAGMA busy_timeout"))).scalar_one()
        assert (wait, sent[0]) == (5_000, "PRAGMA busy_timeout = 5000")
        sent.clear()
        async with core.session_factory() as session:
            await session.execute(text("SELECT 1"))
        assert sent == ["BEGIN", "SELECT 1"]
        await core.close()

    async def test_a_driver_isolation_level_is_set_back_to_none_at_the_next_checkout(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Guards SQLAlchemy's isolation reset, which gives the driver back its own deferred ``BEGIN``."""
        core = EngineCore(url=_file_url(tmp_path), vector=False)
        async with core.engine.connect() as conn:
            await conn.run_sync(lambda sync: setattr(sync.connection.dbapi_connection, "isolation_level", ""))
        async with core.engine.connect() as conn:
            level = await conn.run_sync(lambda sync: cast("Any", sync.connection.dbapi_connection).isolation_level)
        assert level is None
        await core.close()


# ---------------------------------------------------------------------------
# The host is a core
# ---------------------------------------------------------------------------


class TestTheHost:
    async def test_the_engine_host_is_an_engine_core(self, tmp_path: pathlib.Path) -> None:
        """Guards a second copy of the engine set-up in the host: each member the host does not extend is the core's."""
        host = EngineHost(url=_file_url(tmp_path))
        assert isinstance(host, EngineCore)
        assert [name for name in CORE_MEMBERS if not hasattr(host, name)] == []
        shared = [name for name in CORE_MEMBERS if name not in {"engine", "session_factory", "close"}]
        assert [name for name in shared if getattr(EngineHost, name) is not getattr(EngineCore, name)] == []
        await host.close()

    async def test_the_engine_cannot_be_replaced(self, tmp_path: pathlib.Path) -> None:
        host = EngineHost(url=_file_url(tmp_path))
        with pytest.raises(AttributeError):
            host.engine = host.engine  # ty: ignore[invalid-assignment]
        await host.close()

    async def test_a_session_keeps_its_rows_after_a_commit(self, tmp_path: pathlib.Path) -> None:
        """Pins the configuration: no storage session loads an ORM instance, so nothing else observes it."""
        host = EngineHost(url=_file_url(tmp_path))
        async with host.session_factory() as session:
            assert session.sync_session.expire_on_commit is False
        await host.close()


async def test_a_connection_abandoned_mid_connect_is_force_closed(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When dialect.initialize is cancelled mid-connect, the newly opened DBAPI connection is force-closed."""
    core = EngineCore(url=_file_url(tmp_path), vector=False)
    closed: list[Any] = []
    real_close = core_module._close_abandoned_connection

    def _spy_close(dbapi_connection: Any) -> None:
        closed.append(dbapi_connection)
        real_close(dbapi_connection)

    monkeypatch.setattr(core_module, "_close_abandoned_connection", _spy_close)
    bind = core.engine.sync_engine

    def _abort(*_args: Any, **_kwargs: Any) -> None:
        raise asyncio.CancelledError("connect aborted")

    monkeypatch.setattr(bind.dialect, "initialize", _abort)
    try:
        with pytest.raises(asyncio.CancelledError):
            async with core.engine.connect():
                pass
    finally:
        await core.close()
    gc.collect()
    assert len(closed) == 1
    # Wait for the stopped aiosqlite worker thread to finish closing before dropping the last reference.
    raw = closed[0].driver_connection
    raw._thread.join(timeout=5.0)
    closed.clear()
    gc.collect()


@pytest.mark.postgres
async def test_a_postgres_connection_abandoned_mid_connect_leaves_no_unclosed_asyncpg_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling asyncpg connect mid-handshake closes the socket instead of leaking a ResourceWarning."""
    url = os.environ.get("VFS_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("VFS_TEST_POSTGRES_URL is not set")
    core = EngineCore(url=url, vector=False)
    bind = core.engine.sync_engine

    def _abort(*_args: Any, **_kwargs: Any) -> None:
        raise asyncio.CancelledError("connect aborted")

    monkeypatch.setattr(bind.dialect, "initialize", _abort)
    try:
        with pytest.raises(asyncio.CancelledError):
            async with core.engine.connect():
                pass
    finally:
        await core.close()
    gc.collect()
    await asyncio.sleep(0)
    gc.collect()


async def test_failed_reconnect_on_pooled_record_detaches_connect_cleanup(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failed mid-connect reconnects on a pooled record detach their cleanup finalizer on invalidate."""
    core = EngineCore(
        url=_file_url(tmp_path),
        engine_arguments={"poolclass": AsyncAdaptedQueuePool, "pool_size": 1, "max_overflow": 0},
        vector=False,
    )
    closed: list[Any] = []
    real_close = core_module._close_abandoned_connection

    def _spy_close(dbapi_connection: Any) -> None:
        closed.append(dbapi_connection)
        real_close(dbapi_connection)

    monkeypatch.setattr(core_module, "_close_abandoned_connection", _spy_close)
    failed_drivers: list[weakref.ref[Any]] = []
    capture = False

    @event.listens_for(core.engine.sync_engine, "connect", insert=True)
    def _record_failed(dbapi_connection: Any, _record: Any) -> None:
        if capture:
            failed_drivers.append(weakref.ref(dbapi_connection.driver_connection))

    try:
        async with core.engine.connect() as conn:
            await conn.invalidate()

        real_execute = ClosingCursor.execute

        def _fail_connect(cursor: Any, statement: str, *args: Any) -> Any:
            raise RuntimeError("reconnect aborted")

        monkeypatch.setattr(ClosingCursor, "execute", _fail_connect)
        capture = True
        for _ in range(5):
            with pytest.raises(RuntimeError, match="reconnect aborted"):
                async with core.engine.connect():
                    pass
        capture = False

        monkeypatch.setattr(ClosingCursor, "execute", real_execute)
        async with core.engine.connect() as conn:
            assert (await conn.execute(text("SELECT 1"))).scalar_one() == 1
        gc.collect()
        # Every failed reconnect's driver connection is collectible while the core stays open (not pinned).
        assert len(failed_drivers) == 5
        assert [ref() for ref in failed_drivers] == [None] * 5
    finally:
        await core.close()
    gc.collect()
    assert closed == []


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _driver_statements(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every statement any SQLite connection runs from now on, counted at the driver, which listeners reach too."""
    sent: list[str] = []
    real = ClosingCursor.execute

    def counted(cursor: Any, statement: str, *arguments: Any) -> Any:
        sent.append(statement)
        return real(cursor, statement, *arguments)

    monkeypatch.setattr(ClosingCursor, "execute", counted)
    return sent


def _settings(sent: list[str]) -> int:
    """How many of *sent* are the profile's session settings or the vector probe."""
    return sum(1 for statement in sent if statement in {*SQLITE.session_settings, SQLITE_VEC_PROBE})
