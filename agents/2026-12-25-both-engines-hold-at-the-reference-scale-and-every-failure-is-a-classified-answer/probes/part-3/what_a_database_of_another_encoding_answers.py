"""What vfs answers on a Postgres database of each server encoding, and what `SHOW server_encoding` says there.

    timeout 300 uv run python what_a_database_of_another_encoding_answers.py

It makes one database for each encoding, with a random suffix, and drops it. It prints states and names, never seconds.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.postgres import PostgresStorage

OWNER = make_url("postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")


async def as_owner(*statements: str, url=OWNER) -> list:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    out = []
    async with engine.connect() as conn:
        for statement in statements:
            done = await conn.execute(text(statement))
            out.append(done.scalar() if done.returns_rows else None)
    await engine.dispose()
    return out


async def shown(call) -> str:
    try:
        answer = await call
    except Exception as exc:
        return f"RAISED {type(exc).__module__}.{type(exc).__name__}: {str(exc)[:100]}"
    return "served" if not answer.errors else str([(str(e.kind), e.retryable, e.data) for e in answer.errors])


async def main() -> None:
    print("UTF8", await as_owner("SHOW server_encoding"))
    for encoding in ("SQL_ASCII", "LATIN1", "MULE_INTERNAL"):
        name = f"vfs_p_{uuid4().hex[:8]}"
        await as_owner(f"CREATE DATABASE {name} ENCODING '{encoding}' TEMPLATE template0 LC_COLLATE 'C' LC_CTYPE 'C'")
        url = OWNER.set(database=name)
        try:
            try:
                print(encoding, "SHOW server_encoding answers", await as_owner("SHOW server_encoding", "CREATE EXTENSION vector", url=url))
            except Exception as exc:
                print(encoding, f"no connection: {type(exc).__name__}: {str(exc)[:110]}")
                continue
            fs = AsyncVirtualFileSystem(storage=PostgresStorage(url=url))
            print(encoding, "write of é", await shown(fs.write(path="/a.txt", content="é" * 50)))
            print(encoding, "range (1, 3)", await shown(fs.read("/a.txt", range=(1, 3))))
            print(encoding, "write of a character LATIN1 has not", await shown(fs.write(path="/b.txt", content="漢")))
            await fs.close()
        finally:
            await as_owner(f"DROP DATABASE {name} WITH (FORCE)")


asyncio.run(main())
