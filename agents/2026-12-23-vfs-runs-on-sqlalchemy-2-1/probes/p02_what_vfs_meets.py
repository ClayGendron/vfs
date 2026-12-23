"""Whether a vfs engine core opens a SQLite connection, and how SQLAlchemy and vfs read two database URLs.

Run from the root of the repository; README.md beside this file says how to put another SQLAlchemy release first:

    uv run --no-sync python agents/2026-12-23-vfs-runs-on-sqlalchemy-2-1/probes/p02_what_vfs_meets.py
"""

from __future__ import annotations

import asyncio
import pathlib
import tempfile

import sqlalchemy
from sqlalchemy import text
from sqlalchemy.engine import make_url

from vfs.storage.backends.database.core import EngineCore
from vfs.url import kernel_from_url


async def main() -> None:
    print("SQLAlchemy", sqlalchemy.__version__)
    with tempfile.TemporaryDirectory() as folder:
        for vector in (True, False):
            url = f"sqlite+aiosqlite:///{pathlib.Path(folder) / f'{vector}.db'}"
            core = EngineCore(url=url, vector=vector)
            try:
                async with core.engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                print(f"vector={vector}: opened")
            except Exception as exc:
                print(f"vector={vector}: raised", type(exc).__name__, str(exc).splitlines()[0])
            await core.close()
    print("escaped path:", make_url("sqlite+aiosqlite:////data/a%3Fb.db").database)
    print("bare postgresql driver:", make_url("postgresql://host/db").get_driver_name())
    try:
        kernel = kernel_from_url("postgresql://host/db")
    except ValueError as exc:
        print("kernel_from_url: refused,", exc)
    else:
        print("kernel_from_url: accepted")
        await kernel.close()


asyncio.run(main())
