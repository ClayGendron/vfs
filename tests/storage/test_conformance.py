"""Conformance-suite instantiations — one subclass per backend.

The contract itself lives in ``tests.support.storage_contract.StorageContract``;
this file only wires backends in. The memory leg is ``InMemoryStorage``
— ``DatabaseStorage`` over in-memory SQLite — so it runs the same
families as the sqlite-file leg, trash arc included; capability gating
skips only what a backend leaves undeclared.

Every leg carries the hashing embedder — no key, no download — so the
rebuild embed step runs on every engine. Real-server legs activate when
their ``VFS_TEST_<ENGINE>_URL`` variable is set and skip otherwise, so a
plain run never needs Docker. Servers come from
``docker/compose.test.yml`` (same file CI uses); each test gets a clean
slate in a schema of its own (``tests.support.server_schemas``) —
created before the backend's first touch, dropped at teardown — because
the server outlives the test where sqlite's tmp file does not. Schemas
make the legs reentrant: concurrent runs against one engine never tear
each other down, and a crashed run's leftover ``vfs_t_*`` schemas are
residue on an ephemeral-data stack, cleared by ``compose down``.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import shutil
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy import event, func, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateIndex

from tests.ranking.corpora import vfs_native
from tests.ranking.driver import load_corpus
from tests.ranking.pins import EXACT_VECTOR_SCAN, assert_top10_pin
from tests.support.commit_worlds import attempts, row_at
from tests.support.cursor_contract import CursorContract
from tests.support.database_helpers import purge
from tests.support.derived_contract import DerivedContract
from tests.support.grants_contract import GrantsContract
from tests.support.history_contract import HistoryContract
from tests.support.integrity_contract import IntegrityContract
from tests.support.lexical_fidelity import assert_lexical_fidelity, assert_two_round_fidelity
from tests.support.mode_contract import ModeContract
from tests.support.partial_callers import BOB, SYSTEM
from tests.support.plan_store import PlanBackend
from tests.support.replay_contract import ReplayContract
from tests.support.server_schemas import DRIVER_LEGS, server_storage
from tests.support.statements import is_statistics_statement, recorded
from tests.support.storage_contract import StorageContract
from tests.support.tool_entries_contract import ToolEntriesContract
from tests.support.vid_contract import VidContract
from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Edge, Entry
from vfs.models.rows import LIVE_CHILDREN_INDEX, LIVE_NAME_INDEX
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database.bulk import bulk_insert, bulk_insert_mode
from vfs.storage.backends.database.dialects import PGVECTOR_ITERATIVE_SCAN
from vfs.storage.backends.database.embed import unit_vector
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.backends.database.segments import path_segments
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator, AsyncIterator
    from contextlib import AbstractAsyncContextManager

    from sqlalchemy import Connection, Table

    from vfs.models import Change
    from vfs.results import Rows


@pytest.mark.slow
class TestMemoryConformance(
    StorageContract,
    GrantsContract,
    CursorContract,
    VidContract,
    IntegrityContract,
    DerivedContract,
    ModeContract,
    ReplayContract,
    HistoryContract,
    ToolEntriesContract,
):
    """The contract on the in-memory backend, in the slow tier.

    It is the same ``DatabaseStorage`` over ``sqlite+aiosqlite:///:memory:``
    with a static pool, and every question here is asked of the file-backed
    class too; the default run proves the contract once and CI proves the
    pool shape.
    """

    engine_proven_by = "TestSqliteConformance"
    stores_nul_and_overwide_text = True

    @pytest.fixture
    async def storage(self) -> AsyncIterator[InMemoryStorage]:
        storage = InMemoryStorage()
        yield storage
        await storage.close()


@pytest.fixture(scope="session")
def sqlite_template(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    """A provisioned sqlite file, built once per worker and copied under every file-backed storage.

    The contract proves the verbs, not provisioning; `test_engine.py`
    proves first touch from nothing. Copying costs 0.2 ms where the schema
    build cost 94 statements per test.
    """
    path = tmp_path_factory.mktemp("template") / "vfs.sqlite"

    async def build() -> None:
        storage = SQLiteStorage(path=path, embedder=HashEmbeddingProvider())
        assert (await storage.first_touch()).success, "the template must provision cleanly"
        await storage.close()

    asyncio.run(build())
    return path


class TestSqliteConformance(
    StorageContract,
    GrantsContract,
    CursorContract,
    VidContract,
    IntegrityContract,
    DerivedContract,
    ModeContract,
    ReplayContract,
    HistoryContract,
    ToolEntriesContract,
):
    plan_backend = PlanBackend("sqlite")
    stores_nul_and_overwide_text = True

    @pytest.fixture
    async def storage(self, tmp_path: pathlib.Path, sqlite_template: pathlib.Path) -> AsyncIterator[DatabaseStorage]:
        db = tmp_path / "vfs.sqlite"
        shutil.copy(sqlite_template, db)
        storage = SQLiteStorage(path=db, embedder=HashEmbeddingProvider())
        yield storage
        await storage.close()


def _server_storage(env_var: str) -> AbstractAsyncContextManager[DatabaseStorage]:
    """A backend on *env_var*'s server, in a schema of its own, configured for this file."""
    return server_storage(env_var, embedder=HashEmbeddingProvider())


class TestStatisticsStatements:
    """The planner-statistics step is SQLite's alone: Postgres maintains its own."""

    @pytest.mark.parametrize(
        "leg",
        [
            pytest.param("sqlite", id="sqlite"),
            pytest.param("VFS_TEST_POSTGRES_URL", id="postgres", marks=pytest.mark.postgres),
        ],
    )
    async def test_a_write_issues_only_its_profiles_statistics_statements(
        self, leg: str, tmp_path: pathlib.Path, sqlite_template: pathlib.Path
    ) -> None:
        """Guards: a statistics statement reaching a server engine, whose profile declares no listing."""
        if leg == "sqlite":
            db = tmp_path / "vfs.sqlite"
            shutil.copy(sqlite_template, db)
            storage_cm = _closing(SQLiteStorage(path=db, embedder=HashEmbeddingProvider()))
        else:
            storage_cm = _server_storage(leg)
        async with storage_cm as storage:
            assert (await storage.first_touch()).success is True
            traced: list[tuple[str, str]] = []
            sync = storage._host.engine.sync_engine

            @event.listens_for(sync, "before_cursor_execute")
            def record(conn, cursor, statement, parameters, context, executemany) -> None:
                traced.append(("statement", statement))

            @event.listens_for(sync, "begin")
            def begun(conn) -> None:
                traced.append(("begin", ""))

            @event.listens_for(sync, "commit")
            def committed(conn) -> None:
                traced.append(("commit", ""))

            assert (await storage.write(entries=[Entry(path=Path("/one.txt"), content="x")])).success is True
            # The write's own statements: a crossing's pass runs after it returns and is pinned elsewhere.
            statistics = [
                index
                for index, (kind, sql) in enumerate(traced)
                if kind == "statement" and is_statistics_statement(sql)
            ]
            await storage._host.settle_statistics()
            if leg != "sqlite":
                assert statistics == []
                return
            assert len(statistics) >= 3
            begin = next(index for index, (kind, _sql) in enumerate(traced) if kind == "begin")
            commit = next(index for index, (kind, _sql) in enumerate(traced) if kind == "commit")
            assert all(begin < index < commit for index in statistics), traced


@asynccontextmanager
async def _closing(storage: DatabaseStorage) -> AsyncGenerator[DatabaseStorage]:
    try:
        yield storage
    finally:
        await storage.close()


# Every contract the Postgres legs compose: both driver legs take their bases from here, so neither can drift.
POSTGRES_CONTRACTS = (
    StorageContract,
    GrantsContract,
    CursorContract,
    VidContract,
    IntegrityContract,
    DerivedContract,
    ModeContract,
    ReplayContract,
    HistoryContract,
    ToolEntriesContract,
)


@pytest.mark.postgres
class TestPostgresConformance(*POSTGRES_CONTRACTS):
    plan_backend = PlanBackend("postgres", "VFS_TEST_POSTGRES_URL")

    @pytest.fixture
    async def storage(self) -> AsyncIterator[DatabaseStorage]:
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            yield storage


@pytest.mark.postgres_psycopg
class TestPostgresPsycopgConformance(*POSTGRES_CONTRACTS):
    """The Postgres contract on psycopg 3, the second async driver of the same server.

    The engine-proof batteries and the plan pins judge the server's plans,
    which no driver changes, so the asyncpg leg proves them once.
    """

    engine_proven_by = "TestPostgresConformance"

    @pytest.fixture
    async def storage(self) -> AsyncIterator[DatabaseStorage]:
        async with _server_storage("VFS_TEST_POSTGRES_PSYCOPG_URL") as storage:
            yield storage


def test_the_psycopg_leg_runs_every_contract_the_asyncpg_leg_runs() -> None:
    """Guards a contract added to one Postgres driver leg and never run on the other."""
    assert TestPostgresPsycopgConformance.__bases__ == TestPostgresConformance.__bases__ == POSTGRES_CONTRACTS


