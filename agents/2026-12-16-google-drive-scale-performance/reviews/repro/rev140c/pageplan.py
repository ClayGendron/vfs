"""EXPLAIN (ANALYZE, BUFFERS) of the rebuild's keyset page at a middle key, before and after ANALYZE, on a given server."""
from __future__ import annotations

import asyncio
import sys

import asyncpg
from sqlalchemy.dialects import postgresql

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.lexical import PageKey, lexical_scan_page

SYSTEM = Authority.system()


async def main(port: str, n: int):
    admin = f"postgresql://vfs:vfs@127.0.0.1:{port}"
    db = f"rev140c_plan_{port}"
    c = await asyncpg.connect(f"{admin}/vfs")
    await c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    await c.execute(f"CREATE DATABASE {db}")
    await c.close()
    c = await asyncpg.connect(f"{admin}/{db}")
    await c.execute("CREATE EXTENSION IF NOT EXISTS vector")
    print("server", await c.fetchval("show server_version"))
    await c.close()
    st = DatabaseStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{port}/{db}")
    try:
        body = "\n".join(f"line {j} lorem ipsum dolor sit amet consectetur" for j in range(40))
        for i in range(0, n, 5000):
            es = [Entry(path=Path(f"/d{k % 97:02}/s{k % 13}/f{k:06}.txt"), content=body + f"\n{k}\n") for k in range(i, min(n, i + 5000))]
            assert (await st.write(entries=es, parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        tables, profile = st._host.tables, st._host.profile
        c = await asyncpg.connect(f"{admin}/{db}")
        mid = await c.fetchrow("select path, name_generation from vfs_entries where kind='file' order by path collate \"C\" offset $1 limit 1", n // 2)
        stmt = lexical_scan_page(tables, profile, PageKey(mid["path"], mid["name_generation"], None))
        sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
        for label in ("as left by the rebuild", "after ANALYZE"):
            if label == "after ANALYZE":
                await c.execute("ANALYZE")
            plan = await c.fetch("EXPLAIN (ANALYZE, BUFFERS) " + sql)
            lines = [r[0] for r in plan]
            keep = [l for l in lines if any(k in l for k in ("Scan", "Join", "Sort", "Loop", "Buffers", "Execution", "Limit"))]
            print("==", label)
            print("\n".join(keep[:16]))
        await c.close()
    finally:
        await st.close()
        c = await asyncpg.connect(f"{admin}/vfs")
        await c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        await c.close()


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
