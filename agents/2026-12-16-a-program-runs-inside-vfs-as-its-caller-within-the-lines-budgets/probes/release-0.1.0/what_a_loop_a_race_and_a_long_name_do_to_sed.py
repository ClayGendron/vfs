"""What a `sed` in a loop costs, what two edits of one file at once answer, and which name is too long to edit in place.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 200 uv run --no-sync python <this file>

Each scene runs with the shell's `sed` and then with wasiverse's, over part 4's prototype of the files. The loop of
2,000 runs to the line's deadline, so the whole takes about a minute. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from sed_moved_to_wasiverse_in_this_process import ANN, RUNS, SYSTEM, file_system, without_the_shells_sed

from vfs import AsyncVirtualFileSystem


async def scene(name: str, fs: AsyncVirtualFileSystem) -> None:
    print(f"== {name}")
    await fs.grant("/", "ann", "read_write", authority=SYSTEM)
    await fs.write(path="/w/f", content="one\ntwo\n", parents=True, authority=SYSTEM)
    await fs.cli("sed -n 1p f", authority=ANN, cwd="/w")
    for turns in (10, 100, 400, 2000):
        before = len(RUNS)
        began = time.perf_counter()
        run = await fs.cli(f"seq {turns} | while read l; do echo $l | sed s/1/x/; done", authority=ANN, cwd="/w")
        took = round((time.perf_counter() - began) * 1000)
        print(f"   a loop of {turns}: {took} ms, {run.exit_code}, {len(run.stdout)} characters, {len(RUNS) - before} runs")
    began = time.perf_counter()
    await fs.cli("seq 2000 | while read l; do echo $l; done | sed s/1/x/", authority=ANN, cwd="/w")
    print(f"   the loop of 2000 piped into one sed: {round((time.perf_counter() - began) * 1000)} ms")
    for _ in range(3):
        await fs.write(path="/w/f", content="one\ntwo\n", authority=SYSTEM)
        lines = (fs.cli(f"sed -i s/{word}/X/ f", authority=ANN, cwd="/w") for word in ("one", "two"))
        runs = await asyncio.gather(*lines)
        body = (await fs.read("/w/f", authority=SYSTEM)).rows[0].content
        print(f"   two edits at once: {[(r.exit_code, r.stderr) for r in runs]} left {body!r}")
    for size in (250, 251):
        long = "n" * size
        await fs.write(path=f"/w/{long}", content="one\n", authority=SYSTEM)
        run = await fs.cli(f"sed -i s/one/X/ {long}; echo $?; cat {long}", authority=ANN, cwd="/w")
        print(f"   an edit of a name of {size} bytes: {run.stdout!r} {run.stderr[-60:]!r}")
    await fs.close()


async def main() -> None:
    print(f"load {os.getloadavg()[0]:.1f} on {os.cpu_count()} cores")
    without_the_shells_sed(False)
    await scene("the shell's sed", AsyncVirtualFileSystem())
    await scene("wasiverse's sed", file_system())


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
