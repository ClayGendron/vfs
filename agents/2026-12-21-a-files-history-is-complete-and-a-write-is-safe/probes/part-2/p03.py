"""How grep and search are scoped to the trash, and what they find at a path deleted twice."""
import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage


def show(label, result):
    errs = [(str(e.kind), e.message) for e in result.errors]
    out = [(str(r.path), str(getattr(r, "deleted_at", None))) for r in getattr(result, "rows", [])]
    print(f"{label}: success={result.success} rows={out} errors={errs}")


async def main():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for body in ("alpha one\n", "beta two\n"):
        await fs.write(path="/a.md", content=body)
        await fs.delete("/a.md")
    for pattern in ("one", "two"):
        show(f"grep {pattern} globs", await fs.grep(pattern, globs=("/.vfs/trash/**",)))
        show(f"grep {pattern} paths file", await fs.grep(pattern, paths=["/.vfs/trash/a.md"]))
    for query in ("alpha", "beta"):
        try:
            show(f"search {query}", await fs.search(query, paths=["/.vfs/trash/a.md"]))
        except Exception as exc:  # the probe reports what the call does
            print("search raised", type(exc).__name__, exc)


asyncio.run(main())
