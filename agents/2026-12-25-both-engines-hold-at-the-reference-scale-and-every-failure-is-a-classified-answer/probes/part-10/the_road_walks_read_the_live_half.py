"""``ls`` of a folder of hidden homes on Postgres: the road walks over the whole rights indexes, and over their live half.

The shape measured and not taken. ``dev`` walks ``(everyone_level, path)`` and ``(owner_id, path)``, which hold both sides, so a deleted row is a step
of the walk. Here each index is held apart as a live and a deleted half,
and the walk's one read of an index gains the live side's term, which leaves it the live half alone.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio

import world
from sqlalchemy import Index, literal_column, select, tuple_
from world import ANN, SYSTEM, analyze, bulk, cost, ok, store

from vfs.models import Entry
from vfs.models.rows import _on_side
from vfs.paths import Path
from vfs.storage.backends.database import roads

WHOLE = roads._first_key


def live_half(entry, lead, value, bound):
    row = entry.alias("o")
    after = tuple_(row.c[lead], row.c.path) >= tuple_(value, bound)
    ordered = select(row.c.path, row.c[lead].label("lead")).where(after, row.c.deleted_at.is_(None))
    return ordered.order_by(row.c[lead], row.c.path).limit(literal_column("1")).correlate_except(row).subquery("f")


def halves(storage) -> None:
    table = storage._host.tables.entry
    for index in [i for i in table.indexes if i.name in ("ix_vfs_entries_owner_id", "ix_vfs_entries_everyone_path")]:
        table.indexes.discard(index)
    for name, trashed in (("live", False), ("dead", True)):
        Index(f"ix_half_{name}_level", table.c.everyone_level, table.c.path, **_on_side(trashed=trashed))
        Index(f"ix_half_{name}_owner", table.c.owner_id, table.c.path, **_on_side(trashed=trashed))


async def main() -> None:
    print("deleted rows a home | statistics | schema and walk | rows shown | statements | entry rows visited, blocks")
    for deleted in (0, 40):
        for statistics in (False, True):
            shown = {}
            for decided in (False, True):
                roads._first_key = live_half if decided else WHOLE
                async with store("pg", decided=decided) as storage:
                    ok(await storage.mkdir(path=Path("/h"), authority=SYSTEM))
                    files = [Entry(path=Path(f"/h/u{i:03d}/d/f.txt"), content="x") for i in range(60)]
                    ok(await storage.write(entries=files, parents=True, authority=SYSTEM))
                    ok(await storage.set_posture(path=Path("/h"), posture="none", authority=SYSTEM))
                    for at in range(12):
                        path = Path(f"/tools{at:02d}")
                        ok(await storage.mkdir(path=path, authority=SYSTEM))
                        ok(await storage.grant(path=path, principal="ann", level="read", authority=SYSTEM))
                    ok(await storage.set_posture(path=Path("/h/u030/d"), posture="read", authority=SYSTEM))
                    await bulk(storage, "/h/u040/d", ["mine.txt"], owner="ann", level="none")
                    for at in range(0, 60, 2):
                        if deleted:
                            names = ["again.txt"] * deleted
                            await bulk(storage, f"/h/u{at:03d}/d", names, owner="ann", level="read", deleted=True)
                    if statistics:
                        await analyze(storage)
                    answer, count, work = await cost(storage, lambda: storage.ls(path=Path("/h"), authority=ANN))
                    shown[decided] = [str(row.path) for row in answer.rows]
                    label = "live halves" if decided else "whole, as on dev"
                    print(deleted, statistics, label, len(answer.rows), count, work, sep=" | ", flush=True)
            print("   the same rows:", shown[False] == shown[True], shown[True])


world.decided_schema = halves
asyncio.run(main())
