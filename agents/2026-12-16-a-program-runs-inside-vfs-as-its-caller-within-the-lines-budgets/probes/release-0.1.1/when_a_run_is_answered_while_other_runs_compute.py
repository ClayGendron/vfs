"""When a run past its deadline is answered while other runs compute, on wasiverse's pool and on threads of its own.

A run calls one verb, whose answer takes 0.6 s, and has a deadline of 1.0 s. Meanwhile as many runs as wasiverse's own
pool has workers loop without end, each to its deadline of 6.0 s. First every run is stepped on wasiverse's one pool,
as with no `executor=`. Then the run and the loops are each handed the `ProgramThreads` of a file system of their own.
The modules are built by hand, so no program is downloaded.

    cd /home/user/vfs && timeout 60 env PYTHONPATH=. uv run --no-sync python <this file>
"""

import asyncio
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "release-0.1.0"))

from small_wasm_modules import module, shows_what_it_is_handed

from tests.support.caller_files import SYSTEM, Recorded, put
from vfs import AsyncVirtualFileSystem
from vfs.catalogue import LeftToolTasks
from vfs.deadline import Deadline
from vfs.offload import ProgramThreads, ToolPlaces
from vfs.programs.caller_files import CallerFiles, caller_mount
from vfs.programs.limits import RunMeter, budget_for, within
from vfs.programs.store import shared_wasiverse
from vfs.shell.budgets import router_lines

LOOPS = module([("", "", [], b"\x03\x40\x0c\x00\x0b")])
READS = shows_what_it_is_handed("work/a.txt")
WORKERS = min(8, os.cpu_count() or 1)


async def slowly(answer):
    await asyncio.sleep(0.6)
    return answer


async def run(fs, wasm, seconds, threads, alter=None):
    budget = replace(budget_for(router_lines({"fuel": 10**15})), deadline=Deadline.after(seconds))
    meter = RunMeter(budget)
    files = CallerFiles(Recorded(fs, alter), SYSTEM, charge=meter.charge, hold_bytes=budget.hold_bytes)

    async def start(limits):
        mounts = [caller_mount(files)]
        return await shared_wasiverse().run_wasm_async(wasm, root=False, mounts=mounts, executor=threads, **limits)

    began = time.perf_counter()
    ended = await within(start, budget, meter, places=ToolPlaces(1), left=LeftToolTasks(), word="probe")
    return ended.end, time.perf_counter() - began, meter.verb_calls


async def case(name, fs, own, others):
    reader = asyncio.create_task(run(fs, READS, 1.0, own, lambda verb, path, answer: slowly(answer)))
    await asyncio.sleep(0.3)
    loops = [asyncio.create_task(run(fs, LOOPS, 6.0, others)) for _ in range(WORKERS)]
    end, took, verbs = await reader
    print(f"{name}: {WORKERS} runs loop; the run is answered after {took:.2f} s, {end}, verb calls {verbs}")
    await asyncio.gather(*loops)


async def main():
    fs = AsyncVirtualFileSystem()
    await put(fs, "/work/a.txt", "stored text")
    await case("wasiverse's pool", fs, None, None)
    with ProgramThreads(1).lent() as own, ProgramThreads(WORKERS).lent() as others:
        await case("threads of its own", fs, own, others)
    await fs.close()


asyncio.run(main())
