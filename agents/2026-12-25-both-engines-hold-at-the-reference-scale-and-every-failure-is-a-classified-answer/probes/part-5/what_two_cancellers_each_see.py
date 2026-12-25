"""What each of two cancellers sees when both land inside one wait, under the rule of today and two others.

    timeout 60 uv run python what_two_cancellers_each_see.py
    PYTHONPATH=<site-packages of the project> timeout 60 python3.11 what_two_cancellers_each_see.py

``plain`` is a bare await, whose answer is the measure. ``today`` is the wait of attempts.py at 0b0dbfda, copied. ``owed``
raises the same cancellation as today and gives one other to the caller's next suspended await, unless somebody took a
cancellation back in between. It waits in a shielded scope after the first cancellation. Prints outcomes and counts only.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import sys
from importlib.metadata import version

import anyio

WAKES = 0


async def today(task):
    global WAKES
    kept = []
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError as raised:
            WAKES += 1
            if all(raised.args != one.args for one in kept):
                kept.append(raised)
    if not kept:
        return task.result()
    first = next((one for one in kept if one.args), kept[0])
    for one, later in itertools.pairwise([first, *(one for one in kept if one is not first)]):
        one.__context__ = later
    raise first


async def owed(task):
    global WAKES
    kept = []

    async def wait():
        global WAKES
        while not task.done():
            try:
                await asyncio.wait({task})
            except asyncio.CancelledError as raised:
                WAKES += 1
                kept.append(raised)
                return

    await wait()
    if not kept:
        return task.result()
    while not task.done():
        with anyio.CancelScope(shield=True):
            await wait()
    first = next((one for one in kept if one.args), kept[0])
    later = next((one for one in kept if one is not first and (one.args != first.args or not one.args)), None)
    if later is not None:
        caller, count = asyncio.current_task(), asyncio.current_task().cancelling()

        def deliver():
            if not caller.done() and caller.cancelling() >= count:
                caller.uncancel()
                caller.cancel(*later.args)

        asyncio.get_running_loop().call_soon(deliver)
    raise first


async def plain(task):
    await asyncio.sleep(3600)


async def attempt(rule, landed):
    """One wait that ends after both cancellers have landed."""
    done = asyncio.ensure_future(landed.wait())
    try:
        await rule(done)
    finally:
        done.cancel()


async def turns(n=6):
    for _ in range(n):
        await asyncio.sleep(0)


async def run(rule, body, script):
    """Run *body* as a task; *script* cancels it. The answer is what the body noted and how the task ended."""
    notes, landed, handles = [], asyncio.Event(), {}
    task = asyncio.ensure_future(body(rule, landed, notes, handles))
    await turns()
    await script(task, handles)
    await turns()
    landed.set()
    done, _ = await asyncio.wait({task}, timeout=5)
    if not done:
        task.cancel()
        return [*notes, "HUNG"]
    if task.cancelled():
        ended = "cancelled"
    else:
        ended = repr(task.exception()) if task.exception() else "returned"
    return [*notes, ended]


async def swallows(rule, landed, notes, handles):
    """A caller that catches the first cancellation and goes on."""
    try:
        await attempt(rule, landed)
    except asyncio.CancelledError as e:
        notes.append(f"first{e.args}")
    try:
        await turns(8)
    except asyncio.CancelledError as e:
        notes.append(f"second{e.args}")
        raise


async def scope_inside(rule, landed, notes, handles):
    with anyio.CancelScope() as handles["scope"]:
        await attempt(rule, landed)
    notes.append("past the scope")
    await turns(8)


async def scope_in_except(rule, landed, notes, handles):
    with anyio.CancelScope() as handles["scope"]:
        try:
            raise ValueError
        except ValueError:
            await attempt(rule, landed)
    notes.append("past the scope")
    await turns(8)


async def limit_around_scope(rule, landed, notes, handles):
    try:
        async with asyncio.timeout(None) as handles["limit"]:
            with anyio.CancelScope() as handles["scope"]:
                await attempt(rule, landed)
            notes.append("past the scope")
            await turns(8)
    except TimeoutError:
        notes.append("TimeoutError")
    await turns(8)
    notes.append("went on")


async def scope_around_limit(rule, landed, notes, handles):
    with anyio.CancelScope() as handles["scope"]:
        try:
            async with asyncio.timeout(None) as handles["limit"]:
                await attempt(rule, landed)
        except TimeoutError:
            notes.append("TimeoutError")
        await turns(8)
        notes.append("went on inside")
    await turns(8)
    notes.append("went on")


def act(*names):
    async def script(task, handles):
        for name in names:
            if name == "limit":
                # Under a plain await the scope has already ended the limit's block, so there is nothing left to end.
                with contextlib.suppress(RuntimeError):
                    handles["limit"].reschedule(asyncio.get_running_loop().time())
            elif name == "scope":
                handles["scope"].cancel()
            else:
                task.cancel(*([name] if name != "-" else []))
            await turns()

    return script


CASES = [
    ("caller swallows; cancel a, cancel b", swallows, ("a", "b")),
    ("caller swallows; cancel -, cancel -", swallows, ("-", "-")),
    ("scope inside; cancel -, scope", scope_inside, ("-", "scope")),
    ("scope inside; scope, cancel -", scope_inside, ("scope", "-")),
    ("scope inside; cancel a, scope", scope_inside, ("a", "scope")),
    ("scope inside; scope alone", scope_inside, ("scope",)),
    ("scope in except; cancel a, scope", scope_in_except, ("a", "scope")),
    ("scope in except; scope, cancel a", scope_in_except, ("scope", "a")),
    ("limit around scope; limit, scope", limit_around_scope, ("limit", "scope")),
    ("limit around scope; scope, limit", limit_around_scope, ("scope", "limit")),
    ("scope around limit; limit, scope", scope_around_limit, ("limit", "scope")),
    ("scope around limit; scope, limit", scope_around_limit, ("scope", "limit")),
]


async def main():
    global WAKES
    print(f"python {sys.version.split()[0]}, anyio {version('anyio')}")
    for name, body, acts in CASES:
        print(name)
        for rule in (plain, today, owed):
            print(f"    {rule.__name__:6}", await run(rule, body, act(*acts)))
    print("cancellations taken by one wait of 1,000 turns under a cancelled scope")
    for rule in (today, owed):
        WAKES = 0

        async def held(rule=rule):
            with anyio.CancelScope() as scope:
                asyncio.get_running_loop().call_soon(scope.cancel)
                await rule(asyncio.ensure_future(turns(1000)))

        await held()
        print(f"    {rule.__name__:6}", WAKES)


asyncio.run(main())
