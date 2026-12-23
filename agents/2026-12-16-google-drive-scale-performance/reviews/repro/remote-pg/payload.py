"""Per-statement payload sizes: statement text length and bind bytes, per verb and caller.

uv run --no-sync python payload.py <url> [verbs] [callers]
"""

from __future__ import annotations

import asyncio
import hashlib
import sys

from sqlalchemy import event
from sqlalchemy.engine import Engine

sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402

LOG: list[tuple[int, int, str, str]] = []


@event.listens_for(Engine, "before_cursor_execute")
def _rec(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ARG001
    plen = len(repr(parameters)) if parameters is not None else 0
    LOG.append((len(statement), plen, hashlib.sha1(statement.encode()).hexdigest()[:8], statement[:90].replace("\n", " ")))


async def main(url: str, which: list[str], callers: list[str]) -> None:
    for c in callers:
        vs = drive.verbs(c)
        st = drive.storage(url)
        for v in which:
            for rep in range(2):
                LOG.clear()
                await vs[v](st)
                await drive.settle(st)
                if rep == 1:
                    tot_s = sum(x[0] for x in LOG)
                    tot_p = sum(x[1] for x in LOG)
                    big = max(LOG, key=lambda x: x[0] + x[1])
                    print(f"{v:9} {c:6} stmts={len(LOG):3} text={tot_s:7} binds~={tot_p:7} biggest text={big[0]} binds~={big[1]} sha={big[2]} :: {big[3]}")
                    if "-v" in sys.argv:
                        for x in LOG:
                            print("     ", x)
        await st.close()


if __name__ == "__main__":
    which = sys.argv[2].split(",")
    callers = sys.argv[3].split(",")
    asyncio.run(main(sys.argv[1], which, callers))
