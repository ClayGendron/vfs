"""Probe: how long each way of writing one flush holds the event loop, on the real kernel store over a SQLite file.

Run from the repository root:

    PYTHONPATH=src python agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-thirty-days/probes/probe_flush_forms.py

Three forms write the same rows of the stand-in table of ``probe_call_rows.py``:

- ``upsert_rows``: the store's multi-row ``INSERT … ON CONFLICT DO NOTHING``, compiled for each flush;
- ``insert_rows``: the store's bulk insert, compiled once and run by the driver's own executemany;
- one row a statement with ``ON CONFLICT DO NOTHING``, compiled once and run by the driver's executemany.

For each form and each flush size it prints the median time of a commit and the median of the longest
pause a second task on the same loop saw while the commit ran. Every figure is a memo figure.
"""

from __future__ import annotations

import asyncio
import random
import statistics
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from probe_call_rows import calls, metadata, row
from sqlalchemy import bindparam
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from vfs import AsyncVirtualFileSystem, SQLiteStorage

SIZES = (1, 16, 64, 256, 1024)
REPEATS = 5
TICK = 0.0005


async def paused(work) -> tuple[float, float]:  # noqa: ANN001
    """Run *work* and return its time and the longest pause of a task that sleeps ``TICK`` beside it, in ms."""
    gaps: list[float] = [0.0]
    done = asyncio.Event()

    async def beat() -> None:
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(TICK)
            current = time.perf_counter()
            gaps.append(current - last - TICK)
            last = current

    task = asyncio.create_task(beat())
    await asyncio.sleep(0)
    began = time.perf_counter()
    await work()
    took = time.perf_counter() - began
    done.set()
    await task
    return took * 1000, max(gaps) * 1000


async def main() -> None:
    rng = random.Random(20261205)
    now = datetime.now(UTC)
    with tempfile.TemporaryDirectory() as folder:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(Path(folder) / "knowledge.db")))
        store = fs._kernel_store

        async def make(transaction) -> None:  # noqa: ANN001
            await (await transaction.connection()).run_sync(metadata.create_all)

        await store.commit(make)
        names = [column.name for column in calls.c]
        single = sqlite_insert(calls).values({name: bindparam(name) for name in names})
        single = single.on_conflict_do_nothing(index_elements=["call_id"])

        async def by_upsert(transaction, rows) -> None:  # noqa: ANN001
            await store.upsert_rows(transaction, calls, rows, key=("call_id",), update=())

        async def by_insert(transaction, rows) -> None:  # noqa: ANN001
            await store.insert_rows(transaction, calls, rows)

        async def by_single(transaction, rows) -> None:  # noqa: ANN001
            await transaction.execute(single, rows)

        forms = {"upsert_rows": by_upsert, "insert_rows": by_insert, "one row a statement, executemany": by_single}
        print(f"{'form':<34}{'rows':>6}{'commit ms':>12}{'loop pause ms':>15}")
        for name, form in forms.items():
            for size in SIZES:
                times, pauses = [], []
                for _ in range(REPEATS):
                    rows = [row(rng, now) for _ in range(size)]

                    async def work(rows=rows, form=form) -> None:
                        await store.commit(lambda transaction: form(transaction, rows))

                    took, pause = await paused(work)
                    times.append(took)
                    pauses.append(pause)
                print(f"{name:<34}{size:>6}{statistics.median(times):>12.1f}{statistics.median(pauses):>15.1f}")
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
