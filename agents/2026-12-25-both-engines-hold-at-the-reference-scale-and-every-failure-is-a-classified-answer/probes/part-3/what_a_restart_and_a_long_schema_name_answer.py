"""What a call answers when every pooled connection was cut at once, and what an over-long schema name answers.

    timeout 200 uv run python what_a_restart_and_a_long_schema_name_answer.py today|prototype
"""

from __future__ import annotations

import asyncio
import sys
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

import prototype
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

BASE = "://vfs:vfs@localhost:15416/vfs"


def shown(answer) -> str:
    return "served" if not answer.errors else str([(str(e.kind), e.retryable, e.message[:110]) for e in answer.errors])


async def main() -> None:
    if sys.argv[1] == "prototype":
        prototype.install()
    owner = create_async_engine("postgresql+asyncpg" + BASE, isolation_level="AUTOCOMMIT")
    for driver in ("asyncpg", "psycopg"):
        schema = f"vfs_p_{uuid4().hex[:8]}"
        name = "cut_" + schema
        url = f"postgresql+{driver}{BASE}"
        arguments = {"server_settings": {"application_name": name}} if driver == "asyncpg" else {"application_name": name}
        async with owner.connect() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        storage = PostgresStorage(url=url, schema=schema, engine_arguments={"connect_args": arguments})
        try:
            await storage.stat(path=Path("/"))
            await asyncio.gather(*(storage.stat(path=Path("/")) for _ in range(5)))
            idle = storage.engine.sync_engine.pool.checkedin()
            async with owner.connect() as conn:
                ended = (
                    await conn.execute(
                        text("SELECT count(pg_terminate_backend(pid, 5000)) FROM pg_stat_activity WHERE application_name = :n"),
                        {"n": name},
                    )
                ).scalar_one()
            print(f"{driver}  idle {idle}, ended {ended}; the next three calls:")
            for _ in range(3):
                print("   ", shown(await storage.stat(path=Path("/"))))
        finally:
            await storage.close()
            async with owner.connect() as conn:
                await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        long = PostgresStorage(url=url, schema="v" * 64)
        try:
            print(f"{driver}  a schema name of 64 characters: {shown(await long.first_touch())}")
        except Exception as exc:
            print(f"{driver}  a schema name of 64 characters: RAISED {type(exc).__name__}: {str(exc)[:100]}")
        await long.close()
    await owner.dispose()


asyncio.run(main())
