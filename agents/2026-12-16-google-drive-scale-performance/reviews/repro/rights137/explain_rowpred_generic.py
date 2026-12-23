"""EXPLAIN (ANALYZE, BUFFERS) the visible-set statement PR 137 fences with MATERIALIZED, fenced vs unfenced.

Schema rq in rv_rights137 holds 800k entries. A caller holds 800 file grants + 200 directory grants.
Usage: explain_fence.py <consumer>   consumer: count | join_limit | point
"""

from __future__ import annotations

import asyncio
import dataclasses
import random
import sys

from sqlalchemy import func, select, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.expression import ClauseElement, Executable

from vfs.storage.backends.database.ranges import row_visible
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.grants import LEVEL_RANK, GrantRow, resolve_rungs

PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_rights137"


class Explain(Executable, ClauseElement):
    inherit_cache = False

    def __init__(self, stmt):
        self.stmt = stmt


@compiles(Explain, "postgresql")
def _explain(element, compiler, **kw):
    return "EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) " + compiler.process(element.stmt, **kw)


async def main(consumer: str) -> None:
    s = PostgresStorage(url=PG, schema="rq")
    try:
        tables, profile = s._host.tables, s._host.profile
        entry = tables.entry
        async with s._host.session_factory() as session:
            files = list((await session.execute(text("SELECT path FROM rq.vfs_entries WHERE kind='file' AND path > '/team050/' AND path < '/team0500' ORDER BY random() LIMIT 800"))).scalars())
            dirs = list((await session.execute(text("SELECT path FROM rq.vfs_entries WHERE kind='directory' ORDER BY random() LIMIT 200"))).scalars())
            rows = [GrantRow("ann", p, "read") for p in files + dirs]
            rights = resolve_rungs({"ann": frozenset()}, rows, owner_floor=True)["read"]
            need = LEVEL_RANK["read"]
            for label, prof in (("ROW_PREDICATE", profile),):
                vis = row_visible(entry, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), need, prof)[0]
                stmt = select(func.count()).select_from(entry).where(entry.c.path > "/team050/", entry.c.path < "/team0500", vis)
                await session.execute(text("SET plan_cache_mode = force_generic_plan"))
                plan = [r[0] for r in await session.execute(Explain(stmt))]
                print(f"===== {label} consumer={consumer}")
                keep = [l for l in plan if any(k in l for k in ("CTE", "Execution", "Buffers", "Scan", "rows=", "Planning", "Hash", "Append", "Limit"))]
                print("\n".join(keep[:80]))
            await session.rollback()
    finally:
        await s.close()


random.seed(3)
asyncio.run(main(sys.argv[1]))
