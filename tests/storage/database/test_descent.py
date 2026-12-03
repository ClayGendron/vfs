"""The lookup by path names its side, and the deleted side seeks once for each target.

A path holds at most one live row and any number of deleted ones, so
:func:`~vfs.storage.backends.database.descent.rows_by_path` takes a
required side. The deleted side is driven by its list of targets: one
seek of the deleted side's path index for each, whatever lies deleted at
it. The costs are counted in statements and in SQLite's virtual-machine
steps, never timed.
"""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import UUID, Text, cast, event, func, insert, literal, literal_column, select, text, true
from sqlalchemy.dialects import postgresql
from ulid import ULID

from tests.support.database_helpers import _url, begin_as_writer
from tests.support.server_schemas import server_storage
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.descent import _newest_statement, reached_deleted, rows_by_path
from vfs.storage.backends.database.dialects import POSTGRESQL

if TYPE_CHECKING:
    from sqlalchemy import Table

# The SQLite step bucket: a step count is hundreds of virtual-machine instructions.
_STEP_BUCKET = 100


async def test_a_lookup_by_path_must_name_its_side(tmp_path) -> None:
    """A call that names no side is a ``TypeError``, so no caller reads both sides into one dictionary.

    Guards the required keyword: a default side would let a caller drop a row without a sign.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        with pytest.raises(TypeError):
            await rows_by_path(session, entry, ["/a"], [entry.c.path], storage._host.profile, 10)  # ty: ignore[missing-argument]
    await storage.close()


async def test_the_deleted_side_seeks_once_for_each_target(tmp_path) -> None:
    """Three targets are one statement, and a path with 2,000 deleted rows costs the steps of a path with 1.

    Guards the driven seek: a term on the row in place of the target list
    reads every deleted row at the path to find the newest.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    entry = storage._host.tables.entry
    await _deleted_rows(storage, {"/few": 1, "/many": 2_000, "/b": 1, "/c": 1})
    columns = [entry.c.path, entry.c.deleted_at]
    seen = _recording(storage)
    async with storage._host.session_factory() as session:
        found = await rows_by_path(
            session, entry, ["/many", "/b", "/c"], columns, storage._host.profile, 1_000, side="newest_deleted"
        )
    assert sorted(found) == ["/b", "/c", "/many"]
    assert len(seen) == 1
    assert found["/many"]["deleted_at"].replace(tzinfo=UTC) == max(_times(2_000))
    few = await _steps_of(storage, ["/few", "/b", "/c"])
    many = await _steps_of(storage, ["/many", "/b", "/c"])
    assert few == many
    await storage.close()


async def test_the_second_step_runs_only_for_a_refused_target(tmp_path) -> None:
    """Of 100 targets, 3 refused: 2 statements, the second with 3 targets, and its steps blind to newer rows.

    Guards the owner index: without it the second step reads every newer
    row of another caller at the path and passes over it.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    entry = storage._host.tables.entry
    paths = [f"/t{n:03}" for n in range(100)]
    await _deleted_rows(storage, dict.fromkeys(paths, 1), owner="me")
    refused = {"/t001", "/t050", "/t099"}
    await _deleted_rows(storage, dict.fromkeys(refused, 1), owner="other", later=True)
    columns = [entry.c.path, entry.c.owner_id, entry.c.deleted_at]

    def admits(row: Any) -> bool:
        return row["owner_id"] == "me"

    seen = _recording(storage)
    async with storage._host.session_factory() as session:
        found = await reached_deleted(
            session, entry, paths, columns, storage._host.profile, 1_000, admits=admits, owner="me"
        )
    assert len(found) == 100 and {row["owner_id"] for row in found.values()} == {"me"}
    assert len(seen) == 2
    assert [sum(value in paths for value in params) for params in seen.parameters] == [100, 3]
    quiet = await _steps_of(storage, ["/t001", "/t050", "/t099"], owner="me")
    await _deleted_rows(storage, {"/t001": 2_000}, owner="other", later=True)
    loud = await _steps_of(storage, ["/t001", "/t050", "/t099"], owner="me")
    assert quiet == loud
    await storage.close()


@pytest.mark.slow
async def test_the_deleted_side_chunks_by_the_parameter_budget(tmp_path) -> None:
    """70,000 targets issue 3 statements on SQLite: one bind a target, chunked by the membership budget."""
    storage = DatabaseStorage(url=_url(tmp_path))
    entry = storage._host.tables.entry
    seen = _recording(storage)
    async with storage._host.session_factory() as session:
        found = await rows_by_path(
            session,
            entry,
            [f"/p{n}" for n in range(70_000)],
            [entry.c.path],
            storage._host.profile,
            storage._host.membership_budget,
            side="newest_deleted",
        )
    assert found == {}
    assert len(seen) == 3
    await storage.close()


@pytest.mark.postgres
@pytest.mark.slow
async def test_a_full_chunk_on_postgres_reads_the_table_by_no_sequential_scan() -> None:
    """The plan of a 32,000-target lookup over 200,000 entry rows holds no sequential scan of the entries.

    Guards the lateral spelling: the scalar form at a full chunk reads the table by a sequential scan.
    """
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await storage._host.ensure_ready()
        entry = storage._host.tables.entry
        n = func.generate_series(1, 200_000).table_valued("value").render_derived(name="n")
        key = cast(func.lpad(func.to_hex(n.c.value), 32, "0"), UUID)
        made = select(
            key,
            literal("/p") + cast(n.c.value % 50_000, Text),
            literal("p") + cast(n.c.value, Text),
            literal("text"),
            literal(1),
            func.now() - n.c.value * literal_column("interval '1 second'"),
            key,
            n.c.value + 1,
            literal(5),
            literal("o"),
        )
        names = ["entry_id", "path", "name", "kind", "version", "deleted_at", "trash_root_id"]
        names += ["name_generation", "everyone_level", "owner_id"]
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await session.execute(insert(entry).from_select(names, made))
            await session.execute(text("ANALYZE"))
        seen = _recording(storage)
        async with storage._host.session_factory() as session:
            await rows_by_path(
                session,
                entry,
                [f"/p{n}" for n in range(32_000)],
                [entry.c.path, entry.c.deleted_at],
                storage._host.profile,
                32_000,
                side="newest_deleted",
            )
            assert len(seen) == 1
            connection = await session.connection()
            plan = await connection.exec_driver_sql("EXPLAIN " + seen[0], seen.parameters[0])
            lines = [row[0] for row in plan]
    assert lines
    assert not any("Seq Scan on vfs_entries" in line for line in lines)


async def test_the_lateral_spelling_seeks_the_callers_newest_through_its_source(tmp_path) -> None:
    """Postgres's spelling names the deleted side, the owner, the newest-first order and the source joined.

    Guards the lateral arm, which the SQLite leg never sends: a dropped term would reach any deleted row.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    entry = storage._host.tables.entry
    source = entry.join(storage._host.tables.lock, true())
    stmt = _newest_statement(entry, ["/a", "/b"], [entry.c.path], POSTGRESQL, owner="ann", source=source)
    sql = str(stmt.compile(dialect=postgresql.dialect())).replace("\n", " ")
    assert "LATERAL" in sql
    assert "vfs_entries.deleted_at IS NOT NULL" in sql
    assert "vfs_entries.owner_id = " in sql
    assert "ORDER BY vfs_entries.deleted_at DESC, vfs_entries.name_generation DESC" in sql
    assert "JOIN vfs_lock" in sql
    await storage.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _Seen(list[str]):
    """The statements a storage sends, the session's own, with the parameters each carried."""

    def __init__(self) -> None:
        super().__init__()
        self.parameters: list[Any] = []


