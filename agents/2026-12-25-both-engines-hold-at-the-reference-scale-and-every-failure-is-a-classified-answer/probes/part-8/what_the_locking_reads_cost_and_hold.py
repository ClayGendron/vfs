"""The spelling, the plan and the strength of each locking read, on Postgres, over a vfs schema of its own.

    timeout 300 uv run python what_the_locking_reads_cost_and_hold.py

Prints plans, rows and states, never seconds.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
FILES = 20_000


async def main() -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with owner.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    engine = create_async_engine(URL, connect_args={"server_settings": {"search_path": schema}})
    try:
        for start in range(0, FILES, 10_000):
            batch = [Entry(path=f"/d{i % 1000}/f{i}.txt", content="x") for i in range(start, start + 10_000)]
            assert (await fs.write(entries=batch, parents=True)).success
        for _ in range(3):
            await fs.write(path="/d1/again.txt", content="x")
            await fs.delete("/d1/again.txt")
        async with owner.connect() as conn:
            await conn.execute(text(f"ANALYZE {schema}.vfs_entries"))

        async with engine.connect() as conn:
            async def plan(label: str, sql: str, **binds) -> None:
                lines = (await conn.execute(text("EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY OFF) " + sql), binds)).scalars().all()
                print(f"\n### {label}\n")
                print("\n".join("    " + (line[:150] + " ..." if len(line) > 150 else line) for line in lines))
                await conn.rollback()

            print("## plans")
            wanted = "','".join(f"/d{i % 1000}/f{i}.txt" for i in range(10_000))
            await plan("roots: 10,000 live paths FOR UPDATE", f"SELECT entry_id FROM vfs_entries WHERE path IN ('{wanted}') AND deleted_at IS NULL ORDER BY path FOR UPDATE")
            parents = "','".join(["/", *(f"/d{i}" for i in range(1000))])
            await plan("anchors: their 1,001 directories FOR KEY SHARE", f"SELECT entry_id FROM vfs_entries WHERE path IN ('{parents}') AND deleted_at IS NULL ORDER BY path FOR KEY SHARE")
            newest = "SELECT reached.* FROM (VALUES ('/d1/again.txt'), ('/d2/none.txt')) AS targets(p) JOIN LATERAL (SELECT entry_id, path, version FROM vfs_entries WHERE path = targets.p AND deleted_at IS NOT NULL ORDER BY deleted_at DESC, name_generation DESC LIMIT 1 FOR UPDATE) AS reached ON true"
            await plan("the newest deleted row at each path, FOR UPDATE inside the driven seek", newest)
            ids = (await conn.execute(text("SELECT entry_id, path FROM vfs_entries WHERE path LIKE '/d%' AND kind = 'directory' ORDER BY path"))).all()
            pairs = ",".join(f"('{e}'::uuid, '{p}'::varchar)" for e, p in ids)
            await plan("today's parent bump: VALUES join over 1,000 parents", f"UPDATE vfs_entries SET version = version + 1 FROM (VALUES {pairs}) AS incoming(v_id, v_path) WHERE entry_id = v_id AND path = v_path AND deleted_at IS NULL RETURNING entry_id")
            order = (await conn.execute(text(f"UPDATE vfs_entries SET version = version + 1 FROM (VALUES {pairs}) AS incoming(v_id, v_path) WHERE entry_id = v_id AND path = v_path AND deleted_at IS NULL RETURNING path"))).scalars().all()
            print(f"\nrows came back in path order: {order == sorted(order)}; the first four: {order[:4]}")
            await conn.rollback()

        print("\n## which held lock stops which statement\n")
        held = {
            "anchor: FOR KEY SHARE on /d1": "SELECT 1 FROM vfs_entries WHERE path = '/d1' AND deleted_at IS NULL FOR KEY SHARE",
            "the source's edge lock: FOR SHARE on /d1": "SELECT 1 FROM vfs_entries WHERE path = '/d1' AND deleted_at IS NULL FOR SHARE",
            "root: FOR UPDATE on /d1": "SELECT 1 FROM vfs_entries WHERE path = '/d1' AND deleted_at IS NULL FOR UPDATE",
        }
        tries = {
            "bump": "UPDATE vfs_entries SET version = version + 1 WHERE path = '/d1' AND deleted_at IS NULL",
            "relabel": "UPDATE vfs_entries SET everyone_level = 5 WHERE path = '/d1' AND deleted_at IS NULL",
            "delete's stamp": "UPDATE vfs_entries SET deleted_at = now(), trash_root_id = entry_id, name_generation = id WHERE path = '/d1' AND deleted_at IS NULL",
            "move's rewrite": "UPDATE vfs_entries SET path = '/z1' WHERE path = '/d1' AND deleted_at IS NULL",
            "anchor": "SELECT 1 FROM vfs_entries WHERE path = '/d1' AND deleted_at IS NULL FOR KEY SHARE",
            "plain read": "SELECT version FROM vfs_entries WHERE path = '/d1' AND deleted_at IS NULL",
        }
        print("| Held | " + " | ".join(tries) + " |\n|" + "---|" * (len(tries) + 1))
        async with engine.connect() as holder, engine.connect() as rival:
            for label, sql in held.items():
                await holder.execute(text(sql))
                states = []
                for attempt in tries.values():
                    await rival.execute(text("SET LOCAL lock_timeout = '300ms'"))
                    try:
                        await rival.execute(text(attempt))
                        states.append("passes")
                    except Exception as exc:
                        states.append("waits" if "lock timeout" in str(exc) else repr(exc)[:60])
                    await rival.rollback()
                print(f"| {label} | " + " | ".join(states) + " |")
                await holder.rollback()

        print("\n## a queue at one directory: /d1 is held FOR KEY SHARE, a second call waits for it FOR UPDATE, and a third arrives\n")
        async with engine.connect() as holder, engine.connect() as waiter, engine.connect() as rival:
            await holder.execute(text(held["anchor: FOR KEY SHARE on /d1"]))
            root = asyncio.create_task(waiter.execute(text(held["root: FOR UPDATE on /d1"])))
            await asyncio.sleep(0.5)
            print("the second call returned:", root.done())
            for name in ("anchor", "bump", "plain read"):
                await rival.execute(text("SET LOCAL lock_timeout = '300ms'"))
                try:
                    await rival.execute(text(tries[name]))
                    print("the third call,", name, "-> passes")
                except Exception as exc:
                    print("the third call,", name, "->", "waits" if "lock timeout" in str(exc) else repr(exc)[:80])
                await rival.rollback()
            await holder.execute(text(tries["bump"]))
            print("the holder bumps /d1 itself -> passes")
            await holder.rollback()
            await root
            await waiter.rollback()

        print("\n## the newest deleted row is restored while a second call waits for it\n")
        async with engine.connect() as holder, engine.connect() as waiter:
            first = (await holder.execute(text(newest))).all()
            second = asyncio.create_task(waiter.execute(text(newest)))
            await asyncio.sleep(0.3)
            print("the second call returned while the first held the row:", second.done())
            await holder.execute(text("UPDATE vfs_entries SET deleted_at = NULL, trash_root_id = NULL, name_generation = 0 WHERE entry_id = :i"), {"i": first[0].entry_id})
            await holder.commit()
            after = (await second).all()
            print("the second call then holds:", "the same row" if [r.entry_id for r in after] == [r.entry_id for r in first] else f"{len(after)} other row, the next newest at the path")
            await waiter.rollback()

        print("\n## three calls: an anchor, an open create in the same directory, and a root that waits for both\n")
        async with engine.connect() as holder, engine.connect() as creator, engine.connect() as waiter:
            await holder.execute(text(held["anchor: FOR KEY SHARE on /d1"]))
            await creator.execute(text(tries["bump"]))
            root = asyncio.create_task(waiter.execute(text(held["root: FOR UPDATE on /d1"])))
            await asyncio.sleep(0.3)
            own = asyncio.create_task(holder.execute(text(tries["bump"])))
            await asyncio.wait([root, own], timeout=4, return_when=asyncio.FIRST_COMPLETED)
            for name, task in (("the root's lock", root), ("the anchor holder's own bump", own)):
                state = "waits" if not task.done() else "granted" if task.exception() is None else getattr(task.exception().orig, "sqlstate", "?")
                print(name, "->", state)
            await creator.rollback()
            if own.done() and own.exception() is not None:
                await holder.rollback()
            await asyncio.wait([root, own], timeout=4)
            print("once the create ends: the anchor holder's own bump ->", "granted" if own.done() and own.exception() is None else "not granted")
            for conn, task in ((holder, own), (waiter, root)):
                if not task.done():
                    await asyncio.wait([task], timeout=4)
                await conn.rollback()
    finally:
        await engine.dispose()
        await fs.close()
        async with owner.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await owner.dispose()


asyncio.run(main())
