"""What the kernel store does today when a commit lands and its reply is lost.

    timeout 110 uv run python what_a_store_commit_in_doubt_does_today.py

The loss is staged: the session's commit runs to its end, and the driver's error for a lost connection is raised after
it, once. The keyless kind and the table with no unique key are the probe's own. Prints rows, kinds and counts.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from places import place
from sqlalchemy import Column, Integer, MetaData, String, Table, func, insert, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.kernel_store.behind import BehindKind
from vfs.kernel_store.claims import commit_claim


class Lost(Exception):
    """A driver's error for a connection that ended; *sqlstate* is what a server that is stopping may give."""

    def __init__(self, sqlstate=None):
        super().__init__("the connection was lost")
        self.sqlstate = sqlstate
        self.sqlite_errorcode = 5 if sqlstate else None


real, staged, runs = AsyncSession.commit, [], 0


async def commit(self):
    global runs
    runs += 1
    await real(self)
    if staged:
        raise DBAPIError("COMMIT", None, staged.pop(), connection_invalidated=True)


AsyncSession.commit = commit


async def on(engine):
    global runs
    print(f"## {engine}")
    async with place(engine) as make:
        store = KernelStore(make().record_place)
        schema = store.tables.meta.schema
        loose = Table("vfs_probe_loose", MetaData(), Column("n", Integer), schema=schema)
        keyed = Table("vfs_probe_keyed", MetaData(), Column("n", String(8), primary_key=True), schema=schema)

        async def tables(tx):
            for table in (loose, keyed):
                await (await tx.connection()).run_sync(table.create)

        await store.commit(tables)

        async def rows(table):
            return await store.query(lambda tx: _count(tx, table))

        async def _count(tx, table):
            return (await tx.execute(select(func.count()).select_from(table))).scalar_one()

        def adding(n):
            return lambda tx: tx.execute(insert(loose).values(n=n))

        async def told(call):
            global runs
            runs = 0
            before = await rows(loose)
            try:
                answer = await call
                answer = answer if hasattr(answer, "kind") else "returned"
            except KernelStoreUnavailable as failure:
                answer = failure.error
            except Exception as exc:
                answer = exc
            shown = answer if not hasattr(answer, "kind") else (str(answer.kind), answer.retryable, answer.message[:95])
            return f"commits run={runs} rows added={await rows(loose) - before} answer={shown!r}"

        staged.append(Lost())
        print("commit, reply lost:                 ", await told(store.commit(adding(1))))
        staged.append(Lost("40001"))
        print("commit, lost with a retryable code: ", await told(store.commit(adding(2))))
        staged.append(Lost())
        print("record_after, reply lost:           ", await told(store.record_after(adding(3))))
        staged.append(Lost("40001"))
        claim = {"call_id": "01J00000000000000000000001", "server": "s", "tool": "t", "actor": "a", "actor_kind": "human"}
        claim |= {"session_owner_id": None, "session_id": None}
        print("claim, lost with a retryable code:  ", await told(commit_claim(store, **claim)))

        async def write_loose(st, tx, given):
            await st.insert_rows(tx, loose, given)

        async def write_keyed(st, tx, given):
            await st.upsert_rows(tx, keyed, given, key=("n",), update=())

        no_key, with_key = BehindKind("loose", write_loose), BehindKind("keyed", write_keyed, key=("n",))
        store.register_behind(no_key)
        store.register_behind(with_key)
        for sqlstate in (None, "40001"):
            loose_before, keyed_before, runs = await rows(loose), await rows(keyed), 0
            staged.append(Lost(sqlstate))
            store.put_behind(no_key, [{"n": n} for n in range(3)], scope="p")
            store.put_behind(with_key, [{"n": f"{sqlstate}{n}"} for n in range(3)], scope="p")
            while store.waiting_behind(no_key, scope="p") or store.waiting_behind(with_key, scope="p"):
                with contextlib.suppress(KernelStoreUnavailable):
                    await store.drain("p")
            print(f"flush of 3 keyless and 3 keyed rows, code {sqlstate}: commits run={runs}",
                  f"keyless rows={await rows(loose) - loose_before} keyed rows={await rows(keyed) - keyed_before}",
                  f"dropped={store.dropped}")
        await store.close()


async def main():
    logging.disable(logging.CRITICAL)
    for engine in ("sqlite", "asyncpg", "psycopg"):
        await on(engine)


asyncio.run(main())
