"""Question 2, Postgres: the visible set joined to the lexical documents, the caller's grants driving the read.

The base's derived table is built by the shipped `visible_entries` from the resolved rights, literal binds.
The candidate reads the caller's grants once into a multirange; its ranges are disjoint, so the legs
(everyone, owner, exact paths, subtrees) merge by UNION ALL with no sort or hash over the result.
"""

from __future__ import annotations

import sys

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from pgx import connect, explain, run, shape
from rshape import LEVELS, MINE, PRINCIPALS
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import POSTGRESQL
from vfs.storage.backends.database.ranges import visible_entries
from vfs.storage.grants import GrantRow, resolve

CANDIDATE = f"""WITH mine AS MATERIALIZED (SELECT {MINE} AS r)
SELECT count(*), sum(d.dl) FROM vfs_lex_docs d JOIN (
    SELECT e.entry_id FROM vfs_entries e WHERE e.everyone_level >= 2
    UNION ALL
    SELECT e.entry_id FROM vfs_entries e WHERE e.owner_id = $1 AND e.everyone_level < 2
    UNION ALL
    SELECT e.entry_id FROM mine CROSS JOIN LATERAL unnest(mine.r) u(r) CROSS JOIN LATERAL (
        SELECT e.entry_id, e.everyone_level, e.owner_id FROM vfs_entries e WHERE e.path >= lower(u.r) AND e.path < upper(u.r) OFFSET 0) e
        WHERE NOT upper_inc(u.r) AND e.everyone_level < 2 AND e.owner_id IS DISTINCT FROM $1
    UNION ALL
    SELECT e.entry_id FROM mine CROSS JOIN LATERAL unnest(mine.r) u(r) CROSS JOIN LATERAL (
        SELECT e.entry_id, e.everyone_level, e.owner_id FROM vfs_entries e WHERE e.path = lower(u.r) OFFSET 0) e
        WHERE upper_inc(u.r) AND e.everyone_level < 2 AND e.owner_id IS DISTINCT FROM $1
) visible ON visible.entry_id = d.entry_id WHERE d.epoch = 1"""


async def base_sql(conn, caller: str) -> tuple[str, int]:
    ids = [caller] + [r["ancestor_id"] for r in await conn.fetch("SELECT ancestor_id FROM vfs_principal_closure WHERE member_id = $1", caller)]
    rows = await conn.fetch("SELECT principal_id, path_prefix, level FROM vfs_grants WHERE principal_id = ANY($1::text[])", ids)
    rights = resolve({caller: frozenset(ids[1:])}, [GrantRow(r["principal_id"], r["path_prefix"], r["level"]) for r in rows], "read")
    tables = build_vfs_tables()
    visible = visible_entries(tables.entry, rights.ranges(), rights.need, POSTGRESQL)
    docs = tables.lex_docs
    stmt = select(func.count(), func.sum(docs.c.dl)).select_from(docs.join(visible, visible.c.entry_id == docs.c.entry_id)).where(docs.c.epoch == 1)
    compiled = stmt.compile(dialect=postgresql.dialect())
    sent = sum(len(str(v)) for value in compiled.params.values() for v in (value if isinstance(value, list) else [value]))
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})), sent


async def main() -> None:
    callers = sys.argv[1:] or ["c1", "c10", "c100", "c1000", "c10000", "m5_10", "m30_1000", "m200_10", "m200_10000", "nest", "u0012"]
    conn = await connect()
    for caller in callers:
        sql, sent = await base_sql(conn, caller)
        base = await explain(conn, sql)
        base_row = await conn.fetchrow(sql)
        cand = await explain(conn, CANDIDATE, caller, LEVELS)
        generic = await explain(conn, CANDIDATE, caller, LEVELS, settings={"plan_cache_mode": "force_generic_plan"})
        row = await conn.fetchrow(CANDIDATE, caller, LEVELS)
        print(
            f"{caller:11s} base: {base['blocks']}b temp={base['temp']} {base['ms']:.1f}ms binds={sent}B n={base_row[0]}"
            f" | candidate: {cand['blocks']}b temp={cand['temp']} {cand['ms']:.1f}ms n={row[0]} same={tuple(row) == tuple(base_row)}"
            f" | generic: {generic['blocks']}b same_plan={generic['nodes'] == cand['nodes']}"
        )
        if caller in (callers[0], "c10000"):
            print("   base plan:", shape(base["nodes"]))
            print("   cand plan:", shape(cand["nodes"]))
    await conn.close()


if __name__ == "__main__":
    run(main)
