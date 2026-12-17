"""P4: Postgres plans for ls of a 100,000-child directory where the caller sees 10, inline vs materialized."""
import asyncio, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from vfs import Path, Entry
from vfs.storage.backends.database import DatabaseStorage
from sqlalchemy import update, text
from seed import grant_direct, grant_paths, counts, who, SYSTEM, seed_files
from explain import Capture, explain_all

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matscale138"

async def main(big: int, mode: str):
    st = DatabaseStorage(url=URL)
    if mode == "seed":
        for s in range(0, big, 5000):
            r = await st.write(entries=[Entry(path=Path(f"/big/f{i:06d}.txt"), content="y") for i in range(s, min(big, s+5000))], parents=True, authority=SYSTEM)
            assert r.success, r.errors
        # bob: 1000 grants elsewhere + 10 inside /big ; bob owns 5 files in /big
        await grant_direct(st, "bob", grant_paths(1000) + [f"/big/f{i*9973 % big:06d}.txt" for i in range(10)])
        async with st._host.session_factory() as s, s.begin():
            await s.execute(update(st._host.tables.entry).where(st._host.tables.entry.c.path.in_([f"/big/f{i:06d}.txt" for i in range(5)])).values(owner_id="bob"))
        async with st._host.engine.connect() as c:
            await c.execute(text("ANALYZE"))
        print("seeded", await counts(st))
        await st.close(); return
    host = st._host
    orig = host.request_rights_materialization
    host.request_rights_materialization = lambda *a, **k: None
    await st.ls(path=Path("/big"), authority=who("bob"))
    for label in ("inline-warm", "materialized-warm"):
        if label == "materialized-warm":
            host.request_rights_materialization = orig
            await st.ls(path=Path("/big"), authority=who("bob"))
            await host.settle_rights_materialization()
            await st.ls(path=Path("/big"), authority=who("bob"))
        with Capture(st) as cap:
            t0 = time.perf_counter(); r = await st.ls(path=Path("/big"), authority=who("bob")); t1 = time.perf_counter()
        print(f"=== {label}: ls /big rows={len(r.rows)} wall={1000*(t1-t0):.0f}ms selects={len(cap.stmts)}")
        res = await explain_all(st, cap, pg=True)
        for ms, sql, lines in sorted(res, key=lambda x: -x[0])[:2]:
            print(f"  exec {ms:.1f}ms :: {sql[:120]!r}")
            for l in lines[:60]: print("     ", l)
    await st.close()

asyncio.run(main(int(sys.argv[1]), sys.argv[2]))
