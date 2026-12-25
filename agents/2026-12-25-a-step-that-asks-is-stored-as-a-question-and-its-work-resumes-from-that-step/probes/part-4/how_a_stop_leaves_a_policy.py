"""How a BaseException raised as a stop leaves the ordinary shapes a policy's body has, and what swallows it.

Run with: uv run python <this file>. No storage; prints type names, never a time.
"""

import asyncio
from contextvars import ContextVar


class Stop(BaseException):
    """Stands for the private signal `interrupt` raises."""


ASKING: ContextVar[dict | None] = ContextVar("asking", default=None)


async def ask() -> bool:
    ctx = ASKING.get()
    if ctx is None or ctx["closed"]:
        raise RuntimeError("awaited outside a policy")
    ctx["raised"] += 1
    raise Stop


async def plain():
    return await ask()


async def except_exception():
    try:
        return await ask()
    except Exception:
        return "allowed"


async def bare_except():
    try:
        return await ask()
    except BaseException:
        return "allowed"


async def finally_returns():
    try:
        await ask()
    finally:
        return "allowed"


async def gathered():
    return await asyncio.gather(ask(), asyncio.sleep(0))


async def gathered_kept():
    return await asyncio.gather(ask(), return_exceptions=True)


async def grouped():
    async with asyncio.TaskGroup() as group:
        group.create_task(ask())


async def grouped_beside_a_fault():
    async def fault():
        raise ValueError("x")

    async with asyncio.TaskGroup() as group:
        group.create_task(ask())
        group.create_task(fault())


async def waited():
    return await asyncio.wait_for(ask(), 5)


async def own_timeout():
    async with asyncio.timeout(5):
        return await ask()


async def raises_after():
    try:
        await ask()
    except BaseException:
        raise ValueError("after")


async def leaves_a_task():
    async def later():
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        await ask()

    LEFT.append(asyncio.create_task(later()))
    return "allowed"


LEFT: list[asyncio.Task] = []


def named(error: BaseException) -> str:
    if isinstance(error, BaseExceptionGroup):
        return f"{type(error).__name__}[{', '.join(named(one) for one in error.exceptions)}]"
    return type(error).__name__


async def main() -> None:
    for body in (
        plain, except_exception, bare_except, finally_returns, gathered, gathered_kept, grouped,
        grouped_beside_a_fault, waited, own_timeout, raises_after, leaves_a_task,
    ):  # fmt: skip
        ctx = {"closed": False, "raised": 0}
        token = ASKING.set(ctx)
        try:
            async with asyncio.timeout(10):
                told = f"returned {await body()!r}"
        except BaseException as error:
            told = f"{named(error)}; an Exception: {isinstance(error, Exception)}"
        finally:
            ctx["closed"] = True
            ASKING.reset(token)
        print(f"{body.__name__}: {told}; stops raised: {ctx['raised']}")
    done = await asyncio.gather(*LEFT, return_exceptions=True)
    print("a task the policy left, asking after it ended:", [named(one) for one in done])


asyncio.run(main())
