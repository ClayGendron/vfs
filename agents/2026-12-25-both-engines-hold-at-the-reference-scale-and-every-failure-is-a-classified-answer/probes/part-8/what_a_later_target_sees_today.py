"""What a later pair or target of one call sees of an earlier one's parent bump, today, on SQLite.

    timeout 120 uv run python what_a_later_target_sees_today.py

Prints versions, answers and statement counts, never seconds.
"""

from __future__ import annotations

import asyncio
from collections import Counter

from sqlalchemy import event, select

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import ResolvedPair


async def fresh(*files: str, dirs: tuple[str, ...] = ()) -> InMemoryStorage:
    storage = InMemoryStorage()
    entries = [Entry(path=Path(p), content="x") for p in files]
    entries += [Entry(path=Path(p), kind="directory") for p in dirs]
    assert (await storage.write(entries=entries, parents=True)).success
    return storage


async def versions(storage: InMemoryStorage) -> dict[str, int]:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        rows = await session.execute(select(entry.c.path, entry.c.deleted_at, entry.c.version).order_by(entry.c.path))
        return {r.path + (" (deleted)" if r.deleted_at else ""): r.version for r in rows}


def pairs(*moves: tuple[str, str]) -> list[ResolvedPair]:
    return [ResolvedPair(src=Path(s), dest=Path(d)) for s, d in moves]


def said(result) -> str:
    return "ok" if result.success else str([(str(e.kind), e.path, (e.data or {}).get("vid", "")) for e in result.errors])


async def counted(storage, call) -> tuple[object, int]:
    seen: list[str] = []
    note = lambda conn, cursor, statement, *rest: seen.append(statement)  # noqa: E731
    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", note)
    result = await call
    event.remove(engine, "before_cursor_execute", note)
    return result, Counter("vfs_lock" in s for s in seen)[True], len(seen)


async def main() -> None:
    storage = await fresh("/a/x")
    print("before a delete of /a/x and then /a with cascade=False:", await versions(storage))
    print("  ", said(await storage.delete(paths=[Path("/a/x"), Path("/a")], cascade=False)), await versions(storage))

    storage = await fresh("/a/x", dirs=("/d",))
    print("before /a/x -> /d/x and then /d -> /e in one move:", await versions(storage))
    print("  ", said(await storage.move(operations=pairs(("/a/x", "/d/x"), ("/d", "/e")))), await versions(storage))

    storage = await fresh("/a/x", dirs=("/d",))
    stat = await storage.stat(path=Path("/d"))
    held = {Path("/d"): stat.rows[0].vid}
    print("the same move with the vid /d had before the call:", end=" ")
    print(said(await storage.move(operations=pairs(("/a/x", "/d/x"), ("/d", "/e")), if_vids=held)))

    storage = await fresh("/a/x", "/a/y", dirs=("/d",))
    print("before two files move from /a to /d, and one renames inside /d:", await versions(storage))
    result = await storage.move(operations=pairs(("/a/x", "/d/x"), ("/a/y", "/d/y"), ("/d/x", "/d/z")))
    print("  ", said(result), await versions(storage))

    for name, act in {
        "delete": lambda s: s.delete(path=Path("/a/x")),
        "move": lambda s: s.move(operations=pairs(("/a/x", "/d/x"))),
        "copy": lambda s: s.copy(operations=pairs(("/a/x", "/d/x"))),
        "restore": lambda s: s.restore(path=Path("/g/x")),
        "destroy": lambda s: s.destroy(path=Path("/.vfs/trash/g/x")),
    }.items():
        storage = await fresh("/a/x", "/g/x", dirs=("/d",))
        await storage.delete(path=Path("/g/x"))
        result, locks, sent = await counted(storage, act(storage))
        print(f"{name} of one file: {said(result)}, {sent} statements, {locks} of them the lock row")


asyncio.run(main())
