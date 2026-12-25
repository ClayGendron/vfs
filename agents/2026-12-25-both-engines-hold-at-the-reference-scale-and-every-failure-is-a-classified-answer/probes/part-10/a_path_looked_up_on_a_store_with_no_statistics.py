"""``stat`` of one path on Postgres, by how many live rows the store holds and how the live side is named.

``dev`` names it by the deletion time, which every index over the live rows alone answers. The part names it by the
generation, zero on a live row, which only the unique key of the path and the generation answers.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio

from world import ANN, SYSTEM, analyze, bulk, cost, ok, store

from vfs.paths import Path
from vfs.storage.backends.database import descent

BY_TIME = descent.tombstone_side


def by_generation(entry, *, trashed):
    return BY_TIME(entry, trashed=True) if trashed else descent.live_generation(entry)


async def main() -> None:
    print("engine | live rows | deleted at the path | statistics | live side named by | caller | rows visited, blocks")
    for engine in ("pg",):
        for files, deleted in ((100, 0), (5_000, 0), (100, 3_000)):
            for statistics in (False, True):
                async with store(engine) as storage:
                    ok(await storage.mkdir(path=Path("/p"), authority=SYSTEM))
                    await bulk(storage, "/p", [f"g{i:05d}.txt" for i in range(files)], level="read")
                    if deleted:
                        await bulk(storage, "/p", ["g00050.txt"] * deleted, level="read", deleted=True)
                    if statistics:
                        await analyze(storage)
                    for name, side in (("deletion time", BY_TIME), ("generation", by_generation)):
                        descent.tombstone_side = side
                        for who, authority in (("system", SYSTEM), ("ann", ANN)):
                            call = lambda a=authority: storage.stat(path=Path("/p/g00050.txt"), authority=a)
                            _, _, work = await cost(storage, call)
                            print(engine, files, deleted, statistics, name, who, work, sep=" | ", flush=True)
                        descent.tombstone_side = BY_TIME


asyncio.run(main())
