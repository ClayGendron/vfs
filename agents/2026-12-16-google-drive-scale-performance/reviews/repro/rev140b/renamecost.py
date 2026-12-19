"""A directory renamed inside a caller's own folder: rows the caller's reach statement returns per search, by files renamed."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def one(engine: str, n: int):
    st, handle = await store(engine, "rename")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        files = [Entry(path=Path("/team/v.txt"), content="alpha beta\n"), Entry(path=Path("/team/archive/keep.txt"), content="k\n")]
        files += [Entry(path=Path(f"/team/proj/f{i:05}.txt"), content=f"gamma {i}\n") for i in range(n)]
        for i in range(0, len(files), 5000):
            assert (await st.write(entries=files[i : i + 5000], parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        if n:
            r = await st.move(operations=[ResolvedPair(Path("/team/proj"), Path("/team/archive/proj"))], authority=SYSTEM)
            assert r.success, r.errors
        rows = {"n": 0, "stmts": 0}

        def after(conn, cur, stmt, params, ctx, em):
            rows["stmts"] += 1
            if "moved" in stmt and "vfs_lex_drift" in stmt:
                rows["n"] += max(cur.rowcount, 0) if engine == "pg" else 0

        res = None
        event.listen(st._host.engine.sync_engine, "after_cursor_execute", after)
        try:
            from vfs.storage.backends.database import lexical as lx
            orig = lx._merge_intervals
            got = []

            def spy(raw):
                raw = list(raw)
                got.append(len(raw))
                return orig(raw)

            lx._merge_intervals = spy
            res = await st.search(query="alpha", limit=10, authority=BOB)
            lx._merge_intervals = orig
        finally:
            event.remove(st._host.engine.sync_engine, "after_cursor_execute", after)
        print(engine, "renamed inside span", n, "intervals received by the reach", got, "statements", rows["stmts"], "rows", len(res.rows))
    finally:
        await st.close()
        await drop(engine, handle)


async def main(engine):
    for n in (0, 1000, 10000):
        await one(engine, n)


asyncio.run(main(sys.argv[1]))
