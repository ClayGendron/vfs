"""SQLite steps of one lexical search after N of 10,000 readable files are overwritten and posted by a partial pass.

    uv run python overwritecost.py            # 0, 1,000 and 10,000 overwrites, both ways of reading
    uv run python overwritecost.py 100        # one count

One file of 10,001 holds the query's term. bob reads the folder by a grant, or because everyone reads the store.
A step is an instruction of SQLite's engine, counted to the hundred by its progress handler.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from typing import Any

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
FILES, TICK, PAGE = 10_000, 100, 2_000
ticks = 0


def tick() -> int:
    global ticks
    ticks += 1
    return 0


def body(n: int, word: str) -> Entry:
    return Entry(path=Path(f"/team/d{n % 50:02}/f{n:05}.txt"), content=f"gamma {word} w{n}\n")


async def put(storage: DatabaseStorage, entries: list[Entry]) -> None:
    for start in range(0, len(entries), PAGE):
        written = await storage.write(entries=entries[start : start + PAGE], parents=True, authority=SYSTEM)
        assert written.success, written.errors[:2]


async def measure(reads_by: str, overwritten: int) -> None:
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp()}/store.db")
    try:
        spread = range(0, FILES, FILES // overwritten) if overwritten else ()
        everyone = "read" if reads_by == "everyone" else "none"
        assert (await storage.set_posture(path=Path("/"), posture=everyone, authority=SYSTEM)).success

        @event.listens_for(storage._host.engine.sync_engine, "connect")
        def meter(connection: Any, _record: Any) -> None:
            connection.run_async(lambda driver: driver.set_progress_handler(tick, TICK))

        await storage._host.engine.dispose()
        if reads_by == "grant":
            granted = await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)
            assert granted.success
        await put(storage, [Entry(path=Path("/team/v.txt"), content="alpha beta\n")])
        await put(storage, [body(n, "first") for n in range(FILES)])
        assert (await storage.rebuild()).success
        await put(storage, [body(n, "second") for n in spread])
        assert (await storage.refresh()).success
        await storage._host.settle_statistics()
        await storage.search(query="alpha", limit=10, authority=BOB)
        before = ticks
        found = await storage.search(query="alpha", limit=10, authority=BOB)
        steps = (ticks - before) * TICK
        print(f"reads by {reads_by}: {overwritten} overwritten, {len(found.rows)} row, {steps:,} steps", flush=True)
    finally:
        await storage.close()


async def main(counts: list[int]) -> None:
    for reads_by in ("grant", "everyone"):
        for overwritten in counts:
            await measure(reads_by, overwritten)


asyncio.run(main([int(count) for count in sys.argv[1:]] or [0, 1_000, 10_000]))
