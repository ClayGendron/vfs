"""P7: EXPLAIN (ANALYZE, BUFFERS) each sweep DELETE on Postgres inside a rolled-back transaction, and lock check."""
import asyncio, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from sqlalchemy import event, text
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.rights_materialization import sweep_stale_caller_spans
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matscale138"
async def main():
    st = DatabaseStorage(url=URL)
    await st._host.ensure_ready()
    stmts = []
    eng = st._host.engine.sync_engine
    def b(conn, cur, s, p, ctx, many):
        if s.lstrip().upper().startswith("DELETE"): stmts.append(s.replace("$1::INTEGER", "0"))
    event.listen(eng, "before_cursor_execute", b)
    async with st._host.session_factory() as s:
        await s.begin()
        t = time.perf_counter(); n = await sweep_stale_caller_spans(s, st._host.tables); el = time.perf_counter() - t
        await s.rollback()
    event.remove(eng, "before_cursor_execute", b)
    print(f"sweep (rolled back): {el*1000:.0f}ms state rows removed={n}")
    async with st._host.engine.connect() as c:
        for sql in stmts:
            tr = await c.begin()
            res = await c.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + sql))
            lines = [r[0] for r in res]
            await tr.rollback()
            print("====", sql[:200].replace("\n", " "))
            for l in lines: print("   ", l[:220])
    await st.close()
asyncio.run(main())
