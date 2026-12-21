"""Whether the facade's paging orders by the reported path as a string today: a glob of both sides, a row a page."""
import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage


async def drain(call, **kwargs):
    seen, after = [], None
    for _ in range(12):
        page = await call(after=after, limit=1, **kwargs)
        if not page.success:
            return seen, [(str(e.kind), e.message) for e in page.errors]
        seen += [str(row.path) for row in page.rows]
        after = page.next_after
        if after is None:
            break
    return seen, None


async def main():
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    for name in ("a.md", "b.md", "c.md"):
        await fs.write(path="/" + name, content="x\n")
    await fs.delete("/b.md")
    patterns = "/{*.md,.vfs/trash/*.md}"
    whole = await fs.glob(patterns)
    print("facade, unpaged:", [str(r.path) for r in whole.rows])
    print("facade, a row a page:", await drain(lambda **kw: fs.glob(patterns, **kw)))
    print("facade, trash only, a row a page:", await drain(lambda **kw: fs.ls("/.vfs/trash", **kw)))


asyncio.run(main())
