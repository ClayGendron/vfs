"""A hidden child whose subtree sorts after a later sibling's ("a" against "a!"): is its road found?

Usage: python road_order.py ENGINE(pg url|sqlite) VARIANT(open|own)
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main(engine: str, variant: str) -> None:
    schema = f"rv138c_{uuid.uuid4().hex[:10]}"
    if engine == "sqlite":
        storage = InMemoryStorage()
    else:
        eng = create_async_engine(engine)
        async with eng.begin() as c:
            await c.execute(text(f'CREATE SCHEMA "{schema}"'))
        await eng.dispose()
        storage = PostgresStorage(url=engine, schema=schema)
    try:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        owner = "ann" if variant == "own" else None
        files = {
            "/d/a/sub/f": owner,
            "/d/a!/f1": owner,
            "/d/a!/f2": owner,
            "/elsewhere/x": None,
        }
        entries = [Entry(path=Path(p), content="x", owner_id=o) for p, o in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        if variant == "open":
            for p in ("/d/a/sub", "/d/a!"):
                assert (await storage.set_posture(path=Path(p), posture="read", authority=SYSTEM)).success
        else:
            # a! must show by its owner: make the directory row itself owned via chmod-free route: posture list on it
            assert (await storage.set_posture(path=Path("/d/a!"), posture="list", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/elsewhere/x"), principal="ann", level="read", authority=SYSTEM)).success
        ann = Authority.of(Principal("ann"))
        for d in ("/d", "/"):
            got = await storage.ls(path=Path(d), authority=ann)
            print(variant, "ls", d, [str(r.path) for r in got.rows], [str(e.kind) for e in got.errors])
        for size in (1, 2):
            pages, after = [], None
            for _ in range(10):
                page = await storage.ls(path=Path("/d"), limit=size, after=after, authority=ann)
                pages += [str(r.path) for r in page.rows]
                if len(page.rows) < size:
                    break
                after = page.rows[-1].path
            print(variant, f"ls /d pages of {size}", pages)
        st = await storage.stat(path=Path("/d/a"), authority=ann)
        print(variant, "stat /d/a", st.success, [str(r.path) for r in st.rows])
        g = await storage.glob(patterns=("/d/**",), authority=ann)
        print(variant, "glob /d/**", sorted(str(r.path) for r in g.rows))
    finally:
        await storage.close()
        if engine != "sqlite":
            eng = create_async_engine(engine)
            async with eng.begin() as c:
                await c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await eng.dispose()


asyncio.run(main(sys.argv[1], sys.argv[2]))