@pytest.mark.postgres
class TestPostgresBulkInsertTransaction:
    """COPY rides the session's transaction — never asyncpg's autocommit.

    The adapter opens its driver transaction on the first statement, so
    a raw COPY issued first would land outside the rollback; the helper
    issues a statement before it. A duplicate under a savepoint surfaces
    as ``IntegrityError`` and leaves the outer transaction usable.
    """

    async def test_a_first_statement_bulk_insert_rolls_back(self) -> None:
        await _a_first_statement_bulk_insert_rolls_back("VFS_TEST_POSTGRES_URL")

    async def test_a_duplicate_under_a_savepoint_leaves_the_transaction_usable(self) -> None:
        await _a_duplicate_under_a_savepoint_leaves_the_transaction_usable("VFS_TEST_POSTGRES_URL")


@pytest.mark.postgres_psycopg
class TestPostgresPsycopgBulkInsertTransaction:
    """Core's executemany on psycopg 3 rides the session's transaction as asyncpg's COPY does."""

    async def test_a_first_statement_bulk_insert_rolls_back(self) -> None:
        await _a_first_statement_bulk_insert_rolls_back("VFS_TEST_POSTGRES_PSYCOPG_URL")

    async def test_a_duplicate_under_a_savepoint_leaves_the_transaction_usable(self) -> None:
        await _a_duplicate_under_a_savepoint_leaves_the_transaction_usable("VFS_TEST_POSTGRES_PSYCOPG_URL")


def _posting_rows(count: int) -> list[dict[str, object]]:
    return [
        {
            "epoch": 1,
            "term": f"t{i:04d}",
            "block_no": 0,
            "doc_count": 1,
            "doc_ids": b"\x01",
            "tfs": b"\x01",
            "dls": b"\x02",
        }
        for i in range(count)
    ]


async def _a_first_statement_bulk_insert_rolls_back(env_var: str) -> None:
    async with _server_storage(env_var) as storage:
        await storage.mkdir(path=Path("/warm"))
        postings = storage._host.tables.lex_postings
        async with storage._host.session_factory() as session:
            await bulk_insert(session, postings, _posting_rows(3))
            await session.rollback()
        async with storage._host.session_factory() as session:
            count = await session.scalar(select(func.count()).select_from(postings))
        assert count == 0


async def _a_duplicate_under_a_savepoint_leaves_the_transaction_usable(env_var: str) -> None:
    async with _server_storage(env_var) as storage:
        await storage.mkdir(path=Path("/warm"))
        postings = storage._host.tables.lex_postings
        async with storage._host.session_factory() as session, session.begin():
            await bulk_insert(session, postings, _posting_rows(2))
            with pytest.raises(IntegrityError):
                async with session.begin_nested():
                    await bulk_insert(session, postings, _posting_rows(1))
            await bulk_insert(session, postings, _posting_rows(3)[2:])
        async with storage._host.session_factory() as session:
            count = await session.scalar(select(func.count()).select_from(postings))
        assert count == 3


def _ten_thousand_files() -> list[Entry]:
    return [Entry(path=Path(f"/lake/d{i // 500:02}/r{i:05}.json"), content=f'{{"row": {i}}}') for i in range(10_000)]


@pytest.mark.slow
@pytest.mark.postgres_psycopg
async def test_a_ten_thousand_file_write_on_psycopg_lands_through_core() -> None:
    """Guards a psycopg mount that refuses its writes, or lands them without counted insert pages."""
    async with _server_storage("VFS_TEST_POSTGRES_PSYCOPG_URL") as storage:
        tables = storage._host.tables
        inserts = _inserts(storage, (tables.entry, tables.content))
        files = _ten_thousand_files()
        result = await storage.write(entries=files, parents=True)
        assert result.success is True
        assert {entry.path for entry in files} <= {o.path for o in result.rows}
        assert _taken_mode(storage) == "core"
        assert inserts.pages[tables.entry.name] >= 2
        assert inserts.pages[tables.content.name] >= 1
        assert 0 < inserts.widest <= storage._host.parameter_budget


