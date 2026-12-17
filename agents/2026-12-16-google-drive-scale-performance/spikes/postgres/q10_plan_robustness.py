"""Question 10, Postgres: does each candidate statement keep its plan whatever the planner believes?

Each statement runs with fresh statistics, with none (every `vfs_` table as if never analysed), and with
statistics that say every table holds ten rows in one page; under a custom plan and under a generic plan.
The catalogue edits happen inside a transaction that is rolled back. A row prints the blocks and whether the
plan's node list equals the fresh, custom one.
"""

from __future__ import annotations

import json
import sys

from pgx import _walk, connect, run
from q1d_filter_multirange import MINE_SCOPED
from q1c_filter_vs_base import LEVELS, page_sql
from q2_enumerate import CANDIDATE
from q3b_listing_one_statement import STATEMENT as LISTING

# The everyone leg as one keyed read per level behind a fence, in place of one range condition on the level.
EVERYONE_LEG = "SELECT e.entry_id FROM vfs_entries e WHERE e.everyone_level >= 2"
EVERYONE_FENCED = """SELECT e.entry_id FROM unnest(ARRAY[2, 3, 4, 5]) l(v) CROSS JOIN LATERAL (
        SELECT e.entry_id FROM vfs_entries e WHERE e.everyone_level = l.v OFFSET 0) e"""
FENCED = CANDIDATE.replace(EVERYONE_LEG, EVERYONE_FENCED)

FORGET = [
    "DELETE FROM pg_statistic WHERE starelid IN (SELECT oid FROM pg_class WHERE relname LIKE 'vfs\\_%')",
    "UPDATE pg_class SET reltuples = -1, relpages = 0, relallvisible = 0 WHERE relname LIKE 'vfs\\_%' AND relkind = 'r'",
]
TINY = [
    "DELETE FROM pg_statistic WHERE starelid IN (SELECT oid FROM pg_class WHERE relname LIKE 'vfs\\_%')",
    "UPDATE pg_class SET reltuples = 10, relpages = 1, relallvisible = 0 WHERE relname LIKE 'vfs\\_%' AND relkind IN ('r', 'i')",
]
ONLY = sys.argv[1:] or ["filter", "enumerate", "fenced", "listing"]
WORLDS = {"fresh": [], "none": FORGET, "tiny": TINY}


async def measure(conn, sql: str, args: tuple, world: str, mode: str) -> tuple[int, int, list[str]]:
    tx = conn.transaction()
    await tx.start()
    try:
        for edit in WORLDS[world]:
            await conn.execute(edit)
        await conn.execute(f"SET LOCAL plan_cache_mode = {mode}")
        await conn.execute("SET LOCAL statement_timeout = '20s'")
        try:
            raw = await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *args)
        except Exception as exc:  # the timeout is the finding: show the plan the planner chose
            await tx.rollback()
            tx = conn.transaction()
            await tx.start()
            for edit in WORLDS[world]:
                await conn.execute(edit)
            await conn.execute(f"SET LOCAL plan_cache_mode = {mode}")
            raw = await conn.fetchval("EXPLAIN (FORMAT JSON) " + sql, *args)
            plan = json.loads(raw)[0]["Plan"]
            nodes = []
            _walk(plan, nodes)
            return -1, -1, nodes
    finally:
        await tx.rollback()
    plan = json.loads(raw)[0]["Plan"]
    nodes: list[str] = []
    _walk(plan, nodes)
    return plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0), plan.get("Temp Written Blocks", 0), nodes


async def main() -> None:
    conn = await connect()
    users = await conn.fetchval("SELECT entry_id FROM vfs_entries WHERE path = '/users'")
    p000 = await conn.fetchval("SELECT entry_id FROM vfs_entries WHERE path = '/org/t00/p000'")
    cases = []
    for caller in ("c1", "c10000", "m200_10000"):
        if "filter" in ONLY:
            cases.append((f"filter 20k {caller}", page_sql("20k", f"{MINE_SCOPED} @> e.path::text"), (caller, LEVELS, "/org/t00")))
        cases.append((f"enumerate {caller}", CANDIDATE, (caller, LEVELS)))
        cases.append((f"fenced {caller}", FENCED, (caller, LEVELS)))
        cases.append((f"listing /org/t00/p000 {caller}", LISTING, (caller, p000, "/org/t00/p000")))
    for caller in ("u0012", "c1"):
        cases.append((f"listing /users {caller}", LISTING, (caller, users, "/users")))
    for name, sql, args in cases:
        if name.split()[0] not in ONLY:
            continue
        reference = None
        cells = []
        for world in WORLDS:
            for mode in ("force_custom_plan", "force_generic_plan"):
                blocks, temp, nodes = await measure(conn, sql, args, world, mode)
                if reference is None:
                    reference = nodes
                same = "same" if nodes == reference else "DIFFERENT"
                cells.append(f"{world}/{mode[6:13]}: {blocks}b t{temp} {same}")
                if nodes != reference:
                    cells.append("   " + " > ".join(n for n in nodes if n not in reference or nodes.count(n) != reference.count(n))[:400])
        print(name, "|", " | ".join(cells), flush=True)
    await conn.close()


if __name__ == "__main__":
    run(main)
