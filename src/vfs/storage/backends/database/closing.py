"""What a storage's close needs: the count of the sessions in hand, and the refusal of every later one.

A close disposes the engine, and SQLAlchemy puts a new pool in the place
of the old one. So a session asked for after a close would open the
database again, and nothing would close it: a SQLite file is left with
its ``-wal`` and ``-shm`` files beside it. A session in hand as the
engine is disposed gives its connection back to a pool that nobody
closes, and where the database lives in one connection it loses it in
the middle of a statement, which then never ends.

So a storage's sessions come through one gate. A close shuts it and waits
for the sessions in hand, each of which runs to its end. A session asked
for once the gate is shut is refused with :class:`StorageClosed`, and so
is one that was waiting for its turn: an attempt that is run again, and
the next session of a verb that takes several. A close that is cut short
leaves the dispose to the last session in hand.

The gate stays shut until the storage's host starts it again.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Final, cast

from sqlalchemy.exc import InvalidRequestError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession

STORAGE_CLOSED: Final = "the storage is closed; its host starts it again with first_touch()"
"""What a session asked for after a close is refused with."""


class StorageClosed(InvalidRequestError):  # noqa: N818 — it names the state the storage is in
    """A session was asked for after the storage was closed.

    It is one of SQLAlchemy's own errors, so whatever answers a failed
    statement answers it too, and no retry runs it again.
    """

    def __init__(self) -> None:
        super().__init__(STORAGE_CLOSED)


class SessionGate:
    """A session factory that counts the sessions in hand, and refuses every session once it is shut."""

    def __init__(self, factory: Callable[[], AsyncSession]) -> None:
        self._factory = factory
        self._shut = False
        self._in_hand = 0
        self._emptied: asyncio.Event | None = None
        self._at_last: Callable[[], Awaitable[None]] | None = None

    def __call__(self) -> AsyncSession:
        return cast("AsyncSession", GatedSession(self._factory(), self))

    @property
    def is_shut(self) -> bool:
        """Whether the storage is closed."""
        return self._shut

    def shut(self) -> None:
        """Refuse every session asked for from now on; those in hand run to their end."""
        self._shut = True

    def open(self) -> None:
        """Let sessions through again, and drop the dispose a close that was cut short had left behind."""
        self._shut = False
        self._at_last = None

    async def emptied(self) -> None:
        """Wait until no session is in hand."""
        while self._in_hand:
            # Made at the wait, so it belongs to the loop of the close and not to an earlier one's.
            if self._emptied is None:
                self._emptied = asyncio.Event()
            await self._emptied.wait()

    async def dispose_once_empty(self, dispose: Callable[[], Awaitable[None]]) -> None:
        """Run *dispose* now, or have the last session in hand run it as it is left."""
        if self._in_hand:
            self._at_last = dispose
        else:
            await dispose()

    def enter(self) -> None:
        """Count one session in, or raise :class:`StorageClosed`."""
        if self._shut:
            raise StorageClosed
        self._in_hand += 1

    async def leave(self) -> None:
        """Count one session out, and run what a close left to the last of them."""
        try:
            if self._in_hand == 1 and self._at_last is not None:
                dispose, self._at_last = self._at_last, None
                await dispose()
        finally:
            self._in_hand -= 1
            if not self._in_hand and self._emptied is not None:
                self._emptied.set()
                self._emptied = None


class GatedSession:
    """One session that counts as in hand from the moment it is entered until it is left.

    It is a context manager and nothing else, so the session it wraps is
    reached by entering it. A session that waited for its turn while the
    gate was shut is refused as one that came after.
    """

    def __init__(self, session: AsyncSession, gate: SessionGate) -> None:
        self._session = session
        self._gate = gate

    async def __aenter__(self) -> AsyncSession:
        self._gate.enter()
        try:
            session = await self._session.__aenter__()
        except BaseException:
            await self._gate.leave()
            raise
        if self._gate.is_shut:
            await self.__aexit__(None, None, None)
            raise StorageClosed
        return session

    async def __aexit__(self, *exc_info: object) -> None:
        try:
            await self._session.__aexit__(*exc_info)
        finally:
            await self._gate.leave()
