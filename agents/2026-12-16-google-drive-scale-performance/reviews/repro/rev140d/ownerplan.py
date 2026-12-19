"""EXPLAIN the reach statement that seeks a caller's own files beside its spans, on PostgreSQL.

usage: ownerplan.py <hidden count> <owned files>
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402
from sqlalchemy import event  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


def walk(node, out):
    inner = node.get("Plan", node)
    if inner.get("Relation Name"):
        out.append((inner["Relation Name"], inner["Node Type"], inner.get("Index Name"), inner.get("Actual Rows"), inner.get("Actual Loops"), inner.get("Shared Hit Blocks", 0) + inner.get("Shared Read Blocks", 0)))
    for p in inner.get("Plans", []):
        walk(p, out)


async def main(n: int, owned: int):
    st, handle = await store("pg", "plan")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)).success
        mine = [Entry(path=Path(f"/drop/d{i % 50:02}/a{i:05}.txt"), content="alpha beta\n") for i in range(owned)]
        for i in range(0, len(mine), 2000):
            assert (await st.write(entries=mine[i : i + 2000], parents=True, authority=BOB)).success
        hidden = [Entry(path=Path(f"/drop/d{i % 50:02}/m{i:05}.txt"), content="alpha alpha\n") for i in range(n)]
        for i in range(0, len(hidden), 2000):
            assert (await st.write(entries=hidden[i : i + 2000], authority=SYSTEM)).success
        assert (await st.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        async with st._host.engine.begin() as conn:
            await conn.exec_driver_sql("ANALYZE")
        captured = []

        def grab(conn, cursor, statement, parameters, context, many):
            if "owner_id" in statement and "vfs_lex_entry_ranges" in statement:
                captured.append((statement, parameters))

        eng = st._host.engine.sync_engine
        event.listen(eng, "before_cursor_execute", grab)
        res = await st.search(query="alpha", limit=10, authority=BOB)
        event.remove(eng, "before_cursor_execute", grab)
        print("rows", len(res.rows), "captured", len(captured))
        async with st._host.engine.connect() as conn:
            for statement, parameters in captured:
                plan = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters)).scalar_one()
                plan = json.loads(plan) if isinstance(plan, str) else plan
                out = []
                walk(plan[0], out)
                for row in out:
                    print(" ", row)
                print("  total blocks", plan[0]["Plan"].get("Shared Hit Blocks", 0) + plan[0]["Plan"].get("Shared Read Blocks", 0), "rows out", plan[0]["Plan"]["Actual Rows"])
    finally:
        await st.close()
        await drop("pg", handle)


asyncio.run(main(int(sys.argv[1]), int(sys.argv[2])))
