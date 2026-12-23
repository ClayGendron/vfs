"""grep/search/ls/tree with direct-child globs: does the parent_id shortcut path build and agree with no shortcut."""

import asyncio
import sys

from vfs import DatabaseStorage, Entry
from vfs.paths import Path
from vfs.storage.backends.database import reads as reads_module

URL = sys.argv[1]


async def main():
    storage = DatabaseStorage(url=URL)
    try:
        await storage.write(entries=[
            Entry(path=Path("/users/a/b.txt"), content="lantern one"),
            Entry(path=Path("/users/a/deep/c.txt"), content="lantern two"),
            Entry(path=Path("/users/x.txt"), content="lantern three"),
        ], parents=True)
        original = reads_module._direct_child_parent
        for pattern in ("/users/a/*.txt", "/users/*", "/users/a/b.txt", "/*"):
            out = []
            for cut in (True, False):
                if not cut:
                    reads_module._direct_child_parent = lambda *a, **k: None
                g = await storage.grep(pattern="lantern", globs=(pattern,))
                s = await storage.search(query="lantern", globs=(pattern,))
                reads_module._direct_child_parent = original
                out.append((sorted(str(r.path) for r in g.rows), sorted(str(r.path) for r in s.rows),
                            [str(e)[:100] for e in g.errors + s.errors]))
            print("SAME" if out[0] == out[1] else "DIFF", pattern, out)
    finally:
        await storage.close()


asyncio.run(main())
