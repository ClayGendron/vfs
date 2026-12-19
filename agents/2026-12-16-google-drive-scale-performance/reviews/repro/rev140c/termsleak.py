"""legs.lexical.terms for a partial caller: does it name a query term only a hidden file holds?"""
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
    st, handle = await store(engine, "terms")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success
        files = [Entry(path=Path("/pub/a.txt"), content="common words\n"), Entry(path=Path("/secret/s.txt"), content="zanzibar\n")]
        assert (await st.write(entries=files, parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        for q in ("common zanzibar", "common qwertyuiop"):
            r = await st.search(query=q, limit=10, authority=BOB)
            print(engine, q, [str(x.path) for x in r.rows], r.legs["lexical"], r.lexical_stats)
    finally:
        await st.close()
        await drop(engine, handle)


asyncio.run(main(sys.argv[1]))
