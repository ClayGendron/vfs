"""bob: read on 1,000 directories (every 1.5th dir); carol: read on 20 directories. usage: grants.py pg <schema>"""

import asyncio
import sys
import time

from vfs.authority import Authority
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()


async def main() -> None:
    engine, where = sys.argv[1], sys.argv[2]
    if engine == "pg":
        s = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_travscale139", schema=where)
    else:
        s = SQLiteStorage(path=where)
    t = time.time()
    # bob: dirs 0..1499 step 3 covers hub + cluster region; plus 500 dirs in random region
    dirs = list(range(0, 1500, 3)) + list(range(630, 1500, 2))[:500]
    for d in sorted(set(dirs))[:1000]:
        g = await s.grant(path=Path(f"/g/d{d:05d}"), principal="bob", level="read", authority=SYSTEM)
        assert not g.errors, g.errors
    for d in range(500, 520):
        await s.grant(path=Path(f"/g/d{d:05d}"), principal="carol", level="read", authority=SYSTEM)
    for d in range(1000, 1020):
        await s.grant(path=Path(f"/g/d{d:05d}"), principal="carol", level="read", authority=SYSTEM)
    print("grants done", round(time.time() - t, 1))
    await s.close()


asyncio.run(main())
