"""Whether an older deleted row's text is still found once the newest-only term is taken out of the trash view.

The term is removed for the length of the probe by replacing ``liveness_filters`` in the modules that call it;
nothing in the tree is edited. Both rows then report one path, which the spec's dated name is there to fix.
"""
import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.database import descent, listings, reads, scope
from vfs.storage.backends.memory import InMemoryStorage

kept = descent.liveness_filters


def every_deleted_row(entry, profile, *, include_meta, trashed=False):
    terms = kept(entry, profile, include_meta=include_meta, trashed=trashed)
    return [terms[0], *terms[2:]] if trashed else terms


def show(label, result):
    errs = [(str(e.kind), e.message) for e in result.errors]
    out = [(str(r.path), getattr(r, "version", None)) for r in getattr(result, "rows", [])]
    print(f"{label}: rows={out} errors={errs}")


async def main():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for body in ("alpha one\n", "beta two\n"):
        await fs.write(path="/a.md", content=body)
        await fs.delete("/a.md")
    for module in (listings, reads, scope):
        module.liveness_filters = every_deleted_row
    for pattern in ("one", "two"):
        show(f"grep {pattern}", await fs.grep(pattern, globs=("/.vfs/trash/**",)))
    for query in ("alpha", "beta"):
        show(f"search {query}", await fs.search(query, paths=["/.vfs/trash/a.md"]))
    show("glob", await fs.glob("/.vfs/trash/**"))
    show("ls", await fs.ls("/.vfs/trash"))


asyncio.run(main())
