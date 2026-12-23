"""P1: SQLite cost of one background materialization for an N-grant caller; rows and writer-hold time."""
import asyncio, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from sqlalchemy import event
from vfs import Path
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.backends.database import rights_materialization as rm
from seed import seed_files, grant_direct, grant_paths, counts, who

DB = "/tmp/claude-0/s/369549116152/scratchpad/agents/matscale138/p1.db"

async def main(n: int):
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(DB + suf): os.remove(DB + suf)
    st = SQLiteStorage(path=DB)
    await seed_files(st, n)
    await grant_direct(st, "alice", grant_paths(n))
    stmts = []
    eng = st._host.engine.sync_engine
    def before(conn, cur, statement, params, ctx, many):
        stmts.append((time.perf_counter(), statement[:60].replace("\n"," "), len(params) if isinstance(params,(list,tuple)) else 1))
    t0 = time.perf_counter()
    r = await st.ls(path=Path("/org"), authority=who("alice"))
    t1 = time.perf_counter()
    print(f"n={n} first ls ok={r.success} rows={len(r.rows)} wall={1000*(t1-t0):.1f}ms queued={len(st._host._rights_mat_queue)}")
    event.listen(eng, "before_cursor_execute", before)
    # time the materializer transaction: BEGIN IMMEDIATE .. COMMIT
    begin_ts = {}
    def on_begin(conn): begin_ts['b'] = time.perf_counter()
    def on_commit(conn): begin_ts['c'] = time.perf_counter()
    event.listen(eng, "begin", on_begin); event.listen(eng, "commit", on_commit)
    t2 = time.perf_counter()
    await st._host.settle_rights_materialization()
    t3 = time.perf_counter()
    event.remove(eng, "before_cursor_execute", before)
    mat = [s for s in stmts if rm.RIGHTS_MATERIALIZATION_NAME in s[1] or "INSERT" in s[1].upper()]
    print(f"  materialize settle wall={1000*(t3-t2):.1f}ms statements={len(stmts)} begin->commit={1000*(begin_ts.get('c',0)-begin_ts.get('b',0)):.1f}ms")
    for s in stmts: print("   ", s[1], s[2])
    print("  rows:", await counts(st))
    # warm ls on materialized path vs inline
    t4 = time.perf_counter(); r2 = await st.ls(path=Path("/org"), authority=who("alice")); t5 = time.perf_counter()
    t6 = time.perf_counter(); r3 = await st.ls(path=Path("/org/a1"), authority=who("alice")); t7 = time.perf_counter()
    print(f"  warm ls /org {1000*(t5-t4):.1f}ms rows={len(r2.rows)}; ls /org/a1 {1000*(t7-t6):.1f}ms rows={len(r3.rows)}")
    await st.close()

asyncio.run(main(int(sys.argv[1])))
