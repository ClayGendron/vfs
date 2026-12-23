import asyncio
from sqlalchemy import event
from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
async def main():
    st = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv139c_perf", schema="s")
    stmts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append((s, p)))
    for who in ("g250", "g10k"):
        stmts.clear()
        await st.traverse(method="neighborhood", path=Path("/p/leaf.md"), depth=1, limit=128, authority=Authority.of(Principal(who)))
        hop = [q for q, p in stmts if "UNION ALL" in q and "vfs_edges" in q]
        q = hop[0]
        print(who, "union stmts", len(hop), "grants refs", q.count("vfs_grants"), "closure refs", q.count("vfs_principal_closure"), "len", len(q), "params", len([p for q2,p in stmts if q2 == q][0]))
    await st.close()
asyncio.run(main())
