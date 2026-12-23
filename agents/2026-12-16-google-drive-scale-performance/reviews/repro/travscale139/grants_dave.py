import asyncio, sys
from vfs.authority import Authority
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
async def main():
    s = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_travscale139", schema=sys.argv[1])
    for d in list(range(500, 505)) + list(range(1000, 1005)):
        await s.grant(path=Path(f"/g/d{d:05d}"), principal="dave", level="read", authority=Authority.system())
    await s.close()
asyncio.run(main())
