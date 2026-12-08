"""Probe 6: a watcher's life beside an asyncio server: threads, a stop, a cancel, a root that goes away.

    uv run --no-project --with watchfiles --with watchdog python 6_life.py

`watchfiles.awatch` runs inside `asyncio.run`. Thread names and counts come from /proc/self/task,
so that threads the Rust side starts are seen as well. Counts are the evidence; the milliseconds
are measurements on this machine.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import watchfiles

from harness import WatchdogObserver, machine, scratch_folder


def threads() -> Counter[str]:
    names: Counter[str] = Counter()
    for task in os.listdir("/proc/self/task"):
        try:
            names[Path(f"/proc/self/task/{task}/comm").read_text().strip()] += 1
        except OSError:
            continue
    return names


def wakeups() -> dict[str, int]:
    """Voluntary context switches of each thread: how often it went to sleep and was woken."""
    found: dict[str, int] = {}
    for task in os.listdir("/proc/self/task"):
        try:
            name = Path(f"/proc/self/task/{task}/comm").read_text().strip()
            for line in Path(f"/proc/self/task/{task}/status").read_text().splitlines():
                if line.startswith("voluntary_ctxt_switches"):
                    found[f"{name}#{task}"] = int(line.split()[1])
        except OSError:
            continue
    return found


def inotify_watches() -> int:
    total = 0
    for fd in os.listdir("/proc/self/fdinfo"):
        try:
            total += sum(1 for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines() if line.startswith("inotify wd:"))
        except OSError:
            continue
    return total


def show(label: str, names: Counter[str]) -> None:
    print(f"  {label}: {sum(names.values())} threads ({', '.join(f'{name} x{count}' for name, count in sorted(names.items()))})")


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


async def section_start_and_stop(root: str) -> None:
    print("\n## awatch beside an event loop: threads, idle wake-ups, a stop through its event")
    show("before awatch", threads())
    stop = asyncio.Event()
    batches: list[set[tuple[watchfiles.Change, str]]] = []

    async def consume() -> None:
        async for changes in watchfiles.awatch(root, stop_event=stop):
            batches.append(changes)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.5)
    show("while watching", threads())
    before = wakeups()
    loop_ticks = 0
    idle_started = time.perf_counter()
    while time.perf_counter() - idle_started < 5.0:
        await asyncio.sleep(0.01)
        loop_ticks += 1
    after = wakeups()
    for name, count in sorted(after.items()):
        gained = count - before.get(name, 0)
        comm, task_id = name.split("#")
        role = "the event loop's thread" if int(task_id) == os.getpid() else f"thread '{comm}'"
        print(f"  idle for 5 s: {role} woke {gained} times ({gained / 5:.0f} a second)")
    print(f"  the event loop ran {loop_ticks} of its 10 ms ticks in those 5 s")
    Path(root, "a.txt").write_text("changed\n")
    await asyncio.sleep(0.5)
    print(f"  one write reached the loop as {len(batches)} batch")
    started = time.perf_counter()
    stop.set()
    await task
    print(f"  stop event set: the generator ended after {(time.perf_counter() - started) * 1000:.0f} ms")
    await asyncio.sleep(0.2)
    show("after the stop", threads())
    print(f"  inotify watches still held: {inotify_watches()}")


async def section_cancel(root: str) -> None:
    print("\n## The consuming task is cancelled, as a server's shutdown does")

    async def consume() -> None:
        async for _ in watchfiles.awatch(root):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.5)
    started = time.perf_counter()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print(f"  cancel: the task ended with CancelledError after {(time.perf_counter() - started) * 1000:.0f} ms")
    await asyncio.sleep(0.2)
    show("after the cancel", threads())
    print(f"  inotify watches still held: {inotify_watches()}")


async def section_ignored_directories(root: str) -> None:
    print("\n## The default filter and the directories it names")
    for name, count in ((".git/objects", 200), ("node_modules", 300), ("src", 20)):
        for n in range(count):
            os.makedirs(f"{root}/{name}/d{n:03d}")
    directories = sum(1 for _ in os.walk(root))
    stop = asyncio.Event()
    batches: list[set[tuple[watchfiles.Change, str]]] = []

    async def consume() -> None:
        async for changes in watchfiles.awatch(root, stop_event=stop):
            batches.append(changes)

    task = asyncio.create_task(consume())
    await asyncio.sleep(1.0)
    print(f"  directories in the tree: {directories}, of which under .git or node_modules: {directories - 22}")
    print(f"  inotify watches held with the default filter: {inotify_watches()}")
    Path(root, ".git", "objects", "d000", "blob").write_text("x")
    Path(root, "node_modules", "d000", "index.js").write_text("x")
    Path(root, "notes~").write_text("x")
    Path(root, ".gitignore").write_text("build/\n")
    await asyncio.sleep(0.5)
    reported = sorted(path.removeprefix(root) for batch in batches for _, path in batch)
    print(f"  four files written (.git/objects/d000/blob, node_modules/d000/index.js, notes~, .gitignore); reported: {reported}")
    stop.set()
    await task


async def section_root_removed(parent: str) -> None:
    print("\n## The watched root is deleted while awatch runs, then made again")
    root = f"{parent}/served"
    os.makedirs(f"{root}/sub")
    Path(root, "sub", "a.txt").write_text("x")
    stop = asyncio.Event()
    batches: list[list[tuple[str, str]]] = []
    failure: list[BaseException] = []

    async def consume() -> None:
        try:
            async for changes in watchfiles.awatch(root, stop_event=stop, watch_filter=None):
                batches.append(sorted((change.name, path.removeprefix(parent)) for change, path in changes))
        except BaseException as error:  # noqa: BLE001 - whatever the library raises is the finding
            failure.append(error)
            raise

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.5)
    shutil.rmtree(root)
    await asyncio.sleep(2.2)
    print(f"  batches after the delete: {batches}")
    print(f"  the generator is still running: {not task.done()}; raised: {failure!r}; watches held: {inotify_watches()}")
    seen = len(batches)
    os.makedirs(root)
    Path(root, "b.txt").write_text("x")
    await asyncio.sleep(2.2)
    print(f"  batches after the root was made again and a file written: {batches[seen:]}")
    print(f"  the generator is still running: {not task.done()}; raised: {failure!r}; watches held: {inotify_watches()}")
    stop.set()
    await task

    os.makedirs(f"{root}2/sub")
    dog = WatchdogObserver(f"{root}2")
    dog.start()
    shutil.rmtree(f"{root}2")
    await asyncio.sleep(1.0)
    kinds = [kind for _, kind, _, _ in dog.events]
    emitters = list(dog._observer.emitters)  # noqa: SLF001 - the probe reads the observer's own state
    alive = [emitter.is_alive() for emitter in emitters]
    print(f"  watchdog on a second root deleted the same way: events {kinds}; observer alive {dog._observer.is_alive()}; emitters alive {alive}")  # noqa: SLF001
    dog.stop()


async def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; watchfiles {watchfiles.__version__}")
    print(f"threads at start: {threading.active_count()} Python, {sum(threads().values())} in /proc")
    with scratch_folder("life") as root:
        await section_start_and_stop(root)
        await section_cancel(root)
    with scratch_folder("ignored") as root:
        await section_ignored_directories(root)
    with scratch_folder("gone") as parent:
        await section_root_removed(parent)


if __name__ == "__main__":
    asyncio.run(main())
