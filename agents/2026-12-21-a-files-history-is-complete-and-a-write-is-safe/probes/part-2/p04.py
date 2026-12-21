"""Whether one deleted row is found by its path and the time of its delete, by a seek, on SQLite."""
import asyncio
import sys
from datetime import UTC, datetime

from sqlalchemy import select, text

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage

STAMP = "%Y%m%dT%H%M%S%fZ"


async def main(storage):
    fs = AsyncVirtualFileSystem(storage=storage)
    stamps = []
    for body in ("one\n", "two\n", "three\n"):
        await fs.write(path="/a.md", content=body)
        deleted = await fs.delete("/a.md")
        stamps.append(deleted.rows[0].deleted_at.astimezone(UTC).strftime(STAMP))
    await fs.mkdir("/d")
    await fs.write(path="/d/f.md", content="f\n")
    gone = await fs.delete("/d")
    d_stamp = gone.rows[0].deleted_at.astimezone(UTC).strftime(STAMP)
    print("stamps of /a.md:", stamps, "distinct:", len(set(stamps)))
    host = storage._host
    entry = host.tables.entry
    async with host.session_factory() as session:
        for stamp in stamps:
            at = datetime.strptime(stamp, STAMP).replace(tzinfo=UTC)
            stmt = select(entry.c.entry_id, entry.c.version, entry.c.trash_root_id).where(
                entry.c.path == "/a.md", entry.c.deleted_at == at, entry.c.deleted_at.is_not(None)
            )
            rows = (await session.execute(stmt)).all()
            print(f"/a.md at {stamp}: rows={len(rows)} root={rows[0].entry_id == rows[0].trash_root_id}")
        at = datetime.strptime(d_stamp, STAMP).replace(tzinfo=UTC)
        member = (
            await session.execute(
                select(entry.c.entry_id, entry.c.trash_root_id).where(
                    entry.c.path == "/d/f.md", entry.c.deleted_at == at, entry.c.deleted_at.is_not(None)
                )
            )
        ).all()
        print(f"/d/f.md at the stamp of /d: rows={len(member)} member={member[0].entry_id != member[0].trash_root_id}")
        raw = "SELECT entry_id FROM vfs_entries WHERE path = '/a.md' AND deleted_at = '2026-01-01 00:00:00.000000' AND deleted_at IS NOT NULL"
        plan = (await session.execute(text("EXPLAIN QUERY PLAN " + raw))).all()
        print("plan, point:", [row[-1] for row in plan])
        raw = (
            "SELECT e.path, e.deleted_at, e.id = (SELECT n.id FROM vfs_entries n WHERE n.path = e.path AND n.deleted_at IS NOT NULL "
            "ORDER BY n.deleted_at DESC, n.name_generation DESC LIMIT 1) AS newest FROM vfs_entries e "
            "WHERE e.deleted_at IS NOT NULL AND e.path > '/' ORDER BY e.path, e.deleted_at DESC, e.name_generation DESC LIMIT 50"
        )
        plan = (await session.execute(text("EXPLAIN QUERY PLAN " + raw))).all()
        print("plan, listing:", [row[-1] for row in plan])
        print("listing:", [(r[0], bool(r[2])) for r in (await session.execute(text(raw))).all()])


kind = sys.argv[1]
store = InMemoryStorage() if kind == "memory" else SQLiteStorage(sys.argv[2])
asyncio.run(main(store))
