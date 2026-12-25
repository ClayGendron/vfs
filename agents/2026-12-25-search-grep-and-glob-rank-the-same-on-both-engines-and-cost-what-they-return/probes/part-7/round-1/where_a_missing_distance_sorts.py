"""Where the vector leg's own statement puts a chunk that has no distance, on SQLite and Postgres 16.

A distance is missing where the stored vector or the query is all zeros. Forty one-line files, each with a stored
vector; ten of the forty vectors are then set to zeros in the store. `search._vector_leg` is not changed: the rows
of each statement it sends are recorded as they come back, and the windows are held low so that they fill.
"""

from __future__ import annotations

import asyncio
import math
import tempfile
import uuid
from pathlib import Path as DiskPath
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import search as sm

SYSTEM = Authority.system()
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
WINDOWS: list[tuple[int, str]] = []
real = sm._nearest


def missing(row: Any) -> bool:
    return row["distance"] is None or math.isnan(float(row["distance"]))


def recorded(rows: Any, depth: int) -> Any:
    kept = real(rows, depth)
    WINDOWS.append((depth, "".join("-" if missing(r) else "d" for r in rows)))
    return kept


sm._nearest = recorded


async def run(kind: str, home: str) -> None:
    print(f"\n## {kind}\n")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    embedder = HashEmbeddingProvider(16)
    if kind == "SQLite":
        storage: Any = SQLiteStorage(path=DiskPath(home) / "a.db", embedder=embedder, search_wall_seconds=600)
    else:
        admin = create_async_engine(PG)
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        storage = PostgresStorage(url=PG, schema=schema, embedder=embedder, search_wall_seconds=600)
    fs = AsyncVirtualFileSystem(storage=storage)
    files = [Entry(path=f"/f{i}.txt", content=f"lamp stone {i}\n") for i in range(40)]
    assert (await fs.write(files, authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    chunks = storage._host.tables.chunks
    async with storage._host.engine.begin() as conn:
        ids = list((await conn.execute(select(chunks.c.id).order_by(chunks.c.id).limit(10))).scalars())
        await conn.execute(update(chunks).where(chunks.c.id.in_(ids)).values(embedding=[0.0] * 16))
    sm.VECTOR_DEPTH_FACTOR = 1
    for floor in (20, 32, 100):
        sm.VECTOR_DEPTH_FLOOR = floor
        WINDOWS.clear()
        result = await fs.search("lamp", limit=20, ext=("txt",), authority=SYSTEM)
        print(f"- ten stored zeros, first window {floor}: {WINDOWS}, {result.legs['vector']['hits']} hits")
    sm.VECTOR_DEPTH_FLOOR = 5

    async def zeros(_query: str) -> list[float]:
        return [0.0] * 16

    embedder.embed_query = zeros  # type: ignore[method-assign]
    WINDOWS.clear()
    result = await fs.search("stone", limit=5, authority=SYSTEM)
    print(f"- a query of zeros, first window 5: {WINDOWS}, {result.legs['vector']['hits']} hits")
    await fs.close()
    if kind != "SQLite":
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


async def main() -> None:
    print("# Where a chunk without a distance sorts\n\nOutput of [where_a_missing_distance_sorts.py](where_a_missing_distance_sorts.py) at `0b0dbfda`, run on 2026-12-25. Each window is shown as the rows that came back in order: `d` has a distance and `-` has none.")
    with tempfile.TemporaryDirectory() as home:
        await run("SQLite", home)
        await run("Postgres 16", home)


asyncio.run(main())
