"""Question 3, Postgres: can one ordered read of a directory stop once it has met a budget of hidden children?

The probe of `q3c_listing_probe_then_branch.py` reads a directory's children a second time when few are hidden.
A running count of the hidden rows, in name order, with the count bounded in the enclosing query lets Postgres
15 and later stop the read at the bound (a run condition on a window function that only grows). The check is the
blocks read on a directory of 2,500 homes almost all hidden, and on one of 1,000 files all visible, in every
statistics world, and whether the plan shows the run condition over the children index.

The second statement reads the children in name order a chunk at a time, each chunk one bounded seek of the
children index from the last name read, and takes no further chunk once the running count has passed the budget.

usage: q3d_listing_read_that_stops.py [budget]
"""

from __future__ import annotations

import json
import sys

from pgx import connect, run
from q10_plan_robustness import WORLDS, measure

READ = """SELECT count(*), count(*) FILTER (WHERE shown), max(h) FROM (
    SELECT e.path, e.kind, (e.everyone_level >= 1 OR e.owner_id IS NOT DISTINCT FROM $1) AS shown,
        count(CASE WHEN NOT (e.everyone_level >= 1 OR e.owner_id IS NOT DISTINCT FROM $1) THEN 1 END) OVER (ORDER BY e.name) AS h
    FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL) kids
WHERE h <= $3 + 1"""
CHUNK = """(SELECT c.path, c.kind, c.name, c.shown, {base} + count(CASE WHEN NOT c.shown THEN 1 END) OVER (ORDER BY c.name) AS h, row_number() OVER (ORDER BY c.name) = $4 AS last
    FROM (SELECT e.path, e.kind, e.name, (e.everyone_level >= 1 OR e.owner_id IS NOT DISTINCT FROM $1) AS shown
        FROM vfs_entries e WHERE {lower} AND (e.parent_id, e.name) < ($2::uuid, chr(1114111)) AND e.deleted_at IS NULL ORDER BY e.parent_id, e.name LIMIT $4) c)"""
CHUNKED = f"""WITH RECURSIVE kids AS (
    SELECT * FROM {CHUNK.format(base="0", lower="e.parent_id = $2::uuid")} first
    UNION ALL
    SELECT c.* FROM kids k CROSS JOIN LATERAL {CHUNK.format(base="k.h", lower="(e.parent_id, e.name) > ($2::uuid, k.name)")} c WHERE k.last AND k.h <= $3
)
SELECT count(*), count(*) FILTER (WHERE shown), max(h) FROM kids"""
WHOLE = "SELECT count(*), count(*) FILTER (WHERE e.everyone_level >= 1 OR e.owner_id IS NOT DISTINCT FROM $1), 0 FROM vfs_entries e WHERE e.parent_id = $2::uuid AND e.deleted_at IS NULL"


async def main() -> None:
    budget = int(sys.argv[1]) if len(sys.argv) > 1 else 64
    conn = await connect()
    for directory, caller in (("/users", "c1"), ("/users", "u0012"), ("/pub/k00", "c1"), ("/org/t00/p000", "c1"), ("/users/u0005", "u0005")):
        parent = await conn.fetchval("SELECT entry_id FROM vfs_entries WHERE path = $1", directory)
        got = await conn.fetchrow(READ, caller, parent, budget)
        for size in (64, 256):
            chunked = await conn.fetchrow(CHUNKED, caller, parent, budget, size)
            cells = []
            for world in WORLDS:
                for mode in ("force_custom_plan", "force_generic_plan"):
                    blocks, _, nodes = await measure(conn, CHUNKED, (caller, parent, budget, size), world, mode)
                    cells.append(f"{world}/{mode[6:13]} {blocks}b {'Sort' in ' '.join(nodes) or 'Bitmap' in ' '.join(nodes)}")
            print(f"{directory} {caller}: chunks of {size}: rows read={chunked[0]} shown={chunked[1]} hidden met={chunked[2]} | " + " | ".join(cells), flush=True)
        raw = json.loads(await conn.fetchval("EXPLAIN (FORMAT JSON) " + READ, caller, parent, budget))[0]["Plan"]
        stops = "Run Condition" in json.dumps(raw)
        cells = []
        for world in WORLDS:
            for mode in ("force_custom_plan", "force_generic_plan"):
                blocks, _, nodes = await measure(conn, READ, (caller, parent, budget), world, mode)
                whole, _, _ = await measure(conn, WHOLE, (caller, parent), world, mode)
                cells.append(f"{world}/{mode[6:13]}: {blocks}b (whole read {whole}b) {[n for n in nodes if 'Scan' in n or 'Sort' in n]}")
        print(f"{directory} {caller}: rows read={got[0]} shown={got[1]} hidden met={got[2]} run condition={stops}\n   " + "\n   ".join(cells), flush=True)
    await conn.close()


if __name__ == "__main__":
    run(main)
