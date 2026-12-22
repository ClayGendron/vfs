"""What a module made to compile slowly costs the host, by the two limits wasiverse 0.1.0 takes: its size and the highest
estimated cost of one function. Each case is a file filled with one function, sized to sit just under the cost limit.

    timeout 110 <python with wasiverse 0.1.0> -I <this file> <bytes> <cost> [<shape> ...]

Each case is a process of its own, killed past 5 GiB or 25 s. It prints the peak memory the compile added, its processor
time and its wall time. The readings are of one machine and bind no test.
"""

from __future__ import annotations

import asyncio
import os
import resource
import subprocess
import sys
import time
from math import isqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import small_wasm_modules as w

GIB = 1 << 30
UNKNOWN = w.load(0)


def get(local: int) -> bytes:
    return b"\x20" + w.leb(local)


def change(local: int) -> bytes:
    return get(local) + UNKNOWN + b"\x6a\x21" + w.leb(local)


def small(cost: int) -> tuple[list[int], bytes, tuple[str, str]]:
    """The smallest useful function, whose estimate is 0."""
    return [], b"\x20\x00\x41\x01\x6a", ("i", "i")


def straight(cost: int) -> tuple[list[int], bytes, tuple[str, str]]:
    """A long body with no branch, whose estimate is 0."""
    return [1], change(0) * 2000, ("", "")


def branches(cost: int) -> tuple[list[int], bytes, tuple[str, str]]:
    """Branches one after another."""
    return [], (UNKNOWN + b"\x0d\x00") * (isqrt(500_000 * cost) - 40), ("", "")


def loops(cost: int) -> tuple[list[int], bytes, tuple[str, str]]:
    """Nested loops around locals that are all changed and all read, so each loop carries them all."""
    # joins (depth x locals / 500) and branches x locals / 4500 together stay under the cost.
    side = max(4, isqrt(430 * cost))
    code = b"\x03\x40" * side + b"".join(change(i) for i in range(side))
    code += b"".join(UNKNOWN + b"\x0d" + w.leb(d) for d in range(side)) + b"\x0b" * side
    return [side], code + b"".join(get(i) + b"\x1a" for i in range(side)), ("", "")


def ifs(cost: int) -> tuple[list[int], bytes, tuple[str, str]]:
    """A run of `if`s with one value each, among many locals one of which each arm changes."""
    count = max(4, isqrt(4_000 * cost))
    one = UNKNOWN + b"\x04\x40" + change(0) + b"\x0b"
    reads = b"".join(change(i) for i in range(count))
    return [count], reads + one * count + b"".join(get(i) + b"\x1a" for i in range(count)), ("", "")


SHAPES = {f.__name__: f for f in (small, straight, branches, loops, ifs)}


def filled(size: int, cost: int, shape: str) -> bytes:
    locals_, code, (params, results) = SHAPES[shape](cost)
    copies = max(1, (size - 100) // (len(code) + 8))
    return w.module([*[(params, results, locals_, code)] * copies, ("", "", [], b"")])


async def child(size: int, cost: int, shape: str) -> None:
    from wasiverse import Wasiverse

    wv = Wasiverse()
    wasm = filled(size, cost, shape)
    await wv.run_wasm_async(w.returns(), ["warm"])
    base, used = resource.getrusage(resource.RUSAGE_SELF), time.perf_counter()
    try:
        await wv.run_wasm_async(wasm, ["m"], max_wasm_bytes=None, max_wasm_function_cost=cost)
        said = "compiled"
    except (ValueError, RuntimeError) as error:
        said = str(error)[:150]
    now = resource.getrusage(resource.RUSAGE_SELF)
    cpu = now.ru_utime + now.ru_stime - base.ru_utime - base.ru_stime
    print(f"{len(wasm):>9,} bytes: {said}; {(now.ru_maxrss - base.ru_maxrss) / 1024:,.0f} MiB, {cpu:.1f} s of processor, {time.perf_counter() - used:.1f} s")


def held(pid: int) -> int:
    try:
        return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, IndexError):
        return 0


def main() -> None:
    size, cost = int(sys.argv[1]), int(sys.argv[2])
    if sys.argv[-1] == "--child":
        asyncio.run(child(size, cost, sys.argv[3]))
        return
    for shape in sys.argv[3:] or SHAPES:
        run = subprocess.Popen([sys.executable, "-I", __file__, str(size), str(cost), shape, "--child"], stdout=subprocess.PIPE, text=True)
        began, killed = time.monotonic(), ""
        while run.poll() is None:
            if (rss := held(run.pid)) > 5 * GIB or time.monotonic() - began > 25:
                killed = f"killed at {rss / GIB:.1f} GiB and {time.monotonic() - began:.1f} s"
                run.kill()
                break
            time.sleep(0.02)
        out = (run.communicate()[0] or "").strip()
        print(f"cost {cost:>5} {shape:<9} {killed or out}", flush=True)


main()
