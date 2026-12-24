"""One indicative clock: what assembling the answer's regions holds the event loop for, in the five-file worst case."""
import asyncio, time
from common import *
from worst import TWO_MIB, body
from vfs.storage.backends.database import DatabaseStorage

async def main():
    for f in HERE.glob("loop.sqlite*"): f.unlink()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/loop.sqlite")
    await storage.write(entries=entries({f"/big{s}.md": body(s, TWO_MIB - 100, 2000) for s in range(5)}))
    await storage.rebuild()
    real, calls = sm._observe, [0, 0.0]
    def timed(*a):
        t = time.perf_counter(); out = real(*a); calls[1] += time.perf_counter() - t; calls[0] += len(out.regions); return out
    sm._observe = timed
    for cap in (3, NO_CAP):
        with arm(storage, cap):
            calls[:] = [0, 0.0]
            await storage.search(query="lantern"); print("cap", cap, "regions assembled on the loop", calls[0], f"indicative {calls[1] * 1000:.1f} ms")
    await storage.close()
asyncio.run(main())
