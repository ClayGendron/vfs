"""P18: does the SQLite owner 'skip scan' skip? Count VM steps of visible_children_select for a 100,000-child directory."""
import asyncio, os, sys, sqlite3, time
sys.path.insert(0, os.path.dirname(__file__))
from sqlalchemy import update
from vfs import Path, Entry
from vfs.storage.backends.sqlite import SQLiteStorage
from seed import grant_direct, grant_paths, seed_files, who, SYSTEM
from explain import Capture
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "p18.db")
async def setup():
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(DB + suf): os.remove(DB + suf)
    st = SQLiteStorage(path=DB)
    await seed_files(st, 1000)
    for s in range(0, 100000, 5000):
        r = await st.write(entries=[Entry(path=Path(f"/big/f{i:06d}.txt"), content="y") for i in range(s, s+5000)], parents=True, authority=SYSTEM)
        assert r.success
    await grant_direct(st, "bob", grant_paths(1000) + [f"/big/f{i*9973 % 100000:06d}.txt" for i in range(10)])
    await st.close()
async def capture(owned):
    st = SQLiteStorage(path=DB); e = st._host.tables.entry
    async with st._host.session_factory() as s, s.begin():
        await s.execute(update(e).where(e.c.path.like("/big/%")).values(owner_id=None))
        await s.execute(update(e).where(e.c.path.in_(owned)).values(owner_id="bob"))
    await st.ls(path=Path("/big"), authority=who("bob")); await st._host.settle_rights_materialization()
    with Capture(st) as cap:
        t = time.perf_counter(); r = await st.ls(path=Path("/big"), authority=who("bob")); el = time.perf_counter() - t
    await st.close()
    stmt = [c for c in cap.stmts if "vfs_own_skip" in c[0]]
    return r, el, stmt
def steps(sql, params):
    c = sqlite3.connect(DB); n = [0]
    c.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1) or 0, 1000)
    t = time.perf_counter(); rows = c.execute(sql, params).fetchall(); el = time.perf_counter() - t
    plan = [r[3] for r in sqlite3.connect(DB).execute("EXPLAIN QUERY PLAN " + sql, params) if "own_step" in r[3] or "ev_step" in r[3]]
    return n[0] * 1000, len(rows), el, plan
async def main():
    if not os.path.exists(DB): await setup()
    for label, owned in (("owns none", []), ("owns first 5", [f"/big/f{i:06d}.txt" for i in range(5)]), ("owns 5 spread", [f"/big/f{i:06d}.txt" for i in range(0, 100000, 20000)])):
        r, el, stmt = await capture(owned)
        if not stmt: print(label, "no fast stmt"); continue
        vm, n, el2, plan = steps(*stmt[0])
        print(f"{label:14} ls rows={len(r.rows)} wall={el*1000:.0f}ms | fast stmt VM steps~{vm:,} rows={n} {el2*1000:.0f}ms plan={plan}")
asyncio.run(main())
