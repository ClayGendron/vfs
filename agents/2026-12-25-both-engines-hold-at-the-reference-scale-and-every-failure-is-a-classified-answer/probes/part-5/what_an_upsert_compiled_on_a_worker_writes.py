"""The multi-row upsert of the kernel store, compiled on the loop and compiled on a worker: what each writes and holds.

    timeout 110 uv run python what_an_upsert_compiled_on_a_worker_writes.py

``loop`` is ``KernelStore.upsert_rows`` at 0b0dbfda. ``worker`` is a copy that compiles each chunk with
``call_offloaded`` and hands the ``Compiled`` to the transaction's connection. The work held on the loop's thread is counted in
Python calls by ``sys.setprofile``, never timed. Rows are 24 fields wide, as a call's row is nearly.
"""

from __future__ import annotations

import asyncio
import sys
import threading
from datetime import UTC, datetime

from places import place
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, func, select

from vfs.kernel_store import KernelStore
from vfs.offload import call_offloaded, offload_pool

WIDE = [f"c{n:02}" for n in range(20)]


async def upsert_on_worker(self, transaction, table, rows, *, key, update, newest=None):
    ordered = sorted(rows, key=lambda row: tuple(row[name] for name in key))
    dialect, written = self.engine.dialect, 0
    connection = await transaction.connection()
    for chunk in self.row_chunks(ordered):

        def compiled(chunk=chunk):
            statement = self.upsert(table).values(list(chunk))
            newer = None if newest is None else statement.excluded[newest] >= table.c[newest]
            fields = {name: statement.excluded[name] for name in update}
            statement = statement.on_conflict_do_update(index_elements=list(key), set_=fields, where=newer)
            return statement.execution_options(preserve_rowcount=True).compile(dialect=dialect)

        ready = await call_offloaded(offload_pool(), compiled)
        written += (await connection.execute(ready)).rowcount
    return written


async def main():
    for engine in ("sqlite", "asyncpg", "psycopg"):
        print(f"## {engine}")
        async with place(engine) as make:
            store = KernelStore(make().record_place)
            table = Table("vfs_probe_wide", MetaData(), Column("id", Integer, primary_key=True), Column("n", Integer),
                          Column("at", DateTime(timezone=True)), *(Column(name, String(40)) for name in WIDE),
                          schema=store.tables.meta.schema)

            async def create(tx):
                await (await tx.connection()).run_sync(table.create)

            await store.commit(create)
            at = datetime(2026, 1, 1, tzinfo=UTC)
            for name, upsert in (("loop", KernelStore.upsert_rows), ("worker", upsert_on_worker)):
                for count in (1, 16, 1024):
                    rows = [{"id": i, "n": count, "at": at, **{w: f"{name}{i}" for w in WIDE}} for i in range(count)]
                    rows = [dict(row, n=row["id"] % 2) for row in rows]
                    calls, loop_thread = 0, threading.get_ident()

                    def profile(_frame, event, _arg):
                        nonlocal calls
                        calls += event == "call"

                    async def write(tx, *, upsert=upsert, rows=rows):
                        await tx.connection()
                        assert threading.get_ident() == loop_thread
                        sys.setprofile(profile)
                        try:
                            return await upsert(store, tx, table, rows, key=("id",), update=("n", "at", *WIDE), newest="n")
                        finally:
                            sys.setprofile(None)

                    written = await store.commit(write)
                    older = [dict(row, n=-1, c00="older") for row in rows]
                    skipped = await store.commit(lambda tx, u=upsert, o=older: u(
                        store, tx, table, o, key=("id",), update=("n", "at", *WIDE), newest="n"))
                    found = await store.query(lambda tx, n=name: read(tx, table, n))
                    print(f"  {name:6} {count:4} rows: written={written} older written={skipped} in the table as sent={found}",
                          f"calls on the loop's thread={calls}")
            await store.close()


async def read(tx, table, name):
    match = (table.c.c19.like(f"{name}%"), table.c.at.is_not(None), table.c.c00 != "older")
    return (await tx.execute(select(func.count()).select_from(table).where(*match))).scalar_one()


asyncio.run(main())
