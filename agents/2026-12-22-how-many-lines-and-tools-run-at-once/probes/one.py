"""What one line costs alone: wall time, processor time and memory, on each storage."""
import sys; from lib import *
async def main():
    kind = sys.argv[1]; fs = await make(kind); n = 40
    for name, line in {**LINES, "direct cat (no shell)": None, "direct grep (no shell)": None}.items():
        wall, cpu0 = [], time.process_time()
        for i in range(n):
            t = time.perf_counter(); d = i % DIRS
            if line: r = await fs.cli(line(d), authority=who(1))
            elif "cat" in name: r = await fs.read(f"/docs/d{d}/f7.md", authority=who(1))
            else: r = await fs.grep("needle", paths=(f"/docs/d{d}",), authority=who(1))
            assert r.success, r.errors
            wall.append((time.perf_counter() - t) * 1000)
        print(f"{kind:8} {name:24} wall p50 {pct(wall,.5):7.1f} ms  p95 {pct(wall,.95):7.1f} ms  cpu {1000*(time.process_time()-cpu0)/n:7.1f} ms")
    await fs.close()
asyncio.run(main())
