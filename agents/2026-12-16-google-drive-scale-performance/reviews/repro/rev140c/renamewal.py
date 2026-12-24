"""Statements, blocks and WAL of renaming a directory of N files on PostgreSQL. usage: renamewal.py <n>"""
from __future__ import annotations
import asyncio, os, sys
import asyncpg
sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.protocol import ResolvedPair
SYSTEM = Authority.system()
PG = "postgresql://vfs:vfs@127.0.0.1:5432"

async def main(n):
    st, db = await store("pg", f"rw{n}")
    try:
        files = [Entry(path=Path(f"/team/proj/f{i:06}.txt"), content=f"gamma {i}\n") for i in range(n)]
        for i in range(0, n, 5000):
            assert (await st.write(entries=files[i:i+5000], parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        c = await asyncpg.connect(f"{PG}/{db}")
        await c.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
        await c.execute("SELECT pg_stat_statements_reset()")
        r = await st.move(operations=[ResolvedPair(Path("/team/proj"), Path("/team/archive"))], authority=SYSTEM)
        assert r.success, r.errors
        row = await c.fetchrow("SELECT sum(calls) n, sum(shared_blks_hit+shared_blks_read) b, sum(wal_bytes) w, sum(rows) r FROM pg_stat_statements s JOIN pg_database d ON d.oid=s.dbid WHERE d.datname=$1 AND query NOT LIKE '%pg_stat_statements%'", db)
        drift = await c.fetchval("select count(*) from vfs_lex_drift") if await c.fetchval("select to_regclass('vfs_lex_drift')") else None
        print("rename", n, "stmts", row["n"], "blocks", row["b"], "wal", row["w"], "rows", row["r"], "drift", drift)
        await c.close()
    finally:
        await st.close(); await drop("pg", db)
asyncio.run(main(int(sys.argv[1])))
