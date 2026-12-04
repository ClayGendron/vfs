"""What a lost Postgres connection raises inside a statement, before the commit and during it, and what the pool does next.

Run from the repository root with the leg's URL set:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://... uv run python agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/postgres_connection_loss.py

Each case builds a ``PostgresStorage`` in a fresh schema, ends the writer's backend with
``pg_terminate_backend(pid, 5000)`` from a short-lived autocommit engine, and prints: the exception
that left the attempt (its class, the driver origin's class and SQLSTATE, ``connection_invalidated``,
the no-connection dialect verdict and ``is_retryable``), the answer ``dev`` gives today, the answer the
spec's guard text would give, whether the file landed, and whether the next ``stat`` and ``write`` on
the same storage succeed on a new backend.

The four cut points: before a statement, with the transaction idle (the seam ``write:before-apply``);
while a statement is in flight (an immediate constraint trigger on the entry table waits on an advisory
lock the probe holds); between the last statement and ``COMMIT`` (a wrapper of ``AsyncSession.commit``,
standing in for ``mutate:before-commit``); and during ``COMMIT`` (the same trigger, deferred, so it waits
at commit). Triggers are added to the probe's own schema only. A backend waiting on the lock is ended
once ``pg_stat_activity`` shows it waiting inside the named statement, so the cut is placed by state,
not by a clock.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.dialects import driver_origin, is_retryable
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ["VFS_TEST_POSTGRES_URL"]
LOCK_KEY = 917_177_2


def spec_guard_verdict(exc: BaseException, storage: PostgresStorage) -> str:
    """The guard of the spec's decision 1 to 3, applied to an exception that left the commit call."""
    if not isinstance(exc, (DBAPIError, OSError)):
        return "not caught by the guard (keeps today's path)"
    disconnect = isinstance(exc, DBAPIError) and (exc.connection_invalidated or _dialect_says(storage, exc))
    if isinstance(exc, DBAPIError) and is_retryable(storage._host.profile, exc) and not disconnect:
        return "re-raised: redriven by with_retry"
    return "CommitInDoubt: vfs.unavailable.in_doubt, retryable=False"


def _dialect_says(storage: PostgresStorage, exc: BaseException) -> bool:
    origin = driver_origin(exc)
    try:
        return bool(storage._host.engine.dialect.is_disconnect(origin, None, None))
    except Exception:
        return False


def describe(exc: BaseException, storage: PostgresStorage) -> dict[str, Any]:
    origin = driver_origin(exc)
    cause = origin.__cause__
    return {
        "raised": type(exc).__name__,
        "origin": type(origin).__name__,
        "origin_cause": type(cause).__name__ if cause is not None else None,
        "sqlstate": getattr(origin, "sqlstate", None),
        "connection_invalidated": getattr(exc, "connection_invalidated", None),
        "dialect_is_disconnect_without_connection": _dialect_says(storage, exc),
        "is_retryable": is_retryable(storage._host.profile, exc),
        "text": str(origin)[:140],
    }


async def terminate(pid: int) -> bool:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            return bool((await conn.execute(text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid})).scalar())
    finally:
        await engine.dispose()


async def cut_when_waiting(pid: int, prefix: str) -> None:
    """End backend *pid* once ``pg_stat_activity`` shows it waiting on a lock inside a statement starting *prefix*."""
    probe = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    try:
        async with probe.connect() as conn:
            seen = text("SELECT wait_event_type = 'Lock' AND query LIKE :q FROM pg_stat_activity WHERE pid = :p")
            while not (await conn.execute(seen, {"p": pid, "q": prefix})).scalar():
                await asyncio.sleep(0.01)
    finally:
        await probe.dispose()
    print(f"  writer seen waiting inside {prefix.rstrip('%')}; terminate returned", await terminate(pid))


