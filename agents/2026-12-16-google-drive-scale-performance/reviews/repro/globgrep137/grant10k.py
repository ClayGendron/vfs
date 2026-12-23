import asyncio, sys, time
from vfs.authority import Authority
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
async def main(url):
    s = DatabaseStorage(url=url); t=time.time()
    try:
        for n in range(10000):
            g = await s.grant(path=Path(f"/g/g{n:05}"), principal="bob10k", level="read", authority=Authority.system())
            assert g.success, g.errors
        print("granted", time.time()-t)
    finally:
        await s.close()
asyncio.run(main(sys.argv[1]))
