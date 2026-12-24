"""What the chunk rows add to a write: statements, COPYs, WAL bytes and seconds, on both engines, no embedder.

    uv run python s2_chunk_rows.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections import Counter

from common import ChunkOnWrite, Meter, body_of, corpus, entries_of, flush_stats, save, storage_on, summary, wal_bytes

SINGLES = 35


async def timed_write(storage, entries, on_write):
    began, cpu = time.perf_counter(), time.process_time()
    if on_write is not None:
        await asyncio.to_thread(on_write.prepare, entries)
    split = time.process_time() - cpu
    answer = await storage.write(entries=entries, parents=True)
    assert answer.success, answer.errors
    return time.perf_counter() - began, split, time.process_time() - cpu


async def measure(engine: str, mode: str) -> dict:
    out: dict = {}
    async with storage_on(engine) as storage:
        meter = Meter(storage)
        seed = entries_of([("/w/a/seed.md", "a seed body\n"), ("/w/b/seed.md", "a seed body\n")])
        guard = ChunkOnWrite(storage, links=mode == "chunk_and_links") if mode != "today" else None
        if guard:
            guard.__enter__()
            guard.prepare(seed)
        await storage.write(entries=seed, parents=True)
        for label, size in (("4KB", 4096), ("100KB", 100 * 1024)):
            for verb in ("create", "overwrite"):
                times, splits, cpus = [], [], []
                wal = None
                for i in range(SINGLES):
                    at = i * 7 + (1000 if verb == "overwrite" else 0)
                    entries = entries_of([(f"/w/a/{label}-{i}.md", f"<!-- {verb} {i} -->\n" + body_of(size, ".md", at))])
                    if i == 5 and engine == "postgres":
                        await flush_stats(storage)
                        wal = await wal_bytes()
                    meter.reset()
                    total, split, cpu = await timed_write(storage, entries, guard)
                    times.append(total)
                    cpus.append(cpu)
                    splits.append(split)
                if engine == "postgres":
                    await flush_stats(storage)
                    wal = (await wal_bytes() - wal) // (SINGLES - 5)
                out[f"{verb} {label}"] = summary(times[5:]) | {
                    "split_cpu_ms": summary(splits[5:])["p50_ms"], "all_cpu_ms": summary(cpus[5:])["p50_ms"]} | meter.counts() | {
                    "wal_bytes_per_write": wal
                }
        for count in (100, 10_000):
            entries = entries_of(corpus(count, seed=count))
            if engine == "postgres":
                await flush_stats(storage)
                wal = await wal_bytes()
            meter.reset()
            total, split, cpu = await timed_write(storage, entries, guard)
            shapes = Counter(s.split(" (")[0][:70] for s in meter.statements)
            out[f"batch {count}"] = {"s": round(total, 3), "split_cpu_s": round(split, 3), "all_cpu_s": round(cpu, 3), **meter.counts()}
            if engine == "postgres":
                await flush_stats(storage)
                out[f"batch {count}"]["wal_bytes"] = await wal_bytes() - wal
                out[f"batch {count}"]["copied"] = dict(sum((Counter({t: n}) for t, n in meter.copies), Counter()))
            else:
                out[f"batch {count}"]["file_bytes"] = sum(
                    f.stat().st_size for f in __import__("pathlib").Path(storage.engine.url.database).parent.glob(
                        os.path.basename(storage.engine.url.database) + "*")
                )  # fmt: skip
            out[f"batch {count}"]["top"] = shapes.most_common(6)
        if guard:
            guard.__exit__()
    return out


async def main() -> None:
    engine = sys.argv[1]
    save(f"s2_chunk_rows_{engine}", {mode: await measure(engine, mode) for mode in ("today", "chunk", "chunk_and_links")})


asyncio.run(main())
