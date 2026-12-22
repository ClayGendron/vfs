"""What another program meets while stored modules compile, where wasiverse 0.1.0 has one worker or two.

    timeout 60 <python with wasiverse 0.1.0> -I <this file> <processors> <compiles>

wasiverse makes one worker for each processor that `os.cpu_count` reports, at most 8, so the count is set before it is
imported. Some modules compile at once. Beside them a small program, compiled before, is started with a deadline of 1 s, and
again and cancelled after 1 s. It has no memory of its own, so it runs under the 4 GiB of address space this process is
held to, where a program of the catalogue reserves more. The readings are of one machine and bind no test.
"""

from __future__ import annotations

import asyncio
import os
import resource
import sys
import time
from pathlib import Path

PROCESSORS, COMPILES = int(sys.argv[1]), int(sys.argv[2])
os.cpu_count = lambda: PROCESSORS
sys.path.insert(0, str(Path(__file__).parent))
resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))

import small_wasm_modules as w
from wasiverse import Wasiverse

WV = Wasiverse()


async def main() -> None:
    small = w.module([("", "", [], b"")], memory=None)
    await WV.run_wasm_async(small, ["warm"])
    began = time.perf_counter()
    done = await WV.run_wasm_async(small, ["s"])
    print(f"{PROCESSORS} processors, {COMPILES} compiles. The small program alone: exit {done.exit_code} in {time.perf_counter() - began:.2f} s")
    began = time.perf_counter()

    async def compile_one(number: int) -> None:
        await WV.run_wasm_async(w.many_small(70_000, w.custom("n", os.urandom(16))), ["m"])
        print(f"  compile {number} ended at {time.perf_counter() - began:.2f} s")

    async def with_a_deadline() -> None:
        await asyncio.sleep(0.2)
        done = await WV.run_wasm_async(small, ["s"], timeout_s=1)
        print(f"  the small program with 1 s: exit {done.exit_code}, stopped {done.stopped}, answered at {time.perf_counter() - began:.2f} s")

    async def cancelled() -> None:
        await asyncio.sleep(0.2)
        try:
            async with asyncio.timeout(1):
                await WV.run_wasm_async(small, ["s"])
        except TimeoutError:
            print(f"  the small program cancelled at 1.20 s: its task ended at {time.perf_counter() - began:.2f} s")

    await asyncio.gather(*(compile_one(n) for n in range(COMPILES)), with_a_deadline(), cancelled())


asyncio.run(main())
