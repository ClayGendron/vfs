"""A fresh schema per test on the real-engine legs.

vfs's table names are fixed, so a running server isolates two mounts by
schema. Each engine-leg test gets its own uniquely named schema, created
before the backend's first touch and dropped (with every table in it)
after. That keeps the legs reentrant: concurrent runs against one server
never tear each other down.

    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await storage.mkdir(path=Path("/docs"))

    with server_schema("VFS_TEST_POSTGRES_URL") as (url, schema):   # a caller that owns its own loop
        ...

On Postgres a schema is a schema. Names are lowercase ascii and digits,
so none needs quoting.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager, contextmanager
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.storage.backends.postgres import PostgresStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

    from sqlalchemy.ext.asyncio import AsyncConnection

    from vfs.storage.backends.database import DatabaseStorage

# Per dialect: the statement that makes a schema, and the one that removes it.
_SCHEMA_DDL: dict[str, tuple[str, str]] = {
    "postgresql": ("CREATE SCHEMA {schema}", "DROP SCHEMA {schema} CASCADE"),
}


# ---------------------------------------------------------------------------
# Per-test schemas
# ---------------------------------------------------------------------------


# One leg per server engine, each marked so an unset URL deselects it.
ENGINE_LEGS = [
    pytest.param("VFS_TEST_POSTGRES_URL", marks=pytest.mark.postgres, id="postgres"),
]

# Each server driver as a leg of its own, for a case whose outcome rests on what a driver reports.
DRIVER_LEGS = [
    *ENGINE_LEGS,
    pytest.param("VFS_TEST_POSTGRES_PSYCOPG_URL", marks=pytest.mark.postgres_psycopg, id="psycopg"),
]


@asynccontextmanager
async def server_storage(env_var: str, **options: Any) -> AsyncIterator[PostgresStorage]:
    """A backend on the server named by *env_var*, in a schema of its own.

    Skips when *env_var* is unset. *options* pass through to
    :class:`PostgresStorage`, the one server engine. Teardown closes the
    backend, then drops the schema and everything in it.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    schema = f"vfs_t_{uuid4().hex[:12]}"
    await _apply(url, schema, create=True)
    storage = PostgresStorage(url=url, schema=schema, **options)
    try:
        yield storage
    finally:
        await storage.close()
        await _apply(url, schema, create=False)


@contextmanager
def server_schema(env_var: str) -> Iterator[tuple[str, str]]:
    """A schema of its own on the server named by *env_var*, for a caller that owns its loop.

    Skips when *env_var* is unset. Yields the URL and the schema name; the
    caller builds and closes its own backend on whatever loop it runs. Each
    schema statement runs under its own ``asyncio.run`` on a short-lived
    engine, so nothing here binds to the caller's loop.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    schema = f"vfs_t_{uuid4().hex[:12]}"
    asyncio.run(_apply(url, schema, create=True))
    try:
        yield url, schema
    finally:
        asyncio.run(_apply(url, schema, create=False))


def sibling(env_var: str, storage: DatabaseStorage, **options: Any) -> PostgresStorage:
    """A rival handle on *storage*'s own schema — a second process on the same mount."""
    return PostgresStorage(url=os.environ[env_var], schema=storage._host.tables.entry.schema, **options)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _apply(url: str, schema: str, *, create: bool) -> None:
    """Create or drop *schema* on the server at *url*, on a short-lived engine."""
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await _run(conn, schema, create=create)
    finally:
        await engine.dispose()


async def _run(conn: AsyncConnection, schema: str, *, create: bool) -> None:
    """The dialect's schema statement."""
    make, remove = _SCHEMA_DDL[conn.dialect.name]
    await conn.execute(text((make if create else remove).format(schema=schema)))
