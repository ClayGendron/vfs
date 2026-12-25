"""A checkout asked for by an attempt that is already marked: what the pool's queue does to an idle connection.

    PYTHONPATH=.. timeout 120 uv run --no-sync python what_a_marked_attempt_does_to_the_pool.py

A pool of one connection, idle. The attempt is marked, and then checks a connection out with no session. ``as drafted`` ends
the queue's wait with the caller. ``refused first`` asks ``refuse_a_marked_attempt`` before the block. Prints counts.
"""

from __future__ import annotations

import asyncio

from places import place
from sqlalchemy import event, text
from sqlalchemy.pool import AsyncAdaptedQueuePool
from sqlalchemy.util.queue import AsyncAdaptedQueue

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.database.attempts import ended_with_the_caller, refuse_a_marked_attempt, run_out_of_reach


def pool_of(refuses):
    class Queue(AsyncAdaptedQueue):
        def get(self, block=True, timeout=None):
            if not block:
                return super().get(False, timeout)
            if refuses:
                refuse_a_marked_attempt()
            with ended_with_the_caller(asyncio.current_task().cancel):
                return super().get(block, timeout)

    return type("Pool", (AsyncAdaptedQueuePool,), {"_queue_class": Queue})


async def run(refuses):
    async with place("sqlite") as make:
        options = {"pool_size": 1, "max_overflow": 0, "poolclass": pool_of(refuses)}
        fs = AsyncVirtualFileSystem(storage=(storage := make(engine_arguments=options)), log=False)
        await fs.write(path="/a", content="x")
        pool, counts = storage.engine.sync_engine.pool, {"opened": 0, "invalidated": 0, "closed": 0}
        for name, key in (("connect", "opened"), ("invalidate", "invalidated"), ("close", "closed")):
            event.listen(pool, name, lambda *_a, key=key: counts.__setitem__(key, counts[key] + 1))
        reached, go, raised = asyncio.Event(), asyncio.Event(), []

        async def attempt():
            reached.set()
            await go.wait()
            try:
                async with storage.engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
            except BaseException as exc:
                raised.append(type(exc).__name__)
                raise

        task = asyncio.ensure_future(run_out_of_reach(attempt))
        await reached.wait()
        task.cancel()
        for _ in range(5):
            await asyncio.sleep(0)
        while pool.checkedin() != 1:
            await asyncio.sleep(0.01)
        go.set()
        await asyncio.wait({task})
        read = (await fs.read("/a")).success
        print(f"{'refused first' if refuses else 'as drafted':14} the attempt raised={raised} caller cancelled={task.cancelled()}",
              f"counts={counts} checked out after={pool.checkedout()} next read={read}")
        await fs.close()


async def main():
    for refuses in (False, True):
        await run(refuses)


asyncio.run(main())
