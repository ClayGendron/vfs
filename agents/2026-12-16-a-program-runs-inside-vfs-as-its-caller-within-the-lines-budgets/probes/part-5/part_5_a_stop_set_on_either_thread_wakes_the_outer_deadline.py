"""How the meter's stop wakes the outer deadline, set on the file system's loop or on the run's thread.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 300 uv run --no-sync python <this file>

The main thread's loop stands for the file system's loop; one second thread runs its own loop, as a
thread of the `vfs-programs` pool does, and every run is submitted to it with `run_coroutine_threadsafe`
and awaited on the main loop through `wrap_future`. `within` is the spec's shape: it awaits the first
of the run, the meter's stop and the deadline, the stop winning when the run has also ended.

A: Perl writes output forever; the meter's `on_output`, on the run's thread, sets the stop through
   `loop.call_soon_threadsafe` on the file system's loop. Deadline 10 s, output bound 1 MiB.
B: the same, with the stop an `asyncio.Event` of the file system's loop set directly from the run's thread.
C: Perl opens one file forever, ignoring failures; each provider call hops to the file system's loop and
   charges there, the charge past 50 setting the stop directly. Deadline 10 s.
D: Perl exits 3 at the first refused open; the run ends right behind the stop.
E: 17 runs at once, each held in a provider read, with no places: the run past wasiverse's instances
   raises, and `within` answers it as an end. Then 20 runs at once through 16 places, each place given
   back in a `finally` of the coroutine sent to the run's thread.
F: one run held in a read that, cancelled, takes 0.5 s to settle; the place's held count is read when
   `within` answers its deadline and again after the run's coroutine has ended.
"""

import asyncio
import concurrent.futures
import errno
import os
import pathlib
import shutil
import threading
import time

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p5store-h2")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402

FOREVER = '$| = 1; my $s = "x" x 65536; print $s while 1;'
OPEN_FOREVER = 'for (;;) { open(my $f, "<", "/w/a") or next; close $f; }'
OPEN_ONCE = 'for (;;) { open(my $f, "<", "/w/a") or exit 3; close $f; }'
HOLD = 'open(my $f, "<", "/w/hold") or die "open: $!"; print <$f>;'


class Meter:
    """The spec's meter: `stopped` a future of the file system's loop, the first stop winning."""

    def __init__(self, loop: asyncio.AbstractEventLoop, output_bytes: int, verb_calls: int, wrong: bool = False) -> None:
        self.loop = loop
        self.output_bytes = output_bytes
        self.verb_calls = verb_calls
        self.wrong = wrong
        self.stopped: asyncio.Future[str] = loop.create_future()
        self.event = asyncio.Event()
        self.kept = 0
        self.cut = False
        self.calls = 0
        self.charges = 0

    def _settle(self, stop: str) -> None:
        if not self.stopped.done():
            self.stopped.set_result(stop)

    def charge(self) -> int | None:
        self.charges += 1
        if self.calls >= self.verb_calls:
            self._settle("verb_calls")
            return errno.EDQUOT
        self.calls += 1
        return None

    def on_output(self, chunk: wasiverse.OutputChunk) -> None:
        if self.cut:
            return
        self.kept += len(chunk.data)
        if self.kept > self.output_bytes or chunk.cut:
            self.cut = True
            if self.wrong:
                self.event.set()
            else:
                self.loop.call_soon_threadsafe(self._settle, "output_bytes")


async def within(run: asyncio.Future, deadline_s: float, meter: Meter) -> tuple[str, str]:
    stop: asyncio.Future = asyncio.ensure_future(meter.event.wait()) if meter.wrong else meter.stopped
    timer = asyncio.ensure_future(asyncio.sleep(deadline_s))
    try:
        await asyncio.wait({run, stop, timer}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        timer.cancel()
    run_done = run.done()
    if stop.done():
        run.cancel()
        what = "output_bytes (event)" if meter.wrong else meter.stopped.result()
        return what, f"run already ended when woken: {run_done}"
    if run_done:
        exc = run.exception()
        if exc is not None:
            return "failed", f"{type(exc).__name__}: {str(exc)[:90]}"
        done = run.result()
        return "exited", f"exit {done.exit_code} trapped {done.trapped!r}"
    run.cancel()
    return "deadline", ""


class Thread:
    """One thread running its own loop, as a pool thread does."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="vfs-programs-0", daemon=True)
        self.thread.start()

    def submit(self, coro) -> asyncio.Future:
        return asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, self.loop))

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


class Charged:
    """A provider whose every call hops to the file system's loop and charges the meter there."""

    def __init__(self, fs_loop: asyncio.AbstractEventLoop, meter: Meter) -> None:
        self.fs_loop = fs_loop
        self.meter = meter

    async def _hop(self) -> None:
        async def on_fs_loop() -> int | None:
            return self.meter.charge()

        code = await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(on_fs_loop(), self.fs_loop))
        if code is not None:
            raise OSError(code, os.strerror(code))

    async def stat(self, path: str) -> Stat:
        await self._hop()
        return Stat("dir") if path == "/" else Stat("file", 3)

    async def list(self, path: str) -> list[str]:
        await self._hop()
        return ["a"]

    async def read(self, path: str) -> bytes:
        await self._hop()
        return b"ok\n"


