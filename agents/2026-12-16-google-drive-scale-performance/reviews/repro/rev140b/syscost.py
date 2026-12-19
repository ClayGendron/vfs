"""Per-statement blocks of a system lexical search on a clone of the benchmark snapshot (pg_stat_statements)."""
from __future__ import annotations

import asyncio
import sys

import asyncpg

from vfs.authority import Authority
from vfs.storage.backends.database import DatabaseStorage

ADMIN = "postgresql://vfs:vfs@127.0.0.1:5432"


async def main(template: str, db: str):
    c = await asyncpg.connect(f"{ADMIN}/vfs")
    await c.execute(f"DROP DATABASE IF EXISTS {db}")
    await c.execute(f"CREATE DATABASE {db} TEMPLATE {template}")
    await c.close()
    st = DatabaseStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:5432/{db}")
    try:
        for _ in range(2):
            r = await st.search(query="memory allocation lock mutex page", limit=10, authority=Authority.system())
        from sqlalchemy import event
        caught = []
        def grab(conn, cur, stmt, params, ctx, em):
            if stmt.lstrip().startswith("SELECT vfs_lex_docs.chunk_id"):
                caught.append((stmt, params))
        event.listen(st._host.engine.sync_engine, "before_cursor_execute", grab)
        a = await asyncpg.connect(f"{ADMIN}/vfs")
        await a.execute("SELECT pg_stat_statements_reset()")
        r = await st.search(query="memory allocation lock mutex page", limit=10, authority=Authority.system())
        print(len(r.rows), [e.message[:60] for e in r.errors])
        oid = await a.fetchval("select oid from pg_database where datname=$1", db)
        rows = await a.fetch("select calls, rows, shared_blks_hit+shared_blks_read b, left(regexp_replace(query,'\\s+',' ','g'),150) q from pg_stat_statements where dbid=$1 order by b desc", oid)
        print("total blocks", sum(x['b'] for x in rows))
        for x in rows[:8]:
            print(x['calls'], x['rows'], x['b'], x['q'])
        await a.close()
        stmt, params = caught[-1]
        raw = await st._host.engine.raw_connection()
        try:
            drv = raw.driver_connection
            q = stmt
            import re
            n = 0
            def sub(m):
                nonlocal n
                n += 1
                return f"${n}"
            pass
            plan = await drv.fetch("EXPLAIN (ANALYZE, BUFFERS) " + q, *params)
            print("\n".join(r[0] for r in plan))
        finally:
            raw.close()
    finally:
        await st.close()
        c = await asyncpg.connect(f"{ADMIN}/vfs")
        await c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        await c.close()


asyncio.run(main(sys.argv[1], sys.argv[2]))
