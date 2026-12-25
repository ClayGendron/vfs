"""Bob reads and writes /mine alone. He plants 9 equal-length files and reads two answers' scores; recovers N and a hidden term's df."""
import asyncio, sys, tempfile, math
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
idf=lambda df,N: math.log(1+(N-df+.5)/(df+.5))
async def run(hidden_with, hidden_total=400):
    s = DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp(dir=sys.argv[1])}/s.db")
    try:
        await s.set_posture(path=Path("/"), posture="none", authority=SYSTEM)
        W=lambda es,a: s.write(entries=[Entry(path=Path(p),content=c) for p,c in es],parents=True,authority=a)
        assert (await W([("/mine/seed.txt","pad pad pad pad")],SYSTEM)).success
        assert (await s.grant(path=Path("/mine"), principal="bob", level="read_write", authority=SYSTEM)).success
        h=[(f"/hr/h{n:04}.txt", f"{'layoff' if n<hidden_with else 'memo'} note text w{n}") for n in range(hidden_total)]
        assert (await W(h,SYSTEM)).success
        # x in 2 files, y in 5 files, layoff in 2 of bob's own; all four words long
        own=[("/mine/a.txt","xanchor yanchor pad pad"),("/mine/b.txt","xanchor pad pad pad"),
             ("/mine/c.txt","yanchor pad pad pad"),("/mine/d.txt","yanchor pad pad pad"),("/mine/e.txt","yanchor pad pad pad"),
             ("/mine/f.txt","yanchor layoff pad pad"),("/mine/g.txt","layoff pad pad pad")]
        w=await W(own,BOB); assert w.success, w.errors
        assert (await s.rebuild()).success
        async def rows(q):
            f=await s.search(query=q,limit=50,authority=BOB)
            return {str(r.path):r.score for r in f.rows}, f.lexical_stats, [str(e)[:80] for e in f.errors]
        r1,st,_=await rows("xanchor yanchor"); r2,_,_=await rows("layoff yanchor")
        # scaled = (v-min)/(max-min); a = x+y -> 1, y-only -> 0, x-only -> (x-y)/x
        def ratio(mid): return 1/(1-mid)          # hi/lo idf ratio when hi-lo over (hi+lo-lo)
        rx=ratio(r1["/mine/b.txt"]) if r1["/mine/b.txt"]>0 else None
        N=min(range(8,20000), key=lambda N: abs(idf(2,N)/idf(5,N)-rx))
        g,c=r2["/mine/g.txt"],r2["/mine/c.txt"]
        rl = ratio(g) if c==0 else 1-c             # layoff/y idf ratio
        df=min(range(1,N+1), key=lambda d: abs(idf(d,N)/idf(5,N)-rl))
        print(f"hidden with word={hidden_with}: bob infers N={N}, df={df} -> hidden files with 'layoff' = {df-2}; lexical_stats sent: {st is not None and st.get('n_docs')}",flush=True)
    finally: await s.close()
async def main():
    for h in (0,1,7,40): await run(h)
asyncio.run(main())
