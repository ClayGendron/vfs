"""A search during a full rebuild, after the seal: does a partial caller still find a file moved into its folder before the rebuild began?"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


async def main(engine):
    st, handle = await store(engine, "mid")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        files = [Entry(path=Path("/team/a.txt"), content="other\n"), Entry(path=Path("/secret/in.txt"), content="kestrel arriving\n")]
        assert (await st.write(entries=files, parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        assert (await st.move(operations=[ResolvedPair(Path("/secret/in.txt"), Path("/team/in.txt"))], authority=SYSTEM)).success
        assert (await st.write(entries=[Entry(path=Path("/team/dirty.txt"), content="dirty\n")], authority=SYSTEM)).success
        before = await st.search(query="kestrel", limit=10, authority=BOB)
        seen = {}

        async def during() -> None:
            # run on a separate storage instance so the search is a different connection
            r = await st2.search(query="kestrel", limit=10, authority=BOB)
            seen["during"] = ([str(x.path) for x in r.rows], [e.message[:80] for e in r.errors])
            from sqlalchemy import select
            async with st2._host.engine.connect() as conn:
                seen["drift"] = (await conn.execute(select(st2._host.tables.lex_drift))).all()
                seen["state"] = (await conn.execute(select(st2._host.tables.index_state))).mappings().all()

        st2 = type(st)(url=st._host.engine.url.render_as_string(hide_password=False))
        with seams.installed("rebuild:before-lexical", during):
            assert (await st.rebuild()).success
        await st2.close()
        after = await st.search(query="kestrel", limit=10, authority=BOB)
        print(engine, "before", [str(x.path) for x in before.rows], "during", seen.get("during"), "after", [str(x.path) for x in after.rows])
        print("drift during", seen.get("drift"))
        print("state during", seen.get("state"))
    finally:
        await st.close()
        await drop(engine, handle)


asyncio.run(main(sys.argv[1]))
