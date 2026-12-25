"""What decision 14's register rests on: a first touch overtaken by a close, a connection collected open, and the URLs.

    timeout 300 uv run python what_the_register_of_shared_memory_rests_on.py

The register here is a stand-in: a claim before the first statement of first touch, and a release after the dispose.
"""

from __future__ import annotations

import asyncio
import gc
import warnings

from sqlalchemy.engine import make_url
from sqlalchemy.util import asbool

from vfs.models import Entry
from vfs.storage.backends.database.backend import DatabaseStorage
from vfs.storage.backends.database.closing import StorageClosed
from vfs.storage.backends.database.drivers import _memory_read_as_file, lives_in_one_connection
from vfs.storage.backends.database.engine import EngineHost

NAMED = "sqlite+aiosqlite:///file:{}?mode=memory&cache=shared&uri=true"
URLS = [
    "sqlite+aiosqlite:///file::memory:?cache=shared&uri=true",
    NAMED.format("named"),
    "sqlite+aiosqlite:///file:/plain?vfs=memdb&uri=true",
    "sqlite+aiosqlite:///file:/both?vfs=memdb&cache=shared&uri=true",
    "sqlite+aiosqlite:///:memory:",
    "sqlite+aiosqlite:////tmp/a_file.db?cache=shared&uri=true",
]


def said(answer: object) -> str:
    return "served" if answer.success else answer.errors[0].message


def file(path: str) -> dict:
    return {"entries": [Entry(path=path, content="x")]}


async def overtaken(*, guarded: bool) -> None:
    """Two first calls at once, the first held before its first statement, and a close."""
    register: dict[str, EngineHost] = {}
    first_touch, close = EngineHost._first_touch, EngineHost.close
    entered = []

    async def claiming(host: EngineHost) -> object:
        entered.append("shut" if host._gate.is_shut else "open")
        if guarded and host._gate.is_shut:
            raise StorageClosed
        register.setdefault("name", host)
        return await first_touch(host)

    async def releasing(host: EngineHost) -> None:
        await close(host)
        if register.get("name") is host:
            del register["name"]

    EngineHost._first_touch, EngineHost.close = claiming, releasing
    try:
        storage = DatabaseStorage(url=NAMED.format(f"overtaken_{guarded}"))
        host = storage._host
        reached, let_go = asyncio.Event(), asyncio.Event()
        settings = host.apply_file_settings

        async def held() -> None:
            reached.set()
            await let_go.wait()
            await settings()

        host.apply_file_settings = held
        calls = [asyncio.create_task(storage.ls(path="/")) for _ in range(2)]
        await reached.wait()
        await asyncio.sleep(0)
        await storage.close()
        after_close = "name" in register
        let_go.set()
        answers = [said(answer) for answer in await asyncio.gather(*calls)]
    finally:
        EngineHost._first_touch, EngineHost.close = first_touch, close
    print(f"the gate asked before the claim: {guarded}")
    print(f"  the gate as each first touch began: {entered}")
    print(f"  the name is held after the close: {after_close}, and after both calls ended: {'name' in register}")
    print(f"  the answers: {answers}")


async def collected_open() -> None:
    """The warnings of a storage that is dropped with its connection open, and then collected."""
    storage = DatabaseStorage(url=NAMED.format("collected"))
    assert (await storage.write(**file("/a.txt"))).success
    await storage._host.settle_statistics()
    del storage
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        gc.collect()
    print("a storage dropped with its connection open, collected:", sorted({w.category.__name__ for w in seen}))


async def two_storages(url: str) -> str:
    one, two = DatabaseStorage(url=url), DatabaseStorage(url=url)
    answers = []
    try:
        for storage, name in ((one, "a"), (two, "b")):
            answers.append(await asyncio.gather(*(storage.write(**file(f"/{name}{i}.txt")) for i in range(4))))
    finally:
        await one.close()
        await two.close()
    return ", ".join(f"{sum(a.success for a in some)} of 4 served" for some in answers)


async def main() -> None:
    gc.disable()
    await overtaken(guarded=False)
    await overtaken(guarded=True)
    await collected_open()
    for text in URLS:
        url = make_url(text)
        alone, read_as_file = lives_in_one_connection(url), _memory_read_as_file(url)
        shared = asbool(url.query.get("uri", False)) and url.query.get("cache") == "shared"
        print(f"{text.removeprefix('sqlite+aiosqlite:///')}")
        print(f"  lives_in_one_connection {alone}, _memory_read_as_file {read_as_file}, shared cache {bool(shared)}")
        print(f"  in the register: {url.database if shared and (alone or read_as_file) else None}")
        if "a_file" not in text:
            print(f"  two storages, one after the other: {await two_storages(text)}")


if __name__ == "__main__":
    asyncio.run(main())
