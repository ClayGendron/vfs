"""What the host process holds while a run of wasiverse 0.1.0 is alive, beside the `peak_memory_bytes` the run reports.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 100 <python with wasiverse 0.1.0> -I <this file> <image file>

Each run opens a file whose read waits, so it is alive and idle while the process's private memory is read from
`/proc/self/smaps_rollup`. The image is one with every bundled package. Linux only. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import sys

import wasiverse
from wasiverse import Mount, Snapshot, Stat

MIB = 1 << 20
READ = "open('/w/a').read()"


def kept(file: str, key: str) -> int:
    """One figure of the process's memory, in MiB."""
    with open(f"/proc/self/{file}") as lines:
        return next(int(line.split()[1]) >> 10 for line in lines if line.startswith(key))


class Gate:
    """A path provider of one file whose read waits until the gate is opened."""

    def __init__(self, runs: int) -> None:
        self.runs, self.waiting = runs, asyncio.Event()
        self.opened, self.count = asyncio.Event(), 0

    async def stat(self, path: str) -> Stat:
        return Stat("dir") if path == "/" else Stat("file", size=1)

    async def list(self, path: str) -> list[tuple[str, str]]:
        return [("a", "file")]

    async def read(self, path: str) -> bytes:
        self.count += 1
        if self.count == self.runs:
            self.waiting.set()
        await self.opened.wait()
        return b"x"


async def held(name: str, program: str, args: list[str], *, runs: int = 1, **keywords: object) -> None:
    gate = Gate(runs)
    before = kept("smaps_rollup", "Private_Dirty")
    with open("/proc/self/clear_refs", "w") as marks:
        marks.write("5")
    calls = [
        wasiverse.run_async(program, args, mounts=[Mount(gate, "/w")], max_memory_bytes=512 * MIB, **keywords)
        for _ in range(runs)
    ]
    together = asyncio.gather(*calls)
    await asyncio.wait({asyncio.ensure_future(gate.waiting.wait()), together}, return_when=asyncio.FIRST_COMPLETED)
    alive = kept("smaps_rollup", "Private_Dirty") - before
    most = kept("status", "VmHWM") - before
    gate.opened.set()
    ends = await together
    after = kept("smaps_rollup", "Private_Dirty") - before
    print(
        f"{name}: exits {[e.exit_code for e in ends]}, the run's own peak {ends[0].peak_memory_bytes // MIB} MiB; "
        f"the host holds {alive} MiB more while alive, {alive // runs} a run, {after} after; most at any moment {most}"
    )


async def main() -> None:
    await held("awk, first run", "awk", ["{print}", "/w/a"])
    await held("awk", "awk", ["{print}", "/w/a"])
    await held("python, no image, first run", "python", ["-c", READ])
    await held("python, no image", "python", ["-c", READ])
    before = kept("smaps_rollup", "Private_Dirty")
    image = Snapshot.load(sys.argv[1])
    print(f"the image loaded: {kept('smaps_rollup', 'Private_Dirty') - before} MiB")
    await held("python, one fork", "python", ["-c", READ], snapshot=image)
    await held("python, one fork again", "python", ["-c", READ], snapshot=image)
    await held("python, two forks", "python", ["-c", READ], runs=2, snapshot=image)
    grow = "b = bytearray(b'x') * (250 << 20); " + READ
    await held("python, one fork holding 250 MiB more", "python", ["-c", grow], snapshot=image)


asyncio.run(main())
