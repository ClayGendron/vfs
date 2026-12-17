"""Do vfs's own transactions behind a txn pooler run with the session settings it set at connect?"""
import asyncio, collections, sys
import asyncpg
from sqlalchemy import text
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive
async def main(url, dsn):
    conns = [await asyncpg.connect(dsn, statement_cache_size=0) for _ in range(10)]
    trs = []
    for c in conns:
        tr = c.transaction(); await tr.start(); trs.append(tr); await c.fetchval("select 1")
    for tr in trs: await tr.rollback()
    for c in conns: await c.close()
    st = drive.storage(url)
    await st.stat(path=drive.Path("/teams"), authority=drive.SYS)
    eng = st._host._engine
    seen = collections.Counter()
    async def one():
        async with eng.connect() as c:
            seen[(await c.execute(text("show jit"))).scalar()] += 1
            await asyncio.sleep(0.3)
    await asyncio.gather(*(one() for _ in range(10)))
    print("before RECONNECT:", dict(seen)); seen.clear()
    adm = await asyncpg.connect("postgresql://vfs:vfs@127.0.0.1:15619/pgbouncer", statement_cache_size=0)
    await adm.execute("RECONNECT")
    await adm.close()
    await asyncio.sleep(1)
    for _ in range(3):
        await asyncio.gather(*(one() for _ in range(10)))
    print("vfs transactions see jit:", dict(seen))
    await st.close()
asyncio.run(main(sys.argv[1], sys.argv[2]))
