"""A counted clock for the stages that read ``vfs.deadline``, and the sweep that cuts a call at each of its reads.

``vfs.deadline`` reads one clock for every stage that bounds its work, so a
test replaces that one name. ``LateClock`` stands still for a number of
reads and is past every wall from then on. ``answers_cut_at_each_read``
runs one call again and again, the clock going late one read later each
time, so every place the call reads its deadline cuts it once. No test
that uses either reads the runner's clock.

``MovedClock`` is for a call that waits on the event loop until its
deadline: the runner's clock goes on, and the test moves it past the
deadline when the call stands where it should be cut. The deadline can then
be a long one, so a slow runner never cuts a call that is to succeed.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, TypeVar

from vfs import deadline as deadline_module

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    import pytest

# Spelled pre-PEP-695: type-parameter syntax is 3.12+, above the floor.
T = TypeVar("T")

PAST_EVERY_WALL = 1e9


class LateClock:
    """A fake monotonic clock: 0.0 until its *late_from*-th read, past every wall from then on."""

    def __init__(self, late_from: int) -> None:
        self.late_from = late_from
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        return 0.0 if self.reads < self.late_from else PAST_EVERY_WALL


async def answers_cut_at_each_read(monkeypatch: pytest.MonkeyPatch, call: Callable[[], Awaitable[T]]) -> list[T]:
    """What *call* answers when the clock goes late at its second read, its third, and so on to its last.

    The first read is the one that sets the deadline, so it stays early.
    The sweep ends at the first run that returns before the clock goes
    late; that run was cut nowhere and its answer is not kept. The clock
    stands still again when the sweep returns.
    """
    answers: list[T] = []
    late_from = 2
    try:
        while True:
            clock = LateClock(late_from)
            monkeypatch.setattr(deadline_module, "monotonic", clock)
            answer = await call()
            if clock.reads < late_from:
                return answers
            answers.append(answer)
            late_from += 1
    finally:
        monkeypatch.setattr(deadline_module, "monotonic", lambda: 0.0)


class MovedClock:
    """The clock ``vfs.deadline`` reads and the running loop's own, moved forward together by :meth:`advance`.

    A wait for a deadline is a timer of the loop, so moving the first clock alone would leave the caller asleep.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        loop = asyncio.get_running_loop()
        wall, ticks = deadline_module.monotonic, loop.time
        self.ahead = 0.0
        monkeypatch.setattr(deadline_module, "monotonic", lambda: wall() + self.ahead)
        monkeypatch.setattr(loop, "time", lambda: ticks() + self.ahead)

    def advance(self, seconds: float) -> None:
        """Move both clocks *seconds* forward, so every deadline sooner than that has passed."""
        self.ahead += seconds
