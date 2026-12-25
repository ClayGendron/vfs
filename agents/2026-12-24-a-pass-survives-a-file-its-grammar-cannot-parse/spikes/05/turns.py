"""Whether a write that waits behind a pass on SQLite gets its turn between two slices. ``PYTHONPATH=CHECKOUT .../python turns.py [SECONDS] [PAUSE]``.

Each slice holds one file and its split is made to take SECONDS, so the writer is held that long, slice after slice. PAUSE is
a wait between two slices, with no transaction open.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import time

import vfs.storage.backends.database.indexing as indexing
import vfs.storage.backends.database.maintenance as maintenance
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.backend import DatabaseStorage

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
PAUSE = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
real, slices = indexing._assess_and_split, [0]


def slow(*given: object) -> object:
    slices[0] += 1
    time.sleep(SECONDS)
    return real(*given)


real_adopt = indexing.ChunkCursor.adopt


def adopt(cursor: indexing.ChunkCursor) -> None:
    """Runs between two slices' transactions; it blocks the loop, which the waiting write's own thread does not need."""
    real_adopt(cursor)
    time.sleep(PAUSE)


async def main() -> None:
    indexing.ChunkCursor.adopt = adopt
    indexing._assess_and_split, indexing.CHUNK_SLICE_BYTES = slow, 1
    with tempfile.TemporaryDirectory() as made:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{made}/a.db")
        body = "x = 1\n" * 500
        assert (await storage.write(entries=[Entry(path=Path(f"/f{n}.py"), content=body) for n in range(10)])).success
        rebuild = asyncio.create_task(storage.rebuild())
        for n in range(3):
            await asyncio.sleep(SECONDS / 3)
            began, at = slices[0], time.perf_counter()
            wrote = await storage.write(entries=[Entry(path=Path(f"/new{n}.txt"), content="hello there")])
            print(f"write {n}: ok {wrote.success} {[str(e.kind) for e in wrote.errors]}, waited {time.perf_counter() - at:.1f} s, slices {began} -> {slices[0]}", flush=True)
        print("rebuild", (await rebuild).success, "slices", slices[0])
        await storage.close()


asyncio.run(main())
