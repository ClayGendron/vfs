"""Profile many single writes through the router, on SQLite in memory."""
import asyncio, cProfile, pstats, sys, time
from vfs.base import AsyncVirtualFileSystem
async def main():
    fs = AsyncVirtualFileSystem()
    for n in range(50): assert (await fs.write(path=f"/a/f{n}", content="x\n", parents=True)).success
    t=time.perf_counter(); c=time.process_time()
    for n in range(300): assert (await fs.write(path=f"/a/g{n}", content="x\n", parents=True)).success
    print("ms each", (time.perf_counter()-t)/300*1000, "cpu", (time.process_time()-c)/300*1000)
    p=cProfile.Profile(); p.enable()
    for n in range(300): assert (await fs.write(path=f"/a/h{n}", content="x\n", parents=True)).success
    p.disable()
    await fs.close()
    pstats.Stats(p).sort_stats(sys.argv[1] if len(sys.argv)>1 else "tottime").print_stats(45)
asyncio.run(main())
