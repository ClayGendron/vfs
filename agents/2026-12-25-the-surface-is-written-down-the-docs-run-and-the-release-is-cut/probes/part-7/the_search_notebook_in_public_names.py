"""Can the search notebook be told with names of ``vfs`` alone, a small corpus of its own, and no network?

Each step is one code cell of the notebook as it would be rewritten. Run from the repository root:
``timeout 180 uv run python <this file>``.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage

FILES = {
    "/runbooks/restart.md": "# Restart a service\n\nDrain the queue before the restart.\nThen restart one host at a time.\n",
    "/runbooks/rollback.md": "# Roll back a release\n\nA rollback restores the last good release.\nDrain the queue first.\n",
    "/policies/access.md": "# Access\n\nEvery login needs a second factor.\n",
    "/src/queue.py": "def drain(queue):\n    \"\"\"Empty the queue before a restart.\"\"\"\n    while queue:\n        queue.pop()\n",
}


async def main() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    written = await fs.write([Entry(path=p, content=c) for p, c in FILES.items()], parents=True)
    print("- written:", written.success, len(written.rows))
    print("- rebuild:", (await storage.rebuild()).success)

    ranking = await fs.search("drain the queue before a restart", limit=3)
    print("- type:", type(ranking).__name__, "; paths:", [str(row.path) for row in ranking.rows])
    row = ranking.rows[0]
    print("- fields of a hit:", [name for name in type(row).model_fields])
    for region in row.regions or ():
        print("- region:", region.start, region.end, "preview", region.preview_start, region.preview_end, repr(region.preview)[:90])
    print("- text of the answer:")
    print("\n".join("    " + line for line in str(ranking).splitlines()))
    scoped = await fs.search("drain the queue", ext=("py",))
    print("- scoped to py:", [str(r.path) for r in scoped.rows])

    await fs.write(path="/notes/lantern.md", content="A lantern is a signal that a mount went dark.\n", parents=True)
    fresh = await fs.search("lantern signal")
    print("- found before a second rebuild:", [str(r.path) for r in fresh.rows])
    print("- lexical_stats:", ranking.lexical_stats)

    docs = InMemoryStorage()
    await fs.add_mount(docs, "/docs")
    await fs.write(path="/docs/queue.md", content="The queue is drained at midnight.\n")
    await docs.rebuild()
    across = await fs.search("queue")
    print("- across two mounts:", [str(r.path) for r in across.rows])
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
