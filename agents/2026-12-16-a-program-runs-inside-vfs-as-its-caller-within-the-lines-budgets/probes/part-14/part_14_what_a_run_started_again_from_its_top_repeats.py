"""What a program started again from its first line repeats, and what order its file calls keep.

Asks: (A) a Python program that appends to a file and then reaches a step a person must answer
is ended at that step and started again: is its append made twice? (B) the same program with
the asked step as its first change: is the second run's sequence of file calls, up to the step,
the first run's, and does the store end as one run would leave it? (C) a program that stats the
names of a `set` in iteration order: is the order of its calls the same from run to run, without
and with a seeded `DeterminismConfig`?

The "ask" is simulated: the provider's call at the asked step waits, and the run is cancelled,
as vfs's outer deadline cancels a run (part 5, decision 18).

Run from /home/user/wasi-python against the built wheel:
    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 600 uv run --no-sync python \
      /home/user/vfs/agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_a_run_started_again_from_its_top_repeats.py
"""

from __future__ import annotations

import asyncio

import wasiverse
from wasiverse import DeterminismConfig, Mount, Stat


class Store:
    """A writable async path provider over a dict, which can hold one call as the asked step."""

    def __init__(self, files: dict[str, bytes], ask: tuple[str, str] | None) -> None:
        self.files = files
        self.ask = ask
        self.calls: list[tuple[str, str]] = []
        self.asked = asyncio.Event()

    async def _maybe_ask(self, op: str, path: str) -> None:
        self.calls.append((op, path))
        if self.ask == (op, path):
            self.asked.set()
            await asyncio.Event().wait()

    async def stat(self, path):
        self.calls.append(("stat", path))
        if path in self.files:
            return Stat("file", len(self.files[path]))
        if path in ("/", ""):
            return Stat("dir")
        raise FileNotFoundError(2, "absent", path)

    async def list(self, path):
        self.calls.append(("list", path))
        return sorted(p.lstrip("/") for p in self.files)

    async def read(self, path):
        self.calls.append(("read", path))
        if path not in self.files:
            raise FileNotFoundError(2, "absent", path)
        return self.files[path]

    async def write(self, path, data):
        await self._maybe_ask("write", path)
        self.files[path] = bytes(data)

    async def mkdir(self, path):
        self.calls.append(("mkdir", path))

    async def remove(self, path):
        await self._maybe_ask("remove", path)
        self.files.pop(path, None)

    async def rmdir(self, path):
        self.calls.append(("rmdir", path))

    async def rename(self, src, dst):
        self.calls.append(("rename", src))
        self.files[dst] = self.files.pop(src)


async def attempt(code: str, files: dict[str, bytes], ask: tuple[str, str] | None, **kw):
    store = Store(files, ask)
    task = asyncio.ensure_future(
        wasiverse.run_async(["-c", code], mounts=[Mount(store, "/w", writable=True)], deadline_s=120, **kw)
    )
    waiter = asyncio.ensure_future(store.asked.wait())
    done, _ = await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    if task not in done:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        waiter.cancel()
        return store, "ended at the ask"
    waiter.cancel()
    completed = task.result()
    return store, f"exit {completed.exit_code} stdout {completed.stdout!r}"


APPEND_THEN_ASK = """
with open('/w/log.txt') as f:
    old = f.read()
with open('/w/log.txt', 'w') as f:
    f.write(old + 'ran\\n')
import os
os.remove('/w/old.txt')
print('done')
"""

ASK_FIRST = """
with open('/w/in.txt') as f:
    data = f.read()
with open('/w/out.txt', 'w') as f:
    f.write(data.upper())
with open('/w/log.txt', 'a') as f:
    f.write('ran\\n')
print('done')
"""

SET_ORDER = """
import os
names = {'alpha.txt', 'beta.txt', 'gamma.txt', 'delta.txt', 'epsilon.txt', 'zeta.txt'}
for n in names:
    try:
        os.stat('/w/' + n)
    except OSError:
        pass
print(','.join(n[0] for n in names))
"""


async def main() -> None:
    print("== A. a change before the ask, then the run started again")
    files = {"/log.txt": b"", "/old.txt": b"x"}
    store, end = await attempt(APPEND_THEN_ASK, files, ("remove", "/old.txt"))
    print("first run:", end, "| log.txt now:", files["/log.txt"])
    store, end = await attempt(APPEND_THEN_ASK, files, None)
    print("second run:", end, "| log.txt now:", files["/log.txt"], "| old.txt present:", "/old.txt" in files)

    print("== B. the asked step is the first change")
    files = {"/in.txt": b"abc\n", "/log.txt": b""}
    first, end1 = await attempt(ASK_FIRST, files, ("write", "/out.txt"))
    print("first run:", end1, "| store after it:", dict(files))
    second, end2 = await attempt(ASK_FIRST, files, None)
    upto = first.calls
    print("second run:", end2, "| store after it:", dict(files))
    print("calls of the first run:", len(upto), "| the second run's first", len(upto), "calls equal them:", second.calls[: len(upto)] == upto)

    print("== C. the order of calls over a set, run to run")
    names = {"/" + n: b"" for n in ("alpha.txt", "gamma.txt", "zeta.txt")}
    orders = []
    for _ in range(4):
        _, end = await attempt(SET_ORDER, dict(names), None)
        orders.append(end)
    print("no determinism, four runs:", orders, "| all equal:", len(set(orders)) == 1)
    seeded = []
    for _ in range(3):
        _, end = await attempt(SET_ORDER, dict(names), None, determinism=DeterminismConfig(seed=b"\x01" * 32))
        seeded.append(end)
    print("seeded DeterminismConfig, three runs:", seeded, "| all equal:", len(set(seeded)) == 1)


asyncio.run(main())
