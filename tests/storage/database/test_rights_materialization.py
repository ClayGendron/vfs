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
import logging
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, func, insert, select
from sqlalchemy.exc import SQLAlchemyError

from tests.support.database_helpers import _url
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement, sqlite_steps
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import engine as engine_module
from vfs.storage.backends.database.dialects import upsert_constructor
from vfs.storage.backends.database.ranges import visible_entries
from vfs.storage.backends.database.rights import Resolution
from vfs.storage.backends.database.rights_materialization import (
    ROAD_HINT_COL,
    SPAN_MATERIALIZE_THRESHOLD,
    materialize_caller,
)
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import GrantRow

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import AsyncSession

SYSTEM = Authority.system()

EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

# One file more than the threshold, so every caller granted them all is materialized.
SHARED = SPAN_MATERIALIZE_THRESHOLD + 8

# The grants of the two listing callers: past the threshold, and ten times that.
FEW, MANY = SHARED, 10 * SHARED

# Directory grants enough that a planner holding statistics prices the stored ranges as the inner side.
RANGED = 1_000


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


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_the_sweep_removes_an_interrupted_writes_rows_once_the_stamp_has_moved(env_var: str | None) -> None:
    """Guards a writer stopped before its state row leaving spans and roads no sweep ever removes.

    alice's writer stops after its spans and roads. Her stamp moves, and a second writer stops at the new stamp,
    as one still filling it would stand. carol is stored and current. A rebuild's sweep removes the first stamp's rows
    alone: carol's rows and the rows at alice's live stamp stay.
    """
    async with _engine_leg(env_var) as storage:
        await _seed(storage)
        for name in ("alice", "carol"):
            for n in range(SHARED):
                path = Path(f"/s/f{n:03d}.txt")
                assert (await storage.grant(path=path, principal=name, level="read", authority=SYSTEM)).success
        await _materialize(storage, "carol")
        host = storage._host
        real = host._commit_rights_slice
        slices = [0]

        async def stopped(work: Any) -> None:
            slices[0] += 1
            if slices[0] % 3 == 0:
                raise SQLAlchemyError("the writer stopped before its state row")
            await real(work)

        host._commit_rights_slice = stopped  # type: ignore[method-assign]
        await _materialize(storage, "alice")
        interrupted = {key: rows for key, rows in (await _stored(storage)).items() if key[0] == "alice"}
        assert [rows[0] for rows in interrupted.values()] == [0] and min(next(iter(interrupted.values()))) == 0
        extra = Path("/s/extra.txt")
        assert (await storage.grant(path=extra, principal="alice", level="read", authority=SYSTEM)).success is True
        await _materialize(storage, "alice")
        host._commit_rights_slice = real  # type: ignore[method-assign]
        kept = {key: rows for key, rows in (await _stored(storage)).items() if key not in interrupted}
        assert len(kept) == 2 and len(interrupted) == 1, (kept, interrupted)

        assert (await storage.rebuild()).success is True
        assert await _stored(storage) == kept


