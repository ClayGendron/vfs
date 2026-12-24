"""Two entries at one path across generations, then a rebuild: does the range table's (epoch, entry_path) key collide?"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def main(engine):
    st, handle = await store(engine, "same")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        for body in ("first kestrel\n", "second kestrel\n", "third kestrel\n"):
            assert (await st.write(entries=[Entry(path=Path("/team/a.txt"), content=body)], parents=True, authority=SYSTEM)).success
            r = await st.delete(path=Path("/team/a.txt"), authority=SYSTEM)
            assert r.success, r.errors
        assert (await st.write(entries=[Entry(path=Path("/team/a.txt"), content="live kestrel\n")], authority=SYSTEM)).success
        r = await st.rebuild()
        print(engine, "rebuild", r.success, [e.message for e in r.errors][:2])
        for who, auth in (("system", SYSTEM), ("bob", BOB)):
            res = await st.search(query="kestrel", limit=10, authority=auth)
            print(who, [str(x.path) for x in res.rows])
            res = await st.search(query="kestrel", limit=10, authority=auth, globs=("/.vfs/trash/**",))
            print(who, "trash", res.success, [str(x.path) for x in res.rows], [e.message for e in res.errors][:1])
    finally:
        await st.close()
        await drop(engine, handle)


asyncio.run(main(sys.argv[1]))
