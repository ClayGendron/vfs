"""P3: Postgres through the latency proxy: round trips and open-transaction time of one 1,000-grant materialization,
add_member/remove_member, and the inline-vs-materialized read cost."""
import asyncio, os, sys, time, subprocess, json
sys.path.insert(0, os.path.dirname(__file__))
from sqlalchemy import event, delete, text
from vfs import Path
from vfs.storage.backends.database import DatabaseStorage
from seed import seed_files, grant_direct, grant_paths, counts, who, SYSTEM

DIRECT = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matscale138"
PROXIED = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15607/rv_matscale138"
PROXY = "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py"

def stats(reset=False):
    a = ["python3", PROXY, "--query", "15707"] + (["--reset"] if reset else [])
    return json.loads(subprocess.run(a, capture_output=True, text=True, timeout=10).stdout)

async def wipe(st):
    t = st._host.tables
    async with st._host.session_factory() as s, s.begin():
        for tab in (t.caller_spans, t.caller_roads, t.caller_span_state):
            await s.execute(delete(tab))

async def main(n):
    st = DatabaseStorage(url=DIRECT)
    await seed_files(st, n)
    await grant_direct(st, "alice", grant_paths(n))
    # nested groups for add_member: g0 <- g1 <- ... <- g4, 1000 users in g4
    for lvl in range(4):
        assert (await st.add_member(group=f"group:g{lvl}", member=f"group:g{lvl+1}", authority=SYSTEM)).success
    t = time.perf_counter()
    for i in range(1000):
        assert (await st.add_member(group="group:g4", member=f"m{i}", authority=SYSTEM)).success
    print(f"seeded 1000 add_member in {time.perf_counter()-t:.1f}s; rows {await counts(st)}")
    await st.close()
    for delay in (0.0, 5.0, 25.0):
        px = subprocess.Popen(["timeout", "600", "python3", PROXY, "--listen", "15607", "--upstream", "15416", "--delay-ms", str(delay), "--stats-port", "15707"])
        await asyncio.sleep(1.0)
        st = DatabaseStorage(url=PROXIED)
        await wipe(st)
        eng = st._host.engine.sync_engine
        marks = {}
        n_stmts = [0]
        def on_begin(conn):
            marks.setdefault("b", time.perf_counter())
        def on_commit(conn):
            marks["c"] = time.perf_counter()
        def on_exec(*a): n_stmts[0] += 1
        # cold read through the proxy (inline path), enqueue
        await st.stat(path=Path("/org"), authority=who("alice"))   # warm first-touch
        st._rights._cached.clear(); st._rights._held = 0
        await st._host.settle_rights_materialization(); await wipe(st)
        st._rights._cached.clear(); st._rights._held = 0
        stats(reset=True)
        t0 = time.perf_counter(); r = await st.ls(path=Path("/org/a1"), authority=who("alice")); t1 = time.perf_counter()
        s_read = stats(reset=True)
        event.listen(eng, "begin", on_begin); event.listen(eng, "commit", on_commit); event.listen(eng, "before_cursor_execute", on_exec)
        t2 = time.perf_counter(); await st._host.settle_rights_materialization(); t3 = time.perf_counter()
        event.remove(eng, "begin", on_begin); event.remove(eng, "commit", on_commit); event.remove(eng, "before_cursor_execute", on_exec)
        s_mat = stats(reset=True)
        t4 = time.perf_counter(); r2 = await st.ls(path=Path("/org/a1"), authority=who("alice")); t5 = time.perf_counter()
        s_warm = stats(reset=True)
        # add_member / remove_member of one user, and of a nested group
        t6 = time.perf_counter(); a = await st.add_member(group="group:g4", member="newbie", authority=SYSTEM); t7 = time.perf_counter()
        s_add = stats(reset=True)
        t8 = time.perf_counter(); rm = await st.remove_member(group="group:g3", member="group:g4", authority=SYSTEM); t9 = time.perf_counter()
        s_rm = stats(reset=True)
        cnt_after_rm = await counts(st)
        t10 = time.perf_counter(); ad = await st.add_member(group="group:g3", member="group:g4", authority=SYSTEM); t11 = time.perf_counter()
        s_ad = stats(reset=True)
        await st.remove_member(group="group:g4", member="newbie", authority=SYSTEM)
        print(f"--- RTT {2*delay:.0f}ms")
        print(f" first ls (cold, inline, mat probe miss): {1000*(t1-t0):.0f}ms rt={s_read['round_trips']} c2s={s_read['c2s_bytes']}B s2c={s_read['s2c_bytes']}B rows={len(r.rows)}")
        print(f" background materialize: wall {1000*(t3-t2):.0f}ms, txn begin->commit {1000*(marks.get('c',0)-marks.get('b',0)):.0f}ms, stmts {n_stmts[0]}, rt={s_mat['round_trips']} c2s={s_mat['c2s_bytes']}B conns={s_mat['connections']}")
        print(f" warm ls materialized: {1000*(t5-t4):.0f}ms rt={s_warm['round_trips']} c2s={s_warm['c2s_bytes']}B rows={len(r2.rows)}")
        print(f" add_member user: {1000*(t7-t6):.0f}ms rt={s_add['round_trips']} ok={a.success}")
        print(f" remove_member g4 (1001 members) from g3: {1000*(t9-t8):.0f}ms rt={s_rm['round_trips']} c2s={s_rm['c2s_bytes']}B ok={rm.success} closure_after={cnt_after_rm['closure']}")
        print(f" add_member g4 back into g3: {1000*(t11-t10):.0f}ms rt={s_ad['round_trips']} c2s={s_ad['c2s_bytes']}B ok={ad.success}")
        await st.close()
        px.terminate(); px.wait(timeout=10)

asyncio.run(main(int(sys.argv[1])))
