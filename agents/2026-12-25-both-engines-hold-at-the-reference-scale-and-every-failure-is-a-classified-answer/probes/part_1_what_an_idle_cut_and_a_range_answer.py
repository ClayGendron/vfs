"""An idle pooled connection ended by the server, on both drivers; and byte ranges on a UTF8 database as the control.

    timeout 90 uv run python part_1_what_an_idle_cut_and_a_range_answer.py
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.postgres import PostgresStorage

URL = make_url("postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")


async def as_owner(*statements: str) -> list[object]:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        out = [(await conn.execute(text(statement))).rowcount for statement in statements]
    await engine.dispose()
    return out


def shown(answer) -> str:
    return f"{answer.success} {[(str(e.kind), e.retryable, e.data) for e in answer.errors]}"


async def main() -> None:
    for driver in ("postgresql+asyncpg", "postgresql+psycopg"):
        tail = uuid4().hex[:8]
        role, schema = f"vfs_r_{tail}", f"vfs_p_{tail}"
        await as_owner(f"CREATE ROLE {role} LOGIN PASSWORD 'p'", f"CREATE SCHEMA {schema} AUTHORIZATION {role}")
        fs = AsyncVirtualFileSystem(
            storage=PostgresStorage(url=URL.set(drivername=driver, username=role, password="p"), schema=schema)
        )
        try:
            await fs.write(path="/a.txt", content="é" * 4000)
            for verb in ("read", "write"):
                ended = await as_owner(f"SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE usename = '{role}'")
                print(driver, "backends ended", ended)
                for i in range(3):
                    call = fs.read("/a.txt") if verb == "read" else fs.write(path="/b.txt", content=str(i))
                    print(driver, verb, i, shown(await call))
            for window in ((0, 3), (1, 3), (0, 4)):
                print(driver, "UTF8 range", window, shown(await fs.read("/a.txt", range=window)))
        finally:
            await fs.close()
            await as_owner(f"DROP SCHEMA {schema} CASCADE", f"DROP OWNED BY {role}", f"DROP ROLE {role}")


asyncio.run(main())
