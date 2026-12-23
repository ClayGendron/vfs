"""Dump full statement text and params for one verb/caller to files: dumpstmt.py <url> <verb> <caller> <prefix>"""
from __future__ import annotations
import asyncio, sys
from sqlalchemy import event
from sqlalchemy.engine import Engine
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
LOG = []
@event.listens_for(Engine, "before_cursor_execute")
def _rec(conn, cursor, statement, parameters, context, executemany):  # noqa
    LOG.append((statement, parameters))
async def main(url, verb, caller, prefix):
    st = drive.storage(url)
    f = drive.verbs(caller)[verb]
    await f(st); await drive.settle(st)
    LOG.clear()
    await f(st); await drive.settle(st)
    with open(prefix + ".txt", "w") as fh:
        for i, (s, p) in enumerate(LOG):
            fh.write(f"===== {i} len={len(s)}\n{s}\n----- params: {repr(p)[:3000]}\n")
    await st.close()
asyncio.run(main(*sys.argv[1:5]))
