"""When does the body-join guard switch itself off, so an unreadable row's body crosses the wire again?"""

import asyncio
import sys

from sqlalchemy import event

from vfs import DatabaseStorage, Entry
from vfs.authority import Authority, Principal
from vfs.paths import Path

URL = sys.argv[1]


async def main():
    system, bob = Authority.system(), Authority.of(Principal("bob"))
    storage = DatabaseStorage(url=URL)
    try:
        ents = [Entry(path=Path(f"/g/f{i}.txt"), content=f"ok {i}") for i in range(400)]
        ents.append(Entry(path=Path("/sec/secret.txt"), content="SECRET_BODY_" * 1000))
        assert (await storage.write(entries=ents, parents=True, authority=system)).success
        assert (await storage.set_posture(path=Path("/"), posture="list", authority=system)).success
        assert (await storage.grant(path=Path("/g"), principal="bob", level="read", authority=system)).success
        print("membership_budget", storage._host.membership_budget)
        state = {"guarded": None, "bytes": 0}

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def rec(conn, cursor, statement, parameters, context, executemany):
            if "vfs_content" in statement and statement.lstrip().startswith("SELECT") and "LEFT OUTER JOIN" in statement:
                state["guarded"] = "everyone_level >=" in statement

        @event.listens_for(storage._host.engine.sync_engine, "after_cursor_execute")
        def rec2(conn, cursor, statement, parameters, context, executemany):
            pass

        for n in (10, 200, 254, 255, 256, 300):
            targets = [Path(f"/g/f{i}.txt") for i in range(n)] + [Path("/sec/secret.txt")]
            res = await storage.read(paths=targets, authority=bob)
            refused = [str(e.path) for e in res.errors]
            print(f"covered={n:4d} guarded_sql={state['guarded']} rows={len(res.rows)} refused={refused}")
    finally:
        await storage.close()


asyncio.run(main())
