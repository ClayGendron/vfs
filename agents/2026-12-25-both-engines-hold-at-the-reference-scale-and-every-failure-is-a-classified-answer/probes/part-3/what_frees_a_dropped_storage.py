"""What ends when a SQLite storage is dropped with no close, and what a second one on its shared-memory name gets.

    timeout 300 uv run python what_frees_a_dropped_storage.py

Automatic garbage collection is off throughout, so only a reference that goes, or a call of ``gc.collect``, frees.
"""

from __future__ import annotations

import asyncio
import gc
import weakref

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.models import Entry
from vfs.storage.backends.database.backend import DatabaseStorage

ME = {"authority": Authority.system()}


def url(name: str) -> str:
    return f"sqlite+aiosqlite:///file:{name}?mode=memory&cache=shared&uri=true"


def file(name: str) -> dict:
    return {"entries": [Entry(path=name, content="x")]}


def state(ref: weakref.ref) -> str:
    return "gone" if ref() is None else "alive"


async def dropped(name: str, *, used: bool, mounted: bool) -> None:
    storage = DatabaseStorage(url=url(name))
    kept, host = weakref.ref(storage), weakref.ref(storage._host)
    if mounted:
        fs = AsyncVirtualFileSystem(storage=storage)
        await fs.write(**file("/a.txt"), **ME)
        del fs
    elif used:
        assert (await storage.write(**file("/a.txt"))).success
    del storage
    await asyncio.sleep(0.2)
    print(f"{name}: used={used} mounted={mounted}: storage {state(kept)}, host {state(host)}", end="")
    second = DatabaseStorage(url=url(name))
    answer = await second.write(**file("/b.txt"))
    seen = await second.ls(path="/")
    print(f"; before a collection the second writes: {answer.success}, and lists {[str(e.path) for e in seen.rows]}", end="")
    gc.collect()
    await asyncio.sleep(0.2)
    print(f"; after a collection: storage {state(kept)}, host {state(host)}")
    again = await second.write(**file("/c.txt"))
    print(f"    the second still writes: {again.success}")
    await second.close()


async def collected_first(name: str, *, settled: bool) -> None:
    """The order decision 14 has: one collection, and the second storage opens at once.

    With *settled* the statistics pass that the write started has ended before the drop; without it, it still runs.
    """
    storage = DatabaseStorage(url=url(name))
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(**file("/a.txt"), **ME)).success
    if settled:
        await storage._host.settle_statistics()
    host = weakref.ref(storage._host)
    running = storage._host._analysis is not None and not storage._host._analysis.done()
    del fs, storage
    gc.collect()
    print(f"{name}: a pass runs: {running}; host {state(host)} after one collection", end="")
    second = DatabaseStorage(url=url(name))
    answer = await second.write(**file("/b.txt"))
    said = "served" if answer.success else answer.errors[0].message
    print(f"; the second's write: {said}, and it lists {[str(e.path) for e in (await second.ls(path='/')).rows]}")
    await second.close()


async def main() -> None:
    gc.disable()
    await dropped("never_used", used=False, mounted=False)
    await dropped("used", used=True, mounted=False)
    await dropped("mounted", used=True, mounted=True)
    await collected_first("dropped_in_a_pass", settled=False)
    await collected_first("dropped_after_the_pass", settled=True)


if __name__ == "__main__":
    asyncio.run(main())
