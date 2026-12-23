"""Question 3, Postgres: one statement for a directory's children under a partial view, roads folded in.

`kids` reads the directory's children once and marks the ones the caller may see by their own row. Only the
hidden directories need a road. Three sources settle them: the caller's grants inside the directory, read
through the closure and grouped by child; a walk of the caller's owned rows; a walk of the rows everyone may
list. Each walk jumps from one child to the next and takes at most as many steps as there are hidden
directories; a hidden directory past the point a walk stopped is probed alone. A walk's step takes the first live
row after its last position in the index that leads with the owner or the level, comparing the two columns as one
row value and ordering by both, so only that index fits; the step tests the row against the directory's end itself.
A row-value upper bound inside the read is not a stop for the index: a step that finds nothing then reads to the
end of the level, 507 blocks for five empty steps on the spike corpus.
"""

from __future__ import annotations

import sys

from pgx import connect, explain, run, shape
from rshape import PRINCIPALS

D = "rtrim($3, '/')"
CHILD = f"CASE WHEN strpos(substr({{p}}, length({D}) + 2), '/') > 0 THEN left({{p}}, length({D}) + strpos(substr({{p}}, length({D}) + 2), '/')) ELSE {{p}} END"
NEXT = f"CASE WHEN strpos(substr({{p}}, length({D}) + 2), '/') > 0 THEN left({{p}}, length({D}) + strpos(substr({{p}}, length({D}) + 2), '/')) || '0' ELSE {{p}} END"


def first_live(lead: str, value: str, lower: str) -> str:
    """The first live row at or after *lower* in the index that leads with *lead*, as (path, lead); the caller bounds it."""
    return (
        f"(SELECT s.path, s.lead FROM (SELECT o.path, o.{lead} AS lead, o.deleted_at FROM vfs_entries o WHERE {lower} "
        f"ORDER BY o.{lead}, o.path OFFSET 0) s WHERE s.deleted_at IS NULL LIMIT 1)"
    )


def step(lead: str, value: str, lower: str) -> str:
    """The path of the next live row of *value* inside the directory, or NULL once the index has left it."""
    return f"(SELECT CASE WHEN f.lead = {value} AND f.path < {D} || '0' THEN f.path END FROM {first_live(lead, value, lower)} f)"


def beneath(lead: str, value: str) -> str:
    """Whether a live row of *value* lies strictly beneath the child `kids.path`."""
    found = first_live(lead, value, f"(o.{lead}, o.path) > ({value}, kids.path || '/')")
    return f"EXISTS (SELECT 1 FROM {found} f WHERE f.lead = {value} AND f.path < kids.path || '0')"


def after(lead: str, value: str, last: str) -> str:
    return f"(o.{lead}, o.path) >= ({value}, {NEXT.format(p=last)}) AND (o.{lead}, o.path) > ({value}, {last})"


