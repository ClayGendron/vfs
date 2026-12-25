"""Whether a stop or its caller's cancellation is seen when both arrive, by the count of `cancelling()` before and after.

Run with: python <this file>, on each Python vfs supports that is at hand. No storage; prints states, never a time.
"""

import asyncio
import sys


class Stop(BaseException):
    """Stands for the signal of `interrupt`."""


def stopped_by(error: BaseException) -> bool:
    if isinstance(error, BaseExceptionGroup):
        return error.split(Stop)[1] is None
    return isinstance(error, Stop)


async def judge(policy, *, counted: bool, timeout: float = 30) -> str:
    """The part of `judge` that meets a stop, with the count compared or not."""
    task = asyncio.current_task()
    before = task.cancelling()
    try:
        async with asyncio.timeout(timeout) as scope:
            await policy()
    except BaseException as error:
        if scope.expired():
            return "timed out"
        if not stopped_by(error):
            raise
        if counted and task.cancelling() > before:
            raise asyncio.CancelledError from None
        return "stopped"
    return "allowed"


async def plain() -> None:
    await asyncio.sleep(0)
    raise Stop


async def asks_in_a_finally() -> None:
    try:
        await asyncio.Event().wait()
    finally:
        raise Stop


async def asks_in_a_group() -> None:
    async with asyncio.TaskGroup() as group:
        group.create_task(asks_in_a_finally())


async def stored_after(policy, counted: bool) -> str:
    """What the caller of a judged call sees, whose next await is the preview and then the store."""
    verdict = await judge(policy, counted=counted)
    for _ in range(2):
        await asyncio.sleep(0)
    return f"{verdict}, and the job is stored"


async def cancelled(policy, counted: bool) -> str:
    task = asyncio.create_task(stored_after(policy, counted))
    for _ in range(3):
        await asyncio.sleep(0)
    task.cancel()
    try:
        return await task
    except asyncio.CancelledError:
        return "cancelled, and nothing is stored"


async def in_a_cleanup(counted: bool) -> str:
    """A judged call a task makes while it cleans up after an earlier cancel."""
    told = []

    async def body() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            told.append(await judge(plain, counted=counted))

    task = asyncio.create_task(body())
    await asyncio.sleep(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return told[0] if told else "cancelled"


async def main() -> None:
    print("Python", ".".join(map(str, sys.version_info[:2])))
    for counted in (False, True):
        print(" the count compared" if counted else " the count not read")
        for policy in (plain, asks_in_a_finally, asks_in_a_group):
            if policy is not plain:
                print(f"  {policy.__name__}, its caller cancelled: {await cancelled(policy, counted)}")
        print(f"  in the cleanup of a cancelled task: {await in_a_cleanup(counted)}")
        print(
            f"  a stop raised once the timeout has passed: {await judge(asks_in_a_finally, counted=counted, timeout=0)}"
        )


asyncio.run(main())