async def schema_ddl(statement: str) -> None:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def run_case(name: str) -> None:
    schema = f"vfs_probe_{uuid4().hex[:10]}"
    await schema_ddl(f"CREATE SCHEMA {schema}")
    storage = PostgresStorage(url=URL, schema=schema)
    escaped: list[BaseException] = []
    at_commit: list[BaseException] = []
    sessions: list[AsyncSession] = []
    pids: list[int] = []
    original_classify = storage._host.classify_failure
    original_commit = AsyncSession.commit
    gate = storage._gate
    holder_engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    holder = None

    def recording_classify(exc: BaseException, *, context: str) -> Any:
        escaped.append(exc)
        return original_classify(exc, context=context)

    async def recorded_gate(session: AsyncSession, *args: Any, **kwargs: Any) -> Any:
        sessions.append(session)
        return await gate(session, *args, **kwargs)

    async def writer_pid() -> int:
        pid = int((await sessions[-1].execute(text("SELECT pg_backend_pid()"))).scalar_one())
        pids.append(pid)
        return pid

    try:
        assert (await storage.first_touch()).success
        assert (await storage.write(entries=[Entry(path=Path("/warm.txt"), content="w")])).success
        storage._host.classify_failure = recording_classify  # ty: ignore[invalid-assignment]
        storage._gate = recorded_gate  # ty: ignore[invalid-assignment]
        armed = {"on": True}
        cutters: list[asyncio.Future[None]] = []

        if name == "before a statement (idle in transaction)":

            async def handler() -> None:
                seams.clear("write:before-apply")
                print("  terminate returned", await terminate(await writer_pid()))

            seams.install("write:before-apply", handler)

        elif name == "between the last statement and COMMIT":

            async def commit(self: AsyncSession) -> None:
                if armed["on"] and sessions and self is sessions[-1]:
                    armed["on"] = False
                    print("  terminate returned", await terminate(await writer_pid()))
                try:
                    await original_commit(self)
                except BaseException as exc:
                    at_commit.append(exc)
                    raise

            AsyncSession.commit = commit  # ty: ignore[invalid-assignment]

        else:  # a statement in flight, or COMMIT in flight: a trigger waits on a lock the probe holds
            in_commit = name == "during COMMIT"
            timing = "DEFERRABLE INITIALLY DEFERRED" if in_commit else "NOT DEFERRABLE"
            await schema_ddl(
                f"CREATE FUNCTION {schema}.wait_on_lock() RETURNS trigger LANGUAGE plpgsql AS "
                f"$$ BEGIN PERFORM pg_advisory_xact_lock({LOCK_KEY}); RETURN NULL; END $$"
            )
            await schema_ddl(
                f"CREATE CONSTRAINT TRIGGER wait_on_lock AFTER INSERT ON {schema}.vfs_entries "
                f"{timing} FOR EACH ROW EXECUTE FUNCTION {schema}.wait_on_lock()"
            )
            holder = await holder_engine.connect()
            await holder.execute(text("SELECT pg_advisory_lock(:k)"), {"k": LOCK_KEY})
            prefix = "COMMIT%" if in_commit else "INSERT%"

            async def arm_cut() -> None:
                pid = await writer_pid()
                cutters.append(asyncio.ensure_future(cut_when_waiting(pid, prefix)))

            if in_commit:

                async def commit(self: AsyncSession) -> None:
                    if armed["on"] and sessions and self is sessions[-1]:
                        armed["on"] = False
                        await arm_cut()
                        try:
                            await original_commit(self)
                        except BaseException as exc:
                            at_commit.append(exc)
                            raise
                        finally:
                            await cutters[0]
                        return
                    await original_commit(self)

                AsyncSession.commit = commit  # ty: ignore[invalid-assignment]
            else:

                async def handler() -> None:
                    seams.clear("write:before-apply")
                    await arm_cut()

                seams.install("write:before-apply", handler)

        result = await asyncio.wait_for(storage.write(entries=[Entry(path=Path("/f.txt"), content="x")]), timeout=60)
        for cutter in cutters:
            await cutter
        AsyncSession.commit = original_commit  # ty: ignore[invalid-assignment]
        if holder is not None:
            await holder.execute(text("SELECT pg_advisory_unlock_all()"))
            await holder.close()
            holder = None
        print(f"  attempts (gate calls): {len(sessions)}")
        for exc in at_commit:
            print("  raised by session.commit():", describe(exc, storage))
            print("  spec's guard verdict:", spec_guard_verdict(exc, storage))
        for exc in escaped:
            print("  reached classify_failure:", describe(exc, storage))
        [error] = result.errors
        print(f"  dev answers: kind={error.kind} retryable={error.retryable} message={error.message[:120]!r}")
        landed = await storage.stat(path=Path("/f.txt"))
        print(f"  file landed: {landed.success}")
        root = await storage.stat(path=Path("/"))
        again = await storage.write(entries=[Entry(path=Path("/g.txt"), content="y")])
        async with storage._host.session_factory() as session:
            next_pid = int((await session.execute(text("SELECT pg_backend_pid()"))).scalar_one())
        print(
            f"  next stat / ok: {root.success}; next write ok: {again.success}; "
            f"next backend pid differs from the ended one: {next_pid not in pids}"
        )
    finally:
        AsyncSession.commit = original_commit  # ty: ignore[invalid-assignment]
        seams.clear("write:before-apply")
        if holder is not None:
            await holder.close()
        await holder_engine.dispose()
        await storage.close()
        await schema_ddl(f"DROP SCHEMA {schema} CASCADE")


async def main() -> None:
    engine = create_async_engine(URL)
    async with engine.connect() as conn:
        print("server:", (await conn.execute(text("SHOW server_version"))).scalar())
    await engine.dispose()
    cases = (
        "before a statement (idle in transaction)",
        "while a statement is in flight",
        "between the last statement and COMMIT",
        "during COMMIT",
    )
    for name in cases:
        print(f"\n== {name}")
        await run_case(name)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
