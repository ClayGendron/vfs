import asyncio, sys, tempfile, random, json
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
S,B=Authority.system(),Authority.of(Principal("bob"))
async def main():
    s=DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp(dir=sys.argv[1])}/s.db"); r=random.Random(7)
    V=[f"word{i}" for i in range(400)]
    try:
        await s.set_posture(path=Path("/"),posture="none",authority=S)
        es=[Entry(path=Path(f"/{r.choice(['team','hr','ops'])}/d{i%17}/f{i}.txt"),content=" ".join(r.choices(V,weights=[1/(j+1) for j in range(400)],k=r.randint(5,300)))+"\n") for i in r.sample(range(3000),3000)]
        for i in range(0,3000,1000): assert (await s.write(entries=es[i:i+1000],parents=True,authority=S)).success
        await s.grant(path=Path("/team"),principal="bob",level="read",authority=S); await s.rebuild(); await s._host.settle_statistics()
        out={}
        for i in range(60):
            q=" ".join(r.sample(V,3))
            for n,a in (("sys",S),("bob",B)):
                f=await s.search(query=q,limit=10,authority=a); out[f"{n}|{q}"]=[(str(x.path),x.score) for x in f.rows]
        json.dump(out,open(sys.argv[2],"w"))
    finally: await s.close()
asyncio.run(main())
