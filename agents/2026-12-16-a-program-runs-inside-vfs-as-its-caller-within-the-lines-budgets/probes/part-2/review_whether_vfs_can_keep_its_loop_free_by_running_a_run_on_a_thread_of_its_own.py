"""Review probe for part 2, round 2: whether vfs can keep its event loop free during a program's first run with no change in wasiverse.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 300 uv run --no-sync python <this file> <scratch dir>

The main loop stands for vfs's loop: a ticker yields on it every turn, and an async provider's coroutines run on it.
`run_async` runs on a worker thread inside a loop of its own (`asyncio.to_thread(asyncio.run, ...)`); each provider
call hops back to the main loop with `run_coroutine_threadsafe`. The digest and the load are wrapped to record the
thread they run on and how many main-loop ticks pass while each works. It counts; it times nothing.
"""

import asyncio
import os
import shutil
import sys
import threading
from pathlib import Path

import wasiverse
from wasiverse import Mount, Stat, _artifacts
from wasiverse._process import process

BUILD = Path("/home/user/wasi-python/build")
SCRATCH = Path(sys.argv[1]).resolve()
TICKS = {"n": 0}
LOG: list[str] = []
MAIN: dict[str, asyncio.AbstractEventLoop] = {}

_real_digest = _artifacts._digest


def _watched_digest(path):  # noqa: ANN001, ANN202
    t0 = TICKS["n"]
    out = _real_digest(path)
    LOG.append(f"digest of {Path(path).name}: thread {threading.current_thread().name}, main-loop ticks during it {TICKS['n'] - t0}")
    return out


_artifacts._digest = _watched_digest
proc = process()
_real_load = proc.load_pre_module


def _watched_load(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
    t0 = TICKS["n"]
    out = _real_load(*args, **kwargs)
    LOG.append(f"load_pre_module: thread {threading.current_thread().name}, main-loop ticks during it {TICKS['n'] - t0}")
    return out


proc.load_pre_module = _watched_load


class OnMainLoop:
    """An async provider whose every call runs as a coroutine on the main loop, as a vfs verb would."""

    def __init__(self) -> None:
        self.calls = 0
        self.threads: set[str] = set()

    async def _on_main(self, coro):  # noqa: ANN001, ANN202
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, MAIN["loop"]))

    async def _stat(self, path: str) -> Stat:
        self.calls += 1
        self.threads.add(threading.current_thread().name)
        if path == "/d.txt":
            return Stat("file", 4)
        if path == "/":
            return Stat("dir")
        raise FileNotFoundError(2, "no such file", path)

    async def _read(self, path: str) -> bytes:
        self.calls += 1
        self.threads.add(threading.current_thread().name)
        return b"abc\n"

    async def _list(self, path: str) -> list[str]:
        self.calls += 1
        self.threads.add(threading.current_thread().name)
        return ["d.txt"]

    async def stat(self, path: str) -> Stat:
        return await self._on_main(self._stat(path))

    async def read(self, path: str) -> bytes:
        return await self._on_main(self._read(path))

    async def list(self, path: str) -> list[str]:
        return await self._on_main(self._list(path))


async def ticker(stop: asyncio.Event) -> None:
    while not stop.is_set():
        TICKS["n"] += 1
        await asyncio.sleep(0)


async def main() -> None:
    MAIN["loop"] = asyncio.get_running_loop()
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    store = SCRATCH / "store"
    store.mkdir(parents=True)
    for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
        os.link(BUILD / "artifacts" / name, store / name)
    os.environ["WASIVERSE_ARTIFACTS"] = str(store)
    stop = asyncio.Event()
    tick_task = asyncio.create_task(ticker(stop))
    await asyncio.sleep(0)
    provider = OnMainLoop()
    code = "print(open('/w/d.txt').read().strip())"
    done = await asyncio.to_thread(
        asyncio.run, wasiverse.run_async(["-c", code], program="python", mounts=[Mount(provider, "/w")], deadline_s=120)
    )
    print(f"python's first run on a thread of its own: exit {done.exit_code}, stdout {done.stdout!r}, stderr {done.stderr[-120:]!r}")
    for line in LOG:
        print("   ", line)
    print("    provider calls:", provider.calls, "; the thread they ran on:", sorted(provider.threads))
    print("the main loop's thread:", threading.current_thread().name)
    stop.set()
    await tick_task


asyncio.run(main())
