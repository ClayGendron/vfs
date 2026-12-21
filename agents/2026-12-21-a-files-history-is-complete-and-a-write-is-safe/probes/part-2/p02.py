"""What grep, glob, tree and a handed row show at a path deleted twice, on the in-memory store."""
import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage


def show(label, result):
    errs = [(str(e.kind), e.message) for e in result.errors]
    out = [(str(r.path), getattr(r, "vid", None), str(getattr(r, "deleted_at", None))) for r in getattr(result, "rows", [])]
    print(f"{label}: success={result.success} rows={out} errors={errs}")


async def main():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for body in ("one\n", "two\n"):
        await fs.write(path="/a.md", content=body)
        await fs.delete("/a.md")
    for pattern in ("one", "two"):
        show(f"grep {pattern}", await fs.grep(pattern, paths=["/.vfs/trash/**"]))
    show("glob", await fs.glob("/.vfs/trash/**"))
    show("tree", await fs.tree("/.vfs/trash"))
    listed = await fs.ls("/.vfs/trash")
    older = listed | listed
    print("union of a listing with itself:", len(older.rows))
    minus = listed - listed
    print("a listing less itself:", len(minus.rows))
    page = await fs.ls("/.vfs/trash", limit=1)
    print("page:", [str(r.path) for r in page.rows], "next_after:", page.next_after)


asyncio.run(main())
