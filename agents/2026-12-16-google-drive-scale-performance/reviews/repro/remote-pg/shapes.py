"""Distinct statement texts per verb across 20 callers (prepared-statement cache pressure)."""
from __future__ import annotations
import asyncio, collections, sys
from sqlalchemy import event
from sqlalchemy.engine import Engine
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
from vfs import Authority, Path, Principal  # noqa: E402
CUR = {"v": None}
SEEN = collections.defaultdict(set)
CNT = collections.Counter()
@event.listens_for(Engine, "before_cursor_execute")
def _rec(conn, cursor, statement, parameters, context, executemany):  # noqa
    if CUR["v"]:
        SEEN[CUR["v"]].add(statement); CNT[CUR["v"]] += 1
async def main(url):
    st = drive.storage(url)
    for i in range(20):
        a = Authority.of(Principal(f"p{i:03d}"))
        calls = {
            "read": lambda: st.read(path=Path("/teams/t00/d00/f03.c"), authority=a),
            "ls": lambda: st.ls(path=Path("/teams/t00"), authority=a),
            "glob": lambda: st.glob(patterns=("/teams/t0*/**/*.c",), limit=50, authority=a),
            "search": lambda: st.search(query="widget handler", limit=10, authority=a),
            "grep": lambda: st.grep(pattern="widget_7 ", fixed_strings=True, max_count=50, authority=a),
            "traverse": lambda: st.traverse(method="outbound", path=Path("/teams/t00/d00/f00.c"), depth=4, limit=50, authority=a),
            "tree": lambda: st.tree(path=Path("/teams"), limit=200, authority=a),
        }
        for v, f in calls.items():
            CUR["v"] = None
            await f(); await drive.settle(st)   # materialize first
            CUR["v"] = v
            await f()
            CUR["v"] = None
    for v in SEEN:
        print(f"{v:9} statements={CNT[v]:4} distinct_texts={len(SEEN[v]):3} total_text_bytes_distinct={sum(len(s) for s in SEEN[v])}")
    await st.close()
asyncio.run(main(sys.argv[1]))
