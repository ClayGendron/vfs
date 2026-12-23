"""Question 3, Postgres: one directory's visible children and road directories for a partial caller.

Two shapes. `children` reads every child of the directory and asks, per child, whether a row the caller may
name lies beneath it (an owned row, a row everyone may list, a grant): the base's probes folded into one
statement. `sources` starts from what makes a child visible: the caller's grants inside the directory read
through the closure and grouped by child, a skip scan of the caller's owned rows, and a skip scan of the rows
everyone may list; the children found are then fetched by path.
"""

from __future__ import annotations

import sys

from pgx import connect, explain, run, shape
from rshape import PRINCIPALS, mine

MINE_ANY = mine(True, level="")
CHILD = "CASE WHEN strpos(substr({p}, length($3) + 2), '/') > 0 THEN left({p}, length($3) + strpos(substr({p}, length($3) + 2), '/')) ELSE {p} END"
NEXT = "CASE WHEN strpos(substr({p}, length($3) + 2), '/') > 0 THEN left({p}, length($3) + strpos(substr({p}, length($3) + 2), '/')) || '0' ELSE {p} END"

CHILDREN = f"""SELECT count(*) FILTER (WHERE shown OR road), count(*) FROM (
    SELECT e.path, (e.everyone_level >= 1 OR e.owner_id = $1 OR {MINE_ANY} @> e.path::text) AS shown,
        e.kind = 'directory' AND (
            {MINE_ANY} && vfs_path_range(e.path || '/', e.path || '0')
            OR EXISTS (SELECT 1 FROM vfs_entries o WHERE o.owner_id = $1 AND o.path > e.path || '/' AND o.path < e.path || '0' AND o.deleted_at IS NULL)
            OR EXISTS (SELECT 1 FROM vfs_entries o WHERE o.everyone_level = ANY(ARRAY[1,2,3,4,5]) AND o.path > e.path || '/' AND o.path < e.path || '0' AND o.deleted_at IS NULL)) AS road
    FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL) c"""

SOURCES = f"""WITH RECURSIVE granted AS (
    SELECT {CHILD.format(p="g.path_prefix")} AS child, min(g.path_prefix) AS sample
    FROM {PRINCIPALS} p CROSS JOIN LATERAL (SELECT g.path_prefix::text AS path_prefix FROM vfs_grants g
        WHERE g.principal_id = p.id AND g.path_prefix > $3 || '/' AND g.path_prefix < $3 || '0' OFFSET 0) g
    GROUP BY 1
), own(p, n) AS (
    SELECT (SELECT o.path FROM vfs_entries o WHERE o.owner_id = $1 AND o.path > $3 || '/' AND o.path < $3 || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), 1
    UNION ALL
    SELECT (SELECT o.path FROM vfs_entries o WHERE o.owner_id = $1 AND o.path >= {NEXT.format(p="own.p")} AND o.path > own.p AND o.path < $3 || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), own.n + 1
    FROM own WHERE own.p IS NOT NULL AND own.n < $4
), opened(lvl, p, n) AS (
    SELECT l.lvl, (SELECT o.path FROM vfs_entries o WHERE o.everyone_level = l.lvl AND o.path > $3 || '/' AND o.path < $3 || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), 1
    FROM generate_series(1, 5) l(lvl)
    UNION ALL
    SELECT opened.lvl, (SELECT o.path FROM vfs_entries o WHERE o.everyone_level = opened.lvl AND o.path >= {NEXT.format(p="opened.p")} AND o.path > opened.p AND o.path < $3 || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), opened.n + 1
    FROM opened WHERE opened.p IS NOT NULL AND opened.n < $4
), found AS (
    SELECT child, max(confirmed) AS confirmed FROM (
        SELECT granted.child, CASE WHEN EXISTS (SELECT 1 FROM vfs_entries x WHERE x.path = granted.sample AND x.deleted_at IS NULL) THEN 1 ELSE 0 END AS confirmed FROM granted
        UNION ALL SELECT {CHILD.format(p="own.p")}, 1 FROM own WHERE own.p IS NOT NULL
        UNION ALL SELECT {CHILD.format(p="opened.p")}, 1 FROM opened WHERE opened.p IS NOT NULL) legs
    GROUP BY child
)
SELECT count(*), count(*) FILTER (WHERE found.confirmed = 1),
    (SELECT count(*) FROM own WHERE own.n >= $4) + (SELECT count(*) FROM opened WHERE opened.n >= $4) AS overflow
FROM found JOIN vfs_entries e ON e.path = found.child AND e.parent_id = $2::uuid AND e.deleted_at IS NULL"""

CASES = [
    ("/users", ["u0010", "u0011", "u0012", "c1", "m200_10000"]),
    ("/org/t00/p000", ["c1", "c10000", "m200_10000", "nest"]),
    ("/org/t01", ["nest", "c10000"]),
    ("/org", ["c10000", "m200_10000", "nest"]),
    ("/pub", ["c1"]),
    ("/pub/k00", ["c1"]),
]


async def main() -> None:
    cap = int(sys.argv[1]) if len(sys.argv) > 1 else 100000
    conn = await connect()
    for directory, callers in CASES:
        parent = await conn.fetchval("SELECT entry_id FROM vfs_entries WHERE path = $1", directory)
        for caller in callers:
            children = await explain(conn, CHILDREN, caller, parent, directory)
            got_children = await conn.fetchrow(CHILDREN, caller, parent, directory)
            sources = await explain(conn, SOURCES, caller, parent, directory, cap)
            generic = await explain(conn, SOURCES, caller, parent, directory, cap, settings={"plan_cache_mode": "force_generic_plan"})
            got = await conn.fetchrow(SOURCES, caller, parent, directory, cap)
            print(
                f"{directory:14s} {caller:11s} children: {children['blocks']}b {children['ms']:.1f}ms shown={got_children[0]}/{got_children[1]}"
                f" | sources: {sources['blocks']}b temp={sources['temp']} {sources['ms']:.1f}ms rows={got[0]} confirmed={got[1]} overflow={got[2]}"
                f" | generic: {generic['blocks']}b same_plan={generic['nodes'] == sources['nodes']}"
            )
        print("   sources plan:", shape(sources["nodes"]))
    await conn.close()


if __name__ == "__main__":
    run(main)
