"""What one image of Python with every bundled package costs to make, load, fork and hold.

    timeout 100 <python with wasiverse 0.1.0> -I <this file> <store> <cache> <scratch folder>

Clock readings are research and bind no test. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from wasiverse import MemorySource, Mount, Snapshot, Wasiverse

W = Wasiverse(sys.argv[1], cache_dir=sys.argv[2])
JOB = (
    "import pandas as pd, numpy as np; n=%d\n"
    "pd.DataFrame({'r': np.random.randint(0, 50, n), 'a': np.random.rand(n)}).to_csv('/tmp/o.csv')\n"
    "d = pd.read_csv('/tmp/o.csv'); print(len(d.merge(d.groupby('r').a.sum().reset_index(), on='r')))"
)


def held_mib() -> int:
    for line in open("/proc/self/smaps_rollup"):
        if line.startswith("Private_Dirty"):
            return int(line.split()[1]) >> 10
    return 0


async def timed(label: str, work) -> None:
    gaps, done = [], asyncio.Event()

    async def tick() -> None:
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(0.002)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(tick())
    start = time.perf_counter()
    result = await work
    wall = time.perf_counter() - start
    done.set()
    await ticker
    first = result[0] if isinstance(result, list) else result
    print(
        f"{label}: {wall:.2f} s, longest gap of the event loop {max(gaps) * 1000:.0f} ms, exit {first.exit_code}, "
        f"fuel {first.fuel_used:,}, peak memory {first.peak_memory_bytes >> 20} MiB"
    )


async def main() -> None:
    images = {}
    for name, packages in (("numpy and pandas", ("numpy", "pandas")), ("every package", True)):
        start = time.perf_counter()
        made = W.make_snapshot("python", packages=packages, root=True)
        making = time.perf_counter() - start
        path = os.path.join(sys.argv[3], name.replace(" ", "-") + ".image")
        made.save(path)
        start = time.perf_counter()
        images[name] = Snapshot.load(path)
        print(
            f"image of {name}: made in {making:.1f} s, {made.origin.memory_bytes:,} bytes of memory, "
            f"{os.path.getsize(path):,} on disk, loaded in {time.perf_counter() - start:.2f} s"
        )
    for name, image in {"no image": None, **images}.items():
        for code in ("print(1)", "import pandas; print(1)"):

            def run(code: str = code, image: Snapshot | None = image):
                return W.run_async("python3", ["-c", code], snapshot=image)

            await run()
            await timed(f"{name}, {code!r}", run())
        await timed(f"{name}, 8 at once", eight(image))
    every = images["every package"]
    for mib in (200, 256, 512):
        for rows in (100_000, 300_000):
            try:
                done = await W.run_async(
                    "python3", ["-c", JOB % rows], snapshot=every, root=True, max_memory_bytes=mib << 20
                )
                last = (done.stderr.decode().strip().splitlines() or [""])[-1]
                print(
                    f"{rows:,} rows at {mib} MiB: exit {done.exit_code}, peak {done.peak_memory_bytes >> 20} MiB {last}"
                )
            except ValueError as error:
                print(f"{rows:,} rows at {mib} MiB: ValueError, {error}")
    base = held_mib()
    sessions = [W.open_session("python", snapshot=every) for _ in range(6)]
    print(f"a live session held open: {(held_mib() - base) / 6:.0f} MiB each")
    code = "import random, uuid, os; print(random.random(), uuid.uuid4().hex[:8], os.urandom(3).hex())"
    print("two forks draw", [s.run(code).stdout.decode().strip() for s in sessions[:2]])
    sessions[0].run("x = 41")
    print(
        "a session keeps a name:",
        sessions[0].run("print(x + 1)").stdout,
        "and another has none:",
        sessions[1].run("x").exit_code,
    )
    stopped = sessions[0].run("while True: pass", timeout_s=0.5)
    print("a turn stopped by its time limit:", stopped.stopped, "| the session:", sessions[0].ended_reason)
    for session in sessions:
        session.close()
    files = MemorySource({"pyarrow.py": b"print('a stored pyarrow.py ran')\nraise ImportError"})
    for name, image in (("no image", None), ("every package", every)):
        mounts = [Mount(files, "/work")]
        done = await W.run_async(
            "python3", ["-c", "import pandas"], mounts=mounts, cwd="/work", local_imports=True, snapshot=image
        )
        print(f"import pandas beside a stored pyarrow.py, {name}: {done.stdout!r}")


async def eight(image: Snapshot | None) -> list:
    return await asyncio.gather(*[W.run_async("python3", ["-c", "print(1)"], snapshot=image) for _ in range(8)])


asyncio.run(main())
