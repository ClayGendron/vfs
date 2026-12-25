"""usage: p.py MODE ...; prints engine steps + rows for one warm lexical search. scale N T D by"""
import asyncio, sys, tempfile, json
from sqlalchemy import event
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
ticks = 0; stmts = 0; TICK = 100
def tick():
    global ticks; ticks += 1; return 0
async def put(s, es):
    for i in range(0, len(es), 2000):
        w = await s.write(entries=es[i:i+2000], parents=True, authority=SYSTEM); assert w.success, w.errors[:2]
async def run(hidden, team, stale, by, where):
    global stmts
    s = DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp(dir=sys.argv[1])}/s.db")
    try:
        assert (await s.set_posture(path=Path("/"), posture="read" if by=="everyone" else "none", authority=SYSTEM)).success
        @event.listens_for(s._host.engine.sync_engine, "connect")
        def meter(c, _r): c.run_async(lambda d: d.set_progress_handler(tick, TICK))
        @event.listens_for(s._host.engine.sync_engine, "before_cursor_execute")
        def b(*a):
            global stmts; stmts += 1
        await s._host.engine.dispose()
        if by == "grant":
            assert (await s.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        mk = lambda root,n,w: Entry(path=Path(f"{root}/d{n%50:02}/f{n:06}.txt"), content=f"gamma {w} w{n}\n")
        await put(s, [mk("/team",n,"first") for n in range(team)])
        await put(s, [mk("/other",n,"first") for n in range(hidden)])
        await put(s, [Entry(path=Path("/team/v.txt"), content="alpha beta gamma\n")])
        assert (await s.rebuild()).success
        if stale:
            root, tot = ("/team", team) if where=="in" else ("/other", hidden)
            await put(s, [mk(root,n,"second") for n in range(0,tot,max(1,tot//stale))][:stale])
            assert (await s.refresh()).success
        await s._host.settle_statistics()
        out=[]
        for who,q in ((BOB,"alpha"),(BOB,"gamma"),(SYSTEM,"gamma")):
            await s.search(query=q, limit=10, authority=who)
            t0,s0=ticks,stmts
            f = await s.search(query=q, limit=10, authority=who)
            out.append(f"{'sys' if who is SYSTEM else 'bob'}:{q} {len(f.rows)}r {(ticks-t0)*TICK:,}st {stmts-s0}q")
        print(f"by={by} hidden={hidden} team={team} stale={stale}{where}:", " | ".join(out), flush=True)
    finally: await s.close()
async def main():
    for spec in sys.argv[2:]:
        h,t,d,by,w = spec.split(","); await run(int(h),int(t),int(d),by,w)
if __name__=="__main__": asyncio.run(main())
