"""Does the road leg read every directory of the corpus? Build <ndirs> directories, run a one-hop call by a named
caller, EXPLAIN the statement, report blocks of the statement and of the walk.

Usage: road_dirs.py <db> <ndirs>
"""

import asyncio
import sys

import asyncpg
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main(db, ndirs):
    url = f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}"
    st = PostgresStorage(url=url, schema="s")
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:15416/{db}")
    try:
        files = [f"/q/d{i:06d}/f.md" for i in range(ndirs)]
        for s in range(0, ndirs, 10_000):
            assert (await st.write(entries=[Entry(path=Path(p), content="x") for p in files[s:s + 10_000]], parents=True, authority=SYSTEM)).success
        assert (await st.write(entries=[Entry(path=Path("/a/seed.md"), content="s"), Entry(path=Path("/a/n.md"), content="n")], parents=True, authority=SYSTEM)).success
        assert (await st.mkedge(edges=[Edge(source=Path("/a/seed.md"), target=Path("/a/n.md"), edge_type="refs")], authority=SYSTEM)).success
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        for p in ("/a/seed.md", "/a/n.md", *files[:5]):
            assert (await st.grant(path=Path(p), principal="g", level="read", authority=SYSTEM)).success
        await admin.execute("VACUUM ANALYZE")
        stmts = []
        event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append((s, p)))
        g = Authority.of(Principal("g"))
        dbid = await admin.fetchval("SELECT oid FROM pg_database WHERE datname=$1", db)
        orig = tm._can_use_recursive_cte
        for mode in ("stmt", "walk"):
            tm._can_use_recursive_cte = orig if mode == "stmt" else (lambda *a: False)
            await st.traverse(method="outbound", path=Path("/a/seed.md"), authority=g)
            await admin.execute("SELECT pg_stat_statements_reset(0, $1, 0)", dbid)
            stmts.clear()
            r = await st.traverse(method="outbound", path=Path("/a/seed.md"), authority=g)
            b = await admin.fetchval("SELECT sum(shared_blks_hit+shared_blks_read) FROM pg_stat_statements WHERE dbid=$1 AND query NOT LIKE '%pg_stat_statements%'", dbid)
            print(ndirs, mode, "nodes", len(r.nodes), "statements", len(stmts), "blocks", b, flush=True)
            if mode == "stmt":
                q, params = next((q, p) for q, p in stmts if "RECURSIVE" in q)
                async with admin.transaction():
                    await admin.execute("SET LOCAL search_path = s, public")
                    await admin.execute("SELECT set_config('jit', 'off', true), set_config('plan_cache_mode', 'force_custom_plan', true)")
                    plan = await admin.fetch("EXPLAIN (ANALYZE, BUFFERS) " + q, *params)
                for row in plan:
                    if "ix_vfs_entries_kind" in row[0] or "Hash Anti Join" in row[0] or row[0].startswith("  Buffers") or "Append" in row[0][:12]:
                        print("   ", row[0])
        tm._can_use_recursive_cte = orig
    finally:
        await admin.close()
        await st.close()


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
