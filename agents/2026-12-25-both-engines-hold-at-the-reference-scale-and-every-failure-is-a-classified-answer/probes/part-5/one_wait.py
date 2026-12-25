"""The one wait that an attempt and a gathering share, as the spec decides it. A model; nothing here runs by itself."""

from __future__ import annotations

import asyncio

import anyio


async def wait_out(tasks, cancelled):
    """Wait for every task through each cancellation of the caller; the one to raise, or None. Another is owed to it."""
    kept = []

    async def wait():
        while any(not task.done() for task in tasks):
            try:
                await asyncio.wait(tasks)
            except asyncio.CancelledError as raised:
                kept.append(raised)
                cancelled(raised)
                return

    await wait()
    if not kept:
        return None
    while any(not task.done() for task in tasks):
        # Shielded, so that a scope that is already cancelled does not wake the wait at every turn of the loop.
        with anyio.CancelScope(shield=True):
            await wait()
    first = next((one for one in kept if one.args), kept[0])
    later = next((one for one in kept if one is not first and (one.args != first.args or not one.args)), None)
    if later is not None:
        caller = asyncio.current_task()
        count = caller.cancelling()

        def deliver():
            if not caller.done() and caller.cancelling() >= count:
                caller.uncancel()
                caller.cancel(*later.args)

        asyncio.get_running_loop().call_soon(deliver)
    return first


async def run_attempt(attempt):
    task = asyncio.ensure_future(attempt())
    first = await wait_out([task], lambda raised: None)
    if first is None:
        return task.result()
    if not task.cancelled():
        task.exception()
    raise first
