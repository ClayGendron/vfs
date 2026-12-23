"""Compare glob results with and without the PR 137 direct-child parent_id shortcut."""

import asyncio
import sys

from vfs import DatabaseStorage, Entry
from vfs.paths import Path
from vfs.storage.backends.database import reads as reads_module

URL = sys.argv[1]
PATTERNS = ["/users/a?b", "/users/a*b", "/users/a*", "/users/*/b", "/users/{a/b,x}", "/users/a\\/b", "/users/a/*",
            "/users/[a]/b", "/users/a/b?txt", "/users/a/b*", "/users/a/*.txt", "/users/a/{b,c}.txt", "/users/a/b.t?t"]


async def run(storage, pattern):
    res = await storage.glob(patterns=(pattern,))
    return sorted(str(r.path) for r in res.rows), [str(e)[:80] for e in res.errors]


async def main():
    storage = DatabaseStorage(url=URL)
    try:
        await storage.write(entries=[
            Entry(path=Path("/users/a/b"), content="x"),
            Entry(path=Path("/users/a/b.txt"), content="x"),
            Entry(path=Path("/users/axb"), content="x"),
            Entry(path=Path("/users/a/c.txt"), content="x"),
        ], parents=True)
        await storage.delete(paths=[Path("/users/a/c.txt")])
        original = reads_module._direct_child_parent
        for p in PATTERNS:
            with_cut = await run(storage, p)
            reads_module._direct_child_parent = lambda *a, **k: None
            without = await run(storage, p)
            reads_module._direct_child_parent = original
            print("SAME" if with_cut == without else "DIFF", repr(p), "with:", with_cut, "without:", without)
    finally:
        await storage.close()


asyncio.run(main())
