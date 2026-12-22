"""N agents that send one call, then think. Half the calls are shell lines, half are plain verbs. Shell slots in use and waits."""
import sys; from lib import *
async def main():
    n, lines, think, secs = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
    fs = await make("postgres", lines=lines); rng = random.Random(2); lat, bad = {"line": [], "verb": []}, 0; end = time.perf_counter() + secs; cpu0 = time.process_time(); t0 = time.perf_counter()
    async def agent(k):
        nonlocal bad
        await asyncio.sleep(rng.random() * think)
        while time.perf_counter() < end:
            d = rng.randrange(DIRS); t = time.perf_counter()
            if rng.random() < .5: kind = "line"; r = await fs.cli(LINES[rng.choice(["echo", "read", "read", "search", "loop"])](d), authority=who(k))
            else: kind = "verb"; r = await (fs.read(f"/docs/d{d}/f3.md", authority=who(k)) if rng.random() < .7 else fs.grep("needle", paths=(f"/docs/d{d}",), authority=who(k)))
            lat[kind].append((time.perf_counter() - t) * 1000); bad += not r.success
            pause = min(rng.expovariate(1 / think), 4 * think)
            if time.perf_counter() + pause > end: return
            await asyncio.sleep(pause)
    async with Sampler(fs) as s: await asyncio.gather(*(agent(k) for k in range(n)))
    el = time.perf_counter() - t0; c = len(lat["line"]) + len(lat["verb"])
    print(f"{n:4} agents  {c/el:5.1f} calls/s  shell slots in use: mean {s.mean(0):5.2f} top {s.top(0):3} of {lines}, most waiting {s.top(1):3}  line p50 {pct(lat['line'],.5):5.0f} p95 {pct(lat['line'],.95):5.0f} ms  verb p95 {pct(lat['verb'],.95):5.0f} ms  cores {(time.process_time()-cpu0)/el:4.2f}  failed {bad}")
    await fs.close()
asyncio.run(main())
