"""What a word costs through vfs's exec, first and later, on the installed wasiverse. Clock readings, research only."""
import asyncio, statistics, sys, time
import wasiverse
from tests.support.caller_files import ANN, SYSTEM, granted
from vfs import AsyncVirtualFileSystem

RUNS = [
    ("jq", "/bin/jq", ["-n", "1"]),
    ("awk", "/bin/awk", ["BEGIN{print 1}"]),
    ("perl", "/bin/perl", ["-e", "print 1"]),
    ("node", "/bin/node", ["-e", "console.log(1)"]),
    ("sqlite3", "/bin/sqlite3", [":memory:", "select 1"]),
    ("python3 print(1)", "/bin/python3", ["-c", "print(1)"]),
    ("python3 import pandas", "/bin/python3", ["-c", "import pandas; print(1)"]),
]

async def gap_watch(stop, worst):
    last = time.perf_counter()
    while not stop.is_set():
        await asyncio.sleep(0.001)
        now = time.perf_counter(); worst[0] = max(worst[0], now - last - 0.001); last = now

async def main():
    print("wasiverse", wasiverse.__version__)
    fs = AsyncVirtualFileSystem(python_image=sys.argv[1])
    assert (await fs.mkdir("/work", authority=ANN)).success
    await granted(fs, work="read_write", bin="read")
    t = time.perf_counter(); r = await fs.cli("echo hi", cwd="/work", authority=ANN); print(f"first shell line: {(time.perf_counter()-t)*1000:.0f} ms, exit {r.exit_code}")
    for name, path, args in RUNS:
        t = time.perf_counter(); r = await fs.exec(path, args, cwd="/work", authority=ANN); first = (time.perf_counter() - t) * 1000
        later = []
        for _ in range(7):
            t = time.perf_counter(); r = await fs.exec(path, args, cwd="/work", authority=ANN); later.append((time.perf_counter() - t) * 1000)
        print(f"{name}: first {first:.0f} ms, later median {statistics.median(later):.1f} ms ({min(later):.1f} to {max(later):.1f}), exit {r.exit_code}, out {r.stdout!r}, errors {len(r.errors)}")
    stop = asyncio.Event(); worst = [0.0]; w = asyncio.create_task(gap_watch(stop, worst))
    t = time.perf_counter()
    rs = await asyncio.gather(*(fs.exec("/bin/python3", ["-c", "print(1)"], cwd="/work", authority=ANN) for _ in range(4)))
    took = time.perf_counter() - t; stop.set(); await w
    print(f"four python3 at once: {took*1000:.0f} ms, exits {[r.exit_code for r in rs]}, longest gap of the event loop {worst[0]*1000:.0f} ms")
    t = time.perf_counter(); r = await fs.cli("echo '{\"a\": 1}' | jq .a | awk '{print $1 + 1}'", cwd="/work", authority=ANN)
    print(f"a line of two words: {(time.perf_counter()-t)*1000:.0f} ms, {r.stdout!r}")
    await fs.close()
asyncio.run(main())
