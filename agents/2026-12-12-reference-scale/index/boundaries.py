"""Inject interruptions and committed overwrites at the existing publish seams."""

from __future__ import annotations

import asyncio
import sys
import time
from typing import Any

import baseline
from sqlalchemy import select

from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage, indexing, seams

TARGET = "/target.txt"


class ProbeError(Exception):
    """A recoverable stop after one committed phase."""


async def state(store: DatabaseStorage) -> dict[str, Any]:
    tables = store._host.tables
    entry = tables.entry
    flags = select(entry.c.encoded, entry.c.chunked).where(entry.c.path == TARGET)
    async with store._host.session_factory() as session:
        base = await indexing.current_epoch(session, tables)
        live = await indexing.live_set(session, tables, base)
        epochs = tuple(
            (await session.execute(select(tables.gram_epochs.c.epoch).order_by(tables.gram_epochs.c.epoch))).scalars()
        )
        encoded, chunked = (await session.execute(flags)).one()
    return {"epochs": epochs, "live": live, "encoded": encoded, "chunked": chunked}


async def visibility(store: DatabaseStorage) -> dict[str, list[int]]:
    result = await store.read(path=Path(TARGET), authority=baseline.SYSTEM)
    assert result.success
    assert result.one().content == "winnerword"
    counts = {}
    for term in ("winnerword", "loserword", "firstword"):
        grep = await store.grep(pattern=term, authority=baseline.SYSTEM)
        search = await store.search(query=term, authority=baseline.SYSTEM)
        assert grep.success and search.success
        counts[term] = [len(grep.rows), len(search.rows)]
    return counts


async def race(op: str) -> None:
    async with baseline.fixture() as (store, meter):
        await baseline.write(store, [(TARGET, "firstword")])
        assert (await store.rebuild()).success
        await baseline.write(store, [(TARGET, "loserword")])

        async def rival() -> None:
            start = time.perf_counter()
            await baseline.write(store, [(TARGET, "winnerword")])
            baseline.emit("rival", op=op, seconds=round(time.perf_counter() - start, 5), hits=await visibility(store))

        with seams.installed(f"{op}:before-publish", rival):
            assert (await getattr(store, op)()).success
        baseline.emit("after_publish", op=op, hits=await visibility(store), **await state(store))
        await meter.measure("retry", store.refresh(), op=op)
        baseline.emit("after_refresh", op=op, hits=await visibility(store), **await state(store))


async def interrupt(op: str, boundary: str) -> None:
    key = f"{op}:{boundary}"
    async with baseline.fixture() as (store, meter):
        await baseline.fill(store, 127, False)
        await baseline.write(store, [(TARGET, "firstword")])
        assert (await store.rebuild()).success
        await baseline.write(store, [(TARGET, "winnerword")])

        async def stop() -> None:
            raise ProbeError

        try:
            with seams.installed(key, stop):
                await getattr(store, op)()
        except ProbeError:
            baseline.emit("stopped", key=key, hits=await visibility(store), **await state(store))
        else:
            raise AssertionError("seam not reached")
        await meter.measure("resumed", getattr(store, op)(), key=key)
        baseline.emit("resumed_state", key=key, **await state(store))
        await baseline.write(store, [(TARGET, "lastword")])
        await meter.measure("forced_fold", store.rebuild(), key=key)
        baseline.emit("forced_state", key=key, **await state(store))


async def main() -> None:
    baseline.ENGINE = sys.argv[1]
    for op in ("refresh", "rebuild"):
        await race(op)
        await interrupt(op, "before-publish")
    await interrupt("rebuild", "before-reclaim")


if __name__ == "__main__":
    asyncio.run(main())
