"""Question 7, Postgres: the vector leg under a partial view as one statement, the visible set driving.

Today the leg runs one bounded sort per visibility clause, so its statement count grows with the caller's
grants. The candidate is one statement: the visible entries (everyone, owner, and the caller's grants read
through the closure) drive, each entry's chunks are fetched by `entry_id` behind a fence, and one top-N sort
keeps the nearest. The fence leaves the planner no way to rank every chunk before the join.
"""

from __future__ import annotations

from pgx import connect, explain, run, shape
from q10_plan_robustness import FORGET
from rshape import LEVELS, MINE

QUERY = "[" + ",".join(str(round(0.05 * (i - 8), 2)) for i in range(16)) + "]"
STATEMENT = f"""WITH mine AS MATERIALIZED (SELECT {MINE} AS r)
SELECT c.id, c.embedding <=> $3::vector AS distance, visible.entry_id FROM (
    SELECT e.entry_id FROM vfs_entries e WHERE e.everyone_level >= 2 AND e.chunked AND e.deleted_at IS NULL
    UNION ALL
    SELECT e.entry_id FROM vfs_entries e WHERE e.owner_id = $1 AND e.everyone_level < 2 AND e.chunked AND e.deleted_at IS NULL
    UNION ALL
    SELECT e.entry_id FROM mine CROSS JOIN LATERAL unnest(mine.r) u(r) CROSS JOIN LATERAL (
        SELECT e.entry_id, e.everyone_level, e.owner_id, e.chunked, e.deleted_at FROM vfs_entries e WHERE e.path >= lower(u.r) AND e.path < upper(u.r) OFFSET 0) e
        WHERE NOT upper_inc(u.r) AND e.everyone_level < 2 AND e.owner_id IS DISTINCT FROM $1 AND e.chunked AND e.deleted_at IS NULL
    UNION ALL
    SELECT e.entry_id FROM mine CROSS JOIN LATERAL unnest(mine.r) u(r) CROSS JOIN LATERAL (
        SELECT e.entry_id, e.everyone_level, e.owner_id, e.chunked, e.deleted_at FROM vfs_entries e WHERE e.path = lower(u.r) OFFSET 0) e
        WHERE upper_inc(u.r) AND e.everyone_level < 2 AND e.owner_id IS DISTINCT FROM $1 AND e.chunked AND e.deleted_at IS NULL
) visible CROSS JOIN LATERAL (SELECT c.id, c.embedding FROM vfs_chunks c WHERE c.entry_id = visible.entry_id AND c.embedding IS NOT NULL OFFSET 0) c
ORDER BY distance NULLS LAST, c.id LIMIT 50"""
# What one clause of today's fan costs for the same caller: the common directory's range alone.
ONE_CLAUSE = """SELECT c.id, c.embedding <=> $1::vector AS distance, e.entry_id FROM vfs_chunks c JOIN vfs_entries e ON e.entry_id = c.entry_id
    WHERE c.embedding IS NOT NULL AND e.chunked AND e.deleted_at IS NULL AND e.everyone_level < 2 AND e.path > '/org/t00/p000/d00/' AND e.path < '/org/t00/p000/d000'
    ORDER BY distance NULLS LAST, c.id LIMIT 50"""
EVERYONE_CLAUSE = """SELECT c.id, c.embedding <=> $1::vector AS distance, e.entry_id FROM vfs_chunks c JOIN vfs_entries e ON e.entry_id = c.entry_id
    WHERE c.embedding IS NOT NULL AND e.chunked AND e.deleted_at IS NULL AND e.everyone_level >= 2
    ORDER BY distance NULLS LAST, c.id LIMIT 50"""


async def main() -> None:
    conn = await connect()
    one = await explain(conn, ONE_CLAUSE, QUERY)
    everyone = await explain(conn, EVERYONE_CLAUSE, QUERY)
    print(f"today, one grant clause: {one['blocks']}b {one['ms']:.1f}ms | today, the everyone clause: {everyone['blocks']}b {everyone['ms']:.1f}ms")
    print("   everyone clause plan:", shape(everyone["nodes"]))
    for caller in ("c1", "c100", "c10000", "m200_10000", "u0012", "nest"):
        found = await explain(conn, STATEMENT, caller, LEVELS, QUERY)
        generic = await explain(conn, STATEMENT, caller, LEVELS, QUERY, settings={"plan_cache_mode": "force_generic_plan"})
        tx = conn.transaction()
        await tx.start()
        for edit in FORGET:
            await conn.execute(edit)
        await conn.execute("SET LOCAL statement_timeout = '30s'")
        try:
            blind = await explain(conn, STATEMENT, caller, LEVELS, QUERY)
            blind_text = f"{blind['blocks']}b t{blind['temp']} same_plan={blind['nodes'] == found['nodes']}"
        except Exception as exc:
            blind_text = f"failed: {type(exc).__name__}"
        await tx.rollback()
        print(
            f"{caller:11s} one statement: {found['blocks']}b temp={found['temp']} {found['ms']:.1f}ms"
            f" | generic: {generic['blocks']}b same_plan={generic['nodes'] == found['nodes']} | no statistics: {blind_text}"
        )
    print("   plan:", shape(found["nodes"]))
    await conn.close()


if __name__ == "__main__":
    run(main)
