"""A file the caller of a served folder wrote, after the config file closes its path: with the owner floor as it is today, and with the floor off as the amended spec 7 decides (emulated here by patching the three places the setting would reach)."""
from __future__ import annotations

import asyncio
import contextlib
import sqlite3
import tempfile
from pathlib import Path as OsPath

import vfs.storage.backends.database.rights as rights_module
import vfs.storage.backends.database.topology as topology_module
import vfs.storage.backends.database.writes as writes_module
from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage
from vfs.authority import Principal

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))
LINES = [
    "cat /runbooks/new.md",
    "echo more >> /runbooks/new.md",
    "ls /runbooks",
    "mv /runbooks/new.md /runbooks/moved.md",
    "rm /runbooks/new.md",
    "cat /runbooks/old.md",
]


@contextlib.contextmanager
def floor_off():
    """What `owner_floor=False` does: no owner arm is compiled, and a new row records no owner."""
    compile_ = rights_module.Resolution.compile.__func__
    saved = (rights_module.Resolution.compile, writes_module.owner_for, topology_module.owner_for)

    def compile_off(cls, closures, rows, *, owner_floor, pending):
        return compile_(cls, closures, rows, owner_floor=False, pending=pending)

    rights_module.Resolution.compile = classmethod(compile_off)
    writes_module.owner_for = lambda authority, declared=None: None
    topology_module.owner_for = lambda authority, declared=None: None
    try:
        yield
    finally:
        rights_module.Resolution.compile, writes_module.owner_for, topology_module.owner_for = saved


async def sh(fs, text):
    r = await fs.cli(text, authority=LOCAL)
    print(f"    $ {text}\n      exit={r.exit_code} out={r.stdout!r} err={r.stderr!r}")
    return r.exit_code


def owners(db):
    with sqlite3.connect(db) as c:
        return c.execute(
            "SELECT path, owner_id, deleted_at IS NOT NULL FROM vfs_entries WHERE path LIKE '/runbooks%' ORDER BY path, deleted_at"
        ).fetchall()


async def scenario(title, off):
    print(f"== {title}")
    folder = tempfile.mkdtemp(prefix="l-")
    db = str(OsPath(folder) / "storage.db")
    st = SQLiteStorage(path=db)
    await st.write(entries=[Entry(path="/runbooks/old.md", content="seed\n", kind="file")], parents=True, authority=SYSTEM)
    fs = AsyncVirtualFileSystem(storage=st, permissions="read_write")
    ctx = floor_off() if off else contextlib.nullcontext()
    with ctx:
        print("  posture / read_write; local_mcp writes /runbooks/new.md and mkdir /runbooks/d")
        await sh(fs, "echo secret > /runbooks/new.md")
        await sh(fs, "mkdir /runbooks/d")
        print("  rows (path, owner_id, deleted):", owners(db))
        await st.set_posture(path="/runbooks", posture="none", authority=SYSTEM)
        print("  the file closes /runbooks: set_posture /runbooks none")
        codes = [await sh(fs, line) for line in LINES]
        print("  the system deletes /runbooks/new.md; local_mcp reads the trash and restores")
        await fs.delete(path="/runbooks/new.md", authority=SYSTEM)
        codes.append(await sh(fs, "cat /.vfs/trash/runbooks/new.md"))
        restored = await fs.restore(path="/runbooks/new.md", authority=LOCAL)
        print(f"    restore verb: success={restored.success} errors={[e.kind for e in restored.errors]}")
        print("  rows (path, owner_id, deleted):", owners(db))
        print(f"  exit codes {codes}; restore success {restored.success}")
    await st.close()


async def host_owned_then_floor_off():
    print("== a row stamped as local_mcp's before the floor is turned off (a host's earlier write)")
    folder = tempfile.mkdtemp(prefix="l2-")
    db = str(OsPath(folder) / "storage.db")
    st = SQLiteStorage(path=db)
    fs = AsyncVirtualFileSystem(storage=st, permissions="read_write")
    await st.write(entries=[Entry(path="/runbooks/old.md", content="seed\n", kind="file")], parents=True, authority=SYSTEM)
    await sh(fs, "echo mine > /runbooks/new.md")
    await st.set_posture(path="/runbooks", posture="none", authority=SYSTEM)
    print("  rows (path, owner_id, deleted):", owners(db))
    await st.close()
    print("  the same database opened again by a storage with the floor off")
    with floor_off():
        st = SQLiteStorage(path=db)
        fs = AsyncVirtualFileSystem(storage=st, permissions="read_write")
        codes = [await sh(fs, line) for line in LINES[:3]]
        await st.close()
    print(f"  exit codes {codes}")


async def main():
    await scenario("today: the owner floor is on", off=False)
    await scenario("the owner floor off", off=True)
    await host_owned_then_floor_off()


asyncio.run(main())
