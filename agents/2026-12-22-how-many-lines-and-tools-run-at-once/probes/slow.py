"""N agents that each start a tool which waits 2 s on something outside, then think 4 s: by shell line or by exec."""
import sys; from lib import *
async def main():
    how, name, n, lines, places = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]); NAP, THINK, SECS = 2.0, 4.0, 14.0
    fs = await make("postgres", lines=lines, places=places); rng = random.Random(3); lat, bad = [], 0; base = rss(); t0 = time.perf_counter(); end = t0 + SECS
    async def agent(k):
        nonlocal bad
        await asyncio.sleep(rng.random() * (NAP + THINK))
        while time.perf_counter() < end:
            t = time.perf_counter()
            r = await (fs.cli(f"{name} --seconds {NAP}", authority=who(k)) if how == "line" else fs.exec(f"/bin/{name}", arguments={"seconds": NAP}, authority=who(k)))
            lat.append(time.perf_counter() - t - NAP); bad += not r.success
            await asyncio.sleep(THINK * (0.5 + rng.random()))
    async with Sampler(fs) as s: await asyncio.gather(*(agent(k) for k in range(n)))
    print(f"{how:4} {name:7} {n:4} agents  slots shell {lines:3} tool {places:3}  added wait p50 {pct(lat,.5):5.2f} s  p95 {pct(lat,.95):5.2f} s  shell top {s.top(0):3} (+{s.top(1):3} waiting)  tool top {s.top(2):3} (+{s.top(3):3} waiting)  memory +{max(s.col(4))-base:3.0f} MB  failed {bad}")
    await fs.close()
asyncio.run(main())
