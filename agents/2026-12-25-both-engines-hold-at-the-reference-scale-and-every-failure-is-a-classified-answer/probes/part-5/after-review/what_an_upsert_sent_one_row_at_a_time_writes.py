"""The wide upsert of a flush sent as one single-row statement by ``executemany``, and what a hop inside a flush waits for.

    PYTHONPATH=.. timeout 300 uv run --no-sync python what_an_upsert_sent_one_row_at_a_time_writes.py

``many`` is a model of ``KernelStore.upsert_many``. Python calls on the loop's thread are counted by ``sys.setprofile``.
The second half holds SQLite's writer in a store transaction that hops to a pool of one worker with 20 jobs queued, and
counts the jobs done when a write of the mount is answered; then the same with ``many``. Prints counts, never seconds.
"""

from __future__ import annotations

import asyncio
import itertools
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from places import place
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, event, func, select

from vfs import AsyncVirtualFileSystem
from vfs.kernel_store import KernelStore
from vfs.offload import call_offloaded

WIDE = [f"c{n:02}" for n in range(20)]
FIELDS = ("n", "at", *WIDE)


async def upsert_many(store, transaction, table, rows, *, key, update):
    ordered = sorted(rows, key=lambda row: tuple(row[name] for name in key))
    for earlier, later in itertools.pairwise(ordered):
        if all(earlier[name] == later[name] for name in key):
            raise ValueError("a key given twice")
    if not ordered:
        return
    statement = store.upsert(table)
    fields = {name: statement.excluded[name] for name in update}
    await transaction.execute(statement.on_conflict_do_update(index_elements=list(key), set_=fields), ordered)


async def made(store):
    table = Table("vfs_probe_wide", MetaData(), Column("id", Integer, primary_key=True), Column("n", Integer),
                  Column("at", DateTime(timezone=True)), *(Column(name, String(40)) for name in WIDE),
                  schema=store.tables.meta.schema)

    async def create(tx):
        await (await tx.connection()).run_sync(table.create)

    await store.commit(create)
    return table


def rows_of(name, count):
    at = datetime(2026, 1, 1, tzinfo=UTC)
    # Half of the fields are null in every third row, as a stamp's are.
    return [{"id": i, "n": count, "at": at, **{w: None if i % 3 == 0 and w > "c09" else f"{name}{i}" for w in WIDE}}
            for i in reversed(range(count))]


async def writes(engine):
    print(f"## {engine}")
    async with place(engine) as make:
        store = KernelStore(make().record_place)
        table = await made(store)
        sent = []

        @event.listens_for(store.engine.sync_engine, "before_cursor_execute")
        def note(_conn, _cursor, statement, parameters, _context, many):
            if statement.startswith("INSERT"):
                sent.append((len(statement), len(parameters) if many else 1))

        for count in (1, 16, 1024, 1024):
            name, rows, calls = f"r{len(sent)}x", None, 0
            rows = rows_of(name, count)

            def profile(_frame, what, _arg):
                nonlocal calls
                calls += what == "call"

            async def write(tx, *, rows=rows):
                await tx.connection()
                sys.setprofile(profile)
                try:
                    await upsert_many(store, tx, table, rows, key=("id",), update=FIELDS)
                finally:
                    sys.setprofile(None)

            sent.clear()
            await store.commit(write)

            async def read(tx, count=count):
                found = (await tx.execute(select(table).where(table.c.id < count).order_by(table.c.id))).mappings()
                total = (await tx.execute(select(func.count()).select_from(table))).scalar_one()
                return [dict(row) for row in found], total

            found, total = await store.query(read)
            for row in found:
                row["at"] = row["at"].replace(tzinfo=UTC)
            print(f"  many {count:4} rows: statements={len(sent)} its characters={sent[0][0]} rows given to it={sent[0][1]}",
                  f"every row as sent={found == rows[::-1]} rows in the table={total} calls on the loop's thread={calls}")
        await store.close()


async def behind_a_queue(hops):
    async with place("sqlite") as make:
        fs = AsyncVirtualFileSystem(storage=(storage := make()), log=False)
        await fs.write(path="/a", content="x")
        store = KernelStore(storage.record_place)
        table = await made(store)
        pool, gate, done = ThreadPoolExecutor(1), threading.Event(), 0
        others = []

        def job():
            nonlocal done
            gate.wait(30)
            done += 1

        for _ in range(20):
            others.append(asyncio.ensure_future(call_offloaded(pool, job)))
        await asyncio.sleep(0)
        held = asyncio.Event()

        async def flush(tx):
            await tx.connection()
            held.set()
            if hops:
                await call_offloaded(pool, lambda: None)
            await upsert_many(store, tx, table, rows_of("q", 64), key=("id",), update=FIELDS)

        flushing = asyncio.ensure_future(store.commit(flush))
        await held.wait()
        # Without a hop the flush ends while every worker is still held; with one it cannot.
        if not hops:
            await flushing
            answer = (await fs.write(path="/b", content="x")).success
            seen = done
            gate.set()
        else:
            writing = asyncio.ensure_future(fs.write(path="/b", content="x"))
            await asyncio.sleep(0.5)
            print("    write answered while the jobs are held:", writing.done())
            gate.set()
            await flushing
            seen = done
            answer = (await writing).success
        await asyncio.gather(*others)
        print(f"  flush {'with a hop' if hops else 'of one-row statements'}: queued jobs done when the flush ended={seen} of 20,",
              f"write answered={answer}")
        pool.shutdown()
        await store.close()
        await fs.close()


async def main():
    for engine in ("sqlite", "asyncpg", "psycopg"):
        await writes(engine)
    print("## sqlite, a pool of one worker with 20 jobs queued")
    for hops in (True, False):
        await behind_a_queue(hops)


asyncio.run(main())
