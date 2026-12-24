"""The longest gap of the event loop while a stored module compiles and while it runs from the cache, by its size, and whether
other work of the loop and of wasiverse's workers goes on beside a compile.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 90 <python with wasiverse 0.1.0> -I <this file>

The readings are of one machine with other work on it, and bind no test.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import small_wasm_modules as w
from wasiverse import Wasiverse

WV = Wasiverse()


async def gap(run: Awaitable[object]) -> tuple[float, float]:
    """The longest time between two turns of a ticking task while *run* is awaited, and the run's own time."""
    longest, going = 0.0, True

    async def tick() -> None:
        nonlocal longest
        last = time.perf_counter()
        while going:
            await asyncio.sleep(0.001)
            now = time.perf_counter()
            longest, last = max(longest, now - last), now

    ticking = asyncio.create_task(tick())
    await asyncio.sleep(0.01)
    began = time.perf_counter()
    await run
    took = time.perf_counter() - began
    going = False
    await ticking
    return longest * 1000, took


async def main() -> None:
    print("nothing but the ticking task: longest gap %.1f ms over %.2f s" % await gap(asyncio.sleep(2)))
    for megabytes in (1, 4, 16):
        # One custom section carries the size, so the compile is small and what is timed is the copy and the hash.
        padded = w.returns(w.custom("pad", bytes(megabytes << 20)))
        await WV.run_wasm_async(padded, ["m"])
        print(f"a cached run of {megabytes} MiB: longest gap %.1f ms over %.3f s" % await gap(WV.run_wasm_async(padded, ["m"])))
    busy = w.many_small(50_000)
    print(f"a compile of {len(busy):,} bytes: longest gap %.1f ms over %.2f s" % await gap(WV.run_wasm_async(busy, ["m"])))
    four = [w.many_small(20_000, w.custom("n", bytes([n]))) for n in range(4)]
    runs = asyncio.gather(*(WV.run_wasm_async(m, ["m"]) for m in four))
    print("four compiles at once: longest gap %.1f ms over %.2f s" % await gap(runs))

    began = time.perf_counter()
    compiling = asyncio.create_task(WV.run_wasm_async(w.many_small(50_001), ["m"]))
    await asyncio.sleep(0.1)
    asked = time.perf_counter()
    done = await WV.run_async("awk", ["BEGIN{print 1}"])
    print(f"awk beside a compile: exit {done.exit_code} in {time.perf_counter() - asked:.2f} s, the compile still going: {not compiling.done()}")
    await compiling
    print(f"  the compile ended at {time.perf_counter() - began:.2f} s")


asyncio.run(main())
