"""A write held at the commit seams and cut by asyncio.timeout; and what a batch read's rows record of their bodies."""

from __future__ import annotations

import asyncio
import math
import sys

from vfs import AsyncVirtualFileSystem, DatabaseStorage
from vfs.models import Entry
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.storage.backends.database import seams


async def held_write(label, fs, seam_name):
    before = await fs.read("/a.txt")
    entered, cancelled, turns = [], [], [0]
    reached, release = asyncio.Event(), asyncio.Event()

    async def hold():
        entered.append(1)
        reached.set()
        try:
            await release.wait()
        except asyncio.CancelledError:
            cancelled.append(1)
            raise

    async def guarded():
        async with asyncio.timeout(0.05):
            return await fs.write(path="/a.txt", content="new body")

    with seams.installed(seam_name, hold):
        task = asyncio.ensure_future(guarded())
        await reached.wait()
        while not task.cancelling() and not task.done():
            turns[0] += 1
            await asyncio.sleep(0)
        release.set()
        try:
            await task
            out = "returned"
        except TimeoutError:
            out = "TimeoutError"
    after = await fs.read("/a.txt")
    nxt = await fs.write(path="/b.txt", content="b")
    print(f"{label:34} {out} | seam entered {len(entered)}, its wait cancelled {len(cancelled)} | "
          f"vid before {before.rows[0].vid} after {after.rows[0].vid} body {after.rows[0].content!r} | "
          f"next write {nxt.success} next read {(await fs.read('/b.txt')).success}")


async def part1(name, make):
    print("==", name)
    for seam_name in ("mutate:before-commit", "mutate:after-commit"):
        fs = make()
        await fs.write(path="/a.txt", content="old body")
        await held_write(f"held at {seam_name}", fs, seam_name)


async def part2():
    print("== batch read of large bodies")
    fs = AsyncVirtualFileSystem()
    sizes = [100, 20_000, 40_000, 300_000, 700_000]
    await fs.write([Entry(path=f"/r/f{i}.txt", content="y" * s) for i, s in enumerate(sizes)], parents=True)
    got = await fs.read(paths=[f"/r/f{i}.txt" for i in range(len(sizes))])
    for row in got.rows:
        print(f"{str(row.path):12} size_bytes={row.size_bytes} len(content)={len(row.content or '')} populated has size: {'size_bytes' in row.populated}")
    whole = got.to_str(budget=None)
    print("whole text characters", len(whole), "sum of bodies", sum(sizes))
    for k in range(1, len(sizes) + 1):
        page = got.model_copy(update={"rows": got.rows[:k]})
        print(f"k={k} text {len(page.to_str(budget=None))}")
    # the lower bound: a body of n bytes draws at least ceil(n/4) characters
    left, k0 = RENDER_CHARACTER_BUDGET, 0
    for row in got.rows:
        floor = math.ceil((row.size_bytes or 0) / 4)
        if floor > left:
            break
        left -= floor
        k0 += 1
    print("first k by recorded sizes:", k0)
    st = await fs.stat(paths=[f"/r/f{i}.txt" for i in range(len(sizes))])
    print("stat text", len(st.to_str(budget=None)))
    ls = await fs.ls("/r")
    print("ls rows size_bytes:", [r.size_bytes for r in ls.rows])


async def main():
    await part1("in-memory SQLite", AsyncVirtualFileSystem)
    tmp = sys.argv[1]
    counter = iter(range(10))
    await part1("SQLite in a file", lambda: AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/db{next(counter)}.sqlite")))
    await part2()


asyncio.run(main())
