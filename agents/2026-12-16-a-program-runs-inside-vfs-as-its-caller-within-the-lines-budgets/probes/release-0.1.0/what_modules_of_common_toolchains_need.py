"""What a module built by Rust, Go or C, and each program of wasiverse's own, needs of the two compile limits, what its compile
costs, and whether the toolchains' modules enter the directory they are handed.

    sh sources_of_the_toolchain_modules/build.sh <folder>
    WASIVERSE_STORE=<store> timeout 110 <python with wasiverse 0.1.0> -I <this file> <folder> <store>

The readings of time and memory are of one machine and bind no test.
"""

from __future__ import annotations

import asyncio
import resource
import sys
import time
from pathlib import Path

from wasiverse import Mount, Stat, Wasiverse

WV = Wasiverse()
MIB = 1 << 20


class Folder:
    """An async handle provider of `/work/a.txt`, whose writes are kept, logging each path asked for."""

    def __init__(self) -> None:
        self.log: list[str] = []
        self.files = {"/work/a.txt": b"alpha\n"}
        self.open_paths: dict[int, str] = {}

    async def open(self, path: str, **how: object) -> tuple[int, Stat]:
        self.log.append(f"open {path}")
        if how.get("create"):
            self.files.setdefault(path, b"")
        elif path not in (*self.files, "/", "/work"):
            raise FileNotFoundError(2, "no such file", path)
        handle = len(self.open_paths) + 1
        self.open_paths[handle] = path
        return handle, self.stat(path)

    def stat(self, path: str) -> Stat:
        return Stat("dir") if path in ("/", "/work") else Stat("file", size=len(self.files[path]))

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes:
        return self.files[self.open_paths[handle]][offset : offset + max_bytes]

    async def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> int:
        self.files[self.open_paths[handle]] += data
        return len(data)

    async def set_size(self, handle: int, size: int) -> None:
        path = self.open_paths[handle]
        self.files[path] = self.files[path][:size]

    async def close(self, handle: int, *, commit: bool = True) -> None:
        return None

    async def stat_handle(self, handle: int) -> Stat:
        return self.stat(self.open_paths[handle])

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Stat:
        self.log.append(f"stat {path}")
        if path not in (*self.files, "/", "/work"):
            raise FileNotFoundError(2, "no such file", path)
        return self.stat(path)

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> tuple[list, None]:
        return [("a.txt", "file")], None


async def least_cost(wasm: bytes) -> int:
    """The least `max_wasm_function_cost` that takes *wasm*, found without compiling it: the import check comes after."""
    low, high = 0, 1000
    while high - low > 1:
        middle = (low + high) // 2
        # A body cut at its last byte is measured whole and then refused by the parser, so nothing is compiled.
        try:
            await WV.run_wasm_async(wasm + b"\x00", ["m"], max_wasm_bytes=None, max_wasm_function_cost=middle)
        except ValueError:
            low = middle
        except RuntimeError:
            high = middle
    return high


async def main() -> None:
    folder, store = Path(sys.argv[1]), Path(sys.argv[2])
    shipped = [p for p in store.rglob("*.wasm") if p.stat().st_size < 20 * MIB]
    for path in sorted(shipped, key=lambda p: p.stat().st_size):
        body = path.read_bytes()
        print(f"{path.name}: {len(body) / MIB:.2f} MiB, takes a function cost of {await least_cost(body)}")
    for path in sorted(folder.glob("*.wasm"), key=lambda p: p.stat().st_size):
        body, files = path.read_bytes(), Folder()
        need = await least_cost(body)
        base, began = resource.getrusage(resource.RUSAGE_SELF), time.perf_counter()
        words = [f"/work/{path.name}"] + (["a.txt"] if "cat" in path.name else [])
        how = {"mounts": [Mount(files, "/", writable=True)], "cwd": "/work", "max_memory_bytes": 512 * MIB, "stdin": b"a,1\na,2.5\n"}
        done = await WV.run_wasm_async(body, words, max_wasm_function_cost=None, **how)
        now, took = resource.getrusage(resource.RUSAGE_SELF), time.perf_counter() - began
        cpu = now.ru_utime + now.ru_stime - base.ru_utime - base.ru_stime
        began = time.perf_counter()
        await WV.run_wasm_async(body, words, max_wasm_function_cost=None, **how)
        print(
            f"{path.name}: {len(body):,} bytes, takes a function cost of {need}; first run {took:.2f} s, {cpu:.1f} s of processor, "
            f"peak +{(now.ru_maxrss - base.ru_maxrss) / 1024:.0f} MiB, the next {time.perf_counter() - began:.3f} s; "
            f"exit {done.exit_code}, stopped {done.stopped!r}, out {done.stdout!r}, err {done.stderr!r}, files {files.log}"
        )


asyncio.run(main())
