"""Two EngineHosts materialize the same key at once on Postgres; count states/spans and compare answers."""
import asyncio, logging
from sqlalchemy import func, select
import vfs.storage.backends.database.engine as E
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
SYSTEM = Authority.system()
errs = []
orig = E.materialize_caller
async def mc(*a, **k):
    try:
        return await orig(*a, **k)
    except Exception as e:
        errs.append(type(e).__name__ + ": " + str(e).splitlines()[0][:100]); raise
E.materialize_caller = mc
async def main():
    mk = lambda: PostgresStorage(url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema="two_h1")
    a, b = mk(), mk()
    assert (await a.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await a.write(entries=[Entry(path=Path(f"/s/{i:03d}/d.txt"), content="x") for i in range(300)], parents=True, authority=SYSTEM)).success
    for i in range(0, 300, 3):
        assert (await a.grant(path=Path(f"/s/{i:03d}/d.txt"), principal="u", level="read", authority=SYSTEM)).success
    u = Authority.of(Principal("u"))
    for _ in range(5):
        await asyncio.gather(a.ls(path=Path("/s"), authority=u), b.ls(path=Path("/s"), authority=u))
        await asyncio.gather(a._host.settle_rights_materialization(), b._host.settle_rights_materialization())
    t = a._host.tables
    async with a._host.session_factory() as s:
        n = [(await s.execute(select(func.count()).select_from(x))).scalar_one() for x in (t.caller_span_state, t.caller_spans, t.caller_roads)]
    ra = await a.ls(path=Path("/s"), authority=u); rb = await b.ls(path=Path("/s"), authority=u)
    print("states/spans/roads", n, "errors swallowed", errs[:3], "answers equal", [r.path for r in ra.rows] == [r.path for r in rb.rows], len(ra.rows))
    await a.close(); await b.close()
asyncio.run(main())
