"""N agents: half run a tool that runs a line, half run a line that runs a tool, then think. Answers lost at an 8 s deadline."""
import sys; from lib import *
async def main():
    label, n, lines, places, think = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5])
    fs = await make("postgres", lines=lines, places=places, deadline_ms=8000); rng = random.Random(4); lat, bad = [], 0; t0 = time.perf_counter(); end = t0 + 10; stuck = 0
    async def agent(k):
        nonlocal bad
        await asyncio.sleep(rng.random() * think)
        while time.perf_counter() < end:
            t = time.perf_counter()
            r = await (fs.exec("/bin/outer", authority=who(k)) if rng.random() < .5 else fs.cli("napper --seconds 0.3", authority=who(k)))
            lat.append(time.perf_counter() - t); bad += r.exit_code == 124
            await asyncio.sleep(think * (0.5 + rng.random()))
    async with Sampler(fs) as s: await asyncio.gather(*(agent(k) for k in range(n)))
    both = sum(1 for r in s.rows if r[0] >= lines and r[1] and r[2] >= places and r[3]) / len(s.rows)
    print(f"{label:8} {n:4} agents  slots shell {lines:3} tool {places:3}  {len(lat)/(time.perf_counter()-t0):5.1f} calls/s  timed out {bad:3} of {len(lat):4} ({100*bad/len(lat):4.1f}%)  p50 {pct(lat,.5):5.2f} s  p95 {pct(lat,.95):5.2f} s  time with both limits full {100*both:3.0f}%")
    await fs.close()
asyncio.run(main())
