"""Plant the fault: the claim returns with its row inserted and its transaction still open for 200 ms."""

import asyncio, sys
from vfs.kernel_store import claims
from vfs.kernel_store.store import KernelStore
import vfs, vfs.mcp_servers.call

NAME = next(
    n
    for n, f in vars(claims).items()
    if n != "settle_claim" and getattr(f, "__module__", "") == claims.__name__ and asyncio.iscoroutinefunction(f)
)
own = vars(claims)[NAME]
KEEP = set()


async def claim(store, **k):
    inserted = asyncio.Event()
    real = store._transact

    async def tr(fn, **kw):
        async def held(tx):
            r = await fn(tx)
            inserted.set()
            await asyncio.sleep(0.2)
            return r

        return await real(held, **kw)

    store._transact = tr
    t = asyncio.create_task(own(store, **k))
    KEEP.add(t)
    await inserted.wait()
    del store._transact


for m in list(sys.modules.values()):
    if getattr(m, "__name__", "").startswith("vfs") and vars(m).get(NAME) is own:
        setattr(m, NAME, claim)
