"""Two places psycopg 3 answers differently from asyncpg under SQLAlchemy 2.0, outside the bulk insert.

1. The rowcount of a multi-row ``INSERT … ON CONFLICT``, the statement
   the kernel store's ``upsert_rows`` sums, with and without the
   ``preserve_rowcount`` execution option, beside an UPDATE and a DELETE.
2. The exception a refused connect reaches vfs as: wrapped or not, and
   whether it carries a SQLSTATE.

Makes one schema and drops it. Run from the repository root with
psycopg installed into the environment:

    uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import Column, Integer, MetaData, String, Table, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import create_async_engine

BASE = "localhost:54320/vfs_bulk"
SCHEMA = "vfs_probe_rowcount"
TABLE = Table("t", MetaData(schema=SCHEMA), Column("k", Integer, primary_key=True), Column("v", String))


async def rowcounts(driver: str) -> None:
    engine = create_async_engine(f"postgresql+{driver}://vfs:vfs@{BASE}")
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
            await conn.run_sync(TABLE.metadata.create_all)
            fresh = insert(TABLE).values([{"k": i, "v": "a"} for i in range(5)])
            plain = await conn.execute(fresh.on_conflict_do_nothing(index_elements=["k"]))
            again = insert(TABLE).values([{"k": i, "v": "b"} for i in range(3, 8)])
            upsert = await conn.execute(again.on_conflict_do_update(index_elements=["k"], set_={"v": again.excluded.v}))
            kept = (
                insert(TABLE)
                .values([{"k": 100, "v": "a"}, {"k": 101, "v": "a"}])
                .on_conflict_do_nothing(index_elements=["k"])
            )
            preserved = await conn.execute(kept.execution_options(preserve_rowcount=True))
            updated = await conn.execute(text(f"UPDATE {SCHEMA}.t SET v = 'c' WHERE k < 4"))
            deleted = await conn.execute(TABLE.delete().where(TABLE.c.k > 5))
            print(
                f"{driver}: insert on conflict do nothing (5 new) {plain.rowcount}; upsert (5 rows) {upsert.rowcount};"
                f" insert with preserve_rowcount (2 new) {preserved.rowcount}; update (4) {updated.rowcount}; delete (4) {deleted.rowcount}"
            )
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await engine.dispose()


async def refused_connect(driver: str) -> None:
    engine = create_async_engine(f"postgresql+{driver}://vfs:not-the-password@{BASE}")
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        origin = getattr(exc, "orig", None)
        carrier = origin if origin is not None else exc
        print(
            f"{driver}: refused connect raises {type(exc).__module__}.{type(exc).__name__};"
            f" wrapped={origin is not None}; sqlstate={getattr(carrier, 'sqlstate', None)}"
        )
    finally:
        await engine.dispose()


async def main() -> int:
    for driver in ("asyncpg", "psycopg"):
        await rowcounts(driver)
    for driver in ("asyncpg", "psycopg"):
        await refused_connect(driver)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
