"""A caller's own files beside its spans are summed to one interval a folder: do hidden files between them crowd its answer?

usage: ownercrowd.py <sqlite|pg> <hidden count>
"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def main(engine: str, n: int):
    st, handle = await store(engine, "owner")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)).success
        assert (await st.mkdir(path=Path("/drop"), authority=SYSTEM)).success if hasattr(st, "mkdir") else True
        weak = "alpha " + " ".join(f"filler{i}" for i in range(60))
        mine = [Entry(path=Path(f"/drop/a{i:02}.txt"), content=weak + "\n") for i in range(6)]
        mine += [Entry(path=Path(f"/drop/z{i:02}.txt"), content=weak + "\n") for i in range(6)]
        r = await st.write(entries=mine, parents=True, authority=BOB)
        print("bob write", r.success, [e.message[:80] for e in r.errors][:2])
        hidden = [Entry(path=Path(f"/drop/m{i:05}.txt"), content="alpha alpha alpha\n") for i in range(n)]
        for i in range(0, len(hidden), 2000):
            assert (await st.write(entries=hidden[i : i + 2000], authority=SYSTEM)).success
        g = await st.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)
        print("revoke", g.success, [e.message[:80] for e in g.errors][:2])
        assert (await st.rebuild()).success
        for who, auth in (("bob", BOB),):
            res = await st.search(query="alpha", limit=10, authority=auth)
            print(engine, n, who, "rows", len(res.rows), [str(x.path) for x in res.rows][:3],
                  "legs", res.legs.get("lexical") if res.legs else None, "errors", [(e.kind, e.data) for e in res.errors if e.kind != "vfs.unavailable"])
        sysres = await st.search(query="alpha", limit=5000, authority=SYSTEM)
        own = [str(x.path) for x in sysres.rows if str(x.path).startswith(("/drop/a", "/drop/z"))]
        print("system finds bob's files", len(own))
        rr = await st.read(path=Path("/drop/a00.txt"), authority=BOB)
        print("bob read own file", rr.success)
        for p in ("/drop/a00.txt", "/drop/m00000.txt"):
            print("bob holds read", p, (await st.holds(path=Path(p), level="read", authority=BOB)).success)
    finally:
        await st.close()
        await drop(engine, handle)


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
