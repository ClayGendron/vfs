"""A bench, never a test: the wall time of one 10,000-file write on asyncpg (COPY) and on psycopg 3 (Core), same server.

The figure is recorded in the review as a bench reading on one machine,
beside the operation counts; nothing here may become a test assertion.
The psycopg run pins the Postgres profile's bulk_insert to "core", the
mode the spec takes there. Each driver writes into a fresh schema, three
rounds, and the median is printed.

    uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import dataclasses
import statistics
import sys
import time
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import dialects
from vfs.storage.backends.postgres import PostgresStorage

BASE = "vfs:vfs@localhost:54320/vfs_bulk"
FILES = 10_000
ROUNDS = 3


async def schema(url: str, name: str, *, create: bool) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {name}" if create else f"DROP SCHEMA {name} CASCADE"))
    finally:
        await engine.dispose()


async def one_round(url: str) -> float:
    name = f"vfs_bench_{uuid4().hex[:10]}"
    await schema(url, name, create=True)
    storage = PostgresStorage(url=url, schema=name, embedder=HashEmbeddingProvider())
    try:
        assert (await storage.mkdir(path=Path("/warm"))).success
        entries = [
            Entry(path=Path(f"/lake/d{i // 500:02}/r{i:05}.json"), content=f'{{"n": {i}, "w": "needle"}}')
            for i in range(FILES)
        ]
        start = time.perf_counter()
        result = await storage.write(entries=entries, parents=True)
        elapsed = time.perf_counter() - start
        assert result.success, result.errors
        return elapsed
    finally:
        await storage.close()
        await schema(url, name, create=False)


async def main() -> int:
    for driver, mode in (("asyncpg", "copy"), ("psycopg", "core")):
        dialects.PROFILES["postgresql"] = dataclasses.replace(dialects.POSTGRESQL, bulk_insert=mode)
        times = [await one_round(f"postgresql+{driver}://{BASE}") for _ in range(ROUNDS)]
        print(
            f"{driver} ({mode}): median {statistics.median(times):.2f} s over {ROUNDS} rounds {[round(t, 2) for t in times]}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
