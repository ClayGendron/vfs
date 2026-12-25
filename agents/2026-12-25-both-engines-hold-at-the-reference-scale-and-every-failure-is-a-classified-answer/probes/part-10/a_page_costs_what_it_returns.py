"""One page of ``tree`` against the size of the folder, the rows deleted in it and the rows below its bound.

Each world is laid down twice: on the schema of ``dev``, read by the ``tree`` verb, and on the schema the part
decides, read by the prototype in ``candidate.py``. Both are asked for the same ten rows.

    uv run python <this file> sqlite|pg
"""

from __future__ import annotations

import asyncio
import sys

from candidate import run
from world import ANN, SYSTEM, analyze, bulk, cost, ok, store

from vfs.models import Entry
from vfs.paths import Path

PAGE = 10


async def world(storage, posture: str, files: int, deleted: int, below: int) -> None:
    for name in ("/p", "/z"):
        ok(await storage.mkdir(path=Path(name), authority=SYSTEM))
    ok(await storage.write(entries=[Entry(path=Path("/p/a/b/c/d.txt"), content="x")], parents=True, authority=SYSTEM))
    ok(await storage.set_posture(path=Path("/"), posture=posture, authority=SYSTEM))
    ok(await storage.grant(path=Path("/p"), principal="ann", level="read_write", authority=SYSTEM))
    await bulk(storage, "/p", [f"f{i:05d}.txt" for i in range(files)], level=posture)
    await bulk(storage, "/p/a/b/c", [f"f{i:05d}.txt" for i in range(below)], level=posture)
    await bulk(storage, "/z", [f"m{i:05d}.txt" for i in range(20)], level="none", owner="ann")
    for owner in ("sys", "ann"):
        await bulk(storage, "/p", ["again.txt"] * deleted, level=posture, owner=owner, deleted=True)


async def main(engine: str) -> None:
    worlds = [("files", (100, 50, 50)), ("files", (3_000, 50, 50)), ("deleted", (100, 3_000, 50)), ("below", (100, 50, 3_000))]
    print("engine | posture | statistics | grown | caller | call | rows | dev: statements, work | decided: work | same rows")
    for posture in ("none", "read"):
        for statistics in (False, True):
            for grown, size in worlds:
                got = {}
                for decided in (False, True):
                    async with store(engine, decided=decided) as storage:
                        await world(storage, posture, *size)
                        if statistics:
                            await analyze(storage)
                        for name, who in (("system", SYSTEM), ("ann", ANN)):
                            for root, bound in (("/p", None), ("/", None), ("/p", 1), ("/", 2)):
                                key = (name, root, bound)
                                if not decided:
                                    answer, count, work = await cost(
                                        storage,
                                        lambda w=who, r=root, b=bound: storage.tree(path=Path(r), limit=PAGE, max_depth=b, authority=w),
                                    )
                                    got[key] = [str(row.path) for row in answer.rows], count, work
                                    continue
                                rows, work = await run(storage, who, root, limit=PAGE + 1, max_depth=bound)
                                shown, count, before = got[key]
                                call = f"tree {root}" + ("" if bound is None else f" max_depth={bound}")
                                same = rows[: len(shown)] == shown
                                print(f"{engine} | {posture} | {statistics} | {grown} {max(size)} | {name} | {call} | {len(shown)} | {count}, {before} | {work} | {same}", flush=True)


asyncio.run(main(sys.argv[1]))
