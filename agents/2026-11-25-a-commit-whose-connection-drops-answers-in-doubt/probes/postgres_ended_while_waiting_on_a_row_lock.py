"""A write's backend ended while one of its statements waits on a row lock a second connection holds.

Run from the repository root with the leg's URL set:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://... uv run python agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/postgres_ended_while_waiting_on_a_row_lock.py

This is the cut the new test of a loss inside a statement makes on the Postgres leg, with no DDL in the
schema. A file is written; a second connection opens a transaction and locks the file's entry row with
``SELECT ... FOR UPDATE``; an overwrite of the file is started; a handler on ``write:before-apply``
reads the writer's ``pg_backend_pid()``; once ``pg_blocking_pids`` shows the writer blocked by the
holder, the writer's backend is ended with ``pg_terminate_backend(pid, 5000)``. The cut is placed by
state, not by a clock. The probe prints what reached the classifier, what ``dev`` answers, the file's
content after the cut, how many attempts ran, and whether the next ``stat`` and ``write`` succeed.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.dialects import driver_origin, is_retryable
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ["VFS_TEST_POSTGRES_URL"]


async def autocommit(statement: str, **binds: Any) -> Any:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text(statement), binds)
            return result.scalar() if result.returns_rows else None
    finally:
        await engine.dispose()


async def main() -> int:
    print("server:", await autocommit("SHOW server_version"))
    schema = f"vfs_probe_{uuid4().hex[:10]}"
    await autocommit(f"CREATE SCHEMA {schema}")
    storage = PostgresStorage(url=URL, schema=schema)
    sessions: list[AsyncSession] = []
    escaped: list[BaseException] = []
    gate = storage._gate
    original_classify = storage._host.classify_failure
    holder_engine = create_async_engine(URL)
    try:
        assert (await storage.first_touch()).success
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="old")])).success

        async def recorded_gate(session: AsyncSession, *args: Any, **kwargs: Any) -> Any:
            sessions.append(session)
            return await gate(session, *args, **kwargs)

        def recording_classify(exc: BaseException, *, context: str) -> Any:
            escaped.append(exc)
            return original_classify(exc, context=context)

        storage._gate = recorded_gate  # ty: ignore[invalid-assignment]
        storage._host.classify_failure = recording_classify  # ty: ignore[invalid-assignment]
        entry = storage._host.tables.entry.fullname
        async with holder_engine.connect() as holder:
            await holder.begin()
            await holder.execute(text(f"SELECT 1 FROM {entry} WHERE path = '/f.txt' FOR UPDATE"))
            holder_pid = (await holder.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            found: asyncio.Future[int] = asyncio.get_running_loop().create_future()

            async def handler() -> None:
                seams.clear("write:before-apply")
                found.set_result(int((await sessions[-1].execute(text("SELECT pg_backend_pid()"))).scalar_one()))

            seams.install("write:before-apply", handler)
            writing = asyncio.ensure_future(storage.write(entries=[Entry(path=Path("/f.txt"), content="new")]))
            pid = await asyncio.wait_for(found, timeout=30)
            blocked = "SELECT :h = ANY(pg_blocking_pids(:p))"
            while not await autocommit(blocked, h=holder_pid, p=pid):
                await asyncio.sleep(0.01)
            waiting = await autocommit("SELECT left(query, 60) FROM pg_stat_activity WHERE pid = :p", p=pid)
            print("writer", pid, "blocked by holder", holder_pid, "inside:", repr(waiting))
            print("pg_terminate_backend returned:", await autocommit("SELECT pg_terminate_backend(:p, 5000)", p=pid))
            result = await asyncio.wait_for(writing, timeout=60)
            await holder.rollback()
        for exc in escaped:
            origin = driver_origin(exc)
            print(
                "reached classify_failure:",
                type(exc).__name__,
                "origin",
                type(origin).__name__,
                "cause",
                type(origin.__cause__).__name__ if origin.__cause__ is not None else None,
                "sqlstate",
                getattr(origin, "sqlstate", None),
                "connection_invalidated",
                getattr(exc, "connection_invalidated", None),
                "is_retryable",
                is_retryable(storage._host.profile, exc),
            )
            try:
                verdict = storage._host.engine.dialect.is_disconnect(origin, None, None)  # ty: ignore[invalid-argument-type]
            except Exception:
                verdict = False
            print("dialect's no-connection verdict:", verdict)
        [error] = result.errors
        print(f"dev answers: kind={error.kind} retryable={error.retryable} message={error.message[:100]!r}")
        print("attempts (gate calls) in the cut write:", len(sessions))
        content = (await storage.read(path=Path("/f.txt"))).one().content
        print("file content after the cut:", repr(content))
        root = await storage.stat(path=Path("/"))
        again = await storage.write(entries=[Entry(path=Path("/g.txt"), content="y")])
        print("next stat / ok:", root.success, "next write ok:", again.success)
    finally:
        seams.clear("write:before-apply")
        await holder_engine.dispose()
        await storage.close()
        await autocommit(f"DROP SCHEMA {schema} CASCADE")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
