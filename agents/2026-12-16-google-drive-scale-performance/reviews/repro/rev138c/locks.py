"""Does a closure-path read wait on an open grant, membership or posture write? Prints each verb's wall time."""

from __future__ import annotations

import asyncio
import sys
import time
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main(url: str) -> None:
    schema = f"rv138c_{uuid.uuid4().hex[:10]}"
    eng = create_async_engine(url)
    async with eng.begin() as c:
        await c.execute(text(f'CREATE SCHEMA "{schema}"'))
    storage = PostgresStorage(url=url, schema=schema)
    other = PostgresStorage(url=url, schema=schema)
    try:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        entries = [Entry(path=Path(f"/d/k{n:02d}/f.txt"), content=f"needle {n}") for n in range(30)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        assert (await storage.add_member(group="group:g", member="ann", authority=SYSTEM)).success
        for n in range(20):
            assert (await storage.grant(path=Path(f"/d/k{n:02d}"), principal="group:g", level="read", authority=SYSTEM)).success
        ann = Authority.of(Principal("ann"))
        verbs = {
            "grep": lambda: storage.grep(pattern="needle", authority=ann),
            "ls": lambda: storage.ls(path=Path("/d"), authority=ann),
            "search": lambda: storage.search(query="needle", authority=ann),
        }
        writers = {
            "grant": lambda: other.grant(path=Path("/d/k25"), principal="group:g", level="read", authority=SYSTEM),
            "revoke": lambda: other.revoke(path=Path("/d/k01"), principal="group:g", authority=SYSTEM),
            "add_member": lambda: other.add_member(group="group:h", member="group:g", authority=SYSTEM),
            "remove_member": lambda: other.remove_member(group="group:g", member="ann", authority=SYSTEM),
            "set_posture": lambda: other.set_posture(path=Path("/d"), posture="list", authority=SYSTEM),
        }
        # Hold each writer's transaction open by pausing inside its commit: wrap the session factory's commit.
        host = other._host
        gate = asyncio.Event()
        entered = asyncio.Event()
        from sqlalchemy.ext.asyncio import AsyncSession

        orig_commit = AsyncSession.commit

        async def slow_commit(self):  # noqa: ANN001
            if self.bind is not None and getattr(self.bind, "url", None) is not None and self.bind is host.engine:
                entered.set()
                await gate.wait()
            return await orig_commit(self)

        AsyncSession.commit = slow_commit
        for wname, write in writers.items():
            gate.clear()
            entered.clear()
            task = asyncio.create_task(write())
            try:
                await asyncio.wait_for(entered.wait(), 20)
            except TimeoutError:
                print(wname, "writer never reached commit (hook missed)")
            for vname, verb in verbs.items():
                t0 = time.monotonic()
                try:
                    r = await asyncio.wait_for(verb(), 15)
                    print(f"{wname:14s} open: {vname:6s} returned in {time.monotonic() - t0:.2f}s rows={len(r.rows)} ok={r.success}")
                except TimeoutError:
                    print(f"{wname:14s} open: {vname:6s} BLOCKED >15s")
            gate.set()
            res = await task
            print(f"{wname:14s} committed ok={res.success}")
        AsyncSession.commit = orig_commit
    finally:
        await storage.close()
        await other.close()
        async with eng.begin() as c:
            await c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await eng.dispose()


asyncio.run(main(sys.argv[1]))
