"""64 callers that never pause, over a mix of short lines: throughput, latency, memory and loop lag by shell slots."""
import sys; from lib import *
async def main():
    kind, lines, callers, secs = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
    fs = await make(kind, lines=lines); lat, bad = [], 0; base = rss(); names = ["echo", "read", "read", "search", "loop"]; rng = random.Random(1)
    end = time.perf_counter() + secs; cpu0 = time.process_time(); t0 = time.perf_counter()
    async def caller(n):
        nonlocal bad
        while time.perf_counter() < end:
            t = time.perf_counter(); r = await fs.cli(LINES[rng.choice(names)](rng.randrange(DIRS)), authority=who(n))
            lat.append((time.perf_counter() - t) * 1000); bad += not r.success
    async with Sampler(fs) as s: await asyncio.gather(*(caller(n) for n in range(callers)))
    el = time.perf_counter() - t0
    print(f"{kind} slots {lines:4}  {len(lat)/el:6.1f} lines/s  p50 {pct(lat,.5):6.0f} ms  p95 {pct(lat,.95):6.0f} ms  in use {s.mean(0):5.1f}  cores {(time.process_time()-cpu0)/el:4.2f}  memory +{max(s.col(4))-base:4.0f} MB  loop lag p95 {pct(s.lag,.95):4.0f} ms  failed {bad}")
    await fs.close()
asyncio.run(main())
