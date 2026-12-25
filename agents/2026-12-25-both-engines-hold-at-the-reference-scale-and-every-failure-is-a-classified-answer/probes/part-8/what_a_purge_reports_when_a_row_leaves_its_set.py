"""What a destroy and a retention slice answer on Postgres when a restore takes a row out of their set.

    timeout 200 uv run python what_a_purge_reports_when_a_row_leaves_its_set.py

The restore takes no mount lock in this process, as the part proposes; the purges keep their code. The restore
commits after the purge has read what it will report and before it collects what it will remove.
Prints paths and answers, never seconds.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import trash
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


async def nothing(session, lock) -> None:
    return None


async def case(title: str, act, bring_back) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with owner.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema, trash_days=0)
    fs = AsyncVirtualFileSystem(storage=storage)
    purge, answers = trash._purge, []

    async def late(*args, **kw):
        if not answers:
            answers.append("begun")
            answers.append((await bring_back(fs)).success)
        return await purge(*args, **kw)

    try:
        seeded = [Entry(path=p, content="x") for p in ("/a/x", "/a/y", "/k/z")]
        assert (await fs.write(entries=seeded, parents=True)).success
        assert (await fs.delete(paths=["/a", "/k/z"])).success
        trash._purge = late
        result = await act(storage)
        live = [p for p in ("/a", "/a/x", "/a/y", "/k/z", "/k/x") if (await fs.stat(p)).success]
        print(f"\n### {title}\n\n- the restore answered: {answers[1]}")
        print(f"- the purge answered: {result.success}, and reported as destroyed: {[str(r.path) for r in result.rows]}")
        print(f"- live afterwards: {live}")
    finally:
        trash._purge = purge
        await fs.close()
        async with owner.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await owner.dispose()


async def main() -> None:
    trash.serialize = nothing
    await case(
        "1. a destroy of the root /a, and its member /a/x is restored to /k/x",
        lambda st: st.destroy(path=Path("/.vfs/trash/a")), lambda fs: fs.restore("/a/x", to="/k/x"),
    )
    await case(
        "2. a retention slice over the roots /a and /k/z, and /k/z is restored",
        lambda st: st.destroy(path=Path("/.vfs/trash")), lambda fs: fs.restore("/k/z"),
    )


asyncio.run(main())
