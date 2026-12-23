"""EXPLAIN (ANALYZE, BUFFERS) the visible-CTE and vector statements one search issues.

usage: explain.py URL CALLER QUERY [match1,match2]
"""
import asyncio, sys, re
import asyncpg
from sqlalchemy import event
from vfs.storage.backends.database import DatabaseStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.authority import Authority, Principal

URL, CALLER, QUERY = sys.argv[1], sys.argv[2], sys.argv[3]
MATCH = (sys.argv[4] if len(sys.argv) > 4 else "WITH visible,<=>").split(",")
WHO = {"system": Authority.system(), "anon": Authority.anonymous()}.get(CALLER) or Authority.of(Principal(CALLER))


async def main() -> None:
    st = DatabaseStorage(url=URL, embedder=HashEmbeddingProvider(64))
    rec = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute",
                 lambda _c, _cur, s, p, _x, _m: rec.append((s, p)))
    r = await st.search(query=QUERY, limit=10, authority=WHO)
    print("search ok", r.success, len(r.rows), r.errors[:2])
    await st.close()
    dsn = URL.replace("postgresql+asyncpg", "postgresql")
    conn = await asyncpg.connect(dsn)
    await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    pre = [s for s, p in rec if "set_config" in s or s.startswith("SET LOCAL")]
    pre_p = [p for s, p in rec if "set_config" in s or s.startswith("SET LOCAL")]
    for s, p in rec:
        if not any(m in s for m in MATCH):
            continue
        s2 = re.sub(r"<=> \$(\d+)", r"<=> $\1::text::vector", s)
        params = [("[" + ",".join(map(str, x)) + "]") if isinstance(x, list) and x and isinstance(x[0], float) else x for x in p]
        params = [x if not (isinstance(x, str) and x.startswith("[") and "<=>" in s and False) else x for x in params]
        async with conn.transaction():
            for ps, pp in zip(pre, pre_p):
                await conn.execute(ps, *pp)
            plan = await conn.fetch("EXPLAIN (ANALYZE, BUFFERS) " + s2, *params)
        print("=" * 100)
        print(s[:300].replace("\n", " "))
        print("params:", len(p), "bytes~", sum(len(str(x)) for x in p))
        for row in plan:
            print(row[0])
    await conn.close()


asyncio.run(main())