@pytest.mark.slow
@pytest.mark.postgres
async def test_a_ten_thousand_file_write_on_asyncpg_copies_its_content(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards a COPY that outgrows the parameter budget, or content that leaves COPY for Core on asyncpg."""
    async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
        tables = storage._host.tables
        async with storage._host.engine.connect() as connection:
            driver = (await connection.get_raw_connection()).driver_connection
        assert driver is not None
        driver_class = type(driver)
        copies: list[tuple[str, int, int]] = []
        original = driver_class.copy_records_to_table

        async def recording(self: Any, table_name: str, *, records: Any, columns: Any, **options: Any) -> Any:
            records = list(records)
            copies.append((table_name, len(records), len(columns)))
            return await original(self, table_name, records=records, columns=columns, **options)

        monkeypatch.setattr(driver_class, "copy_records_to_table", recording)
        inserts = _inserts(storage, (tables.entry, tables.content))
        result = await storage.write(entries=_ten_thousand_files(), parents=True)
        assert result.success is True
        assert _taken_mode(storage) == "copy"
        assert inserts.pages[tables.content.name] == 0
        assert any(name == tables.content.name for name, _records, _columns in copies)
        budget = storage._host.parameter_budget
        assert 0 < inserts.widest <= budget
        assert all(records <= budget // columns for _name, records, columns in copies), copies
        assert sum(1 for name, _records, _columns in copies if name == tables.segments.name) >= 2


def _taken_mode(storage: DatabaseStorage) -> str:
    return bulk_insert_mode(storage._host.profile, storage._host.engine.sync_engine.dialect)


@dataclass
class _Inserts:
    """The ``INSERT`` statements a storage's engine sent into each table, and the most binds one execution carried."""

    pages: dict[str, int]
    widest: int = 0


def _inserts(storage: DatabaseStorage, tables: tuple[Table, ...]) -> _Inserts:
    """A record, filled as the storage's engine sends them, of the ``INSERT`` statements into each of *tables*."""
    inserts = _Inserts(dict.fromkeys((table.name for table in tables), 0))

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def count(_conn: Any, _cursor: Any, statement: str, parameters: Any, _context: Any, executemany: bool) -> None:
        for table in tables:
            if statement.startswith(f"INSERT INTO {table.fullname} "):
                inserts.pages[table.name] += 1
                nested = (
                    executemany
                    and isinstance(parameters, (list, tuple))
                    and bool(parameters)
                    and isinstance(parameters[0], (list, tuple, dict))
                )
                binds = max(len(row) for row in parameters) if nested else len(parameters or ())
                inserts.widest = max(inserts.widest, binds)

    return inserts


async def _one_increment_race(storage: DatabaseStorage) -> Rows[Change]:
    """Stage a rival one increment ahead inside the guard's window.

    The rival lands through the write path's declared seam — after the
    snapshot read and staging, before any mutation statement — and the
    victim is the real public verb, so retry and classification run
    live; nothing is mirrored. Post-image inference cannot see this
    rival: the row lands on exactly the version the victim staged, so
    only statement-native attribution can fail the batch. The handler
    uninstalls itself so the rival's own write (and any retry of the
    victim) passes the seam untouched.
    """
    target = Path("/race.txt")
    assert (await storage.write(entries=[Entry(path=target, content="base")])).success

    async def rival() -> None:
        seams.clear("write:before-apply")
        assert (await storage.write(entries=[Entry(path=target, content="rival")])).success

    with seams.installed("write:before-apply", rival):
        return await storage.write(entries=[Entry(path=target, content="mine")])


@pytest.mark.postgres
class TestPostgresRivalRedrive:
    async def test_one_increment_rival_redrives_to_success(self) -> None:
        """The rival's commit makes the guarded update miss, and the method redrives.

        The staged race resolves to a clean success: the whole method
        restarts from the latest commit and lands on top of the rival's
        version, never a torn row.
        """
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            result = await _one_increment_race(storage)
            assert result.success is True
            read = await storage.read(path=Path("/race.txt"), columns=frozenset({"content", "version"}))
            after = read.rows[0]
            assert after.content == "mine"
            assert after.version == 3


# Eight callers in the default tier; thirty-two, the depth the outcome is stated at, in the slow one.
_BURSTS = [8, pytest.param(32, marks=pytest.mark.slow)]


class ConcurrentFileWrites:
    """Calls started together that create beneath one directory: each served on its first attempt, on every engine.

    A subclass gives a storage whose pool holds one connection per
    caller, so no call waits for a checkout. The attempt count is every
    gate the calls ran, one per attempt.
    """

    def burst_storage(self, callers: int) -> AbstractAsyncContextManager[DatabaseStorage]:
        raise NotImplementedError

    @pytest.mark.parametrize("callers", _BURSTS)
    async def test_creates_in_one_directory_are_served_with_no_retry(self, callers: int, monkeypatch) -> None:
        """Guards: a create that loses its parent's version bump to a sibling's and restarts, or is refused."""
        async with self.burst_storage(callers) as storage:
            assert (await storage.mkdir(path=Path("/d"))).success is True
            before = await _version(storage, "/d")
            gates = attempts(monkeypatch, storage)
            results = await _burst(storage, [f"/d/n{i}.md" for i in range(callers)], parents=False)
            assert [result.errors for result in results] == [[]] * callers
            assert len(gates) == callers
            assert await _version(storage, "/d") == before + callers

    @pytest.mark.parametrize("callers", _BURSTS)
    async def test_creates_under_one_new_parent_are_served_with_no_retry(self, callers: int, monkeypatch) -> None:
        """Guards: a create that loses the shared new parent's insert to a sibling's and restarts, or is refused."""
        async with self.burst_storage(callers) as storage:
            gates = attempts(monkeypatch, storage)
            results = await _burst(storage, [f"/p/s{i}/n.md" for i in range(callers)], parents=True)
            assert [result.errors for result in results] == [[]] * callers
            assert len(gates) == callers
            # Its creation's 1, then one bump from each create that adopted it.
            assert await _version(storage, "/p") == callers

    @pytest.mark.parametrize("callers", _BURSTS)
    async def test_new_sibling_directories_are_served_with_no_retry(self, callers: int, monkeypatch) -> None:
        """Guards: a create of a new directory that loses the existing parent's bump to a sibling's."""
        async with self.burst_storage(callers) as storage:
            assert (await storage.mkdir(path=Path("/r"))).success is True
            before = await _version(storage, "/r")
            gates = attempts(monkeypatch, storage)
            results = await _burst(storage, [f"/r/s{i}/n.md" for i in range(callers)], parents=True)
            assert [result.errors for result in results] == [[]] * callers
            assert len(gates) == callers
            assert await _version(storage, "/r") == before + callers


async def _burst(storage: DatabaseStorage, paths: list[str], *, parents: bool) -> list[Rows[Change]]:
    """One write per path, all started together."""
    calls = (storage.write(entries=[Entry(path=Path(path), content=path)], parents=parents) for path in paths)
    return list(await asyncio.gather(*calls))


async def _version(storage: DatabaseStorage, path: str) -> int:
    row = await row_at(storage, path)
    assert row is not None and row["deleted_at"] is None, path
    return int(row["version"])


def _pool_of(callers: int) -> dict[str, Any]:
    return {"pool_size": callers, "max_overflow": 0}


class TestSqliteConcurrentFileWrites(ConcurrentFileWrites):
    """The single writer serves the burst in turn: the answers every engine must give."""

    @pytest.fixture(autouse=True)
    def _template(self, tmp_path: pathlib.Path, sqlite_template: pathlib.Path) -> None:
        self.db = tmp_path / "vfs.sqlite"
        shutil.copy(sqlite_template, self.db)

    def burst_storage(self, callers: int) -> AbstractAsyncContextManager[DatabaseStorage]:
        return _closing(SQLiteStorage(path=self.db, engine_arguments=_pool_of(callers)))


@pytest.mark.postgres
class TestPostgresConcurrentFileWrites(ConcurrentFileWrites):
    """Writers that share a parent queue on its row for the length of a commit instead of failing serialization."""

    def burst_storage(self, callers: int) -> AbstractAsyncContextManager[DatabaseStorage]:
        return server_storage("VFS_TEST_POSTGRES_URL", engine_arguments=_pool_of(callers))

    async def test_a_grant_still_runs_at_repeatable_read(self) -> None:
        """Guards: a grant moved to the file writes' level, whose fences are argued against one snapshot."""
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            assert (await storage.mkdir(path=Path("/g"))).success is True
            stamped: list[object] = []
            sync = storage._host.engine.sync_engine

            def record(conn: Connection, cursor, statement, parameters, context, executemany) -> None:
                stamped.append(conn.get_execution_options().get("isolation_level"))

            event.listen(sync, "before_cursor_execute", record)
            try:
                assert (await storage.grant(path=Path("/g"), principal="bob", level="read")).success is True
                granted = set(stamped)
                stamped.clear()
                assert (await storage.write(entries=[Entry(path=Path("/g/f.txt"), content="x")])).success is True
                written = set(stamped)
            finally:
                event.remove(sync, "before_cursor_execute", record)
            assert (granted, written) == ({"REPEATABLE READ"}, {"READ COMMITTED"})


async def _purge_leaves_no_row_beside_a_mid_purge_rival(env_var: str) -> None:
    """A rival write landing inside the purge window leaves no row in the destroyed set's place.

    Writes are not serialized with topology, so a rival can commit
    between the purge's id collection and its deletes. Beneath a deleted
    directory the write is refused, and the purge leaves nothing behind.
    """
    async with _server_storage(env_var) as storage:
        assert (await storage.mkdir(path=Path("/d"))).success
        assert (await storage.write(entries=[Entry(path=Path("/d/base.txt"), content="x")])).success
        assert (await storage.delete(path=Path("/d"))).success is True
        rival_results: list[Rows[Change]] = []

        async def rival() -> None:
            seams.clear("purge:post-collect")
            rival_results.append(await storage.write(entries=[Entry(path=Path("/d/fresh.txt"), content="rival")]))

        with seams.installed("purge:post-collect", rival):
            victim = await storage.destroy(path=Path("/.vfs/trash/d"))
        assert victim.success is True, victim.errors
        assert rival_results and rival_results[0].success is False
        assert (await storage.stat(path=Path("/d/fresh.txt"))).success is False
        assert (await storage.stat(path=Path("/d"))).success is False
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            subtree = (entry.c.path == "/d") | entry.c.path.like("/d/%")
            leftovers = (await session.execute(select(entry.c.path).where(subtree))).scalars().all()
        assert leftovers == []


async def _serialization_point_blocks_a_rival_topology_verb(env_var: str) -> None:
    """A rival topology verb launched mid-window waits out the point.

    The rival move is spawned — never awaited — inside the delete's
    post-snapshot window, and the window stays open until the move waits
    on a lock or ends. With the point it waits, runs only after the victim
    commits, and finds its source already trashed. Without the point it
    commits mid-window, and the delete misses its own target.
    """
    async with _server_storage(env_var) as storage:
        assert (await storage.write(entries=[Entry(path=Path("/x.txt"), content="x")])).success
        tasks: list[asyncio.Task[Rows[Change]]] = []

        async def rival() -> None:
            seams.clear("delete:post-snapshot")
            backends: list[int] = []

            def writer_reached(conn: Connection, options: dict[str, object]) -> None:
                driver = conn.connection.driver_connection
                if options.get("vfs_writer") and driver is not None:
                    backends.append(driver.get_server_pid())

            event.listen(storage._host.engine.sync_engine, "set_connection_execution_options", writer_reached)
            move = storage.move(operations=[ResolvedPair(src=Path("/x.txt"), dest=Path("/y.txt"))])
            tasks.append(asyncio.ensure_future(move))
            await _waits_on_a_lock_or_ends(storage, backends, tasks[0])

        with seams.installed("delete:post-snapshot", rival):
            victim = await storage.delete(path=Path("/x.txt"))
        rival_result = await tasks[0]
        assert victim.success is True, victim.errors
        assert rival_result.success is False
        assert rival_result.errors[0].kind == ErrorKind.not_found
        assert (await storage.stat(path=Path("/y.txt"))).success is False


async def _a_first_home_write_waits_for_no_other(env_var: str) -> None:
    """One caller's first write into its home ends while another's is still open.

    Each make of a home raises the version of the one row at ``/home``,
    so a make inside the write's own transaction would hold that row, and
    every other caller's first write, for as long as the write's bodies take.
    """
    ann, bob, zed = (Authority.of(Principal(name)) for name in ("ann", "bob", "zed"))
    async with _server_storage(env_var) as storage:
        storage.keep_homes()
        # /home is made and sealed here, so what is left to make below is a home alone.
        assert (await storage.write(entries=[Entry(path=Path("/home/zed/z.txt"), content="z")], authority=zed)).success
        backends: list[int] = []
        tasks: list[asyncio.Task[Rows[Change]]] = []
        ended: list[bool] = []
        crossed: list[str] = []

        def writer_reached(conn: Connection, options: dict[str, object]) -> None:
            driver = conn.connection.driver_connection
            if options.get("vfs_writer") and driver is not None:
                backends[:] = [driver.get_server_pid()]

        async def rival() -> None:
            crossed.append("home" if not crossed else "file")
            if crossed == ["home"]:
                return
            seams.clear("write:before-apply")
            event.listen(storage._host.engine.sync_engine, "set_connection_execution_options", writer_reached)
            first = storage.write(entries=[Entry(path=Path("/home/ann/a.txt"), content="a")], authority=ann)
            tasks.append(asyncio.ensure_future(first))
            await _waits_on_a_lock_or_ends(storage, backends, tasks[0])
            ended.append(tasks[0].done())

        with seams.installed("write:before-apply", rival):
            batch = await storage.write(entries=[Entry(path=Path("/home/bob/b.txt"), content="b")], authority=bob)
        small = await tasks[0]
        assert batch.success is True and small.success is True, (batch.errors, small.errors)
        assert crossed == ["home", "file"] and ended == [True], "the one waited for the other's transaction to end"


_WAITING = text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid")
"""What the backend with ``:pid`` waits on; ``Lock`` while it queues behind another transaction's lock."""


async def _waits_on_a_lock_or_ends(
    storage: DatabaseStorage, backends: list[int], task: asyncio.Task[Rows[Change]]
) -> None:
    """Return once *task* has ended or the server backend it writes on waits for a lock, whichever comes first."""
    async with storage._host.engine.connect() as probe:
        await probe.execution_options(isolation_level="AUTOCOMMIT")
        while not task.done():
            if backends and (await probe.execute(_WAITING, {"pid": backends[0]})).scalar() == "Lock":
                return
            await asyncio.sleep(0)


@pytest.mark.postgres
class TestPostgresTopologyRivals:
    async def test_a_purge_leaves_no_row_beside_a_mid_purge_rival_write(self) -> None:
        await _purge_leaves_no_row_beside_a_mid_purge_rival("VFS_TEST_POSTGRES_URL")

    async def test_the_serialization_point_blocks_a_rival_topology_verb(self) -> None:
        await _serialization_point_blocks_a_rival_topology_verb("VFS_TEST_POSTGRES_URL")

    async def test_a_first_home_write_waits_for_no_other(self) -> None:
        await _a_first_home_write_waits_for_no_other("VFS_TEST_POSTGRES_URL")


async def _segment_postings_mirror(storage: DatabaseStorage) -> None:
    """Postings == recomputed segments of every stored path, every kind."""
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        entries = (await session.execute(select(tables.entry.c.entry_id, tables.entry.c.path))).all()
        postings = (await session.execute(select(tables.segments.c.segment, tables.segments.c.entry_id))).all()
    truth = {(segment, entry_id) for entry_id, path in entries for segment in path_segments(path)}
    assert {(row.segment, row.entry_id) for row in postings} == truth


async def _segment_cascades_hold_the_mirror(env_var: str) -> None:
    """The segment cascade statements on a real engine, verb by verb.

    The rename fast-path UPDATE, the per-segment delete+insert general
    path, the purge delete, and the trash-chain mint all run under the
    engine's own dialect arms; the mirror is re-derived after every verb,
    and a final rebuild must find zero drift.
    """
    async with _server_storage(env_var) as storage:
        entries = [
            Entry(path=Path("/a/x/a/f.txt"), content="recurring name"),
            Entry(path=Path("/a/x/g.txt"), content="plain"),
            Entry(path=Path("/a/y/h.txt"), content="sibling"),
            Entry(path=Path("/a2/z/i.txt"), content="second tree"),
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        await _segment_postings_mirror(storage)
        # Batch shapes throughout: width is a pinned dimension of the
        # maintenance statements, not a single-target convention.
        moves = [ResolvedPair(src=Path("/a"), dest=Path("/b")), ResolvedPair(src=Path("/a2"), dest=Path("/b2"))]
        assert (await storage.move(operations=moves)).success is True
        await _segment_postings_mirror(storage)
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/b/x"), dest=Path("/c"))])).success is True
        await _segment_postings_mirror(storage)
        targets = [Path("/b"), Path("/b2")]
        assert (await storage.delete(paths=targets)).success is True
        await _segment_postings_mirror(storage)
        assert (await storage.restore(paths=targets)).success is True
        await _segment_postings_mirror(storage)
        assert (await purge(storage, "/c")).success is True
        await _segment_postings_mirror(storage)
        rebuilt = await storage.rebuild()
        assert rebuilt.success is True
        assert rebuilt.errors == []


@pytest.mark.postgres
class TestPostgresSegmentCascades:
    async def test_cascades_hold_the_mirror(self) -> None:
        await _segment_cascades_hold_the_mirror("VFS_TEST_POSTGRES_URL")


async def _encoded_kind_index_serves_the_overlay(env_var: str) -> None:
    """The composite (encoded, kind) index on a real engine, both flag states.

    Grep must find fresh writes through the scan-tier overlay (encoded=0
    rows seek through the composite) and the same rows post-rebuild
    (encoded flipped); reflection pins the index shape the engine built.
    """
    async with _server_storage(env_var) as storage:
        entries = [Entry(path=Path(f"/src/f{i}.txt"), content=f"needle_{i} haystack") for i in range(3)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        fresh = await storage.grep(pattern="haystack")
        assert sum(len(o.lines or ()) for o in fresh.rows) == 3
        assert (await storage.rebuild()).success is True
        encoded = await storage.grep(pattern="haystack")
        assert sum(len(o.lines or ()) for o in encoded.rows) == 3
        # Reflection runs inside the schema's lifetime, before teardown drops it.
        table = storage._host.tables.entry
        engine = create_async_engine(os.environ[env_var])
        try:
            async with engine.connect() as conn:
                indexes = await conn.run_sync(lambda sync: inspect(sync).get_indexes(table.name, schema=table.schema))
        finally:
            await engine.dispose()
        by_name = {str(index["name"]).lower(): index for index in indexes}
        columns = by_name["ix_vfs_entries_encoded_kind"]["column_names"]
        assert [c.lower() for c in columns if c is not None] == ["encoded", "kind"]
        assert "ix_vfs_entries_encoded" not in by_name


@pytest.mark.postgres
class TestPostgresEncodedKindIndex:
    async def test_index_serves_the_overlay(self) -> None:
        await _encoded_kind_index_serves_the_overlay("VFS_TEST_POSTGRES_URL")


async def _a_directory_is_never_awaiting_the_index(storage: DatabaseStorage) -> None:
    """A directory row holds ``encoded`` true through mkdir, copy, delete and restore on this engine.

    The flag means nothing of the row awaits the gram index, which is
    true of every directory; the delete's ``CASE`` keeps it so on an
    engine with no boolean value expression.
    """
    entry = storage._host.tables.entry

    async def encoded(path: str) -> bool:
        async with storage._host.session_factory() as session:
            return (await session.execute(select(entry.c.encoded).where(entry.c.path == path))).scalar_one()

    assert (await storage.mkdir(path=Path("/d"))).success is True
    assert await encoded("/d") is True
    assert (await storage.copy(operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))])).success is True
    assert await encoded("/e") is True
    assert (await storage.delete(path=Path("/d"))).success is True
    assert await encoded("/d") is True
    assert (await storage.restore(path=Path("/d"))).success is True
    assert await encoded("/d") is True


