"""Round trips of traverse at several depths: travrt.py <proxy_url> <statsport>"""
from __future__ import annotations
import asyncio, sys, time
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
from vfs import Path  # noqa: E402
async def main(url, port):
    st = drive.storage(url)
    await st.stat(path=Path("/teams"), authority=drive.SYS)
    for c, a in (("system", drive.SYS), ("c1000", drive.C1000)):
        for depth in (3, 6, 10, 20, 50):
            for m in ("outbound", "neighborhood"):
                await st.traverse(method=m, path=Path("/teams/t00/d00/f00.c"), depth=depth, limit=5000, authority=a)
                await drive.settle(st)
                drive.stats(port); drive.SQL["n"] = 0
                t0 = time.perf_counter()
                r = await st.traverse(method=m, path=Path("/teams/t00/d00/f00.c"), depth=depth, limit=5000, authority=a)
                el = (time.perf_counter() - t0) * 1000
                s = drive.stats(port)
                print(f"{c:6} {m:12} depth={depth:3} nodes={len(r.nodes):4} rt={s['round_trips']:4} sql={drive.SQL['n']:4} c2s={s['c2s_bytes']:7} s2c={s['s2c_bytes']:8} ms={el:8.1f} ok={drive.ok(r)}")
    await st.close()
asyncio.run(main(sys.argv[1], int(sys.argv[2])))
