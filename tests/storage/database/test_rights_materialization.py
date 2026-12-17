"""A materialized caller's stored spans, on both engines: what the sweep keeps, what it removes, how it is bounded.

A caller past the threshold has its spans and roads written to
``vfs_rights_spans`` and ``vfs_rights_roads`` under its stamp, and a
state row marks the stamp complete. The rebuild's sweep removes the
rows of every stamp that is no longer the caller's own, and never the
rows of a stamp that still is.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, func, select

from tests.support.database_helpers import _url
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement, sqlite_steps
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.rights_materialization import SPAN_MATERIALIZE_THRESHOLD
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator

SYSTEM = Authority.system()

EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

# One file more than the threshold, so every caller granted them all is materialized.
SHARED = SPAN_MATERIALIZE_THRESHOLD + 8

# The grants of the two listing callers: past the threshold, and ten times that.
FEW, MANY = SHARED, 10 * SHARED


# ---------------------------------------------------------------------------
# The sweep
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_the_sweep_keeps_every_current_callers_rows_and_removes_a_stale_stamps(env_var: str | None) -> None:
    """Guards: the stamp the sweep compares against read over every caller's groups instead of the caller's own.

    alice holds direct grants; carol holds the same through a group. Both are current, so a rebuild keeps both.
    A grant to alice moves her stamp; once the new stamp is written the old one is stale and alone is removed.
    """
    async with _engine_leg(env_var) as storage:
        await _seed(storage)
        assert (await storage.add_member(group="group:g", member="carol", authority=SYSTEM)).success is True
        for n in range(SHARED):
            path = Path(f"/s/f{n:03d}.txt")
            assert (await storage.grant(path=path, principal="alice", level="read", authority=SYSTEM)).success
            assert (await storage.grant(path=path, principal="group:g", level="read", authority=SYSTEM)).success
        await _materialize(storage, "alice", "carol")
        current = await _stored(storage)
        assert {key[0] for key in current} == {"alice", "carol"}, current

        assert (await storage.rebuild()).success is True
        assert await _stored(storage) == current

        extra = Path("/s/extra.txt")
        assert (await storage.grant(path=extra, principal="alice", level="read", authority=SYSTEM)).success is True
        await _materialize(storage, "alice")
        moved = await _stored(storage)
        stale = [key for key in current if key[0] == "alice"]
        assert len(moved) == len(current) + 1 and set(current) < set(moved), moved

        assert (await storage.rebuild()).success is True
        assert await _stored(storage) == {key: rows for key, rows in moved.items() if key not in stale}


# ---------------------------------------------------------------------------
# Listing a directory
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("paged", [False, True], ids=["whole", "page"])
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_materialized_ls_reads_the_same_rows_whatever_the_grants_held_elsewhere(
    env_var: str | None, paged: bool, tmp_path: pathlib.Path
) -> None:
    """Guards: a statement of a materialized listing that reads every stored road of the caller.

    Two callers list the one directory both may read; one holds ten times the other's grants elsewhere. Each
    statement's work, SQLite steps or Postgres blocks, is read from the engine for both, and the listing by the
    caller of more grants may not cost twice the other's.
    """
    async with _file_leg(env_var, tmp_path) as storage:
        files = [Entry(path=Path(f"/c/f{n}.txt"), content="c") for n in range(10)]
        files += [Entry(path=Path(f"/o/d{n % 50:02d}/e/f{n:04d}.txt"), content="o") for n in range(MANY)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        await _analyze(storage)
        sent: list[tuple[str, Any]] = []

        def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
            if statement.startswith("SELECT vfs_") and not is_statistics_statement(statement):
                sent.append((statement, parameters))

        work: dict[str, int] = {}
        for name, held in (("few", FEW), ("many", MANY)):
            for path in ["/c", *(f"/o/d{n % 50:02d}/e/f{n:04d}.txt" for n in range(held - 1))]:
                granted = await storage.grant(path=Path(path), principal=name, level="read", authority=SYSTEM)
                assert granted.success is True, granted.errors
            who = Authority.of(Principal(name))
            await _materialize(storage, name, at="/c")
            if name == "few":
                await _analyze(storage)
            sent.clear()
            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
            try:
                listed = await storage.ls(path=Path("/c"), authority=who, limit=100 if paged else None)
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
            assert len(listed.rows) == 10 and sent
            work[name] = sum([await _work(storage, sql, parameters) for sql, parameters in sent])
        assert work["many"] < 2 * work["few"], work


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _engine_leg(env_var: str | None) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on SQLite in memory, or on the server *env_var* names."""
    if env_var is not None:
        async with server_storage(env_var) as storage:
            yield storage
        return
    storage = InMemoryStorage()
    try:
        yield storage
    finally:
        await storage.close()


@asynccontextmanager
async def _file_leg(env_var: str | None, tmp_path: pathlib.Path) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on a SQLite file, whose statements can be stepped again, or on the server *env_var* names."""
    if env_var is not None:
        async with server_storage(env_var) as storage:
            yield storage
        return
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        yield storage
    finally:
        await storage.close()


async def _analyze(storage: DatabaseStorage) -> None:
    """Planner statistics taken now, as a deployment holds them from before its first caller was materialized."""
    await storage._host.settle_statistics()
    async with storage._host.engine.begin() as connection:
        await connection.exec_driver_sql("ANALYZE")


async def _work(storage: DatabaseStorage, sql: str, parameters: Any) -> int:
    """The engine's work for one statement: SQLite steps in hundreds, or Postgres shared blocks; never a clock."""
    database = storage._host.engine.url.database
    if storage._host.profile.name == "sqlite":
        assert database is not None
        return await asyncio.to_thread(sqlite_steps, database, sql, tuple(parameters))
    async with storage._host.engine.connect() as connection:
        explained = await connection.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, parameters)
        document = explained.scalar_one()
    plan = (json.loads(document) if isinstance(document, str) else document)[0]["Plan"]
    return int(plan.get("Shared Hit Blocks", 0)) + int(plan.get("Shared Read Blocks", 0))


async def _seed(storage: DatabaseStorage) -> None:
    """A closed mount holding the shared files and one more, each alone in its directory."""
    files = [Entry(path=Path(f"/s/f{n:03d}.txt"), content=f"needle {n}") for n in range(SHARED)]
    files.append(Entry(path=Path("/s/extra.txt"), content="needle extra"))
    assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True


async def _materialize(storage: DatabaseStorage, *names: str, at: str = "/s") -> None:
    """Each named caller lists the directory *at* once, and the background writer settles."""
    for name in names:
        assert (await storage.ls(path=Path(at), authority=Authority.of(Principal(name)))).success is True
    await storage._host.settle_rights_materialization()


async def _stored(storage: DatabaseStorage) -> dict[tuple[str, int], tuple[int, int, int]]:
    """Each stored stamp's ``(state rows, span rows, road rows)``, by ``(principal, stamp)``."""
    tables = storage._host.tables
    found: dict[tuple[str, int], list[int]] = {}
    async with storage._host.session_factory() as session:
        for slot, table in enumerate((tables.caller_span_state, tables.caller_spans, tables.caller_roads)):
            stmt = select(table.c.principal_id, table.c.stamp, func.count()).group_by(
                table.c.principal_id, table.c.stamp
            )
            for principal, stamp, rows in await session.execute(stmt):
                found.setdefault((str(principal), int(stamp)), [0, 0, 0])[slot] = int(rows)
    return {key: (rows[0], rows[1], rows[2]) for key, rows in sorted(found.items())}
