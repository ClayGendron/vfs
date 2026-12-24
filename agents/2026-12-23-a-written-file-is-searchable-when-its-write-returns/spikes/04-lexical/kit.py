"""The throwaway databases: opened with vfs's own SQLite settings or on Postgres, and the write-ahead bytes they log."""

from __future__ import annotations

import os

from common import SCRATCH
from shapes import SHAPES, metadata
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from vfs.storage.backends.database.dialects import profile_for

POSTGRES = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_04"
FILE = SCRATCH / "tier.db"


async def opened(kind: str, shapes: tuple[str, ...]) -> AsyncEngine:
    """A one-connection engine over a fresh database holding only *shapes*."""
    if kind == "sqlite":
        for suffix in ("", "-wal", "-shm"):
            FILE.with_name(FILE.name + suffix).unlink(missing_ok=True)
        engine = create_async_engine(f"sqlite+aiosqlite:///{FILE}", pool_size=1, max_overflow=0)
        profile = profile_for("sqlite")

        @event.listens_for(engine.sync_engine, "connect")
        def _settings(connection, _record) -> None:
            cursor = connection.cursor()
            for statement in (*profile.file_settings, *profile.session_settings, "PRAGMA wal_autocheckpoint = 0"):
                cursor.execute(statement)
            cursor.close()
    else:
        engine = create_async_engine(POSTGRES, pool_size=1, max_overflow=0)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.drop_all)
        for shape in shapes:
            await connection.run_sync(lambda c, table=SHAPES[shape]: table.create(c))
    return engine


async def wal_of(kind: str, session: AsyncSession) -> dict[str, int]:
    """Cumulative WAL: the file's length on SQLite, the session's own backend's counters on Postgres."""
    if kind == "sqlite":
        return {"wal_bytes": os.path.getsize(f"{FILE}-wal") if os.path.exists(f"{FILE}-wal") else 0}
    await session.execute(text("select pg_stat_force_next_flush()"))
    await session.commit()
    row = (await session.execute(text("select * from pg_stat_get_backend_wal(pg_backend_pid())"))).mappings().one()
    out = {k: int(row[k]) for k in ("wal_bytes", "wal_records", "wal_fpi")}
    await session.commit()
    return out
