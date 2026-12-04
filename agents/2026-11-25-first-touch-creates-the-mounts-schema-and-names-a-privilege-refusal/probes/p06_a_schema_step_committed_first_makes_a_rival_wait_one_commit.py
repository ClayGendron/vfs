"""How long a rival waits when the schema step commits in a transaction of its own before the provisioning transaction.

Connection A plays the mount: the step (has_schema, CREATE SCHEMA, COMMIT), then the provisioning transaction
(its advisory key, the meta-table test, five table statements, COMMIT). Connection B plays the kernel store: the
same step with no lock, then its own provisioning transaction under another advisory key, one table, COMMIT.
Case 1: B's step starts while A's step is uncommitted. Case 2: B's whole first touch starts while A's provisioning
body is open. Waits are read from pg_stat_activity, never from a clock; every wait is bounded by a poll count or
a timeout. Names are vfs_p_<hex> and are dropped on exit.

    uv run python agents/<work dir>/probes/p06_a_schema_step_committed_first_makes_a_rival_wait_one_commit.py
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.schema import CreateSchema

URL = os.environ.get("VFS_PROBE_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_schema")
POLLS = 200
BODY = 5


async def lock_wait(observer: AsyncConnection, pid: int) -> str | None:
    """B's wait event when it waits on a lock, else None; read once."""
    statement = text("SELECT wait_event_type || ':' || wait_event FROM pg_stat_activity WHERE pid = :pid")
    row = (await observer.execute(statement, {"pid": pid})).scalar_one_or_none()
    await observer.commit()
    return row if row is not None and row.startswith("Lock:") else None


async def until_waiting(observer: AsyncConnection, pid: int) -> str:
    for _ in range(POLLS):
        if (found := await lock_wait(observer, pid)) is not None:
            return found
        await asyncio.sleep(0.01)
    raise RuntimeError("B was never seen waiting on a lock")


async def step(conn: AsyncConnection, schema: str, *, commit: bool = True) -> str:
    """The schema step in a transaction of its own: test, then make; a rival's 23505 is benign."""
    present = await conn.run_sync(lambda c: inspect(c).has_schema(schema))
    if present:
        await conn.rollback()
        return "present, no statement"
    try:
        await conn.execute(CreateSchema(schema, if_not_exists=True))
    except DBAPIError as exc:
        await conn.rollback()
        state = getattr(exc.orig, "sqlstate", None)
        return f"absent, statement raised {state}, transaction rolled back, schema present = {await has(conn, schema)}"
    if commit:
        await conn.commit()
    return "absent, statement sent" + (" and committed" if commit else ", uncommitted")


async def has(conn: AsyncConnection, schema: str) -> bool:
    found = await conn.run_sync(lambda c: inspect(c).has_schema(schema))
    await conn.rollback()
    return found


async def store_first_touch(conn: AsyncConnection, schema: str) -> str:
    outcome = await step(conn, schema)
    await conn.execute(select(func.pg_advisory_xact_lock(2)))
    await conn.execute(text(f"CREATE TABLE {schema}.vfs_kernel_meta (id int primary key)"))
    await conn.commit()
    return f"B step: {outcome}; B made its table and committed"


async def case(engine: AsyncEngine, schema: str, *, rival_during_step: bool) -> None:
    async with engine.connect() as a, engine.connect() as b, engine.connect() as observer:
        b_pid = (await b.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        await b.commit()
        rival: asyncio.Task[str] | None = None
        if rival_during_step:
            print("A step:", await step(a, schema, commit=False))
            rival = asyncio.create_task(store_first_touch(b, schema))
            print("B is waiting on:", await until_waiting(observer, b_pid))
            await a.commit()
            print("A committed its step; A had sent no provisioning statement while B waited")
        else:
            print("A step:", await step(a, schema))
        await a.execute(select(func.pg_advisory_xact_lock(1)))
        meta = await a.run_sync(lambda c: inspect(c).has_table("vfs_meta", schema=schema))
        print("A provisioning: advisory lock taken, meta table present =", meta)
        waited_through = 0
        for index in range(BODY):
            await a.execute(text(f"CREATE TABLE {schema}.mount_t{index} (id int primary key, v text)"))
            if rival is None and index == 1:
                rival = asyncio.create_task(store_first_touch(b, schema))
            if await lock_wait(observer, b_pid) is not None:
                waited_through += 1
        assert rival is not None
        print(await asyncio.wait_for(rival, timeout=15))
        print(f"B was seen waiting during {waited_through} of A's {BODY} table statements; B finished before A commits")
        await a.commit()
        print("A committed its provisioning transaction")


async def main() -> None:
    engine = create_async_engine(URL, pool_size=4)
    schemas = [f"vfs_p_{uuid4().hex[:12]}" for _ in range(2)]
    try:
        print("Case 1: the store's step meets the mount's uncommitted step")
        await case(engine, schemas[0], rival_during_step=True)
        print("Case 2: the store's first touch starts inside the mount's provisioning body")
        await case(engine, schemas[1], rival_during_step=False)
    finally:
        cleanup = create_async_engine(URL)
        try:
            async with cleanup.begin() as conn:
                for schema in schemas:
                    await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
                left = "SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'vfs\\_p\\_%'"
                print("vfs_p_ schemas left:", (await conn.execute(text(left))).scalar_one())
        finally:
            await cleanup.dispose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
