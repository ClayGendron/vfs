"""Max simultaneously checked-out connections during each verb call (and during its background work)."""
from __future__ import annotations
import asyncio, sys
from sqlalchemy import event
from sqlalchemy.pool import Pool
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
S = {"cur": 0, "max": 0}
@event.listens_for(Pool, "checkout")
def _co(*a):
    S["cur"] += 1; S["max"] = max(S["max"], S["cur"])
@event.listens_for(Pool, "checkin")
def _ci(*a):
    S["cur"] -= 1
async def main(url):
    st = drive.storage(url)
    for c in ("system", "c1000"):
        vs = drive.verbs(c)
        for v in [*drive.READS, *drive.WRITES]:
            S["max"] = S["cur"]
            await vs[v](st)
            during = S["max"]
            await drive.settle(st)
            print(f"{v:9} {c:6} max_checked_out_during_call={during} after_bg={S['max']}")
    await st.close()
asyncio.run(main(sys.argv[1]))
