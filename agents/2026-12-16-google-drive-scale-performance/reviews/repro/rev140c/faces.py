"""A partial caller's search through the file system with one and two mounts: statistics and terms never name hidden content.

usage: faces.py <sqlite|pg>
"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def seed(st, prefix):
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await st.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success
    files = [Entry(path=Path("/pub/a.txt"), content="common words\n"), Entry(path=Path("/secret/s.txt"), content=f"zanzibar {prefix}\n")]
    assert (await st.write(entries=files, parents=True, authority=SYSTEM)).success
    assert (await st.rebuild()).success


async def main(engine):
    a, ha = await store(engine, "facea")
    b, hb = await store(engine, "faceb")
    try:
        await seed(a, "a")
        await seed(b, "b")
        one = AsyncVirtualFileSystem()
        await one.add_mount(a, "/m1", owned=False)
        for q in ("common zanzibar", "zanzibar"):
            r = await one.search(q, limit=10, authority=BOB)
            print(engine, "one-mount", q, [str(x.path) for x in r.rows], "stats", r.lexical_stats, "legs", r.legs)
        two = AsyncVirtualFileSystem()
        await two.add_mount(a, "/m1", owned=False)
        await two.add_mount(b, "/m2", owned=False)
        for q in ("common zanzibar", "zanzibar"):
            r = await two.search(q, limit=10, authority=BOB)
            mounts = (r.legs or {}).get("mounts", {})
            print(engine, "two-mount", q, [str(x.path) for x in r.rows], "stats", r.lexical_stats,
                  "terms", {m: (l or {}).get("lexical", {}).get("terms") for m, l in mounts.items()}, "merge", (r.legs or {}).get("merge"))
            d = r.model_dump(mode="json")
            print("   dump mentions zanzibar:", "zanzibar" in str(d) and q != "zanzibar" and "zanzibar" in str({k: v for k, v in d.items() if k != "ops"}))
        r = await two.search("zanzibar", limit=10, authority=SYSTEM)
        print(engine, "system two-mount", [str(x.path) for x in r.rows], "stats", r.lexical_stats is not None)
    finally:
        await a.close()
        await b.close()
        await drop(engine, ha)
        await drop(engine, hb)


asyncio.run(main(sys.argv[1]))
