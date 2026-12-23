"""Create schema rq in rv_rights137 with a few real rows written through vfs, for cloning in SQL."""

from __future__ import annotations

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_rights137"
SYS = Authority.system()


async def main() -> None:
    eng = create_async_engine(PG)
    async with eng.begin() as c:
        await c.execute(text("DROP SCHEMA IF EXISTS rq CASCADE"))
        await c.execute(text("CREATE SCHEMA rq"))
    await eng.dispose()
    s = PostgresStorage(url=PG, schema="rq")
    try:
        r = await s.write(entries=[Entry(path=Path("/seed/a/f.txt"), content="hello")], parents=True, authority=SYS)
        print(r.success)
    finally:
        await s.close()


asyncio.run(main())
