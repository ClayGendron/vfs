"""List every statement of a single-file overwrite on Postgres, marking row/table locks, to count statements under lock."""

import asyncio
import sys

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, DatabaseStorage

URL = sys.argv[1]


async def main():
    storage = DatabaseStorage(url=URL)
    fs = AsyncVirtualFileSystem(storage=storage)
    seen = []
    try:
        assert (await fs.write(path="/d/f.txt", content="one", parents=True)).success
        await fs.write(path="/d/f.txt", content="two")

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def rec(conn, cursor, statement, parameters, context, executemany):
            s = " ".join(statement.split())
            lock = [k for k in ("FOR UPDATE", "FOR SHARE", "FOR KEY SHARE", "FOR NO KEY UPDATE", "LOCK TABLE") if k in s]
            seen.append((s[:70], lock))

        await fs.write(path="/d/f.txt", content="three")
        for i, (s, lock) in enumerate(seen):
            print(f"{i:2d} {'LOCK ' + str(lock) if lock else '':28s} {s}")
    finally:
        await fs.close()


asyncio.run(main())
