"""What a module costs to compile when its bulk is types, globals or elements, which wasiverse 0.1.0's estimate does not see.

    timeout 110 <python with wasiverse 0.1.0> -I <this file> sections <a .wasm file or a folder of them> ...
    timeout 110 <python with wasiverse 0.1.0> -I <this file> compile [<shape> ...]

A shape followed by `*` is compiled four times over in one process, each file unlike the last.

`sections` prints the bytes of each file's types, tables, globals and elements sections, read from the headers alone.
`compile` compiles one module of each shape, each in a process of its own held to 4 GiB of address space, at a function
cost of 50. The columns count bytes and entries of the module; the memory is what the compile added at its peak and what
was left once freed memory was handed back. The run after a compile cannot start under that bound, and the last column says so.
The readings are of one shared machine and bind no test.
"""

from __future__ import annotations

import asyncio
import ctypes
import gc
import itertools
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import small_wasm_modules as w

MIB, LIMIT = 1 << 20, 65_536
SECTIONS = {1: "types", 4: "tables", 6: "globals", 9: "elements"}
VALUES = b"\x7f\x7e\x7d\x7c\x7b"


def leb_at(body: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        value |= (body[at] & 0x7F) << shift
        at, shift = at + 1, shift + 7
        if body[at - 1] < 0x80:
            return value, at


def sizes(body: bytes) -> dict[str, int]:
    found, at = dict.fromkeys(SECTIONS.values(), 0), 8
    while at < len(body):
        number, (size, start) = body[at], leb_at(body, at + 1)
        if number in SECTIONS:
            found[SECTIONS[number]] = size
        at = start + size
    return found


def types(room: int) -> list[bytes]:
    """Different function types, the shortest first, that fill *room* bytes."""
    out, held = [w.signature("", "")], 3
    for slots in itertools.count(1):
        for split in range(slots + 1):
            for each in itertools.product(VALUES, repeat=slots):
                raw = bytes(each)
                one = b"\x60" + bytes([split]) + raw[:split] + bytes([slots - split]) + raw[split:]
                if held + len(one) > room:
                    return out
                out.append(one)
                held += len(one)
    return out


def module(kinds: list[bytes], functions: int, global_section: bytes = b"", element_section: bytes = b"") -> bytes:
    out = w.MAGIC + w.section(1, w.vec(kinds)) + w.section(3, w.vec([b"\x00"] * functions))
    out += w.section(5, w.vec([b"\x00\x01"])) + global_section
    out += w.section(7, w.vec([w.name("_start") + b"\x00" + w.leb(functions - 1), w.name("memory") + b"\x02\x00"]))
    return out + element_section + w.section(10, w.vec([b"\x02\x00\x0b"] * functions)) + w.custom("s", os.urandom(16))


def named(count: int) -> bytes:
    """Globals that each start as a reference to function 0."""
    return w.section(6, w.leb(count) + b"\x70\x00\xd2\x00\x0b" * count)


def indices(count: int) -> bytes:
    """One segment of *count* function indices."""
    return w.section(9, b"\x01\x01\x00" + w.leb(count) + b"\x00" * count)


def made(shape: str) -> tuple[bytes, dict[str, int]]:
    plain, count = [w.signature("", "")], 0
    if shape == "types, 1 MiB" or shape == "types, 4 MiB":
        kinds = types((4 if "4" in shape else 1) * MIB - 300)
        return module(kinds, 1), {"types": len(kinds)}
    if shape == "one segment of indices":
        count = MIB - 300
        return module(plain, 1, element_section=indices(count)), {"segments": 1, "elements": count}
    if shape == "one segment of expressions":
        count = (MIB - 300) // 3
        body = w.section(9, b"\x01\x05\x70" + w.leb(count) + b"\xd2\x00\x0b" * count)
        return module(plain, 1, element_section=body), {"segments": 1, "elements": count}
    if shape == "many segments":
        count = 100_000
        body = w.section(9, w.leb(count) + b"\x01\x00\x01\x00" * count)
        return module(plain, 1, element_section=body), {"segments": count, "elements": count}
    if shape == "globals, 1 MiB" or shape == "globals, 4 MiB":
        count = ((4 if "4" in shape else 1) * MIB - 300) // 5
        return module(plain, 1, named(count), indices(1)), {"globals": count, "segments": 1, "elements": 1}
    if shape == "three sections at the bound":
        kinds, count, held = types(LIMIT - 8), (LIMIT - 8) // 5, LIMIT - 10
        body = module(kinds, 19_999, named(count), indices(held))
        return body, {"types": len(kinds), "globals": count, "segments": 1, "elements": held, "functions": 19_999}
    raise SystemExit(f"no shape {shape!r}")


SHAPES = [
    "one segment of indices", "types, 1 MiB", "one segment of expressions", "many segments", "globals, 1 MiB",
    "types, 4 MiB", "globals, 4 MiB", "three sections at the bound",
]
COLUMNS = ("bytes", "types", "globals", "segments", "elements", "functions", "peak MiB", "left MiB", "cpu s", "wall s")


def held() -> float:
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / MIB


async def compiled(shape: str, count: int) -> None:
    from wasiverse import Wasiverse

    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    wv = Wasiverse()
    await wv.run_wasm_async(w.returns(), ["warm"])
    base = held()
    for _ in range(count):
        await one(wv, shape, base)


async def one(wv: object, shape: str, base: float) -> None:
    wasm, counts = made(shape)
    gc.collect()
    before, began = resource.getrusage(resource.RUSAGE_SELF), time.perf_counter()
    try:
        done = await wv.run_wasm_async(wasm, ["m"], max_wasm_function_cost=50)
        said = f"exit {done.exit_code}" if done.stopped is None else f"compiled, then {done.stopped}"
    except (ValueError, RuntimeError) as error:
        said = str(error)[:120]
    took, now = time.perf_counter() - began, resource.getrusage(resource.RUSAGE_SELF)
    cpu = now.ru_utime + now.ru_stime - before.ru_utime - before.ru_stime
    gc.collect()
    ctypes.CDLL("libc.so.6").malloc_trim(0)
    counts = {"types": 1, "globals": 0, "segments": 0, "elements": 0, "functions": 1, **counts}
    row = [len(wasm), *(counts[c] for c in COLUMNS[1:6]), round(now.ru_maxrss / 1024 - base), round(held() - base)]
    print(f"{shape:<28}" + "".join(f"{v:>11,}" for v in row) + f"{cpu:>11.1f}{took:>11.1f}  {said}")


if sys.argv[1] == "sections":
    print(f"{'bytes of the section':<28}" + "".join(f"{name:>10}" for name in SECTIONS.values()))
    for given in map(Path, sys.argv[2:]):
        for path in sorted(given.rglob("*.wasm")) if given.is_dir() else [given]:
            print(f"{path.name:<28}" + "".join(f"{size:>10,}" for size in sizes(path.read_bytes()).values()))
elif sys.argv[1] == "child":
    asyncio.run(compiled(sys.argv[2], int(sys.argv[3])))
else:
    print(f"{'what fills the file':<28}" + "".join(f"{name:>11}" for name in COLUMNS), flush=True)
    for shape in sys.argv[2:] or SHAPES:
        run = subprocess.run([sys.executable, "-I", __file__, "child", shape.rstrip("*"), "4" if "*" in shape else "1"], capture_output=True, text=True, check=False)
        print(run.stdout.rstrip() or f"{shape:<28} ended {run.returncode}: {run.stderr.strip()[-150:]}", flush=True)
