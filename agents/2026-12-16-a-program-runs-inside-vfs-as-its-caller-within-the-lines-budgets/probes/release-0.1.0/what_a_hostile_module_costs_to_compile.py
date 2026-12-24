"""What a module made to compile slowly costs the host, by the two limits wasiverse 0.1.0 takes: its size and the highest
estimated cost of one function. Each case is a file filled with one function, sized to sit just under the cost limit.

    timeout 240 <python with wasiverse 0.1.0> -I <this file> <bytes> <cost> [<shape> ...]

Each case is a process of its own, killed past 5 GiB or 45 s. It prints the peak memory the compile added, its processor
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


def small(cost: int) -> tuple[int, bytes, tuple[str, str]]:
    """The smallest useful function, whose estimate is 0."""
    return 0, get(0) + w.const(1) + b"\x6a", ("i", "i")


def branches(cost: int) -> tuple[int, bytes, tuple[str, str]]:
    """Branches one after another."""
    return 0, (UNKNOWN + b"\x0d\x00") * (isqrt(500_000 * cost * 19 // 20) - 10), ("", "")


def loops(cost: int, values: int) -> tuple[int, bytes, tuple[str, str]]:
    """Loops one inside the other that each carry *values* values, around locals all changed inside and read after."""
    depth = max(2, isqrt(25_000 * cost * 7 // 10 // max(values, 1)) * 19 // 20)
    changed = max(1, cost * 3 // 10 * 450 * 3 // 4 // depth)
    code = UNKNOWN * values + b"\x03\x01" * depth + b"".join(change(i) for i in range(changed))
    code += b"".join(UNKNOWN + b"\x0d" + w.leb(d) for d in range(depth)) + b"\x0b" * depth + w.DROP * values
    return changed, code + b"".join(get(i) + w.DROP for i in range(changed)), ("", "")


SHAPES = {
    "small": small,
    "branches": branches,
    "loops-2": lambda cost: loops(cost, 2),
    "loops-10": lambda cost: loops(cost, 10),
    "loops-150": lambda cost: loops(cost, 150),
}


def filled(size: int, cost: int, shape: str) -> bytes:
    changed, code, (params, results) = SHAPES[shape](cost)
    values = int(shape.partition("-")[2] or 0)
    one = (params, results, [changed] if changed else [], code)
    # The second function gives the loops their type, which takes and returns the values they carry.
    carries = ("i" * values, "i" * values, [], b"".join(get(i) for i in range(values)))
    copies = max(1, (size - 100) // (len(code) + 9))
    return w.module([one, carries, *[one] * (copies - 1), ("", "", [], b"")])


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
            if (rss := held(run.pid)) > 5 * GIB or time.monotonic() - began > 45:
                killed = f"killed at {rss / GIB:.1f} GiB and {time.monotonic() - began:.1f} s"
                run.kill()
                break
            time.sleep(0.02)
        out = (run.communicate()[0] or "").strip()
        print(f"cost {cost:>5} {shape:<10}{killed or out}", flush=True)


main()
