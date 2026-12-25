"""Send one keyed batch again while its answer is kept, and again once it has expired, and print what stands."""

from __future__ import annotations

import asyncio
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, SQLiteStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
LOADER = Authority.system()
PATHS = ("/t/same.md", "/t/changed.md", "/t/deleted.md")


async def show(fs: AsyncVirtualFileSystem, title: str, answer: object) -> None:
    print(f"{title}: {answer}".strip())
    for path in PATHS:
        found = await fs.read(path)
        print(f"  {path}: {found.rows[0].content if found.success else found.errors[0].kind}")


async def run(storage: SQLiteStorage | PostgresStorage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)

    async def load() -> object:
        batch = [Entry(path=path, content="from the export") for path in PATHS]
        return await fs.write(entries=batch, parents=True, request_key="t-0", authority=LOADER)

    await show(fs, "first send", await load())
    await fs.write(path="/t/changed.md", content="changed since", authority=LOADER)
    await fs.delete("/t/deleted.md", authority=LOADER)
    for hours in (23, 25):
        storage._replays._clock = lambda hours=hours: datetime.now(UTC) + timedelta(hours=hours)
        await show(fs, f"\nsent again, {hours} hours later by the storage's clock", await load())
    await fs.close()


async def main() -> None:
    print("## SQLite\n")
    with tempfile.TemporaryDirectory() as folder:
        await run(SQLiteStorage(path=str(Path(folder) / "load.db")))
    schema = f"vfs_p_{uuid4().hex[:8]}"
    engine = create_async_engine(URL)
    async with engine.begin() as connection:
        await connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        print("\n## Postgres 16\n")
        await run(PostgresStorage(url=URL, schema=schema))
    finally:
        async with engine.begin() as connection:
            await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
