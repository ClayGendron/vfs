import asyncio
from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
async def main():
    s = InMemoryStorage(); a = Authority.system()
    await s.write(entries=[Entry(path=Path("/a.md"), content="x"), Entry(path=Path("/b.md"), content="x")], parents=True, authority=a)
    await s.mkedge(edges=[Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="t")], authority=a)
    for m in ("outbound", "meet"):
        for d, l in ((0, None), (1, 0), (-1, None)):
            r = await s.traverse(method=m, paths=[Path("/a.md"), Path("/b.md")], depth=d, limit=l, authority=a)
            print(m, d, l, r.success, [str(e)[:80] for e in r.errors])
    await s.close()
asyncio.run(main())
