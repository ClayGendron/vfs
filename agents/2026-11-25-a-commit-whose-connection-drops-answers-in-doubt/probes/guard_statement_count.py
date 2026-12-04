"""Whether the spec's commit guard adds a statement, a connection checkout or a commit to a successful call.

Run from the repository root; the Postgres leg runs when its URL is set:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://... uv run python \
        agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/guard_statement_count.py

The guard is not built, so its text from the spec (two seams around ``session.commit()``, and the
except arm) is put in place of ``AsyncSession.commit`` for the second run. Each run counts, over a
create, an overwrite, an edit and a 10,000-entry batch on a fresh storage: every statement the engine
was sent (``before_cursor_execute``, control statements included), every pool checkout, and every
commit the driver was asked for. The two runs must print the same numbers. SQLite's background
planner-statistics pass is switched off for both runs, since it lands at a moment no count controls.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from collections import Counter
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.dialects import driver_origin, is_retryable
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Callable

ORIGINAL_COMMIT = AsyncSession.commit
BATCH = 10_000


class CommitInDoubt(Exception):  # noqa: N818 — the spec's name
    def __init__(self, context: str) -> None:
        super().__init__(context)
        self.context = context


def guarded(profile_of: Callable[[], Any], dialect_of: Callable[[], Any]) -> Any:
    async def commit(self: AsyncSession) -> None:
        try:
            await seam("mutate:before-commit")
            await ORIGINAL_COMMIT(self)
            await seam("mutate:after-commit")
        except (DBAPIError, OSError) as exc:
            disconnect = isinstance(exc, DBAPIError) and exc.connection_invalidated
            if isinstance(exc, DBAPIError) and is_retryable(profile_of(), exc) and not disconnect:
                raise
            raise CommitInDoubt(str(driver_origin(exc))) from exc

    return commit


async def measure(storage: DatabaseStorage) -> Counter[str]:
    counts: Counter[str] = Counter()
    engine = storage._host.engine.sync_engine
    assert (await storage.first_touch()).success

    def statement(conn: Any, cursor: Any, sql: str, *args: Any) -> None:
        counts["statements"] += 1
        counts["commit statements"] += sql.strip().upper().startswith("COMMIT")

    def checkout(*args: Any) -> None:
        counts["checkouts"] += 1

    def commit(conn: Any) -> None:
        counts["driver commits"] += 1

    event.listen(engine, "before_cursor_execute", statement)
    event.listen(engine.pool, "checkout", checkout)
    event.listen(engine, "commit", commit)
    try:
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="two")])).success
        assert (await storage.edit(path=Path("/a.txt"), edits=[EditOperation(old="two", new="three")])).success
        batch = [Entry(path=Path(f"/b/{n}.txt"), content=f"{n}") for n in range(BATCH)]
        assert (await storage.write(entries=batch, parents=True)).success
    finally:
        event.remove(engine, "before_cursor_execute", statement)
        event.remove(engine.pool, "checkout", checkout)
        event.remove(engine, "commit", commit)
    return counts


async def leg(name: str, make: Callable[[], Any], teardown: Callable[[], Any]) -> None:
    results = []
    for guard in (False, True):
        storage = await make()
        if guard:
            AsyncSession.commit = guarded(lambda: storage._host.profile, lambda: storage._host.engine.dialect)  # ty: ignore[invalid-assignment]
        try:
            results.append(await measure(storage))
        finally:
            AsyncSession.commit = ORIGINAL_COMMIT  # ty: ignore[invalid-assignment]
            await storage.close()
            await teardown()
    print(f"{name}: without the guard {dict(results[0])}")
    print(f"{name}: with the guard    {dict(results[1])}")
    print(f"{name}: identical: {results[0] == results[1]}")


async def main() -> None:
    # SQLite's background planner-statistics pass lands at a moment no count controls, so it is off for both runs.
    EngineHost.statistics_enabled = property(lambda self: False)  # ty: ignore[invalid-assignment]
    with tempfile.TemporaryDirectory() as directory:
        counter = iter(range(10))

        async def make_sqlite() -> DatabaseStorage:
            return DatabaseStorage(url=f"sqlite+aiosqlite:///{directory}/s{next(counter)}.sqlite")

        async def nothing() -> None:
            return None

        await leg("sqlite", make_sqlite, nothing)
    url = os.environ.get("VFS_TEST_POSTGRES_URL")
    if url is None:
        return
    schemas: list[str] = []

    async def ddl(statement: str) -> None:
        engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
        try:
            async with engine.connect() as conn:
                await conn.execute(text(statement))
        finally:
            await engine.dispose()

    async def make_postgres() -> PostgresStorage:
        schema = f"vfs_probe_{uuid4().hex[:10]}"
        schemas.append(schema)
        await ddl(f"CREATE SCHEMA {schema}")
        return PostgresStorage(url=url, schema=schema)

    async def drop() -> None:
        await ddl(f"DROP SCHEMA {schemas.pop()} CASCADE")

    await leg("postgres", make_postgres, drop)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
