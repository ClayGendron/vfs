"""The reach's own-files statement before and after the per-file seek: blocks read and rows received.

usage: ownercost.py <sqlite|pg> <owned files> <old|new>
bob owns N files beside his one grant, each followed in path order by a hidden file, in 50 folders.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402
from sqlalchemy import BigInteger, and_, case, event, func, literal, not_, select  # noqa: E402
from sqlalchemy import cast as sa_cast  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import lexical as L
from vfs.storage.backends.database.ranges import FULL_PIECES_TUPLE, in_pieces, in_restated_grants, one_of, pinned_join
from vfs.storage.grants import Pieces

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
_ADDED, _DELTA, _in_live, _piece_arms, _merged = L._ADDED, L._DELTA, L._in_live, L._piece_arms, L._merged
exec(open(os.path.join(os.path.dirname(__file__), "..", "old_beside.txt")).read())


async def main(engine: str, owned: int, which: str):
    if which == "old":
        L._beside_spans_stmt = _beside_spans_stmt  # noqa: F821
    st, handle = await store(engine, "cost")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/g"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await st.write(entries=[Entry(path=Path("/g/x.txt"), content="alpha here\n")], parents=True, authority=SYSTEM)).success
        mine = [Entry(path=Path(f"/drop/d{i % 50:02}/f{i:05}a.txt"), content="alpha beta\n") for i in range(owned)]
        for i in range(0, len(mine), 2000):
            assert (await st.write(entries=mine[i : i + 2000], parents=True, authority=BOB)).success
        hidden = [Entry(path=Path(f"/drop/d{i % 50:02}/f{i:05}b.txt"), content="alpha gamma\n") for i in range(owned)]
        for i in range(0, len(hidden), 2000):
            assert (await st.write(entries=hidden[i : i + 2000], authority=SYSTEM)).success
        assert (await st.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        if engine == "pg":
            async with st._host.engine.begin() as conn:
                await conn.exec_driver_sql("ANALYZE")
        captured, received = [], []

        def before(conn, cursor, statement, parameters, context, many):
            if "owner_id" in statement and "vfs_lex_entry_ranges" in statement:
                captured.append((statement, parameters))

        def after(conn, cursor, statement, parameters, context, many):
            if "owner_id" in statement and "vfs_lex_entry_ranges" in statement:
                received.append(len(getattr(cursor, "_rows", None) or ()))

        eng = st._host.engine.sync_engine
        await st.search(query="alpha", limit=10, authority=BOB)
        event.listen(eng, "before_cursor_execute", before)
        event.listen(eng, "after_cursor_execute", after)
        res = await st.search(query="alpha", limit=10, authority=BOB)
        event.remove(eng, "before_cursor_execute", before)
        event.remove(eng, "after_cursor_execute", after)
        blocks = None
        if engine == "pg":
            async with st._host.engine.connect() as conn:
                for statement, parameters in captured:
                    plan = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters)).scalar_one()
                    plan = json.loads(plan) if isinstance(plan, str) else plan
                    blocks = plan[0]["Plan"].get("Shared Hit Blocks", 0) + plan[0]["Plan"].get("Shared Read Blocks", 0)
        print(engine, owned, which, "rows", len(res.rows), "statements", len(captured), "received", received, "blocks", blocks,
              "truncated", [e.data for e in res.errors if "truncat" in str(e.kind)])
    finally:
        await st.close()
        await drop(engine, handle)


asyncio.run(main(sys.argv[1], int(sys.argv[2]), sys.argv[3]))
