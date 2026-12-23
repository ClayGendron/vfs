"""What a commit does once its aiosqlite connection is closed; SQLAlchemy and aiosqlite alone, no vfs.

Run from the root of the repository; README.md beside this file says how to put another SQLAlchemy release first:

    uv run --no-sync python agents/2026-12-23-vfs-runs-on-sqlalchemy-2-1/probes/p01_a_commit_on_a_closed_connection.py
"""

from __future__ import annotations

import asyncio
import pathlib
import tempfile

import sqlalchemy
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


async def _report_rows(engine: AsyncEngine, label: str) -> None:
    try:
        async with engine.connect() as connection:
            print(label, "rows", (await connection.execute(text("SELECT count(*) FROM t"))).scalar_one())
    except Exception as exc:
        print(label, "raised", type(exc).__name__, str(exc).splitlines()[0])


async def main() -> None:
    print("SQLAlchemy", sqlalchemy.__version__)
    with tempfile.TemporaryDirectory() as folder:
        engine = create_async_engine(f"sqlite+aiosqlite:///{pathlib.Path(folder) / 'probe.db'}")
        async with engine.begin() as connection:
            await connection.execute(text("CREATE TABLE t (x INTEGER)"))
        try:
            async with engine.connect() as connection:
                await connection.execute(text("INSERT INTO t VALUES (1)"))
                raw = await connection.get_raw_connection()
                await raw.driver_connection.close()
                await connection.commit()
                print("commit returned")
        except Exception as exc:
            print("commit raised", type(exc).__name__, str(exc).splitlines()[0])
        await _report_rows(engine, "next checkout:")
        await _report_rows(engine, "the one after:")
        await engine.dispose()


asyncio.run(main())
