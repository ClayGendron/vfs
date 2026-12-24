"""Why SQLite writes slow down beside searches: the same writers alone, beside searches, and what holds the event loop.

    uv run python s6_who_blocks.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import cProfile
import os
import pstats
import random
import sys
import time

import kit
from corpus import document
from s4_prototype import opened


async def main(engine: str) -> None:
    storage, fs, provider = await opened(engine, "middle")
    provider.mu, provider.sigma = -7.0, 0.0
    out: dict = {"engine": engine, "runs": {}}
    count = 0

    async def session(label: str, writers: int, searchers: int, query: str, settled: bool = False) -> None:
        nonlocal count
        writes, searches, stalls = [], [], []
        ends = time.perf_counter() + 15

        async def write(k: int) -> None:
            nonlocal count
            rng = random.Random(k)
            while time.perf_counter() < ends:
                await asyncio.sleep(rng.expovariate(14 / writers))
                count += 1
                body = document(60_000 + count, 7)[1][:27_000]
                began = time.perf_counter()
                assert (await fs.write(path=f"/w/z{count}.md", content=body)).success
                writes.append(time.perf_counter() - began)

        async def search(k: int) -> None:
            rng = random.Random(50 + k)
            while time.perf_counter() < ends:
                await asyncio.sleep(rng.expovariate(1.0))
                began = time.perf_counter()
                assert (await fs.search(query)).success
                searches.append(time.perf_counter() - began)

        async def beat() -> None:
            while time.perf_counter() < ends:
                began = time.perf_counter()
                await asyncio.sleep(0.005)
                stalls.append(time.perf_counter() - began - 0.005)

        cpu, began = time.process_time(), time.perf_counter()
        await asyncio.gather(beat(), *(write(k) for k in range(writers)), *(search(k) for k in range(searchers)))
        spent = time.perf_counter() - began
        out["runs"][label] = {
            "writes": kit.spread(writes) if writes else None, "searches": kit.spread(searches) if searches else None,
            "loop stall": kit.spread(stalls), "process CPU, share of one core": round((time.process_time() - cpu) / spent, 2),
            "files written so far": count, "load": round(os.getloadavg()[0], 1),
        }  # fmt: skip
        print(label, out["runs"][label], flush=True)

    short, long = "lease heartbeat clock", document(20_003, 5)[1][60:140]
    await session("one search at a time, three words", 1, 0, short)
    for label, query in (("three words", short), ("one line", long)):
        took = []
        for _ in range(12):
            began = time.perf_counter()
            await fs.search(query)
            took.append(time.perf_counter() - began)
        out["runs"][f"a search alone, {label}"] = kit.spread(took)
        print(label, out["runs"][f"a search alone, {label}"])
    await session("eight writers, no search", 8, 0, short)
    await session("eight writers, two searchers of three words", 8, 2, short)
    await session("eight writers, two searchers of one line", 8, 2, long)
    profile = cProfile.Profile()
    profile.enable()
    for _ in range(3):
        await fs.search(long)
    profile.disable()
    pstats.Stats(profile).sort_stats("tottime").print_stats(12)
    await fs.close()
    kit.save(f"s6_{engine}", out)
    await kit.drop(engine)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
