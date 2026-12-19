"""Build a SQLite store with stale rows and many grants, and capture every statement of a partial caller's search.

usage: capture.py <out dir>
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def main(out: str):
    os.makedirs(out, exist_ok=True)
    db = f"{out}/cap.sqlite"
    for s in ("", "-wal", "-shm"):
        if os.path.exists(db + s):
            os.remove(db + s)
    st = DatabaseStorage(url=f"sqlite+aiosqlite:///{db}")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        files = [Entry(path=Path(f"/d{i % 40:02}/f{i:05}.txt"), content=f"alpha beta w{i % 97}\n") for i in range(4000)]
        files += [Entry(path=Path(f"/d{i:02}.bak/x.txt"), content="alpha alpha alpha\n") for i in range(40)]
        assert (await st.write(entries=files, parents=True, authority=SYSTEM)).success
        for i in range(0, 40, 2):
            assert (await st.grant(path=Path(f"/d{i:02}"), principal="bob", level="read", authority=SYSTEM)).success
        for i in range(1, 400, 7):
            assert (await st.grant(path=Path(f"/d{i % 40:02}/f{i:05}.txt"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        r = await st.move(operations=[ResolvedPair(Path("/d02"), Path("/d04/moved"))], authority=SYSTEM)
        assert r.success, r.errors
        r = await st.move(operations=[ResolvedPair(Path("/d03"), Path("/d06/in"))], authority=SYSTEM)
        assert r.success, r.errors
        assert (await st.write(entries=[Entry(path=Path(f"/d08/f{i:05}.txt"), content="alpha gamma\n") for i in range(8, 4000, 40)], authority=SYSTEM)).success
        assert (await st.delete(path=Path("/d10"), authority=SYSTEM)).success
        assert (await st.refresh()).success
        seen = []

        def before(conn, cur, stmt, params, ctx, many):
            if not many:
                seen.append((stmt, list(params) if isinstance(params, (list, tuple)) else params))

        eng = st._host.engine.sync_engine
        event.listen(eng, "before_cursor_execute", before)
        res = await st.search(query="alpha", limit=50, authority=BOB)
        event.remove(eng, "before_cursor_execute", before)
        print("bob rows", len(res.rows))
        json.dump([s for s in seen], open(f"{out}/stmts.json", "w"), default=str)
    finally:
        await st.close()
    shutil.copy(db, f"{out}/cap_copy.sqlite")


asyncio.run(main(sys.argv[1]))
