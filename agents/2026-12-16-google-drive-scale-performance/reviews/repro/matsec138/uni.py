"""Targeted: unicode / emoji / %_ parents where children arrive only through owner and everyone skip-scans.
usage: uni.py <sqlite|pg> <tag>; prints answers JSON per query for diffing across checkouts."""

import asyncio
import json
import sys

from sqlalchemy import update

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main():
    eng, tag = sys.argv[1], sys.argv[2]
    st = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema=f"u_{tag}") if eng == "pg" else InMemoryStorage()
    parents = ["/é/ü", "/😀x/😀", "/p%_q/r_%", "/日本/語", "/a"]
    files = [f"/shares/s{i:03d}/d.txt" for i in range(40)]
    for p in parents:
        files += [f"{p}/日本/x.txt", f"{p}/😀/y", f"{p}/a/b/c", f"{p}/a-b/c", f"{p}/ab", f"{p}/pub/z", f"{p}/pub-2", f"{p}/n"]
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await st.write(entries=[Entry(path=Path(f), content="x") for f in files], parents=True, authority=SYSTEM)).success
    for i in range(40):
        assert (await st.grant(path=Path(f"/shares/s{i:03d}/d.txt"), principal="u", level="read", authority=SYSTEM)).success
    owned = []
    for p in parents:
        owned += [f"{p}/日本/x.txt", f"{p}/a/b/c", f"{p}/ab"]
        assert (await st.set_posture(path=Path(f"{p}/pub"), posture="list", authority=SYSTEM)).success
        assert (await st.set_posture(path=Path(f"{p}/😀"), posture="read", authority=SYSTEM)).success
    h = st._host
    async with h.session_factory() as s, s.begin():
        await s.execute(update(h.tables.entry).where(h.tables.entry.c.path.in_(owned)).values(owner_id="u"))
    u = Authority.of(Principal("u"))
    assert (await st.delete(path=Path("/a/a"), authority=SYSTEM)).success
    assert (await st.delete(path=Path("/shares/s001/d.txt"), authority=SYSTEM)).success
    out = {}
    for phase in ("cold", "warm"):
        for p in parents + [q.rsplit("/", 1)[0] for q in parents]:
            r = await st.ls(path=Path(p), authority=u)
            g = await st.glob(patterns=(p + "/*",), authority=u)
            out[f"{phase} {p}"] = [[str(x.path) for x in r.rows], [str(x.path) for x in g.rows]]
        from vfs.paths import METADATA_ROOT, TRASH_ROOT
        for p in [METADATA_ROOT, TRASH_ROOT, TRASH_ROOT + "/a", TRASH_ROOT + "/shares/s001", "/shares/s001"]:
            r = await st.ls(path=Path(p), authority=u)
            g = await st.glob(patterns=(p + "/*",), authority=u)
            out[f"{phase} meta {p}"] = [r.success, [str(x.path) for x in r.rows], g.success, [str(x.path) for x in g.rows]]
        if hasattr(h, "settle_rights_materialization"):
            await h.settle_rights_materialization()
    await st.close()
    print(json.dumps(out, ensure_ascii=False))


asyncio.run(main())
