"""The rows a page visits and the indexes it reads, by the state of the statistics, the size of the store and the caller.

Four states of the statistics on Postgres, with autovacuum off for the table: never analyzed; analyzed when the store
held its folders alone (``young``); analyzed after the live rows and before the deletes (``before``); analyzed last
(``after``). On SQLite ``never`` is the store's own statistics, laid down before the rows. Two sizes: 100 live files a
folder and 100 deletes at one path of it, then 2,000 and 2,000. The caller holds one folder, five single files or
forty folders. The key of the everyone index and the owner index is the expression the part decides, or the trial
with the generation in the middle.

    uv run python <this file> pg|sqlite expression|generation
"""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import replace

import amended
from amended import amended_schema, run

import world

world.decided_schema = amended_schema
from sqlalchemy import text
from world import ANN, SYSTEM, analyze, bulk, ok, store, visited

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.grants import cover



def holed(rights):
    """*rights* while a change of posture at ``/hole`` is in flight: the labels there are not trusted."""
    return replace(rights, holes=cover("/hole"))




async def lay(storage, state: str, size: int, grants: int) -> None:
    on_pg = storage._host.engine.dialect.name != "sqlite"
    if on_pg:
        async with storage._host.engine.begin() as connection:
            table = storage._host.tables.entry.fullname
            await connection.execute(text(f"ALTER TABLE {table} SET (autovacuum_enabled = false)"))
    folders = ["/closed", "/g", "/hole", "/open", "/own", "/z", "/open/deep"]
    for folder in folders:
        ok(await storage.mkdir(path=Path(folder), authority=SYSTEM))
    for at in range(grants):
        ok(await storage.mkdir(path=Path(f"/g/d{at:03d}"), authority=SYSTEM))
    ok(await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
    for folder in ("/open", "/hole"):
        ok(await storage.set_posture(path=Path(folder), posture="read", authority=SYSTEM))
    held = ["/g"] if grants == 0 else [f"/g/d{at:03d}" for at in range(grants)]
    if grants == 5:
        # Five grants on single files, which stand before the first statistics are gathered.
        held = [f"/g/d{at:03d}/one.txt" for at in range(grants)]
        ok(await storage.write(entries=[Entry(path=Path(path), content="x") for path in held], authority=SYSTEM))
    for path in held:
        ok(await storage.grant(path=Path(path), principal="ann", level="read", authority=SYSTEM))
    if state == "young":
        await analyze(storage)
    files = [f"f{at:05d}.txt" for at in range(size)]
    await bulk(storage, "/closed", files)
    await bulk(storage, "/open", files, level="read")
    await bulk(storage, "/open/deep", files, level="list")
    await bulk(storage, "/hole", files, level="read")
    await bulk(storage, "/own", files, owner="ann")
    await bulk(storage, "/z", files[:20], owner="ann")
    for at in range(max(grants, 1)):
        await bulk(storage, "/g" if grants == 0 else f"/g/d{at:03d}", files[: size if grants == 0 else size // 40])
    if state == "before":
        await analyze(storage)
    await bulk(storage, "/open", ["again.txt"] * size, level="read", deleted=True)
    await bulk(storage, "/open/deep", ["again.txt"] * size, level="list", deleted=True)
    await bulk(storage, "/own", ["again.txt"] * size, owner="ann", deleted=True)
    await bulk(storage, "/g" if grants == 0 else "/g/d000", ["again.txt"] * size, deleted=True)
    if state == "after":
        await analyze(storage)


async def indexes(storage, seen) -> str:
    """The indexes the recorded statements' entry scans read, shortened, or the steps' engine's nothing."""
    if storage._host.engine.dialect.name == "sqlite":
        return ""
    names: set[str] = set()
    async with storage._host.engine.connect() as connection:
        await connection.exec_driver_sql("SELECT set_config('jit','off',true), set_config('plan_cache_mode','force_custom_plan',true)")
        for sql, bound in seen:
            raw = (await connection.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, bound)).scalar_one()
            names |= set(visited((raw if isinstance(raw, list) else json.loads(raw))[0]["Plan"])[2])
            names.discard("Bitmap Index Scan")
    return " ".join(sorted(n.removeprefix("ix_vfs_entries_") for n in names))


HELD = {0: "one folder", 5: "five files", 40: "forty folders"}
CALLS = [
    ("system", "/", None, None, None, 11),
    ("system", "/open", None, 1, None, 11),
    ("ann", "/", None, None, None, 11),
    ("ann", "/open", None, None, None, 11),
    ("ann", "/own", None, None, None, 11),
    ("ann", "/", "/open/f00090.txt", None, None, 11),
    ("ann", "/", None, None, holed, 11),
    ("ann", "/open", None, 1, None, 11),
    ("ann", "/own", None, None, holed, 11),
    ("ann", "/z", None, None, None, 11),
    ("ann", "/", None, 2, None, 11),
    ("ann", "/own", None, 1, None, 11),
    ("system", "/open", None, None, None, None),
    ("ann", "/own", None, None, None, None),
    ("ann", "/", None, None, None, None),
]


async def main(engine: str, key: str) -> None:
    amended.KEY[0] = key
    states = ("never", "young", "before", "after") if engine == "pg" else ("never", "after")
    print("| holds | statistics | key | caller | call | rows | visited, small store | visited, large store | indexes read, large store |")
    print("|---|---|---|---|---|---|---|---|---|")
    for grants in (0, 5, 40):
        for state in states:
            held: dict[tuple, list] = {}
            for size in (100, 2_000):
                async with store(engine, decided=True) as storage:
                    await lay(storage, state, size, grants)
                    for form in (key,):
                        for at, (name, root, after, bound, hole, limit) in enumerate(CALLS):
                            shapes: list = []
                            who = SYSTEM if name == "system" else ANN
                            rows, work = await run(storage, who, root, after=after, limit=limit, max_depth=bound, reshape=hole, shapes=shapes)
                            held.setdefault((form, at), []).append((len(rows), work[0], await indexes(storage, shapes)))
            for (form, at), ((_, small, _), (count, large, names)) in held.items():
                name, root, after, bound, hole, limit = CALLS[at]
                call = f"tree {root}" + ("" if after is None else f" after {after}") + ("" if bound is None else f" max_depth={bound}")
                call += ("" if hole is None else ", a hole at /hole") + ("" if limit is not None else ", whole")
                print(f"| {HELD[grants]} | {state} | {form} | {name} | {call} | {count} | {small} | {large} | {names} |", flush=True)


asyncio.run(main(sys.argv[1], sys.argv[2]))
