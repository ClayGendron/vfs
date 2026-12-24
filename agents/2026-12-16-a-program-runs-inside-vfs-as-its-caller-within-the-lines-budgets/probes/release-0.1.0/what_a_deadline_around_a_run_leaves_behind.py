"""What is left when a deadline around `run_async` passes: when the caller is answered, when the run's task ends, what the
provider sees after, and whether the worker and the next run are free.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 100 <python with wasiverse 0.1.0> -I <this file> <empty folder>

The empty folder is a compiled cache, so the last case pays a compile. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable
from concurrent.futures import ThreadPoolExecutor

import wasiverse
from wasiverse import Mount, Stat, Wasiverse


class Handles:
    """An async handle provider of one file `/a`, whose `read_at` waits, that logs each call."""

    def __init__(self, wait: float) -> None:
        self.wait, self.log = wait, []

    async def open(self, path: str, **how: object) -> tuple[int, Stat]:
        self.log.append(f"open {path}")
        return (1, Stat("dir")) if path == "/" else (2, Stat("file", size=2))

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes:
        self.log.append("read_at")
        try:
            await asyncio.sleep(self.wait)
        except asyncio.CancelledError:
            self.log.append("read_at cancelled")
            raise
        return b"" if offset else b"x\n"

    async def close(self, handle: int, *, commit: bool = True) -> None:
        self.log.append(f"close {handle} commit={commit}")

    async def stat_handle(self, handle: int) -> Stat:
        return Stat("dir") if handle == 1 else Stat("file", size=2)

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Stat:
        return Stat("dir") if path == "/" else Stat("file", size=2)

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> tuple[list, None]:
        return [("a", "file")], None


async def answered(name: str, run: Awaitable[object], seconds: float) -> asyncio.Task[object]:
    """Wait for *run* at most *seconds*, cancel it without awaiting it, then time its end."""
    started = time.perf_counter()
    task = asyncio.ensure_future(run)
    await asyncio.wait({task}, timeout=seconds)
    ended_first = task.done()
    task.cancel()
    at = time.perf_counter() - started
    await asyncio.wait({task})
    how = "cancelled" if task.cancelled() else repr(task.exception() or task.result().stopped)
    print(
        f"{name}: caller answered at {at:.2f} s, run ended first: {ended_first}; its task ended {time.perf_counter() - started - at:.3f} s later, {how}"
    )
    return task


async def main() -> None:
    one = ThreadPoolExecutor(1)
    slow = Handles(5)
    await answered(
        "a read that waits 5 s",
        wasiverse.run_async("awk", ["{print}", "/a"], mounts=[Mount(slow, "/")], executor=one),
        0.5,
    )
    print(f"  the provider's calls: {slow.log}")
    await answered("a tight loop", wasiverse.run_async("awk", ["BEGIN{while (1) i++}"], executor=one), 0.5)
    held = Handles(0)
    spin = 'BEGIN{getline x < "/a"; while (1) i++}'
    await answered(
        "a tight loop with a file open",
        wasiverse.run_async("awk", [spin], mounts=[Mount(held, "/")], executor=one),
        0.5,
    )
    print(f"  the provider's calls: {held.log}")
    await answered(
        "output forever",
        wasiverse.run_async("awk", ['BEGIN{while (1) print "x"}'], executor=one, max_output_bytes=1000),
        0.5,
    )
    started = time.perf_counter()
    done = await wasiverse.run_async("awk", ["BEGIN{print 1}"], executor=one)
    print(f"the next run on the same one worker: exit {done.exit_code}, {time.perf_counter() - started:.3f} s")
    waiting = [Handles(1) for _ in range(20)]
    runs = [wasiverse.run_async("awk", ["{print}", "/a"], mounts=[Mount(h, "/")]) for h in waiting]
    ends = await asyncio.gather(*runs, return_exceptions=True)
    print(f"20 runs alive at once with no pooling: {sum(getattr(e, 'exit_code', None) == 0 for e in ends)} exited 0")

    entered, called = [], []

    async def bounded() -> None:
        entered.append(1)
        try:
            await wasiverse.run_async("awk", ["BEGIN{print 1}"])
        finally:
            entered.append(-1)

    tasks = [asyncio.create_task(bounded()) for _ in range(20)]
    for task in tasks:
        task.add_done_callback(lambda _: called.append(1))
        task.cancel()
    await asyncio.wait(tasks)
    print(f"20 tasks cancelled before their first step: bodies entered {len(entered)}, done callbacks {len(called)}")

    cold = Wasiverse(cache_dir=sys.argv[1])
    await answered("a first run that compiles js into an empty cache", cold.run_async("js", ["-e", "1"]), 0.2)
    started = time.perf_counter()
    done = await cold.run_async("js", ["-e", "1"])
    print(f"  the next js run: exit {done.exit_code}, {time.perf_counter() - started:.2f} s")


asyncio.run(main())
