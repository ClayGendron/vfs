"""What asyncio.timeout does with four kinds of coroutine a policy can be.

Run with any Python 3.11 or later: python <this file>.
"""

from __future__ import annotations

import asyncio
import time


async def waits() -> str:
    await asyncio.Event().wait()
    return "returned"


async def holds_the_loop() -> str:
    time.sleep(0.05)
    return "returned"


async def swallows() -> str:
    try:
        await asyncio.Event().wait()
    except BaseException:  # noqa: BLE001 - the probe swallows the cancellation on purpose
        return "returned"
    return "unreached"


async def asked(name: str, body: object) -> None:
    scope = asyncio.timeout(0.01)
    try:
        async with scope:
            outcome = await body  # type: ignore[misc]
        print(f"{name}: {outcome}, expired {scope.expired()}")
    except TimeoutError:
        print(f"{name}: TimeoutError, expired {scope.expired()}")


async def cancelled_by_the_caller() -> None:
    task = asyncio.create_task(asked("cancelled by its caller", waits()))
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("cancelled by its caller: CancelledError reaches the caller")


async def main() -> None:
    await asked("waits past the limit", waits())
    await asked("holds the loop past the limit", holds_the_loop())
    await asked("catches the cancellation and returns", swallows())
    await cancelled_by_the_caller()


asyncio.run(main())
