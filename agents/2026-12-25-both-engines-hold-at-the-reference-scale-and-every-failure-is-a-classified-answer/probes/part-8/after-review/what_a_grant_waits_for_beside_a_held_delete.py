"""What waits on Postgres when a posture changes over a directory whose files a held batch deletes, in three designs.

    timeout 600 env PYTHONPATH=.. uv run python what_a_grant_waits_for_beside_a_held_delete.py

1. today, the mount lock; 2. the locks of this part alone; 3. the same, and a relabel step that waits for the rows of
its chunk, ``FOR KEY SHARE``, before it takes the lock on rights. Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from uuid import uuid4

from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import create_async_engine
from two_locking_reads_plugin import _above, _bounded, _lock_reads, _nothing

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import backend, labels, seams, topology, trash
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.ranges import open_rows
from vfs.storage.backends.database.revision import read_revision
from vfs.storage.backends.postgres import PostgresStorage

event.remove(Engine, "connect", _bounded)  # the plugin bounds each lock wait; here a wait lasts until the release

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
DELETE, STEP, HOLD, SPANS = backend.delete_rows, labels.Relabeller.step, labels.hold_revision, labels.relabel_spans
steps: Counter[str] = Counter()


async def delete_rows(session, tables, *args, targets, **kw):
    await _lock_reads(session, tables.entry, _above(targets), {str(t) for t in targets})
    return await DELETE(session, tables, *args, targets=targets, **kw)


async def lock_chunk(session, tables, profile, budget, rank, spans) -> None:
    """The rows the chunk will rewrite, ``FOR KEY SHARE`` in path order, counted by the server."""
    found, entry = labels.pieces(spans), tables.entry
    changed = entry.c.everyone_level != rank
    reads = [select(entry.c.id).where(entry.c.path.in_(found.points), changed)] if found.points else []
    if found.opens:
        rows, lo, hi = open_rows(found.opens, profile.range_source)
        reads.append(select(entry.c.id).select_from(rows).join(entry, (entry.c.path > lo) & (entry.c.path < hi) & changed))
    for read in reads:
        held = read.order_by(entry.c.path).with_for_update(read=True, key_share=True, of=entry).subquery()
        steps["rows held by the locking reads"] += (await session.execute(select(func.count()).select_from(held))).scalar_one()
        steps["locking reads"] += 1


async def rows_first(self, session):
    """The product's step with its lock on rights moved from the first statement to just before the update."""
    steps["steps begun"] += 1
    seen = await read_revision(session, self._tables)

    async def look(session, tables):
        return seen

    async def spans(session, tables, profile, budget, rank, spans_):
        await lock_chunk(session, tables, profile, budget, rank, spans_)
        if await HOLD(session, tables) != seen:
            raise StaleSnapshot("rights moved")
        return await SPANS(session, tables, profile, budget, rank, spans_)

    labels.hold_revision, labels.relabel_spans = look, spans
    return await STEP(self, session)


async def run(label: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with owner.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    steps.clear()
    try:
        names = [f"/bulk/a/{i:03}.txt" for i in range(200)]
        others = [f"/bulk/b/{i}.txt" for i in range(20)] + ["/other/1.txt"]
        assert (await fs.write(entries=[Entry(path=p, content="x") for p in (*names, *others)], parents=True)).success
        held, release = asyncio.Event(), asyncio.Event()
        reached = Counter()

        async def freeze() -> None:
            reached["claims"] += 1
            if not held.is_set():
                held.set()
                await release.wait()

        with seams.installed("delete:post-collect", freeze):
            batch = asyncio.create_task(storage.delete(paths=[Path(n) for n in names], authority=SYSTEM))
            await held.wait()
            posture = asyncio.create_task(storage.set_posture(path=Path("/bulk"), posture="read", authority=SYSTEM))
            await asyncio.wait([posture], timeout=8)
            in_force = await conn_level(owner, schema)
            later = {
                "a grant at /other": storage.grant(
                    path=Path("/other"), principal="ann", level="read", authority=SYSTEM),
                "a posture change at /other": storage.set_posture(
                    path=Path("/other"), posture="read", authority=SYSTEM),
                "a write to /bulk/b/1.txt": storage.write(
                    entries=[Entry(path=Path("/bulk/b/1.txt"), content="y")], authority=SYSTEM),
            }
            tasks = {name: asyncio.create_task(call) for name, call in later.items()}
            await asyncio.wait(tasks.values(), timeout=10)
            tasks = {"the posture change at /bulk": posture, **tasks}
            state = {name: "returned" if task.done() else "waits" for name, task in tasks.items()}
            release.set()
            await asyncio.wait([batch, *tasks.values()], timeout=120)
        print(f"\n## {label}\n")
        print("| Call beside the held delete of 200 files under /bulk/a | While held | Its answer in the end |\n|---|---|---|")
        for name, task in tasks.items():
            answer = task.result()
            print(f"| {name} | {state[name]} | {'ok' if answer.success else [str(e.kind) for e in answer.errors]} |")
        print(f"\n- the held delete: success={batch.result().success}, attempts {reached['claims']}")
        print(f"- the posture row at /bulk while the delete was held: {in_force}")
        async with owner.connect() as conn:
            left = await conn.execute(text(
                f"SELECT everyone_level, count(*) FROM {schema}.vfs_entries WHERE path LIKE '/bulk%' GROUP BY 1"))
            marks = (await conn.execute(text(f"SELECT count(*) FROM {schema}.vfs_relabels"))).scalar_one()
            print(f"- labels under /bulk in the end: {dict(tuple(r) for r in left)}; relabels pending: {marks}")
        if steps:
            print(f"- {dict(steps)}")
    finally:
        await fs.close()
        async with owner.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await owner.dispose()


async def conn_level(owner, schema: str) -> list[str]:
    async with owner.connect() as conn:
        rows = await conn.execute(text(f"SELECT level FROM {schema}.vfs_grants WHERE path_prefix = '/bulk'"))
        return [row.level for row in rows]


async def main() -> None:
    await run("1. Today, the mount lock")
    trash.serialize = topology.serialize = _nothing
    backend.delete_rows = delete_rows
    await run("2. The locks of this part, and today's relabel step")
    labels.Relabeller.step = rows_first
    await run("3. The locks of this part, and a relabel step that waits for its rows before it takes the lock on rights")


asyncio.run(main())