CHILD_OWN = CHILD.format(p="own.p")
CHILD_OPEN = CHILD.format(p="opened.p")
CHILD_G = CHILD.format(p="g.path_prefix")
STATEMENT = f"""WITH RECURSIVE kids AS MATERIALIZED (
    SELECT e.path, e.kind, (e.everyone_level >= 1 OR e.owner_id IS NOT DISTINCT FROM $1) AS shown
    FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL
), hidden AS MATERIALIZED (
    SELECT count(*) AS n FROM kids WHERE kind = 'directory' AND NOT shown
), granted AS MATERIALIZED (
    SELECT coalesce(jsonb_object_agg({CHILD_G}, g.path_prefix), '{{}}'::jsonb) AS j
    FROM hidden CROSS JOIN {PRINCIPALS} p CROSS JOIN LATERAL (SELECT g.path_prefix::text AS path_prefix FROM vfs_grants g
        WHERE g.principal_id = p.id AND g.path_prefix > {D} || '/' AND g.path_prefix < {D} || '0' OFFSET 0) g
    WHERE hidden.n > 0
), own(p, n) AS (
    SELECT {step("owner_id", "$1", f"(o.owner_id, o.path) > ($1, {D} || '/')")}, 1 FROM hidden WHERE hidden.n > 0
    UNION ALL
    SELECT {step("owner_id", "$1", after("owner_id", "$1", "own.p"))}, own.n + 1 FROM own, hidden WHERE own.p IS NOT NULL AND own.n <= hidden.n
), opened(lvl, p, n) AS (
    SELECT l.lvl, {step("everyone_level", "l.lvl", f"(o.everyone_level, o.path) > (l.lvl, {D} || '/')")}, 1 FROM generate_series(1, 5) l(lvl), hidden WHERE hidden.n > 0
    UNION ALL
    SELECT opened.lvl, {step("everyone_level", "opened.lvl", after("everyone_level", "opened.lvl", "opened.p"))}, opened.n + 1
    FROM opened, hidden WHERE opened.p IS NOT NULL AND opened.n <= hidden.n
), walked AS MATERIALIZED (
    SELECT coalesce(jsonb_object_agg(child, 1), '{{}}'::jsonb) AS j FROM (
        SELECT {CHILD_OWN} AS child FROM own WHERE own.p IS NOT NULL
        UNION ALL SELECT {CHILD_OPEN} FROM opened WHERE opened.p IS NOT NULL) w
), reach AS MATERIALIZED (
    SELECT (SELECT max(own.p) FROM own, hidden WHERE own.n > hidden.n) AS own_stop,
        (SELECT min(stop) FROM (SELECT max(opened.p) AS stop FROM opened, hidden WHERE opened.n > hidden.n GROUP BY opened.lvl) s) AS open_stop
)
SELECT count(*) FILTER (WHERE shown), count(*) FILTER (WHERE NOT shown AND road = 1), count(*) FILTER (WHERE NOT shown AND road = 0), count(*)
FROM (
    SELECT kids.path, kids.shown, CASE
        WHEN kids.shown OR kids.kind <> 'directory' THEN NULL
        WHEN walked.j ? kids.path THEN 1
        WHEN reach.own_stop IS NOT NULL AND kids.path > reach.own_stop AND {beneath("owner_id", "$1")} THEN 1
        WHEN reach.open_stop IS NOT NULL AND kids.path > reach.open_stop AND EXISTS (SELECT 1 FROM generate_series(1, 5) l(lvl) WHERE {beneath("everyone_level", "l.lvl")}) THEN 1
        WHEN granted.j ? kids.path THEN CASE WHEN EXISTS (SELECT 1 FROM vfs_entries x WHERE x.path = granted.j ->> kids.path AND x.deleted_at IS NULL) THEN 1 ELSE 0 END
        END AS road
    FROM kids CROSS JOIN reach CROSS JOIN walked CROSS JOIN granted) rows
WHERE shown OR road IS NOT NULL"""

CASES = [
    ("/users", ["u0010", "u0011", "u0012", "c1", "m200_10000"]),
    ("/users/u0005", ["u0005", "u0012"]),
    ("/org/t00/p000", ["c1", "c10000", "m200_10000", "nest"]),
    ("/org", ["c10000", "m200_10000", "nest", "u0012"]),
    ("/", ["c1", "u0012"]),
    ("/pub", ["c1"]),
    ("/pub/k00", ["c1"]),
]


async def main() -> None:
    names = sys.argv[1:]
    conn = await connect()
    for directory, callers in CASES:
        parent = await conn.fetchval("SELECT entry_id FROM vfs_entries WHERE path = $1", directory)
        for caller in callers:
            if names and caller not in names:
                continue
            found = await explain(conn, STATEMENT, caller, parent, directory)
            generic = await explain(conn, STATEMENT, caller, parent, directory, settings={"plan_cache_mode": "force_generic_plan"})
            got = await conn.fetchrow(STATEMENT, caller, parent, directory)
            print(
                f"{directory:14s} {caller:11s} {found['blocks']}b temp={found['temp']} {found['ms']:.1f}ms shown={got[0]} road={got[1]} unconfirmed={got[2]} returned={got[3]}"
                f" | generic: {generic['blocks']}b same_plan={generic['nodes'] == found['nodes']}"
            )
    print("plan:", shape(found["nodes"]))
    await conn.close()


if __name__ == "__main__":
    run(main)
