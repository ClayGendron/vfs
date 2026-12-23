"""Blocks per statement of one traversal, from pg_stat_statements. Usage: probe.py <db> <method> <path> <depth> <limit> <who>"""

import asyncio
import sys

import asyncpg

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage


async def main(db, method, path, depth, limit, who):
    auth = Authority.system() if who == "system" else Authority.of(Principal(who))
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}")
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:15416/{db}")
    dbid = await admin.fetchval("SELECT oid FROM pg_database WHERE datname = $1", db)
    try:
        for attempt in range(2):
            await admin.execute("SELECT pg_stat_statements_reset(0::oid, $1::oid, 0::bigint)", dbid)
            r = await st.traverse(method=method, path=Path(path), depth=int(depth), limit=int(limit), authority=auth)
            assert r.success, r
            await asyncio.sleep(0.1)
            rows = await admin.fetch(
                "SELECT query, calls, rows, shared_blks_hit+shared_blks_read AS b FROM pg_stat_statements "
                "WHERE dbid=$1 AND query NOT LIKE '%pg_stat_statements%' ORDER BY b DESC", dbid)
            print(f"-- attempt {attempt}: total {sum(x['b'] for x in rows)} blocks, {len(rows)} statements, nodes {len(r.nodes)} edges {len(r.edges)}")
            if attempt == 1:
                for x in rows:
                    print(x["b"], x["calls"], x["rows"], " ".join(x["query"].split())[:900])
    finally:
        await admin.close()
        await st.close()


asyncio.run(main(*sys.argv[1:]))
