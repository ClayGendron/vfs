"""P13: warm inline vs warm materialized verb cost (median of 15) for 33- and 1,000-grant callers on Postgres; statements and bind bytes."""
import asyncio, os, sys, time, statistics
sys.path.insert(0, os.path.dirname(__file__))
from sqlalchemy import event
from vfs import Path
from vfs.storage.backends.database import DatabaseStorage
from seed import grant_direct, grant_paths, who
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matscale138"
def binds(p):
    if isinstance(p, dict): return sum(binds(v) for v in p.values())
    if isinstance(p, (list, tuple)): return sum(binds(v) for v in p)
    if isinstance(p, str): return len(p)
    return 8
async def bench(st, fn):
    eng = st._host.engine.sync_engine; rec = []
    h = lambda c, cu, s, p, ctx, m: rec.append(binds(p))
    await fn()
    event.listen(eng, "before_cursor_execute", h); await fn(); event.remove(eng, "before_cursor_execute", h)
    ts = []
    for _ in range(15):
        t = time.perf_counter(); await fn(); ts.append(1000*(time.perf_counter()-t))
    return statistics.median(ts), len(rec), sum(rec)
async def main():
    st = DatabaseStorage(url=URL)
    await grant_direct(st, "c33", grant_paths(33))
    host = st._host; orig = host.request_rights_materialization
    for name in ("c33", "alice"):
        ops = {
            "ls /org/a1": lambda: st.ls(path=Path("/org/a1"), authority=who(name)),
            "glob /org/a1/*": lambda: st.glob(patterns=("/org/a1/*",), authority=who(name)),
            "read file": lambda: st.read(path=Path(grant_paths(1)[0]), authority=who(name)),
            "glob /org/**/*.txt": lambda: st.glob(patterns=("/org/**/*.txt",), authority=who(name)),
        }
        host.request_rights_materialization = lambda *a, **k: None
        t = host.tables
        async with host.session_factory() as s, s.begin():
            for tab in (t.caller_spans, t.caller_roads, t.caller_span_state):
                await s.execute(tab.delete().where(tab.c.principal_id == name))
        inline = {k: await bench(st, f) for k, f in ops.items()}
        host.request_rights_materialization = orig
        await ops["ls /org/a1"](); await host.settle_rights_materialization()
        mat = {k: await bench(st, f) for k, f in ops.items()}
        for k in ops:
            print(f"{name:6} {k:20} inline {inline[k][0]:7.1f}ms stmts={inline[k][1]:2} binds={inline[k][2]:6}B | materialized {mat[k][0]:7.1f}ms stmts={mat[k][1]:2} binds={mat[k][2]:6}B")
    await st.close()
asyncio.run(main())
