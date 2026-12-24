"""How many functions a module holds, what that costs to compile under wasiverse 0.1.0's estimate, and what stays in memory.

    <python with wasiverse 0.1.0> -I <this file> count <a .wasm file or a folder of them> ...
    timeout 110 <python with wasiverse 0.1.0> -I <this file> compile <shape> <bytes> <modules>

`count` reads each file's section headers and the count at the head of its function section. `compile` compiles modules of
one shape, each unlike the others by a random section, one after the other in this process, held to 4 GiB of address space,
at a function cost of 50 and with `max_wasm_bytes` at the size named. After each it hands freed memory back to the system.
It prints the peak, what stayed, processor and wall time. The readings are of one shared machine and bind no test.
"""

from __future__ import annotations

import asyncio
import ctypes
import gc
import os
import resource
import sys
import time
from math import isqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import small_wasm_modules as w

COST, MIB = 50, 1 << 20
UNKNOWN = w.load(0)


def leb_at(body: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        value |= (body[at] & 0x7F) << shift
        at, shift = at + 1, shift + 7
        if body[at - 1] < 0x80:
            return value, at


def function_count(body: bytes) -> tuple[int, int]:
    """The functions a module declares, and how many section headers were read to find them."""
    at, seen = 8, 0
    while at < len(body):
        number, (size, start) = body[at], leb_at(body, at + 1)
        seen += 1
        if number == 3:
            return leb_at(body, start)[0], seen
        at = start + size
    return 0, seen


def of(functions: list[tuple[int, bytes]], carried: int = 0) -> bytes:
    """A module of ``(i32 locals, code)``. All share one type, so each function costs as few bytes as the format allows."""
    out = w.MAGIC + w.section(1, w.vec([w.signature("", ""), w.signature("i" * carried, "i" * carried)]))
    count = len(functions) + 1
    out += w.section(3, w.vec([b"\x00"] * count)) + w.section(5, w.vec([b"\x00\x01"]))
    out += w.section(7, w.vec([w.name("_start") + b"\x00" + w.leb(count - 1), w.name("memory") + b"\x02\x00"]))
    bodies = [(b"\x01" + w.leb(n) + w.I32 if n else b"\x00") + code + b"\x0b" for n, code in [*functions, (0, b"")]]
    return out + w.section(10, w.vec([w.leb(len(body)) + body for body in bodies])) + w.custom("s", os.urandom(16))


def loops(values: int) -> tuple[int, bytes]:
    """Loops one inside the other that each carry *values* values, as in the cost probe, just under the function cost."""
    depth = isqrt(25_000 * COST * 7 // 10 // values) * 19 // 20
    changed = max(1, COST * 3 // 10 * 450 * 3 // 4 // depth)
    get = [b"\x20" + w.leb(i) for i in range(changed)]
    code = UNKNOWN * values + b"\x03\x01" * depth
    code += b"".join(g + UNKNOWN + b"\x6a\x21" + w.leb(i) for i, g in enumerate(get))
    code += b"".join(UNKNOWN + b"\x0d" + w.leb(d) for d in range(depth)) + b"\x0b" * depth + w.DROP * values
    return changed, code + b"".join(g + w.DROP for g in get)


def made(shape: str, size: int) -> bytes:
    room = size - 150
    if shape == "empty":
        return of([(0, b"")] * (room // 4))
    if shape == "load":
        return of([(0, UNKNOWN + w.DROP)] * (room // 10))
    if shape == "calls":
        return of([(0, b"\x10\x00" * 60)] * (room // 125))
    if shape == "20000":
        # The most functions that vfs would let by, sharing the room between them.
        return of([(0, (UNKNOWN + w.DROP) * ((room // 19_999 - 5) // 6))] * 19_999)
    values = int(shape.removeprefix("loops-"))
    one = loops(values)
    return of([one] * (room // (len(one[1]) + 9)), values)


def held() -> float:
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / MIB


async def compiled(shape: str, size: int, count: int) -> None:
    from wasiverse import Wasiverse

    wv = Wasiverse()
    await wv.run_wasm_async(w.returns(), ["warm"])
    base = held()
    for number in range(1, count + 1):
        wasm = made(shape, size)
        before, began = resource.getrusage(resource.RUSAGE_SELF), time.perf_counter()
        try:
            await wv.run_wasm_async(wasm, ["m"], max_wasm_bytes=size, max_wasm_function_cost=COST)
            said = ""
        except (ValueError, RuntimeError) as error:
            said = f" {str(error)[:150]};"
        took, now = time.perf_counter() - began, resource.getrusage(resource.RUSAGE_SELF)
        cpu = now.ru_utime + now.ru_stime - before.ru_utime - before.ru_stime
        gc.collect()
        ctypes.CDLL("libc.so.6").malloc_trim(0)
        print(
            f"{shape:<8} #{number} {len(wasm):>9,} bytes, {function_count(wasm)[0]:>7,} functions:{said} peak "
            f"{now.ru_maxrss / 1024 - base:,.0f} MiB, kept {held() - base:,.0f} MiB, {cpu:.1f} s of processor, {took:.1f} s",
            flush=True,
        )


if sys.argv[1] == "count":
    for given in map(Path, sys.argv[2:]):
        for path in sorted(given.rglob("*.wasm")) if given.is_dir() else [given]:
            functions, headers = function_count(path.read_bytes())
            print(f"{path.name}: {path.stat().st_size:,} bytes, {functions:,} functions, {headers} headers read")
else:
    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    asyncio.run(compiled(sys.argv[2], int(sys.argv[3]), int(sys.argv[4])))
