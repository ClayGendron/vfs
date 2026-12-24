"""What `run_wasm_async` of wasiverse 0.1.0 does with each kind of module a caller may store: what it is handed, how each
refusal reads, how each end reads, what the cache keeps and what a deadline or a cancel leaves.

    timeout 120 <python with wasiverse 0.1.0> -I <this file>

It runs no program of the catalogue, needs no store and asserts nothing.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import small_wasm_modules as w
from wasiverse import Mount, Stat, Wasiverse

MIB = 1 << 20
WV = Wasiverse()
DOOR = ("wasiverse_host", "call", "iiii", "i")


class Files:
    """An async handle provider of `/work/a.txt` that logs each call."""

    def __init__(self) -> None:
        self.log: list[str] = []

    async def open(self, path: str, **how: object) -> tuple[int, Stat]:
        self.log.append(f"open {path}")
        if path == "/work/a.txt":
            return 2, Stat("file", size=6)
        if path in ("/", "/work"):
            return 1, Stat("dir")
        raise FileNotFoundError(2, "no such file", path)

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes:
        self.log.append("read_at")
        return b"" if offset else b"alpha\n"

    async def close(self, handle: int, *, commit: bool = True) -> None:
        self.log.append("close")

    async def stat_handle(self, handle: int) -> Stat:
        return Stat("dir") if handle == 1 else Stat("file", size=6)

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Stat:
        self.log.append(f"stat {path}")
        return Stat("dir") if path in ("/", "/work") else Stat("file", size=6)

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> tuple[list, None]:
        return [("a.txt", "file")], None


def compiled() -> int:
    return WV.stats()["compiled"]


async def show(title: str, wasm: bytes, words: tuple[str, ...] = ("/work/m.wasm",), **how: object) -> None:
    files, before = Files(), compiled()
    how = {"max_memory_bytes": 512 * MIB, "timeout_s": 30.0, "max_fuel": 100_000_000, **how}
    try:
        done = await WV.run_wasm_async(wasm, words, mounts=[Mount(files, "/", writable=True)], root=False, **how)
    except Exception as error:
        said = f"{type(error).__name__}: {str(error).replace(chr(10), ' / ')}"
    else:
        said = f"exit {done.exit_code}, stopped {done.stopped!r}, out {done.stdout!r}, err {done.stderr!r}, fuel {done.fuel_used}"
    print(f"{title} ({len(wasm):,} bytes): {said}; compiled {compiled() - before}, file calls {files.log}")


LOOP = b"\x03\x40\x0c\x00\x0b"
START = ("", "", [], b"")


async def main() -> None:
    print("== What a module is handed")
    shows = w.shows_what_it_is_handed("work/a.txt")
    await show("a relative name, with cwd /work", shows, ("/work/m.wasm", "x y", "--help"), cwd="/work", env={"K": "v"}, stdin=b"typed\n")
    await show("the same with no cwd", shows)
    await show("a cwd that does not exist", shows, cwd="/gone")
    await show("a name that is absent (its errno is the status)", w.shows_what_it_is_handed("work/none"))
    await show("an env key beginning _PYTHON_", shows, env={"_PYTHON_X": "1"})
    await show("PWD in env", shows, env={"PWD": "/work"}, cwd="/work")

    print("== What is refused")
    await show("garbage after the magic", w.MAGIC + b"\xff\xff\xff")
    await show("the magic alone", w.MAGIC)
    await show("a component", b"\x00asm\x0d\x00\x01\x00")
    await show("text", b"echo hi\n")
    await show("a trailing byte", w.returns(b"\x00"))
    await show("no _start", w.module([START], export="run"))
    await show("a _start that takes a parameter", w.module([("i", "", [], b"")]))
    await show("an import of env.foo", w.module([START], imports=[("env", "foo", "", "")]))
    await show("a WASI name that is not one", w.module([START], imports=[(w.WASI, "nope", "", "")]))
    await show("a WASI name of the wrong type", w.module([START], imports=[(w.WASI, "fd_write", "i", "i")]))
    await show("the door", w.module([START], imports=[DOOR]))
    await show("an imported memory", w.module([START], raw_imports=[w.name("env") + w.name("memory") + b"\x02\x00\x01"], memory=None))
    await show("a shared memory", w.module([START], memory=b"\x03\x01\x01"))
    await show("two memories", w.module([START], memories=2))
    await show("a 64-bit memory", w.module([START], memory=b"\x04\x01"))
    await show("over max_wasm_bytes", w.many_small(100), max_wasm_bytes=1000)
    branches = w.module([("", "", [], (w.const(0) + b"\x0d\x00") * 3000)])
    await show("over max_wasm_function_cost", branches, max_wasm_function_cost=10)
    await show("the same, compiled first under a higher limit", branches, max_wasm_function_cost=1000)
    await show("the same again, under the lower limit", branches, max_wasm_function_cost=10)
    await show("over the longest name", w.module([START], imports=[("env", "f" * 3000, "", "")]))

    print("== How a run ends")
    await show("a memory of 1 GiB declared", w.module([START], memory=b"\x00" + w.leb(16384)))
    await show("a table of 200,000", w.module([START], table=200_000))
    await show("a table of 9,000,000", w.module([START], table=9_000_000))
    await show("a loop in _start", w.module([("", "", [], LOOP)]))
    await show("a loop in the start section", w.module([("", "", [], LOOP), START], start=0))
    await show("a recursion without end", w.module([("", "", [], w.call(0))]))
    await show("unreachable", w.module([("", "", [], b"\x00")]))
    grow = w.const(0) + b"\x1a" + b"\x03\x40" + w.const(16) + b"\x40\x00" + w.const(-1) + b"\x47\x0d\x00\x0b" + b"\x3f\x00" + w.const(8177) + b"\x46" + w.call(w.EXIT)
    await show("memory grown 1 MiB at a time until refused (1 is 511 MiB reached)", w.module([("", "", [], grow)], imports=w.WASI_CALLS))
    await show("a data segment past its memory", w.module([START], data=[(70_000, b"x")]))
    await show("a memory call out of range", w.module([("", "", [], w.load(-8) + w.DROP)]))

    print("== What the cache keeps")
    base = w.many_small(500, w.custom("probe", b"cache"))
    await show("first", base)
    await show("again", base)
    await show("with a custom section added", base + w.custom("vfs.path", b"one"))
    other = Wasiverse()
    before = compiled()
    await other.run_wasm_async(base, ["m"])
    print(f"another Wasiverse() of the same settings: compiled {compiled() - before}")
    pair = w.many_small(20_000, w.custom("probe", b"pair"))
    before = compiled()
    await asyncio.gather(*(WV.run_wasm_async(pair, ["m"]) for _ in range(4)))
    print(f"four first runs of one module at once: compiled {compiled() - before}")
    refused = w.module([START], imports=[("env", "again", "", "")])
    await show("a refused import", refused)
    await show("a refused import again", refused)

    print("== A deadline and a cancel during a compile")
    slow = w.many_small(120_000, w.custom("probe", b"slow"))
    started = time.perf_counter()
    await show("timeout_s 0.2 over a long compile", slow, timeout_s=0.2)
    print(f"  answered after {time.perf_counter() - started:.2f} s")
    started = time.perf_counter()
    await show("the same again", slow, timeout_s=0.2)
    print(f"  answered after {time.perf_counter() - started:.2f} s")
    files = Files()
    slow = w.many_small(120_000, w.custom("probe", b"cancel"))
    started = time.perf_counter()
    task = asyncio.create_task(WV.run_wasm_async(slow, ["m"], mounts=[Mount(files, "/")]))
    await asyncio.sleep(0.2)
    task.cancel()
    await asyncio.wait({task})
    print(f"a cancel at 0.2 s: the task ended at {time.perf_counter() - started:.2f} s, cancelled {task.cancelled()}, file calls {files.log}")
    before = compiled()
    started = time.perf_counter()
    await WV.run_wasm_async(slow, ["m"])
    print(f"  the next run of it: compiled {compiled() - before}, {time.perf_counter() - started:.3f} s")


asyncio.run(main())
