"""The sweep of every row, live or deleted, at a left-out path after the pass: a row a caller restored, or restored, deleted and restored again, in the window between the pass and the sweep is gone after it, and a row no rule leaves out is untouched."""
from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as OsPath

from sqlalchemy import and_, select

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage
from vfs.authority import Principal
from vfs.paths import Path
from vfs.results import Change, Rows
from vfs.storage.backends.database.descent import tombstone_side
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.trash import _purge, delete_rows

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))


def left_out(paths):
    """Stand-in for spec 4's left_out with the one line exclude = ["old/"]."""
    return [p for p in paths if p == "/old" or p.startswith("/old/")]


def rows(db):
    with sqlite3.connect(db) as c:
        return c.execute("SELECT path, deleted_at IS NOT NULL FROM vfs_entries ORDER BY path, name_generation").fetchall()


async def row_paths(st, after):
    """Every path any row holds, live or deleted, in path order, one page."""
    entry = st._host.tables.entry
    async with st._host.engine.connect() as conn:
        stmt = select(entry.c.path).where(entry.c.path > after).group_by(entry.c.path).order_by(entry.c.path).limit(1000)
        return [r[0] for r in (await conn.execute(stmt)).all()]


async def purge_rows(st, paths):
    """One topology transaction: delete the live rows at the paths with cascade, then purge every deleted row there."""
    entry = st._host.tables.entry
    h = st._host

    async def body(session):
        for chunk in chunked(sorted(paths), h.membership_budget):
            live = (await session.execute(select(entry.c.path).where(and_(entry.c.path.in_(chunk), entry.c.deleted_at.is_(None))))).scalars().all()
            if live:
                answer = await delete_rows(session, h.tables, h.profile, h.parameter_budget, h.membership_budget, targets=[Path._brand(p) for p in sorted(live)], cascade=True, authority=SYSTEM, mint=h.mint)
                assert answer.success, answer.errors
            scope = and_(entry.c.path.in_(chunk), tombstone_side(entry, trashed=True))
            await _purge(session, h.tables, h.profile, h.membership_budget, scope, tombstone_side(entry, trashed=True))
        return Rows[Change](ops=("destroy",), rows=[])

    return await st._execute_topology("destroy", body)


async def sweep(st):
    after, named = "", []
    while page := await row_paths(st, after):
        out = left_out(page)
        if out:
            r = await purge_rows(st, out)
            print(f"    page of {len(page)} paths, left out {out}, purge success={r.success}")
            named += out
        after = page[-1]
    return named


async def sh(fs, text):
    r = await fs.cli(text, authority=LOCAL)
    print(f"    $ {text} -> exit={r.exit_code} out={r.stdout!r}")


async def scenario(name, window):
    print(f"== {name}")
    folder = tempfile.mkdtemp(prefix="w-")
    db = str(OsPath(folder) / "storage.db")
    st = SQLiteStorage(path=db)
    fs = AsyncVirtualFileSystem(storage=st, permissions="read_write")
    await st.write(entries=[Entry(path="/old/a.md", content="secret body\n", kind="file"), Entry(path="/keep.md", content="kept\n", kind="file")], parents=True, authority=SYSTEM)
    print("  the pass deletes /old (newly left out)")
    await fs.delete(path="/old", cascade=True, authority=SYSTEM)
    print("  window, between the pass and the sweep:")
    await window(fs)
    print("  rows (path, deleted) before the sweep:", rows(db))
    print("  the sweep:")
    await sweep(st)
    print("  rows (path, deleted) after the sweep:", rows(db))
    await sh(fs, "cat /old/a.md")
    await sh(fs, "cat /.vfs/trash/old/a.md")
    r = await fs.restore(path="/old", authority=LOCAL)
    print(f"    restore /old -> success={r.success} errors={[str(e.kind) for e in r.errors]}")
    await sh(fs, "cat /keep.md")
    await st.close()


async def restore_once(fs):
    r = await fs.restore(path="/old", authority=LOCAL)
    print(f"    restore /old -> success={r.success} errors={[str(e.kind) for e in r.errors]}")


async def ping_pong(fs):
    await restore_once(fs)
    r = await fs.delete(path="/old/a.md", authority=LOCAL)
    print(f"    rm /old/a.md -> success={r.success}")
    r = await fs.restore(path="/old/a.md", authority=LOCAL)
    print(f"    restore /old/a.md -> success={r.success} errors={[str(e.kind) for e in r.errors]}")
    r = await fs.delete(path="/old/a.md", authority=LOCAL)
    print(f"    rm /old/a.md -> success={r.success}")


async def nothing(fs):
    print("    no call")


async def main():
    await scenario("a restore of /old in the window", restore_once)
    await scenario("restore, delete, restore, delete in the window, leaving a live /old and a deleted /old/a.md", ping_pong)
    await scenario("no call in the window", nothing)


asyncio.run(main())
