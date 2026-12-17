"""Through a transaction pooler: run concurrent vfs reads, then ask fresh plain clients what jit/plan_cache_mode they see.
pgbleak.py <vfs_url_via_pooler> <plain_dsn_via_pooler> <n_storages>"""
from __future__ import annotations
import asyncio, collections, sys
import asyncpg
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
async def main(url, dsn, n):
    stores = [drive.storage(url) for _ in range(n)]
    errs = collections.Counter()
    async def work(st, i):
        c = ["system", "c50", "c1000"][i % 3]
        vs = drive.verbs(c)
        for _ in range(10):
            for v in ("stat", "read", "ls", "glob", "search", "traverse"):
                try:
                    r = await vs[v](st)
                    if not drive.ok(r):
                        errs[f"{v}: {str(r.errors[0].message)[:260]}"] += 1
                except Exception as e:  # noqa: BLE001
                    errs[f"{v}: EXC {type(e).__name__}: {str(e)[:120]}"] += 1
    await asyncio.gather(*(work(st, i) for i, st in enumerate(stores)))
    for st in stores:
        await drive.settle(st); await st.close()
    print("vfs errors:", dict(errs.most_common(6)))
    seen = collections.Counter()
    conns = [await asyncpg.connect(dsn, statement_cache_size=0) for _ in range(20)]
    trs = []
    for c in conns:
        tr = c.transaction(); await tr.start(); trs.append(tr)
        seen[(await c.fetchval("show jit"), await c.fetchval("show plan_cache_mode"))] += 1
    for tr in trs:
        await tr.rollback()
    for c in conns:
        await c.close()
    print("plain clients see (jit, plan_cache_mode):", dict(seen))
a = sys.argv
asyncio.run(main(a[1], a[2], int(a[3])))