def _recording(storage: DatabaseStorage) -> _Seen:
    """A list that fills with every SELECT *storage* sends from now on, and the parameters of each."""
    seen = _Seen()

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if statement.lstrip().upper().startswith(("WITH", "SELECT")):
            seen.append(statement)
            seen.parameters.append(parameters)

    return seen


def _times(count: int) -> list[datetime]:
    """*count* distinct delete times, a second apart, the latest the newest."""
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [start + timedelta(seconds=n) for n in range(count)]


async def _deleted_rows(
    storage: DatabaseStorage, counts: dict[str, int], *, owner: str = "me", later: bool = False
) -> None:
    """Insert *counts* deleted rows at each path, owned by *owner*; *later* rows are deleted after every other."""
    entry: Table = storage._host.tables.entry
    await storage._host.ensure_ready()
    offset = timedelta(days=1) if later else timedelta()
    rows = []
    async with storage._host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        top = (await session.execute(select(func.coalesce(func.max(entry.c.id), 0)))).scalar_one()
        for path, count in counts.items():
            for when in _times(count):
                top += 1
                key = str(ULID())
                rows.append(
                    {
                        "id": top,
                        "entry_id": key,
                        "path": path,
                        "name": path.rsplit("/", 1)[1],
                        "kind": "text",
                        "version": 2,
                        "owner_id": owner,
                        "everyone_level": 5,
                        "deleted_at": when + offset,
                        "trash_root_id": key,
                        "name_generation": top,
                    }
                )
        for start in range(0, len(rows), 500):
            await session.execute(insert(entry), rows[start : start + 500])
    await asyncio.sleep(0)


async def _steps_of(storage: DatabaseStorage, paths: list[str], *, owner: str | None = None) -> int:
    """The SQLite steps the deleted side's lookup of *paths* takes on the storage's file, as the driver ran it."""
    entry = storage._host.tables.entry
    columns = [entry.c.path, entry.c.owner_id, entry.c.deleted_at]
    seen = _recording(storage)
    async with storage._host.session_factory() as session:
        if owner is None:
            await rows_by_path(session, entry, paths, columns, storage._host.profile, 1_000, side="newest_deleted")
        else:
            await reached_deleted(
                session, entry, paths, columns, storage._host.profile, 1_000, admits=_refuse_all, owner=owner
            )
    database = storage._host.engine.url.database
    assert database is not None
    sql, parameters = seen[-1], seen.parameters[-1]
    return await asyncio.to_thread(_steps, database, sql, tuple(parameters))


def _refuse_all(row: Any) -> bool:
    """A judgment that refuses every row it is shown, so each target takes the second step."""
    del row
    return False


def _steps(database: str, sql: str, parameters: tuple[Any, ...]) -> int:
    """Hundreds of SQLite virtual-machine steps the statement takes: an operation count, never a clock."""
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    with closing(sqlite3.connect(database, timeout=30)) as connection, connection:
        connection.set_progress_handler(tick, _STEP_BUCKET)
        connection.execute(sql, parameters).fetchall()
    return ticks[0]
