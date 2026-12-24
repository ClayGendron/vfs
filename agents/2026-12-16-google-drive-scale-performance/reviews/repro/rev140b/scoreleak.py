"""Does a partial caller's score for a readable row reveal how many hidden files hold the term (a count, not a yes/no)?"""
from __future__ import annotations

import asyncio
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def one(engine: str, hidden: int):
    st, handle = await store(engine, "score")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        files = [Entry(path=Path("/team/mine.txt"), content="zanzibar common words here\n")]
        files += [Entry(path=Path(f"/team/c{i}.txt"), content=f"common text {i}\n") for i in range(20)]
        files += [Entry(path=Path(f"/secret/s{i}.txt"), content="zanzibar\n" if i < hidden else "plain\n") for i in range(200)]
        assert (await st.write(entries=files, parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        res = await st.search(query="zanzibar common", limit=3, authority=BOB)
        print(engine, "hidden zanzibar files", hidden, [(str(r.path), round(r.score, 6)) for r in res.rows], "stats", res.lexical_stats)
    finally:
        await st.close()
        await drop(engine, handle)


async def main(engine):
    for hidden in (0, 1, 2, 10, 100):
        await one(engine, hidden)


asyncio.run(main(sys.argv[1]))
