"""Probe G: 10,000 files of 4 KiB written by the replace routine, five ways of leaving the event loop.

Run from the checkout: uv run python <this file> <scratch directory>
Reports the hops taken, the wall time and the longest stall a 1 ms ticker on the loop saw. The clock
is read here because this is a bench; nothing in it belongs in a test.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import time

from vfs.offload import OFFLOAD_WORKERS, call_offloaded, offload_pool

ROOT = sys.argv[1]
FILES = 10_000
BODY = os.urandom(4096)
SYNC = True


def replace(path: str, body: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=os.path.dirname(path))
    with os.fdopen(fd, "wb") as handle:
        handle.write(body)
        handle.flush()
        if SYNC:
            os.fsync(handle.fileno())
    os.replace(tmp, path)


def paths(name: str) -> list[str]:
    base = os.path.join(ROOT, name)
    shutil.rmtree(base, ignore_errors=True)
    for d in range(100):
        os.makedirs(os.path.join(base, f"d{d:02d}"))
    return [os.path.join(base, f"d{i % 100:02d}", f"f{i:05d}.txt") for i in range(FILES)]


async def ticker(stalls: list[float], stop: asyncio.Event) -> None:
    last = time.perf_counter()
    while not stop.is_set():
        await asyncio.sleep(0.001)
        now = time.perf_counter()
        stalls.append(now - last - 0.001)
        last = now


async def measured(label: str, name: str, runner) -> None:
    targets = paths(name)  # made before the ticker starts, so the setup is not counted as a stall
    stalls: list[float] = []
    stop = asyncio.Event()
    tick = asyncio.create_task(ticker(stalls, stop))
    await asyncio.sleep(0.01)
    start = time.perf_counter()
    hops = await runner(targets)
    wall = time.perf_counter() - start
    stop.set()
    await tick
    print(f"  {label}: hops={hops} wall={wall:.2f}s longest loop stall={max(stalls) * 1000:.1f}ms")


async def inline(targets: list[str]) -> int:
    for path in targets:
        replace(path, BODY)
    return 0


async def hop_each_in_turn(targets: list[str]) -> int:
    pool = offload_pool()
    for path in targets:
        await call_offloaded(pool, lambda path=path: replace(path, BODY))
    return len(targets)


async def hop_each_at_once(targets: list[str]) -> int:
    pool = offload_pool()
    await asyncio.gather(*(call_offloaded(pool, lambda path=path: replace(path, BODY)) for path in targets))
    return len(targets)


async def one_hop(targets: list[str]) -> int:
    await call_offloaded(offload_pool(), lambda: [replace(path, BODY) for path in targets])
    return 1


def chunked_hops(size: int, wide: int):
    async def run(targets: list[str]) -> int:
        pool = offload_pool()
        chunks = [targets[i : i + size] for i in range(0, len(targets), size)]
        gate = asyncio.Semaphore(wide)

        async def one(chunk: list[str]) -> None:
            async with gate:
                await call_offloaded(pool, lambda: [replace(path, BODY) for path in chunk])

        await asyncio.gather(*(one(chunk) for chunk in chunks))
        return len(chunks)

    return run


async def main() -> None:
    global SYNC
    print(f"pool width {OFFLOAD_WORKERS}; {FILES} files of {len(BODY)} bytes in 100 directories")
    for SYNC in (False, True):
        print(f"# fsync of each file: {SYNC}")
        await measured("on the loop, no hop", "inline", inline)
        await measured("one hop a file, one after another", "each", hop_each_in_turn)
        await measured("one hop a file, all submitted at once", "gather", hop_each_at_once)
        await measured("one hop for the batch", "one", one_hop)
        await measured("chunks of 256 files, one thread", "c1", chunked_hops(256, 1))
        await measured(f"chunks of 256 files, {OFFLOAD_WORKERS} threads", "cw", chunked_hops(256, OFFLOAD_WORKERS))
    shutil.rmtree(ROOT, ignore_errors=True)


asyncio.run(main())
