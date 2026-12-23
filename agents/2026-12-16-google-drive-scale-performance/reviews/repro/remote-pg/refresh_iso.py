"""Write N files, then time refresh through proxy: refresh_iso.py <direct_url> <proxy_url> <statsport> <n>"""
from __future__ import annotations
import asyncio, sys, time
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
from vfs import Entry, Path  # noqa: E402
async def main(direct, proxy, port, n):
    st = drive.storage(direct)
    k = int(time.time())
    for i in range(0, n, 10000):
        r = await st.write(entries=[Entry(path=Path(f"/riso/{k}/d{j // 500}/e{j}.txt"), content=f"refresh body {j} widget_{j % 97} handler_{j % 13} " * 4) for j in range(i, min(n, i + 10000))], parents=True, authority=drive.SYS)
        assert r.success
    await st.close()
    pr = drive.storage(proxy)
    await pr.stat(path=Path("/teams"), authority=drive.SYS)
    drive.stats(port); drive.SQL["n"] = 0
    t0 = time.perf_counter(); r = await pr.refresh(); el = time.perf_counter() - t0
    s = drive.stats(port)
    print(f"refresh n={n} ok={drive.ok(r)} s={el:.1f} rt={s['round_trips']} sql={drive.SQL['n']} c2s={s['c2s_bytes']} s2c={s['s2c_bytes']} conns={s['connections']}")
    await pr.close()
a = sys.argv
asyncio.run(main(a[1], a[2], int(a[3]), int(a[4])))
