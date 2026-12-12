"""P12: which canceller is served when a scope inside and a canceller outside both cancel in one wait?

Four tests of tests/storage/test_cancelled_call.py fail on the pull request and pass on dev. The probe
runs their two shapes without the suite: a task cancelled from outside, and a time limit around the scope,
each with the scope cancelled second in the same wait. Each shape waits once on a plain await and once
through run_out_of_reach. Run it under the locked anyio and under the one dev locks to compare.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from importlib.metadata import version

import anyio

from vfs.storage.backends.database.attempts import run_out_of_reach

Wait = Callable[[asyncio.Event], Awaitable[object]]


async def turns() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def plain(release: asyncio.Event) -> object:
    return await release.wait()


async def out_of_reach(release: asyncio.Event) -> object:
    return await run_out_of_reach(release.wait)


async def cancelled_from_outside(wait: Wait) -> str:
    release = asyncio.Event()
    scopes: list[anyio.CancelScope] = []

    async def handler() -> str:
        with anyio.CancelScope() as scope:
            scopes.append(scope)
            await wait(release)
        await asyncio.sleep(0)
        task = asyncio.current_task()
        assert task is not None
        return f"ran on to its end, scope caught={scope.cancelled_caught}, cancelling()={task.cancelling()}"

    handled = asyncio.ensure_future(handler())
    await turns()
    handled.cancel()
    await turns()
    scopes[0].cancel()
    await turns()
    release.set()
    try:
        return await handled
    except BaseException as raised:
        return f"ended with {type(raised).__name__}"


async def time_limit_around_the_scope(wait: Wait) -> str:
    release = asyncio.Event()
    cancellers: list[Callable[[], object]] = []

    async def handler() -> str:
        async with asyncio.timeout(None) as limit:
            with anyio.CancelScope() as scope:
                cancellers.extend([lambda: limit.reschedule(0), scope.cancel])
                await wait(release)
            caught = scope.cancelled_caught
        task = asyncio.current_task()
        assert task is not None
        return f"ran on to its end, scope caught={caught}, limit expired={limit.expired()}, cancelling()={task.cancelling()}"

    handled = asyncio.ensure_future(handler())
    await turns()
    for cancel in cancellers:
        cancel()
        await turns()
    release.set()
    try:
        return await handled
    except BaseException as raised:
        return f"ended with {type(raised).__name__}"


async def main() -> None:
    print(f"anyio {version('anyio')}")
    for name, shape in (("cancelled from outside, then the scope", cancelled_from_outside), ("time limit, then the scope inside it", time_limit_around_the_scope)):
        for label, wait in (("plain await      ", plain), ("run_out_of_reach ", out_of_reach)):
            print(f"   {name}: {label}: {await shape(wait)}")


asyncio.run(main())
