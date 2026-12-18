"""The system actor's generic plan: blocks per call on one connection, in call order, from pg_stat_statements.

Usage: generic.py <sequence name>   run from a checkout; Postgres 16, db rv139c_perf.
"""

import asyncio
import sys

import asyncpg

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

SEQS = {
    "hub8": [("hub", "outbound")] * 8,
    "leaf6_hub": [("leaf", "outbound")] * 6 + [("hub", "outbound")] * 2,
    "n10_6_hub": [("n10", "neighborhood")] * 6 + [("hub", "neighborhood")] * 2,
}


async def main(seq, who):
    auth = Authority.system() if who == "system" else Authority.of(Principal(who))
    st = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv139c_perf", schema="s")
    admin = await asyncpg.connect("postgresql://vfs:vfs@127.0.0.1:15416/rv139c_perf")
    dbid = await admin.fetchval("SELECT oid FROM pg_database WHERE datname = 'rv139c_perf'")
    out = []
    try:
        for seed, method in SEQS[seq]:
            await admin.execute("SELECT pg_stat_statements_reset(0, $1, 0)", dbid)
            r = await st.traverse(method=method, path=Path(f"/p/{seed}.md"), depth=1, limit=128, authority=auth)
            assert r.success
            await asyncio.sleep(0.05)
            b = await admin.fetchval(
                "SELECT coalesce(sum(shared_blks_hit+shared_blks_read),0) FROM pg_stat_statements WHERE dbid=$1 AND query NOT LIKE '%pg_stat_statements%'", dbid)
            out.append(f"{seed}:{b}")
        print(seq, who, " ".join(out), flush=True)
    finally:
        await admin.close()
        await st.close()


asyncio.run(main(sys.argv[1], sys.argv[2]))
