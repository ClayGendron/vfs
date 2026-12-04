"""A Postgres backend ended under each driver: what SQLAlchemy flags and what the dialect says with no connection.

Two cuts per driver, on plain SQLAlchemy engines: the backend ended while
the connection is idle, then a statement sent; and the backend ended while
a statement is in flight. For each, the exception class, the driver's
class under it, ``connection_invalidated``, and
``dialect.is_disconnect(orig, None, None)``, the no-connection check a
classifier falls back to. Ends only its own backends; makes nothing.

    uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

BASE = "vfs:vfs@localhost:54320/vfs_bulk"


def verdict(engine: AsyncEngine, exc: BaseException) -> str:
    origin: Any = getattr(exc, "orig", None)
    flagged = getattr(exc, "connection_invalidated", None)
    without = engine.dialect.is_disconnect(origin, None, None) if isinstance(origin, Exception) else None
    return (
        f"{type(exc).__name__} over {type(origin).__module__}.{type(origin).__name__};"
        f" connection_invalidated={flagged}; is_disconnect(orig, None, None)={without}"
    )


async def idle(engine: AsyncEngine, killer: AsyncEngine) -> str:
    async with engine.connect() as connection:
        pid = (await connection.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        await connection.commit()
        async with killer.connect() as other:
            await other.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
        await asyncio.sleep(0.2)
        try:
            await connection.execute(text("SELECT 1"))
        except DBAPIError as exc:
            return verdict(engine, exc)
    return "no error"


async def in_flight(engine: AsyncEngine, killer: AsyncEngine) -> str:
    async with engine.connect() as connection:
        pid = (await connection.execute(text("SELECT pg_backend_pid()"))).scalar_one()

        async def end_it() -> None:
            await asyncio.sleep(0.3)
            async with killer.connect() as other:
                await other.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})

        task = asyncio.create_task(end_it())
        try:
            await connection.execute(text("SELECT pg_sleep(5)"))
        except DBAPIError as exc:
            return verdict(engine, exc)
        finally:
            await task
    return "no error"


async def main() -> int:
    killer = create_async_engine(f"postgresql+asyncpg://{BASE}")
    try:
        for driver in ("asyncpg", "psycopg"):
            engine = create_async_engine(f"postgresql+{driver}://{BASE}")
            try:
                print(f"{driver}, ended while idle: {await idle(engine, killer)}")
                print(f"{driver}, ended in flight: {await in_flight(engine, killer)}")
            finally:
                await engine.dispose()
    finally:
        await killer.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
