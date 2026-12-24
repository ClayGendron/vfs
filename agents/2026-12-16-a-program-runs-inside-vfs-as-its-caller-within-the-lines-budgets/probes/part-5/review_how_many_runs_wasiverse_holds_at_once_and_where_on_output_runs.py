"""How many runs the built wasiverse holds alive at once, and on which thread `on_output` is called.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 300 uv run --no-sync python <this file>

Part A starts 20 Perl runs at once through `run_async`, each blocked in one provider read until all
have been given time to start, and counts how many reached the provider and how many raised, and what.
Part B records the thread name `on_output` is called on, beside the thread running the event loop.
Part C reads wasiverse's own figures: the worker pool's width and the pooled engine's instance count.
"""

import asyncio
import os
import pathlib
import shutil
import threading

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p5rstore")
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
from wasiverse._process import process  # noqa: E402

N = 20


class Held:
    """An async path provider whose one file's read waits on a shared event."""

    def __init__(self, gate: asyncio.Event, reached: list[int]) -> None:
        self.gate = gate
        self.reached = reached

    async def stat(self, path: str) -> Stat:
        if path == "/":
            return Stat("dir")
        return Stat("file", 3)

    async def list(self, path: str) -> list[str]:
        return ["hold"]

    async def read(self, path: str) -> bytes:
        self.reached.append(1)
        await self.gate.wait()
        return b"ok\n"


async def part_a() -> None:
    gate = asyncio.Event()
    reached: list[int] = []
    script = 'open(my $f, "<", "/w/hold") or die "open: $!"; print <$f>;'

    async def one(i: int) -> str:
        try:
            done = await wasiverse.run_async(
                ["-e", script], program="perl", mounts=[Mount(Held(gate, reached), "/w")], deadline_s=60
            )
        except BaseException as exc:  # noqa: BLE001 - the probe reports whatever ended the run
            return f"raised {type(exc).__name__}: {str(exc)[:120]}"
        return f"exit={done.exit_code} trapped={done.trapped!r} out={done.stdout!r}"

    tasks = [asyncio.create_task(one(i)) for i in range(N)]
    for _ in range(200):
        await asyncio.sleep(0.05)
        if len(reached) + sum(t.done() for t in tasks) >= N:
            break
    print(f"A: {N} runs started at once; {len(reached)} reached the provider read while held; "
          f"{sum(t.done() for t in tasks)} had already ended")
    gate.set()
    results = await asyncio.gather(*tasks)
    tally: dict[str, int] = {}
    for r in results:
        tally[r] = tally.get(r, 0) + 1
    for r, n in sorted(tally.items()):
        print(f"A:   {n} x {r}")


async def part_b() -> None:
    names: set[str] = set()

    def on_output(chunk: object) -> None:
        names.add(threading.current_thread().name)

    done = await wasiverse.run_async(
        ["-e", 'print "x" x 100000; print STDERR "y"'], program="perl", on_output=on_output
    )
    print(f"B: exit={done.exit_code}; loop thread {threading.current_thread().name!r}; on_output called on {sorted(names)}")


def part_c() -> None:
    print(f"C: wasiverse worker pool width {process().get_executor()._max_workers} "
          f"(defaults().async_workers = min(8, cpu_count) = {wasiverse.defaults().async_workers}); "
          f"os.cpu_count() = {os.cpu_count()}")


async def main() -> None:
    await part_a()
    await part_b()
    part_c()


asyncio.run(main())
