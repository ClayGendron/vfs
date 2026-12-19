"""An owner's own files beside its spans, changed after the rebuild: trashed strong ones, and one overwritten away.

usage: ownerstale.py <sqlite|pg> <trashed count>
"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
WEAK = "alpha " + " ".join(f"filler{i}" for i in range(40)) + "\n"


async def main(engine: str, n: int):
    st, handle = await store(engine, "ostale")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)).success
        live = [Entry(path=Path(f"/drop/a{i:02}.txt"), content=WEAK) for i in range(12)]
        doomed = [Entry(path=Path(f"/drop/m{i:05}.txt"), content="alpha alpha alpha\n") for i in range(n)]
        gone = [Entry(path=Path("/drop/x_overwritten.txt"), content="alpha alpha alpha alpha\n")]
        moved = [Entry(path=Path("/drop/y_moved.txt"), content="alpha alpha alpha alpha\n")]
        for i in range(0, len(doomed), 2000):
            assert (await st.write(entries=doomed[i : i + 2000], parents=True, authority=BOB)).success
        assert (await st.write(entries=live + gone + moved, parents=True, authority=BOB)).success
        assert (await st.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        for i in range(0, n, 500):
            for e in doomed[i : i + 500]:
                assert (await st.delete(path=e.path, authority=SYSTEM)).success
        w = await st.write(entries=[Entry(path=Path("/drop/x_overwritten.txt"), content="beta only\n")], authority=SYSTEM)
        assert w.success, w.errors
        assert (await st.mkdir(path=Path("/secret"), authority=SYSTEM)).success
        m = await st.move(operations=[ResolvedPair(Path("/drop/y_moved.txt"), Path("/secret/y_moved.txt"))], authority=SYSTEM)
        print("move", m.success, [e.message[:60] for e in m.errors][:1])
        for phase in ("after-change", "after-refresh"):
            if phase == "after-refresh":
                assert (await st.refresh()).success
            res = await st.search(query="alpha", limit=10, authority=BOB)
            paths = [str(r.path) for r in res.rows]
            trunc = [e.data for e in res.errors if "trunc" in str(e.kind)]
            sysres = await st.search(query="alpha", limit=50, authority=SYSTEM)
            sys_paths = [str(r.path) for r in sysres.rows]
            print(engine, n, phase, "bob rows", len(paths), "trunc", trunc,
                  "overwritten in bob", "/drop/x_overwritten.txt" in paths,
                  "overwritten in system", "/drop/x_overwritten.txt" in sys_paths,
                  "moved in bob", [p for p in paths if "y_moved" in p], "first", paths[:2])
            rd = await st.read(path=Path("/secret/y_moved.txt"), authority=BOB)
            print("   bob reads moved file", rd.success)
    finally:
        await st.close()
        await drop(engine, handle)


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
