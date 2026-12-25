"""What a relabel step that waits for a batch costs on Postgres: the edits beside it, and its own attempts.

    timeout 900 env PYTHONPATH=.. uv run python what_a_relabel_step_costs_its_neighbours_and_itself.py

First, a delete under /bulk/a is held and the posture of /bulk is changed: which calls on files the batch does not
name return. Second, deletes under /bulk/a follow one another, each holding its rows before the one before it commits,
beside the same posture change. The step is the one of what_a_grant_waits_for_beside_a_held_delete.py: its rows ``FOR
KEY SHARE``, then the lock on rights. Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from uuid import uuid4

from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import create_async_engine
from two_locking_reads_plugin import _above, _bounded, _lock_reads, _nothing

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import acceptance, backend, labels, membership, modes, seams, topology, trash, writes
from vfs.storage.backends.database.dialects import StaleSnapshot, topology_execution_options
from vfs.storage.backends.database.ranges import open_rows
from vfs.storage.backends.database.revision import read_revision
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.replace import EditOperation

event.remove(Engine, "connect", _bounded)  # the plugin bounds each lock wait; here a wait lasts until the release

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
DELETE, STEP, HOLD, SPANS = backend.delete_rows, labels.Relabeller.step, labels.hold_revision, labels.relabel_spans
steps: Counter[str] = Counter()


async def delete_rows(session, tables, *args, targets, **kw):
    await _lock_reads(session, tables.entry, _above(targets), {str(t) for t in targets})
    return await DELETE(session, tables, *args, targets=targets, **kw)


async def lock_chunk(session, tables, profile, rank, spans) -> None:
    found, entry = labels.pieces(spans), tables.entry
    changed = entry.c.everyone_level != rank
    reads = [select(entry.c.id).where(entry.c.path.in_(found.points), changed)] if found.points else []
    if found.opens:
        rows, lo, hi = open_rows(found.opens, profile.range_source)
        inside = (entry.c.path > lo) & (entry.c.path < hi) & changed
        reads.append(select(entry.c.id).select_from(rows).join(entry, inside))
    for read in reads:
        held = read.order_by(entry.c.path).with_for_update(read=True, key_share=True, of=entry).subquery()
        await session.execute(select(func.count()).select_from(held))


async def rows_first(self, session):
    steps["steps begun"] += 1
    seen = await read_revision(session, self._tables)

    async def look(session, tables):
        return seen

    async def spans(session, tables, profile, budget, rank, spans_):
        await lock_chunk(session, tables, profile, rank, spans_)
        if await HOLD(session, tables) != seen:
            raise StaleSnapshot("rights moved")
        return await SPANS(session, tables, profile, budget, rank, spans_)

    labels.hold_revision, labels.relabel_spans = look, spans
    return await STEP(self, session)


def softer_lookup(key, keys, columns, profile):
    found = select(*columns).where(membership.membership(key, keys, profile))
    return found.order_by(key).with_for_update(key_share=True)


async def leased(self, op, fn, answer):
    return await self._mutate(op, fn, topology_execution_options(self._host.profile), answer)


@asynccontextmanager
async def store():
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")

    async def sql(statement: str):
        async with owner.connect() as conn:
            return await conn.execute(text(statement.format(s=schema)))

    await sql("CREATE SCHEMA {s}")
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    steps.clear()
    try:
        yield storage, fs, sql
    finally:
        try:
            await fs.close()
        finally:
            await sql("DROP SCHEMA {s} CASCADE")
            await owner.dispose()


def answered(answer) -> str:
    return "ok" if answer.success else ", ".join(f"{e.kind}: {e.message}" for e in answer.errors)


async def neighbours(label: str) -> None:
    async with store() as (storage, fs, sql):
        names = [f"/bulk/a/{i:03}.txt" for i in range(50)]
        others = [f"/bulk/0/{i}.txt" for i in range(9)] + ["/other/1.txt"]
        assert (await fs.write(entries=[Entry(path=p, content="x") for p in (*names, *others)], parents=True)).success
        await sql("UPDATE {s}.vfs_content SET content = 'w' WHERE entry_id = "
                  "(SELECT entry_id FROM {s}.vfs_entries WHERE path = '/bulk/0/5.txt')")
        held, release, attempts = asyncio.Event(), asyncio.Event(), Counter()

        async def freeze() -> None:
            attempts["delete"] += 1
            held.set()
            await release.wait()

        swap = [EditOperation(old="x", new="z")]
        with seams.installed("delete:post-collect", freeze):
            batch = asyncio.create_task(storage.delete(paths=[Path(n) for n in names], authority=SYSTEM))
            await held.wait()
            posture = asyncio.create_task(storage.set_posture(path=Path("/bulk"), posture="read", authority=SYSTEM))
            await asyncio.wait([posture], timeout=8)
            tasks = {
                "the posture change at /bulk": posture,
                "an edit of /bulk/0/1.txt": asyncio.create_task(
                    storage.edit(path=Path("/bulk/0/1.txt"), edits=swap, authority=SYSTEM)),
                "an append to /bulk/0/2.txt": asyncio.create_task(
                    storage.write(
                        entries=[Entry(path=Path("/bulk/0/2.txt"), content="y")], append=True, authority=SYSTEM)),
                "a chmod of /bulk/0/3.txt": asyncio.create_task(
                    storage.chmod(paths=[Path("/bulk/0/3.txt")], executable=True, authority=SYSTEM)),
                "an overwrite of /bulk/0/4.txt": asyncio.create_task(
                    storage.write(entries=[Entry(path=Path("/bulk/0/4.txt"), content="y")], authority=SYSTEM)),
                "an accept_body of /bulk/0/5.txt": asyncio.create_task(
                    storage.accept_body(path=Path("/bulk/0/5.txt"), authority=SYSTEM)),
                "a grant at /other": asyncio.create_task(
                    storage.grant(path=Path("/other"), principal="ann", level="read", authority=SYSTEM)),
            }
            await asyncio.wait(tasks.values(), timeout=15)
            state = {name: "returned" if task.done() else "waits" for name, task in tasks.items()}
            release.set()
            await asyncio.wait([batch, *tasks.values()], timeout=120)
        print(f"\n### {label}\n\n| Call beside the held delete | While held | In the end |\n|---|---|---|")
        for name, task in tasks.items():
            print(f"| {name} | {state[name]} | {answered(task.result())} |")
        print(f"\n- the held delete: {answered(batch.result())}, attempts {attempts['delete']}", flush=True)


async def batches(label: str, n: int = 5) -> None:
    async with store() as (storage, fs, sql):
        sets = [[f"/bulk/a/{b}-{i}.txt" for i in range(5)] for b in range(n)]
        assert (await fs.write(entries=[Entry(path=p, content="x") for s in sets for p in s], parents=True)).success
        gates, reached = [asyncio.Event() for _ in sets], [asyncio.Event() for _ in sets]
        order = iter(range(n))

        async def freeze() -> None:
            if (k := next(order, None)) is not None:
                reached[k].set()
                await gates[k].wait()

        async def begin(k: int) -> asyncio.Task:
            task = asyncio.create_task(storage.delete(paths=[Path(p) for p in sets[k]], authority=SYSTEM))
            await asyncio.wait_for(reached[k].wait(), 60)
            return task

        met = 0
        with seams.installed("delete:post-collect", freeze):
            running = await begin(0)
            posture = asyncio.create_task(storage.set_posture(path=Path("/bulk"), posture="read", authority=SYSTEM))
            for k in range(n):
                await asyncio.wait([posture], timeout=6)
                if posture.done():
                    break
                met += 1
                following = await begin(k + 1) if k + 1 < n else None
                gates[k].set()
                assert (await running).success
                if following is None:
                    break
                running = following
            for gate in gates:
                gate.set()
            answer = await asyncio.wait_for(posture, 120)
            await running
        marks = (await sql("SELECT count(*) FROM {s}.vfs_relabels")).scalar_one()
        levels = (await sql("SELECT everyone_level, count(*) FROM {s}.vfs_entries WHERE path LIKE '/bulk%' GROUP BY 1"))
        print(f"| {label} | {met} of {n} | {answered(answer)} | {steps['steps begun'] or 'not counted'} | {marks} "
              f"| {dict(tuple(r) for r in levels)} |", flush=True)


async def main() -> None:
    maintenance, lookup, accept = backend.DatabaseStorage._execute_maintenance, membership.locked_lookup, acceptance.lock_rows
    print("## Calls on files the batch does not name")
    await neighbours("Today")
    trash.serialize = topology.serialize = _nothing
    backend.delete_rows, labels.Relabeller.step = delete_rows, rows_first
    await neighbours("The step takes its rows first; an edit, an append, a chmod and an accept keep FOR UPDATE")
    modes.locked_lookup = writes.locked_lookup = softer_lookup
    acceptance.lock_rows = lambda stmt: stmt.with_for_update(key_share=True)
    backend.DatabaseStorage._execute_maintenance = leased
    await neighbours("The same, with those four FOR NO KEY UPDATE and the step at READ COMMITTED")
    print("\n## Batches that follow one another without a gap\n")
    print("| | Batches the posture change waited for | Its answer | Steps begun | Marks left | Labels |")
    print("|---|---|---|---|---|---|")
    modes.locked_lookup, writes.locked_lookup, acceptance.lock_rows = lookup, lookup, accept
    backend.DatabaseStorage._execute_maintenance = maintenance
    labels.Relabeller.step, labels.hold_revision, labels.relabel_spans = STEP, HOLD, SPANS
    backend.delete_rows = DELETE
    await batches("Today's step and today's claims, no mount lock")
    backend.delete_rows, labels.Relabeller.step = delete_rows, rows_first
    await batches("The step takes its rows first, at REPEATABLE READ")
    backend.DatabaseStorage._execute_maintenance = leased
    await batches("The same, at READ COMMITTED")


asyncio.run(main())
