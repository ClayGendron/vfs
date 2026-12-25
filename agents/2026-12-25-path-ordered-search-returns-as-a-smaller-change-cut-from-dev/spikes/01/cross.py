"""make: write a store; open: search it and read the schema mark. Same or another build."""
import asyncio, sys
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.models.rows import SCHEMA_FORMAT_VERSION
from vfs.storage.backends.database import DatabaseStorage
S=Authority.system()
async def main():
    s=DatabaseStorage(url=f"sqlite+aiosqlite:///{sys.argv[2]}")
    try:
        if sys.argv[1]=="make":
            await s.write(entries=[Entry(path=Path("/a/x.txt"),content="alpha one\n")],parents=True,authority=S); print("made",SCHEMA_FORMAT_VERSION,(await s.rebuild()).success)
        for n,call in (("read",lambda:s.read(paths=["/a/x.txt"],authority=S)),("search",lambda:s.search(query="alpha",limit=5,authority=S)),("write",lambda:s.write(entries=[Entry(path=Path("/a/y.txt"),content="beta\n")],parents=True,authority=S)),("delete",lambda:s.delete(paths=["/a/x.txt"],authority=S)),("rebuild",lambda:s.rebuild())):
            if sys.argv[1]=="make": break
            try: r=await call(); print(n,r.success,[str(e)[:230] for e in r.errors][:1])
            except Exception as e: print(n,"RAISED",type(e).__name__,str(e)[:200].replace("\n"," "))
    finally: await s.close()
asyncio.run(main())
