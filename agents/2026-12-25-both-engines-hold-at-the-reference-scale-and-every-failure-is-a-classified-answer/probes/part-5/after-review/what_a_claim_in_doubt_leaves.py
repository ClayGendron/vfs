"""What an index run leaves when its claim's commit lands and the reply is lost, today and under decision 6.

    PYTHONPATH=.. timeout 300 uv run --no-sync python what_a_claim_in_doubt_leaves.py

The loss is staged once: the first commit of the run ends, and the driver's error for a lost connection is raised after it.
``decided`` patches ``_held_index_lease`` with the shape of decision 6. Prints states, never seconds.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from functools import partial

from places import place
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from vfs import AsyncVirtualFileSystem
from vfs.result_errors import ErrorKind
from vfs.results import Maintenance
from vfs.storage.backends.database import backend, maintenance, seams
from vfs.storage.backends.database.attempts import run_to_its_end


async def held_index_lease(context, tables, token):
    released = 0

    async def ended(beat=None):
        nonlocal released
        released += 1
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
        if any(error.kind is ErrorKind.in_doubt for error in claimed.errors):
            await run_to_its_end(ended)
        print(f"    releases sent for a refused claim: {released}")
        yield claimed, asyncio.Event()
        return
    lost = asyncio.Event()
    beat = asyncio.create_task(maintenance._beat_index_lease(context, tables, token, lost))
    try:
        yield claimed, lost
    finally:
        beat.cancel()
        await run_to_its_end(partial(ended, beat))


def decide():
    for verb, refused in (("rebuild", "claimed"), ("refresh", "_as_refresh(claimed)")):
        source = inspect.getsource(getattr(maintenance, verb))
        start, end = source.index("    claim = partial("), source.index("    async with _held_index_lease")
        source = source[:start] + source[end:]
        source = source.replace(
            "as lost:\n", f"as (claimed, lost):\n        if not claimed.success:\n            return {refused}\n", 1)
        exec(source, maintenance.__dict__)
        setattr(backend, verb, getattr(maintenance, verb))
    maintenance._held_index_lease = contextlib.asynccontextmanager(held_index_lease)


async def holder(storage):
    lease = storage._host.tables.index_state
    async with storage.engine.connect() as conn:
        return (await conn.execute(select(lease.c.lease_holder))).scalar_one()


async def run(engine, verb):
    async with place(engine) as make:
        fs = AsyncVirtualFileSystem(storage=(storage := make()), log=False)
        await fs.write(path="/a.md", content="one\n")
        await storage.rebuild()
        staged = [True]

        async def lose():
            if staged:
                staged.pop()
                raise DBAPIError("COMMIT", None, Exception("the connection was lost"), connection_invalidated=True)

        with seams.installed("mutate:after-commit", lose):
            answer = await getattr(storage, verb)()
        held = await holder(storage) is not None
        again = await getattr(storage, verb)()
        print(f"  {verb}: answer={answer.errors[0].kind} lease held={held} next run:",
              "ran" if again.success else again.errors[0].kind)
        # A rival holds the lease: the claim is refused, and the rival's lease is left alone.
        lease = storage._host.tables.index_state
        async with storage.engine.begin() as conn:
            await conn.execute(lease.update().values(lease_holder="rival", lease_heartbeat=maintenance._now_ms()))
        beaten = await getattr(storage, verb)()
        print(f"  {verb} beside a rival: answer={beaten.errors[0].kind} holder={await holder(storage)}")
        await fs.close()


async def main():
    for shape in ("today", "decided"):
        if shape == "decided":
            decide()
        for engine in ("sqlite", "asyncpg", "psycopg"):
            print(f"## {engine}, {shape}")
            for verb in ("rebuild", "refresh"):
                await run(engine, verb)


asyncio.run(main())
