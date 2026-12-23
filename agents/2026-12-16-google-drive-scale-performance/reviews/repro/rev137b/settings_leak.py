"""Does a partial caller's planner setting outlive its transaction? One pooled connection; read settings between calls."""
import asyncio

from sqlalchemy import text
from sqlalchemy.pool import AsyncAdaptedQueuePool  # noqa: F401

from vfs import Authority, Path, Principal
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv137b_pg"


async def settings(s):
    async with s.engine.connect() as c:
        r = (await c.execute(text("select current_setting('jit'), current_setting('plan_cache_mode'), pg_backend_pid()"))).one()
        return tuple(r)


async def main():
    s = PostgresStorage(url=URL, posture="none", pool_size=1, max_overflow=0) if False else PostgresStorage(url=URL, posture="none")
    s.engine.pool._pool.maxsize = 1 if hasattr(s.engine.pool, "_pool") else None
    who = Authority.of(Principal("ladder-g01000"))
    print("fresh", await settings(s))
    await s.stat(path=Path("/shapes/ladder/common/c00.txt"), authority=who)
    print("after partial stat", await settings(s))
    await s.grep(pattern="zephyr", authority=who)
    print("after partial grep", await settings(s))
    await s.stat(path=Path("/shapes/ladder/common/c00.txt"), authority=Authority.system())
    print("after system stat", await settings(s))
    # an error mid-call: a glob with a bad pattern, and a rolled-back transaction by hand
    try:
        async with s.engine.connect() as c:
            await c.execute(text("SELECT set_config('jit','off',true)"))
            await c.execute(text("SELECT 1/0"))
    except Exception as exc:  # noqa: BLE001
        print("error raised", type(exc).__name__)
    print("after error", await settings(s))
    async with s.engine.connect() as c:
        tx = await c.begin()
        await c.execute(text("SELECT set_config('plan_cache_mode','force_custom_plan',true)"))
        await tx.rollback()
    print("after rollback", await settings(s))
    await s.close()


asyncio.run(main())
