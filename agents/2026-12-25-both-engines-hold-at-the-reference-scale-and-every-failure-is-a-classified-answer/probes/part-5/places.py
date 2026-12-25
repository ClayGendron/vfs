"""The places the probes of part 5 run on: a new SQLite file, and a new Postgres schema that is dropped at the end."""

from __future__ import annotations

import contextlib
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import SQLiteStorage
from vfs.storage.backends.postgres import PostgresStorage

SERVER = "postgresql+{}://vfs:vfs@localhost:15416/vfs"
ENGINES = ("sqlite", "asyncpg", "psycopg")


@contextlib.asynccontextmanager
async def place(engine: str) -> AsyncIterator[Any]:
    """Yield a maker of storages that all name one database."""
    if engine == "sqlite":
        with tempfile.TemporaryDirectory() as folder:
            yield lambda **options: SQLiteStorage(path=str(Path(folder) / "one.db"), **options)
        return
    url, schema = SERVER.format(engine), f"vfs_p_{uuid4().hex[:8]}"
    admin = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        yield lambda **options: PostgresStorage(url=url, schema=schema, **options)
    finally:
        async with admin.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await admin.dispose()
