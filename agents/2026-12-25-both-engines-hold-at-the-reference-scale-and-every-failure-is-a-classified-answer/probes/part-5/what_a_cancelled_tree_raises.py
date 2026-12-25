"""Which cancellation a verb over several mounts raises, by how many attempts are in hand and which ends last.

    timeout 280 uv run python what_a_cancelled_tree_raises.py

The first attempts of the call pass, none to five of them. The later ones are held, the caller is cancelled with a message,
and the held ones are let go in either order.
Prints how many runs raised the caller's message and how many raised another error.
"""

from __future__ import annotations

import asyncio
from collections import Counter

from one_wait import run_attempt, wait_out

from vfs import AsyncVirtualFileSystem, InMemoryStorage, base, listing
from vfs.listing import gather_settled
from vfs.storage.backends.database.attempts import run_out_of_reach
from vfs.storage.backends.database.core import EngineCore

real = EngineCore.with_retry


async def settled_with_its_callers_own_cancellation(coros):
    """``gather_settled`` as the spec decides it: a cancelled caller cancels every call, waits, and is raised its own."""
    tasks = [asyncio.ensure_future(coro) for coro in coros]

    def cancel_each(raised):
        for task in tasks:
            task.cancel(*raised.args)

    first = await wait_out(tasks, cancel_each) if tasks else None
    if first is None:
        return await gather_settled(tasks)
    for task in tasks:
        if not task.cancelled():
            task.exception()
    raise first


async def turns(n=30):
    for _ in range(n):
        await asyncio.sleep(0)


async def run(verb, mounts, order, skip):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
    for n in range(mounts):
        await fs.add_mount(InMemoryStorage(), f"/m{n}")
        await fs.write(path=f"/m{n}/a", content="needle")
    gates, holding, passed = [], True, 0

    async def with_retry(self, fn):
        async def held():
            nonlocal passed
            passed += 1
            if holding and passed > skip:
                gates.append(gate := asyncio.Event())
                await gate.wait()
            return await fn()

        return await real(self, held)

    EngineCore.with_retry = with_retry
    try:
        calls = {"tree": lambda: fs.tree("/"), "grep": lambda: fs.grep("needle"), "ls": lambda: fs.ls("/")}
        task = asyncio.ensure_future(calls[verb]())
        for _ in range(25):
            # A round trip that is no gate is let end, so the call has gone as far as its held attempts let it.
            await asyncio.sleep(0.01)
        if task.done():
            return "ended before the cancellation"
        in_hand = len(gates)
        task.cancel("mine")
        await turns()
        holding = False
        for place in order:
            if place < len(gates):
                gates[place].set()
                await turns()
        for gate in gates:
            gate.set()
        try:
            await task
            raised = "nothing"
        except asyncio.CancelledError as error:
            raised = f"CancelledError{error.args}"
    finally:
        EngineCore.with_retry = real
        await fs.close()
    return in_hand, raised


async def main(rule):
    print(rule)
    for verb in ("tree", "grep"):
        orders = [(0, 1, 2), (2, 1, 0)]
        runs = [await run(verb, 2, order, skip) for order in orders for skip in range(6)]
        print(f"{verb:4} over 2 mounts: (attempts in hand, raised) ->", dict(Counter(runs)))


async def two_cancellers(gathering, waits):
    """A caller of two held attempts that swallows the first cancellation: what it sees, and how it ends."""
    landed, seen = asyncio.Event(), []

    async def call():
        try:
            await gathering([waits(landed.wait), waits(landed.wait)])
        except asyncio.CancelledError as error:
            seen.append(error.args)
        await turns()

    task = asyncio.ensure_future(call())
    await turns()
    for name in ("a", "b"):
        task.cancel(name)
        await turns()
    landed.set()
    await asyncio.wait({task})
    print("two attempts gathered; cancel a, cancel b:", seen, "cancelled" if task.cancelled() else "returned")


asyncio.run(main("today"))
asyncio.run(two_cancellers(gather_settled, run_out_of_reach))
for module in (base, listing):
    module.gather_settled = settled_with_its_callers_own_cancellation
asyncio.run(main("the cancellation of the caller raised"))
asyncio.run(two_cancellers(settled_with_its_callers_own_cancellation, run_attempt))
