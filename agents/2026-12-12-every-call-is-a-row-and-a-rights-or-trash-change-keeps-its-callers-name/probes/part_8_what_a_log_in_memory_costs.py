"""What a call log kept in a private SQLite database in memory costs.

Run from the repository root:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_8_what_a_log_in_memory_costs.py``

It times the first touch of a kernel store in memory, the making of part 5's two tables and five indexes, a
flush of 1,024 calls and a flush of one call, and reads the bytes the database holds for each call with no text.

The clock is read here because this is a probe, and no test asserts on it.
"""

import asyncio
import os
import random
import statistics
import sys
import time
from datetime import timedelta

sys.path.insert(0, ".")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import part_5_what_the_subjects_and_the_lookups_cost as p5
from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from vfs.kernel_store.store import KernelStore
from vfs.storage.protocol import RecordPlace


async def main():
    touches = []
    for _ in range(9):
        store = KernelStore(RecordPlace.in_memory())
        began = time.perf_counter()
        await store.ensure_ready()
        touches.append((time.perf_counter() - began) * 1000)
        await store.close()
    print(
        f"first touch of a kernel store in memory: median {statistics.median(touches):.1f} ms, longest {max(touches):.1f} ms"
    )
    layout = p5.LAYOUTS[-1]
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    metadata = MetaData()
    calls, subjects = p5.tables(metadata, layout)
    began = time.perf_counter()
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    print(f"the two tables and five indexes made in memory: {(time.perf_counter() - began) * 1000:.1f} ms")
    rng = random.Random(8)
    times = []
    total = 0
    for n in range(100):
        rows, srows = p5.make_rows(1024, p5.START + timedelta(seconds=51 * n), timedelta(seconds=51), rng, layout)
        times.append(await p5.flush(engine, calls, subjects, rows, srows))
        total += 1024
    async with engine.connect() as conn:
        pages = (await conn.execute(text("PRAGMA page_count"))).scalar_one()
        size = (await conn.execute(text("PRAGMA page_size"))).scalar_one()
    print(f"a flush of 1,024 calls in memory: median {statistics.median(times):.0f} ms; first {times[0]:.0f} ms")
    print(f"{total:,} calls with no text take {pages * size / 1e6:.0f} MB, {pages * size / total:.0f} bytes a call")
    single = []
    for n in range(30):
        rows, srows = p5.make_rows(1, p5.START + timedelta(days=30, seconds=n), timedelta(seconds=1), rng, layout)
        single.append(await p5.flush(engine, calls, subjects, rows, srows))
    print(f"a flush of one call in memory: median {statistics.median(single):.2f} ms")
    await engine.dispose()


asyncio.run(main())
