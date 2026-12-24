"""The turn a line runs on: one its router shares out, or the one that what started it has of its own.

A router runs ``lines`` lines at once, and each holds one of the router's
shared turns until it ends. A line may run a tool and a tool may run a line,
so a line holds its turn while it waits for a tool, and a plain tool holds its
place (:class:`~vfs.offload.ToolPlaces`) while it waits for a line. With the
shared turns alone, lines that wait for places and tools that wait for turns
hold what the other waits for, and nothing moves until a deadline passes.

So each of the two has one turn of its own, which no other holds:

- A plain tool's call has one for the lines it starts, until its function
  returns or the call ends.
- A line has one for the lines of the ``async`` tools it starts, which hold no
  place, until the line ends.

A line that finds no shared turn free takes whichever of the two comes first.
A tool's lines past that wait, whether a line started the tool or not. What
nothing above holds back, an ``async`` tool that no line and no plain tool
called, has the shared turns alone. A script a line starts, or a verb of its
own that runs a line, runs inside that line and takes no turn.

A router so runs ``lines`` lines at once, one more for each plain call in
progress, and one more beneath each line that waits for an ``async`` tool, as
deep as ``hop_budget`` lets them start one another.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator


class OwnTurn:
    """The one turn beside ``turns`` that a plain call or a line gives the lines beneath it, until it ends."""

    __slots__ = ("ended", "outer", "turn", "turns")

    def __init__(self, turns: asyncio.Semaphore, outer: OwnTurn | None, *, ended: bool = False) -> None:
        self.turns = turns
        self.outer = outer
        self.turn = asyncio.Semaphore(1)
        self.ended = ended


# The turns the running line holds, so a line run from inside it takes no second one; a tool's call starts anew.
_HELD: ContextVar[tuple[asyncio.Semaphore, ...]] = ContextVar("vfs.shell.held_turns", default=())
# The turn of its own of the nearest plain call or line above, each linked to the one above it.
_OWN: ContextVar[OwnTurn | None] = ContextVar("vfs.shell.own_turn", default=None)


def runs_inside(turns: asyncio.Semaphore) -> bool:
    """Whether the running code is part of a line that holds one of ``turns``, with no tool's call between."""
    return turns in _HELD.get()


@contextmanager
def line_on_a_turn(turns: asyncio.Semaphore) -> Generator[None]:
    """Run a line that holds a turn: what it runs itself takes none, and its ``async`` tools share one of its own."""
    held = _HELD.set((*_HELD.get(), turns))
    mine = OwnTurn(turns, _OWN.get())
    own = _OWN.set(mine)
    try:
        yield
    finally:
        mine.ended = True
        _OWN.reset(own)
        _HELD.reset(held)


@contextmanager
def tool_call(turns: asyncio.Semaphore, *, holds_place: bool) -> Generator[OwnTurn]:
    """Run a tool's call: each line it starts takes a turn, whatever line the call was made from.

    A plain call, which ``holds_place``, has a turn of its own, and the caller sets ``ended`` on it once
    the function returned. An ``async`` call has none, and its lines share the one of what called it.
    """
    held = _HELD.set(())
    mine = OwnTurn(turns, _OWN.get(), ended=not holds_place)
    own = _OWN.set(mine)
    try:
        yield mine
    finally:
        _OWN.reset(own)
        _HELD.reset(held)


async def take_turn(turns: asyncio.Semaphore) -> asyncio.Semaphore:
    """Take one of ``turns`` or the nearest turn of its own, and return the semaphore to release.

    A free turn is taken at once, a shared one first. With none free the line waits in both queues, in
    arrival order in each, and takes the turn that comes first. A line cancelled as a turn comes keeps none.
    """
    own = _own_turn(turns)
    if own is None or not turns.locked():
        await turns.acquire()
        return turns
    if not own.locked():
        await own.acquire()
        return own
    waits = [(turn, asyncio.ensure_future(turn.acquire())) for turn in (turns, own)]
    taken: asyncio.Semaphore | None = None
    try:
        await asyncio.wait([wait for _turn, wait in waits], return_when=asyncio.FIRST_COMPLETED)
        first, came = next((turn, wait) for turn, wait in waits if wait.done())
        came.result()
        taken = first
        return first
    finally:
        # Cancelling a wait that is over does nothing: a turn it brought goes back, unless it is the one taken.
        for turn, wait in waits:
            if not wait.cancel() and not wait.cancelled() and wait.exception() is None and turn is not taken:
                turn.release()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _own_turn(turns: asyncio.Semaphore) -> asyncio.Semaphore | None:
    """The turn beside ``turns`` of the nearest call or line above that has not ended, or ``None``."""
    own = _OWN.get()
    while own is not None and (own.ended or own.turns is not turns):
        own = own.outer
    return None if own is None else own.turn
