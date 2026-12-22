"""Agents whose shell lines start Python, JavaScript or Perl, each call in a new session, beside four callers of plain reads."""
import sys; sys.path[:0] = [sys.argv[1]]
from lib import *
import wasiverse
open("/proc/self/oom_score_adj", "w").write("1000")
SNAPS, name, n, lines, think, secs = sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), float(sys.argv[6]), float(sys.argv[7])
AT_ONCE = int(sys.argv[8]) if len(sys.argv) > 8 else 0
p, root, code = {"js": ("js", False, "let s=0; for (let i=0;i<20000;i++) s+=i%7; console.log(s)"), "perl": ("perl", False, "my $s=0; $s+=$_%7 for 0..20000; print $s"),
    "py-stdlib": ("python", False, "import json; print(sum(i%7 for i in range(20000)))"), "py-all": ("python", True, "import pandas as pd; print(pd.Series(range(20000)).mod(7).sum())")}[name]
W = wasiverse.Wasiverse(); snap = wasiverse.Snapshot.load(f"{SNAPS}/{name}.snap"); gate = threading.Semaphore(AT_ONCE or 1000)
import queue
KEEP = os.environ.get("KEEP"); kept = queue.LifoQueue()
if KEEP and p != "python": code = "{" + code + "}"
import contextlib, traceback
@contextlib.contextmanager
def shown():
    try: yield
    except Exception: traceback.print_exc(limit=3); raise
@tool(deadline=60.0)
def code_run(source: str) -> str:
    """Run a short program in a new session opened from the snapshot."""
    with gate, shown():
        s = kept.get() if KEEP else W.open_session(p, snapshot=snap, root=root); r = s.run(source)
        kept.put(s) if KEEP else s.close()
    if r.exit_code != 0: print(repr(r)[:600], flush=True)
    return r.stdout.decode()
def free(): return int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1]) / 1024
def guard():
    while True:
        time.sleep(.005)
        if free() < 1500: print("STOPPED: the machine ran short of memory", flush=True); os._exit(3)
async def main():
    fs = await make("postgres", lines=lines); fs.add_tool(code_run)
    for _ in range(n if KEEP else 0): kept.put(W.open_session(p, snapshot=snap, root=root))
    threading.Thread(target=guard, daemon=True).start()
    line = f"code_run '{code}'"; r = await fs.cli(line, authority=who(0)); assert r.success and r.exit_code == 0, (r.errors, r.stderr, r.stdout)
    base = rss(); rng = random.Random(3); lat, reads, bad = [], [], 0; end = time.perf_counter() + secs; cpu0, t0 = time.process_time(), time.perf_counter()
    async def agent(k):
        nonlocal bad
        if think: await asyncio.sleep(rng.random() * think)
        while time.perf_counter() < end:
            t = time.perf_counter(); r = await fs.cli(line, authority=who(k)); lat.append((time.perf_counter() - t) * 1000); bad += r.exit_code != 0
            if think:
                pause = min(rng.expovariate(1 / think), 4 * think)
                if time.perf_counter() + pause > end: return
                await asyncio.sleep(pause)
    async def reader(k):
        while time.perf_counter() < end:
            t = time.perf_counter(); r = await fs.read(f"/docs/d{rng.randrange(DIRS)}/f3.md", authority=who(k)); reads.append((time.perf_counter() - t) * 1000); assert r.success
            await asyncio.sleep(0.1)
    async with Sampler(fs) as s: await asyncio.gather(*(agent(k) for k in range(n)), *(reader(100 + k) for k in range(4)))
    el = time.perf_counter() - t0
    print(f"{'kept ' if KEEP else ''}{name:10}{n:4} agents think {think:g}s, {lines:3} slots{f', {AT_ONCE} at once' if AT_ONCE else ''}: {len(lat)/el:6.1f} calls/s  line p50 {pct(lat,.5):6.0f} p95 {pct(lat,.95):6.0f} ms  slots mean {s.mean(0):5.2f} top {s.top(0):2} waiting {s.top(1):2}  read p50 {pct(reads,.5):4.0f} p95 {pct(reads,.95):4.0f} ms  +{max(s.col(4))-base:5.0f} MB  cores {(time.process_time()-cpu0)/el:4.2f}  failed {bad}", flush=True)
    os._exit(0)
asyncio.run(main())
