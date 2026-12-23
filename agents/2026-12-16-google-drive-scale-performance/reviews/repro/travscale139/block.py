"""While one traverse runs its single CTE statement, how long does a plain ls on the same storage take?"""
import asyncio, sys, time
from vfs.authority import Authority
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
S = Authority.system()
async def main():
    eng, where, spec = sys.argv[1], sys.argv[2], sys.argv[3]
    s = SQLiteStorage(path=where) if eng == "sqlite" else PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_travscale139", schema=where)
    await s.ls(path=Path("/g/d00001"), authority=S)
    seed, method, depth = spec.split(":")
    t0 = time.time()
    kw = {"paths": [Path(f"/g/d{int(seed)//100:05d}/f{int(seed):07d}.md"), Path(f"/g/d{(int(seed)+1)//100:05d}/f{int(seed)+1:07d}.md")]} if method == "meet" else {"path": Path(f"/g/d{int(seed)//100:05d}/f{int(seed):07d}.md")}
    big = asyncio.create_task(s.traverse(method=method, depth=int(depth), limit=128, authority=S, **kw))
    await asyncio.sleep(1.0)
    for i in range(3):
        t = time.time()
        r = await s.ls(path=Path("/g/d00002"), authority=S)
        print(f"ls #{i} took {time.time()-t:.2f}s (started at +{t-t0:.1f}s) entries={len(r.entries) if hasattr(r,'entries') else '?'}", flush=True)
    g = await big
    print(f"traverse took {time.time()-t0:.1f}s nodes={len(g.nodes)} errors={[e.kind for e in g.errors]}")
    await s.close()
asyncio.run(main())
