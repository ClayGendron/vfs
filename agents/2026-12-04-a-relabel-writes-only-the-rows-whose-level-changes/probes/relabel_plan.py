"""The plan and the rows a relabel writes over a 10,000-row region on Postgres, half of it already at the new level.

Run from the repository root with a Postgres URL:

    uv run python agents/2026-12-04-a-relabel-writes-only-the-rows-whose-level-changes/probes/relabel_plan.py URL

It makes a schema of its own, writes 10,000 files under ``/r``, sets half of
them to read_write, then prints ``EXPLAIN (ANALYZE, BUFFERS)`` of the
relabel's open-range statement and its point statement, each in a
transaction rolled back, and drops the schema.
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.labels import _relabel_opens
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.grants import LEVEL_RANK, cover, pieces

SYSTEM = Authority.system()
FILES = 10_000


async def explain(storage: PostgresStorage, stmt: object) -> None:
    host = storage._host
    async with host.engine.connect() as conn:
        compiled = stmt.compile(dialect=conn.dialect, compile_kwargs={"render_postcompile": True})  # type: ignore[attr-defined]
        params = tuple(compiled.params[name] for name in compiled.positiontup)
        trans = await conn.begin()
        result = await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) " + str(compiled), params)
        for (line,) in result:
            print("   ", line)
        await trans.rollback()


async def main() -> None:
    url = sys.argv[1]
    schema = f"vfs_probe_{uuid.uuid4().hex[:10]}"
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=url, schema=schema, posture="read")
    try:
        entries = [Entry(path=Path(f"/r/f{n:05}.md"), content="x") for n in range(FILES)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        host = storage._host
        entry, rank = host.tables.entry, LEVEL_RANK["read_write"]
        async with host.engine.begin() as conn:
            await conn.execute(update(entry).where(entry.c.path < "/r/f05000.md").values(everyone_level=rank))
            await conn.execute(text(f"ANALYZE {schema}.vfs_entries"))
        found = pieces(cover("/r"))
        print("open ranges:", found.opens)
        await explain(storage, _relabel_opens(entry, host.profile, rank, found.opens))
        print("points:", found.points)
        await explain(
            storage,
            update(entry)
            .where(membership(entry.c.path, list(found.points), host.profile), entry.c.everyone_level != rank)
            .values(everyone_level=rank),
        )
    finally:
        await storage.close()
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


if __name__ == "__main__":
    asyncio.run(main())
