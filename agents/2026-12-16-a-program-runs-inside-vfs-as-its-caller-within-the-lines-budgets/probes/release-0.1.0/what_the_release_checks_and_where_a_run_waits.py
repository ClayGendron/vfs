"""What wasiverse 0.1.0 refuses of a changed store, and which waits hold a worker, the loop or the caller.

    timeout 60 <python with wasiverse 0.1.0> -I <this file> <store> <cache> <empty scratch folder>

The scratch folder must be on the store's own disk: the probe links the Python set into it and changes the links' copies,
never the store. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import contextvars
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from wasiverse import Mount, NotDownloaded, Stat, Wasiverse

STORE, CACHE, SCRATCH = sys.argv[1:4]
W = Wasiverse(STORE, cache_dir=CACHE)
CALLER: contextvars.ContextVar[str] = contextvars.ContextVar("caller", default="nobody")


class Slow:
    """A provider of one file, whose read waits."""

    def __init__(self, wait: float = 0) -> None:
        self.wait, self.seen, self.log = wait, set(), []

    async def stat(self, path: str) -> Stat:
        return Stat("dir") if path == "/" else Stat("file", size=2)

    async def list(self, path: str) -> list[tuple[str, str]]:
        return [("a", "file")]

    async def read(self, path: str) -> bytes:
        self.seen.add(CALLER.get())
        try:
            await asyncio.sleep(self.wait)
        except asyncio.CancelledError:
            self.log.append("cancelled")
            raise
        self.log.append("finished")
        return b"x\n"

    async def write(self, path: str, data: bytes) -> None:
        self.log.append(f"write of {len(data)} bytes")

    async def unused(self, *paths: str) -> None:
        raise PermissionError(paths)

    mkdir = remove = rmdir = rename = unused


async def awk(files: Slow, caller: str = "ann", **limits: object):
    CALLER.set(caller)
    return await W.run_async("awk", ["{print}", "/a"], mounts=[Mount(files, "/")], **limits)


def changed_store() -> None:
    release = next(name for name in os.listdir(STORE) if name.startswith("wasiverse-"))
    source, copy = os.path.join(STORE, release, "python"), os.path.join(SCRATCH, release, "python")
    os.makedirs(copy)
    for name in os.listdir(source):
        os.link(os.path.join(source, name), os.path.join(copy, name))
    changed = Wasiverse(SCRATCH, cache_dir=CACHE)
    for name in ("python-stdlib.zip", "python-snapshot.wasm", "SHA256SUMS"):
        path = os.path.join(copy, name)
        body = bytearray(open(path, "rb").read())
        body[len(body) // 2] ^= 1
        os.remove(path)
        with open(path, "wb") as file:
            file.write(body)
        try:
            print(f"one byte of {name} changed: ran, exit {changed.run('python3', ['-c', 'print(1)']).exit_code}")
        except NotDownloaded as error:
            print(f"one byte of {name} changed: NotDownloaded, {str(error).split('(')[0]}")
        os.remove(path)
        os.link(os.path.join(source, name), path)
    os.remove(os.path.join(copy, "python-stdlib.zip"))
    listed = [program.downloaded for program in changed.catalog() if program.name == "python"]
    print(f"the library removed: downloaded is {listed[0]}")


async def main() -> None:
    changed_store()
    ann, bob = Slow(), Slow()
    await asyncio.gather(awk(ann, "ann"), awk(bob, "bob"))
    print(f"the caller each provider saw: {ann.seen} {bob.seen}")
    with ThreadPoolExecutor(2) as two:
        start = time.perf_counter()
        await asyncio.gather(*[awk(Slow(1), executor=two) for _ in range(8)])
        print(f"8 runs each waiting 1 s on a file, on 2 workers: {time.perf_counter() - start:.2f} s in all")
    slow, start = Slow(3), time.perf_counter()
    done = await awk(slow, timeout_s=1)
    print(
        f"timeout_s=1 over a read of 3 s: {done.stopped!r} after {time.perf_counter() - start:.2f} s, read {slow.log}"
    )
    slow, start = Slow(3), time.perf_counter()
    try:
        await asyncio.wait_for(awk(slow), 1)
    except TimeoutError:
        print(f"a deadline of 1 s around the call: ended after {time.perf_counter() - start:.2f} s, read {slow.log}")
    files = Slow()
    await W.run_async("awk", ['BEGIN{print "hi" > "/b"}'], mounts=[Mount(files, "/", writable=True)])
    print(f"a program that writes one file: {files.log}")


asyncio.run(main())
