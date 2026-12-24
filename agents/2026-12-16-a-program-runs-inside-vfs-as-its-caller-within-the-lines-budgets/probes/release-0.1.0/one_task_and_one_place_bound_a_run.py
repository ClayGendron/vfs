"""Whether one task, one future and one of vfs's own places bound a run of wasiverse 0.1.0 on one event loop.

From the repository's root, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 60 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The bounding function takes a place, starts the run as a task whose done callback gives the place back, and answers at the
first of the run's end, a stop and the deadline. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

import wasiverse
from wasiverse import Completed, Errno, Mount, OutputChunk, Stat

from vfs.deadline import Deadline
from vfs.offload import ToolPlaces

PLACES = ToolPlaces(2)


class Meter:
    """One run's counts: its verb calls and its output, and the future its first stop settles."""

    def __init__(self, verb_calls: int, output_bytes: int) -> None:
        self.verb_calls, self.output_bytes, self.spent = verb_calls, output_bytes, 0
        self.kept = {"stdout": bytearray(), "stderr": bytearray()}
        self.stopped: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    def stop(self, why: str) -> None:
        if not self.stopped.done():
            self.stopped.set_result(why)

    def charge(self) -> Errno | None:
        if self.stopped.done() or self.spent >= self.verb_calls:
            self.stop("verb_calls")
            return Errno.EDQUOT
        self.spent += 1
        return None

    def on_output(self, chunk: OutputChunk) -> None:
        if self.stopped.done():
            return
        room = self.output_bytes - sum(map(len, self.kept.values()))
        self.kept[chunk.stream] += chunk.data[:room]
        if len(chunk.data) > room or chunk.truncated:
            self.stop("output_bytes")


class Charged:
    """A path provider of one file whose every `stat` and `read` is charged, and whose read may wait."""

    def __init__(self, meter: Meter, wait: float = 0) -> None:
        self.meter, self.wait, self.verbs, self.refused = meter, wait, 0, 0

    async def verb(self, answer: object, wait: float = 0) -> object:
        if (refused := self.meter.charge()) is not None:
            self.refused += 1
            return refused
        self.verbs += 1
        await asyncio.sleep(wait)
        return answer

    async def stat(self, path: str) -> object:
        return Stat("dir") if path == "/" else await self.verb(Stat("file", size=2))

    async def list(self, path: str) -> list[tuple[str, str]]:
        return [("a", "file")]

    async def read(self, path: str) -> object:
        return await self.verb(b"x\n", self.wait)


async def within(start: Callable[[], Awaitable[Completed]], deadline: Deadline, meter: Meter) -> tuple[str, object]:
    if await PLACES.acquire(deadline) is None:
        return "not started", None
    task = asyncio.ensure_future(start())
    task.add_done_callback(lambda _: PLACES.release())
    LEFT.append(task)
    await asyncio.wait({task, meter.stopped}, timeout=deadline.remaining(), return_when=asyncio.FIRST_COMPLETED)
    if meter.stopped.done():
        task.cancel()
        return meter.stopped.result(), None
    if task.done():
        return "ended", task.exception() or task.result().exit_code
    task.cancel()
    return "deadline", None


LEFT: list[asyncio.Future[Completed]] = []


async def case(
    name: str, program: str, *, seconds: float = 20, verbs: int = 50, output: int = 1000, wait: float = 0
) -> None:
    meter = Meter(verbs, output)
    files = Charged(meter, wait)
    started = time.perf_counter()
    end = await within(
        lambda: wasiverse.run_async(
            "awk", [program], mounts=[Mount(files, "/")], max_output_bytes=output, on_output=meter.on_output
        ),
        Deadline.after(seconds),
        meter,
    )
    held = PLACES.held_count
    await asyncio.wait({LEFT[-1]})
    await asyncio.sleep(0)
    print(
        f"{name}: {end}, kept {len(meter.kept['stdout'])}+{len(meter.kept['stderr'])}, verbs {files.verbs}, refused {files.refused}, "
        f"places held at the answer {held} and once settled {PLACES.held_count}, {time.perf_counter() - started:.2f} s"
    )


async def main() -> None:
    again = 'BEGIN{while (1) {getline x < "/a"; close("/a")}}'
    await case("a run that ends", 'BEGIN{print "hi"; exit 3}')
    await case("verb calls past 50", again)
    await case(
        "a program that exits 0 at its refused call", 'BEGIN{while ((getline x < "/a") > 0) close("/a"); exit 0}'
    )
    await case("output forever", 'BEGIN{while (1) print "0123456789"}')
    await case(
        "output past 1,000 over two streams of 600",
        'BEGIN{for (i = 0; i < 60; i++) {print "123456789"; print "123456789" > "/dev/stderr"}}',
    )
    await case("exactly 1,000 bytes", 'BEGIN{for (i = 0; i < 100; i++) print "123456789"}')
    await case("a read of 9 s, a deadline of 0.3 s", again, seconds=0.3, wait=9)
    holders = [asyncio.ensure_future(case(f"holder {n}", again, seconds=0.5, wait=9)) for n in range(2)]
    await asyncio.sleep(0.05)
    print(
        "a third run, both places held, a deadline of 0.2 s:",
        await within(lambda: 1 / 0, Deadline.after(0.2), Meter(1, 1)),
    )
    await asyncio.gather(*holders)


asyncio.run(main())
