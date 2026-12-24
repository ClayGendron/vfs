"""Review probe for part 2: on which thread a program's first run in a process verifies and loads its files.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 300 uv run --no-sync python <this file> <scratch dir>

A ticker coroutine yields to the loop over and over beside one `run_async`. The digest and the module load are
wrapped to record the thread they run on and how many ticks the ticker made while each ran. Equal tick counts at
entry and exit mean no other coroutine on the loop ran while it worked. It counts; it times nothing.
"""

import asyncio
import os
import shutil
import sys
import threading
from pathlib import Path

import wasiverse
from wasiverse import _artifacts
from wasiverse._process import process

BUILD = Path("/home/user/wasi-python/build")
SCRATCH = Path(sys.argv[1]).resolve()
TICKS = {"n": 0}
LOG: list[str] = []

_real_digest = _artifacts._digest


def _watched_digest(path):  # noqa: ANN001, ANN202
    t0 = TICKS["n"]
    out = _real_digest(path)
    LOG.append(f"digest of {Path(path).name} ({os.path.getsize(path):,} bytes): thread {threading.current_thread().name}, ticks during it {TICKS['n'] - t0}")
    return out


_artifacts._digest = _watched_digest
proc = process()
_real_load = proc.load_pre_module


def _watched_load(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
    t0 = TICKS["n"]
    out = _real_load(*args, **kwargs)
    LOG.append(f"load_pre_module of {Path(args[1]).name}: thread {threading.current_thread().name}, ticks during it {TICKS['n'] - t0}")
    return out


proc.load_pre_module = _watched_load


async def ticker(stop: asyncio.Event) -> None:
    while not stop.is_set():
        TICKS["n"] += 1
        await asyncio.sleep(0)


async def main() -> None:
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
    for i in (1, 2):
        LOG.clear()
        before = TICKS["n"]
        done = await wasiverse.run_async(["-c", "print(1)"], program="python", deadline_s=120)
        print(f"--- python run {i}: exit {done.exit_code}, ticks across the whole run {TICKS['n'] - before}")
        for line in LOG:
            print("   ", line)
    print("the loop's thread:", threading.current_thread().name)
    stop.set()
    await tick_task


asyncio.run(main())
