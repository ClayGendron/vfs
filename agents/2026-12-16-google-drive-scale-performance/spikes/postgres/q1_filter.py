"""Question 1, Postgres: which candidate rows may the caller see, at a bounded number of index entries each.

The candidates are the 1,000 files of one project directory tree (/org/t00/p000), which hold the common
directory of 50 files and, for most callers, nothing else they are granted: the miss is the expensive case.
Each shape is run for callers that differ in grants and in groups; blocks are the whole statement's.
"""

from __future__ import annotations

import sys

from pgx import connect, explain, run, shape

CANDIDATES = "e.path > '/org/t00/p000/' AND e.path < '/org/t00/p0000' AND e.kind = 'file' AND e.deleted_at IS NULL"
LEVELS = ["read", "add", "contribute", "read_write"]

# Every ancestor of e.path, the root and the path itself included.
ANCESTORS = (
    "(ARRAY(SELECT left(e.path, i - 1) FROM generate_series(2, length(e.path)) i WHERE substr(e.path, i, 1) = '/')"
    " || ARRAY['/', e.path::text])"
)
PRINCIPALS = "(SELECT $1::text AS id UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $1)"

SHAPES = {
    # No rights term: what the candidate read itself costs.
    "none": f"SELECT count(*) FROM vfs_entries e WHERE {CANDIDATES} AND ($1::text IS NOT NULL AND $2::text[] IS NOT NULL)",
    # The closure joined in the statement, every ancestor probed as one array condition.
    "closure_any": f"""SELECT count(*) FROM vfs_entries e WHERE {CANDIDATES} AND (e.everyone_level >= 2 OR e.owner_id = $1 OR EXISTS (
        SELECT 1 FROM {PRINCIPALS} p JOIN vfs_grants g ON g.principal_id = p.id
        WHERE g.level = ANY($2::text[]) AND g.path_prefix = ANY({ANCESTORS})))""",
    # The same with the ancestors as rows of a lateral function scan.
    "closure_rows": f"""SELECT count(*) FROM vfs_entries e WHERE {CANDIDATES} AND (e.everyone_level >= 2 OR e.owner_id = $1 OR EXISTS (
        SELECT 1 FROM {PRINCIPALS} p CROSS JOIN unnest({ANCESTORS}) a(prefix) JOIN vfs_grants g ON g.principal_id = p.id AND g.path_prefix = a.prefix
        WHERE g.level = ANY($2::text[])))""",
}


async def main() -> None:
    callers = sys.argv[1:] or ["c1", "c10", "c1000", "c10000", "m1_10", "m5_10", "m30_10", "m200_10", "m5_1000", "m30_1000", "m200_1000", "m200_10000", "nest"]
    conn = await connect()
    for name, sql in SHAPES.items():
        for caller in callers:
            for mode in ("force_custom_plan", "force_generic_plan"):
                found = await explain(conn, sql, caller, LEVELS, settings={"plan_cache_mode": mode})
                print(f"{name:14s} {caller:11s} {mode[6:13]:8s} blocks={found['blocks']:7d} rows={found['doc']['Plan']['Plans'][0]['Actual Rows'] if False else ''} ms={found['ms']:8.2f} plan_ms={found['plan_ms']:6.2f}")
            if caller == callers[0]:
                print("   ", shape(found["nodes"]))
    await conn.close()


run(main)
