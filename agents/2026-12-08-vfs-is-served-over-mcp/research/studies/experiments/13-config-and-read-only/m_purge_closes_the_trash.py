"""A path the old file closed with none and the new file leaves out by exclude: what local_mcp reaches through the trash and restore after the widening, with the apply as spec 7 first wrote it and with the purge the amended spec adds before the widening (emulated with the storage's own purge statements; spec 4's left_out is not built, so a stand-in judges the two lines used)."""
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
NEW_LINES = ["secrets/", "*.secret"]


def stand_in_left_out(path: str, is_directory: bool) -> bool:
    """`secrets/` leaves out a directory named secrets and all below it; `*.secret` a name ending .secret."""
    segments = path.strip("/").split("/")
    directories = segments if is_directory else segments[:-1]
    return "secrets" in directories or segments[-1].endswith(".secret")


def deleted(db):
    with sqlite3.connect(db) as c:
        return c.execute("SELECT path, kind FROM vfs_entries WHERE deleted_at IS NOT NULL ORDER BY path").fetchall()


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
    print(f"    $ {text}\n      exit={r.exit_code} out={r.stdout!r} err={r.stderr!r}")
    return r.exit_code


async def scenario(with_purge: bool):
    print(f"== {'with the purge before the widening' if with_purge else 'as first written: no purge'}")
    folder = tempfile.mkdtemp(prefix="m-")
    db = str(OsPath(folder) / "storage.db")
    st = SQLiteStorage(path=db)
    fs = AsyncVirtualFileSystem(storage=st, permissions="read_write")
    files = {"/secrets/key.md": "hunter2\n", "/a/old.secret": "s1\n", "/a/keep.md": "k\n", "/b/x.secret": "s2\n", "/b/y.md": "y\n"}
    await st.write(entries=[Entry(path=p, content=c, kind="file") for p, c in files.items()], parents=True, authority=SYSTEM)
    print("  old file: /secrets, /a and /b at none; earlier, while closed, /a/old.secret, /a/keep.md and the directory /b were deleted")
    for p in ("/secrets", "/a", "/b"):
        await st.set_posture(path=p, posture="none", authority=SYSTEM)
    for p in ("/a/old.secret", "/a/keep.md", "/b"):
        await fs.delete(path=p, cascade=True, authority=SYSTEM)
    print("  new file: exclude = ['secrets/', '*.secret'] and no posture entries")
    print("  step 1, the floor: every closed path stays none; step 3, the pass deletes /secrets (newly left out)")
    await fs.delete(path="/secrets", cascade=True, authority=SYSTEM)
    print("  deleted rows:", deleted(db))
    if with_purge:
        kinds = dict(deleted(db))
        chosen = [p for p, k in kinds.items() if stand_in_left_out(p, k == "directory")]
        answer = await purge(st, chosen)
        print(f"  step 4, the purge of {chosen}: success={answer.success}")
        print("  deleted rows:", deleted(db))
    print("  the widening: /secrets, /a and /b restated to read_write")
    for p in ("/secrets", "/a", "/b"):
        await st.set_posture(path=p, posture="read_write", authority=SYSTEM)
    codes = []
    for line in ["ls -R /.vfs/trash", "cat /.vfs/trash/secrets/key.md", "cat /.vfs/trash/a/old.secret", "cat /.vfs/trash/a/keep.md"]:
        codes.append(await sh(fs, line))
    for p in ("/secrets", "/a/old.secret", "/b", "/a/keep.md"):
        r = await fs.restore(path=p, authority=LOCAL)
        print(f"    restore {p}: success={r.success} errors={[str(e.kind) for e in r.errors]}")
    for p in ("/secrets/key.md", "/a/old.secret", "/b/x.secret", "/b/y.md", "/a/keep.md"):
        r = await fs.read(path=p, authority=LOCAL)
        print(f"    read {p}: success={r.success}")
    await st.close()


async def main():
    await scenario(with_purge=False)
    await scenario(with_purge=True)


asyncio.run(main())
