"""Question 1, Postgres: the caller's grants as one multirange of paths, built once per statement.

A grant at `p` covers the path `p` and the open subtree `[p/, p0)`. `range_agg` merges every such range of the
caller's principals into sorted, disjoint ranges: nested grants and grants two principals share collapse there.
A candidate passes when the multirange contains its path, which the server answers by binary search.
"""

from __future__ import annotations

import sys

from pgx import connect, explain, run, shape
from q1c_filter_vs_base import LEVELS, PAGES, base_sql, page_sql

PRINCIPALS = "(SELECT $1::text AS id UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $1)"
COVER = """CROSS JOIN LATERAL (VALUES (vfs_path_range(g.path_prefix, g.path_prefix, '[]')),
        (CASE WHEN g.path_prefix = '/' THEN vfs_path_range('/', '0') ELSE vfs_path_range(g.path_prefix || '/', g.path_prefix || '0') END)) v(r)"""
MINE = f"""(SELECT coalesce(range_agg(v.r), '{{}}'::vfs_path_multirange) FROM {PRINCIPALS} p
    CROSS JOIN LATERAL (SELECT g.path_prefix FROM vfs_grants g WHERE g.principal_id = p.id AND g.level = ANY($2::text[]) OFFSET 0) g {COVER})"""
MINE_SCOPED = f"""(SELECT coalesce(range_agg(v.r), '{{}}'::vfs_path_multirange) FROM {PRINCIPALS} p
    CROSS JOIN LATERAL (SELECT g.path_prefix FROM vfs_grants g WHERE g.principal_id = p.id
        AND g.path_prefix >= $3 AND g.path_prefix < $3 || '0' AND g.level = ANY($2::text[]) OFFSET 0) g {COVER})"""


async def main() -> None:
    callers = sys.argv[1:] or ["c1", "c10", "c100", "c1000", "c10000", "m5_10", "m30_1000", "m200_10", "m200_10000", "nest"]
    conn = await connect()
    print("the multirange alone, by caller (all grants)")
    for caller in callers:
        found = await explain(conn, f"SELECT {MINE}", caller, LEVELS)
        size = await conn.fetchval(f"SELECT pg_column_size({MINE})", caller, LEVELS)
        count = await conn.fetchval(f"SELECT count(*) FROM unnest({MINE})", caller, LEVELS)
        print(f"  {caller:11s} blocks={found['blocks']:5d} ms={found['ms']:7.2f} bytes={size} ranges={count}")
    for page, (_, _, scope) in PAGES.items():
        print(f"page {page} (scope {scope})")
        for caller in callers:
            sql, sent = await base_sql(conn, caller, page)
            base = await explain(conn, sql)
            base_seen = await conn.fetchval(sql)
            full = await explain(conn, page_sql(page, f"{MINE} @> e.path::text"), caller, LEVELS)
            scoped_sql = page_sql(page, f"{MINE_SCOPED} @> e.path::text")
            scoped = await explain(conn, scoped_sql, caller, LEVELS, scope)
            generic = await explain(conn, scoped_sql, caller, LEVELS, scope, settings={"plan_cache_mode": "force_generic_plan"})
            seen = await conn.fetchval(scoped_sql, caller, LEVELS, scope)
            print(
                f"  {caller:11s} base: {base['blocks']}b/{base['ms']:.2f}ms binds={sent}B n={base_seen} | all grants: {full['blocks']}b/{full['ms']:.2f}ms"
                f" | scoped: {scoped['blocks']}b/{scoped['ms']:.2f}ms n={seen} | generic: {generic['blocks']}b same_plan={generic['nodes'] == scoped['nodes']}"
            )
            if caller == callers[0]:
                print("     plan:", shape(scoped["nodes"]))
    await conn.close()


if __name__ == "__main__":
    run(main)
