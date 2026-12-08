"""Probe A: how a posture is stored, read, inherited and overwritten, counted in statements.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path as OsPath

sys.path.insert(0, ".")

from tests.support.statements import recorded  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import Principal  # noqa: E402
from vfs.ops import RUNGS  # noqa: E402
from vfs.paths import Path  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))
ADA = Authority.of(Principal("ada", kind="user"))


def show(label: str, outcome) -> None:
    errors = [(e.kind, e.path, e.message) for e in outcome.errors]
    print(f"  {label}: success={outcome.success} errors={errors}")


def rows(database: str, sql: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-a-")
    database = str(OsPath(folder) / "storage.db")
    storage = SQLiteStorage(path=database)
    fs = AsyncVirtualFileSystem(storage=storage)
    print("RUNGS:", RUNGS)

    print("\n1. A fresh file system: what everyone holds at / is a stored row")
    listed = await fs.grants("/", authority=SYSTEM)
    print("  grants('/'):", [(g.path_prefix, g.principal_id, g.level, g.granted_by) for g in listed.grants or ()])
    print("  vfs_grants rows:", rows(database, "SELECT principal_id, path_prefix, level, granted_by, revision FROM vfs_grants"))

    print("\n2. Three files written as the system actor")
    wrote = await storage.write(
        entries=[
            Entry(path="/policies/mfa.md", content="a\n", kind="file"),
            Entry(path="/policies/passwords.md", content="b\n", kind="file"),
            Entry(path="/runbooks/reset-mfa.md", content="c\n", kind="file"),
        ],
        parents=True,
        authority=SYSTEM,
    )
    show("write", wrote)
    print("  labels:", rows(database, "SELECT path, everyone_level FROM vfs_entries ORDER BY path"))

    print("\n3. set_posture('/', 'read') directly on the storage, as the system actor: statements counted")
    seen = recorded(storage)
    set_root = await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)
    show("set_posture", set_root)
    print("  relabel:", set_root.relabel)
    print("  statements:", len(seen), "verbs:", seen.verbs())
    print("  transactions (BEGIN):", sum(1 for s in seen if s.startswith("BEGIN")))
    print("  vfs_grants rows:", rows(database, "SELECT principal_id, path_prefix, level, granted_by FROM vfs_grants ORDER BY path_prefix"))
    print("  labels:", rows(database, "SELECT path, everyone_level FROM vfs_entries ORDER BY path"))

    print("\n4. set_posture('/runbooks', 'read_write'): statements counted")
    seen.clear()
    set_run = await storage.set_posture(path=Path("/runbooks"), posture="read_write", authority=SYSTEM)
    show("set_posture", set_run)
    print("  relabel:", set_run.relabel)
    print("  statements:", len(seen), "verbs:", seen.verbs())
    print("  labels:", rows(database, "SELECT path, everyone_level FROM vfs_entries ORDER BY path"))

    print("\n5. The same posture set again: is anything written?")
    seen.clear()
    again = await storage.set_posture(path=Path("/runbooks"), posture="read_write", authority=SYSTEM)
    show("set_posture again", again)
    print("  relabel:", again.relabel)
    print("  statements:", len(seen), "mutations:", len(seen.mutations()), "verbs:", seen.verbs())

    print("\n6. A posture at a path that holds no row")
    seen.clear()
    ghost = await storage.set_posture(path=Path("/not/there/yet"), posture="none", authority=SYSTEM)
    show("set_posture at an absent path", ghost)
    print("  statements:", len(seen))
    made = await storage.write(entries=[Entry(path="/not/there/yet/new.md", content="n\n", kind="file")], parents=True, authority=SYSTEM)
    show("system write under a 'none' posture", made)
    print("  labels:", rows(database, "SELECT path, everyone_level FROM vfs_entries WHERE path LIKE '/not%' ORDER BY path"))

    print("\n7. What the caller local_mcp sees: inherited from the nearest posture above")
    for path in ("/policies/passwords.md", "/runbooks/reset-mfa.md", "/not/there/yet/new.md"):
        read = await fs.read(path, authority=LOCAL)
        show(f"read {path}", read)
    over = await fs.write(path="/policies/passwords.md", content="changed\n", authority=LOCAL)
    show("write over /policies/passwords.md", over)
    fresh = await fs.write(path="/policies/new.md", content="new\n", authority=LOCAL)
    show("write new /policies/new.md", fresh)
    ok = await fs.write(path="/runbooks/reset-mfa.md", content="changed\n", authority=LOCAL)
    show("write over /runbooks/reset-mfa.md", ok)
    sysw = await fs.write(path="/policies/passwords.md", content="system\n", authority=SYSTEM)
    show("system write under 'read' through the file system", sysw)

    print("\n8. Is there a way to remove a posture row?")
    rev = await storage.revoke(path=Path("/runbooks"), principal="*", authority=SYSTEM)
    show("revoke('/runbooks', '*')", rev)
    rev2 = await fs.revoke("/runbooks", "*", authority=SYSTEM)
    show("fs.revoke('/runbooks', '*')", rev2)
    gr = await fs.grant("/runbooks", "*", "read", authority=SYSTEM)
    show("fs.grant('/runbooks', '*', 'read')", gr)

    print("\n9. Restating the inherited level at /runbooks gives what removal would")
    seen.clear()
    restate = await storage.set_posture(path=Path("/runbooks"), posture="read", authority=SYSTEM)
    show("set_posture('/runbooks', 'read')", restate)
    print("  relabel:", restate.relabel, "statements:", len(seen))
    blocked = await fs.write(path="/runbooks/reset-mfa.md", content="again\n", authority=LOCAL)
    show("write over /runbooks/reset-mfa.md", blocked)
    print("  grants('/runbooks'):", [(g.path_prefix, g.principal_id, g.level) for g in (await fs.grants("/runbooks", authority=LOCAL)).grants or ()])

    print("\n10. A grant to a named principal is a different row and is untouched by a posture write")
    granted = await fs.grant("/policies", "ada", "read_write", authority=SYSTEM)
    show("grant ada read_write at /policies", granted)
    await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)
    await storage.set_posture(path=Path("/policies"), posture="list", authority=SYSTEM)
    print("  vfs_grants rows:", rows(database, "SELECT principal_id, path_prefix, level FROM vfs_grants ORDER BY path_prefix, principal_id"))
    show("ada writes /policies/mfa.md", await fs.write(path="/policies/mfa.md", content="ada\n", authority=ADA))
    show("local_mcp reads /policies/mfa.md", await fs.read("/policies/mfa.md", authority=LOCAL))

    print("\n11. Every level is accepted by set_posture, and a word that is no level is refused")
    for level in RUNGS:
        out = await fs.set_posture("/x", level, authority=SYSTEM)
        print(f"  {level}: success={out.success}")
    bad = await fs.set_posture("/x", "write", authority=SYSTEM)  # type: ignore[arg-type]
    show("set_posture('/x', 'write')", bad)
    await fs.close()


asyncio.run(main())
