"""Files moved out of a caller's folder keep their numbers in its reach: chunks ranked and rows judged per search, by files moved out."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import search as search_module
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
seen: list[int] = []
orig = search_module._entries_for_chunks


async def spy(session, tables, live, ranking, *a, **k):
    seen.append(len(ranking))
    return await orig(session, tables, live, ranking, *a, **k)


search_module._entries_for_chunks = spy


async def one(engine: str, moved: int):
    st, handle = await store(engine, "mcost")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        files = [Entry(path=Path(f"/team/v{i:02}.txt"), content="alpha beta\n") for i in range(12)]
        files += [Entry(path=Path(f"/team/h/f{i:05}.txt"), content="alpha gamma\n") for i in range(2000)]
        assert (await st.write(entries=files, parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        if moved:
            ops = [ResolvedPair(Path(f"/team/h/f{i:05}.txt"), Path(f"/out/f{i:05}.txt")) for i in range(moved)]
            assert (await st.write(entries=[Entry(path=Path("/out/x.txt"), content="x\n")], parents=True, authority=SYSTEM)).success
            r = await st.move(operations=ops, authority=SYSTEM)
            assert r.success, r.errors
            assert (await st.refresh()).success
        seen.clear()
        res = await st.search(query="alpha", limit=10, authority=BOB)
        print(engine, "moved out", moved, "chunks ranked per probe", seen, "bob rows", len(res.rows))
    finally:
        await st.close()
        await drop(engine, handle)


async def main(engine):
    for moved in (0, 1000, 2000):
        await one(engine, moved)


asyncio.run(main(sys.argv[1]))
