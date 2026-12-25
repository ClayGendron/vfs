"""What time a script inside a line is given today, and whether an open limit can be moved when the entries run out.

The first table drives today's host with a clock of its own. A line that may take 60 seconds, as a walk may, spends some
of them before it starts a script, and the instant each host must end by is taken. On a walk the script starts while entries
are left, so its instant would be counted from its replay.

The second drives two open limits, one inside the other, as an outer line's request stands around a nested line's.
The replay takes 50 seconds of a walk that may take 60, and the live part takes 25 of its 30. The limits are left as
they were opened, or moved when the entries run out.

Run with: uv run python <this file>. The clocks are the probe's own, and no real time is slept.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, deadline
from vfs.shell import host as shell_host

ANN = Authority.of(Principal("ann"))
Host = shell_host._Host
REPLAY, LIVE, BUDGET, STOPS = 50, 25, 30, 1


class SteppedLoop(asyncio.SelectorEventLoop):
    """A loop whose clock moves only when a probe moves it."""

    now = 0.0

    def time(self) -> float:
        return self.now


async def today() -> None:
    real_init, real_monotonic = Host.__init__, deadline.monotonic
    ends: list[float] = []
    clock = {"now": 1000.0}

    def init(self, fs, authority, verb_calls, until=None, **kw):
        real_init(self, fs, authority, verb_calls, until, **kw)
        ends.append(until.at - 1000.0)
        if len(ends) == 1:
            clock["now"] += spent

    Host.__init__, deadline.monotonic = init, lambda: clock["now"]
    print("| Seconds spent before the script starts | The line must end by | The script must end by |")
    print("|---|---|---|")
    try:
        for spent in (0, 12, 40):
            ends.clear()
            clock["now"] = 1000.0
            fs = AsyncVirtualFileSystem()
            await fs.write(path="/s.sh", content="echo in\n", authority=ANN)
            clock["now"] = 1000.0
            await shell_host.run_line(fs, "bash /s.sh", ANN, deadline=deadline.Deadline.after(60))
            await fs.close()
            print(f"| {spent} | {ends[0]:g} | {ends[1]:g} |")
    finally:
        Host.__init__, deadline.monotonic = real_init, real_monotonic


def limits(moved: bool) -> str:
    """How a nested live part ends under two open limits: the outer opened at the walk's start, the inner after it."""
    loop = SteppedLoop()

    async def pass_time(seconds: float) -> None:
        for _ in range(int(seconds)):
            loop.now += 1
            await asyncio.sleep(0)

    async def nested(outer: asyncio.Timeout) -> str:
        # Today's rule gives the script 30 seconds from its start; the decided one gives it the walk's.
        async with asyncio.timeout(STOPS * BUDGET * 2 if moved else BUDGET) as inner:
            await pass_time(REPLAY)
            if moved:
                for scope in (outer, inner):
                    scope.reschedule(loop.time() + BUDGET)
            await pass_time(LIVE)
            return "came to its end"

    async def line() -> str:
        try:
            async with asyncio.timeout(STOPS * BUDGET * 2) as outer:
                return await nested(outer)
        except TimeoutError:
            return f"timed out at {loop.now:g}"

    try:
        return loop.run_until_complete(line())
    finally:
        loop.close()


asyncio.run(today())
print("\nA replay of 50 seconds and then a live part of 25, inside a script, where the walk may take 60:\n")
print(f"- each limit left as it was opened: {limits(moved=False)}")
print(f"- each open limit moved when the entries run out: {limits(moved=True)}")
