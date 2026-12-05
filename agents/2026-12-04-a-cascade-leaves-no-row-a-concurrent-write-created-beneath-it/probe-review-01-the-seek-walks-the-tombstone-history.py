"""A directory whose subtree holds a long tombstone history: rows the cascade's seek walks, against the live rows it moves.

Run: uv run python PROBE URL. Seeds /a/b/hot.md deleted and rewritten N times plus 10 live files, then counts the
seek's index rows (EXPLAIN ANALYZE) after a move of /a and the same seek served by the live path index.
"""
from __future__ import annotations

import asyncio
import sys
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.postgres import PostgresStorage

N = 2000


async def main(url: str) -> None:
    schema = f"probe_{uuid.uuid4().hex[:10]}"
    admin = create_async_engine(url)
    async with admin.begin() as c:
        await c.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=url, schema=schema)
    try:
        live = [Entry(path=Path(f"/a/b/f{i}.md"), content="x") for i in range(10)]
        assert (await storage.write(entries=live, parents=True)).success
        async with storage._host.engine.begin() as c:
            # Bulk tombstone history at /a/b/hot.md, as a thousand deletes of one name a day would leave.
            cols = (await c.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_schema=:s AND table_name='vfs_entries'"
                " AND column_name NOT IN ('id','entry_id','path','name','deleted_at','trash_root_id','name_generation')"),
                {"s": schema})).scalars().all()
            names = ", ".join(cols)
            picked = ", ".join(f"p.{n}" for n in cols)
            await c.execute(text(
                f"INSERT INTO {schema}.vfs_entries (entry_id, path, name, deleted_at, trash_root_id, name_generation, {names})"
                f" SELECT gen_random_uuid(), '/a/b/hot.md', 'hot.md', now(), gen_random_uuid(), g, {picked}"
                f" FROM generate_series(1, {N}) g, (SELECT * FROM {schema}.vfs_entries WHERE path='/a/b/f0.md') p"))
            await c.execute(text(f"ANALYZE {schema}.vfs_entries"))
        res = await storage.move(operations=[ResolvedPair(Path("/a"), Path("/z"))])
        print("move", res.success, res.errors[:1])
        async with storage._host.engine.connect() as c:
            t = f"{schema}.vfs_entries"
            for label, cond in (("seek as built", "CASE WHEN deleted_at IS NULL THEN 1 ELSE 0 END = 1"), ("bare liveness", "deleted_at IS NULL")):
                plan = (await c.execute(text(
                    f"EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) SELECT path FROM {t} WHERE path > '/a/' AND path < '/a0' AND {cond}"
                    " ORDER BY path LIMIT 1"))).scalars().all()
                print(label); print("\n".join(plan)); print("---")
            plan = (await c.execute(text(
                f"EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) SELECT entry_id FROM {t} WHERE path LIKE '/z/%' AND deleted_at IS NULL"))).scalars().all()
            print("rewrite-style select of live descendants"); print("\n".join(plan))
    finally:
        await storage.close()
        async with admin.begin() as c:
            await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


asyncio.run(main(sys.argv[1]))
