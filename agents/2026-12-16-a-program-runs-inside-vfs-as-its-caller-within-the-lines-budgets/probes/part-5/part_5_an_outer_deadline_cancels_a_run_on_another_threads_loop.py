"""A prototype of vfs's outer deadline over a run that runs on a thread of its own, with its file calls on vfs's loop.

Nothing is installed. The built wasiverse package is put on the path through a scratch directory that holds one
symbolic link to it, and the probe runs in vfs's environment:

    mkdir -p <scratch>/wv && ln -sfn /home/user/wasi-python/.venv/lib/python3.13/site-packages/wasiverse <scratch>/wv/
    cd /home/user/vfs && PYTHONPATH=<scratch>/wv timeout 300 uv run --no-sync python <this file>

It sets WASIVERSE_ARTIFACTS to a store of hard links holding the Python set. The main loop is vfs's loop. A pool
thread runs one event loop of its own for its life; a run is started there by `run_coroutine_threadsafe`, and the
main loop awaits `asyncio.wrap_future` of it. Each provider call hops to the main loop and makes one vfs verb as a
named caller. A policy holds a chosen verb for 3 s, standing for a verb in flight. `within` is the prototype: it
answers at the deadline, cancels the run's wrapped future and does not wait for the run to settle. The probe counts
the verbs started, finished and cancelled, the provider calls made after the answer, the files the store holds, the
run's task's end on its thread, and the program loads. Clock readings are research only.
"""

from __future__ import annotations

import asyncio
import os
import pathlib
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p5store-deadline")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy  # noqa: E402
from vfs.steps import ReadStep, WriteStep  # noqa: E402

ANN = Authority.of(Principal("ann"))
SYSTEM = Authority.system()
HOLD: dict[str, str | None] = {"path": None}
EVENTS: list[str] = []


@policy
async def hold_read(step: ReadStep) -> Decision:
    return await _hold(str(step.path))


@policy
async def hold_write(step: WriteStep) -> Decision:
    return await _hold(str(step.path))


async def _hold(path: str) -> Decision:
    if HOLD["path"] is not None and path == HOLD["path"]:
        EVENTS.append(f"verb at {path} held")
        try:
            await asyncio.sleep(3.0)
        except asyncio.CancelledError:
            EVENTS.append(f"verb at {path} cancelled while held")
            raise
        EVENTS.append(f"verb at {path} released")
    return Decision.allow()


class Verbs:
    """A writable async path provider mounted at /w whose every call is one vfs verb as ann on the main loop."""

    def __init__(self, fs: AsyncVirtualFileSystem, main: asyncio.AbstractEventLoop) -> None:
        self.fs, self.main = fs, main
        self.started = self.finished = self.cancelled = 0
        self.after_answer = 0
        self.answered = False

    async def _hop(self, coro):  # noqa: ANN001, ANN202
        if self.answered:
            self.after_answer += 1
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(self._counted(coro), self.main))

    async def _counted(self, coro):  # noqa: ANN001, ANN202
        self.started += 1
        try:
            out = await coro
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        self.finished += 1
        return out

    async def _stat(self, path: str) -> Stat:
        r = await self.fs.stat("/w" + path if path != "/" else "/w", authority=ANN)
        if not r.rows:
            raise FileNotFoundError(2, "no", path)
        return Stat("dir" if r.rows[0].kind == "directory" else "file", r.rows[0].size_bytes or 0)

    async def _read(self, path: str) -> bytes:
        r = await self.fs.read("/w" + path, authority=ANN)
        if not r.rows:
            raise FileNotFoundError(2, "no", path)
        return (r.rows[0].content or "").encode()

    async def _write(self, path: str, data: bytes) -> None:
        await self.fs.write(path="/w" + path, content=data.decode(), authority=ANN)

    async def stat(self, path: str) -> Stat:
        return await self._hop(self._stat(path))

    async def list(self, path: str) -> list[str]:
        return []

    async def read(self, path: str) -> bytes:
        return await self._hop(self._read(path))

    async def write(self, path: str, data: bytes) -> None:
        return await self._hop(self._write(path, data))

    async def mkdir(self, path: str) -> None: ...
    async def remove(self, path: str) -> None: ...
    async def rmdir(self, path: str) -> None: ...
    async def rename(self, src: str, dst: str) -> None: ...


