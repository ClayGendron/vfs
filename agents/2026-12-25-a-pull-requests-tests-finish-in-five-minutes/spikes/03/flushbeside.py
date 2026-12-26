"""The flush that begins last before the claim waits at its start until the claim commits, then stays open 50 ms.

This is a flush whose BEGIN lost SQLite's writer to the claim. TELL says which rows it carries.
"""

import asyncio, os, sys, time
from vfs.kernel_store.behind import TASK_NAME
from vfs.kernel_store.store import KernelStore
from vfs.kernel_store import claims

T0 = time.monotonic()
claimed = None
HOLD = float(os.environ.get("HOLD", "0.5"))


def say(*a):
    if os.environ.get("TELL"):
        print(f"[{(time.monotonic() - T0) * 1000:8.1f}ms]", *a, file=sys.stderr, flush=True)


_flush = KernelStore._flush


async def flush(self, groups, at_close):
    global claimed
    said = [(k.name, [(r.get("verb"), r.get("path") or r.get("target")) for r in rows]) for k, rows in groups]
    say("flush asks", said)
    if at_close is None:
        claimed = claimed or asyncio.Event()
        if not claimed.is_set():
            try:
                await asyncio.wait_for(claimed.wait(), HOLD)
            except TimeoutError:
                say("  no claim came; the flush goes on")
            else:
                say("  the claim is committed; the flush begins")
    return await _flush(self, groups, at_close)


KernelStore._flush = flush
_kind = KernelStore._write_kind


async def kind(self, *a, **k):
    r = await _kind(self, *a, **k)
    if claimed is not None and claimed.is_set():
        await asyncio.sleep(0.05)
    return r


KernelStore._write_kind = kind
import vfs.kernel_store as ks, vfs.mcp_servers.call as call
import vfs.mcp_servers, sys as _s

own = claims.claim_call if hasattr(claims, "claim_call") else None
NAME = next(
    n
    for n in vars(claims)
    if n != "settle_claim"
    and getattr(vars(claims)[n], "__module__", "") == claims.__name__
    and asyncio.iscoroutinefunction(vars(claims)[n])
)
_own = vars(claims)[NAME]


async def claim(*a, **k):
    global claimed
    r = await _own(*a, **k)
    claimed = claimed or asyncio.Event()
    claimed.set()
    say("claim committed")
    await asyncio.sleep(0.02)
    return r


for m in list(_s.modules.values()):
    if getattr(m, "__name__", "").startswith("vfs") and vars(m).get(NAME) is _own:
        setattr(m, NAME, claim)
