"""How long a rival CREATE SCHEMA of the same name waits when the schema step runs inside the provisioning transaction.

Transaction A plays the mount: its advisory key, the schema step, then table statements, then its commit.
Transaction B plays the store: another advisory key, has_schema, then the step under a savepoint.
The probe counts A's statements that run while B is seen waiting on a lock, by pg_stat_activity, never by a clock.
Then A commits, B's savepoint recovers from the unique violation, and B makes a table in the schema.
Every wait is bounded; names are vfs_p_<hex>, dropped on exit.

    uv run python agents/<work dir>/probes/p04_a_rival_schema_statement_waits_for_the_whole_provisioning_body.py
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from sqlalchemy.schema import CreateSchema

URL = os.environ.get("VFS_PROBE_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_schema")
SCHEMA = f"vfs_p_{uuid4().hex[:12]}"
POLLS = 200


async def waiting(observer: AsyncConnection, pid: int) -> str | None:
    """B's wait event type, when it waits on a lock; read once."""
    statement = text("SELECT wait_event_type || ':' || wait_event FROM pg_stat_activity WHERE pid = :pid")
    row = (await observer.execute(statement, {"pid": pid})).scalar_one_or_none()
    await observer.commit()
    return row if row is not None and row.startswith("Lock:") else None


async def until_waiting(observer: AsyncConnection, pid: int) -> str:
    for _ in range(POLLS):
        found = await waiting(observer, pid)
        if found is not None:
            return found
        await asyncio.sleep(0.01)
    raise RuntimeError("B was never seen waiting on a lock")


async def rival(conn: AsyncConnection) -> str:
    await conn.execute(select(func.pg_advisory_xact_lock(2)))
    present = await conn.run_sync(lambda c: inspect(c).has_schema(SCHEMA))
    outcome = f"B: has_schema before the step = {present}; "
    try:
        async with conn.begin_nested():
            await conn.execute(CreateSchema(SCHEMA, if_not_exists=True))
        outcome += "the step sent its statement and it succeeded"
    except IntegrityError as exc:
        outcome += f"the step raised {getattr(exc.orig, 'sqlstate', None)} and the savepoint rolled back"
    present = await conn.run_sync(lambda c: inspect(c).has_schema(SCHEMA))
    await conn.execute(text(f"CREATE TABLE {SCHEMA}.store_meta (id int)"))
    await conn.commit()
    return outcome + f"; has_schema after = {present}; B made its table and committed"


async def main() -> None:
    engine = create_async_engine(URL, pool_size=4)
    try:
        async with engine.connect() as a, engine.connect() as b, engine.connect() as observer:
            b_pid = (await b.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            await b.commit()
            await a.execute(select(func.pg_advisory_xact_lock(1)))
            await a.execute(CreateSchema(SCHEMA, if_not_exists=True))
            print("A: schema step sent, uncommitted")
            task = asyncio.create_task(rival(b))
            seen = await until_waiting(observer, b_pid)
            print("B is waiting:", seen)
            body = 0
            for index in range(5):
                await a.execute(text(f"CREATE TABLE {SCHEMA}.mount_t{index} (id int primary key, v text)"))
                body += 1
                if await waiting(observer, b_pid) is None:
                    break
            print(
                f"A ran {body} more statements of its body while B was still waiting:", await waiting(observer, b_pid)
            )
            await a.commit()
            print("A committed")
            print(await asyncio.wait_for(task, timeout=15))
    finally:
        cleanup = create_async_engine(URL)
        try:
            async with cleanup.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        finally:
            await cleanup.dispose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