class RunThread:
    """One pool thread running an event loop of its own for its life."""

    def __init__(self) -> None:
        self.ready = threading.Event()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vfs-programs")
        self.pool.submit(self._serve)
        self.ready.wait()

    def _serve(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.ready.set()
        self.loop.run_forever()

    def start(self, coro, ended: threading.Event):  # noqa: ANN001, ANN201
        async def tracked():  # noqa: ANN202
            try:
                return await coro
            finally:
                ended.set()

        assert self.loop is not None
        return asyncio.wrap_future(asyncio.run_coroutine_threadsafe(tracked(), self.loop))


async def within(run, seconds: float):  # noqa: ANN001, ANN201
    """The prototype: the run's end by `seconds`, or 'deadline' then, never waiting for a cancelled run to settle."""
    task = asyncio.ensure_future(run)
    done, _ = await asyncio.wait({task}, timeout=seconds)
    if task in done:
        return task.result()
    task.cancel()
    return "deadline"


async def scenario(label: str, fs, thread: RunThread, code: str, hold: str | None, seconds: float) -> None:  # noqa: ANN001
    HOLD["path"] = hold
    EVENTS.clear()
    provider = Verbs(fs, asyncio.get_running_loop())
    ended = threading.Event()
    loaded_before = wasiverse.stats()["loaded"]
    t0 = time.perf_counter()
    run = thread.start(
        wasiverse.run_async(["-c", code], program="python3", mounts=[Mount(provider, "/w", writable=True)], deadline_s=60),
        ended,
    )
    end = await within(run, seconds)
    answered_at = time.perf_counter() - t0
    provider.answered = True
    ended_at_answer = ended.is_set()
    for _ in range(400):
        if ended.is_set():
            break
        await asyncio.sleep(0.01)
    settled_at = time.perf_counter() - t0
    await asyncio.sleep(3.5)
    files = sorted(str(r.path) for r in (await fs.ls("/w", authority=SYSTEM)).rows)
    shown = end if end == "deadline" else f"exit {end.exit_code} trapped {end.trapped!r} stdout {end.stdout[-60:]!r}"
    print(f"--- {label}")
    print(f"  end: {shown}; answered at {answered_at:.2f}s; run's task ended at the answer: {ended_at_answer}; "
          f"ended by {settled_at:.2f}s: {ended.is_set()} (research only)")
    print(f"  verbs started {provider.started}, finished {provider.finished}, cancelled {provider.cancelled}; "
          f"provider calls after the answer {provider.after_answer}")
    print(f"  policy events: {EVENTS}")
    print(f"  files under /w: {files}; program loads during the run: {wasiverse.stats()['loaded'] - loaded_before}")


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[hold_read, hold_write])
    await fs.mkdir("/w", authority=SYSTEM)
    await fs.write(path="/w/a.txt", content="alpha\n", authority=SYSTEM)
    await fs.grant("/w", "ann", "read_write", authority=SYSTEM)
    thread = RunThread()
    await scenario("first run in the process, deadline 0.05 s during the load", fs, thread, "print('ran')", None, 0.05)
    await scenario("the next run after it", fs, thread, "print('ran')", None, 30.0)
    await scenario("a read held 3 s, deadline 1 s", fs, thread, "print(open('/w/a.txt').read())", "/w/a.txt", 1.0)
    await scenario(
        "one write lands, the second is held 3 s, deadline 1 s",
        fs,
        thread,
        "open('/w/one.txt','w').write('1')\nopen('/w/two.txt','w').write('2')\nopen('/w/three.txt','w').write('3')",
        "/w/two.txt",
        1.0,
    )
    await scenario("a tight loop with no file call, deadline 1 s", fs, thread, "while True: pass", None, 1.0)
    await scenario("a run that ends in time", fs, thread, "print(open('/w/a.txt').read().strip())", None, 30.0)
    await fs.close()
    assert thread.loop is not None
    thread.loop.call_soon_threadsafe(thread.loop.stop)
    thread.pool.shutdown(wait=True)


asyncio.run(main())
