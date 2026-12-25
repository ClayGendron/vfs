"""What a pass does today when the server refuses a connection after first touch, just before the publish.

The refusal is stood in for: ``asyncpg.connect`` raises asyncpg's own exception, as it does for a real one.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import asyncpg
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import Authority, Entry, PostgresStorage
from vfs.storage.backends.database import maintenance

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
REFUSALS = {
    "The server is starting up": asyncpg.exceptions.CannotConnectNowError("the database system is starting up"),
    "The role may no longer connect": asyncpg.exceptions.InsufficientPrivilegeError("permission denied for database"),
}


async def tried(title: str, refusal: Exception) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=URL, schema=schema)
    real, seam = asyncpg.connect, maintenance.seam

    async def refuse(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        raise refusal

    async def at(name: str) -> None:
        if name == "rebuild:before-publish":
            await storage._host.engine.dispose()
            asyncpg.connect = refuse
        await seam(name)

    print(f"\n## {title}\n")
    try:
        written = await storage.write(entries=[Entry(path="/a.md", content="ZEBRA\n")], authority=Authority.system())
        assert written.success
        maintenance.seam = at
        try:
            built = await storage.rebuild()
            print(f"- answered, success={built.success}")
        except Exception as exc:
            print(f"- RAISED {type(exc).__name__}: {exc}")
            print(f"- a SQLAlchemyError or an OSError: {isinstance(exc, (SQLAlchemyError, OSError))}")
            print(f"- quotes the file: {'ZEBRA' in str(exc)}")
        finally:
            asyncpg.connect, maintenance.seam = real, seam
        state = storage._host.tables.index_state
        async with storage._host.engine.connect() as conn:
            holder = (await conn.execute(select(state.c.lease_holder))).scalar()
        print(f"- the lease is still held: {holder is not None}")
    finally:
        await storage.close()
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await engine.dispose()


async def main() -> None:
    print("# What a connection refused in the middle of a pass does\n")
    print("Output of this probe with `src/` as at `0b0dbfda`, on Postgres 16 with asyncpg.")
    for title, refusal in REFUSALS.items():
        await tried(title, refusal)


asyncio.run(main())