async def test_a_directory_is_never_awaiting_the_index_on_sqlite(
    tmp_path: pathlib.Path, sqlite_template: pathlib.Path
) -> None:
    db = tmp_path / "vfs.sqlite"
    shutil.copy(sqlite_template, db)
    async with _closing(SQLiteStorage(path=db, embedder=HashEmbeddingProvider())) as storage:
        await _a_directory_is_never_awaiting_the_index(storage)


@pytest.mark.postgres
async def test_a_directory_is_never_awaiting_the_index_on_postgres() -> None:
    async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await _a_directory_is_never_awaiting_the_index(storage)


async def _lexical_fidelity(env_var: str) -> None:
    """The lexical build lands and the stored BM25 weights rank as pure BM25 does."""
    async with _server_storage(env_var) as storage:
        await assert_lexical_fidelity(storage)


@pytest.mark.postgres
class TestPostgresLexicalFidelity:
    async def test_stored_weights_rank_as_pure_bm25(self) -> None:
        await _lexical_fidelity("VFS_TEST_POSTGRES_URL")


async def _ranking_pin(env_var: str, *, analyzed: bool = False) -> None:
    """The golden corpus ranks to the same ordered top-10 on this engine as on sqlite.

    The storage answers the vector leg by an exact scan: the pin holds
    fusion and order, and the HNSW index's recall has a test of its own.
    """
    async with server_storage(env_var, embedder=HashEmbeddingProvider(), engine_arguments=EXACT_VECTOR_SCAN) as storage:
        await assert_top10_pin(storage, analyzed=analyzed)


@pytest.mark.postgres
class TestPostgresRankingPin:
    async def test_ordered_top10_matches_the_pin(self) -> None:
        await _ranking_pin("VFS_TEST_POSTGRES_URL")

    async def test_ordered_top10_matches_the_pin_with_statistics(self) -> None:
        """Guards: the pin holds once the store is analyzed, the state autovacuum reaches on its own timer."""
        await _ranking_pin("VFS_TEST_POSTGRES_URL", analyzed=True)


HNSW_RECALL_FLOOR: Final = 340
"""Of the golden queries' 400 exact top-10 chunks, how many the HNSW index must also return."""

HNSW_INDEX: Final = "ix_vfs_chunks_embedding"

INDEX_SCANS_OFF: Final = ("SET LOCAL enable_indexscan = off",)


