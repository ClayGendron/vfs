"""psycopg with client_encoding SQL_ASCII hands text columns back as bytes: does a path still read as a str?"""

import asyncio
import sys

from vfs import DatabaseStorage, Entry
from vfs.paths import Path

URL = sys.argv[1]


async def main():
    storage = DatabaseStorage(url=URL)
    try:
        r = await storage.write(entries=[Entry(path=Path("/p/a.txt"), content="x")], parents=True)
        print("write", r.success, [str(e)[:120] for e in r.errors])
        s = await storage.stat(paths=[Path("/p/a.txt")])
        print("stat", s.success, [(type(row.path).__name__, type(str.__str__(row.path)).__name__) for row in s.rows],
              [str(e)[:200] for e in s.errors])
        ls = await storage.ls(path=Path("/p"))
        print("ls", ls.success, [repr(row.path)[:40] for row in ls.rows], [str(e)[:200] for e in ls.errors])
    except Exception as exc:  # noqa: BLE001
        print("RAISED", type(exc).__name__, str(exc)[:300])
    finally:
        await storage.close()


asyncio.run(main())
