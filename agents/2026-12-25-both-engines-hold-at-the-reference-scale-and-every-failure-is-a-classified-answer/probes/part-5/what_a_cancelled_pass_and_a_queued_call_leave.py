"""What a rebuild cancelled at its lease's commits leaves, and when a call cancelled in the pool's queue is back.

    timeout 200 uv run python what_a_cancelled_pass_and_a_queued_call_leave.py

The lease: the caller of ``rebuild`` is cancelled at the n-th writer commit of the pass, before it and after it. The queue:
one connection is held, a second call waits for it and is cancelled; then the same with a pool whose queue ends its wait
with the caller. Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from functools import partial

from places import place
from sqlalchemy import select
from sqlalchemy.pool import AsyncAdaptedQueuePool
from sqlalchemy.util.queue import AsyncAdaptedQueue

from vfs import AsyncVirtualFileSystem
from vfs.results import Maintenance
from vfs.storage.backends.database import backend, maintenance, seams
from vfs.storage.backends.database.attempts import ended_with_the_caller, run_to_its_end


class QueueLeftWithTheCaller(AsyncAdaptedQueue):
    def get(self, block=True, timeout=None):
        if not block:
            return super().get(False, timeout)
        with ended_with_the_caller(asyncio.current_task().cancel):
            return super().get(block, timeout)


class PoolLeftWithTheCaller(AsyncAdaptedQueuePool):
    _queue_class = QueueLeftWithTheCaller


async def held_index_lease(context, tables, token):
    """The lease in the shape the spec decides: the claim inside, and an end that no cancellation enters."""

    async def ended(beat=None):
        if beat is not None:
            await asyncio.wait({beat})
        release = partial(maintenance.release_index_lease, tables=tables, token=token)
        await context.execute_maintenance(context.verb, release, Maintenance)

    try:
        claim = partial(maintenance.claim_index_lease, tables=tables, token=token)
        claimed = await context.execute_maintenance(context.verb, claim, Maintenance)
    except BaseException:
        await run_to_its_end(ended)
        raise
    if not claimed.success:
        yield claimed, asyncio.Event()
        return
    lost = asyncio.Event()
    beat = asyncio.create_task(maintenance._beat_index_lease(context, tables, token, lost))
    try:
        yield claimed, lost
    finally:
        beat.cancel()
        await run_to_its_end(partial(ended, beat))


def decided():
    """Patch ``rebuild`` to claim inside ``held_index_lease``."""
    source = inspect.getsource(maintenance.rebuild)
    start, end = source.index("    claim = partial("), source.index("    async with _held_index_lease")
    source = source[:start] + source[end:]
    source = source.replace("as lost:\n", "as (claimed, lost):\n        if not claimed.success:\n            return claimed\n")
    maintenance._held_index_lease = contextlib.asynccontextmanager(held_index_lease)
    exec(source, maintenance.__dict__)
    backend.rebuild = maintenance.rebuild


async def turns(n=20):
    for _ in range(n):
        await asyncio.sleep(0)


async def holder(storage):
    lease = storage._host.tables.index_state
    async with storage.engine.connect() as conn:
        return (await conn.execute(select(lease.c.lease_holder))).scalar_one()


async def cut(engine, name, nth):
    """Cancel a rebuild's caller at the *nth* arrival at the seam *name*; None when the pass has fewer."""
    async with place(engine) as make:
        fs = AsyncVirtualFileSystem(storage=(storage := make()), log=False)
        await fs.write(path="/a.md", content="one [b](/b.md)\n")
        count, task = 0, None

        async def here():
            nonlocal count
            count += 1
            if count == nth:
                task.cancel()
                # The cancellation is delivered at a turn of the loop, so the commit does not go out ahead of it.
                await turns(3)

        seams.install(name, here)
        try:
            task = asyncio.ensure_future(storage.rebuild())
            try:
                await task
                ended = "returned"
            except asyncio.CancelledError:
                ended = "cancelled"
        finally:
            seams.clear(name)
        held = await holder(storage) is not None
        again = await storage.rebuild()
        await fs.close()
        return (count, ended, "lease held" if held else "lease free", "next: " + (
            "ran" if again.success else str(again.errors[0].kind)))


async def queued(engine, **arguments):
    async with place(engine) as make:
        options = {"pool_size": 1, "max_overflow": 0, "pool_timeout": 2, **arguments}
        fs = AsyncVirtualFileSystem(storage=(storage := make(engine_arguments=options)), log=False)
        await fs.write(path="/a", content="x")
        async with storage.engine.connect():
            task = asyncio.ensure_future(fs.read("/a"))
            await turns()
            queued_now = not task.done()
            task.cancel()
            await turns()
            back = task.done()
            await asyncio.wait({task})
        out = storage.engine.sync_engine.pool.checkedout()
        ok = (await fs.read("/a")).success
        await fs.close()
        return f"queued={queued_now} back while the connection is held={back} checked out after={out} next read={ok}"


async def main():
    for engine in ("sqlite", "asyncpg", "psycopg"):
        print(f"## {engine}", flush=True)
        async with place(engine) as make:
            fs = AsyncVirtualFileSystem(storage=(storage := make()), log=False)
            await fs.write(path="/a.md", content="one [b](/b.md)\n")
            total = 0

            async def count():
                nonlocal total
                total += 1

            with seams.installed("mutate:before-commit", count):
                await storage.rebuild()
            await fs.close()
        print(f"writer commits of the pass: {total}")
        for name in ("mutate:before-commit", "mutate:after-commit"):
            for nth in (1, 2, total - 1, total):
                print(f"cancelled at {name} {nth}:", *(await cut(engine, name, nth))[1:], sep=" | ")
        print("queue today:           ", await queued(engine))
        print("queue left with caller:", await queued(engine, poolclass=PoolLeftWithTheCaller))


async def main_decided():
    decided()
    for engine in ("sqlite", "asyncpg", "psycopg"):
        print(f"## {engine}, the lease as the spec decides it", flush=True)
        for name, nth in (("mutate:before-commit", 1), ("mutate:after-commit", 1), ("mutate:before-commit", 16),
                          ("mutate:after-commit", 16)):
            print(f"cancelled at {name} {nth}:", *(await cut(engine, name, nth))[1:], sep=" | ")


asyncio.run(main())
asyncio.run(main_decided())
