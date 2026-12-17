"""Question 3, Postgres: a listing that reads the directory when few children are hidden and the caller's sources when many are.

The statement of `q3b_listing_one_statement.py` reads every child, so a directory of 2,500 homes costs 2,343
blocks to return 51 rows. Here a probe first counts the children the caller cannot see by their own row and
stops at one more than a budget. At or under the budget the directory is read as before, and the read is at
most the returned rows plus the budget. Over it nothing is read by parent: the children come from the caller's
grants inside the directory, a walk of its owned rows and a walk of the rows everyone may list, and each is
fetched by its path. Both arms sit in one statement; the probe's count gates them, so the planner picks neither.

usage: q3c_listing_probe_then_branch.py [budget] [worlds]
"""

from __future__ import annotations

import sys

from pgx import connect, explain, run
from q10_plan_robustness import measure
from q3b_listing_one_statement import CASES, CHILD, CHILD_G, STATEMENT, D, after, step
from rshape import PRINCIPALS

HIDDEN = "NOT (e.everyone_level >= 1 OR e.owner_id IS NOT DISTINCT FROM $1)"
SOURCES = f"""probe AS MATERIALIZED (
    SELECT count(*) > $4 AS sparse FROM (SELECT 1 FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL AND {HIDDEN} LIMIT $4 + 1) s
), s_granted AS MATERIALIZED (
    SELECT {CHILD_G} AS child, min(g.path_prefix) AS sample
    FROM probe CROSS JOIN {PRINCIPALS} p CROSS JOIN LATERAL (SELECT g.path_prefix::text AS path_prefix FROM vfs_grants g
        WHERE g.principal_id = p.id AND g.path_prefix > {D} || '/' AND g.path_prefix < {D} || '0' OFFSET 0) g
    WHERE probe.sparse GROUP BY 1
), s_own(p) AS (
    SELECT {step("owner_id", "$1", f"(o.owner_id, o.path) > ($1, {D} || '/')")} FROM probe WHERE probe.sparse
    UNION ALL
    SELECT {step("owner_id", "$1", after("owner_id", "$1", "s_own.p"))} FROM s_own WHERE s_own.p IS NOT NULL
), s_open(lvl, p) AS (
    SELECT l.lvl, {step("everyone_level", "l.lvl", f"(o.everyone_level, o.path) > (l.lvl, {D} || '/')")} FROM generate_series(1, 5) l(lvl), probe WHERE probe.sparse
    UNION ALL
    SELECT s_open.lvl, {step("everyone_level", "s_open.lvl", after("everyone_level", "s_open.lvl", "s_open.p"))} FROM s_open WHERE s_open.p IS NOT NULL
), s_found AS MATERIALIZED (
    SELECT child, bool_or(walked) AS walked, min(sample) AS sample FROM (
        SELECT child, false AS walked, sample FROM s_granted
        UNION ALL SELECT {CHILD.format(p="s_own.p")}, true, NULL FROM s_own WHERE s_own.p IS NOT NULL
        UNION ALL SELECT {CHILD.format(p="s_open.p")}, true, NULL FROM s_open WHERE s_open.p IS NOT NULL) f GROUP BY child
)"""
# The scan arm is the earlier statement with its read of the children gated on the probe.
SCAN = STATEMENT.replace("WITH RECURSIVE kids AS MATERIALIZED (", "kids AS MATERIALIZED (").replace(
    "FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL\n), hidden",
    "FROM probe CROSS JOIN LATERAL (SELECT e.path, e.kind, e.everyone_level, e.owner_id FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL OFFSET 0) e WHERE NOT probe.sparse\n), hidden",
)
SCAN_CTES, SCAN_SELECT = SCAN.split("\nSELECT count(*) FILTER", 1)
BRANCHED = f"""WITH RECURSIVE {SOURCES}, {SCAN_CTES}
SELECT sum(a), sum(b), sum(c), sum(d), (SELECT sparse FROM probe) FROM (
    SELECT count(*) FILTER{SCAN_SELECT.replace("count(*)\nFROM (", "count(*), false AS sparse\nFROM (").replace("SELECT count(*) FILTER (WHERE shown), count(*) FILTER (WHERE NOT shown AND road = 1), count(*) FILTER (WHERE NOT shown AND road = 0), count(*)", "")}
    UNION ALL
    SELECT count(*) FILTER (WHERE NOT hid), count(*) FILTER (WHERE hid AND confirmed), count(*) FILTER (WHERE hid AND NOT confirmed), count(*), true FROM (
        SELECT e.path, {HIDDEN} AS hid, (f.walked OR f.sample = e.path OR EXISTS (SELECT 1 FROM vfs_entries x WHERE x.path = f.sample AND x.deleted_at IS NULL)) AS confirmed
        FROM s_found f CROSS JOIN LATERAL (SELECT e.path, e.kind, e.everyone_level, e.owner_id FROM vfs_entries e WHERE e.path = f.child AND e.deleted_at IS NULL OFFSET 0) e) r
) u(a, b, c, d, sparse)"""


async def main() -> None:
    budget = int(sys.argv[1]) if len(sys.argv) > 1 else 64
    worlds = sys.argv[2:] or ["fresh"]
    conn = await connect()
    for directory, callers in CASES:
        parent = await conn.fetchval("SELECT entry_id FROM vfs_entries WHERE path = $1", directory)
        for caller in callers:
            args = (caller, parent, directory, budget)
            old = await conn.fetchrow(STATEMENT, caller, parent, directory)
            got = await conn.fetchrow(BRANCHED, *args)
            found = await explain(conn, BRANCHED, *args)
            cells = []
            for world in worlds:
                for mode in ("force_custom_plan", "force_generic_plan"):
                    blocks, temp, nodes = await measure(conn, BRANCHED, args, world, mode)
                    cells.append(f"{world}/{mode[6:13]}: {blocks}b t{temp} {'same' if nodes == found['nodes'] else 'DIFFERENT'}")
            agree = old[0] + old[1] + old[2] == got[0] + got[1] + got[2]
            print(f"{directory:14s} {caller:11s} sparse={got[4]} visible={got[0]} road={got[1]} unconfirmed={got[2]} {found['ms']:.1f}ms agree={agree} | " + " | ".join(cells), flush=True)
    await conn.close()


if __name__ == "__main__":
    run(main)
