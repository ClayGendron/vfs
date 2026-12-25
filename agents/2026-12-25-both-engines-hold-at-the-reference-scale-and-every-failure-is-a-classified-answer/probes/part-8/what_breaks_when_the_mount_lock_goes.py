"""What two overlapping topology verbs leave on Postgres when the mount lock is taken away and nothing takes its place.

    timeout 300 uv run python what_breaks_when_the_mount_lock_goes.py

``serialize`` is a no-op in this process. Each case commits a rival inside one window of a verb and then counts
the damage. Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams, topology, trash
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"

DAMAGE = {
    "live rows with no live parent at their parent's path": (
        "SELECT count(*) FROM {s}.vfs_entries e WHERE e.deleted_at IS NULL AND e.path <> '/' AND NOT EXISTS ("
        "SELECT 1 FROM {s}.vfs_entries p WHERE p.entry_id = e.parent_id AND p.deleted_at IS NULL"
        " AND e.path = rtrim(p.path, '/') || '/' || e.name)"
    ),
    "deleted rows away from the path they were deleted at": (
        "SELECT count(*) FROM {s}.vfs_entries e WHERE e.deleted_at IS NOT NULL AND e.path LIKE '/z%'"
    ),
    "live files with no body": (
        "SELECT count(*) FROM {s}.vfs_entries e WHERE e.deleted_at IS NULL AND e.kind = 'file'"
        " AND NOT EXISTS (SELECT 1 FROM {s}.vfs_content c WHERE c.entry_id = e.entry_id)"
    ),
}


async def nothing(session, lock) -> None:
    return None


def said(result) -> str:
    return "ok" if result.success else str([(str(e.kind), str(e.path)) for e in result.errors])


async def case(title: str, seed: list[str], verb, rival, *, window: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with owner.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    fired: list[str] = []
    rewrites = topology._apply_rewrites

    async def once() -> None:
        if not fired:
            fired.append("x")
            for call in rival(fs, storage):
                answer = await call
                fired.append(said(answer))

    async def late_rewrites(*args, **kw):
        await once()
        return await rewrites(*args, **kw)

    try:
        files = [Entry(path=p, content="x") for p in seed if not p.endswith("/")]
        assert (await fs.write(entries=files, parents=True)).success
        for directory in (p.rstrip("/") for p in seed if p.endswith("/")):
            assert (await fs.mkdir(directory, parents=True)).success
        if window == "rewrite":
            topology._apply_rewrites = late_rewrites
            result = await verb(fs)
        else:
            with seams.installed(window, once):
                result = await verb(fs)
        print(f"\n### {title}\n\n- the verb answered: {said(result)}; the rival answered: {fired[1:]}")
        async with owner.connect() as conn:
            for what, sql in DAMAGE.items():
                print(f"- {what}: {(await conn.execute(text(sql.format(s=schema)))).scalar_one()}")
    finally:
        topology._apply_rewrites = rewrites
        await fs.close()
        async with owner.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await owner.dispose()


async def main() -> None:
    trash.serialize = topology.serialize = nothing
    await case(
        "1. a move of /a/x to /z/x, and /a is deleted before the move's claim",
        ["/a/x", "/z/"], lambda fs: fs.move("/a/x", "/z/x"), lambda fs, st: [fs.delete("/a")], window="transfer:post-collect",
    )
    await case(
        "2. a move of /q/x into /d, and /d is deleted before the move's claim",
        ["/q/x", "/d/"], lambda fs: fs.move("/q/x", "/d/x"), lambda fs, st: [fs.delete("/d")], window="transfer:post-collect",
    )
    await case(
        "3. a delete of /a/b, and /a is moved to /z before the delete's claim",
        ["/a/b/c"], lambda fs: fs.delete("/a/b"), lambda fs, st: [fs.move("/a", "/z")], window="delete:post-collect",
    )
    await case(
        "4. a copy of /s to /t, and /s/x is deleted and destroyed before the copy reads the bodies",
        ["/s/x", "/s/y"], lambda fs: fs.copy("/s", "/t"),
        lambda fs, st: [fs.delete("/s/x"), st.destroy(path=Path("/.vfs/trash/s/x"))], window="transfer:post-collect",
    )
    await case(
        "5. a move of /s to /z, and /s/d/x is deleted between the read of the rows beneath /s and their rewrite",
        ["/s/d/x", "/s/d/y"], lambda fs: fs.move("/s", "/z"), lambda fs, st: [fs.delete("/s/d/x")], window="rewrite",
    )


asyncio.run(main())
