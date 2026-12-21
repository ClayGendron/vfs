"""Whether a listing can tell the newest row, an older row and a tied twin with one seek a row, on SQLite."""
import asyncio

from sqlalchemy import text

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage

NEXT_NEWER = (
    "(SELECT n.deleted_at FROM vfs_entries n WHERE n.path = e.path AND n.deleted_at IS NOT NULL "
    "AND (n.deleted_at, n.name_generation) > (e.deleted_at, e.name_generation) "
    "ORDER BY n.deleted_at, n.name_generation LIMIT 1)"
)
LISTING = (
    f"SELECT e.path, e.deleted_at, {NEXT_NEWER} AS next_newer FROM vfs_entries e "
    "WHERE e.deleted_at IS NOT NULL AND e.path > '/' ORDER BY e.path, e.deleted_at, e.name_generation LIMIT 50"
)
RESUME = (
    "SELECT e.path, e.deleted_at FROM vfs_entries e WHERE e.deleted_at IS NOT NULL "
    "AND e.path >= :p AND (e.path > :p OR e.deleted_at > :t) ORDER BY e.path, e.deleted_at, e.name_generation LIMIT 50"
)
SET = (
    "SELECT e.path FROM vfs_entries e WHERE e.trash_root_id = :root AND e.deleted_at IS NOT NULL "
    "AND e.path > '/d/' AND e.path < '/d0' ORDER BY e.path LIMIT 50"
)


async def main():
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    for body in ("one\n", "two\n", "three\n"):
        await fs.write(path="/a.md", content=body)
        await fs.delete("/a.md")
    for name in ("f.md", "g.md"):
        await fs.mkdir("/d")
        await fs.write(path=f"/d/{name}", content="x\n")
        await fs.delete("/d")
    host = storage._host
    async with host.session_factory() as session:
        rows = (await session.execute(text(LISTING))).all()
        for path, deleted_at, next_newer in rows:
            reading = "newest" if next_newer is None else "tied twin" if next_newer == deleted_at else "older"
            print(f"{path:10} {deleted_at} {reading}")
        for name, sql, binds in (
            ("listing", LISTING, {}),
            ("resume", RESUME, {"p": "/a.md", "t": rows[1][1]}),
            ("one deletion's rows", SET, {"root": "x"}),
        ):
            plan = (await session.execute(text("EXPLAIN QUERY PLAN " + sql), binds)).all()
            print(f"plan, {name}:", [row[-1] for row in plan])
        resumed = (await session.execute(text(RESUME), {"p": "/a.md", "t": rows[1][1]})).all()
        print("resumed after the second /a.md:", [(r[0], str(r[1])[-9:]) for r in resumed])
        # A tie made by hand: the oldest /a.md is given the middle row's delete time.
        await session.execute(text("UPDATE vfs_entries SET deleted_at = :t WHERE path = '/a.md' AND deleted_at = :old"), {"t": rows[1][1], "old": rows[0][1]})
        for path, deleted_at, next_newer in (await session.execute(text(LISTING))).all():
            if path == "/a.md":
                reading = "newest" if next_newer is None else "tied twin" if next_newer == deleted_at else "older"
                print(f"after a forced tie: {path} {str(deleted_at)[-9:]} {reading}")


asyncio.run(main())
