"""Between load and finish: what local_mcp reaches of a newly left-out path's deleted rows at the floor, and whether the purge of deleted rows leaves a row restored in the window."""
from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as OsPath

from sqlalchemy import and_

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage
from vfs.authority import Principal
from vfs.results import Change, Rows
from vfs.storage.backends.database.descent import tombstone_side
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.trash import _purge

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))


def rows(db):
    with sqlite3.connect(db) as c:
        return c.execute("SELECT path, deleted_at IS NOT NULL FROM vfs_entries WHERE path LIKE '/old%' ORDER BY path").fetchall()


async def purge(st, paths):
    entry = st._host.tables.entry

    async def body(session):
        for chunk in chunked(sorted(paths), st._host.membership_budget):
            scope = and_(entry.c.path.in_(chunk), tombstone_side(entry, trashed=True))
            await _purge(session, st._host.tables, st._host.profile, st._host.membership_budget, scope, tombstone_side(entry, trashed=True))
        return Rows[Change](ops=("destroy",), rows=[])

    return await st._execute_topology("destroy", body)


async def sh(fs, text):
    r = await fs.cli(text, authority=LOCAL)
    print(f"    $ {text} -> exit={r.exit_code} out={r.stdout!r}")


async def scenario(stored_old: str):
    print(f"== stored /old at {stored_old}; the new file gives /old read_write (by /) and adds exclude old/; floor at /old = {stored_old}")
    folder = tempfile.mkdtemp(prefix="w-")
    db = str(OsPath(folder) / "storage.db")
    st = SQLiteStorage(path=db)
    fs = AsyncVirtualFileSystem(storage=st, permissions="read_write")
    await st.write(entries=[Entry(path="/old/a.md", content="secret body\n", kind="file")], parents=True, authority=SYSTEM)
    if stored_old != "read_write":
        await st.set_posture(path="/old", posture=stored_old, authority=SYSTEM)
    print("  the start pass deletes /old (newly left out), before the index event")
    await fs.delete(path="/old", cascade=True, authority=SYSTEM)
    print("  window, between admission and finish:")
    await sh(fs, "cat /.vfs/trash/old/a.md")
    r = await fs.restore(path="/old", authority=LOCAL)
    print(f"    restore /old -> success={r.success} errors={[str(e.kind) for e in r.errors]}")
    print("  rows (path, deleted):", rows(db))
    print("  finish: purge of deleted rows at /old and /old/a.md")
    await purge(st, ["/old", "/old/a.md"])
    print("  rows (path, deleted):", rows(db))
    await sh(fs, "cat /old/a.md")
    await sh(fs, "echo more >> /old/a.md")
    await st.close()


async def main():
    await scenario("read_write")
    await scenario("read")


asyncio.run(main())
