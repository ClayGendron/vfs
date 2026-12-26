"""Move the product's background work: LATE names what waits MS before it starts (and, for a flush, before its body
ends); EARLY=stats makes each write return only once the statistics pass it asked for has ended."""

import asyncio, functools, os
from vfs import base, manual_search
from vfs.kernel_store.behind import TASK_NAME, BehindWriter
from vfs.kernel_store.store import KernelStore
from vfs.mcp_servers import pool
from vfs.storage.backends.database.backend import DatabaseStorage
from vfs.storage.backends.database.engine import EngineHost

LATE = set(filter(None, os.environ.get("LATE", "").split(",")))
EARLY = set(filter(None, os.environ.get("EARLY", "").split(",")))
S = float(os.environ.get("MS", "20")) / 1000
_sleep = asyncio.sleep


def late(cls, name):
    own = getattr(cls, name)

    @functools.wraps(own)
    async def waits(*a, **k):
        await _sleep(S)
        return await own(*a, **k)

    setattr(cls, name, waits)


if "stats" in LATE:
    late(EngineHost, "_analysis_transaction")
if "inside" in LATE:
    late(EngineHost, "_reload_if_moved")
if "tools" in LATE:
    late(base.AsyncVirtualFileSystem, "_store_tools")
if "embed" in LATE:
    for c in vars(manual_search).values():
        if isinstance(c, type) and "_embed" in vars(c):
            late(c, "_embed")
if "pool" in LATE:
    for c in vars(pool).values():
        if isinstance(c, type):
            for n in ("_leave", "_run_open"):
                if n in vars(c):
                    late(c, n)
if "flush" in LATE:
    _tr = KernelStore._transact

    @functools.wraps(_tr)
    async def tr(self, fn, *, writer, at_close=None, **k):
        if writer and at_close is None and asyncio.current_task().get_name() == TASK_NAME:
            await _sleep(S)

            async def held(tx):
                r = await fn(tx)
                await _sleep(S)
                return r

            return await _tr(self, held, writer=writer, at_close=at_close, **k)
        return await _tr(self, fn, writer=writer, at_close=at_close, **k)

    KernelStore._transact = tr
if "stats" in EARLY:
    _m = DatabaseStorage._mutate if hasattr(DatabaseStorage, "_mutate") else None
    NAME = os.environ.get("RUNNER") or next(
        n
        for n, f in vars(DatabaseStorage).items()
        if asyncio.iscoroutinefunction(f) and "request_analysis" in f.__code__.co_names
    )
    own = getattr(DatabaseStorage, NAME)

    @functools.wraps(own)
    async def runner(self, *a, **k):
        r = await own(self, *a, **k)
        await self._host.settle_statistics()
        return r

    setattr(DatabaseStorage, NAME, runner)
