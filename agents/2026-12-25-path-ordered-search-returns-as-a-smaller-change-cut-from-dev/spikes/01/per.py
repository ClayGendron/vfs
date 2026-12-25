import p, sys, asyncio, tempfile
from sqlalchemy import event
from p import *
async def go(hidden, team):
    s = DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp(dir=sys.argv[1])}/s.db")
    log=[]
    try:
        await s.set_posture(path=Path("/"), posture="none", authority=SYSTEM)
        @event.listens_for(s._host.engine.sync_engine, "connect")
        def m(c,_r): c.run_async(lambda d: d.set_progress_handler(p.tick, 100))
        await s._host.engine.dispose()
        await s.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)
        mk=lambda root,n,w: Entry(path=Path(f"{root}/d{n%50:02}/f{n:06}.txt"), content=f"gamma {w} w{n}\n")
        await put(s,[mk("/team",n,"first") for n in range(team)]); await put(s,[mk("/other",n,"first") for n in range(hidden)])
        await put(s,[Entry(path=Path("/team/v.txt"),content="alpha beta gamma\n")])
        await s.rebuild(); await s._host.settle_statistics()
        await s.search(query="alpha",limit=10,authority=BOB)
        t=[0]
        @event.listens_for(s._host.engine.sync_engine,"before_cursor_execute")
        def b(conn,cur,st,pa,*a): t[0]=p.ticks
        @event.listens_for(s._host.engine.sync_engine,"after_cursor_execute")
        def a(conn,cur,st,pa,*x): log.append(((p.ticks-t[0])*100,st,pa))
        q=sys.argv[4]
        await s.search(query=q,limit=10,authority=BOB)
        event.remove(s._host.engine.sync_engine,"before_cursor_execute",b); event.remove(s._host.engine.sync_engine,"after_cursor_execute",a)
        for n,st,pa in sorted(log,key=lambda x:-x[0])[:2]:
            print(n, st[:int(sys.argv[5])].replace("\n"," "))
            async with s._host.engine.connect() as c:
                for r in (await c.exec_driver_sql("explain query plan "+st, pa)).all(): print("    ",r[3])
        async with s._host.engine.connect() as c:
            try: print("stat1", (await c.exec_driver_sql("select tbl,idx,stat from sqlite_stat1 where tbl like 'vfs_%' order by 1 limit 60")).all())
            except Exception as e: print("no stat1", str(e)[:80])
    finally: await s.close()
asyncio.run(go(int(sys.argv[2]),int(sys.argv[3])))
