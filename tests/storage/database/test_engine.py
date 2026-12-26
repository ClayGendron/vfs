"""EngineHost lifecycle — construction, first touch, loops and close, and pool exhaustion.

Construction from a URL and engine arguments, the engine a storage
builds and owns, idempotent provisioning under the serialization point,
schema-version verification, restart rebind, cross-loop first touch,
where an attempt runs, and pool exhaustion classified rather than
raised. The single-connection host (serialized sessions, re-minted
connections re-arming first touch) is in ``test_oneconnection.py``.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

import asyncpg
import pytest
from sqlalchemy import Select, create_engine, delete, event, insert, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool, QueuePool
from ulid import ULID

from tests.support.database_helpers import (
    COMMIT,
    STEP,
    UnwrappedDriverError,
    _fresh_url,
    _url,
    _waits_out_every_lock,
    asyncpg_error,
    begin_as_writer,
    ended_after,
    engine_code,
    spy_on_the_schema_step,
    starting,
    trace_of,
    writer_engine,
)
from tests.support.floor_dialect import FLOOR_URL
from tests.support.server_schemas import (
    ENGINE_LEGS,
    absent_schema,
    public_connect_revoked,
    run_as_owner,
    server_role,
    server_storage,
    tables_in,
)
from vfs import PostgresStorage, RecordPlace
from vfs.authority import EVERYONE_NAME
from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.models import Entry
from vfs.models.rows import SCHEMA_FORMAT_VERSION, ULID_LENGTH, build_vfs_tables
from vfs.models.vector import NativeEmbeddingConfig
from vfs.paths import Path
from vfs.results import ErrorKind, Outcome, ResultError, classified
from vfs.results.kinds import ENGINE_ERROR_KEY
from vfs.storage import TRAIT_KEYS, TRAIT_VALUES, StorageBackend, SupportsClose, SupportsTraits
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import core as core_module
from vfs.storage.backends.database import engine as engine_module
from vfs.storage.backends.database.attempts import AttemptSession
from vfs.storage.backends.database.dialects import (
    POSTGRESQL,
    PROFILES,
    SQLITE,
    DurabilityColumn,
    DurabilityProbe,
    StaleSnapshot,
    VectorFunction,
    profile_for,
)
from vfs.storage.backends.database.drivers import ClosingConnection
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.slices import SQL_INT_MAX
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncEngine


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


class TestConstruction:
    async def test_a_storage_builds_its_engine_before_first_touch_and_disposes_it_at_close(self, tmp_path) -> None:
        """The engine is there from construction, so a ``do_connect`` hook or tracing can be put on it."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        connected: list[object] = []
        event.listen(storage.engine.sync_engine, "do_connect", lambda *connect: connected.append(connect))
        assert (storage.engine is storage._host.engine, storage._host._ready, connected) == (True, False, [])
        assert (await storage.first_touch()).success is True
        pool = storage.engine.sync_engine.pool
        assert isinstance(pool, QueuePool)
        assert (len(connected) >= 1, pool.checkedin() >= 1) == (True, True)
        await storage.close()
        assert pool.checkedin() == 0

    async def test_engine_arguments_reach_the_engine_beside_what_vfs_requires(self, tmp_path) -> None:
        """Guards the merge: an argument of the application that is dropped, or one of VFS's that is lost."""
        storage = DatabaseStorage(
            url=_fresh_url(tmp_path),
            engine_arguments={"pool_size": 2, "max_overflow": 0, "connect_args": {"timeout": 9}},
        )
        pool = storage.engine.sync_engine.pool
        assert isinstance(pool, QueuePool)
        assert (pool.size(), pool._max_overflow) == (2, 0)
        assert (await storage.first_touch()).success is True
        async with storage.engine.connect() as connection:
            driver = (await connection.get_raw_connection()).driver_connection
        assert driver is not None
        assert isinstance(driver._conn, ClosingConnection)
        await storage.close()

    async def test_a_schema_on_sqlite_is_a_database_attached_through_the_engine(self, tmp_path) -> None:
        """A SQLite schema is an attached database, so the application attaches it on each connection of the engine."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path), schema="tenant")

        def attach(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute(f"ATTACH DATABASE '{tmp_path}/tenant.sqlite' AS tenant")
            cursor.close()

        event.listen(storage.engine.sync_engine, "connect", attach)
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        assert (await storage.read(path=Path("/a.txt"))).one().content == "a"
        async with storage.engine.connect() as connection:
            held = "SELECT count(*) FROM {}.sqlite_master WHERE name = 'vfs_entries'"
            tables = [(await connection.exec_driver_sql(held.format(name))).scalar_one() for name in ("tenant", "main")]
        assert tables == [1, 0]
        await storage.close()

    def test_an_engine_argument_that_changes_what_vfs_requires_is_refused_at_construction(self, tmp_path) -> None:
        with pytest.raises(ValueError, match=r"engine_arguments\['connect_args'\]\['factory'\]"):
            DatabaseStorage(
                url=_fresh_url(tmp_path), engine_arguments={"connect_args": {"factory": sqlite3.Connection}}
            )

    @pytest.mark.parametrize(
        ("given", "named"),
        [
            ({"poolclass": NullPool}, r"engine_arguments\['poolclass'\]"),
            ({"pool_recycle": 3600}, r"engine_arguments\['pool_recycle'\]"),
            ({"pool": create_engine("sqlite://").pool}, r"engine_arguments\['pool'\]"),
            ({"isolation_level": "AUTOCOMMIT"}, r"engine_arguments\['isolation_level'\]"),
        ],
        ids=["no pool", "a recycle", "a pool of its own", "autocommit"],
    )
    def test_an_in_memory_storage_is_refused_what_would_cost_it_its_database_or_its_transactions(
        self, given, named
    ) -> None:
        with pytest.raises(ValueError, match=named):
            DatabaseStorage(url="sqlite+aiosqlite://", engine_arguments=given)

    async def test_a_storage_in_a_file_takes_no_pool_and_a_recycle(self, tmp_path) -> None:
        """Guards where the refusal stops: with no pool every call opens its own connection to the one file."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path), engine_arguments={"poolclass": NullPool})
        recycled = DatabaseStorage(url=_fresh_url(tmp_path), engine_arguments={"pool_recycle": 3600})
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        assert (await recycled.read(path=Path("/a.txt"))).one().content == "a"
        assert isinstance(storage.engine.sync_engine.pool, NullPool)
        await storage.close()
        await recycled.close()

    def test_a_storage_in_a_file_is_refused_autocommit(self, tmp_path) -> None:
        with pytest.raises(ValueError, match=r"engine_arguments\['isolation_level'\] must not be 'AUTOCOMMIT'"):
            DatabaseStorage(url=_fresh_url(tmp_path), engine_arguments={"isolation_level": "autocommit"})

    def test_the_default_description_names_the_schema_when_one_is_set(self, tmp_path) -> None:
        assert DatabaseStorage(url=_fresh_url(tmp_path)).description == "Database storage"
        assert DatabaseStorage(url=_fresh_url(tmp_path), schema="tenant").description == "Database storage (tenant)"

    def test_satisfies_the_storage_protocols(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert isinstance(storage, StorageBackend)
        assert isinstance(storage, SupportsClose)
        assert isinstance(storage, SupportsTraits)

    def test_traits_stay_within_the_vocabulary(self, tmp_path) -> None:
        traits = DatabaseStorage(url=_fresh_url(tmp_path)).traits()
        assert set(traits) <= TRAIT_KEYS
        assert all(value in TRAIT_VALUES[key] for key, value in traits.items())

    async def test_the_call_is_the_atomic_unit_on_every_tuned_profile_and_undeclared_on_the_floor(
        self, tmp_path, monkeypatch
    ) -> None:
        """Only a tuned engine's rollback is proven by the conformance legs, so the floor declares nothing."""
        for profile in PROFILES.values():
            with monkeypatch.context() as patched:
                patched.setattr(EngineHost, "profile", property(lambda _host, profile=profile: profile))
                assert DatabaseStorage(url=_fresh_url(tmp_path)).traits()["atomic_unit"] == "call"
        floor = DatabaseStorage(url=FLOOR_URL)
        assert floor._host.profile.name not in PROFILES
        assert "atomic_unit" not in floor.traits()
        await floor.close()

    @pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
    async def test_the_tuned_profiles_keep_answers_from_construction_and_the_floor_does_not(
        self, env_var: str | None, tmp_path
    ) -> None:
        """Breaks if the trait waits for first touch, reaches the floor, or survives ``replay_hours=0``."""
        if env_var is not None:
            async with server_storage(env_var) as storage:
                assert storage.traits()["replay"] == "keyed"
            return
        for storage in (SQLiteStorage(path=tmp_path / "a.db"), InMemoryStorage()):
            assert storage.traits()["replay"] == "keyed"
            await storage.close()
        floor = DatabaseStorage(url=FLOOR_URL)
        keeps_none = SQLiteStorage(path=tmp_path / "b.db", replay_hours=0)
        assert "replay" not in floor.traits() and "replay" not in keeps_none.traits()
        await floor.close()
        await keeps_none.close()


# ---------------------------------------------------------------------------
# Durability — read from the live connection once, at first touch
# ---------------------------------------------------------------------------

# The one statement each engine's probe sends, as the recorder sees it.
_PROBES = {
    "sqlite": 'PRAGMA "main".synchronous',
    "postgresql": "SELECT current_setting('synchronous_commit'), current_setting('fsync')",
}


def _sets_on_checkout(storage: DatabaseStorage, *statements: str) -> None:
    """Run *statements* at every checkout, after vfs's own settings, as an application's listener may."""

    def run(dbapi_connection, _record, _proxy) -> None:
        cursor = dbapi_connection.cursor()
        for statement in statements:
            cursor.execute(statement)
        cursor.close()

    event.listen(storage.engine.sync_engine, "checkout", run)


def _probes_sent(storage: DatabaseStorage) -> list[str]:
    """Every statement naming the commit setting that the storage sends, recorded from now on."""
    sent: list[str] = []

    def record(_conn, _cursor, statement, *_rest) -> None:
        if "synchronous" in statement:
            sent.append(statement)

    event.listen(storage.engine.sync_engine, "before_cursor_execute", record)
    return sent


class TestDurability:
    async def test_durability_is_declared_only_once_first_touch_has_read_it(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert "durability" not in storage.traits()
        assert (await storage.first_touch()).success is True
        assert storage.traits()["durability"] == "full"
        await storage.close()

    @pytest.mark.parametrize(
        ("setting", "declared"), [("OFF", "relaxed"), ("NORMAL", "relaxed"), ("FULL", "full"), ("EXTRA", "full")]
    )
    async def test_a_sqlite_file_declares_what_its_synchronous_setting_says(self, tmp_path, setting, declared) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        _sets_on_checkout(storage, f"PRAGMA synchronous = {setting}")
        assert (await storage.first_touch()).success is True
        assert storage.traits()["durability"] == declared
        await storage.close()

    @pytest.mark.parametrize(
        ("settings", "declared"),
        [(("PRAGMA main.synchronous = OFF",), "full"), (("PRAGMA tenant.synchronous = NORMAL",), "relaxed")],
        ids=["main turned down", "tenant turned down"],
    )
    async def test_a_mount_in_an_attached_schema_reads_its_own_databases_setting(
        self, tmp_path, settings, declared
    ) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), schema="tenant")

        def attach(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute(f"ATTACH DATABASE '{tmp_path}/tenant.sqlite' AS tenant")
            cursor.close()

        event.listen(storage.engine.sync_engine, "connect", attach)
        _sets_on_checkout(storage, *settings)
        assert (await storage.first_touch()).success is True
        assert storage.traits()["durability"] == declared
        await storage.close()

    @pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
    async def test_the_probe_is_one_statement_at_first_touch_and_none_after(self, tmp_path, env_var) -> None:
        async with _storage_on(tmp_path, env_var) as storage:
            sent = _probes_sent(storage)
            assert (await storage.first_touch()).success is True
            assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
            assert (await storage.read(path=Path("/a.txt"))).success is True
            assert (await storage.ls(path=Path("/"))).success is True
            assert (await storage.first_touch()).success is True
            assert sent == [_PROBES[storage._host.profile.name]]
            assert storage.traits()["durability"] == "full"

    @pytest.mark.postgres
    @pytest.mark.parametrize(
        ("value", "declared"),
        [("on", "full"), ("remote_apply", "full"), ("remote_write", "full"), ("local", "full"), ("off", "relaxed")],
    )
    async def test_a_postgres_mount_declares_what_synchronous_commit_says(self, value, declared) -> None:
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:

            def per_connection(dbapi_connection, _record) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute(f"SET synchronous_commit = {value}")
                cursor.close()
                dbapi_connection.commit()

            event.listen(storage.engine.sync_engine, "connect", per_connection)
            assert (await storage.first_touch()).success is True
            assert storage.traits()["durability"] == declared

    async def test_a_refused_mount_declares_no_durability(self, tmp_path, monkeypatch) -> None:
        absent = replace(SQLITE, vector_function=VectorFunction(probe="SELECT NULL", missing="absent"))
        monkeypatch.setattr(core_module, "profile_for", lambda _name: absent)
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        sent = _probes_sent(storage)
        refused = await storage.first_touch()
        assert (refused.success, refused.errors[0].kind) == (False, ErrorKind.unavailable)
        assert ("durability" in storage.traits(), sent) == (False, [])
        await storage.close()

    async def test_a_mount_its_schema_check_refuses_sends_no_probe_and_declares_nothing(self, tmp_path) -> None:
        """Guards the probe's place: after the schema check, so a mount refused there declares nothing."""
        await _seed_another_schema_version(tmp_path)
        stale = DatabaseStorage(url=_fresh_url(tmp_path))
        sent = _probes_sent(stale)
        refused = await stale.first_touch()
        assert (refused.success, refused.errors[0].kind) == (False, ErrorKind.schema_mismatch)
        assert ("durability" in stale.traits(), sent) == (False, [])
        await stale.close()

    async def test_a_mount_refused_on_its_next_first_touch_forgets_what_it_read(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        assert storage.traits()["durability"] == "full"
        await storage.close()
        await _seed_another_schema_version(tmp_path)
        _sets_on_checkout(storage, "PRAGMA synchronous = OFF")
        assert (await storage.first_touch()).errors[0].kind == ErrorKind.schema_mismatch
        assert "durability" not in storage.traits()
        await storage.close()

    async def test_a_probe_the_engine_refuses_leaves_the_mount_serving(self, tmp_path, monkeypatch) -> None:
        refused = DurabilityProbe("SELECT no_such_function()", (DurabilityColumn(frozenset({"2"}), frozenset({"0"})),))
        monkeypatch.setattr(core_module, "profile_for", lambda _name: replace(SQLITE, durability_probe=refused))
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        assert "durability" not in storage.traits()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        assert (await storage.read(path=Path("/a.txt"))).one().content == "a"
        await storage.close()

    async def test_a_profile_with_no_probe_declares_nothing(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(core_module, "profile_for", lambda _name: replace(SQLITE, durability_probe=None))
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        sent = _probes_sent(storage)
        assert (await storage.first_touch()).success is True
        assert ("durability" in storage.traits(), sent) == (False, [])
        await storage.close()


async def _seed_another_schema_version(tmp_path) -> None:
    """Provision the file at *tmp_path* if need be, then stamp its meta row with a schema version vfs refuses."""
    seeded = DatabaseStorage(url=_fresh_url(tmp_path))
    await seeded.first_touch()
    async with writer_engine(seeded._host.engine).begin() as conn:
        await conn.execute(update(seeded._host.tables.meta).values(schema_format_version=SCHEMA_FORMAT_VERSION + 1))
    await seeded.close()


@asynccontextmanager
async def _storage_on(tmp_path, env_var: str | None) -> AsyncGenerator[DatabaseStorage]:
    """A SQLite file storage when *env_var* is ``None``, else a storage on that server in a schema of its own."""
    if env_var is not None:
        async with server_storage(env_var) as storage:
            yield storage
        return
    storage = DatabaseStorage(url=_fresh_url(tmp_path))
    try:
        yield storage
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# First touch — provision, verify, refuse
# ---------------------------------------------------------------------------


class TestFirstTouch:
    async def test_first_touch_applies_a_declared_topology_isolation_pin(self, tmp_path, monkeypatch) -> None:
        # SERIALIZABLE is a level the SQLite dialect accepts, so the pinned
        # provisioning transaction exercises the same wiring a real pin takes.
        pinned = replace(SQLITE, topology_isolation="SERIALIZABLE")
        monkeypatch.setattr(core_module, "profile_for", lambda _name: pinned)
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        assert storage._host.profile.topology_isolation == "SERIALIZABLE"
        await storage.close()

    @pytest.mark.parametrize(
        ("env_var", "level"),
        [pytest.param(None, "READ UNCOMMITTED", id="sqlite")]
        + [pytest.param(*leg.values, "SERIALIZABLE", marks=leg.marks, id=leg.id) for leg in ENGINE_LEGS],
    )
    async def test_first_touch_runs_at_the_level_the_profile_declares(
        self, env_var: str | None, level: str, tmp_path, monkeypatch
    ) -> None:
        """Guards a first touch whose transaction is opened without the topology options.

        It then runs at the engine's own default, whatever the profile declares. The level is read from the
        engine, inside the transaction, at its serialization point; the one declared is no default of either.
        A mount whose schema must be made first takes two passes, and each is held to the level.
        """
        shipped = core_module.profile_for
        monkeypatch.setattr(core_module, "profile_for", lambda name: replace(shipped(name), topology_isolation=level))
        found: list[str] = []
        serialize = EngineHost._serialization_point

        async def read_level(self: EngineHost, conn: AsyncConnection) -> None:
            await serialize(self, conn)
            found.append(await conn.get_isolation_level())

        monkeypatch.setattr(EngineHost, "_serialization_point", read_level)
        async with _storage_on(tmp_path, env_var) as storage:
            assert (await storage.first_touch()).success is True
        assert found
        assert set(found) == {level}

    async def test_provisions_meta_and_root_rows(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        result = await storage.first_touch()
        assert result.success is True
        assert storage.mount_identity is not None
        assert len(storage.mount_identity) == ULID_LENGTH
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            meta = (await conn.execute(select(tables.meta))).mappings().one()
            root = (await conn.execute(select(tables.entry))).mappings().one()
        assert meta["schema_format_version"] == SCHEMA_FORMAT_VERSION
        assert meta["mount_identity"] == storage.mount_identity
        assert meta["trash_days"] == 90
        assert root["path"] == "/"
        # '/' is un-typable as a real segment (an engine may fold '' to NULL).
        assert root["name"] == "/"
        assert root["kind"] == "directory"
        assert root["parent_id"] is None
        await storage.close()

    async def test_an_existing_mount_is_verified_never_repaired(self, tmp_path) -> None:
        # The meta row is the contract: a reopened mount issues no DDL, and a
        # table that went missing since is refused by the verb that needs it,
        # like a schema-version mismatch, rather than silently recreated.
        url = _fresh_url(tmp_path)
        seeded = DatabaseStorage(url=url)
        assert (await seeded.first_touch()).success is True
        await seeded.close()
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            await conn.run_sync(build_vfs_tables().edges.drop)
        await engine.dispose()
        reopened = DatabaseStorage(url=url)
        statements: list[str] = []

        @event.listens_for(reopened._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement.lstrip().upper())

        assert (await reopened.first_touch()).success is True
        assert not [s for s in statements if s.startswith("CREATE")]
        written = await reopened.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        assert written.success is False
        assert written.errors[0].kind == ErrorKind.unavailable
        await reopened.close()

    async def test_is_idempotent(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        assert (await storage.first_touch()).success is True
        async with storage._host.engine.connect() as conn:
            count = (await conn.execute(select(storage._host.tables.meta))).all()
        assert len(count) == 1
        await storage.close()

    async def test_applies_database_file_settings(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        await storage.first_touch()
        async with storage._host.engine.connect() as conn:
            journal = (await conn.exec_driver_sql("PRAGMA journal_mode")).scalar_one()
            page = (await conn.exec_driver_sql("PRAGMA page_size")).scalar_one()
        assert journal == "wal"
        assert page == 16384
        await storage.close()

    async def test_restart_rebind_keeps_the_mount_identity(self, tmp_path) -> None:
        first = DatabaseStorage(url=_fresh_url(tmp_path))
        await first.first_touch()
        identity = first.mount_identity
        await first.close()
        second = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await second.first_touch()).success is True
        assert second.mount_identity == identity
        await second.close()

    async def test_version_mismatch_refuses_loudly(self, tmp_path) -> None:
        seeded = DatabaseStorage(url=_fresh_url(tmp_path))
        await seeded.first_touch()
        meta = seeded._host.tables.meta
        async with writer_engine(seeded._host.engine).begin() as conn:
            await conn.execute(update(meta).values(schema_format_version=SCHEMA_FORMAT_VERSION + 1))
        await seeded.close()
        stale = DatabaseStorage(url=_fresh_url(tmp_path))
        result = await stale.first_touch()
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.schema_mismatch
        # No in-place repair: the refusal says to re-provision, as every format bump before it.
        assert "re-provision the mount" in result.errors[0].message
        assert result.errors[0].data == {"found": SCHEMA_FORMAT_VERSION + 1, "expected": SCHEMA_FORMAT_VERSION}
        assert stale.mount_identity is None
        await stale.close()

    @pytest.mark.parametrize("encoding", ["UTF-16le", "UTF-8"])
    async def test_a_sqlite_file_whose_text_is_not_utf8_is_refused_at_first_touch(self, tmp_path, encoding) -> None:
        made = sqlite3.connect(tmp_path / "vfs.sqlite")
        made.execute(f"PRAGMA encoding = '{encoding}'")
        made.execute("CREATE TABLE app_own (x)")
        made.commit()
        made.close()
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        probes: list[str] = []
        event.listen(
            storage._host.engine.sync_engine,
            "before_cursor_execute",
            lambda *args: probes.append(args[2]) if args[2] == "PRAGMA encoding" else None,
        )
        first = await storage.first_touch()
        later = [await storage.stat(path=Path("/")) for _ in range(3)]
        await storage.close()
        if encoding == "UTF-8":
            assert (first.success, [result.success for result in later], len(probes)) == (True, [True] * 3, 1)
            return
        assert [result.errors[0].kind for result in later] == [ErrorKind.schema_mismatch] * 3
        (error,) = first.errors
        assert (error.kind, error.retryable) == (ErrorKind.schema_mismatch, False)
        assert "stores text as UTF-16le" in error.message and "vfs stores text as UTF-8" in error.message
        assert error.data == {"found": "UTF-16le", "expected": "UTF-8"}

    async def test_a_database_at_format_28_is_refused_at_first_touch(self, tmp_path) -> None:
        """Guards: a database whose name keys hold no generation served as if they did."""
        seeded = DatabaseStorage(url=_fresh_url(tmp_path))
        await seeded.first_touch()
        meta = seeded._host.tables.meta
        async with writer_engine(seeded._host.engine).begin() as conn:
            await conn.execute(update(meta).values(schema_format_version=28))
        await seeded.close()
        stale = DatabaseStorage(url=_fresh_url(tmp_path))
        result = await stale.first_touch()
        assert [error.kind for error in result.errors] == [ErrorKind.schema_mismatch]
        assert result.errors[0].data == {"found": 28, "expected": SCHEMA_FORMAT_VERSION}
        await stale.close()

    async def test_first_touch_writes_the_history_s_first_row(self, tmp_path) -> None:
        """First touch records revision 0 for the root posture with matching instant and zero subjects."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path), posture="list")
        assert (await storage.first_touch()).success is True
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            history = (await conn.execute(select(tables.rights_history))).mappings().all()
            subjects = (await conn.execute(select(tables.rights_history_subjects))).all()
            grants = (await conn.execute(select(tables.grants))).mappings().all()
        assert len(history) == 1 and subjects == [] and len(grants) == 1
        row = history[0]
        assert (
            row["revision"],
            row["ordinal"],
            row["verb"],
            row["path_prefix"],
            row["principal_id"],
            row["group_id"],
            row["level"],
            row["previous_level"],
            row["previous_revision"],
            row["actor"],
            row["actor_kind"],
            row["provenance"],
            row["source_identity"],
        ) == (0, 0, "first_touch", "/", EVERYONE_NAME, None, "list", None, None, "system", "system", "system", None)
        assert row["changed_at"] == grants[0]["granted_at"]
        await storage.close()

    async def test_a_mount_of_the_earlier_format_is_refused(self, tmp_path) -> None:
        """A mount provisioned under format 37 is refused without creating any new tables."""
        seeded = DatabaseStorage(url=_fresh_url(tmp_path))
        await seeded.first_touch()
        meta = seeded._host.tables.meta
        async with writer_engine(seeded._host.engine).begin() as conn:
            await conn.execute(update(meta).values(schema_format_version=37))
        await seeded.close()
        stale = DatabaseStorage(url=_fresh_url(tmp_path))
        statements: list[str] = []
        event.listen(
            stale._host.engine.sync_engine,
            "before_cursor_execute",
            lambda _c, _cur, sql, *_rest: statements.append(sql.lstrip().upper()),
        )
        result = await stale.first_touch()
        assert result.success is False
        assert [error.kind for error in result.errors] == [ErrorKind.schema_mismatch]
        assert "re-provision the mount" in result.errors[0].message
        assert result.errors[0].data == {"found": 37, "expected": SCHEMA_FORMAT_VERSION}
        assert not [sql for sql in statements if sql.startswith("CREATE")]
        await stale.close()

    async def test_history_days_is_seeded_and_changed_as_trash_days_is(
        self, tmp_path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """``history_days`` defaults to 365, forwards across all storage classes, validates, warns once, and updates."""

        class _Days(int):
            pass

        # Validation on bad inputs (bool, negative, above SQL_INT_MAX, non-int).
        bad_values: tuple[Any, ...] = (True, False, -1, SQL_INT_MAX + 1, "30", 1.5)
        for bad in bad_values:
            with pytest.raises(ValueError, match="history_days"):
                DatabaseStorage(url=_fresh_url(tmp_path), history_days=bad)

        # Forwarding through SQLiteStorage, PostgresStorage, and InMemoryStorage.
        mem = InMemoryStorage(history_days=_Days(45))
        assert type(mem._host.history_days) is int and mem._host.history_days == 45
        await mem.close()
        sq = SQLiteStorage(path=tmp_path / "sq.db", history_days=120)
        assert sq._host.history_days == 120
        await sq.close()
        pg = PostgresStorage(url="postgresql+asyncpg://u@localhost/db", history_days=200)
        assert pg._host.history_days == 200
        await pg.close()

        # Default 365 seeded at first touch.
        default_dir = tmp_path / "default"
        default_dir.mkdir()
        default_storage = DatabaseStorage(url=_fresh_url(default_dir))
        assert (await default_storage.first_touch()).success is True
        async with default_storage._host.engine.connect() as conn:
            stored_default = (await conn.execute(select(default_storage._host.tables.meta.c.history_days))).scalar_one()
        assert stored_default == 365
        await default_storage.close()

        # Seeded override, set_history_days + close + start emits no spurious warning.
        url = _fresh_url(tmp_path)
        s = DatabaseStorage(url=url, history_days=_Days(180))
        assert type(s._host.history_days) is int and s._host.history_days == 180
        with caplog.at_level(logging.WARNING, logger="vfs.storage.backends.database.engine"):
            assert (await s.first_touch()).success is True
            assert (await s.set_history_days(_Days(60))).success is True
            assert type(s._host.history_days) is int and s._host.history_days == 60
            await s.close()
            assert (await s.first_touch()).success is True
        assert [r for r in caplog.records if "history_days" in r.getMessage()] == []
        async with s._host.engine.connect() as conn:
            assert (await conn.execute(select(s._host.tables.meta.c.history_days))).scalar_one() == 60

        # set_history_days rejects invalid inputs before touching the database.
        for bad in bad_values:
            with pytest.raises(ValueError, match="history_days"):
                await s.set_history_days(bad)

        # A mismatching storage warns at most once across close() + start cycles and obeys stored value.
        caplog.clear()
        mismatch = DatabaseStorage(url=url, history_days=14)
        with caplog.at_level(logging.WARNING, logger="vfs.storage.backends.database.engine"):
            assert (await mismatch.first_touch()).success is True
            await mismatch.close()
            assert (await mismatch.first_touch()).success is True
        warnings = [r for r in caplog.records if "history_days" in r.getMessage()]
        assert len(warnings) == 1
        assert "60" in warnings[0].getMessage() and "14" in warnings[0].getMessage()
        await mismatch.close()

        # Missing vfs_meta row refuses set_history_days non-retryably.
        async with s._host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(delete(s._host.tables.meta))
            await session.commit()
        missing = await s.set_history_days(15)
        assert missing.success is False
        assert missing.ops == ("set_history_days",)
        assert missing.errors[0].kind == ErrorKind.unavailable
        assert missing.errors[0].retryable is False
        await s.close()

    async def test_the_first_routed_op_triggers_first_touch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        result = await storage.stat(path=Path("/"))
        assert result.success is True
        assert result.rows[0].kind == "directory"
        assert storage.mount_identity is not None
        await storage.close()

    async def test_ops_surface_the_mismatch_refusal(self, tmp_path) -> None:
        seeded = DatabaseStorage(url=_fresh_url(tmp_path))
        await seeded.first_touch()
        meta = seeded._host.tables.meta
        async with writer_engine(seeded._host.engine).begin() as conn:
            await conn.execute(update(meta).values(schema_format_version=SCHEMA_FORMAT_VERSION + 1))
        await seeded.close()
        stale = DatabaseStorage(url=_fresh_url(tmp_path))
        result = await stale.stat(path=Path("/"))
        assert result.errors[0].kind == ErrorKind.schema_mismatch
        await stale.close()

    async def test_half_provisioned_database_refuses_with_a_classified_error(self, tmp_path) -> None:
        # Root entry present but no meta row: the provision IntegrityError
        # is NOT the designed meta race and must classify, never leak raw.
        tables = build_vfs_tables()
        seed = create_async_engine(_fresh_url(tmp_path))
        now = datetime.now(UTC)
        async with seed.begin() as conn:
            await conn.run_sync(tables.metadata.create_all)
            await conn.execute(
                insert(tables.entry).values(
                    entry_id=str(ULID()),
                    parent_id=None,
                    path="/",
                    name="/",
                    kind="directory",
                    version=0,
                    everyone_level=LEVEL_RANK["read_write"],
                    created_at=now,
                    updated_at=now,
                )
            )
        await seed.dispose()
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        result = await storage.first_touch()
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unavailable
        assert "inconsistently provisioned" in result.errors[0].message
        assert storage.mount_identity is None
        await storage.close()

    async def test_two_instances_first_touch_concurrently(self, tmp_path) -> None:
        a = DatabaseStorage(url=_fresh_url(tmp_path))
        b = DatabaseStorage(url=_fresh_url(tmp_path))
        # The second to the file waits on the first's provisioning commit, never on the busy budget.
        _waits_out_every_lock(a)
        _waits_out_every_lock(b)
        first, second = await asyncio.gather(a.first_touch(), b.first_touch())
        assert first.success is True
        assert second.success is True
        assert a.mount_identity == b.mount_identity
        async with a._host.engine.connect() as conn:
            rows = (await conn.execute(select(a._host.tables.meta))).all()
        assert len(rows) == 1
        await a.close()
        await b.close()

    async def test_concurrent_ensure_ready_on_one_host_serves_both_waiters(self, tmp_path) -> None:
        host = EngineHost(url=_fresh_url(tmp_path))
        first, second = await asyncio.gather(host.ensure_ready(), host.ensure_ready())
        assert first is None and second is None
        assert host.mount_identity is not None
        await host.close()

    async def test_serialization_point_takes_the_postgres_advisory_lock(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        await storage.first_touch()
        host = storage._host

        class _RecordingConn:
            def __init__(self) -> None:
                self.statements: list[object] = []

            async def execute(self, statement: object) -> None:
                self.statements.append(statement)

        conn = _RecordingConn()
        await host._serialization_point(cast("AsyncConnection", conn))
        assert conn.statements == []  # sqlite serializes via BEGIN IMMEDIATE, not a lock statement
        host._profile = POSTGRESQL
        await host._serialization_point(cast("AsyncConnection", conn))
        assert len(conn.statements) == 1
        assert "pg_advisory_xact_lock" in str(conn.statements[0])
        await storage.close()


class TestServerFloor:
    async def test_a_server_older_than_the_oldest_supported_is_refused_at_first_touch(
        self, tmp_path, monkeypatch
    ) -> None:
        """Guards: the floor never read, a refusal that provisions anyway, or one that latches."""
        monkeypatch.setattr(core_module, "profile_for", lambda _name: replace(SQLITE, oldest_server=(99,)))
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        refused = await storage.first_touch()
        running = ".".join(str(part) for part in sqlite3.sqlite_version_info)
        [error] = refused.errors
        assert error.kind == ErrorKind.unavailable
        assert (
            f"this sqlite server is version {running}, older than 99, the oldest vfs supports; "
            "the oldest supported version follows the PostgreSQL project's support window"
        ) in error.message
        async with storage._host.engine.connect() as conn:
            assert await conn.run_sync(lambda sync: inspect(sync).get_table_names()) == []
        monkeypatch.setattr(storage._host, "_profile", replace(SQLITE, oldest_server=(3,)))
        assert (await storage.first_touch()).success is True
        await storage.close()


# ---------------------------------------------------------------------------
# The schema at first touch — made in a step of its own, refused by name
# ---------------------------------------------------------------------------

POSTGRES_URL = "VFS_TEST_POSTGRES_URL"


def _raising_at_the_meta_read(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    """Every connection raises *error* for the read of the mount's meta row and serves everything else."""
    real = AsyncConnection.execute

    async def execute(self: AsyncConnection, statement: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(statement, Select) and "schema_format_version" in str(statement):
            raise error
        return await real(self, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncConnection, "execute", execute)


def _refusing_the_tables_once(monkeypatch: pytest.MonkeyPatch, storage: DatabaseStorage) -> None:
    """The mount's ``create_all`` raises 42501 the first time it is called, then makes the tables."""
    metadata = storage._host.tables.metadata
    real = metadata.create_all
    calls: list[object] = []

    def create_all(*args: Any, **kwargs: Any) -> None:
        calls.append(args)
        if len(calls) == 1:
            raise asyncpg_error("42501", "CREATE TABLE")
        real(*args, **kwargs)

    monkeypatch.setattr(metadata, "create_all", create_all)


def _refusals(result: Outcome) -> list[tuple[object, bool, object]]:
    return [(error.kind, error.retryable, error.data) for error in result.errors]


# Every schema whose name begins a given name, the truncations an engine makes of it among them.
_SCHEMAS_PREFIXING = text("SELECT nspname FROM pg_namespace WHERE starts_with(:name, nspname)")
# The bytes column's storage mode, and how many vector indexes the chunks table holds.
_SHAPED_BY_THE_POSTGRES_DDL = text(
    "SELECT a.attstorage::text, (SELECT count(*) FROM pg_indexes WHERE schemaname = :schema "
    "AND indexname = 'ix_vfs_chunks_embedding') FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = :schema AND c.relname = 'vfs_blobs' "
    "AND a.attname = 'data'"
)


def _a_file() -> list[Entry]:
    return [Entry(path=Path("/a.txt"), content="a")]


class TestSchemaAtFirstTouch:
    async def test_the_schema_step_runs_between_two_passes_and_never_on_a_reopen(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the step run inside the provisioning transaction or while it holds a connection, the step on a
        reopened mount, or a refused call that marks the step as run so the next call skips it."""
        monkeypatch.setattr(engine_module, "schema_step_due", lambda *_args: True)
        url = _fresh_url(tmp_path)
        storage = DatabaseStorage(url=url)
        trace = trace_of(storage.engine)
        calls = spy_on_the_schema_step(monkeypatch, engine_module, storage.engine, trace)
        assert (await storage.first_touch()).success is True
        ((checked_out, before),) = calls
        assert (checked_out, len(starting(before, "BEGIN IMMEDIATE")), starting(before, "CREATE TABLE")) == (0, 1, [])
        assert ended_after(before, "BEGIN IMMEDIATE") is True
        assert starting(trace[trace.index(STEP) :], "CREATE TABLE") != []
        reopened = DatabaseStorage(url=url)
        assert (await reopened.first_touch()).success is True
        assert len(calls) == 1
        (tmp_path / "refused").mkdir()
        refused = DatabaseStorage(url=_fresh_url(tmp_path / "refused"))
        refused_trace = trace_of(refused.engine)
        refusal = classified(ErrorKind.unavailable, detail="a stand-in for the step's refusal")

        async def refuse(*_args: Any) -> ResultError:
            return refusal

        monkeypatch.setattr(engine_module, "ensure_schema", refuse)
        assert (await refused.first_touch()).errors == [refusal]
        assert starting(refused_trace, "CREATE TABLE") == []
        again = spy_on_the_schema_step(monkeypatch, engine_module, refused.engine, refused_trace)
        assert (await refused.first_touch()).success is True
        assert len(again) == 1
        for each in (storage, reopened, refused):
            await each.close()

    async def test_a_role_that_may_not_create_the_tables_is_refused_naming_the_schema_and_create(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a refused ``CREATE TABLE`` read as an internal defect, as retryable, or naming no schema."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        _refusing_the_tables_once(monkeypatch, storage)
        refused = _refusals(await storage.first_touch())
        assert refused == [
            (ErrorKind.unavailable, False, {"schema": "main", "privilege": "CREATE", **engine_code("sqlite", "42501")})
        ]
        await storage.close()

    async def test_any_other_failure_of_the_tables_reaches_the_classifier(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: every failure of ``CREATE TABLE`` read as a refused privilege, a statement defect among them."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path))

        def defect(*_args: Any, **_kwargs: Any) -> None:
            raise asyncpg_error("42601", "CREATE TABLE")

        monkeypatch.setattr(storage._host.tables.metadata, "create_all", defect)
        carried = {ENGINE_ERROR_KEY: {"dialect": "sqlite", "sqlstate": "42601"}}
        assert _refusals(await storage.first_touch()) == [(ErrorKind.internal, False, carried)]
        await storage.close()

    async def test_a_privilege_refusal_outside_provisioning_names_the_schema_only(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a privilege refused on a provisioned mount read as internal, or naming a privilege vfs guessed."""
        storage = DatabaseStorage(url=_url(tmp_path))
        _raising_at_the_meta_read(monkeypatch, asyncpg_error("42501", "SELECT"))
        assert _refusals(await storage.first_touch()) == [
            (ErrorKind.unavailable, False, {"schema": "main", **engine_code("sqlite", "42501")})
        ]
        await storage.close()

    async def test_a_missing_schema_at_first_touch_is_never_retryable(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a missing schema answered as retryable, which no wait makes."""
        storage = DatabaseStorage(url=_url(tmp_path))
        _raising_at_the_meta_read(monkeypatch, asyncpg_error("3F000", "SELECT"))
        assert _refusals(await storage.first_touch()) == [
            (ErrorKind.unavailable, False, {"schema": "main", **engine_code("sqlite", "3F000")})
        ]
        await storage.close()

    async def test_an_unwrapped_driver_error_at_first_touch_is_answered_only_for_a_refused_privilege(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a refused privilege the driver raised unwrapped escaping a verb, or every other error caught."""
        storage = DatabaseStorage(url=_url(tmp_path), schema="vfs")
        raised: list[Exception] = [UnwrappedDriverError("42501")]

        async def connect_fails() -> None:
            raise raised[0]

        monkeypatch.setattr(storage._host, "apply_file_settings", connect_fails)
        assert _refusals(await storage.first_touch()) == [
            (ErrorKind.unavailable, False, {"schema": "vfs", **engine_code("sqlite", "42501")})
        ]
        raised[0] = RuntimeError("not a driver's refusal")
        with pytest.raises(RuntimeError):
            await storage.first_touch()
        await storage.close()

    async def test_a_verbs_privilege_refusal_is_still_internal(self, tmp_path: pathlib.Path) -> None:
        """Guards: the first-touch reading of 42501 leaking into the classifier every verb's failure goes through."""
        host = EngineHost(url=_url(tmp_path))
        assert host.classify_failure(asyncpg_error("42501", "UPDATE"), context="write").kind is ErrorKind.internal
        await host.close()

    async def test_first_touch_on_sqlite_sends_no_schema_statement(self, tmp_path: pathlib.Path) -> None:
        """Guards: a schema statement or a second provisioning pass on SQLite, with or without an attached schema."""
        (tmp_path / "plain").mkdir()
        (tmp_path / "tenant").mkdir()
        plain = DatabaseStorage(url=_fresh_url(tmp_path / "plain"))
        tenant = DatabaseStorage(url=_fresh_url(tmp_path / "tenant"), schema="tenant")

        def attach(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute(f"ATTACH DATABASE '{tmp_path}/tenant/tenant.sqlite' AS tenant")
            cursor.close()

        event.listen(tenant.engine.sync_engine, "connect", attach)
        for storage in (plain, tenant):
            trace = trace_of(storage.engine)
            assert (await storage.first_touch()).success is True
            assert len(starting(trace, "BEGIN IMMEDIATE")) == 1
            assert (await storage.write(entries=_a_file())).success is True
            assert starting(trace, "CREATE SCHEMA") == []
            await storage.close()

    @pytest.mark.postgres
    async def test_first_touch_makes_an_absent_schema_and_commits_it_before_the_tables(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: an absent schema left to fail first touch, or made inside the provisioning transaction, holding
        its catalog row through every table statement."""
        async with absent_schema(POSTGRES_URL) as (url, name):
            storage = PostgresStorage(url=url, schema=name)
            trace = trace_of(storage.engine)
            calls = spy_on_the_schema_step(monkeypatch, engine_module, storage.engine, trace)
            try:
                assert (await storage.write(entries=_a_file())).success is True
            finally:
                await storage.close()
            assert await tables_in(url, name) is not None
        made = [index for index, sql in enumerate(trace) if sql.startswith("CREATE SCHEMA")]
        first_table = next(index for index, sql in enumerate(trace) if sql.startswith("CREATE TABLE"))
        assert len(made) == 1
        assert COMMIT in trace[made[0] : first_table]
        ((checked_out, before),) = calls
        assert (checked_out, ended_after(before, "SELECT PG_ADVISORY_XACT_LOCK")) == (0, True)

    @pytest.mark.postgres
    async def test_a_schema_name_that_needs_quoting_is_provisioned_and_served(self) -> None:
        """Guards: a statement that formats the table's name into its text unquoted, failing on a mixed-case name."""
        async with absent_schema(POSTGRES_URL, " Mixed Case") as (url, name):
            storage = PostgresStorage(url=url, schema=name, native_embedding=NativeEmbeddingConfig(dimension=8))
            try:
                assert (await storage.write(entries=_a_file())).success is True
                assert (await storage.read(path=Path("/a.txt"))).success is True
            finally:
                await storage.close()
            engine = create_async_engine(url)
            try:
                async with engine.connect() as conn:
                    shaped = await conn.execute(_SHAPED_BY_THE_POSTGRES_DDL, {"schema": name})
                    assert shaped.one() == ("e", 1)
            finally:
                await engine.dispose()

    @pytest.mark.postgres
    async def test_a_schema_name_over_the_identifier_limit_is_never_made_under_a_truncated_name(self) -> None:
        """Guards: a schema made under the engine's truncation of an over-long name, which the tables never reach."""
        async with absent_schema(POSTGRES_URL, "_" + "a" * 60) as (url, name):
            storage = PostgresStorage(url=url, schema=name)
            try:
                refused = await storage.write(entries=_a_file())
            finally:
                await storage.close()
            engine = create_async_engine(url)
            try:
                async with engine.connect() as conn:
                    prefixes = await conn.execute(_SCHEMAS_PREFIXING, {"name": name})
                    assert prefixes.scalars().all() == []
            finally:
                await engine.dispose()
        assert [error.kind for error in refused.errors] == [ErrorKind.unavailable]
        assert "exceeds maximum length" in refused.errors[0].message

    @pytest.mark.postgres
    async def test_a_pre_made_schema_gets_no_schema_statement(self) -> None:
        """Guards: a schema statement sent for a schema that is there."""
        async with server_storage(POSTGRES_URL) as storage:
            trace = trace_of(storage.engine)
            assert (await storage.first_touch()).success is True
        assert starting(trace, "CREATE SCHEMA") == []

    @pytest.mark.postgres
    async def test_a_role_without_create_is_refused_naming_the_schema_and_the_privilege(self) -> None:
        """Guards: a role that may not make the schema told "Internal error", or told to retry, or left a schema."""
        async with absent_schema(POSTGRES_URL) as (url, name), server_role(POSTGRES_URL) as role_url:
            storage = PostgresStorage(url=role_url, schema=name)
            try:
                refused = _refusals(await storage.write(entries=_a_file()))
            finally:
                await storage.close()
            assert refused == [
                (
                    ErrorKind.unavailable,
                    False,
                    {"schema": name, "privilege": "CREATE", **engine_code("postgresql", "42501")},
                )
            ]
            assert await tables_in(url, name) is None

    @pytest.mark.postgres
    async def test_a_least_privilege_role_is_served_on_a_pre_made_schema(self) -> None:
        """Guards: an unconditional ``CREATE SCHEMA``, which refuses a role without database ``CREATE``."""
        async with absent_schema(POSTGRES_URL) as (url, name):
            await run_as_owner(url, f"CREATE SCHEMA {name}")
            async with server_role(POSTGRES_URL, f"GRANT USAGE, CREATE ON SCHEMA {name} TO {{role}}") as role_url:
                storage = PostgresStorage(url=role_url, schema=name)
                trace = trace_of(storage.engine)
                try:
                    assert (await storage.write(entries=_a_file())).success is True
                finally:
                    await storage.close()
        assert starting(trace, "CREATE SCHEMA") == []

    @pytest.mark.postgres
    async def test_a_role_that_may_not_create_tables_is_refused_naming_create(self) -> None:
        """Guards: a role with ``USAGE`` alone told "Internal error" at its first ``CREATE TABLE``."""
        async with absent_schema(POSTGRES_URL) as (url, name):
            await run_as_owner(url, f"CREATE SCHEMA {name}")
            async with server_role(POSTGRES_URL, f"GRANT USAGE ON SCHEMA {name} TO {{role}}") as role_url:
                storage = PostgresStorage(url=role_url, schema=name)
                try:
                    refused = _refusals(await storage.write(entries=_a_file()))
                finally:
                    await storage.close()
        assert refused == [
            (
                ErrorKind.unavailable,
                False,
                {"schema": name, "privilege": "CREATE", **engine_code("postgresql", "42501")},
            )
        ]

    @pytest.mark.postgres
    async def test_a_role_that_may_not_use_a_provisioned_mount_names_the_schema_only(self) -> None:
        """Guards: a role without ``USAGE`` on a provisioned mount told "Internal error", or a guessed privilege."""
        async with absent_schema(POSTGRES_URL) as (url, name):
            owner = PostgresStorage(url=url, schema=name)
            try:
                assert (await owner.first_touch()).success is True
            finally:
                await owner.close()
            async with server_role(POSTGRES_URL) as role_url:
                storage = PostgresStorage(url=role_url, schema=name)
                try:
                    refused = _refusals(await storage.write(entries=_a_file()))
                finally:
                    await storage.close()
        assert refused == [(ErrorKind.unavailable, False, {"schema": name, **engine_code("postgresql", "42501")})]

    @pytest.mark.postgres
    async def test_no_refusal_names_the_database_a_role_the_server_version_or_the_drivers_words(self) -> None:
        """Guards: a refusal that carries the driver's text, which names the database, to an anonymous caller."""
        refusals: list[tuple[str, ResultError]] = []

        async def refused_write(url: Any, schema: str | None, role: str) -> None:
            storage = PostgresStorage(url=url, schema=schema)
            try:
                (error,) = (await storage.write(entries=_a_file())).errors
            finally:
                await storage.close()
            refusals.append((role, error))

        async with absent_schema(POSTGRES_URL) as (url, name):
            database = str(make_url(url).database)
            async with server_role(POSTGRES_URL) as role_url:
                await refused_write(role_url, name, str(role_url.username))
                store = KernelStore(RecordPlace(url=role_url, label=name, schema=name))
                try:
                    with pytest.raises(KernelStoreUnavailable) as raised:
                        await store.commit(lambda session: session.execute(text("SELECT 1")))
                finally:
                    await store.close()
                refusals.append((str(role_url.username), raised.value.error))
            await run_as_owner(url, f"CREATE SCHEMA {name}")
            async with server_role(POSTGRES_URL, f"GRANT USAGE ON SCHEMA {name} TO {{role}}") as role_url:
                await refused_write(role_url, name, str(role_url.username))
            owner = PostgresStorage(url=url, schema=name)
            try:
                assert (await owner.first_touch()).success is True
            finally:
                await owner.close()
            async with server_role(POSTGRES_URL) as role_url:
                await refused_write(role_url, name, str(role_url.username))
            nowhere = f"ALTER ROLE {{role}} SET search_path TO {name}_nowhere"
            async with server_role(POSTGRES_URL, nowhere) as role_url:
                await refused_write(role_url, None, str(role_url.username))
            async with public_connect_revoked(POSTGRES_URL), server_role(POSTGRES_URL, connect=False) as role_url:
                await refused_write(role_url, name, str(role_url.username))
            engine = create_async_engine(url)
            try:
                async with engine.connect() as conn:
                    version = (await conn.execute(text("SHOW server_version"))).scalar_one()
            finally:
                await engine.dispose()
        assert [(error.kind, error.retryable) for _role, error in refusals] == [(ErrorKind.unavailable, False)] * 6
        for role, error in refusals:
            own = dict(error.data or {})
            # The engine's code is read on its own: its key holds no name the server gave.
            code = own.pop(ENGINE_ERROR_KEY, None)
            assert code is None or (code["dialect"], code["sqlstate"] in {"42501", "3F000"}) == ("postgresql", True)
            told = f"{error.message} {own}".replace(name, "")  # the schema is named on purpose
            for secret in (database, role, version, version.split()[0], "permission denied", "asyncpg"):
                assert secret not in told, (secret, told)

    @pytest.mark.postgres
    async def test_a_role_refused_connect_is_answered_unavailable_and_never_raises(self) -> None:
        """Guards: the driver's own exception, which SQLAlchemy does not wrap at connect, raised out of a verb."""
        refused_role = server_role(POSTGRES_URL, connect=False)
        async with (
            absent_schema(POSTGRES_URL) as (_url, name),
            refused_role as role_url,
            public_connect_revoked(POSTGRES_URL),
        ):
            storage = PostgresStorage(url=role_url, schema=name)
            try:
                written = await storage.write(entries=_a_file())
                touched = await storage.first_touch()
            finally:
                await storage.close()
        refused = [(ErrorKind.unavailable, False, {"schema": name, **engine_code("postgresql", "42501")})]
        assert (_refusals(written), _refusals(touched)) == (refused, refused)

    @pytest.mark.postgres
    async def test_a_connect_failure_other_than_a_refused_privilege_is_raised_as_before(self) -> None:
        """Guards: the catch for a privilege refused at connect widened to every error a connect raises."""
        limited = server_role(POSTGRES_URL, options="CONNECTION LIMIT 0")
        async with absent_schema(POSTGRES_URL) as (_url, name), limited as role_url:
            storage = PostgresStorage(url=role_url, schema=name)
            store = KernelStore(RecordPlace(url=role_url, label=name, schema=name))
            try:
                with pytest.raises(asyncpg.exceptions.TooManyConnectionsError):
                    await storage.write(entries=_a_file())
                with pytest.raises(asyncpg.exceptions.TooManyConnectionsError):
                    await store.commit(lambda transaction: transaction.execute(select(text("1"))))
            finally:
                await storage.close()
                await store.close()

    @pytest.mark.postgres
    async def test_two_first_touches_of_one_absent_schema_make_it_once_and_the_tables_once(self) -> None:
        """Guards: the loser of the schema race refused, or the tables made twice."""
        async with absent_schema(POSTGRES_URL) as (url, name):
            storages = [PostgresStorage(url=url, schema=name) for _ in range(2)]
            traces = [trace_of(storage.engine) for storage in storages]
            try:
                touched = await asyncio.gather(*(storage.first_touch() for storage in storages))
            finally:
                for storage in storages:
                    await storage.close()
            assert [result.success for result in touched] == [True, True]
            assert await tables_in(url, name) is not None
        assert sum(len(starting(trace, "CREATE SCHEMA")) for trace in traces) in {1, 2}
        assert sorted(bool(starting(trace, "CREATE TABLE")) for trace in traces) == [False, True]

    @pytest.mark.postgres
    async def test_a_failed_first_touch_after_the_step_leaves_the_schema_and_the_next_one_uses_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a schema the step committed rolled back with the tables, or made again by the next first touch."""
        async with absent_schema(POSTGRES_URL) as (url, name):
            storage = PostgresStorage(url=url, schema=name)
            _refusing_the_tables_once(monkeypatch, storage)
            try:
                refused = _refusals(await storage.write(entries=_a_file()))
                left = await tables_in(url, name)
                trace = trace_of(storage.engine)
                served = await storage.write(entries=_a_file())
            finally:
                await storage.close()
        assert refused == [
            (
                ErrorKind.unavailable,
                False,
                {"schema": name, "privilege": "CREATE", **engine_code("postgresql", "42501")},
            )
        ]
        assert (left, served.success, starting(trace, "CREATE SCHEMA")) == (0, True, [])


# ---------------------------------------------------------------------------
# Loops and close
# ---------------------------------------------------------------------------


class TestVidMint:
    """The mint is built at first touch from the database's identity: the vid is the database's, not the object's."""

    async def test_two_storage_objects_over_one_database_mint_one_vid(self, tmp_path) -> None:
        """Mutation guarded: a mint keyed by something of the object's own, such as a fresh ULID at construction."""
        url = f"sqlite+aiosqlite:///{tmp_path / 'one.db'}"
        first, second = DatabaseStorage(url=url), DatabaseStorage(url=url)
        other = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path / 'other.db'}")
        for storage in (first, other):
            assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])).success is True
        seen = [(await storage.stat(path=Path("/a.txt"))).one() for storage in (first, second, other)]
        assert [row.version for row in seen] == [1, 1, 1]
        assert len({seen[0].vid, seen[1].vid}) == 1
        assert seen[2].vid != seen[0].vid
        for storage in (first, second, other):
            await storage.close()


class TestLifecycle:
    def test_construct_on_one_loop_first_touch_on_another(self, tmp_path) -> None:
        async def construct() -> DatabaseStorage:
            return DatabaseStorage(url=_fresh_url(tmp_path))

        loop = asyncio.new_event_loop()
        try:
            storage = loop.run_until_complete(construct())
        finally:
            loop.close()

        async def touch_and_close() -> str | None:
            assert (await storage.first_touch()).success is True
            identity = storage.mount_identity
            await storage.close()
            return identity

        assert asyncio.run(touch_and_close()) is not None

    async def test_every_connection_carries_the_session_settings(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        async with storage.engine.connect() as conn:
            like = (await conn.exec_driver_sql("SELECT 'A' LIKE 'a'")).scalar_one()
            timeout = (await conn.exec_driver_sql("PRAGMA busy_timeout")).scalar_one()
        assert like == 0  # case_sensitive_like = ON
        assert timeout == 5000
        await storage.close()

    async def test_the_dialect_policy_is_resolved_at_construction_with_no_connection(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        pool = storage.engine.sync_engine.pool
        assert isinstance(pool, QueuePool)
        assert (storage._host.profile.name, pool.checkedin(), pool.checkedout()) == ("sqlite", 0, 0)
        await storage.close()

    async def test_built_close_is_idempotent(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        await storage.first_touch()
        await storage.close()
        await storage.close()

    async def test_every_close_releases_what_a_start_re_minted(self, tmp_path) -> None:
        # close → start → close: the start re-mints connections,
        # and the second close must release them — close is never one-shot.
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        await storage.close()
        assert (await storage.first_touch()).success is True
        result = await storage.stat(path=Path("/"))
        assert result.success is True
        pool = storage._host.engine.sync_engine.pool
        assert isinstance(pool, QueuePool)
        assert pool.checkedin() >= 1
        await storage.close()
        assert pool.checkedin() == 0

    async def test_retry_waits_are_jittered_within_a_doubling_step(self, tmp_path, monkeypatch) -> None:
        # Two rivals that collided must not sleep the same schedule and
        # collide again: each wait is a draw in [step / 2, step], the step
        # doubling per attempt, so the longest possible wait is unchanged.
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        host = storage._host
        monkeypatch.setattr(host, "_retry_attempts", 4)
        monkeypatch.setattr(host, "_retry_base_delay", 0.05)
        slept: list[float] = []
        draws: list[tuple[float, float]] = []

        async def fake_sleep(seconds: float) -> None:
            slept.append(seconds)

        def fake_uniform(low: float, high: float) -> float:
            draws.append((low, high))
            return high  # the longest wait the draw allows

        monkeypatch.setattr(engine_module.asyncio, "sleep", fake_sleep)
        monkeypatch.setattr(core_module.random, "uniform", fake_uniform)
        calls = 0

        async def always_stale() -> None:
            nonlocal calls
            calls += 1
            raise StaleSnapshot("rival")

        with pytest.raises(StaleSnapshot):
            await host.with_retry(always_stale)
        assert calls == 4
        assert draws == [(0.025, 0.05), (0.05, 0.1), (0.1, 0.2)]
        assert slept == [0.05, 0.1, 0.2]
        await storage.close()

    async def test_a_cancelled_close_retry_finishes_the_job(self, tmp_path) -> None:
        # A close cancelled mid-dispose records nothing as torn down:
        # the documented recovery — close again — must reclaim the pool.
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert (await storage.first_touch()).success is True
        host = storage._host
        pool = host.engine.sync_engine.pool
        assert isinstance(pool, QueuePool)
        assert pool.checkedin() >= 1
        parked = asyncio.Event()

        class _ParkedEngine:
            async def dispose(self) -> None:
                parked.set()
                await asyncio.sleep(60)

        real_engine = host.engine
        host._engine = cast("AsyncEngine", _ParkedEngine())
        closing = asyncio.ensure_future(storage.close())
        await parked.wait()
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
        host._engine = real_engine
        await storage.close()
        assert pool.checkedin() == 0


# ---------------------------------------------------------------------------
# Where an attempt runs
# ---------------------------------------------------------------------------


class TestWhereAnAttemptRuns:
    async def test_on_sqlite_an_attempt_runs_in_a_task_of_its_own_on_sessions_that_refuse(self, tmp_path) -> None:
        """Guards the declaration's two uses: a host that runs in its caller's task, or one whose sessions are plain."""
        host = EngineHost(url=_fresh_url(tmp_path))
        ran: list[asyncio.Task[object] | None] = []

        async def attempt() -> None:
            ran.append(asyncio.current_task())

        await host.with_retry(attempt)
        async with host.session_factory() as entered:
            kind = type(entered.sync_session)
        assert ran != [asyncio.current_task()]
        assert (kind, listeners(host.engine.sync_engine)) == (AttemptSession, 1)
        await host.close()

    async def test_off_sqlite_an_attempt_runs_in_its_callers_task_on_plain_sessions(
        self, tmp_path, monkeypatch
    ) -> None:
        """Guards every other engine: nothing of the cancellation rule reaches a dialect that is not SQLite."""
        # An unknown dialect is served on the generic floor under its own name.
        monkeypatch.setattr(core_module, "profile_for", lambda _name: profile_for("duckdb"))
        host = EngineHost(url=_fresh_url(tmp_path))
        ran: list[asyncio.Task[object] | None] = []

        async def attempt() -> None:
            ran.append(asyncio.current_task())

        await host.with_retry(attempt)
        async with host.session_factory() as entered:
            kind = type(entered.sync_session)
        assert ran == [asyncio.current_task()]
        assert (kind, listeners(host.engine.sync_engine)) == (Session, 0)
        await host.close()


def listeners(engine: Engine) -> int:
    """How many listeners *engine* has on the statements its connections send."""
    watched = "before_cursor_execute"
    return len(list(getattr(engine.dispatch, watched)))


# ---------------------------------------------------------------------------
# Pool exhaustion
# ---------------------------------------------------------------------------


class TestPoolExhaustion:
    async def test_pool_exhaustion_classifies_instead_of_raising(self, tmp_path) -> None:
        # sqlalchemy.exc.TimeoutError is not a DBAPIError: the verb must
        # still classify it, never leak it raw (the no-raw-raise criterion).
        arguments = {"pool_size": 1, "max_overflow": 0, "pool_timeout": 0.2}
        storage = DatabaseStorage(url=_fresh_url(tmp_path), engine_arguments=arguments)
        assert (await storage.first_touch()).success is True
        async with storage.engine.connect():  # hold the only pooled connection
            result = await storage.stat(path=Path("/"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unavailable
        assert result.errors[0].retryable is True
        await storage.close()


# ---------------------------------------------------------------------------
# A writer behind another writer's lock
# ---------------------------------------------------------------------------


class TestBusyWriter:
    async def test_a_write_behind_a_held_lock_gives_up_after_four_tries_and_changes_nothing(self, tmp_path) -> None:
        """Pins the busy budget the storage docstring states: five seconds a try, four tries, a retryable conflict."""
        assert "PRAGMA busy_timeout = 5000" in SQLITE.session_settings
        url = _fresh_url(tmp_path)
        storage = DatabaseStorage(url=url)
        assert storage._host._retry_attempts == 4
        assert (await storage.first_touch()).success is True
        begins: list[str] = []

        @event.listens_for(storage.engine.sync_engine, "checkout")
        def impatient(dbapi_connection, record, proxy) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA busy_timeout = 0")
            cursor.close()

        @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
        def begun(conn, cursor, statement, parameters, context, executemany) -> None:
            if statement.startswith("BEGIN IMMEDIATE"):
                begins.append(statement)

        rival = sqlite3.connect(url.removeprefix("sqlite+aiosqlite:///"), isolation_level=None)
        rival.execute("BEGIN IMMEDIATE")
        refused = await storage.write(entries=[Entry(path=Path("/late.txt"), content="x")])
        assert begins == ["BEGIN IMMEDIATE"] * 4
        assert [(error.kind, error.retryable) for error in refused.errors] == [(ErrorKind.conflict, True)]
        rival.execute("COMMIT")
        rival.close()
        assert (await storage.stat(path=Path("/late.txt"))).success is False
        assert (await storage.write(entries=[Entry(path=Path("/late.txt"), content="x")])).success is True
        await storage.close()


async def _stamps(storage: DatabaseStorage) -> list[tuple[str, int]]:
    """Every row of the stamps table once *storage* has made its first touch."""
    assert (await storage.first_touch()).success is True
    revisions = storage._host.tables.principal_revisions
    async with storage._host.session_factory() as session:
        found = await session.execute(select(revisions.c.principal_id, revisions.c.revision))
        return [(row.principal_id, row.revision) for row in found]


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
async def test_provisioning_seeds_the_everyone_stamp(env_var: str | None, tmp_path) -> None:
    """A fresh store holds the everyone stamp at zero: the row a mint's last statement locks must exist to be locked.

    Guards the seed in ``_provision``: without it the first mint on a
    fresh store finds no row to hold and is refused.
    """
    if env_var is None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        assert await _stamps(storage) == [(EVERYONE_NAME, 0)]
        await storage.close()
        return
    async with server_storage(env_var) as served:
        assert await _stamps(served) == [(EVERYONE_NAME, 0)]


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_engine_arguments_reach_a_server_engine(env_var: str) -> None:
    """A pool class and a ``do_connect`` hook, the uses the arguments are for behind a pooler, serve a write and a read.

    Guards arguments merged but never run on a server: with no pool every
    call opens its own connection, and the hook sees each one.
    """
    connected: list[object] = []
    async with server_storage(env_var, engine_arguments={"poolclass": NullPool}) as served:
        event.listen(served.engine.sync_engine, "do_connect", lambda *connect: connected.append(connect))
        assert isinstance(served.engine.sync_engine.pool, NullPool)
        assert (await served.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        assert (await served.read(path=Path("/a.txt"))).one().content == "a"
        opened = len(connected)
        assert (await served.stat(path=Path("/a.txt"))).success is True
    assert opened >= 2
    assert len(connected) == opened + 1
