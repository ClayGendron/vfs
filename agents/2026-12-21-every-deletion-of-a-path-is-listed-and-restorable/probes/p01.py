"""What a path deleted twice shows today, on the in-memory store."""
import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage


def show(label, result):
    errs = [(e.kind.value if hasattr(e.kind, "value") else str(e.kind), e.message) for e in result.errors]
    rows = getattr(result, "rows", None)
    out = []
    for r in rows or []:
        d = {k: getattr(r, k, None) for k in ("path", "status", "version", "vid", "deleted_at", "content")}
        out.append({k: (str(v) if v is not None else None) for k, v in d.items() if v is not None})
    print(f"{label}: success={result.success} rows={out} errors={errs}")


async def main():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.write(path="/a.md", content="one\n")
    d1 = await fs.delete("/a.md")
    show("delete 1", d1)
    show("trash after delete 1", await fs.ls("/.vfs/trash"))
    await fs.write(path="/a.md", content="two\n")
    d2 = await fs.delete("/a.md")
    show("delete 2", d2)
    show("ls trash", await fs.ls("/.vfs/trash"))
    show("stat trash", await fs.stat("/.vfs/trash/a.md"))
    show("read trash", await fs.read("/.vfs/trash/a.md"))
    v = await fs.versions("/.vfs/trash/a.md")
    print("versions trash:", v.success, [(str(e.kind), e.message) for e in v.errors])
    g = await fs.grep("one", paths=["/.vfs/trash"])
    show("grep one in trash", g)
    g = await fs.grep("two", paths=["/.vfs/trash"])
    show("grep two in trash", g)
    show("restore if_vid=delete1 vid", await fs.restore("/a.md", if_vid=d1.rows[0].vid))
    r = await fs.restore("/a.md")
    show("restore plain", r)
    show("read live", await fs.read("/a.md"))
    v = await fs.versions("/a.md")
    print("versions live:", v.success, [(x.version, x.vid) for x in v.rows])
    show("ls trash after restore", await fs.ls("/.vfs/trash"))
    # a deleted directory's vid while a member comes back
    await fs.mkdir("/d")
    await fs.write(path="/d/f.md", content="f\n")
    await fs.write(path="/d/g.md", content="g\n")
    dd = await fs.delete("/d")
    show("delete /d", dd)
    show("stat trash /d before", await fs.stat("/.vfs/trash/d"))
    show("restore member to /g.md", await fs.restore("/d/g.md", to="/g.md"))
    show("stat trash /d after", await fs.stat("/.vfs/trash/d"))
    show("ls trash /d", await fs.ls("/.vfs/trash/d"))


asyncio.run(main())
