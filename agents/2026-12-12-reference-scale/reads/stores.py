"""Fresh private stores with the same VFS storage seam on either engine."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable

CALLER = Authority.of(Principal("reader"))
SYSTEM = Authority.system()
TARGET = "/scope/marker.md"
WORD = "needle"
GLOB = ("/scope/**",)


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(row) + "\n")
    sys.stdout.flush()


@asynccontextmanager
async def store(engine: str) -> AsyncIterator[DatabaseStorage]:
    """Use a new schema on a disposable PostgreSQL database or an on-disk temporary SQLite file."""
    opts: dict[str, Any] = {
        "posture": "none",
        "grep_wall_seconds": 300,
        "search_wall_seconds": 300,
        "glob_wall_seconds": 300,
    }
    if engine == "sqlite":
        with tempfile.TemporaryDirectory() as tmp:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/read.db", **opts)
            try:
                yield storage
            finally:
                await storage.close()
        return
    url = os.environ["READS_URL"]
    schema = "probe_" + uuid.uuid4().hex
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(CreateSchema(schema))
    try:
        settings = {"max_parallel_workers_per_gather": "0"}
        storage = DatabaseStorage(
            url=url, schema=schema, engine_arguments={"connect_args": {"server_settings": settings}}, **opts
        )
        try:
            yield storage
        finally:
            await storage.close()
    finally:
        async with admin.begin() as conn:
            await conn.execute(DropSchema(schema, cascade=True))
        await admin.dispose()


async def must(request: Awaitable[Any]) -> Any:
    result = await request
    assert result.success, result.errors
    return result


async def write(storage: DatabaseStorage, files: dict[str, str]) -> None:
    await must(
        storage.write(
            entries=[Entry(path=Path(p), content=t) for p, t in files.items()], parents=True, authority=SYSTEM
        )
    )


async def grant(storage: DatabaseStorage, path: str, principal: str = "reader") -> None:
    await must(storage.grant(path=Path(path), principal=principal, level="read", authority=SYSTEM))
