"""P8: the daily sweep deletes a caller's CURRENT projection when an unrelated caller's group has a newer revision."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from sqlalchemy import select
from vfs import Path
from vfs.storage.backends.memory import InMemoryStorage
from seed import seed_files, grant_direct, grant_paths, who, SYSTEM

async def states(st):
    t = st._host.tables.caller_span_state
    async with st._host.session_factory() as s:
        return sorted((r.principal_id, r.stamp) for r in await s.execute(select(t.c.principal_id, t.c.stamp)))

async def main():
    st = InMemoryStorage()
    await seed_files(st, 40)
    await grant_direct(st, "alice", grant_paths(40))          # alice: 40 direct grants, no groups
    assert (await st.add_member(group="group:g", member="carol", authority=SYSTEM)).success
    for p in grant_paths(40):
        assert (await st.grant(path=Path(p), principal="group:g", level="read", authority=SYSTEM)).success
    for name in ("alice", "carol"):
        await st.ls(path=Path("/org"), authority=who(name))
    await st._host.settle_rights_materialization()
    print("before rebuild:", await states(st))
    assert (await st.rebuild()).success
    print("after rebuild: ", await states(st))
    with_cap = []
    await st.ls(path=Path("/org"), authority=who("alice"))
    print("alice re-queued after rebuild:", list(st._host._rights_mat_queue))
    await st.close()
asyncio.run(main())
