"""A named caller's ``tree`` on Postgres with no statistics, by how many grants it holds: whole, and one page.

Four files a folder, the first so many folders granted to the caller one by one, every label ``none``. ``dev`` runs
the verb; the decided side runs the prototype, with the page's limit or with none. A run on ``dev`` over 1,000
folders and one grant, with no statistics, was still in its first statement after two minutes and was stopped, so
the sizes here are smaller and doubled.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio

from candidate import run
from world import ANN, SYSTEM, analyze, cost, ok, store

from vfs.models import Entry
from vfs.paths import Path


CASES = [
    *((folders, 1, False) for folders in (60, 120, 240)),
    (240, 20, False),
    (240, 200, False),
    (240, 1, True),
    (240, 20, True),
    (240, 200, True),
]


async def main() -> None:
    print("folders | grants | statistics | call | rows | dev: statements, (rows visited, blocks) | decided: (rows visited, blocks) | same rows")
    for folders, grants, statistics in CASES:
        for _ in (0,):
            before = {}
            for decided in (False, True):
                async with store("pg", decided=decided) as storage:
                    ok(await storage.mkdir(path=Path("/w"), authority=SYSTEM))
                    await fill(storage, folders)
                    await grant(storage, grants)
                    if statistics:
                        await analyze(storage)
                    for limit in (None, 100):
                        if not decided:
                            answer, count, work = await cost(
                                storage, lambda n=limit: storage.tree(path=Path("/w"), limit=n, authority=ANN)
                            )
                            before[limit] = [str(row.path) for row in answer.rows], count, work
                            continue
                        got, work = await run(storage, ANN, "/w", limit=None if limit is None else limit + 1)
                        shown, count, was = before[limit]
                        call = "whole" if limit is None else f"limit={limit}"
                        same = got[: len(shown)] == shown
                        print(folders, grants, statistics, call, len(shown), f"{count}, {was}", work, same, sep=" | ", flush=True)


async def fill(storage, folders: int) -> None:
    # The posture first, so no row is relabelled and no dead version of one is left behind.
    ok(await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
    files = [Entry(path=Path(f"/w/d{d:04d}/f{f}.txt"), content="x") for d in range(folders) for f in range(4)]
    ok(await storage.write(entries=files, parents=True, authority=SYSTEM))


async def grant(storage, count: int) -> None:
    for at in range(count):
        ok(await storage.grant(path=Path(f"/w/d{at:04d}"), principal="ann", level="read", authority=SYSTEM))


asyncio.run(main())
