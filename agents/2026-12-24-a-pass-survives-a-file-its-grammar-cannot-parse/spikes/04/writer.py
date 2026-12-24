"""How long one write waits on SQLite while a pass splits a stalled body: the split runs inside the writer's transaction."""

import asyncio
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "01"))
from hostile import PROSE  # noqa: E402

from vfs import AsyncVirtualFileSystem  # noqa: E402
from vfs.storage.backends.database.backend import DatabaseStorage  # noqa: E402
import vfs.storage.backends.database.indexing as indexing  # noqa: E402


async def main() -> None:
    with tempfile.TemporaryDirectory() as made:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{made}/a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        await fs.write(path="/stall.lua", content=PROSE * (255_000 // len(PROSE)))
        inside, real = asyncio.Event(), indexing._assess_and_split
        loop, spent = asyncio.get_running_loop(), []

        def split(*args):
            loop.call_soon_threadsafe(inside.set)
            at = time.perf_counter()
            try:
                return real(*args)
            finally:
                spent.append(time.perf_counter() - at)

        indexing._assess_and_split = split
        running = asyncio.create_task(storage.rebuild())
        done, _ = await asyncio.wait({running, asyncio.create_task(inside.wait())}, timeout=30, return_when=asyncio.FIRST_COMPLETED)
        if not inside.is_set():
            raise SystemExit(repr(running.result()))
        at = time.perf_counter()
        answer = await fs.write(path="/b.txt", content="x")
        waited = time.perf_counter() - at
        read = running.done()
        await running
        print(f"split {spent[0]:.1f} s; a write begun during it waited {waited:.1f} s, success={answer.success}, {[str(e)[:90] for e in answer.errors]}, pass done before it returned: {read}")
        await fs.close()


asyncio.run(main())
