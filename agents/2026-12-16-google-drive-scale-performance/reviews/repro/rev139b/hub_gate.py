"""Isolate the hub gate lines: run the benchmark's hub neighbourhood (d2, l10 and l128) on one snapshot clone with the
head's code, once under the head's adjacency indexes and once under the base's, explaining every statement.

Usage: hub_gate.py <db> <A|C>
"""

import asyncio
import re
import sys

import asyncpg
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

VARIANTS = {
    "A": ("(source_id, edge_type)", "(target_id, edge_type)", ""),
    "C": ("(source_id, edge_type, target_id)", "(target_id, edge_type, source_id)", " INCLUDE (weight, distance)"),
}


async def main(db, variant):
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:15416/{db}")
    fwd, rev, inc = VARIANTS[variant]
    await admin.execute("DROP INDEX ix_vfs_edges_fwd; DROP INDEX ix_vfs_edges_rev")
    await admin.execute(f"CREATE INDEX ix_vfs_edges_fwd ON vfs_edges {fwd}{inc}")
    await admin.execute(f"CREATE INDEX ix_vfs_edges_rev ON vfs_edges {rev}{inc}")
    await admin.execute("VACUUM ANALYZE vfs_edges")
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}")
    stmts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append((s, p)))
    who = Authority.of(Principal("shapes-reader"))
    for limit in (10, 128):
        await st.traverse(method="neighborhood", path=Path("/shapes/graph/hub.md"), depth=2, limit=limit, authority=who)
        stmts.clear()
        r = await st.traverse(method="neighborhood", path=Path("/shapes/graph/hub.md"), depth=2, limit=limit, authority=who)
        total = 0
        for i, (q, params) in enumerate(stmts):
            if not q.lstrip().upper().startswith(("SELECT", "WITH")) or "set_config" in q:
                continue
            async with admin.transaction():
                await admin.execute("SET LOCAL jit = off")
                await admin.execute("SET LOCAL plan_cache_mode = force_custom_plan")
                plan = [row[0] for row in await admin.fetch("EXPLAIN (ANALYZE, BUFFERS) " + q, *params)]
            top = next((line for line in plan if "Buffers:" in line), "")
            b = sum(int(x) for x in re.findall(r"(?:hit|read)=(\d+)", top.split("temp")[0]))
            total += b
            scans = sorted({m.group(0) for line in plan for m in [re.search(r"(Index Only Scan|Index Scan|Bitmap Index Scan|Seq Scan) (using \w+ )?on \w+", line)] if m})
            print(variant, limit, i, b, scans, flush=True)
        print(variant, "limit", limit, "nodes", len(r.nodes), "statements", len(stmts), "explained blocks", total, flush=True)
    await st.close()
    await admin.close()


asyncio.run(main(sys.argv[1], sys.argv[2]))
