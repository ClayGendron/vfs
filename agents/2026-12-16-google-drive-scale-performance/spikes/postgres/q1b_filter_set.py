"""Question 1, Postgres, second shape: the caller's grant prefixes are read once per statement and probed per candidate.

`mine` is one scalar subquery the planner runs once (an InitPlan): the caller's own id and its closure drive a
seek of the grants key per principal, and the prefixes at or above the needed level are packed into one jsonb
object. A candidate passes when any of its ancestors, or itself, is a key of that object: `?|` is a binary search
per key inside the executor, so no plan node can turn into a hash that spills or a scan per row.
Compared: no rights term, and three ways to spell the ancestors of a path.
"""

from __future__ import annotations

import sys

from pgx import connect, explain, run, shape

LEVELS = ["read", "add", "contribute", "read_write"]
PAGES = {
    "1k": "e.path > '/org/t00/p000/' AND e.path < '/org/t00/p0000'",
    "20k": "e.path > '/org/t00/p00' AND e.path < '/org/t00/p02'",
}
PRINCIPALS = "(SELECT $1::text AS id UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $1)"
MINE = f"""(SELECT coalesce(jsonb_object_agg(g.path_prefix, 1), '{{}}'::jsonb) FROM {PRINCIPALS} p
    CROSS JOIN LATERAL (SELECT g.path_prefix FROM vfs_grants g WHERE g.principal_id = p.id AND g.level = ANY($2::text[]) OFFSET 0) g)"""
ANCESTORS = {
    "chars": "(ARRAY(SELECT left(e.path, i - 1) FROM generate_series(2, length(e.path)) i WHERE substr(e.path, i, 1) = '/') || ARRAY['/', e.path::text])",
    "parts": "(ARRAY(SELECT array_to_string((string_to_array(e.path, '/'))[1:i], '/') FROM generate_series(2, array_length(string_to_array(e.path, '/'), 1)) i) || ARRAY['/'])",
    "regex": "(ARRAY(SELECT left(e.path, length(e.path) - length(m[1])) FROM regexp_matches(e.path, '(?=(/.*$))', 'g') m WHERE length(m[1]) < length(e.path)) || ARRAY['/', e.path::text])",
}


def statement(page: str, rights: str) -> str:
    return (
        f"SELECT count(*) FROM vfs_entries e WHERE {PAGES[page]} AND e.kind = 'file' AND e.deleted_at IS NULL"
        f" AND (e.everyone_level >= 2 OR e.owner_id = $1 OR {rights})"
    )


async def main() -> None:
    callers = sys.argv[1:] or ["c1", "c10", "c100", "c1000", "c10000", "m5_10", "m200_10", "m30_1000", "m200_1000", "m200_10000", "nest"]
    conn = await connect()
    print("ancestor spellings, caller c1000, 20k candidates")
    for name, anc in ANCESTORS.items():
        found = await explain(conn, statement("20k", f"{MINE} ?| {anc}"), "c1000", LEVELS)
        print(f"  {name:6s} blocks={found['blocks']:6d} ms={found['ms']:8.2f}")
    print("mine alone (the per-statement read), by caller")
    for caller in callers:
        found = await explain(conn, f"SELECT {MINE}", caller, LEVELS)
        size = await conn.fetchval(f"SELECT pg_column_size({MINE})", caller, LEVELS)
        print(f"  {caller:11s} blocks={found['blocks']:6d} ms={found['ms']:8.2f} jsonb_bytes={size}")
        if caller == callers[0]:
            print("    ", shape(found["nodes"]))
    for page in PAGES:
        print(f"page {page}")
        for caller in callers:
            none = await explain(conn, statement(page, "$2::text[] IS NULL"), caller, LEVELS)
            mine = await explain(conn, statement(page, f"{MINE} ?| {ANCESTORS['parts']}"), caller, LEVELS)
            seen = await conn.fetchval(statement(page, f"{MINE} ?| {ANCESTORS['parts']}"), caller, LEVELS)
            print(
                f"  {caller:11s} none: blocks={none['blocks']:6d} ms={none['ms']:7.2f} | mine: blocks={mine['blocks']:6d} ms={mine['ms']:7.2f}"
                f" plan_ms={mine['plan_ms']:.2f} visible={seen}"
            )
            if caller == callers[0]:
                print("    ", shape(mine["nodes"]))
    await conn.close()


run(main)
