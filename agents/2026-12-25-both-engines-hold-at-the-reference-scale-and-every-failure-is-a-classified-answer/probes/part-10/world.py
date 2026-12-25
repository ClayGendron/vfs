"""What the part's probes share: a store on either engine, rows laid down in bulk, and the work a call or a statement did.

Work is counted, never timed. On SQLite it is virtual-machine steps, by the progress handler. On Postgres it is
the entry rows visited and the blocks touched, read by running each recorded statement again under
``EXPLAIN (ANALYZE, BUFFERS)`` with the settings of a partial read. A Postgres store takes a schema of its own and
drops it.
"""

from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path as OsPath
from uuid import uuid4

sys.path.insert(0, str(OsPath(__file__).resolve().parents[4]))

from sqlalchemy import Column, Computed, Index, SmallInteger, event, insert, select, text
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from vfs.authority import Authority, Principal
from vfs.models.rows import _on_side
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.grants import LEVEL_RANK

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
STEP = 20
TICKS = [0]
SLASHES = "CASE WHEN path = '/' THEN 0 ELSE length(path) - length(replace(path, '/', '')) END"


def decided_schema(storage) -> None:
    """The schema the part decides: ``depth``, and three indexes that hold the live rows alone."""
    table = storage._host.tables.entry
    if "depth" in table.c:
        return
    table.append_column(Column("depth", SmallInteger, Computed(SLASHES, persisted=True), nullable=False))
    live = _on_side(trashed=False)
    Index("ix_vfs_entries_live_depth_path", table.c.depth, table.c.path, **live)
    Index("ix_vfs_entries_live_everyone_path", table.c.everyone_level, table.c.path, **live)
    Index("ix_vfs_entries_live_owner_path", table.c.owner_id, table.c.path, **live)


@contextlib.asynccontextmanager
async def store(engine: str, *, decided: bool = False):
    if engine == "sqlite":
        with tempfile.TemporaryDirectory() as folder:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/t.db")
            if decided:
                decided_schema(storage)

            def tick() -> int:
                TICKS[0] += 1
                return 0

            @event.listens_for(storage.engine.sync_engine, "connect")
            def counted(connection, _):
                connection.run_async(lambda driver: driver.set_progress_handler(tick, STEP))

            try:
                await storage.first_touch()
                yield storage
            finally:
                await storage.close()
        return
    schema = f"vfs_p_{uuid4().hex[:8]}"
    admin = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    if decided:
        decided_schema(storage)
    try:
        await storage.first_touch()
        yield storage
    finally:
        await storage.close()
        async with admin.connect() as connection:
            await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


def ok(answer):
    assert answer.success, answer.error_message
    return answer


async def bulk(storage, parent: str, names, *, owner="sys", level="none", deleted=False, kind="file") -> None:
    """One row per name beneath the live directory *parent*; deleted rows may repeat a name."""
    await storage._host.settle_statistics()
    table, now = storage._host.tables.entry, datetime.now(UTC)
    async with storage._host.engine.begin() as connection:
        under = (
            await connection.execute(select(table.c.entry_id).where(table.c.path == parent, table.c.deleted_at.is_(None)))
        ).scalar_one()
        top = (await connection.execute(text(f"SELECT max(id) FROM {table.fullname}"))).scalar_one()
        rows = []
        for at, name in enumerate(names):
            ident = str(ULID())
            row = {
                "entry_id": ident,
                "parent_id": under,
                "path": ("" if parent == "/" else parent) + "/" + name,
                "name": name,
                "kind": kind,
                "version": 1,
                "body_version": 1,
                "content_hash": "0" * 64,
                "ext": "txt",
                "size_bytes": 1,
                "lines": 1,
                "owner_id": owner,
                "everyone_level": LEVEL_RANK[level],
                "created_at": now,
                "updated_at": now,
                "chunked": True,
                "encoded": True,
            }
            if deleted:
                row |= {"deleted_at": now, "trash_root_id": ident, "name_generation": top + 1_000_000 + at}
            rows.append(row)
        for at in range(0, len(rows), 2_000):
            await connection.execute(insert(table), rows[at : at + 2_000])


async def analyze(storage) -> None:
    async with storage._host.engine.begin() as connection:
        if storage._host.engine.dialect.name == "sqlite":
            await connection.execute(text("ANALYZE"))
            return
        for table in storage._host.tables.metadata.sorted_tables:
            await connection.execute(text(f"ANALYZE {table.fullname}"))


def visited(plan) -> tuple[int, int, list[str]]:
    """Entry rows a plan's scans visited, the blocks it touched, and the indexes its entry scans read."""
    rows, names = 0, []

    def walk(node):
        nonlocal rows
        if ("Scan" in node["Node Type"] and node.get("Relation Name") == "vfs_entries") or node[
            "Node Type"
        ] == "Bitmap Index Scan":
            seen = node["Actual Rows"] + node.get("Rows Removed by Filter", 0)
            rows += (seen + node.get("Rows Removed by Index Recheck", 0)) * node["Actual Loops"]
            names.append(node.get("Index Name", node["Node Type"]))
        for child in node.get("Plans", []):
            walk(child)

    walk(plan)
    return rows, plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0), names


@contextlib.contextmanager
def recorded(storage):
    seen: list[tuple[str, object]] = []

    def note(_connection, _cursor, statement, parameters, _context, _many):
        seen.append((statement, parameters))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", note)


async def work_of(storage, seen, steps: int) -> tuple[int, ...]:
    """The work of the recorded statements: ``(steps,)`` on SQLite, ``(rows visited, blocks)`` on Postgres."""
    if storage._host.engine.dialect.name == "sqlite":
        return (steps,)
    rows = blocks = 0
    async with storage._host.engine.connect() as connection:
        await connection.exec_driver_sql(
            "SELECT set_config('jit','off',true), set_config('plan_cache_mode','force_custom_plan',true)"
        )
        for statement, parameters in seen:
            if statement.lstrip().upper().startswith(("SELECT", "WITH")) and "vfs_" in statement:
                raw = (
                    await connection.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters)
                ).scalar_one()
                found = visited((raw if isinstance(raw, list) else json.loads(raw))[0]["Plan"])
                rows, blocks = rows + found[0], blocks + found[1]
    return rows, blocks


async def cost(storage, call) -> tuple[object, int, tuple[int, ...]]:
    """One warm call's answer, how many statements it issued, and their work."""
    ok(await call())
    with recorded(storage) as seen:
        TICKS[0] = 0
        answer = ok(await call())
        steps = TICKS[0] * STEP
    return answer, len(seen), await work_of(storage, seen, steps)
