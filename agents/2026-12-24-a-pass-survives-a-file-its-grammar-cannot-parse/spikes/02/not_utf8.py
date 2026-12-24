"""What a pass does with a stored text body that is not UTF-8, and which writes are refused. Needs an installed vfs."""

import asyncio, tempfile, traceback, vfs
from sqlalchemy import text
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.storage.backends.database import DatabaseStorage
print(vfs.__file__)
PLANT="UPDATE vfs_content SET content = CAST(:data AS TEXT) WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :path)"
async def tell(label, call):
    try:
        r = await call(); print(label,"->",r.success,[(str(e.path),e.message[:150]) for e in r.errors][:3], [str(x.path) for x in getattr(r,'observations',[])][:5])
        return r
    except BaseException as exc:
        f=[x for x in traceback.extract_tb(exc.__traceback__) if '/src/vfs/' in x.filename][-1]
        print(label,"-> RAISED",type(exc).__name__,str(exc)[:120],f.filename.split('src/')[-1],f.lineno)
async def main():
    st=DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp()}/p.db")
    fs=AsyncVirtualFileSystem(storage=st,default_authority=Authority.system())
    await tell("write surrogate", lambda: fs.write(path="/s.txt",content="abc \ud800 def"))
    await tell("write bytes", lambda: fs.write(path="/b.txt",data=b"needle \xff there"))
    await tell("write text", lambda: fs.write(path="/t.txt",content="needle there"))
    await tell("write other", lambda: fs.write(path="/ok.txt",content="needle other"))
    await tell("edit surrogate", lambda: fs.edit(path="/t.txt",old="there",new="th\ud800"))
    await tell("append bytes", lambda: fs.write(path="/t.txt",data=b"\xff",append=True))
    async with st._host.session_factory() as s:
        for r in (await s.execute(text("select e.path,e.source,typeof(c.content),hex(cast(c.content as blob)) from vfs_entries e left join vfs_content c on c.entry_id=e.entry_id"))).all(): print(tuple(r))
    await tell("rebuild clean", lambda: st.rebuild())
    await tell("write text 2", lambda: fs.write(path="/u.txt",content="needle there"))
    async with st._host.session_factory() as s:
        await s.execute(text(PLANT),{"data":b"needle \xff","path":"/u.txt"}); await s.commit()
    await tell("refresh", lambda: st.refresh())
    await tell("rebuild", lambda: st.rebuild())
    await tell("grep", lambda: fs.grep("other"))
    await st.close()
asyncio.run(main())
