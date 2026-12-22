"""What loading, checking and making the every-package image cost a process, and one load shared by two event loops.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 200 <python with wasiverse 0.1.0> -I <this file> <image file>

Clock readings are research and bind no test. Linux only. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future

from wasiverse import Snapshot, Wasiverse

W = Wasiverse()
MIB = 1 << 20
logging.basicConfig(stream=sys.stdout, format="    logged: %(name)s %(message)s")


def kept(file: str, key: str) -> int:
    """One figure of the process's memory, in MiB."""
    with open(f"/proc/self/{file}") as lines:
        return next(int(line.split()[1]) >> 10 for line in lines if line.startswith(key))


def started(work: Callable[[], Snapshot]) -> Future[Snapshot]:
    """The future of `work` on a thread made for it, marked running so that no waiter's cancel reaches it."""
    future: Future[Snapshot] = Future()
    future.set_running_or_notify_cancel()

    def body() -> None:
        try:
            future.set_result(work())
        except BaseException as error:
            future.set_exception(error)

    threading.Thread(target=body, name="vfs-python-image", daemon=True).start()
    return future


async def timed(label: str, work: Callable[[], object]) -> object:
    gaps, done = [0.0], asyncio.Event()

    async def tick() -> None:
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(0.002)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(tick())
    before = kept("smaps_rollup", "Private_Dirty")
    with open("/proc/self/clear_refs", "w") as marks:
        marks.write("5")
    start = time.perf_counter()
    answer = await asyncio.wrap_future(started(work))
    wall = time.perf_counter() - start
    done.set()
    await ticker
    print(
        f"{label}: {wall:.2f} s, longest gap of the loop {max(gaps) * 1000:.0f} ms, "
        f"at its peak {kept('status', 'VmHWM') - before} MiB more, "
        f"{kept('smaps_rollup', 'Private_Dirty') - before} MiB more after"
    )
    return answer


async def costs() -> None:
    await W.run_async("python3", ["-c", "1"])
    image = await timed("loading the saved image", lambda: Snapshot.load(sys.argv[1]))
    await timed("checking it", image.check)
    await timed("checking it again", image.check)
    del image
    made = await timed("making one", lambda: W.make_snapshot("python", packages=True, root=True))
    print(f"the one made: {made.origin.memory_bytes:,} bytes, taken by a run: exit", end=" ")
    print((await W.run_async("python3", ["-c", "1"], snapshot=made)).exit_code)


def shared() -> None:
    gate, calls = threading.Event(), []

    def slow() -> Snapshot:
        calls.append(threading.current_thread().name)
        gate.wait()
        return Snapshot.load(sys.argv[1])

    future = started(slow)

    async def short() -> str:
        try:
            async with asyncio.timeout(0.1):
                await asyncio.wrap_future(future)
        except TimeoutError:
            return f"timed out; the load cancelled: {future.cancelled()}, done: {future.done()}"
        return "loaded"

    print("a waiter whose deadline passes, on a loop then closed:", asyncio.run(short()))

    async def fork() -> bytes:
        image = await asyncio.wrap_future(future)
        return (await W.run_async("python3", ["-c", "print(id(None) > 0)"], snapshot=image)).stdout

    answers: list[bytes] = []
    loops = [threading.Thread(target=lambda: answers.append(asyncio.run(fork()))) for _ in range(2)]
    for loop in loops:
        loop.start()
    gate.set()
    for loop in loops:
        loop.join()
    print("two loops that waited for the one load, each running a fork:", answers, "| loads made on", calls)

    def broken() -> Snapshot:
        gate.wait()
        raise RuntimeError("no image")

    async def failing() -> list[str]:
        gate.clear()
        failed = started(broken)
        waiters = [asyncio.ensure_future(asyncio.wrap_future(failed)) for _ in range(3)]
        await asyncio.sleep(0)
        waiters[0].cancel()
        gate.set()
        return [type(answer).__name__ for answer in await asyncio.gather(*waiters, return_exceptions=True)]

    print("a load that fails, for a cancelled waiter and two others:", asyncio.run(failing()))


asyncio.run(costs())
shared()
