"""Give principal ladder-gNNNNN (N = 33000, 100000) N single-file read grants: the ladder files, the common dir, then synthetic paths."""
import asyncio
import sys
from datetime import UTC, datetime

from vfs import Authority, Path, Principal  # noqa: F401
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

engine, where = sys.argv[1], sys.argv[2]
sizes = [int(x) for x in sys.argv[3].split(",")]


async def main():
    s = SQLiteStorage(path=where, posture="none") if engine == "sqlite" else PostgresStorage(url=where, posture="none")
    now = datetime.now(UTC)
    for n in sizes:
        who = f"ladder-g{n:05d}" if n < 100000 else f"ladder-g{n}"
        paths = [f"/shapes/ladder/d{i // 100:02d}/f{i:05d}.txt" for i in range(10000)]
        paths += [f"/shapes/ladder/x{i // 100:04d}/y{i:06d}.txt" for i in range(n - 10001)]
        rows = [{"principal_id": who, "path_prefix": p, "level": "read", "granted_by": "system", "granted_at": now, "revision": 1} for p in paths]
        async with s._host.session_factory() as session, session.begin():
            for start in range(0, len(rows), 2000):
                await session.execute(s._host.tables.grants.insert(), rows[start : start + 2000])
        out = await s.grant(path=Path("/shapes/ladder/common"), principal=who, level="read", authority=Authority.system())
        print(who, n, out.success)
    await s.close()


asyncio.run(main())
