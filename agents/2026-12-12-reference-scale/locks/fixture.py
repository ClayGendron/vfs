"""Fresh disposable locks database schema or SQLite file per run. No shared application data."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from contextlib import asynccontextmanager
from pathlib import Path as LocalPath
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import asyncpg

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable


SYSTEM = Authority.system()
NAMED = Authority.of(Principal("member"))
ANONYMOUS = Authority.anonymous()
ACTORS = {"system": SYSTEM, "named": NAMED, "anonymous": ANONYMOUS}
A = Path("/d/a.txt")
B = Path("/d/b.txt")
X = Path("/e/x.txt")


def emit(*values: object) -> None:
    sys.stdout.write(" ".join(map(str, values)) + "\n")
    sys.stdout.flush()


def ensure(result: Any) -> Any:
    if not result.success:
        raise ValueError(result.errors)
    return result


def write(store: DatabaseStorage, path: str, content: str = "needle alpha", **kwargs: Any) -> Awaitable[Any]:
    return store.write(entries=[Entry(path=Path(path), content=content)], **kwargs)


@asynccontextmanager
async def fixture(engine: str, *, log: bool = False) -> AsyncIterator[tuple[DatabaseStorage, Any, str | None]]:
    with TemporaryDirectory() as temp:
        schema = None
        pg = None
        if engine == "postgres":
            db = os.environ.get("LOCK_DB", "locks")
            pg = await asyncpg.connect(database=db, timeout=5, command_timeout=10)
            observer = pg
            schema = "trace_" + uuid4().hex
            await observer.execute(f'CREATE SCHEMA "{schema}"')
            url = f"postgresql+asyncpg:///{db}"
        else:
            path = LocalPath(temp) / "base.sqlite"
            url = f"sqlite+aiosqlite:///{path}"
            observer = sqlite3.connect(path, isolation_level=None, timeout=0)
        settings = {"log_statement": "all", "client_min_messages": "log", "log_parameter_max_length": "0"}
        arguments = {"connect_args": {"server_settings": settings}} if log and schema else {}
        store = DatabaseStorage(url=url, schema=schema, engine_arguments=arguments)
        try:
            ensure(await store.first_touch())
            ensure(await store.write(entries=[Entry(path=p, content="needle alpha") for p in (A, B, X)], parents=True))
            await store._host.settle_statistics()
            yield store, observer, schema
        finally:
            await store.close()
            if pg is not None:
                await pg.execute(f'DROP SCHEMA "{schema}" CASCADE')
                await pg.close(timeout=5)
            else:
                observer.close()


def sqlite_busy(observer: Any) -> int:
    """Test the SQLite writer slot on a separate connection without queuing."""
    try:
        observer.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
            raise
        return 1
    observer.rollback()
    return 0


def run(coro: Awaitable[Any], seconds: int = 60) -> None:
    async def bounded() -> None:
        async with asyncio.timeout(seconds):
            await coro

    asyncio.run(bounded())