class Held:
    """A provider whose one read waits on a gate, and, cancelled, takes `settle` seconds to end."""

    def __init__(self, gate: threading.Event, reached: list[int], settle: float = 0.0) -> None:
        self.gate = gate
        self.reached = reached
        self.settle = settle

    async def stat(self, path: str) -> Stat:
        return Stat("dir") if path == "/" else Stat("file", 3)

    async def list(self, path: str) -> list[str]:
        return ["hold"]

    async def read(self, path: str) -> bytes:
        self.reached.append(1)
        try:
            while not self.gate.is_set():
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            await asyncio.shield(asyncio.sleep(self.settle))
            raise
        return b"ok\n"


async def output_case(label: str, th: Thread, wrong: bool) -> None:
    loop = asyncio.get_running_loop()
    meter = Meter(loop, output_bytes=1 << 20, verb_calls=10_000, wrong=wrong)
    start = time.monotonic()
    run = th.submit(wasiverse.run_async(["-e", FOREVER], program="perl", on_output=meter.on_output, deadline_s=20))
    end, note = await within(run, 10.0, meter)
    print(f"{label}: end {end}; answered at {time.monotonic() - start:.2f} s of a 10 s deadline; "
          f"meter kept {meter.kept} bytes against a bound of {1 << 20}; {note}")
    try:
        await run
    except BaseException:  # noqa: BLE001 - the run was cancelled
        pass


async def charge_case(label: str, th: Thread, script: str) -> None:
    loop = asyncio.get_running_loop()
    meter = Meter(loop, output_bytes=1 << 20, verb_calls=50)
    start = time.monotonic()
    run = th.submit(wasiverse.run_async(["-e", script], program="perl",
                                        mounts=[Mount(Charged(loop, meter), "/w")], deadline_s=20))
    end, note = await within(run, 10.0, meter)
    print(f"{label}: end {end}; answered at {time.monotonic() - start:.2f} s of a 10 s deadline; "
          f"{meter.calls} charges answered, {meter.charges} asked; {note}")
    try:
        await run
    except BaseException:  # noqa: BLE001 - the run was cancelled
        pass


async def pool_case(th: Thread) -> None:
    loop = asyncio.get_running_loop()
    gate = threading.Event()
    reached: list[int] = []
    runs = [th.submit(wasiverse.run_async(["-e", HOLD], program="perl",
                                          mounts=[Mount(Held(gate, reached), "/w")], deadline_s=60))
            for _ in range(17)]
    meters = [Meter(loop, 1 << 20, 10_000) for _ in runs]
    answers = [asyncio.ensure_future(within(r, 30.0, m)) for r, m in zip(runs, meters)]
    for _ in range(300):
        await asyncio.sleep(0.05)
        if len(reached) + sum(a.done() for a in answers) >= 17:
            break
    gate.set()
    tally: dict[str, int] = {}
    for a in answers:
        end, note = await a
        key = f"{end} {note}"
        tally[key] = tally.get(key, 0) + 1
    for key, n in sorted(tally.items()):
        print(f"E1: 17 runs, no places: {n} x {key}")

    gate2 = threading.Event()
    reached2: list[int] = []
    places = asyncio.Semaphore(16)
    lock = threading.Lock()
    alive = [0, 0]

    async def body() -> wasiverse.Completed:
        with lock:
            alive[0] += 1
            alive[1] = max(alive[1], alive[0])
        try:
            return await wasiverse.run_async(["-e", HOLD], program="perl",
                                             mounts=[Mount(Held(gate2, reached2), "/w")], deadline_s=60)
        finally:
            with lock:
                alive[0] -= 1
            loop.call_soon_threadsafe(places.release)

    async def one() -> tuple[str, str]:
        await places.acquire()
        return await within(th.submit(body()), 30.0, Meter(loop, 1 << 20, 10_000))

    tasks = [asyncio.ensure_future(one()) for _ in range(20)]
    for _ in range(300):
        await asyncio.sleep(0.05)
        if len(reached2) >= 16:
            break
    gate2.set()
    ends = [await t for t in tasks]
    tally = {}
    for end, note in ends:
        tally[f"{end} {note}"] = tally.get(f"{end} {note}", 0) + 1
    print(f"E2: 20 runs through 16 places: most alive at once {alive[1]}; "
          + "; ".join(f"{n} x {k}" for k, n in sorted(tally.items())))


async def settle_case(th: Thread) -> None:
    loop = asyncio.get_running_loop()
    held = [0]
    settled = threading.Event()

    async def body() -> wasiverse.Completed:
        held[0] += 1
        try:
            return await wasiverse.run_async(["-e", HOLD], program="perl",
                                             mounts=[Mount(Held(threading.Event(), [], settle=0.5), "/w")], deadline_s=60)
        finally:
            held[0] -= 1
            settled.set()

    run = th.submit(body())
    end, _ = await within(run, 1.0, Meter(loop, 1 << 20, 10_000))
    at_answer = held[0]
    await asyncio.to_thread(settled.wait, 10)
    print(f"F: end {end}; place held when `within` answered: {at_answer}; held after the run's finally: {held[0]}")


async def main() -> None:
    th = Thread()
    try:
        await output_case("A", th, wrong=False)
        await output_case("B", th, wrong=True)
        await charge_case("C", th, OPEN_FOREVER)
        await charge_case("D", th, OPEN_ONCE)
        await pool_case(th)
        await settle_case(th)
    finally:
        th.stop()


asyncio.run(main())
