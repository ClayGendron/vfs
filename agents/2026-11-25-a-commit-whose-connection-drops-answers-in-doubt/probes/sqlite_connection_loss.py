"""What a SQLite storage, in a file and in memory, raises when its driver connection is closed before the commit.

Run from the repository root:

    uv run python agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/sqlite_connection_loss.py

The cut is the one the spec's ``end_connection`` makes with no URL: ``close()`` on the driver
connection reached through ``get_raw_connection()``, from a wrapper of ``AsyncSession.commit`` that
stands in for ``mutate:before-commit``. It prints what the commit raised, the verdicts the spec's
guard reads, the answer ``dev`` gives today, whether the file landed, and whether the next ``stat``
and ``write`` on the same storage succeed.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from typing import Any

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.dialects import driver_origin, is_retryable
from vfs.storage.backends.memory import InMemoryStorage

ORIGINAL_COMMIT = AsyncSession.commit


def verdicts(exc: BaseException, storage: DatabaseStorage) -> dict[str, Any]:
    origin = driver_origin(exc)
    try:
        dialect_says = bool(storage._host.engine.dialect.is_disconnect(origin, None, None))
    except Exception:
        dialect_says = False
    return {
        "raised": type(exc).__name__,
        "origin": type(origin).__name__,
        "connection_invalidated": getattr(exc, "connection_invalidated", None),
        "dialect_is_disconnect_without_connection": dialect_says,
        "is_retryable": is_retryable(storage._host.profile, exc),
        "guard catches it": isinstance(exc, (DBAPIError, OSError)),
        "text": str(origin)[:100],
    }


async def run(name: str, storage: DatabaseStorage) -> None:
    print(f"\n== {name}")
    raised: list[BaseException] = []
    armed = {"on": True}

    async def commit(self: AsyncSession) -> None:
        if armed["on"]:
            armed["on"] = False
            raw = await (await self.connection()).get_raw_connection()
            await raw.driver_connection.close()  # ty: ignore[unresolved-attribute]
        try:
            await ORIGINAL_COMMIT(self)
        except BaseException as exc:
            raised.append(exc)
            raise

    try:
        assert (await storage.first_touch()).success
        assert (await storage.write(entries=[Entry(path=Path("/warm.txt"), content="w")])).success
        AsyncSession.commit = commit  # ty: ignore[invalid-assignment]
        result = await asyncio.wait_for(storage.write(entries=[Entry(path=Path("/f.txt"), content="x")]), 60)
        AsyncSession.commit = ORIGINAL_COMMIT  # ty: ignore[invalid-assignment]
        for exc in raised:
            print("  raised by session.commit():", verdicts(exc, storage))
        [error] = result.errors
        print(f"  dev answers: kind={error.kind} retryable={error.retryable} message={error.message[:100]!r}")
        print(f"  file landed: {(await storage.stat(path=Path('/f.txt'))).success}")
        warm = await storage.stat(path=Path("/warm.txt"))
        print(f"  the earlier file is still there: {warm.success}")
        again = await storage.write(entries=[Entry(path=Path("/g.txt"), content="y")])
        print(f"  next stat / ok: {(await storage.stat(path=Path('/'))).success}; next write ok: {again.success}")
        if not again.success:
            print("   ", again.errors[0].message[:140])
    finally:
        AsyncSession.commit = ORIGINAL_COMMIT  # ty: ignore[invalid-assignment]
        await storage.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        await run("SQLite in a file", DatabaseStorage(url=f"sqlite+aiosqlite:///{directory}/s.sqlite"))
    await run("SQLite in memory", InMemoryStorage())


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
