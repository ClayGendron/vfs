"""A deleted row left beneath a purged directory (a root older than its separately deleted child, as clock skew
between two processes makes it), then a copy or move that lands a subtree over it."""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
TRASH = Path("/.vfs/trash")


def errs(r):
    return [(e.kind.value if hasattr(e.kind, "value") else e.kind, e.message) for e in r.errors]


async def rows(s, path):
    entry = s._host.tables.entry
    async with s._host.session_factory() as session:
        out = await session.execute(select(entry.c.id, entry.c.version, entry.c.deleted_at.isnot(None)).where(entry.c.path == path))
        return [tuple(r) for r in out]


async def main(url: str | None, schema: str | None, op: str) -> None:
    s = DatabaseStorage(url=url, schema=schema) if url else InMemoryStorage()
    assert (await s.write(entries=[Entry(path=Path("/d/x.txt"), content="old\n")], parents=True, authority=SYSTEM)).success
    assert (await s.delete(path=Path("/d/x.txt"), authority=SYSTEM)).success
    assert (await s.delete(path=Path("/d"), authority=SYSTEM)).success
    entry = s._host.tables.entry
    async with s._host.session_factory() as session, session.begin():
        await session.execute(update(entry).where(entry.c.path == "/d").values(deleted_at=datetime.now(UTC) - timedelta(days=200)))
    swept = await s.sweep(path=TRASH, authority=SYSTEM)
    print("retention:", swept.success, [o.path for o in swept.observations], errs(swept))
    print("rows at /d:", await rows(s, "/d"), "rows at /d/x.txt:", await rows(s, "/d/x.txt"))
    assert (await s.write(entries=[Entry(path=Path("/src/x.txt"), content="new\n")], parents=True, authority=SYSTEM)).success
    try:
        verb = s.copy if op == "copy" else s.move
        r = await verb(operations=[ResolvedPair(Path("/src"), Path("/d"))], authority=SYSTEM)
        print(op, r.success, errs(r), [(str(o.path), o.status) for o in r.observations])
    except Exception as exc:  # noqa: BLE001
        print(op, "raised", type(exc).__name__, str(exc)[:200])
    print("rows at /d/x.txt (id, version, deleted):", await rows(s, "/d/x.txt"))
    for label, call in (
        ("stat", lambda: s.stat(path=Path("/d/x.txt"), authority=SYSTEM)),
        ("read", lambda: s.read(path=Path("/d/x.txt"), authority=SYSTEM)),
        ("if_absent write", lambda: s.write(entries=[Entry(path=Path("/d/x.txt"), content="z\n")], if_absent=True, authority=SYSTEM)),
        ("plain write", lambda: s.write(entries=[Entry(path=Path("/d/x.txt"), content="w\n")], authority=SYSTEM)),
        ("delete", lambda: s.delete(path=Path("/d/x.txt"), authority=SYSTEM)),
        ("restore", lambda: s.restore(path=Path("/d/x.txt"), authority=SYSTEM)),
    ):
        try:
            r = await call()
            print(label, r.success, errs(r), [(str(o.path), getattr(o, "status", None), getattr(o, "version", None)) for o in r.observations][:3])
        except Exception as exc:  # noqa: BLE001
            print(label, "raised", type(exc).__name__, str(exc)[:200])
        print("   rows at /d/x.txt:", await rows(s, "/d/x.txt"))
    await s.close()


if __name__ == "__main__":
    url = sys.argv[1] if sys.argv[1] != "-" else None
    asyncio.run(main(url, sys.argv[2] if sys.argv[2] != "-" else None, sys.argv[3]))
