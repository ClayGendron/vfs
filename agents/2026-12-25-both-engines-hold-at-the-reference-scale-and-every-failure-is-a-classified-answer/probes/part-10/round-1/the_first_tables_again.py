"""The figures the first prototype gave the spec's tables, measured again with the amended read.

First a page of ten rows of ``/p`` by a caller with one grant on it, posture ``none``, statistics gathered last, in the
four worlds of ``a_page_costs_what_it_returns.py``. Then a caller with one grant and five rows to see over a Postgres
store that was never analyzed, whole and a page of 100, as ``a_store_with_no_statistics_and_many_grants.py`` lays it.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio

from amended import amended_schema, run

import world

world.decided_schema = amended_schema
from world import ANN, SYSTEM, analyze, bulk, ok, store

from vfs.models import Entry
from vfs.paths import Path


async def first(engine: str) -> None:
    for told, files, deleted, below, bound in (
        ("3,000 files", 3_000, 50, 50, None),
        ("100 files and 6,000 deleted at one path", 100, 3_000, 50, None),
        ("100 files and 3,000 three folders down", 100, 50, 3_000, None),
        ("the last, max_depth=1", 100, 50, 3_000, 1),
    ):
        async with store(engine, decided=True) as storage:
            ok(await storage.mkdir(path=Path("/p"), authority=SYSTEM))
            ok(await storage.write(entries=[Entry(path=Path("/p/a/b/c/d.txt"), content="x")], parents=True, authority=SYSTEM))
            ok(await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
            ok(await storage.grant(path=Path("/p"), principal="ann", level="read_write", authority=SYSTEM))
            await bulk(storage, "/p", [f"f{i:05d}.txt" for i in range(files)])
            await bulk(storage, "/p/a/b/c", [f"f{i:05d}.txt" for i in range(below)])
            for owner in ("sys", "ann"):
                await bulk(storage, "/p", ["again.txt"] * deleted, owner=owner, deleted=True)
            await analyze(storage)
            rows, work = await run(storage, ANN, "/p", limit=11, max_depth=bound)
            print(f"| {engine} | {told} | {len(rows)} | {work[0]} |", flush=True)


async def second() -> None:
    for folders in (60, 120, 240):
        async with store("pg", decided=True) as storage:
            ok(await storage.mkdir(path=Path("/w"), authority=SYSTEM))
            ok(await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
            files = [Entry(path=Path(f"/w/d{d:04d}/f{f}.txt"), content="x") for d in range(folders) for f in range(4)]
            ok(await storage.write(entries=files, parents=True, authority=SYSTEM))
            ok(await storage.grant(path=Path("/w/d0000"), principal="ann", level="read", authority=SYSTEM))
            for limit in (None, 101):
                rows, work = await run(storage, ANN, "/w", limit=limit)
                print(f"| pg | {folders} folders, never analyzed, {'whole' if limit is None else 'a page'} | {len(rows)} | {work[0]} |", flush=True)


async def main() -> None:
    print("| engine | store | rows | work |\n|---|---|---|---|")
    for engine in ("sqlite", "pg"):
        await first(engine)
    await second()


asyncio.run(main())
