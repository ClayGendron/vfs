"""What one 10,000-file write copies on asyncpg, on dev's code: each COPY's table, record count and column count.

Patches ``copy_records_to_table`` on the class of the driver connection
one ``get_raw_connection()`` returns, the way decision 16 says its test
will, and prints each COPY beside the content table's own column count
and the bound decision 16 asserts, ``parameter_budget // len(columns)``.

    PROBE_URL=postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_bulk uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import os
import sys
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ.get("PROBE_URL", "postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_bulk")


async def schema(name: str, *, create: bool) -> None:
    engine = create_async_engine(URL)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {name}" if create else f"DROP SCHEMA {name} CASCADE"))
    finally:
        await engine.dispose()


async def main() -> int:
    name = f"vfs_probe_{uuid4().hex[:10]}"
    await schema(name, create=True)
    storage = PostgresStorage(url=URL, schema=name, embedder=HashEmbeddingProvider())
    copies: list[tuple[str, int, int]] = []
    try:
        assert (await storage.mkdir(path=Path("/warm"))).success
        async with storage._host.engine.connect() as conn:
            driver_class = type((await conn.get_raw_connection()).driver_connection)
        original = driver_class.copy_records_to_table

        async def counted(self, table_name, *, records, columns, **options):  # noqa: ANN001, ANN202
            copies.append((table_name, len(records), len(columns)))
            return await original(self, table_name, records=records, columns=columns, **options)

        driver_class.copy_records_to_table = counted
        entries = [
            Entry(path=Path(f"/lake/d{i // 500:02}/r{i:05}.json"), content=f'{{"n": {i}, "w": "needle"}}')
            for i in range(10_000)
        ]
        result = await storage.write(entries=entries, parents=True)
        driver_class.copy_records_to_table = original
        print(f"driver class {driver_class.__module__}.{driver_class.__name__}; write success={result.success}")
        budget = storage._host.parameter_budget
        content = storage._host.tables.content
        bound = budget // len(content.columns)
        print(f"parameter_budget={budget}; content table columns={len(content.columns)}; decision 16's bound={bound}")
        for table_name, records, width in copies:
            print(f"  COPY {table_name}: records={records} columns copied={width} page cap={budget // width}")
        over = [c for c in copies if c[0] == content.name and c[1] > bound]
        print(f"content COPYs over decision 16's bound: {len(over)}")
    finally:
        await storage.close()
        await schema(name, create=False)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
