"""Median direct elapsed of verbs: timeverb.py <url> <verbs> <callers> [reps]"""
from __future__ import annotations
import asyncio, statistics, sys, time
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
async def main(url, verbs, callers, reps):
    st = drive.storage(url)
    for c in callers:
        vs = drive.verbs(c)
        for v in verbs:
            await vs[v](st); await drive.settle(st)
            ts = []
            for _ in range(reps):
                t0 = time.perf_counter(); r = await vs[v](st); ts.append((time.perf_counter() - t0) * 1000)
            n = len(getattr(r, "rows", None) or getattr(r, "nodes", None) or [])
            print(f"{v:9} {c:6} median_ms={statistics.median(ts):8.1f} ok={drive.ok(r)} n={n}")
    await st.close()
a = sys.argv
asyncio.run(main(a[1], a[2].split(","), a[3].split(","), int(a[4]) if len(a) > 4 else 5))
