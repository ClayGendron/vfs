"""The spec's lock order on Postgres, played in raw SQL on two connections.

Run from the repository root: uv run python agents/2026-11-21-the-topology-lock-is-held-for-a-commit/probe-review-02-the-lock-order-deadlocks.py postgresql://vfs:vfs@localhost:54320/vfs_topo

Case 1 (decision 1 as written: roots FOR UPDATE, then anchors FOR KEY SHARE):
C deletes /a, R moves /a/x. C takes its root and anchors and pauses (the
claim window); R takes its root /a/x and waits on its anchor /a; C's
descendant stamp then reaches /a/x. Case 2: the same with every lock in one
path order (ancestors first, each row at its own mode). Case 3: two moves
/p1/x -> /d/x and /d/y -> /p1/y, each holding both parents as anchors, bump
source parent then destination parent, as _execute_move does.
"""

from __future__ import annotations

import asyncio
import sys
import uuid

import asyncpg

PATHS = ["/", "/a", "/a/x", "/a/y", "/d", "/p1"]


async def setup(url: str, schema: str) -> None:
    conn = await asyncpg.connect(url)
    await conn.execute(f"CREATE SCHEMA {schema}")
    await conn.execute(
        f"CREATE TABLE {schema}.e (id int PRIMARY KEY, path text NOT NULL, version int NOT NULL DEFAULT 1,"
        " deleted_at timestamptz)"
    )
    for n, p in enumerate(PATHS):
        await conn.execute(f"INSERT INTO {schema}.e (id, path) VALUES ($1, $2)", n, p)
    await conn.close()


async def lock(conn: asyncpg.Connection, schema: str, paths: list[str], mode: str) -> None:
    await conn.execute(f"SELECT id FROM {schema}.e WHERE path = ANY($1::text[]) ORDER BY path {mode}", paths)


async def outcome(task: asyncio.Task) -> str:
    try:
        await task
        return "ok"
    except asyncpg.exceptions.DeadlockDetectedError:
        return "40P01 deadlock"


async def case1(url: str, schema: str, ordered: bool) -> None:
    c, r = await asyncpg.connect(url), await asyncpg.connect(url)
    await c.execute("SET deadlock_timeout = '200ms'")
    await r.execute("SET deadlock_timeout = '200ms'")
    await c.execute("BEGIN")
    await r.execute("BEGIN")
    if ordered:
        await lock(c, schema, ["/"], "FOR KEY SHARE")
        await lock(c, schema, ["/a"], "FOR UPDATE")
    else:
        await lock(c, schema, ["/a"], "FOR UPDATE")
        await lock(c, schema, ["/"], "FOR KEY SHARE")

    async def rival() -> None:
        if ordered:
            await lock(r, schema, ["/", "/a"], "FOR KEY SHARE")
            await lock(r, schema, ["/a/x"], "FOR UPDATE")
        else:
            await lock(r, schema, ["/a/x"], "FOR UPDATE")
            await lock(r, schema, ["/", "/a"], "FOR KEY SHARE")
        await r.execute(f"UPDATE {schema}.e SET path = '/d/x' WHERE path = '/a/x'")
        await r.execute("COMMIT")

    rt = asyncio.ensure_future(rival())
    await asyncio.sleep(0.5)

    async def stamp() -> None:
        await c.execute(f"UPDATE {schema}.e SET deleted_at = now() WHERE path LIKE '/a/%' AND deleted_at IS NULL")
        await c.execute("COMMIT")

    ct = asyncio.ensure_future(stamp())
    co, ro = await outcome(ct), await outcome(rt)
    label = "one path order" if ordered else "roots then anchors"
    print(f"case {'2' if ordered else '1'} ({label}): delete /a -> {co}; move /a/x -> {ro}")
    await c.close()
    await r.close()


async def case3(url: str, schema: str) -> None:
    c, r = await asyncpg.connect(url), await asyncpg.connect(url)
    for conn in (c, r):
        await conn.execute("SET deadlock_timeout = '200ms'")
        await conn.execute("BEGIN")
        await lock(conn, schema, ["/", "/d", "/p1"], "FOR KEY SHARE")
    await c.execute(f"UPDATE {schema}.e SET version = version + 1 WHERE path = '/p1'")
    await r.execute(f"UPDATE {schema}.e SET version = version + 1 WHERE path = '/d'")

    async def second(conn: asyncpg.Connection, path: str) -> None:
        await conn.execute(f"UPDATE {schema}.e SET version = version + 1 WHERE path = '{path}'")
        await conn.execute("COMMIT")

    ct = asyncio.ensure_future(second(c, "/d"))
    rt = asyncio.ensure_future(second(r, "/p1"))
    print(f"case 3 (two moves' parent bumps, anchors held): {await outcome(ct)} / {await outcome(rt)}")
    await c.close()
    await r.close()


async def main() -> None:
    url = sys.argv[1]
    for name, run in (("1", lambda s: case1(url, s, False)), ("2", lambda s: case1(url, s, True)),
                      ("3", lambda s: case3(url, s))):
        schema = f"vfs_review_lo_{uuid.uuid4().hex[:8]}"
        await setup(url, schema)
        try:
            await asyncio.wait_for(run(schema), 20)
        finally:
            admin = await asyncpg.connect(url)
            await admin.execute(f"DROP SCHEMA {schema} CASCADE")
            await admin.close()


if __name__ == "__main__":
    asyncio.run(main())
