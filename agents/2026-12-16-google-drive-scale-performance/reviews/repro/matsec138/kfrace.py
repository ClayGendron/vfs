"""keep_session_folders() lands while a read is in flight: the read's unsealed resolution is enqueued under kf=1.
Simulated by flipping the flag right after the read's transaction returns (where an await yields).
usage: kfrace.py <sqlite|pg> <tag>"""

import asyncio
import sys

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main():
    eng, tag = sys.argv[1], sys.argv[2]
    mk = lambda: PostgresStorage(url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema=f"kf_{tag}")
    st = mk() if eng == "pg" else InMemoryStorage()
    files = [f"/shares/s{i:03d}/d.txt" for i in range(40)] + ["/tmp/sess-other/secret.txt", "/tmp/sess-other/b/c.txt"]
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await st.write(entries=[Entry(path=Path(f), content="x") for f in files], parents=True, authority=SYSTEM)).success
    for i in range(40):
        assert (await st.grant(path=Path(f"/shares/s{i:03d}/d.txt"), principal="u", level="read", authority=SYSTEM)).success
    assert (await st.grant(path=Path("/tmp/sess-other"), principal="u", level="read", authority=SYSTEM)).success
    u = Authority.of(Principal("u"))
    orig = st._execute_as

    async def flipping(*a, **k):
        out = await orig(*a, **k)
        if not st._host.keeps_folders:
            st.keep_session_folders()  # lands while this read is still in flight
        return out

    st._execute_as = flipping
    first = await st.ls(path=Path("/tmp/sess-other"), authority=u)
    print("ls / before warm:", [str(x.path) for x in (await st.ls(path=Path("/"), authority=u)).rows])
    print("in-flight read (pre-seal, allowed):", [str(r.path) for r in first.rows])
    st._execute_as = orig
    print("cold after seal:", [str(r.path) for r in (await st.ls(path=Path("/tmp/sess-other"), authority=u)).rows],
          "glob /tmp/*:", [str(r.path) for r in (await st.glob(patterns=("/tmp/*",), authority=u)).rows])
    await st._host.settle_rights_materialization()
    st._rights._cached.clear()
    st._rights._held = 0
    r = await st.ls(path=Path("/tmp/sess-other"), authority=u)
    g = await st.glob(patterns=("/tmp/sess-other/**",), authority=u)
    t = await st.ls(path=Path("/tmp"), authority=u)
    root = await st.ls(path=Path("/"), authority=u)
    groot = await st.glob(patterns=("/*",), authority=u)
    print("warm after seal  ls /:", [str(x.path) for x in root.rows])
    print("warm after seal  glob /*:", [str(x.path) for x in groot.rows])
    print("warm after seal  ls /tmp/sess-other:", r.success, [str(x.path) for x in r.rows])
    print("warm after seal  glob /tmp/sess-other/**:", [str(x.path) for x in g.rows])
    print("warm after seal  ls /tmp:", t.success, [str(x.path) for x in t.rows])
    await st.close()


asyncio.run(main())
