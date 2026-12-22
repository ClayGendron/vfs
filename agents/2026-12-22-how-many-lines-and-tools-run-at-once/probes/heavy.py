"""What the shell limit protects. 'mem': every line holds about 14 MB of text. 'verbs': 8 readers beside 64 callers that send lines without a pause."""
import sys; from lib import *
async def main():
    what, lines, pool = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 0; fs = await make("postgres", lines=lines, engine={"pool_size": pool} if pool else None); base = rss(); lat, reads = [], []; end = time.perf_counter() + 8; rng = random.Random(5); bad = 0
    async def shell(k):
        nonlocal bad
        while time.perf_counter() < end:
            line = "x=$(seq 1 2000000); echo ${#x}" if what == "mem" else LINES[rng.choice(["echo", "read", "read", "search", "loop"])](rng.randrange(DIRS))
            r = await fs.cli(line, authority=who(k)); lat.append(1); bad += not r.success
    async def reader(k):
        while time.perf_counter() < end:
            t = time.perf_counter(); r = await fs.read(f"/docs/d{rng.randrange(DIRS)}/f3.md", authority=who(k)); reads.append((time.perf_counter() - t) * 1000); assert r.success
            await asyncio.sleep(0.05)
    async with Sampler(fs) as s: await asyncio.gather(*(shell(k) for k in range(64)), *((reader(k) for k in range(8)) if what == "verbs" else ()))
    print(f"{what:5} slots {lines:3}  lines done {len(lat):4} failed {bad}  memory +{max(s.col(4))-base:5.0f} MB  plain read p50 {pct(reads,.5):4.0f} ms p95 {pct(reads,.95):4.0f} ms  loop lag p95 {pct(s.lag,.95):3.0f} ms")
    await fs.close()
asyncio.run(main())
