"""What the versions slice reports on Postgres when a destroy commits between its first two reads, today's body and the mended one.

    timeout 300 uv run python what_the_versions_slice_reports_beside_a_destroy.py

``serialize`` is a no-op in this process. The mended body differs in one line: a key that the count statement no longer
finds is dropped. Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
import inspect
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import retention, topology, trash
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
OLD = "aged = [key for key in candidates if key not in young]\n        expected_rows = sum("
NEW = "aged = [key for key in candidates if key in counts and key not in young]\n        expected_rows = sum("


async def nothing(session, lock) -> None:
    return None


async def run(label: str, reclaim, phase: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with owner.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    real, fired, answers = retention.membership, [], []
    try:
        assert (await fs.write(entries=[Entry(path=p, content="x") for p in ("/a/x", "/a/y")], parents=True)).success
        assert (await fs.edit("/a/x", old="x", new="z")).success
        assert (await fs.delete("/a/x")).success
        host = storage._host

        async def slice_(session):
            execute = session.execute

            async def watched(stmt, *args, **kw):
                answer = await execute(stmt, *args, **kw)
                if not fired and f"vfs_{phase}" in str(stmt):
                    fired.append(phase)
                    answers.append((await storage.destroy(path=Path("/.vfs/trash/a/x"))).success)
                return answer

            session.execute = watched
            try:
                result, _, count = await reclaim(
                    session, host.tables, host.profile, host.membership_budget, phase, path=Path("/.vfs/trash"),
                    fence=datetime.now(UTC) + timedelta(days=1), after=None, limit=100, open_only=False)
            finally:
                del session.execute
            counted.append((count, [error.message for error in result.errors]))
            return result

        counted: list = []
        result = await storage._execute_topology("destroy", slice_)
        print(f"- {label}, {phase}: destroy ok={answers}, slice success={result.success}, runs to the end {len(counted)}, "
              f"reported {counted[-1][0]}, warnings {[m[:60] for m in counted[-1][1]]}")
    finally:
        retention.membership = real
        await fs.close()
        async with owner.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await owner.dispose()


async def main() -> None:
    trash.serialize = topology.serialize = retention.serialize = nothing
    source = inspect.getsource(retention.reclaim_orphans)
    assert source.count(OLD) == 1
    space = dict(vars(retention))
    exec(compile("from __future__ import annotations\n" + source.replace(OLD, NEW), "mended", "exec"), space)
    for phase in ("versions", "content"):
        await run("today's body", retention.reclaim_orphans, phase)
        await run("the mended body", space["reclaim_orphans"], phase)


asyncio.run(main())
