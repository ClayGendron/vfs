"""Closure drift: a missing pair falls back to BFS (correct); an extra pair is served (no detection, no repair).
usage: drift.py <sqlite|pg> <tag>"""

import asyncio
import sys

from sqlalchemy import delete, insert

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main():
    eng, tag = sys.argv[1], sys.argv[2]
    st = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema=f"dr_{tag}") if eng == "pg" else InMemoryStorage()
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await st.write(entries=[Entry(path=Path(p), content="x") for p in ["/a/in.txt", "/b/out.txt"]], parents=True, authority=SYSTEM)).success
    assert (await st.add_member(group="group:in", member="u", authority=SYSTEM)).success
    assert (await st.grant(path=Path("/a"), principal="group:in", level="read", authority=SYSTEM)).success
    assert (await st.grant(path=Path("/b"), principal="group:other", level="read", authority=SYSTEM)).success
    u = Authority.of(Principal("u"))
    h, t = st._host, st._host.tables

    async def show(label):
        st._rights._cached.clear()
        st._rights._held = 0
        r = await st.glob(patterns=("/**",), authority=u)
        print(f"{label:45s}", [str(x.path) for x in r.rows])

    await show("baseline")
    async with h.session_factory() as s, s.begin():
        await s.execute(delete(t.principal_closure).where(t.principal_closure.c.member_id == "u"))
    await show("closure pair (u, group:in) deleted")
    async with h.session_factory() as s, s.begin():
        await s.execute(insert(t.principal_closure).values(member_id="u", ancestor_id="group:in"))
        await s.execute(insert(t.principal_closure).values(member_id="u", ancestor_id="group:other"))
    await show("extra pair (u, group:other) inserted")
    assert (await st.rebuild()).success
    await show("after rebuild()")
    await st.close()


asyncio.run(main())
