import asyncio, time, collections
from sqlalchemy import event, Engine
from vfs.base import AsyncVirtualFileSystem
sent=[]
@event.listens_for(Engine,"before_cursor_execute")
def b(conn,cur,st,p,ctx,m): conn.info["t"]=time.perf_counter(); sent.append([st,0])
@event.listens_for(Engine,"after_cursor_execute")
def a(conn,cur,st,p,ctx,m): sent[-1][1]=(time.perf_counter()-conn.info.get("t",0))*1000
async def main():
    fs = AsyncVirtualFileSystem()
    for n in range(100): assert (await fs.write(path=f"/a/f{n}", content="x\n", parents=True)).success
    sent.clear(); t=time.perf_counter()
    assert (await fs.write(path="/a/zz", content="x\n", parents=True)).success
    print("write", len(sent), (time.perf_counter()-t)*1000)
    for s,ms in sent: print(f"{ms:.2f}", " ".join(s.split())[:130])
    sent.clear(); t=time.perf_counter()
    assert (await fs.read(path="/a/zz")).success
    print("read", len(sent), (time.perf_counter()-t)*1000)
    for s,ms in sent: print(f"{ms:.2f}", " ".join(s.split())[:130])
    await fs.close()
asyncio.run(main())
