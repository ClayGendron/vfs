"""What waits on Postgres while a batch delete is held, today and with two locking reads in place of the mount lock.

    timeout 300 uv run python what_two_locking_reads_let_through.py

It makes a schema of its own for each run and drops it. The product is not changed: the second run turns
``serialize`` into a no-op in this process and sends the two locking reads before each verb's body.
Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from uuid import uuid4

from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import backend, edges, membership, seams, topology, trash
from vfs.storage.backends.database.descent import targets_with_ancestors
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


async def as_owner(*statements: str) -> None:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        for statement in statements:
            await conn.execute(text(statement))
    await engine.dispose()


async def lock_reads(session, entry, anchors: set[str], roots: set[str]) -> None:
    roots = roots - {"/"}
    live = entry.c.deleted_at.is_(None)
    for paths, level in ((anchors - roots, {"read": True, "key_share": True}), (roots, {})):
        if paths:
            stmt = select(entry.c.entry_id).where(entry.c.path.in_(sorted(paths)), live).order_by(entry.c.path)
            await session.execute(stmt.with_for_update(**level))


def above(paths) -> set[str]:
    return targets_with_ancestors([Path(p).parent_dir for p in paths])


def prototype(saved: dict) -> None:
    """Put the two locking reads before a delete, a move and a copy, a restore, and lower mkedge's lock."""

    async def nothing(session, lock) -> None:
        return None

    trash.serialize = topology.serialize = nothing

    async def delete_rows(session, tables, *args, targets, **kw):
        await lock_reads(session, tables.entry, above(targets), {str(t) for t in targets})
        return await saved["delete_rows"](session, tables, *args, targets=targets, **kw)

    async def transfer_rows(session, tables, *args, op, operations, **kw):
        sources = [p.src for p in operations] if op == "move" else []
        anchors = above([*sources, *(p.dest for p in operations)])
        await lock_reads(session, tables.entry, anchors, {str(s) for s in sources})
        return await saved["transfer_rows"](session, tables, *args, op=op, operations=operations, **kw)

    async def restore_rows(session, tables, *args, judge, **kw):
        async def locked(session):
            refusals, plan = await judge(session)
            if plan is not None and plan.judged is not None:
                await lock_reads(session, tables.entry, above(c.dest for c in plan.judged.claims), set())
            return refusals, plan

        return await saved["restore_rows"](session, tables, *args, judge=locked, **kw)

    def shared(key, keys, columns, profile):
        found = select(*columns).where(membership.membership(key, keys, profile))
        return found.order_by(key).with_for_update(read=True, key_share=True)

    backend.delete_rows, backend.transfer_rows, backend.restore_rows = delete_rows, transfer_rows, restore_rows
    edges.locked_lookup = shared


async def run(label: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    await as_owner(f"CREATE SCHEMA {schema}")
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        names = [f"/bulk/a/{i}.txt" for i in range(500)]
        others = [f"/other/{i}.txt" for i in range(8)]
        inside = ["/bulk/a/keep.txt", "/bulk/a/gone.txt", "/bulk/b/1.txt"]
        await fs.write(entries=[Entry(path=p, content="x") for p in (*names, *others, *inside)], parents=True)
        await fs.delete(paths=["/other/5.txt", "/other/6.txt", "/bulk/a/gone.txt"])
        held, release = asyncio.Event(), asyncio.Event()
        attempts = Counter()

        async def freeze() -> None:
            attempts["frozen delete"] += 1
            if not held.is_set():
                held.set()
                await release.wait()

        with seams.installed("delete:post-collect", freeze):
            batch = asyncio.create_task(fs.delete(paths=names))
            await held.wait()
        with seams.installed("unused", freeze):
            calls = {
                "apart: delete": fs.delete("/other/0.txt"),
                "apart: restore": fs.restore("/other/5.txt"),
                "apart: destroy": storage.destroy(path=Path("/.vfs/trash/other/6.txt")),
                "apart: move": fs.move("/other/1.txt", "/other/m.txt"),
                "apart: copy": fs.copy("/other/2.txt", "/other/c.txt"),
                "same directory: delete": fs.delete("/bulk/a/keep.txt"),
                "same directory: restore": fs.restore("/bulk/a/gone.txt"),
                "same directory: write a new file": fs.write(path="/bulk/a/new.txt", content="n"),
                "above: move /bulk/b": fs.move("/bulk/b", "/other/b"),
                "above: move /bulk/a": fs.move("/bulk/a", "/other/a"),
                "a target: edit": fs.edit("/bulk/a/1.txt", old="x", new="y"),
                "a target: move": fs.move("/bulk/a/2.txt", "/other/2b.txt"),
                "a target: read": fs.read("/bulk/a/3.txt"),
                "mkedge from /bulk": storage.mkedge(
                    edges=[Edge(source=Path("/bulk"), target=Path("/other/3.txt"), edge_type="ref")]
                ),
                "mkedge to a target": storage.mkedge(
                    edges=[Edge(source=Path("/other/4.txt"), target=Path("/bulk/a/4.txt"), edge_type="ref")]
                ),
            }
            tasks = {name: asyncio.create_task(call) for name, call in calls.items()}
            await asyncio.wait(tasks.values(), timeout=5)
            async with create_async_engine(URL).connect() as conn:
                waiting = await conn.execute(text(
                    "SELECT a.pid, pg_blocking_pids(a.pid) AS by, a.query FROM pg_stat_activity a"
                    " WHERE a.wait_event_type = 'Lock' AND a.query LIKE :s ORDER BY a.pid"), {"s": f"%{schema}%"})
                waits = [f"{r.pid} behind {r.by}: {' '.join(r.query.split())[:60]} ... {' '.join(r.query.split())[-110:]}" for r in waiting]
            state = {name: "returned" if task.done() else "waits" for name, task in tasks.items()}
            release.set()
            await asyncio.wait([batch, *tasks.values()], timeout=60)
        print(f"\n## {label}\n")
        print("| Call beside the held delete of 500 files under /bulk/a | While held | Its answer in the end |\n|---|---|---|")
        for name, task in tasks.items():
            answer = task.exception() or task.result()
            said = "ok" if getattr(answer, "success", False) else [str(e.kind) for e in getattr(answer, "errors", [])] or repr(answer)
            print(f"| {name} | {state[name]} | {said} |")
        print("\nThe backends that waited:\n" + "\n".join(f"- {w}" for w in waits))
        print(f"\nThe held delete: success={batch.result().success}, attempts that reached its claim window: {attempts['frozen delete']}")
    finally:
        await fs.close()
        await as_owner(f"DROP SCHEMA {schema} CASCADE")


async def main() -> None:
    await run("today, the mount lock")
    prototype({"delete_rows": backend.delete_rows, "transfer_rows": backend.transfer_rows, "restore_rows": backend.restore_rows})
    await run("the mount lock gone, anchors FOR KEY SHARE then roots FOR UPDATE, mkedge FOR KEY SHARE")


asyncio.run(main())
