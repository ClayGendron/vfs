"""Does the PR 137 body-join guard ever drop the body of a row the caller may read, or fetch one it may not?

usage: body_guard.py <url>
"""

import asyncio
import sys

from sqlalchemy import event

from vfs import DatabaseStorage, Entry
from vfs.paths import Path
from vfs.authority import Authority, Principal

URL = sys.argv[1]
PDFISH = b"%PDF-1.4\n" + bytes(range(256)) * 4


async def main():
    system = Authority.system()
    bob = Authority.of(Principal("bob"))
    storage = DatabaseStorage(url=URL)
    try:
        ents = [
            Entry(path=Path("/g/granted.txt"), content="granted body"),
            Entry(path=Path("/g/sub/deep.txt"), content="deep body"),
            Entry(path=Path("/pub/open.txt"), content="public body"),
            Entry(path=Path("/pub/open.bin"), data=PDFISH),
            Entry(path=Path("/sec/secret.txt"), content="SECRET BODY"),
            Entry(path=Path("/sec/empty.txt"), content=""),
            Entry(path=Path("/sec/hole/inner.txt"), content="hole body"),
            Entry(path=Path("/own/mine.txt"), content="mine body", owner_id="bob"),
        ]
        r = await storage.write(entries=ents, parents=True, authority=system)
        assert r.success, r.errors
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=system)).success
        assert (await storage.set_posture(path=Path("/sec"), posture="list", authority=system)).success
        assert (await storage.grant(path=Path("/g"), principal="bob", level="read", authority=system)).success
        assert (await storage.grant(path=Path("/sec/hole/inner.txt"), principal="bob", level="read", authority=system)).success
        sent = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def rec(conn, cursor, statement, parameters, context, executemany):
            if "vfs_content" in statement and statement.lstrip().startswith("SELECT"):
                sent.append(" ".join(statement.split()))

        received = []

        @event.listens_for(storage._host.engine.sync_engine, "after_cursor_execute")
        def rec2(conn, cursor, statement, parameters, context, executemany):
            pass

        targets = [Path(p) for p in ("/g/granted.txt", "/g/sub/deep.txt", "/pub/open.txt", "/pub/open.bin",
                                      "/sec/secret.txt", "/sec/empty.txt", "/sec/hole/inner.txt", "/own/mine.txt")]
        for label, asked in (("batch", targets), *(("single", [t]) for t in targets)):
            res = await storage.read(paths=asked, authority=bob)
            for row in res.rows:
                print(label, "ROW", row.path, repr(row.content)[:30], "source", row.source)
            for e in res.errors:
                print(label, "ERR", e.path, e.kind)
        print("guarded statements:", sum("everyone_level >=" in s for s in sent), "of", len(sent))
        print("sample:", next((s[:400] for s in sent if "everyone_level >=" in s), None))
    finally:
        await storage.close()


asyncio.run(main())
