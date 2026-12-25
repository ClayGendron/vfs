"""A whole call as one statement and as pages, and a page by its size, on both engines.

The store holds four parts of FILES live rows each: granted folders, an open folder, a folder of the caller's own and a
closed one, laid down in no order. Unless told otherwise 2,000 deletes lie at one path of each of the first three. The states of the
statistics are ``never``, ``young`` (analyzed when the store held its folders alone), ``before`` the deletes and
``after`` them. Autovacuum is off on Postgres. With ``pieces`` the ranges are sent as values on Postgres; without it
more than SENT_RANGES grants are read by the statement.

    uv run python <this file> pg|sqlite <state> <granted folders> <files a part> [pieces] [no-deletes] [no-order]
"""

from __future__ import annotations

import asyncio
import json
import random
import sys

from whole import ORDERED, whole

from amended import run
from sqlalchemy import text
from world import ANN, SYSTEM, analyze, bulk, ok, store, visited

from vfs.paths import Path
from vfs.storage.backends.database.rights import Visibility

ENGINE, STATE, GRANTS, FILES = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
DELETES = 0 if "no-deletes" in sys.argv else 2_000


async def lay(storage) -> None:
    if ENGINE == "pg":
        async with storage._host.engine.begin() as connection:
            table = storage._host.tables.entry.fullname
            await connection.execute(text(f"ALTER TABLE {table} SET (autovacuum_enabled = false)"))
    granted = [f"/g/d{at:04d}" for at in range(GRANTS)]
    for folder in ["/closed", "/g", "/open", "/own", *granted]:
        ok(await storage.mkdir(path=Path(folder), authority=SYSTEM))
    ok(await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
    ok(await storage.set_posture(path=Path("/open"), posture="read", authority=SYSTEM))
    for path in granted:
        ok(await storage.grant(path=Path(path), principal="ann", level="read", authority=SYSTEM))
    if STATE == "young":
        await analyze(storage)
    names = [f"f{at:06d}.txt" for at in range(FILES)]
    random.Random(10).shuffle(names)
    for at in range(0, FILES, 5_000):
        await bulk(storage, "/closed", names[at : at + 5_000])
        await bulk(storage, "/open", names[at : at + 5_000], level="read")
        await bulk(storage, "/own", names[at : at + 5_000], owner="ann")
    for folder in granted:
        await bulk(storage, folder, names[: FILES // GRANTS])
    if STATE == "before":
        await analyze(storage)
    await bulk(storage, "/open", ["again.txt"] * DELETES, level="read", deleted=True)
    await bulk(storage, "/own", ["again.txt"] * DELETES, owner="ann", deleted=True)
    await bulk(storage, granted[0], ["again.txt"] * DELETES, deleted=True)
    if STATE == "after":
        await analyze(storage)


async def scans(storage, seen) -> str:
    if ENGINE == "sqlite":
        return ""
    names: set[str] = set()
    async with storage._host.engine.connect() as connection:
        await connection.exec_driver_sql(
            "SELECT set_config('jit','off',true), set_config('plan_cache_mode','force_custom_plan',true)"
        )
        for sql, bound in seen:
            raw = (await connection.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, bound)).scalar_one()
            names |= set(visited((raw if isinstance(raw, list) else json.loads(raw))[0]["Plan"])[2])
    return " ".join(sorted(n.removeprefix("ix_vfs_entries_") for n in names))


async def main() -> None:
    ORDERED[0] = "no-order" not in sys.argv
    if "pieces" in sys.argv:
        Visibility._reading = lambda self: None
    told = "".join(f", {word}" for word in sys.argv[5:])
    async with store(ENGINE, decided=True) as storage:
        await lay(storage)
        head = f"{ENGINE} | {STATE} | {GRANTS}{told} | {FILES}"
        for name, who, root in (
            ("system", SYSTEM, "/open"),
            ("system", SYSTEM, "/"),
            ("ann", ANN, "/g"),
            ("ann", ANN, "/open"),
            ("ann", ANN, "/own"),
            ("ann", ANN, "/"),
        ):
            shapes: list = []
            rows, sent, work = await whole(storage, who, root, shapes=shapes)
            print(f"| {head} | {name} {root} | whole, one statement | {len(rows)} | {sent} | {work} | {await scans(storage, shapes)} |", flush=True)
            shapes = []
            again, work = await run(storage, who, root, limit=None, shapes=shapes)
            assert again == rows
            print(f"| {head} | {name} {root} | whole, in pages of 10,000 | {len(rows)} | {len(shapes)} | {work} | |", flush=True)
            for size in (1_001, 10_001):
                shapes = []
                rows, work = await run(storage, who, root, limit=size, shapes=shapes)
                print(f"| {head} | {name} {root} | a page of {size} | {len(rows)} | 1 | {work} | {await scans(storage, shapes)} |", flush=True)


asyncio.run(main())