# ---------------------------------------------------------------------------
# The background writer
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_the_writer_and_the_sweep_write_one_bounded_slice_per_transaction(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a caller's stored rows written, or a stale stamp's removed, in one transaction of every row.

    The parameter budget is cut so a slice is 10 rows. Every statement that writes a stored table writes at most
    a slice, and no transaction holds two of them: the lock a writer takes is held for one slice.
    """
    async with _engine_leg(env_var) as storage:
        await _seed(storage)
        for n in range(SHARED):
            path = Path(f"/s/f{n:03d}.txt")
            assert (await storage.grant(path=path, principal="alice", level="read", authority=SYSTEM)).success
        monkeypatch.setattr(type(storage._host), "parameter_budget", property(lambda _host: 70))
        writes = _stored_writes(storage)
        await _materialize(storage, "alice")
        extra = Path("/s/extra.txt")
        assert (await storage.grant(path=extra, principal="alice", level="read", authority=SYSTEM)).success is True
        await _materialize(storage, "alice")
        written = [rows for batch in writes for rows in batch]
        assert len(await _stored(storage)) == 2 and len(written) > 2 * SHARED // 10, written
        writes[:] = [[]]
        assert (await storage.rebuild()).success is True
        assert len(await _stored(storage)) == 1
        swept = [rows for batch in writes for rows in batch]
        assert len(swept) > SHARED // 10, swept
        assert [batch for batch in writes if len(batch) > 1] == []
        assert [rows for rows in written + swept if rows > 10] == []


async def test_the_queue_holds_names_and_a_failed_caller_is_logged_and_passed(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Guards: a queue that holds each caller's whole resolution, and a failure dropped with no word.

    Requests past the cap leave at most 256 entries, each a caller's name and its folder flag alone. A caller
    whose write fails is logged once at WARNING by name, and the caller queued after it is still written.
    """
    async with _engine_leg(None) as storage:
        await _seed(storage)
        for n in range(SHARED):
            path = Path(f"/s/f{n:03d}.txt")
            assert (await storage.grant(path=path, principal="alice", level="read", authority=SYSTEM)).success
        host = storage._host
        real = engine_module.materialize_caller

        async def failing(*args: Any, principal_id: str, **kwargs: Any) -> Any:
            if principal_id == "mallory":
                raise SQLAlchemyError("refused")
            return await real(*args, principal_id=principal_id, **kwargs)

        monkeypatch.setattr(engine_module, "materialize_caller", failing)
        caplog.set_level(logging.WARNING, logger=engine_module.__name__)
        for n in range(300):
            host.request_rights_materialization(f"p{n:03d}", keeps_folders=False)
        assert len(host._rights_mat_queue) == 256
        assert {(type(name), type(kept)) for name, kept in host._rights_mat_queue} == {(str, bool)}
        assert set(host._rights_mat_queue.values()) == {None}
        await host.stop_rights_materialization()
        for name in ("mallory", "alice"):
            granted = await storage.grant(path=Path("/s/extra.txt"), principal=name, level="read", authority=SYSTEM)
            assert granted.success is True
            for n in range(SHARED):
                path = Path(f"/s/f{n:03d}.txt")
                assert (await storage.grant(path=path, principal=name, level="read", authority=SYSTEM)).success
        await _materialize(storage, "mallory", "alice")
        dropped = [record for record in caplog.records if "mallory" in record.getMessage()]
        assert [record.levelno for record in dropped] == [logging.WARNING]
        assert {key[0] for key in await _stored(storage)} == {"alice"}


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_slice_meeting_a_row_another_writer_committed_skips_that_row(env_var: str) -> None:
    """Guards slices run at the read pin: a row another writer committed after the slice began failed the caller.

    Two writers of one caller write the same rows; the later one skips what the earlier stored.
    """
    async with _engine_leg(env_var) as storage:
        assert (await storage.first_touch()).success is True
        host = storage._host
        state = host.tables.caller_span_state
        ranks = dict.fromkeys(("list_rank", "read_rank", "add_rank", "contribute_rank", "read_write_rank"), 0)
        row = {"principal_id": "alice", "stamp": 1, "keeps_folders": 0, **ranks, "materialized_at": datetime.now(UTC)}

        async def slice_after_another(session: AsyncSession) -> None:
            await session.execute(select(func.count()).select_from(state))
            async with host.session_factory() as other, other.begin():
                await other.execute(insert(state).values(**row))
            await session.execute(upsert_constructor(host.profile)(state).on_conflict_do_nothing(), [row])

        await host._commit_rights_slice(slice_after_another)
        assert await _stored(storage) == {("alice", 1): (1, 0, 0)}


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_every_statement_the_background_writer_sends_carries_its_name(env_var: str | None) -> None:
    """Guards a read the writer makes for itself landing in the statement count of a verb running beside it."""
    async with _engine_leg(env_var) as storage:
        await _seed(storage)
        for n in range(SHARED):
            path = Path(f"/s/f{n:03d}.txt")
            assert (await storage.grant(path=path, principal="alice", level="read", authority=SYSTEM)).success
        sent: list[str] = []
        engine = storage._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", lambda _c, _cu, sql, *_rest: sent.append(sql))
        storage._host.request_rights_materialization("alice", keeps_folders=False)
        await storage._host.settle_rights_materialization()
        assert sent and [sql for sql in sent if not is_statistics_statement(sql)] == []
        assert await _stored(storage)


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


@pytest.mark.parametrize("taken", ["before-roads", "before-stamp", "after-stamp"])
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_listing_seeks_the_roads_primary_key_whatever_the_statistics_hold(
    env_var: str | None, taken: str, tmp_path: pathlib.Path
) -> None:
    """Guards a listing's road reads planned on a prefix of the caller's key: every road of the caller read.

    Statistics are taken before any road is stored, or before the caller's stamp moves, or after: the planner
    has seen no road, or none of this stamp, or all. Both the listed directory's road leg and the listed
    target's road hint seek the roads' primary key, and no road row is read and then thrown away. The hint
    finds the road of a target under the root and of one deeper.
    """
    async with _file_leg(env_var, tmp_path) as storage:
        files = [Entry(path=Path(f"/o/d{n % 50:02d}/e/f{n:04d}.txt"), content="o") for n in range(MANY)]
        files.append(Entry(path=Path("/c/extra.txt"), content="c"))
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for n in range(MANY):
            path = Path(f"/o/d{n % 50:02d}/e/f{n:04d}.txt")
            assert (await storage.grant(path=path, principal="alice", level="read", authority=SYSTEM)).success
        if taken == "before-roads":
            await _analyze(storage)
        await _materialize(storage, "alice", at="/o")
        if taken == "before-stamp":
            await _analyze(storage)
        extra = Path("/c/extra.txt")
        assert (await storage.grant(path=extra, principal="alice", level="read", authority=SYSTEM)).success is True
        await _materialize(storage, "alice", at="/o")
        if taken == "after-stamp":
            await _analyze(storage)
        sent: list[tuple[str, Any]] = []

        def record(_conn: Any, _cursor: Any, sql: str, parameters: Any, _context: Any, _many: bool) -> None:
            if "vfs_rights_roads" in sql and not is_statistics_statement(sql):
                sent.append((sql, parameters))

        for target, children in (("/o", 50), ("/o/d07", 1)):
            sent.clear()
            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
            listed = await storage.ls(path=Path(target), authority=Authority.of(Principal("alice")))
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
            assert len(listed.rows) == children
            [(hint, binds)] = [(sql, parameters) for sql, parameters in sent if ROAD_HINT_COL in sql]
            async with storage._host.engine.connect() as connection:
                found = (await connection.exec_driver_sql(hint, binds)).mappings().all()
            assert [row[ROAD_HINT_COL] for row in found if row["path"] == target] == [1], found
            seeks = [seek for sql, parameters in sent for seek in await _road_seeks(storage, sql, parameters)]
            assert len(seeks) == 2 and all(seek == "primary key" for seek in seeks), seeks


# ---------------------------------------------------------------------------
# Searching
# ---------------------------------------------------------------------------


async def test_a_materialized_callers_visible_corpus_seeks_the_docs_from_the_visible_set_on_sqlite(
    tmp_path: pathlib.Path,
) -> None:
    """Guards the visible-corpus aggregate of a caller whose visible set joins stored spans reading every doc row."""
    async with _file_leg(None, tmp_path) as storage:
        await _seed(storage)
        for n in range(SHARED):
            path = Path(f"/s/f{n:03d}.txt")
            assert (await storage.grant(path=path, principal="alice", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        await _materialize(storage, "alice")
        assert await _stored(storage)
        aggregates: list[tuple[str, Any]] = []
        engine = storage._host.engine.sync_engine

        def record(_conn: Any, _cursor: Any, sql: str, parameters: Any, _context: Any, _many: bool) -> None:
            if "count(*)" in sql and "vfs_lex_docs" in sql:
                aggregates.append((sql, parameters))

        event.listen(engine, "before_cursor_execute", record)
        result = await storage.search(query="needle", authority=Authority.of(Principal("alice")))
        event.remove(engine, "before_cursor_execute", record)
        assert result.success is True and len(result.rows) == 10, result.errors
        [(sql, parameters)] = aggregates
        async with storage._host.engine.connect() as connection:
            plan = [str(row[-1]) for row in await connection.exec_driver_sql(f"EXPLAIN QUERY PLAN {sql}", parameters)]
        [docs] = [line for line in plan if "vfs_lex_docs" in line]
        assert docs == "SEARCH vfs_lex_docs USING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)", plan
        assert plan.index(docs) > plan.index("SCAN visible"), plan


@pytest.mark.slow
@pytest.mark.parametrize("costs", ["default", "probe-favoured"])
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_materialized_callers_visible_set_drives_the_entries_from_its_stored_ranges(
    env_var: str, costs: str
) -> None:
    """Guards the stored range arm planned from the entries: every entry read, the stored ranges probed per row.

    A caller holds a thousand directory grants and statistics are taken. With row handling priced high, as a
    larger corpus's statistics priced it, the planner prefers probing the stored ranges once per entry where it
    may. The stored ranges offer no such probe: every read of them is keyed by the caller alone, and the entries
    are sought by range from them, whatever the costs.
    """
    async with _engine_leg(env_var) as storage:
        files = [Entry(path=Path(f"/r/d{n:04d}/f.txt"), content="r") for n in range(RANGED)]
        files += [Entry(path=Path(f"/fill/f{n:05d}.txt"), content="f") for n in range(4 * RANGED)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        rows = [GrantRow("alice", f"/r/d{n:04d}", "read") for n in range(RANGED)]
        resolution = Resolution.compile({"alice": frozenset()}, rows, owner_floor=True, pending=())
        host = storage._host
        mat = await materialize_caller(
            host._commit_rights_slice,
            host.tables,
            host.profile,
            host.parameter_budget,
            principal_id="alice",
            stamp=7,
            keeps_folders=False,
            resolution=resolution,
        )
        await _analyze(storage)
        rights = resolution.at("read")
        visible = visible_entries(
            host.tables.entry,
            rights.ranges(),
            rights.need,
            host.profile,
            caller_spans=host.tables.caller_spans,
            materialized=mat,
            level="read",
        )
        stmt = select(func.count()).select_from(visible)
        sql = str(stmt.compile(dialect=host.engine.dialect, compile_kwargs={"literal_binds": True}))
        async with host.engine.connect() as connection:
            assert (await connection.exec_driver_sql(sql)).scalar_one() == 2 * RANGED
            if costs == "probe-favoured":
                await connection.exec_driver_sql("SET LOCAL cpu_tuple_cost = 1")
            document = (await connection.exec_driver_sql("EXPLAIN (FORMAT JSON) " + sql)).scalar_one()
        nodes = [(json.loads(document) if isinstance(document, str) else document)[0]["Plan"]]
        reads: dict[str, list[str]] = {"vfs_entries": [], "vfs_rights_spans": []}
        while nodes:
            node = nodes.pop()
            nodes.extend(node.get("Plans", []))
            if node.get("Relation Name") in reads:
                reads[node["Relation Name"]].append(node.get("Index Cond", ""))
        assert [cond for cond in reads["vfs_rights_spans"] if "path" in cond] == [], reads
        assert [cond for cond in reads["vfs_entries"] if re.search(r"path\)::text > \(\w+\.lo\)", cond)], reads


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


def _stored_writes(storage: DatabaseStorage) -> list[list[int]]:
    """Per committed transaction, the rows each statement that wrote a stored rights table wrote, in order."""
    batches: list[list[int]] = [[]]
    engine = storage._host.engine.sync_engine
    stored = ("vfs_rights_spans", "vfs_rights_roads", "vfs_rights_span_state")

    def after(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        head = statement.lstrip().split("(", 1)[0]
        rows = len(parameters) if many else int(cursor.rowcount)
        if rows > 0 and statement.lstrip().startswith(("INSERT", "DELETE")) and any(name in head for name in stored):
            batches[-1].append(rows)

    def commit(conn: Any) -> None:
        if batches[-1]:
            batches.append([])

    event.listen(engine, "after_cursor_execute", after)
    event.listen(engine, "commit", commit)
    return batches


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


# A seek of the roads' primary key on SQLite, on at least the caller's key and the parent path.
_SQLITE_ROADS_KEY = (
    "SEARCH vfs_rights_roads USING PRIMARY KEY (principal_id=? AND stamp=? AND keeps_folders=? AND parent_path=?"
)


async def _road_seeks(storage: DatabaseStorage, sql: str, parameters: Any) -> list[str]:
    """How each read of ``vfs_rights_roads`` in *sql* is planned: ``primary key`` for a seek of it filtering nothing.

    SQLite reports its query plan; Postgres runs the statement and reports each roads node's index and the rows
    its filter removed.
    """
    async with storage._host.engine.connect() as connection:
        if storage._host.profile.name == "sqlite":
            plan = [str(row[-1]) for row in await connection.exec_driver_sql(f"EXPLAIN QUERY PLAN {sql}", parameters)]
            roads = [line for line in plan if "vfs_rights_roads" in line]
            return ["primary key" if line.startswith(_SQLITE_ROADS_KEY) else line for line in roads]
        explained = await connection.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, parameters)
        document = explained.scalar_one()
    nodes = [(json.loads(document) if isinstance(document, str) else document)[0]["Plan"]]
    found: list[str] = []
    while nodes:
        node = nodes.pop()
        nodes.extend(node.get("Plans", []))
        if node.get("Relation Name") == "vfs_rights_roads":
            index = node.get("Index Name") or next((sub.get("Index Name") for sub in node.get("Plans", [])), None)
            removed = node.get("Rows Removed by Filter", 0)
            found.append("primary key" if index == "vfs_rights_roads_pkey" and not removed else f"{index} {removed}")
    return found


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
