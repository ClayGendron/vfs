"""Price three ways to give a test a seeded file system: seed it by single writes, by one batch, or copy a file.

``uv run python copied_world.py`` prints the milliseconds each way takes to reach a file system that answers a
read, with its close. The copy is of a SQLite file one file system seeded and closed.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from vfs.base import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.storage.backends.sqlite import SQLiteStorage

ROUNDS = 40
FILES = [Entry(path=f"/work/d{n % 5}/f{n}.txt", content=f"line {n}\nmarks\n") for n in range(20)]


async def singly(folder: Path, n: int) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    for entry in FILES:
        assert (await fs.write(path=str(entry.path), content=entry.content, parents=True)).success
    return fs


async def batched(folder: Path, n: int) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(FILES, parents=True)).success
    return fs


async def copied(folder: Path, n: int) -> AsyncVirtualFileSystem:
    shutil.copy(folder / "seed.db", folder / f"{n}.db")
    return AsyncVirtualFileSystem(storage=SQLiteStorage(path=folder / f"{n}.db"), permissions="read_write")


async def timed(make: Callable[[Path, int], Awaitable[AsyncVirtualFileSystem]], folder: Path) -> float:
    started = time.perf_counter()
    for n in range(ROUNDS):
        fs = await make(folder, n)
        assert (await fs.read("/work/d1/f1.txt")).success
        await fs.close()
    return (time.perf_counter() - started) / ROUNDS * 1000


async def main() -> None:
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        seed = AsyncVirtualFileSystem(storage=SQLiteStorage(path=folder / "seed.db"), permissions="read_write")
        assert (await seed.write(FILES, parents=True)).success
        await seed.close()
        for make in (singly, batched, copied):
            await timed(make, folder)
            print(f"{make.__name__:<8} {await timed(make, folder):6.1f} ms")


asyncio.run(main())