async def _hnsw_recall(env_var: str) -> int:
    """How many of each golden query's exact ten nearest chunks the HNSW index returns, summed.

    The index path is forced and proved by the plan; the exact path is a
    scan with index scans off, proved by its plan too. Both read the
    product's own query vector. The index side orders by distance alone:
    before Postgres 17 the planner walks an ordering index only when the
    index answers every sort key, so a second key keeps it off the index.
    """
    async with _server_storage(env_var) as storage:
        loaded = await load_corpus(storage, vfs_native())
        by_distance = (
            f"SELECT id FROM {storage._host.tables.chunks.fullname} WHERE embedding IS NOT NULL "
            "ORDER BY embedding <=> CAST(:q AS vector)"
        )
        through_index = by_distance + " LIMIT 10"
        nearest = by_distance + ", id LIMIT 10"
        provider = HashEmbeddingProvider()
        shared = 0
        for query in loaded.corpus.queries.values():
            bound = {"q": str(unit_vector(await provider.embed_query(query)))}
            async with storage._host.engine.begin() as conn:
                await conn.exec_driver_sql("SET LOCAL enable_seqscan = off")
                await conn.exec_driver_sql(PGVECTOR_ITERATIVE_SCAN)
                plan = " ".join(row[0] for row in (await conn.execute(text("EXPLAIN " + through_index), bound)).all())
                assert f"Index Scan using {HNSW_INDEX} " in plan, plan
                indexed = set((await conn.execute(text(through_index), bound)).scalars())
            async with storage._host.engine.begin() as conn:
                await conn.exec_driver_sql("SET LOCAL enable_indexscan = off")
                plan = " ".join(row[0] for row in (await conn.execute(text("EXPLAIN " + nearest), bound)).all())
                assert HNSW_INDEX not in plan, plan
                exact = set((await conn.execute(text(nearest), bound)).scalars())
            assert len(exact) == 10
            shared += len(indexed & exact)
        return shared


@pytest.mark.postgres
class TestPostgresHnswRecall:
    async def test_the_index_returns_most_of_the_exact_nearest_chunks(self) -> None:
        assert await _hnsw_recall("VFS_TEST_POSTGRES_URL") >= HNSW_RECALL_FLOOR


PLANNED_FILES: Final = 2_000
"""One-chunk files enough that, once analyzed, every supported version prefers the index for a nearest read."""

PLANNED_WINDOW: Final = 100
"""The vector leg's window for ``limit=10``: the chunks each of its statements is asked for."""

WIDER_THAN_THE_INDEX: Final = 2_048
"""Embedding dimensions past pgvector's index cap, so the mount provisions no HNSW index."""

NARROW_SCOPE: Final = tuple(f"/d{n:02d}/**" for n in range(10, 22))
"""Twelve named directories of twenty files: an allow-list for the narrow rung, wider than twice the window."""

DUPLICATES: Final = 300
"""Files of one body, whose chunks share one distance to any query: a tie wider than the window."""

DUPLICATED_BODY: Final = "w001 w002 w003 w004 w005"

CAROL: Final = Authority.of(Principal("carol"))

Captured = tuple[str, Any, tuple[str, ...]]
"""A vector statement as the driver received it, its parameters, and the ``SET LOCAL`` settings run before it."""


def _planned_entries() -> list[Entry]:
    words = [f"w{n:03d}" for n in range(600)]
    return [
        Entry(path=Path(f"/d{n % 100:02d}/f{n}.txt"), content=" ".join(words[(n * k) % 600] for k in (1, 7, 13, 31)))
        for n in range(PLANNED_FILES)
    ]


async def _load(storage: DatabaseStorage, entries: list[Entry], *, grants: bool = False) -> None:
    """Write *entries*, optionally grant ``bob`` the even directories under posture ``none``, rebuild, analyze."""
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    if grants:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for n in range(0, 100, 2):
            granted = await storage.grant(path=Path(f"/d{n:02d}"), principal="bob", level="read", authority=SYSTEM)
            assert granted.success is True, granted.errors
    assert (await storage.rebuild()).success is True
    async with storage._host.engine.begin() as conn:
        await conn.exec_driver_sql("ANALYZE")


async def _vector_statements(storage: DatabaseStorage, searches: list[dict[str, Any]]) -> list[Captured]:
    """Every vector statement the *searches* issue, with the settings each ran after."""
    captured: list[Captured] = []
    settings: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany) -> None:
        if "<=>" in statement:
            captured.append((statement, parameters, tuple(settings)))
        elif statement.startswith("SET LOCAL") and statement not in settings:
            settings.append(statement)

    engine = storage._host.engine
    event.listen(engine.sync_engine, "before_cursor_execute", capture)
    try:
        for options in searches:
            settings.clear()
            assert (await storage.search(query="w010 w070 w130", limit=10, **options)).success is True
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", capture)
    return captured


async def _explain(storage: DatabaseStorage, captured: Captured, *, extra: tuple[str, ...] = ()) -> dict[str, Any]:
    """*captured* run under ``EXPLAIN (ANALYZE, FORMAT JSON)`` after its settings and *extra*: the plan's root."""
    statement, parameters, settings = captured
    async with storage._host.engine.begin() as conn:
        for setting in (*settings, *extra):
            await conn.exec_driver_sql(setting)
        raw = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + statement, parameters)).scalar_one()
    return (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]


async def _bulk_grants(storage: DatabaseStorage, principal: str, paths: list[str]) -> None:
    """``read`` on each of *paths* for *principal*: rows for all but the last, the verb for the last."""
    now = datetime.now(UTC)
    rows = [
        {
            "principal_id": principal,
            "path_prefix": p,
            "level": "read",
            "granted_by": "system",
            "granted_at": now,
            "revision": 1,
        }
        for p in paths[:-1]
    ]
    if rows:
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(storage._host.tables.grants.insert(), rows)
    granted = await storage.grant(path=Path(paths[-1]), principal=principal, level="read", authority=SYSTEM)
    assert granted.success is True, granted.errors


def _nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
    return [node, *(found for child in node.get("Plans", ()) for found in _nodes(child))]


def _unbounded_sorts(plan: dict[str, Any]) -> list[str]:
    """Each sort that ordered more than twice the window in full, or spilled to disk: a sort no bound kept small."""
    faults = []
    for node in _nodes(plan):
        if node["Node Type"] != "Sort":
            continue
        child = node["Plans"][0]
        rows = child["Actual Rows"] * child["Actual Loops"]
        method = node.get("Sort Method", "")
        if method == "external merge" or (method != "top-N heapsort" and rows > 2 * PLANNED_WINDOW):
            faults.append(f"{method} over {rows:.0f} rows")
    return faults


