"""Questions 4 and 8, Postgres: how the caller's principals reach the statement, and what the grants key must carry.

Question 4: the per-statement read of the caller's grants with the closure joined in SQL, against the same read
driven by a bound list of principal ids. Question 8: the same read with the unique key as it is
`(principal_id, path_prefix)` and with `level` riding in it (`INCLUDE (level)`), and the cost of writing a batch
of 10,000 grants under each key. The key is swapped inside a transaction that is rolled back.
"""

from __future__ import annotations

import json

from pgx import connect, explain, run, shape
from rshape import LEVELS, mine

BOUND = "(SELECT unnest($1::text[]) AS id)"
BATCH = """INSERT INTO vfs_grants (id, principal_id, path_prefix, level, granted_by, granted_at, revision)
    SELECT 2000000000 + i, 'batch-writer', '/org/t05/p' || lpad((i / 100)::text, 3, '0') || '/d' || lpad((i % 100)::text, 2, '0'), 'read', 'spike', now(), 1
    FROM generate_series(0, 9999) i"""


async def write_cost(conn) -> str:
    raw = await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, WAL, FORMAT JSON) " + BATCH)
    plan = json.loads(raw)[0]["Plan"]
    return f"blocks={plan['Shared Hit Blocks'] + plan['Shared Read Blocks']} dirtied={plan['Shared Dirtied Blocks']} wal_bytes={plan['WAL Bytes']} wal_records={plan['WAL Records']}"


async def main() -> None:
    conn = await connect()
    columns = await conn.fetch("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'vfs_grants' ORDER BY ordinal_position")
    print("grants columns:", [(c[0], c[1]) for c in columns])
    print("question 4: closure joined against bound ids (all grants at read)")
    for caller in ("c10", "m1_10", "m5_10", "m30_10", "m200_10", "m200_1000", "m200_10000"):
        ids = [caller] + [r[0] for r in await conn.fetch("SELECT ancestor_id FROM vfs_principal_closure WHERE member_id = $1", caller)]
        joined = await explain(conn, f"SELECT {mine(False)}", caller, LEVELS)
        bound = await explain(conn, f"SELECT {mine(False, principals=BOUND)}", ids, LEVELS)
        generic = await explain(conn, f"SELECT {mine(False, principals=BOUND)}", ids, LEVELS, settings={"plan_cache_mode": "force_generic_plan"})
        sent = sum(len(i) + 4 for i in ids)
        print(
            f"  {caller:11s} principals={len(ids):3d} joined: {joined['blocks']}b {joined['ms']:.2f}ms 0B | bound: {bound['blocks']}b {bound['ms']:.2f}ms {sent}B"
            f" generic_same={generic['nodes'] == bound['nodes']}"
        )
    print("   bound plan:", shape(bound["nodes"]))
    print("question 8: the key without and with the level")
    for label, swap in (("key as shipped", None), ("key INCLUDE (level)", True)):
        tx = conn.transaction()
        await tx.start()
        if swap:
            await conn.execute("ALTER TABLE vfs_grants DROP CONSTRAINT uq_vfs_grants_key")
            await conn.execute("CREATE UNIQUE INDEX uq_vfs_grants_key ON vfs_grants (principal_id, path_prefix) INCLUDE (level)")
            size = await conn.fetchval("SELECT pg_relation_size('uq_vfs_grants_key')")
            print(f"  {label}: index bytes={size}")
        else:
            print(f"  {label}: index bytes={await conn.fetchval('SELECT pg_relation_size($1::regclass)', 'uq_vfs_grants_key')}")
        for caller in ("c10", "c1000", "c10000", "m200_10000"):
            found = await explain(conn, f"SELECT {mine(False)}", caller, LEVELS)
            scoped = await explain(conn, f"SELECT {mine(True)}", caller, LEVELS, "/org/t00")
            print(f"    read {caller:11s} all: {found['blocks']}b {found['ms']:.2f}ms | scoped /org/t00: {scoped['blocks']}b {scoped['ms']:.2f}ms")
        print("    plan:", shape(found["nodes"]))
        print("    batch of 10,000 grants:", await write_cost(conn))
        await tx.rollback()
    await conn.close()


if __name__ == "__main__":
    run(main)
