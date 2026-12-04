"""Count engine builds per storage, and session-setting statements per connection and per verb call.

Run from the repository root:

    uv run python agents/2026-11-21-a-storage-owns-its-engine-well/probe-01-engine-builds-and-setting-statements.py

The Postgres leg runs when VFS_PROBE_POSTGRES_URL is set; it makes one schema named probe_<hex> and drops it.
On SQLite every statement is counted at the driver, ``ClosingCursor.execute``, which a checkout listener's raw cursor
and a verb's both reach. On Postgres statements are counted at two layers: SQLAlchemy's cursor events, and on Postgres, asyncpg's own ``Connection.execute`` (the simple-query path a
transaction's BEGIN and ROLLBACK take) and ``_get_statement`` (a prepare, which is a round trip when not cached).
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from collections import Counter
from uuid import uuid4

import asyncpg
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import core as core_module
from vfs.storage.backends.database.drivers import ClosingCursor

BUILDS: Counter[str] = Counter()
_real_create = core_module.create_async_engine


def _counting_create(url, **kwargs):  # noqa: ANN001, ANN003, ANN202
    BUILDS[str(url).split(":", 1)[0]] += 1
    return _real_create(url, **kwargs)


core_module.create_async_engine = _counting_create


class _Spy:
    """Counts statements sent through SQLAlchemy and asyncpg while ``on`` is set."""

    def __init__(self) -> None:
        self.on = False
        self.seen: Counter[str] = Counter()

    def note(self, statement: str) -> None:
        if self.on:
            head = " ".join(statement.split())[:60]
            self.seen[head] += 1


SPY = _Spy()
_real_pg_execute = asyncpg.connection.Connection.execute
_real_get_statement = asyncpg.connection.Connection._get_statement


async def _pg_execute(self, query, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN202
    SPY.note(f"asyncpg.execute: {query}")
    return await _real_pg_execute(self, query, *args, **kwargs)


async def _pg_get_statement(self, query, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN202
    cached = self._stmt_cache.get((query, kwargs.get("record_class"), bool(kwargs.get("ignore_custom_codec"))))
    SPY.note(f"asyncpg.{'cached' if cached is not None else 'prepare'}: {query}")
    return await _real_get_statement(self, query, *args, **kwargs)


_real_closing_execute = ClosingCursor.execute


def _closing_execute(self, statement, *args):  # noqa: ANN001, ANN002, ANN202
    SPY.note(statement)
    return _real_closing_execute(self, statement, *args)


ClosingCursor.execute = _closing_execute
asyncpg.connection.Connection.execute = _pg_execute
asyncpg.connection.Connection._get_statement = _pg_get_statement


def _watch(storage: DatabaseStorage, connects: list[int]) -> None:
    sync = storage.engine.sync_engine
    event.listen(sync, "connect", lambda *_: connects.append(1))
    if sync.dialect.name != "sqlite":
        event.listen(sync, "before_cursor_execute", lambda _c, _cur, statement, *_: SPY.note(statement))


def _settings(seen: Counter[str]) -> int:
    marks = ("PRAGMA busy_timeout =", "PRAGMA synchronous", "PRAGMA case_sensitive", "PRAGMA mmap", "PRAGMA cache_size")
    marks += ("PRAGMA analysis_limit", "SELECT vec_version()")
    return sum(n for head, n in seen.items() if any(mark in head for mark in marks))


async def _leg(label: str, storage: DatabaseStorage) -> None:
    connects: list[int] = []
    _watch(storage, connects)
    assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success
    for round_ in (1, 2, 3):
        SPY.seen.clear()
        SPY.on = True
        result = await storage.stat(path=Path("/a.txt"))
        SPY.on = False
        assert result.success, result
        total = sum(SPY.seen.values())
        print(f"{label}: stat #{round_}: {total} statements, {_settings(SPY.seen)} of them session settings")
        if round_ == 2:
            for head, n in sorted(SPY.seen.items()):
                print(f"    {n} x {head}")
    print(f"{label}: connections opened over write + 3 stats: {len(connects)}")
    await storage.close()


async def main() -> None:
    BUILDS.clear()
    await _leg("sqlite in memory", DatabaseStorage(url="sqlite+aiosqlite://"))
    print(f"sqlite in memory: engines built for one storage: {BUILDS['sqlite+aiosqlite']}")
    BUILDS.clear()
    with tempfile.TemporaryDirectory() as directory:
        await _leg("sqlite file", DatabaseStorage(url=f"sqlite+aiosqlite:///{directory}/probe.db"))
    print(f"sqlite file: engines built for one storage: {BUILDS['sqlite+aiosqlite']}")
    url = os.environ.get("VFS_PROBE_POSTGRES_URL")
    if url is None:
        print("postgres: skipped, VFS_PROBE_POSTGRES_URL unset")
        return
    schema = f"probe_{uuid4().hex[:12]}"
    admin = create_async_engine(url)
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        BUILDS.clear()
        await _leg("postgres 19", DatabaseStorage(url=url, schema=schema))
        print(f"postgres 19: engines built for one storage: {BUILDS['postgresql+asyncpg']}")
        BUILDS.clear()
        a = DatabaseStorage(url=url, schema=schema)
        b = DatabaseStorage(url=url, schema=schema)
        print(
            f"postgres 19: two storages on one database: {BUILDS['postgresql+asyncpg']} engines, pools shared: "
            f"{a.engine.sync_engine.pool is b.engine.sync_engine.pool}"
        )
        await a.close()
        await b.close()
    finally:
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await admin.dispose()


asyncio.run(asyncio.wait_for(main(), timeout=90))