@pytest.mark.slow
@pytest.mark.postgres
class TestPostgresVectorPlan:
    async def test_the_vector_statement_reads_the_hnsw_index(self) -> None:
        """Guards: a second sort key on the leg's own statement, which keeps it off the index before Postgres 17."""
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            await _load(storage, _planned_entries())
            captured = await _vector_statements(storage, [{}, {"ext": ("txt",)}])
            assert len(captured) == 2
            for found in captured:
                plan = json.dumps(await _explain(storage, found))
                assert HNSW_INDEX in plan, plan

    async def test_a_statement_off_the_index_keeps_a_bounded_sort(self) -> None:
        """Guards: a cut with ties above a sort the index does not serve, which sorts every candidate in full.

        Off the index are a partial caller's statements, the narrow rung's, and
        every statement on a mount whose embeddings are too wide for the index.
        """
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            await _load(storage, _planned_entries(), grants=True)
            searches = [{"globs": NARROW_SCOPE}, {"authority": BOB}, {"authority": BOB, "ext": ("txt",)}]
            found = await _vector_statements(storage, searches)
            assert "vfs_entries.id IN" in found[0][0]
            faults = [_unbounded_sorts(await _explain(storage, one, extra=INDEX_SCANS_OFF)) for one in found]
        async with server_storage(
            "VFS_TEST_POSTGRES_URL", embedder=HashEmbeddingProvider(WIDER_THAN_THE_INDEX)
        ) as wide:
            await _load(wide, _planned_entries())
            found = await _vector_statements(wide, [{}, {"ext": ("txt",)}])
            faults += [_unbounded_sorts(await _explain(wide, one, extra=INDEX_SCANS_OFF)) for one in found]
        assert len(faults) == 5
        assert faults == [[]] * 5, faults

    @pytest.mark.parametrize("files", [10, 100, 1_000])
    async def test_a_caller_of_many_single_file_grants_keeps_a_bounded_sort(self, files: int) -> None:
        """Guards: a grant predicate the planner cannot estimate, which drove the read from every chunk in full.

        Single-file grants never merge into fewer ranges, so each rung adds ranges as it adds grants. A recursive
        walk of the row's ancestors is opaque to the planner's estimate; each clause's points and ranges are not.
        """
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            entries = _planned_entries()
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            paths = [str(entry.path) for entry in entries[:: max(1, PLANNED_FILES // files)][:files]]
            await _bulk_grants(storage, "carol", paths)
            assert (await storage.rebuild()).success is True
            async with storage._host.engine.begin() as conn:
                await conn.exec_driver_sql("ANALYZE")
            found = await _vector_statements(storage, [{"authority": CAROL}])
            faults = [_unbounded_sorts(await _explain(storage, one)) for one in found]
        assert found and faults == [[]] * len(found), faults
        assert [statement for statement, _parameters, _settings in found if "WITH RECURSIVE" in statement] == []


@pytest.mark.slow
@pytest.mark.postgres
class TestPostgresVectorTies:
    async def test_a_tie_at_the_window_edge_is_broken_by_chunk_id(self) -> None:
        """Guards: the index's order, not the chunk id, choosing which of a tie wider than the window answer."""
        duplicates = [Entry(path=Path(f"/dup/c{n}.txt"), content=DUPLICATED_BODY) for n in range(DUPLICATES)]
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            await _load(storage, [*_planned_entries(), *duplicates])
            tables = storage._host.tables
            joined = tables.chunks.join(tables.entry, tables.entry.c.entry_id == tables.chunks.c.entry_id)
            async with storage._host.engine.connect() as conn:
                tied = sorted(
                    (
                        await conn.execute(
                            select(tables.chunks.c.id).select_from(joined).where(tables.entry.c.path.like("/dup/%"))
                        )
                    ).scalars()
                )
            captured: list[Captured] = []
            settings: list[str] = []

            def capture(conn, cursor, statement, parameters, context, executemany) -> None:
                if "<=>" in statement:
                    captured.append((statement, parameters, tuple(settings)))
                elif statement.startswith("SET LOCAL"):
                    settings.append(statement)

            engine = storage._host.engine
            event.listen(engine.sync_engine, "before_cursor_execute", capture)
            try:
                assert (await storage.search(query=DUPLICATED_BODY, limit=10)).success is True
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", capture)
            statement, parameters, ran_after = captured[0]
            async with engine.begin() as conn:
                for setting in ran_after:
                    await conn.exec_driver_sql(setting)
                rows = (await conn.exec_driver_sql(statement, parameters)).mappings().all()
        assert len(tied) == DUPLICATES and len(rows) == PLANNED_WINDOW
        assert [row["chunk_id"] for row in rows] == tied[:PLANNED_WINDOW]


async def _name_page_plan(others: int, pattern: str = "SKILL.md") -> list[dict[str, Any]]:
    """The plan nodes of a page of 5 of ``glob pattern`` among 10 manifests and *others* files, run on Postgres."""
    files = [Entry(path=Path(f"/r{n % 100:03d}/f{n:05d}.md"), content="x") for n in range(others)]
    files += [Entry(path=Path(f"/r{n:03d}/s{n}/SKILL.md"), content="x") for n in range(10)]
    async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        async with storage._host.engine.begin() as conn:
            await conn.exec_driver_sql("ANALYZE")
        captured: list[Captured] = []

        def capture(conn, cursor, statement, parameters, context, executemany) -> None:
            if statement.startswith("SELECT") and "vfs_entries.name" in statement and "LIMIT" in statement:
                captured.append((statement, parameters, ()))

        engine = storage._host.engine
        event.listen(engine.sync_engine, "before_cursor_execute", capture)
        try:
            page = await storage.glob(patterns=(pattern,), kind="file", limit=5)
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", capture)
        assert len(page.rows) == 5 and len(captured) == 1, [statement for statement, _, _ in captured]
        return _nodes(await _explain(storage, captured[0]))


def _rows_read(nodes: list[dict[str, Any]]) -> float:
    """The entry rows a plan's scans read: those each answered, and those each read and filtered out."""
    scans = [node for node in nodes if node.get("Relation Name") == "vfs_entries"]
    return sum(node["Actual Loops"] * (node["Actual Rows"] + node.get("Rows Removed by Filter", 0)) for node in scans)


@pytest.mark.slow
class TestPostgresNameGlobPlan:
    @pytest.mark.postgres
    async def test_a_page_of_a_name_glob_reads_rows_by_the_page(self) -> None:
        """Guards: a glob for one name off the live name index, a walk of another index's every entry and a
        sort, so a listing costs by the corpus; the mutant is the index left out of the schema."""
        small, large = await _name_page_plan(2_000), await _name_page_plan(20_000)
        assert _rows_read(small) == _rows_read(large)
        for nodes in (small, large):
            scans = [node for node in nodes if node.get("Relation Name") == "vfs_entries"]
            assert [node.get("Index Name") for node in scans] == [LIVE_NAME_INDEX], nodes
            assert not any(node["Node Type"] == "Sort" for node in nodes), nodes

    @pytest.mark.postgres
    async def test_a_page_of_a_name_prefix_glob_reads_the_rows_that_match(self) -> None:
        """Guards: a glob for names that begin with a text off the live name index, a walk of another index's
        every entry; the mutants are a key that no prefix can seek, one that begins with the length of the
        name, and one with no statistics, an expression of the name, which the planner leaves on a large store."""
        small, large = await _name_page_plan(2_000, "SKILL*"), await _name_page_plan(20_000, "SKILL*")
        assert _rows_read(small) == _rows_read(large) == 10
        for nodes in (small, large):
            used = {node["Index Name"] for node in nodes if "Index Name" in node}
            assert used == {LIVE_NAME_INDEX}, nodes

    @pytest.mark.parametrize("env_var", DRIVER_LEGS)
    async def test_tail_ls_page_never_scans_live_name_index_after_stale_analyze(self, env_var: str) -> None:
        """Guards: a tail-cursor ls page breaking an exact cost tie onto the live-name index when
        oid(live_children) < oid(live_name) and scanning every later-named row written since ANALYZE."""
        async with _server_storage(env_var) as storage:
            assert (await storage.first_touch()).success is True
            table = storage._host.tables.entry
            schema = table.schema
            assert schema is not None
            [name_index] = [ix for ix in table.indexes if ix.name == LIVE_NAME_INDEX]
            create_ddl = str(CreateIndex(name_index).compile(dialect=storage._host.engine.dialect))
            async with storage._host.engine.connect() as conn:
                conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                await conn.exec_driver_sql(f'DROP INDEX "{schema}"."{LIVE_NAME_INDEX}"')
                await conn.exec_driver_sql(create_ddl)
                children_oid = (
                    await conn.exec_driver_sql(f"SELECT to_regclass('{schema}.{LIVE_CHILDREN_INDEX}')::oid::bigint")
                ).scalar_one()
                name_oid = (
                    await conn.exec_driver_sql(f"SELECT to_regclass('{schema}.{LIVE_NAME_INDEX}')::oid::bigint")
                ).scalar_one()
                assert children_oid < name_oid, (children_oid, name_oid)
                await conn.exec_driver_sql(f"ALTER TABLE {table.fullname} SET (autovacuum_enabled = false)")
            entries = [Entry(path=Path(f"/d/f{n:05d}.txt"), content="x") for n in range(1_000)]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.delete(paths=[Path(f"/d/f{n:05d}.txt") for n in range(900)])).success is True
            async with storage._host.engine.connect() as conn:
                conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                await conn.exec_driver_sql(f"VACUUM (ANALYZE) {table.fullname}")
            later = [Entry(path=Path(f"/o/g{n:05d}.txt"), content="x") for n in range(2_000)]
            assert (await storage.write(entries=later, parents=True, authority=SYSTEM)).success is True
            captured: list[Captured] = []

            def capture(conn, cursor, statement, parameters, context, executemany) -> None:
                if statement.startswith("SELECT") and "LIMIT" in statement.upper():
                    captured.append((statement, parameters, ()))

            engine = storage._host.engine
            event.listen(engine.sync_engine, "before_cursor_execute", capture)
            try:
                page = await storage.ls(path=Path("/d"), after=Path("/d/f00998.txt"), limit=10, authority=SYSTEM)
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", capture)
            assert page.success is True and [str(p) for p in page.paths] == ["/d/f00999.txt"]
            assert len(captured) == 1, [statement for statement, _, _ in captured]
            nodes = _nodes(await _explain(storage, captured[0]))
            scans = [node for node in nodes if node.get("Relation Name") == "vfs_entries"]
            assert [node.get("Index Name") for node in scans] == [LIVE_CHILDREN_INDEX], nodes
            assert _rows_read(nodes) <= 11, (_rows_read(nodes), nodes)

    @pytest.mark.postgres
    async def test_a_name_of_any_script_is_sought_by_glob_and_by_grep(self) -> None:
        """Guards: whole-name globs and scan-tier grep that lose the live-name index seek, for multi-byte
        filenames too, or a page of a glob that reads every match and sorts them."""
        files = [Entry(path=Path(f"/r{n % 100:03d}/f{n:05d}.md"), content="filler body") for n in range(2_000)]
        names = ("SKILL.md", "café.md", "🚀.md")
        folders = [f"/r{n:03d}/s{n:03d}" for n in range(100)]
        for name in (*names, "skill.md", "cafe.md", "🚀.txt"):
            files += [Entry(path=Path(f"{folder}/{name}"), content="needle body") for folder in folders]
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
            async with storage._host.engine.begin() as conn:
                await conn.exec_driver_sql("ANALYZE")
            captured: list[Captured] = []

            def capture(conn, cursor, statement, parameters, context, executemany) -> None:
                if statement.startswith("SELECT") and "vfs_entries.name" in statement and "LIMIT" in statement:
                    captured.append((statement, parameters, ()))

            engine = storage._host.engine
            event.listen(engine.sync_engine, "before_cursor_execute", capture)
            try:
                for name in names:
                    expected = [f"{folder}/{name}" for folder in folders]
                    captured.clear()
                    globbed = await storage.glob(patterns=(name,), kind="file", limit=5)
                    assert globbed.success is True and [str(r.path) for r in globbed.rows] == expected[:5], name
                    assert len(captured) == 1, (name, captured)
                    nodes = _nodes(await _explain(storage, captured[0]))
                    assert {node["Index Name"] for node in nodes if "Index Name" in node} == {LIVE_NAME_INDEX}, nodes
                    assert not any(node["Node Type"] == "Sort" for node in nodes), nodes

                    captured.clear()
                    grepped = await storage.grep(pattern="needle", globs=(f"**/{name}",), allow_scan=True)
                    assert grepped.success is True and [str(r.path) for r in grepped.rows] == expected, name
                    assert len(captured) == 1, (name, captured)
                    nodes = _nodes(await _explain(storage, captured[0]))
                    assert {node["Index Name"] for node in nodes if "Index Name" in node} == {LIVE_NAME_INDEX}, nodes
                    assert _rows_read(nodes) == 100, nodes
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", capture)


async def _lexical_build_beyond_a_page(env_var: str) -> None:
    """A corpus larger than one scan page builds: the build writes between
    pages on the same connection, which a driver without multiple active
    result sets refuses while a cursor is still open (invisible below one
    page). The same corpus spans blocks, so the two-round fetch is
    refereed here on every engine."""
    async with _server_storage(env_var) as storage:
        await assert_two_round_fidelity(storage, count=600)
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            docs = (await conn.execute(select(func.count()).select_from(tables.lex_docs))).scalar_one()
        assert docs == 600


@pytest.mark.postgres
class TestPostgresLexicalBuildBeyondAPage:
    async def test_a_corpus_larger_than_one_page_builds(self) -> None:
        await _lexical_build_beyond_a_page("VFS_TEST_POSTGRES_URL")


async def _content_bytes_audit(env_var: str, cast_sql: str | None) -> None:
    """The per-engine bytes-cast audit: opt-in evidence, str-arm correctness.

    Every server profile keeps ``content_bytes`` declined until audited.
    The leg pins the live str arm on multi-byte content, then records the
    opt-in precondition where a cheap cast form exists: the cast must
    yield exactly the body's UTF-8 bytes. A failing cast assertion is the
    audit verdict — that engine's cast transcodes, keep it declined.
    """
    body = "hé\nwörld🚀 needle\nplain é\n"
    async with _server_storage(env_var) as storage:
        assert storage._host.profile.content_bytes is False
        assert (await storage.write(entries=[Entry(path=Path("/u.txt"), content=body)], parents=True)).success is True
        result = await storage.grep(pattern="needle", columns=frozenset({"content"}))
        assert [str(o.path) for o in result.rows] == ["/u.txt"]
        assert result.rows[0].content == body
        if cast_sql is not None:
            # The audit SQL names the content table inside the test's schema.
            statement = cast_sql.format(content=storage._host.tables.content.fullname)
            async with storage._host.session_factory() as session:
                fetched = (await session.execute(text(statement))).scalar_one()
            assert bytes(fetched) == body.encode()


@pytest.mark.postgres
class TestPostgresContentBytesAudit:
    async def test_cast_yields_utf8_bytes(self) -> None:
        # convert_to transcodes to UTF-8 regardless of server encoding.
        await _content_bytes_audit("VFS_TEST_POSTGRES_URL", "SELECT convert_to(content, 'UTF8') FROM {content}")


# ---------------------------------------------------------------------------
# The bytes body's column, as each engine's catalog reports it
# ---------------------------------------------------------------------------


async def _blob_column(env_var: str, probe: str) -> tuple[object, ...]:
    """Provision a mount on *env_var*'s server and run *probe* against its catalog."""
    async with _server_storage(env_var) as storage:
        assert (await storage.first_touch()).success is True
        schema = storage._host.tables.blobs.schema
        assert schema is not None
        async with storage._host.session_factory() as session:
            row = (await session.execute(text(probe), {"schema": schema})).one()
    return tuple(row)


@pytest.mark.postgres
class TestPostgresBlobColumn:
    async def test_the_body_is_bytea_stored_external(self) -> None:
        # EXTERNAL: file bytes are pre-compressed, and substring reads a range.
        kind, storage = await _blob_column(
            "VFS_TEST_POSTGRES_URL",
            "SELECT format_type(a.atttypid, a.atttypmod), a.attstorage::text FROM pg_attribute a "
            "JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = :schema AND c.relname = 'vfs_blobs' AND a.attname = 'data'",
        )
        assert (kind, storage) == ("bytea", "e")


@pytest.mark.postgres
class TestPostgresCallerOfManyGrants:
    async def test_a_revoke_a_narrowed_posture_and_a_removal_show_at_once_and_no_read_waits(self) -> None:
        """Guards a caller of many grants shown a share a committed change took away, or a read queued behind one."""
        async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            entries = [Entry(path=Path(f"/users/u{i:03d}/doc.txt"), content=f"needle {i}") for i in range(45)]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            host = storage._host
            async with host.session_factory() as session, session.begin():
                now = datetime.now(UTC)
                rev = await bump_revision(session, host.tables)
                await session.execute(
                    insert(host.tables.grants),
                    [
                        {
                            "principal_id": "alice",
                            "path_prefix": f"/users/u{i:03d}/doc.txt" if i % 2 else f"/users/u{i:03d}",
                            "level": "read",
                            "granted_by": "system",
                            "granted_at": now,
                            "revision": rev,
                        }
                        for i in range(40)
                    ],
                )
                await session.execute(
                    insert(host.tables.principal_revisions).values(principal_id="alice", revision=rev)
                )
            assert (await storage.add_member(group="group:g1", member="alice", authority=SYSTEM)).success is True
            assert (
                await storage.grant(
                    path=Path("/users/u042/doc.txt"), principal="group:g1", level="read", authority=SYSTEM
                )
            ).success is True
            assert (
                await storage.set_posture(path=Path("/users/u043"), posture="read", authority=SYSTEM)
            ).success is True

            alice = Authority.of(Principal("alice"))
            listed = await storage.ls(path=Path("/users"), authority=alice)
            assert listed.success is True and len(listed.rows) == 42
            globbed = await storage.glob(patterns=("/users/*",), authority=alice)
            assert [str(r.path) for r in globbed.rows] == [str(r.path) for r in listed.rows]
            grepped = await storage.grep(pattern="needle", authority=alice)
            assert grepped.success is True and len(grepped.rows) == 42

            # A rights change left open in another transaction: every read returns while it is held.
            async with host.session_factory() as writer_session, writer_session.begin():
                await bump_revision(writer_session, host.tables)
                ls_res, glob_res, read_res = await asyncio.gather(
                    storage.ls(path=Path("/users"), authority=alice),
                    storage.glob(patterns=("/users/*",), authority=alice),
                    storage.read(path=Path("/users/u001/doc.txt"), authority=alice),
                )
                assert ls_res.success is True and glob_res.success is True and read_res.success is True

            assert (await storage.revoke(path=Path("/users/u001/doc.txt"), principal="alice", authority=SYSTEM)).success
            assert (await storage.remove_member(group="group:g1", member="alice", authority=SYSTEM)).success is True
            assert (
                await storage.set_posture(path=Path("/users/u043"), posture="none", authority=SYSTEM)
            ).success is True
            after_ls = await storage.ls(path=Path("/users"), authority=alice)
            after_glob = await storage.glob(patterns=("/users/*",), authority=alice)
            for shown in ({str(r.path) for r in after_ls.rows}, {str(r.path) for r in after_glob.rows}):
                assert len(shown) == 39
                assert shown.isdisjoint({"/users/u001", "/users/u042", "/users/u043"})
            after_grep = await storage.grep(pattern="needle", authority=alice)
            assert after_grep.success is True and len(after_grep.rows) == 39


_TRAVERSE_LEGS = [
    pytest.param("sqlite", id="sqlite"),
    pytest.param("VFS_TEST_POSTGRES_URL", id="postgres", marks=pytest.mark.postgres),
]

# A chain a → b → c → d → e, with x → b beside it: every level of a walk from a has its own nodes.
_CHAIN: Final = ("/t/a.md", "/t/b.md", "/t/c.md", "/t/d.md", "/t/e.md")


def _traverse_storage(leg: str) -> AbstractAsyncContextManager[DatabaseStorage]:
    return _closing(InMemoryStorage()) if leg == "sqlite" else _server_storage(leg)


async def _traverse_chain(storage: DatabaseStorage) -> None:
    paths = (*_CHAIN, "/t/x.md")
    assert (await storage.write(entries=[Entry(path=Path(p), content="x") for p in paths], parents=True)).success
    pairs = [*itertools.pairwise(_CHAIN), ("/t/x.md", "/t/b.md")]
    edges = [Edge(source=Path(a), target=Path(b), edge_type="refs") for a, b in pairs]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True


def _selects(statements: list[str]) -> list[str]:
    return [sql for sql in statements if sql.lstrip().upper().startswith(("SELECT", "WITH"))]


def _hops(statements: list[str]) -> list[str]:
    return [sql for sql in statements if "vfs_edges" in sql and "vfs_entries" in sql]


class TestTraverseStatements:
    """What a walk sends, counted by the statement spy on each engine: statements and rows, never a clock."""

    @pytest.mark.parametrize("leg", _TRAVERSE_LEGS)
    async def test_a_level_that_follows_both_directions_is_one_hop_statement(self, leg: str) -> None:
        """Guards: the two directions of a level sent as two statements, one round trip each."""
        async with _traverse_storage(leg) as storage:
            await _traverse_chain(storage)
            walked = recorded(storage)
            answer = await storage.traverse(method="neighborhood", path=Path(_CHAIN[0]), depth=3, limit=None)
            assert {str(node.path): node.depth for node in answer.nodes} == {
                "/t/a.md": 0,
                "/t/b.md": 1,
                "/t/c.md": 2,
                "/t/x.md": 2,
                "/t/d.md": 3,
            }
            assert len(_hops(walked)) == 3
            walked.clear()
            met = await storage.traverse(method="meet", paths=[Path(_CHAIN[0]), Path(_CHAIN[3])], depth=None)
            assert {str(node.path) for node in met.nodes} == set(_CHAIN[:4])
            assert len(_hops(walked)) == 2
            walked.clear()
            single = await storage.traverse(method="outbound", path=Path(_CHAIN[0]), depth=3, limit=None)
            assert len(single.nodes) == 4 and len(_hops(walked)) == 3

    @pytest.mark.parametrize("leg", _TRAVERSE_LEGS)
    async def test_the_default_call_beside_a_much_linked_node_fetches_only_the_edges_it_has_not_seen(
        self, leg: str
    ) -> None:
        """Guards: the induced fetch selecting every edge of an unexpanded node and judging the far end in Python.

        The leaf's two neighbours are unexpanded; the one edge between them is the only edge the hop
        did not see, whichever way the walk goes, and the much-linked neighbour's 200 others are not shown.
        """
        async with _traverse_storage(leg) as storage:
            leaf, linked, other = "/m/leaf.md", "/m/linked.md", "/m/other.md"
            fan = [f"/m/f{i:03d}.md" for i in range(200)]
            entries = [Entry(path=Path(p), content="x") for p in (leaf, linked, other, *fan)]
            assert (await storage.write(entries=entries, parents=True)).success is True
            pairs = [(linked, leaf), (other, leaf), (linked, other), *((linked, p) for p in fan)]
            edges = [Edge(source=Path(a), target=Path(b), edge_type="refs") for a, b in pairs]
            assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True
            for method in ("neighborhood", "inbound"):
                shipped = _Fetched(storage)
                try:
                    answer = await storage.traverse(method=method, path=Path(leaf))
                finally:
                    shipped.close()
                assert [str(node.path) for node in answer.nodes] == [leaf, linked, other]
                shown = {(str(edge.source), str(edge.target)) for edge in answer.edges}
                assert shown == {(linked, leaf), (other, leaf), (linked, other)}
                induced = [rows for sql, rows in shipped.statements if "vfs_edges" in sql and "vfs_entries" not in sql]
                # Either way the hop from the leaf saw its own edges; linked → other is the one left.
                assert induced == [1], method
                assert len(_selects([sql for sql, _rows in shipped.statements])) == 3

    @pytest.mark.parametrize("leg", _TRAVERSE_LEGS)
    async def test_a_neighborhood_walk_of_depth_three_is_five_statements(self, leg: str) -> None:
        """Guards: a level or the induced fetch sent as one statement per direction."""
        async with _traverse_storage(leg) as storage:
            await _traverse_chain(storage)
            walked = recorded(storage)
            answer = await storage.traverse(method="neighborhood", path=Path(_CHAIN[0]), depth=3, limit=None)
            assert len(answer.nodes) == 5 and len(answer.edges) == 4
            assert len(_selects(walked)) == 5
            walked.clear()
            single = await storage.traverse(method="outbound", path=Path(_CHAIN[0]), depth=3, limit=None)
            assert len(single.nodes) == 4 and len(_selects(walked)) == 5


class _Fetched:
    """The statements one storage issues and the rows each returned, recorded while open."""

    def __init__(self, storage: DatabaseStorage) -> None:
        self.statements: list[tuple[str, int]] = []
        self._engine = storage._host.engine.sync_engine
        event.listen(self._engine, "after_cursor_execute", self._after)

    def _after(self, conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if not is_statistics_statement(statement):
            self.statements.append((statement, len(getattr(cursor, "_rows", None) or ())))

    def close(self) -> None:
        event.remove(self._engine, "after_cursor_execute", self._after)


@pytest.mark.postgres
class TestPostgresPathOrderedSearch:
    """Path-ordered ordinals, posture-hole isolation and drift on Postgres."""

    async def test_postgres_hole_isolation_and_drift_reconciliation(self) -> None:
        bob = Authority.of(Principal("bob"))
        async with server_storage("VFS_TEST_POSTGRES_URL", embedder=HashEmbeddingProvider(16)) as storage:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (await storage.set_posture(path=Path("/shared"), posture="read", authority=SYSTEM)).success
            assert (await storage.set_posture(path=Path("/shared/hole"), posture="none", authority=SYSTEM)).success
            assert (
                await storage.grant(path=Path("/solo.txt"), principal="bob", level="read", authority=SYSTEM)
            ).success
            entries = [
                Entry(path=Path("/shared/a_before.txt"), content="kestrel lantern alpha\n"),
                Entry(path=Path("/shared/hole/secret.txt"), content="kestrel lantern secret hidden\n"),
                Entry(path=Path("/shared/z_after.txt"), content="kestrel lantern omega\n"),
                Entry(path=Path("/solo.txt"), content="kestrel lantern solo\n"),
                Entry(path=Path("/vault/hidden.txt"), content="kestrel lantern vault\n"),
            ]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
            assert (await storage.rebuild()).success

            # 1. The posture hole never leaks, and the vector leg answers by its statement.
            executed: list[str] = []

            def on_exec(_conn: Any, _cur: Any, stmt: str, _params: Any, _ctx: Any, _em: Any) -> None:
                executed.append(stmt)

            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
            try:
                found = await storage.search(query="kestrel lantern", limit=10, authority=bob)
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
            assert found.success is True
            assert sorted(str(o.path) for o in found.rows) == [
                "/shared/a_before.txt",
                "/shared/z_after.txt",
                "/solo.txt",
            ]
            assert found.lexical_stats is None
            assert [s for s in executed if "<=>" in s]

            # 2. Post-rebuild move, destroy, and delta refresh keep the visible hits exact on Postgres.
            assert (
                await storage.move(
                    operations=[
                        ResolvedPair(Path("/shared/a_before.txt"), Path("/vault/out.txt")),
                        ResolvedPair(Path("/vault/hidden.txt"), Path("/shared/in.txt")),
                    ],
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.delete(path=Path("/solo.txt"), authority=SYSTEM)).success
            assert (await storage.destroy(path=Path("/.vfs/trash/solo.txt"), authority=SYSTEM)).success
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/shared/z_after.txt"), content="kestrel lantern refreshed\n")],
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.refresh()).success

            after = await storage.search(query="kestrel lantern", limit=10, authority=bob)
            assert after.success is True
            assert sorted(str(o.path) for o in after.rows) == ["/shared/in.txt", "/shared/z_after.txt"]
            assert after.lexical_stats is None

            # 3. Full rebuild clears prior drift; copy(replace=True) + move to hidden /vault never returns the canary.
            assert (
                await storage.write(
                    entries=[
                        Entry(path=Path("/shared/copy_victim.txt"), content="kestrel pg_secret_canary unique\n"),
                        Entry(path=Path("/vault/replacer.txt"), content="plain replacement text\n"),
                    ],
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.rebuild()).success
            tables = storage._host.tables
            async with storage._host.engine.connect() as conn:
                assert (await conn.execute(select(tables.lex_drift))).all() == []
            assert (
                await storage.copy(
                    operations=[ResolvedPair(Path("/vault/replacer.txt"), Path("/shared/copy_victim.txt"))],
                    replace=True,
                    authority=SYSTEM,
                )
            ).success
            assert (
                await storage.move(
                    operations=[ResolvedPair(Path("/shared/copy_victim.txt"), Path("/vault/copy_hidden.txt"))],
                    authority=SYSTEM,
                )
            ).success
            leak_check = await storage.search(query="pg_secret_canary", authority=bob)
            assert leak_check.success is True
            assert leak_check.legs is not None and leak_check.legs["lexical"]["hits"] == 0
            assert "/vault/copy_hidden.txt" not in [str(o.path) for o in leak_check.rows]
            assert leak_check.lexical_stats is None
