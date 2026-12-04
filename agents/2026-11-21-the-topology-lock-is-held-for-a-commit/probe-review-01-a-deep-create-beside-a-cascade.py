"""A file created deep in a subtree commits while a cascade delete (or a move) of that subtree runs.

Run from the repository root:

    uv run python agents/2026-11-21-the-topology-lock-is-held-for-a-commit/probe-review-01-a-deep-create-beside-a-cascade.py postgres URL
    uv run python agents/2026-11-21-the-topology-lock-is-held-for-a-commit/probe-review-01-a-deep-create-beside-a-cascade.py sqlite

The write of /a/b/new.md is paused right after its guarded parent bump of
/a/b (the bump holds /a/b's row lock, the insert is uncommitted). A delete
of /a (cascade), or a move of /a to /z, then starts on its own connection
under today's mount lock; the write commits about one second later. The
probe prints the final rows: a live /a/b/new.md under a deleted /a/b, or a
/a/b/new.md whose parent row now sits at /z/b, is the gap.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import writes
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
REAL_BUMP = writes._bump_parents


async def rows(storage: Any, schema: str | None) -> list[tuple[Any, ...]]:
    table = f"{schema}.vfs_entries" if schema else "vfs_entries"
    async with storage._host.engine.connect() as conn:
        found = await conn.execute(
            text(
                f"SELECT e.path, e.deleted_at IS NOT NULL AS deleted, p.path AS parent_path,"
                f" p.deleted_at IS NOT NULL AS parent_deleted FROM {table} e LEFT JOIN {table} p"
                f" ON p.entry_id = e.parent_id WHERE e.path LIKE '/a%' OR e.path LIKE '/z%' ORDER BY e.path"
            )
        )
        return [tuple(r) for r in found]


async def scenario(storage: Any, schema: str | None, rival: str, url: str | None) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/a/b/old.md"), content="o")], parents=True)).success
    bumped = asyncio.Event()
    release = asyncio.Event()
    armed = True

    async def paused_bump(*args: Any, **kwargs: Any) -> Any:
        nonlocal armed
        out = await REAL_BUMP(*args, **kwargs)
        if armed:
            armed = False
            bumped.set()
            await release.wait()
        return out

    writes._bump_parents = paused_bump
    try:
        write = asyncio.ensure_future(storage.write(entries=[Entry(path=Path("/a/b/new.md"), content="n")]))
        try:
            await asyncio.wait_for(bumped.wait(), 5)
        except TimeoutError:
            print(f"{rival}: the write never reached its bump (it waits behind the writer transaction)")
        if rival == "delete":
            call = storage.delete(path=Path("/a"), authority=SYSTEM)
        else:
            call = storage.move(operations=[ResolvedPair(Path("/a"), Path("/z"))])
        topo = asyncio.ensure_future(call)
        await asyncio.sleep(1.0)
        if url is not None:
            eng = create_async_engine(url)
            async with eng.connect() as conn:
                waiting = (
                    await conn.execute(
                        text(
                            "SELECT left(query, 60) FROM pg_stat_activity"
                            " WHERE wait_event_type = 'Lock' AND datname = current_database()"
                        )
                    )
                ).all()
            await eng.dispose()
            print(f"{rival}: waiting on a lock while the write holds /a/b: {[w[0] for w in waiting]}")
        print(f"{rival}: topology call done before the write commits: {topo.done()}")
        release.set()
        w = await asyncio.wait_for(write, 30)
        t = await asyncio.wait_for(topo, 30)
        print(f"{rival}: write ok={w.success} {[e.kind for e in w.errors]}; {rival} ok={t.success} {t.errors}")
    finally:
        writes._bump_parents = REAL_BUMP
    for r in await rows(storage, schema):
        print(f"{rival}:   path={r[0]} deleted={r[1]} parent={r[2]} parent_deleted={r[3]}")


async def main() -> None:
    which = sys.argv[1]
    for rival in ("delete", "move"):
        if which == "postgres":
            url = sys.argv[2]
            schema = f"vfs_review_{uuid.uuid4().hex[:10]}"
            admin = create_async_engine(url)
            async with admin.begin() as conn:
                await conn.execute(text(f"CREATE SCHEMA {schema}"))
            storage = PostgresStorage(url=url, schema=schema)
            try:
                await scenario(storage, schema, rival, url)
            finally:
                await storage.close()
                async with admin.begin() as conn:
                    await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
                await admin.dispose()
        else:
            with tempfile.TemporaryDirectory() as scratch:
                storage = SQLiteStorage(path=os.path.join(scratch, "probe.db"))
                try:
                    await scenario(storage, None, rival, None)
                finally:
                    await storage.close()


if __name__ == "__main__":
    asyncio.run(main())
